import 'dart:collection';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'demo_repository.dart';
import 'design.dart';
import 'finance.dart';

class ForecastScreen extends StatefulWidget {
  const ForecastScreen({
    required this.repository, required this.account, required this.entries,
    required this.retry, super.key,
  });
  final DemoRepository repository;
  final DemoAccount account;
  final List<Entry> entries;
  final VoidCallback retry;

  @override
  State<ForecastScreen> createState() => _ForecastScreenState();
}

class _ForecastScreenState extends State<ForecastScreen> {
  ForecastMode _mode = ForecastMode.account;

  @override
  Widget build(BuildContext context) {
    final forecast = widget.repository.forecast(widget.account, _mode);
    if (forecast == null) {
      return ScreenContent(
        title: 'Dự báo chi tiêu',
        description: 'Không đọc được mẫu dự báo.',
        children: [RetryPanel(retry: widget.retry)],
      );
    }
    final daily = <DateTime, BigInt>{
      for (var offset = 6; offset >= 0; offset--)
        forecast.asOf.subtract(Duration(days: offset)): BigInt.zero,
    };
    for (final entry in widget.entries.where((entry) => entry.kind == EntryKind.expense)) {
      final current = daily[entry.day];
      if (current != null) daily[entry.day] = current + BigInt.from(entry.amount);
    }
    final pastTotal = daily.values.fold(BigInt.zero, (sum, value) => sum + value);
    final total = forecast.total;
    final horizon = BigInt.from(forecast.horizon);
    return ScreenContent(
      title: 'Dự báo chi tiêu',
      description: 'Xem tổng chi dự kiến cho 7 ngày để cân đối kế hoạch gần nhất.',
      children: [
        _ScenarioPicker<ForecastMode>(
          label: 'Kịch bản dự báo mẫu', current: _mode,
          modes: ForecastMode.values, title: (mode) => mode.label,
          onChanged: (mode) => setState(() => _mode = mode),
        ),
        const SizedBox(height: 16),
        if (forecast.insufficient || total == null)
          InformationPanel(
            title: 'Chưa đủ lịch sử để dự báo',
            message: 'Mẫu hiện có ${forecast.availableDays} ngày. '
                'Cần ít nhất ${forecast.minimumDays} ngày để có kết quả.',
            icon: Icons.history,
          )
        else ...[
          ResponsivePair(
            firstFlex: 3,
            secondFlex: 2,
            first: Panel(
              title: 'Tổng chi dự kiến trong ${forecast.horizon} ngày',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(money(total), style: numberStyle(context, size: 36, color: SomayColor.teal)),
                  const SizedBox(height: 6),
                  Text('${dateLabel(forecast.start)} – ${dateLabel(forecast.end)}'),
                  const SizedBox(height: 14),
                  Text(
                    'Khoảng ${money((total + horizon ~/ BigInt.two) ~/ horizon)} mỗi ngày',
                    style: const TextStyle(color: SomayColor.muted),
                  ),
                ],
              ),
            ),
            second: Panel(
              title: 'Nguồn kết quả',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(forecast.baseline ? 'Dự báo cơ sở' : forecast.model),
                  const SizedBox(height: 6),
                  Text('Phiên bản ${forecast.version}'),
                  Text('Mốc dữ liệu ${dateLabel(forecast.asOf)}'),
                  Text('${forecast.availableDays} ngày lịch sử theo mẫu'),
                ],
              ),
            ),
          ),
          if (pastTotal > BigInt.zero) ...[
            const SizedBox(height: 16),
            _ForecastHistory(daily: daily, total: pastTotal, prediction: total),
          ],
          const SizedBox(height: 16),
          InformationPanel(title: 'Dự báo minh họa', message: forecast.explanation),
        ],
      ],
    );
  }
}

class _ForecastHistory extends StatelessWidget {
  const _ForecastHistory({required this.daily, required this.total, required this.prediction});
  final Map<DateTime, BigInt> daily;
  final BigInt total;
  final BigInt prediction;

  @override
  Widget build(BuildContext context) {
    final max = daily.values.fold(BigInt.zero, (max, value) => value > max ? value : max);
    final delta = (prediction - total).toDouble() * 100 / total.toDouble();
    final percent = delta.abs().toStringAsFixed(1).replaceAll('.', ',');
    return Panel(
      title: 'Đối chiếu với 7 ngày lịch sử mẫu',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Tổng chi lịch sử ${money(total)} · '
            '${delta == 0 ? 'bằng dự báo' : 'dự báo ${delta.isNegative ? 'giảm' : 'tăng'} $percent%'}',
          ),
          const SizedBox(height: 12),
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              for (final row in daily.entries)
                Expanded(
                  child: Tooltip(
                    message: '${dateLabel(row.key)} · ${money(row.value)}',
                    child: Semantics(
                      label: '${dateLabel(row.key)} · ${money(row.value)}',
                      excludeSemantics: true,
                      child: Column(
                        children: [
                          Container(
                            width: 16,
                            height: row.value == BigInt.zero
                                ? 2.0 : 5.0 + 55.0 * row.value.toDouble() / max.toDouble(),
                            decoration: BoxDecoration(
                              color: row.value == BigInt.zero ? SomayColor.line : SomayColor.teal,
                              borderRadius: BorderRadius.circular(3),
                            ),
                          ),
                          const SizedBox(height: 6),
                          Text(shortDate(row.key), style: const TextStyle(fontSize: 11)),
                        ],
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class AlertsScreen extends StatefulWidget {
  const AlertsScreen({
    required this.repository, required this.account, required this.retry, super.key,
  });
  final DemoRepository repository;
  final DemoAccount account;
  final VoidCallback retry;

  @override
  State<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends State<AlertsScreen> {
  AlertMode _mode = AlertMode.account;
  String? _selection;
  final _deferred = <String>{};

  void _answer(String id, bool value) {
    widget.repository.saveFeedback(widget.account, id, value);
    setState(() => _deferred.remove(id));
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(const SnackBar(content: Text('Đã lưu phản hồi trong phiên demo.')));
  }

  @override
  Widget build(BuildContext context) {
    final batch = widget.repository.alerts;
    if (batch == null) {
      return ScreenContent(
        title: 'Cảnh báo bất thường',
        description: 'Không đọc được mẫu cảnh báo.',
        children: [RetryPanel(retry: widget.retry)],
      );
    }
    final unavailable = _mode == AlertMode.unavailable;
    final hasSample = _mode == AlertMode.flagged ||
        (_mode == AlertMode.account && widget.account == DemoAccount.u001);
    final alerts = hasSample ? batch.items : const <AlertSample>[];
    final selected = alerts.where((item) => item.id == _selection).firstOrNull ?? alerts.firstOrNull;
    return ScreenContent(
      title: 'Cảnh báo bất thường',
      description: 'Xem ngữ cảnh của giao dịch được đánh dấu và ghi lại đánh giá của bạn.',
      children: [
        _ScenarioPicker<AlertMode>(
          label: 'Kịch bản cảnh báo mẫu', current: _mode,
          modes: AlertMode.values, title: (mode) => mode.label,
          onChanged: (mode) => setState(() {
            _mode = mode;
            _selection = null;
          }),
        ),
        const SizedBox(height: 16),
        if (unavailable)
          const InformationPanel(
            title: 'Mô hình chưa sẵn sàng',
            message: 'Hiện chưa thể đánh giá giao dịch. Bạn có thể thử kịch bản khác trong bản demo.',
            icon: Icons.model_training_outlined,
            warning: true,
          )
        else if (selected == null)
          const InformationPanel(
            title: 'Không có cảnh báo để xem',
            message: 'Kịch bản hiện tại không có giao dịch được đánh dấu.',
            icon: Icons.notifications_none_outlined,
          )
        else ...[
          Text('${alerts.length} cảnh báo / ${batch.evaluated} giao dịch được chấm · ${batch.version}'),
          const SizedBox(height: 12),
          ResponsivePair(
            firstFlex: 2,
            secondFlex: 3,
            first: Panel(
              title: 'Giao dịch được đánh dấu',
              child: Material(
                type: MaterialType.transparency,
                child: Column(
                  children: [
                    for (final item in alerts)
                      ListTile(
                        selected: item.id == selected.id,
                        selectedTileColor: SomayColor.wash,
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
                        leading: const Icon(Icons.flag_outlined, color: SomayColor.amber),
                        title: Text(item.category),
                        subtitle: Text('${money(item.amount)} · ${_reviewLabel(item.id)}'),
                        onTap: () => setState(() => _selection = item.id),
                      ),
                  ],
                ),
              ),
            ),
            second: Panel(
              title: selected.category,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(money(selected.amount), style: numberStyle(context, size: 30)),
                  Text(selected.timeLabel, style: const TextStyle(color: SomayColor.muted)),
                  const SizedBox(height: 18),
                  _ScoreGauge(score: selected.score, threshold: selected.threshold),
                  const SizedBox(height: 18),
                  const Text('Vì sao bị đánh dấu?', style: TextStyle(fontWeight: FontWeight.w800)),
                  for (final reason in selected.reasons)
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text('• $reason'),
                    ),
                  const SizedBox(height: 16),
                  Text(_reviewLabel(selected.id), style: const TextStyle(color: SomayColor.muted)),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8, runSpacing: 8,
                    children: [
                      FilledButton(
                        onPressed: () => _answer(selected.id, true),
                        child: const Text('Đúng · cần xem xét'),
                      ),
                      OutlinedButton(
                        onPressed: () => _answer(selected.id, false),
                        child: const Text('Sai · bình thường'),
                      ),
                      if (widget.repository.feedback(widget.account, selected.id) == null)
                        TextButton(
                          onPressed: () => setState(() => _deferred.add(selected.id)),
                          child: const Text('Để sau'),
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 16),
          InformationPanel(title: 'Cách đọc cảnh báo', message: batch.disclaimer, warning: true),
        ],
      ],
    );
  }

  String _reviewLabel(String id) => switch (widget.repository.feedback(widget.account, id)) {
    true => 'Đã xác nhận cần xem xét',
    false => 'Đã đánh giá bình thường',
    null => _deferred.contains(id) ? 'Đã để xem sau' : 'Chờ bạn xem xét',
  };
}

class _ScoreGauge extends StatelessWidget {
  const _ScoreGauge({required this.score, required this.threshold});
  final double score;
  final double threshold;

  String _number(double value) => value.toStringAsFixed(5).replaceAll('.', ',');

  @override
  Widget build(BuildContext context) {
    final low = math.min(0.0, math.min(score, threshold));
    final high = math.max(0.001, math.max(score, threshold) * 1.2);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          spacing: 16, runSpacing: 4,
          children: [
            Text('Điểm ${_number(score)}', style: const TextStyle(color: SomayColor.teal, fontWeight: FontWeight.w800)),
            Text('Ngưỡng ${_number(threshold)}', style: const TextStyle(color: SomayColor.rose)),
          ],
        ),
        const SizedBox(height: 10),
        LayoutBuilder(builder: (context, bounds) {
          final width = bounds.maxWidth;
          double x(double value) => ((value - low) / (high - low)) * (width - 12);
          return SizedBox(
            height: 18,
            child: Stack(
              children: [
                const Positioned(
                  top: 6, left: 0, right: 0,
                  child: SizedBox(height: 6, child: ColoredBox(color: SomayColor.wash)),
                ),
                Positioned(
                  left: x(threshold) + 5, top: 0,
                  child: const SizedBox(height: 18, width: 2, child: ColoredBox(color: SomayColor.rose)),
                ),
                Positioned(
                  left: x(score), top: 3,
                  child: const DecoratedBox(
                    decoration: BoxDecoration(color: SomayColor.teal, shape: BoxShape.circle),
                    child: SizedBox.square(dimension: 12),
                  ),
                ),
              ],
            ),
          );
        }),
      ],
    );
  }
}

class _ScenarioPicker<T> extends StatelessWidget {
  const _ScenarioPicker({
    required this.label, required this.current, required this.modes,
    required this.title, required this.onChanged,
  });

  final String label;
  final T current;
  final List<T> modes;
  final String Function(T mode) title;
  final ValueChanged<T> onChanged;

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.centerLeft,
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 320),
      child: DropdownButtonFormField<T>(
        initialValue: current, isExpanded: true,
        decoration: InputDecoration(labelText: label),
        items: [for (final mode in modes) DropdownMenuItem(value: mode, child: Text(title(mode)))],
        onChanged: (mode) { if (mode != null) onChanged(mode); },
      ),
    ),
  );
}
