import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';
import 'month_outlook.dart';

/// Numbers from `/advice/today`: every one is a sum of the owner's own records.
class TodayAdvice {
  TodayAdvice(Map<String, dynamic> data, Map<String, String> categories)
    : asOf = parseDay(data['as_of_date'] as String)!,
      status = (data['room'] as Map)['status'] as String,
      daysLeft = (data['room'] as Map)['days_left'] as int,
      billsLeft = _vnd((data['room'] as Map)['bills_vnd']),
      left = _vnd((data['room'] as Map)['left_vnd']),
      perDay = _vnd((data['room'] as Map)['per_day_vnd']),
      month = data['month'] == null
          ? null
          : MonthExpectation(data['month'] as Map<String, dynamic>),
      bills = [
        for (final bill in (data['bills'] as List).cast<Map>())
          (
            title: (bill['label'] as String).isEmpty
                ? categories[bill['category']] ?? 'Khoản định kỳ'
                : bill['label'] as String,
            amount: _vnd(bill['amount_vnd']),
            due: parseDay(bill['due_date'] as String)!,
          ),
      ],
      uncategorized = data['uncategorized'] as int,
      alerts = data['alerts'] as int,
      billQuestions = data['bill_questions'] as int;

  final DateTime asOf;
  final String status;
  final int daysLeft;
  final BigInt billsLeft;
  final BigInt left;
  final BigInt perDay;
  final MonthExpectation? month;
  final List<({String title, BigInt amount, DateTime due})> bills;
  final int uncategorized;
  final int alerts;
  final int billQuestions;
}

/// One way to spend each month, from `/advice/savings`.
class SavingsOption {
  SavingsOption(Map<String, dynamic> data, Map<String, String> categories)
    : key = data['key'] as String,
      essential = data['essential_vnd'] as int,
      optional = data['optional_vnd'] as int,
      changes = [
        for (final row in (data['categories'] as List).cast<Map>())
          if (row['usual_vnd'] != row['planned_vnd'])
            (
              category: categories[row['category']] ?? '${row['category']}',
              usual: _vnd(row['usual_vnd']),
              planned: _vnd(row['planned_vnd']),
            ),
      ];

  final String key;
  final int essential;
  final int optional;
  final List<({String category, BigInt usual, BigInt planned})> changes;

  String get label => switch (key) {
    'keep' => 'Giữ nguyên',
    'balanced' => 'Vừa sức',
    _ => 'Như tháng tiết kiệm nhất',
  };
}

class SavingsAdvice {
  SavingsAdvice(Map<String, dynamic> data, Map<String, String> categories)
    : status = data['status'] as String,
      monthsUsed = data['months_used'] as int,
      monthsRequired = data['months_required'] as int,
      firstMonth = parseDay(data['first_month'] as String? ?? ''),
      lastMonth = parseDay(data['last_month'] as String? ?? ''),
      income = data['income_vnd'] as int,
      recommended = data['recommended'] as String?,
      options = [
        for (final row
            in (data['options'] as List).cast<Map<String, dynamic>>())
          SavingsOption(row, categories),
      ];

  final String status;
  final int monthsUsed;
  final int monthsRequired;
  final DateTime? firstMonth;
  final DateTime? lastMonth;
  final int income;
  final String? recommended;
  final List<SavingsOption> options;
  bool get ready => status == 'ready';
}

BigInt _vnd(Object? value) => BigInt.from((value as num).round());

Future<TodayAdvice> loadTodayAdvice(ApiRepository repository) async =>
    TodayAdvice(
      await repository.bankingRequest('GET', '/advice/today'),
      repository.categories,
    );

Future<SavingsAdvice> loadSavingsAdvice(ApiRepository repository) async =>
    SavingsAdvice(
      await repository.bankingRequest('GET', '/advice/savings'),
      repository.categories,
    );

/// The first card on the home screen: what is left to spend, what is due and
/// what is waiting for the owner.
class TodayCard extends StatelessWidget {
  const TodayCard({
    required this.advice,
    required this.openLedger,
    required this.openAlerts,
    required this.openSavings,
    required this.openForecast,
    super.key,
  });

  final TodayAdvice advice;
  final VoidCallback openLedger;
  final VoidCallback openAlerts;
  final VoidCallback openSavings;
  final VoidCallback openForecast;

  @override
  Widget build(BuildContext context) {
    final tasks = [
      if (advice.uncategorized > 0)
        (
          icon: Icons.sell_outlined,
          text: '${advice.uncategorized} giao dịch cần chọn danh mục',
          open: openLedger,
        ),
      if (advice.alerts > 0)
        (
          icon: Icons.notifications_none,
          text: '${advice.alerts} khoản chi khác thói quen',
          open: openAlerts,
        ),
      if (advice.billQuestions > 0)
        (
          icon: Icons.event_repeat_outlined,
          text: '${advice.billQuestions} khoản có thể là định kỳ',
          open: openAlerts,
        ),
    ];
    final muted = TextStyle(color: SomayColor.of(context).muted);
    return Panel(
      title: 'Hôm nay bạn nên biết',
      icon: Icons.today_outlined,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ResponsivePair(
            first: _room(context),
            second: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text('Đến hạn trong 7 ngày', style: muted),
                const SizedBox(height: SomayGap.line),
                if (advice.bills.isEmpty)
                  const Text('Không có khoản định kỳ nào.')
                else
                  for (final bill in advice.bills)
                    Padding(
                      padding: const EdgeInsets.only(bottom: SomayGap.line),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(
                            child: Text(
                              '${bill.title} · ${shortDate(bill.due)}',
                            ),
                          ),
                          const SizedBox(width: SomayGap.control),
                          Text(
                            money(bill.amount),
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                        ],
                      ),
                    ),
              ],
            ),
          ),
          if (advice.month case final month?
              when month.level != null && month.level != 'over') ...[
            const SizedBox(height: SomayGap.block),
            InformationPanel(
              title: month.title,
              message: 'Dự kiến cả tháng ${month.range}, ${month.chanceText}.',
              warning: month.warning,
              icon: month.warning
                  ? Icons.warning_amber_rounded
                  : Icons.calendar_month_outlined,
              action: OutlinedButton(
                onPressed: openForecast,
                child: const Text('Xem vì sao'),
              ),
            ),
          ],
          if (tasks.isNotEmpty) ...[
            const Divider(height: SomayGap.section + 8),
            Wrap(
              spacing: SomayGap.control,
              runSpacing: SomayGap.control,
              children: [
                for (final task in tasks)
                  OutlinedButton.icon(
                    onPressed: task.open,
                    icon: Icon(task.icon, size: 18),
                    label: Text(task.text),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  Widget _room(BuildContext context) {
    final palette = SomayColor.of(context);
    final muted = TextStyle(color: palette.muted);
    final reserved = advice.billsLeft > BigInt.zero
        ? ' Đã trừ ${money(advice.billsLeft)} khoản định kỳ chưa trả.'
        : '';
    final days = advice.daysLeft == 1
        ? 'Hôm nay là ngày cuối tháng'
        : 'Còn ${advice.daysLeft} ngày đến hết tháng ${advice.asOf.month}';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: switch (advice.status) {
        'ok' => [
          Text('Còn được tiêu mỗi ngày', style: muted),
          Text(
            money(advice.perDay),
            style: numberStyle(context, size: 30, color: palette.accent),
          ),
          const SizedBox(height: SomayGap.line),
          Text('$days, còn ${money(advice.left)}.$reserved', style: muted),
        ],
        'over' => [
          Text('Đã dùng hết ngân sách tháng này', style: muted),
          Text(
            'Vượt ${money(advice.left.abs())}',
            style: numberStyle(context, size: 30, color: palette.amber),
          ),
          const SizedBox(height: SomayGap.line),
          Text('$days.$reserved', style: muted),
        ],
        _ => [
          Text('Còn được tiêu mỗi ngày', style: muted),
          const SizedBox(height: SomayGap.line),
          const Text('Đặt ngân sách tháng để biết con số này.'),
          const SizedBox(height: SomayGap.control),
          FilledButton(
            onPressed: openSavings,
            child: const Text('Lập ngân sách'),
          ),
        ],
      },
    );
  }
}
