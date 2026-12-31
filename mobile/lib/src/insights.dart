import 'dart:collection';
import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'app_repository.dart';
import 'demo_repository.dart';
import 'design.dart';
import 'finance.dart';
import 'monthly_bills.dart';
import 'personal_forecast.dart';

class ForecastScreen extends StatefulWidget {
  const ForecastScreen({
    required this.repository,
    required this.entries,
    this.onOpenWallets,
    super.key,
  });
  final AppRepository repository;
  final List<Entry> entries;
  final VoidCallback? onOpenWallets;

  @override
  State<ForecastScreen> createState() => _ForecastScreenState();
}

class _ForecastScreenState extends State<ForecastScreen> {
  ForecastMode _mode = ForecastMode.account;
  late Future<ForecastSample?> _request = widget.repository.forecast(_mode);

  void _reload(ForecastMode mode) => setState(() {
    _mode = mode;
    _request = widget.repository.forecast(mode);
  });

  @override
  void didUpdateWidget(ForecastScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.entries, widget.entries)) {
      _request = widget.repository.forecast(_mode);
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<ForecastSample?>(
    future: _request,
    builder: (context, snapshot) {
      // Keep the current result visible while a background refresh runs.
      if (snapshot.connectionState != ConnectionState.done &&
          !snapshot.hasData) {
        return const Center(child: CircularProgressIndicator());
      }
      final forecast = snapshot.data;
      if (forecast == null) {
        return ScreenContent(
          title: 'Dự báo chi tiêu',
          description: 'Không tải được dự báo.',
          children: [RetryPanel(retry: () => _reload(_mode))],
        );
      }
      return _result(context, forecast);
    },
  );

  Widget _result(BuildContext context, ForecastSample forecast) {
    final daily = <DateTime, BigInt>{
      for (var offset = 6; offset >= 0; offset--)
        forecast.asOf.subtract(Duration(days: offset)): BigInt.zero,
    };
    for (final entry in widget.entries.where(
      (entry) => entry.kind == EntryKind.expense,
    )) {
      final current = daily[entry.day];
      if (current != null)
        daily[entry.day] = current + BigInt.from(entry.amount);
    }
    final pastTotal = daily.values.fold(
      BigInt.zero,
      (sum, value) => sum + value,
    );
    final total = forecast.total;
    final horizon = BigInt.from(forecast.horizon);
    return ScreenContent(
      title: 'Dự báo chi tiêu',
      description:
          'Xem tổng chi dự kiến cho 7 ngày để cân đối kế hoạch gần nhất.',
      children: [
        if (widget.repository.sample)
          _ScenarioPicker<ForecastMode>(
            label: 'Kịch bản dự báo mẫu',
            current: _mode,
            modes: ForecastMode.values,
            title: (mode) => mode.label,
            onChanged: _reload,
          ),
        if (forecast.personal case final detail?) ...[
          PersonalForecastView(
            forecast: forecast,
            detail: detail,
            repository: widget.repository as ApiRepository,
            onOpenWallets: widget.onOpenWallets,
            onChanged: () => _reload(_mode),
          ),
          if (total != null && pastTotal > BigInt.zero)
            _ForecastHistory(daily: daily, total: pastTotal, prediction: total),
        ] else if (forecast.insufficient || total == null)
          InformationPanel(
            title: 'Chưa đủ lịch sử để dự báo',
            message:
                'Hiện có ${forecast.availableDays} ngày. '
                'Cần ít nhất ${forecast.minimumDays} ngày để có kết quả.',
            icon: Icons.history,
          )
        else ...[
          ResponsivePair(
            firstFlex: 3,
            secondFlex: 2,
            first: Panel(
              icon: Icons.timeline,
              title: 'Tổng chi dự kiến trong ${forecast.horizon} ngày',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    money(total),
                    style: numberStyle(
                      context,
                      size: 36,
                      color: SomayColor.of(context).accent,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    '${dateLabel(forecast.start)} – ${dateLabel(forecast.end)}',
                  ),
                  const SizedBox(height: SomayGap.field),
                  Text(
                    'Khoảng ${money((total + horizon ~/ BigInt.two) ~/ horizon)} mỗi ngày',
                    style: TextStyle(color: SomayColor.of(context).muted),
                  ),
                ],
              ),
            ),
            second: DetailPanel(
              title: 'Nguồn kết quả',
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(forecast.baseline ? 'Dự báo cơ sở' : forecast.model),
                  const SizedBox(height: 6),
                  Text('Phiên bản ${forecast.version}'),
                  Text('Mốc dữ liệu ${dateLabel(forecast.asOf)}'),
                  Text('${forecast.availableDays} ngày lịch sử'),
                ],
              ),
            ),
          ),
          if (pastTotal > BigInt.zero)
            _ForecastHistory(daily: daily, total: pastTotal, prediction: total),
          InformationPanel(
            title: 'Cách đọc dự báo',
            message: forecast.explanation,
          ),
        ],
      ],
    );
  }
}

class _ForecastHistory extends StatelessWidget {
  const _ForecastHistory({
    required this.daily,
    required this.total,
    required this.prediction,
  });
  final Map<DateTime, BigInt> daily;
  final BigInt total;
  final BigInt prediction;

  @override
  Widget build(BuildContext context) {
    final max = daily.values.fold(
      BigInt.zero,
      (max, value) => value > max ? value : max,
    );
    final delta = (prediction - total).toDouble() * 100 / total.toDouble();
    final percent = delta.abs().toStringAsFixed(1).replaceAll('.', ',');
    return Panel(
      title: 'Đối chiếu với 7 ngày lịch sử',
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
                                ? 2.0
                                : 5.0 +
                                      55.0 *
                                          row.value.toDouble() /
                                          max.toDouble(),
                            decoration: BoxDecoration(
                              color: row.value == BigInt.zero
                                  ? SomayColor.of(context).line
                                  : SomayColor.of(context).accent,
                              borderRadius: BorderRadius.circular(3),
                            ),
                          ),
                          const SizedBox(height: 6),
                          Text(
                            shortDate(row.key),
                            style: const TextStyle(fontSize: 11),
                          ),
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

enum _AlertGroup {
  review('Cần xem'),
  monthly('Định kỳ'),
  done('Đã xem');

  const _AlertGroup(this.label);
  final String label;
}

class AlertsScreen extends StatefulWidget {
  const AlertsScreen({
    required this.repository,
    required this.entries,
    super.key,
  });
  final AppRepository repository;
  final List<Entry> entries;

  @override
  State<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends State<AlertsScreen> {
  AlertMode _mode = AlertMode.account;
  late Future<AlertBatch?> _request = widget.repository.alerts(_mode);
  _AlertGroup _group = _AlertGroup.review;
  String? _selection;
  bool _saving = false;
  bool _needsReload = false;
  final _deferred = <String>{};

  void _reload(AlertMode mode) => setState(() {
    _mode = mode;
    _selection = null;
    _needsReload = false;
    _request = widget.repository.alerts(mode);
  });

  @override
  void didUpdateWidget(AlertsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.entries, widget.entries)) {
      _needsReload = false;
      _request = widget.repository.alerts(_mode);
    }
  }

  void _message(String text) => showNotice(context, text);

  _AlertGroup _groupOf(AlertSample item, String version) =>
      widget.repository.feedback(item.id, version) != null ||
          item.group == 'known'
      ? _AlertGroup.done
      : item.group == 'recurring'
      ? _AlertGroup.monthly
      : _AlertGroup.review;

  Future<void> _answer(AlertBatch batch, String id, bool value) async {
    if (_saving || _needsReload) return;
    setState(() => _saving = true);
    try {
      await widget.repository.reviewAlert(id, value, batch);
      if (!mounted) return;
      _deferred.remove(id);
      // Keep showing the answered item although it moves to "Đã xem".
      _selection = id;
      _message(
        widget.repository.sample
            ? 'Đã lưu phản hồi trong phiên demo.'
            : 'Đã lưu phản hồi.',
      );
    } on RequestFailure catch (error) {
      if (!mounted) return;
      _needsReload = error.status == 404 || error.status == 409;
      _message(
        _needsReload
            ? 'Cảnh báo đã thay đổi. Tải lại và xác nhận lần nữa.'
            : error.message,
      );
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _copyFeedback() async {
    try {
      final bytes = await widget.repository.exportFeedback();
      if (bytes == null || !mounted) return;
      await Clipboard.setData(ClipboardData(text: utf8.decode(bytes)));
      if (mounted) _message('Đã sao chép CSV phản hồi.');
    } on RequestFailure catch (error) {
      if (mounted) _message(error.message);
    } on PlatformException {
      if (mounted)
        _message('Không sao chép được CSV phản hồi trên thiết bị này.');
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<AlertBatch?>(
    future: _request,
    builder: (context, snapshot) {
      // Keep the list in view while it is refreshed after an answer.
      if (snapshot.connectionState != ConnectionState.done &&
          snapshot.data == null) {
        return const Center(child: CircularProgressIndicator());
      }
      final batch = snapshot.data;
      if (batch == null) {
        return ScreenContent(
          title: 'Cảnh báo bất thường',
          description: 'Không tải được cảnh báo.',
          children: [RetryPanel(retry: () => _reload(_mode))],
        );
      }
      return _result(context, batch);
    },
  );

  Widget _result(BuildContext context, AlertBatch batch) {
    final all = batch.items.toList()
      ..sort((a, b) => b.instant.compareTo(a.instant));
    final counts = {
      for (final group in _AlertGroup.values)
        group: all
            .where((item) => _groupOf(item, batch.version) == group)
            .length,
    };
    // The answered item stays in view until the person picks another one.
    final alerts = all
        .where(
          (item) =>
              item.id == _selection || _groupOf(item, batch.version) == _group,
        )
        .toList(growable: false);
    final selected =
        alerts.where((item) => item.id == _selection).firstOrNull ??
        alerts.firstOrNull;
    final repository = widget.repository;
    final monthly =
        _group == _AlertGroup.monthly && repository is ApiRepository;
    return ScreenContent(
      title: 'Cảnh báo bất thường',
      description:
          'Xem lý do giao dịch được đánh dấu và ghi lại đánh giá của bạn.',
      actions: widget.repository.sample
          ? null
          : ActionRow(
              secondary: [
                OutlinedButton.icon(
                  onPressed: _saving ? null : () => _reload(_mode),
                  icon: const Icon(Icons.refresh, size: 18),
                  label: const Text('Tải lại cảnh báo'),
                ),
                if (_group == _AlertGroup.done)
                  TextButton.icon(
                    onPressed: _saving ? null : _copyFeedback,
                    icon: const Icon(Icons.copy_outlined, size: 18),
                    label: const Text('Sao chép CSV phản hồi'),
                  ),
              ],
            ),
      children: [
        if (widget.repository.sample)
          _ScenarioPicker<AlertMode>(
            label: 'Kịch bản cảnh báo mẫu',
            current: _mode,
            modes: AlertMode.values,
            title: (mode) => mode.label,
            onChanged: _reload,
          ),
        if (batch.unavailable)
          const InformationPanel(
            title: 'Mô hình chưa sẵn sàng',
            message:
                'Hiện chưa thể đánh giá giao dịch. Bạn vẫn có thể sử dụng các luồng thu chi.',
            icon: Icons.model_training_outlined,
            warning: true,
          )
        else ...[
          Wrap(
            spacing: SomayGap.control,
            runSpacing: SomayGap.control,
            children: [
              for (final group in _AlertGroup.values)
                ChoiceChip(
                  label: Text('${group.label} (${counts[group]})'),
                  selected: _group == group,
                  onSelected: (_) => setState(() {
                    _group = group;
                    _selection = null;
                  }),
                ),
            ],
          ),
          Text(switch (_group) {
            _AlertGroup.review =>
              '${counts[_group]} giao dịch khác thói quen của bạn, trong ${batch.evaluated} giao dịch đã kiểm tra.',
            _AlertGroup.monthly =>
              '${counts[_group]} lần trả định kỳ có số tiền lớn nhưng đều đặn hằng tháng, nên không cần xem từng lần.',
            _AlertGroup.done =>
              'Giao dịch bạn đã đánh giá, và giao dịch giống khoản bạn từng đánh dấu bình thường.',
          }),
          if (monthly)
            MonthlyBillsPanel(
              repository: repository,
              onChanged: () => setState(() {
                _request = widget.repository.alerts(_mode);
              }),
            ),
        ],
        if (!batch.unavailable && !monthly && selected == null)
          InformationPanel(
            title: 'Không có cảnh báo để xem',
            message: _group == _AlertGroup.review
                ? 'Không có giao dịch nào đang chờ bạn xem lại.'
                : 'Nhóm này chưa có giao dịch nào.',
            icon: Icons.notifications_none_outlined,
          ),
        if (!batch.unavailable && !monthly && selected != null) ...[
          ResponsivePair(
            firstFlex: 2,
            secondFlex: 3,
            first: Panel(
              title: 'Giao dịch được đánh dấu',
              icon: Icons.flag_outlined,
              child: MediaQuery.sizeOf(context).width < 680
                  ? DropdownButtonFormField<String>(
                      key: ValueKey(selected.id),
                      initialValue: selected.id,
                      isExpanded: true,
                      menuMaxHeight: 360,
                      decoration: const InputDecoration(
                        labelText: 'Chọn giao dịch',
                      ),
                      items: [
                        for (final item in alerts)
                          DropdownMenuItem(
                            value: item.id,
                            child: Text(
                              '${item.timeLabel.split(' · ').first} · ${item.category} · ${money(item.amount)}',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                      onChanged: (id) => setState(() => _selection = id),
                    )
                  : Material(
                      type: MaterialType.transparency,
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxHeight: 560),
                        child: SingleChildScrollView(
                          child: Column(
                            children: [
                              for (final item in alerts)
                                ListTile(
                                  selected: item.id == selected.id,
                                  selectedTileColor: SomayColor.of(
                                    context,
                                  ).wash,
                                  shape: RoundedRectangleBorder(
                                    borderRadius: BorderRadius.circular(
                                      SomayRadius.control,
                                    ),
                                  ),
                                  leading: IconTile(
                                    Icons.flag_outlined,
                                    foreground: SomayColor.of(context).amber,
                                    background: SomayColor.of(
                                      context,
                                    ).amberWash,
                                  ),
                                  title: Text(item.category),
                                  subtitle: Text(
                                    '${item.timeLabel.split(' · ').first} · ${money(item.amount)}\n${_reviewLabel(item, batch.version)}',
                                  ),
                                  onTap: () =>
                                      setState(() => _selection = item.id),
                                ),
                            ],
                          ),
                        ),
                      ),
                    ),
            ),
            second: Panel(
              title: selected.category,
              icon: Icons.receipt_long_outlined,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    money(selected.amount),
                    style: numberStyle(context, size: 30),
                  ),
                  Text(
                    selected.timeLabel,
                    style: TextStyle(color: SomayColor.of(context).muted),
                  ),
                  const SizedBox(height: SomayGap.block),
                  const Text(
                    'Vì sao bị đánh dấu?',
                    style: TextStyle(fontWeight: FontWeight.w800),
                  ),
                  for (final reason in selected.reasons)
                    Padding(
                      padding: const EdgeInsets.only(top: SomayGap.control),
                      child: Text('• $reason'),
                    ),
                  const SizedBox(height: SomayGap.section),
                  Text(
                    _reviewLabel(selected, batch.version),
                    style: TextStyle(color: SomayColor.of(context).muted),
                  ),
                  const SizedBox(height: 8),
                  ActionRow(
                    primary: FilledButton(
                      onPressed: _saving || _needsReload
                          ? null
                          : () => _answer(batch, selected.id, true),
                      child: const Text('Đúng · cần xem xét'),
                    ),
                    secondary: [
                      OutlinedButton(
                        onPressed: _saving || _needsReload
                            ? null
                            : () => _answer(batch, selected.id, false),
                        child: const Text('Sai · bình thường'),
                      ),
                      if (widget.repository.feedback(
                            selected.id,
                            batch.version,
                          ) ==
                          null)
                        TextButton(
                          onPressed: () =>
                              setState(() => _deferred.add(selected.id)),
                          child: const Text('Để sau'),
                        ),
                    ],
                  ),
                  const SizedBox(height: SomayGap.control),
                  ExpansionTile(
                    key: ValueKey(('technical', selected.id)),
                    tilePadding: EdgeInsets.zero,
                    childrenPadding: const EdgeInsets.only(
                      bottom: SomayGap.control,
                    ),
                    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                    title: const Text('Chi tiết kỹ thuật'),
                    children: [
                      _ScoreGauge(
                        score: selected.score,
                        threshold: selected.threshold,
                      ),
                      const SizedBox(height: SomayGap.control),
                      Text(
                        'Điểm vượt ngưỡng thì giao dịch được đánh dấu. Mô hình ${batch.version}.',
                        style: TextStyle(color: SomayColor.of(context).muted),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          InformationPanel(
            title: 'Cách đọc cảnh báo',
            message: batch.disclaimer,
            warning: true,
          ),
        ],
      ],
    );
  }

  String _reviewLabel(AlertSample item, String version) =>
      switch (widget.repository.feedback(item.id, version)) {
        true => 'Đã xác nhận cần xem xét',
        false => 'Đã đánh giá bình thường',
        null when item.group == 'known' =>
          'Giống khoản bạn đã đánh dấu bình thường',
        null when item.group == 'recurring' => 'Khoản định kỳ',
        null =>
          _deferred.contains(item.id) ? 'Đã để xem sau' : 'Chờ bạn xem xét',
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
          spacing: 16,
          runSpacing: 4,
          children: [
            Text(
              'Điểm ${_number(score)}',
              style: TextStyle(
                color: SomayColor.of(context).accent,
                fontWeight: FontWeight.w800,
              ),
            ),
            Text(
              'Ngưỡng ${_number(threshold)}',
              style: TextStyle(color: SomayColor.of(context).rose),
            ),
          ],
        ),
        const SizedBox(height: 10),
        LayoutBuilder(
          builder: (context, bounds) {
            final width = bounds.maxWidth;
            double x(double value) =>
                ((value - low) / (high - low)) * (width - 12);
            return SizedBox(
              height: 18,
              child: Stack(
                children: [
                  Positioned(
                    top: 6,
                    left: 0,
                    right: 0,
                    child: SizedBox(
                      height: 6,
                      child: ColoredBox(color: SomayColor.of(context).wash),
                    ),
                  ),
                  Positioned(
                    left: x(threshold) + 5,
                    top: 0,
                    child: SizedBox(
                      height: 18,
                      width: 2,
                      child: ColoredBox(color: SomayColor.of(context).rose),
                    ),
                  ),
                  Positioned(
                    left: x(score),
                    top: 3,
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        color: SomayColor.of(context).accent,
                        shape: BoxShape.circle,
                      ),
                      child: SizedBox.square(dimension: 12),
                    ),
                  ),
                ],
              ),
            );
          },
        ),
      ],
    );
  }
}

class _ScenarioPicker<T> extends StatelessWidget {
  const _ScenarioPicker({
    required this.label,
    required this.current,
    required this.modes,
    required this.title,
    required this.onChanged,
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
        initialValue: current,
        isExpanded: true,
        decoration: InputDecoration(labelText: label),
        items: [
          for (final mode in modes)
            DropdownMenuItem(value: mode, child: Text(title(mode))),
        ],
        onChanged: (mode) {
          if (mode != null) onChanged(mode);
        },
      ),
    ),
  );
}
