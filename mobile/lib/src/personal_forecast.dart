import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'demo_repository.dart';
import 'design.dart';
import 'finance.dart';

/// Estimates are shown to the nearest thousand; exact digits would suggest false precision.
String _about(BigInt value) =>
    money((value + BigInt.from(500)) ~/ BigInt.from(1000) * BigInt.from(1000));

/// Forecast details for personal accounts: progress, range, reasons, budget,
/// past results and feedback.
class PersonalForecastView extends StatefulWidget {
  const PersonalForecastView({
    required this.forecast,
    required this.detail,
    required this.repository,
    required this.onChanged,
    this.onOpenWallets,
    super.key,
  });

  final ForecastSample forecast;
  final PersonalForecast detail;
  final ApiRepository repository;
  final VoidCallback onChanged;
  final VoidCallback? onOpenWallets;

  @override
  State<PersonalForecastView> createState() => _PersonalForecastViewState();
}

class _PersonalForecastViewState extends State<PersonalForecastView> {
  static const _ratings = {
    'reasonable': 'Hợp lý',
    'too_high': 'Quá cao',
    'too_low': 'Quá thấp',
  };
  static const _reasons = {
    'one_off_expense': 'Có khoản bất thường',
    'missing_transactions': 'Ghi thiếu giao dịch',
    'habit_changed': 'Thói quen đã đổi',
    'other': 'Lý do khác',
  };

  bool _busy = false;

  ForecastSample get _forecast => widget.forecast;
  PersonalForecast get _detail => widget.detail;

  Future<void> _send(Future<void> Function() action, String done) async {
    if (_busy) return;
    setState(() => _busy = true);
    var text = done;
    try {
      await action();
      if (mounted) widget.onChanged();
    } on RequestFailure catch (error) {
      text = error.message;
    }
    if (!mounted) return;
    setState(() => _busy = false);
    showNotice(context, text);
  }

  Future<void> _rate(String rating, String? reason) => _send(
    () => widget.repository.rateForecast(_forecast, rating, reason),
    'Đã lưu phản hồi về dự báo.',
  );

  Future<void> _confirmHistory(DateTime start) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Xác nhận lịch sử đầy đủ?'),
        content: Text(
          'Từ ${dateLabel(start)} đến ${dateLabel(_forecast.asOf)}, bạn đã ghi đủ '
          'tiền mặt và ngân hàng, kể cả những ngày không chi tiêu?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Chưa đủ'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Đã ghi đủ'),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted) {
      await _send(
        () => widget.repository.confirmHistory(start, _forecast.asOf),
        'Đã xác nhận lịch sử.',
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final total = _forecast.total;
    final sections = total == null
        ? [_collecting(context)]
        : [
            ResponsivePair(
              firstFlex: 3,
              secondFlex: 2,
              first: _prediction(context, total),
              second: _budget(context),
            ),
            if (_detail.nextStep == 'confirm_history') _estimated(),
            _why(context),
            _results(context),
            if (_detail.canRate) _feedback(context),
            InformationPanel(
              title: 'Cách đọc dự báo',
              message: _forecast.explanation,
            ),
          ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (index, section) in sections.indexed) ...[
          if (index > 0) const SizedBox(height: 16),
          section,
        ],
      ],
    );
  }

  Widget _collecting(BuildContext context) {
    final days = _forecast.availableDays;
    final needed = _forecast.minimumDays;
    return switch (_detail.nextStep) {
      'set_opening_balance' => InformationPanel(
        title: 'Chưa bắt đầu tính lịch sử',
        message:
            'Đặt số dư đầu kỳ cho ví để ứng dụng biết bạn ghi chép đầy đủ từ ngày nào. '
            'Sau $needed ngày bạn sẽ có dự báo đầu tiên.',
        icon: Icons.account_balance_wallet_outlined,
        action: widget.onOpenWallets == null
            ? null
            : FilledButton(
                onPressed: widget.onOpenWallets,
                child: const Text('Mở ví để đặt số dư'),
              ),
      ),
      'record_spending' => const InformationPanel(
        title: 'Chưa có khoản chi để dự báo',
        message:
            'Ghi các khoản chi hằng ngày để ứng dụng học nhịp chi tiêu của bạn.',
        icon: Icons.receipt_long_outlined,
      ),
      _ => InformationPanel(
        title: 'Đã có $days/$needed ngày lịch sử',
        message:
            'Tiếp tục ghi thu chi. Dự báo sớm có từ '
            '${dateLabel(_forecast.asOf.add(Duration(days: needed - days)))}.',
        icon: Icons.history,
        action: LinearProgressIndicator(value: days / needed, minHeight: 6),
      ),
    };
  }

  Widget _prediction(BuildContext context, BigInt total) {
    final palette = SomayColor.of(context);
    final low = _detail.low;
    final high = _detail.high;
    final early = _detail.stage == 'early';
    final bills = _detail.bills;
    final everyday =
        total - bills.fold(BigInt.zero, (sum, bill) => sum + bill.amount);
    final confidence = switch (_detail.confidence) {
      'high' => 'Cao',
      'medium' => 'Trung bình',
      _ => 'Thấp',
    };
    return Panel(
      icon: Icons.timeline,
      title: 'Tổng chi dự kiến trong ${_forecast.horizon} ngày',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            _about(total),
            style: numberStyle(context, size: 36, color: palette.accent),
          ),
          const SizedBox(height: 6),
          Text('${dateLabel(_forecast.start)} – ${dateLabel(_forecast.end)}'),
          if (low != null && high != null) ...[
            const SizedBox(height: SomayGap.field),
            Text(
              'Có thể từ ${_about(low)} đến ${_about(high)}',
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
          ],
          if (bills.isNotEmpty) ...[
            const SizedBox(height: SomayGap.field),
            const Text('Khoản định kỳ sắp đến hạn'),
            for (final bill in bills)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      child: Text(
                        '${bill.title} · khoảng ${shortDate(bill.due)}',
                      ),
                    ),
                    const SizedBox(width: 8),
                    Text(
                      _about(bill.amount),
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                  ],
                ),
              ),
            if (everyday > BigInt.zero)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text('Chi thường ngày: khoảng ${_about(everyday)}'),
              ),
          ],
          const SizedBox(height: SomayGap.field),
          Text(
            early
                ? 'Dự báo sớm · ${_forecast.availableDays}/${_detail.fullDays} ngày lịch sử'
                : 'Dự báo đầy đủ · ${_forecast.availableDays} ngày lịch sử',
          ),
          const SizedBox(height: 4),
          Text(
            'Độ tin cậy: $confidence',
            style: TextStyle(color: palette.muted),
          ),
        ],
      ),
    );
  }

  Widget _budget(BuildContext context) {
    final budget = _detail.periodBudget;
    final limit = _detail.dailyLimit;
    if (budget == null || limit == null) {
      return InformationPanel(
        title: 'Chưa có ngân sách để so sánh',
        message:
            'Nhập mức chi hằng tháng để biết tuần tới có vượt ngân sách không.',
        icon: Icons.savings_outlined,
        action: OutlinedButton(
          onPressed: () => DefaultTabController.maybeOf(context)?.animateTo(2),
          child: const Text('Nhập ngân sách'),
        ),
      );
    }
    final (title, warning) = switch (_detail.budgetStatus) {
      'over' => ('Dự kiến vượt ngân sách', true),
      'at_risk' => ('Có thể vượt ngân sách', true),
      _ => ('Trong ngân sách', false),
    };
    return InformationPanel(
      title: title,
      message:
          'Ngân sách còn lại cho 7 ngày này là ${_about(budget)}. '
          'Chi thường ngày nên tối đa khoảng ${_about(limit)} mỗi ngày.',
      icon: warning ? Icons.warning_amber_rounded : Icons.check_circle_outline,
      warning: warning,
    );
  }

  Widget _estimated() {
    final start = _detail.historyStart;
    return InformationPanel(
      title: 'Lịch sử đang được ước tính',
      message:
          'Ứng dụng tính từ ${start == null ? 'số dư đầu kỳ' : dateLabel(start)}. '
          'Xác nhận bạn đã ghi đủ để dự báo đáng tin hơn.',
      icon: Icons.fact_check_outlined,
      action: start == null
          ? null
          : OutlinedButton(
              onPressed: _busy ? null : () => _confirmHistory(start),
              child: const Text('Xác nhận lịch sử'),
            ),
    );
  }

  Widget _why(BuildContext context) {
    final usual = _detail.usualWeek;
    String effect(String factor, BigInt value) {
      if (factor == 'bills') {
        return value.isNegative
            ? 'Tuần này ít khoản định kỳ đến hạn hơn mọi khi, dự báo giảm khoảng ${_about(value.abs())}.'
            : 'Có khoản định kỳ đến hạn làm dự báo tăng khoảng ${_about(value)}.';
      }
      final name = switch (factor) {
        'trend' => 'Nhịp chi gần đây',
        'calendar' => 'Thời điểm trong tuần, trong tháng',
        _ => 'Các khoản lớn và mức dao động',
      };
      return '$name làm dự báo ${value.isNegative ? 'giảm' : 'tăng'} khoảng ${_about(value.abs())}.';
    }

    final change = ((_detail.correction - 1) * 100).round();
    final lines = [
      if (usual != null) 'Bạn thường chi khoảng ${_about(usual)} trong 7 ngày.',
      for (final row in _detail.effects.entries) effect(row.key, row.value),
      if (_detail.averageMethod)
        'Đang dùng mức chi trung bình của bạn thay cho mô hình.',
      if (change != 0)
        'Đã điều chỉnh ${change > 0 ? 'tăng' : 'giảm'} ${change.abs()}% theo sai lệch của các dự báo trước.',
    ];
    return Panel(
      title: 'Vì sao có con số này',
      icon: Icons.lightbulb_outline,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final line in lines)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('•  '),
                  Expanded(child: Text(line)),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _results(BuildContext context) {
    final palette = SomayColor.of(context);
    final live = _detail.live;
    final shown = live ?? _detail.replay;
    return Panel(
      title: 'Dự báo trước so với thực tế',
      icon: Icons.compare_arrows,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (shown == null)
            const Text(
              'Chưa có tuần nào kết thúc. Kết quả đầu tiên có sau 7 ngày kể từ hôm nay.',
            )
          else ...[
            Text(
              live != null
                  ? 'Từ các dự báo đã đưa ra trước khi biết kết quả.'
                  : 'Chạy lại mô hình trên lịch sử cũ, chưa phải kết quả dự báo thật.',
              style: TextStyle(color: palette.muted),
            ),
            const SizedBox(height: 8),
            Text(
              '${shown.withinRange}/${shown.periods} tuần nằm trong khoảng dự báo · '
              'lệch trung bình ${_about(shown.error)}',
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 8),
            for (final row in shown.recent)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(
                      row.withinRange
                          ? Icons.check_circle_outline
                          : Icons.error_outline,
                      size: 18,
                      color: row.withinRange ? palette.accent : palette.amber,
                      semanticLabel: row.withinRange
                          ? 'Trong khoảng dự báo'
                          : 'Ngoài khoảng dự báo',
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        '${shortDate(row.asOf.add(const Duration(days: 1)))} – '
                        '${shortDate(row.asOf.add(const Duration(days: 7)))}: '
                        'dự báo ${_about(row.predicted)}, thực tế ${money(row.actual)}',
                      ),
                    ),
                  ],
                ),
              ),
          ],
        ],
      ),
    );
  }

  Widget _feedback(BuildContext context) => Panel(
    title: 'Bạn thấy dự báo này thế nào?',
    icon: Icons.rate_review_outlined,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            for (final item in _ratings.entries)
              ChoiceChip(
                label: Text(item.value),
                selected: _detail.rating == item.key,
                onSelected: _busy ? null : (_) => _rate(item.key, null),
              ),
          ],
        ),
        if (_detail.rating != null && _detail.rating != 'reasonable') ...[
          const SizedBox(height: SomayGap.field),
          const Text('Lý do là gì?'),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final item in _reasons.entries)
                ChoiceChip(
                  label: Text(item.value),
                  selected: _detail.reason == item.key,
                  onSelected: _busy
                      ? null
                      : (_) => _rate(_detail.rating!, item.key),
                ),
            ],
          ),
        ],
      ],
    ),
  );
}
