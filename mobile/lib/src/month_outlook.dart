import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'column_chart.dart';
import 'design.dart';
import 'finance.dart';

BigInt _vnd(Object? value) => BigInt.from((value as num).round());

/// Estimates are shown to the nearest thousand; exact digits would suggest false precision.
String _about(BigInt value) =>
    money((value + BigInt.from(500)) ~/ BigInt.from(1000) * BigInt.from(1000));

/// The total to expect at the end of this month and the chance of going over budget.
class MonthExpectation {
  MonthExpectation(Map<String, dynamic> data)
    : predicted = _vnd(data['predicted_vnd']),
      low = _vnd(data['low_vnd']),
      high = _vnd(data['high_vnd']),
      level = data['level'] as String?,
      chance = ((data['chance_over'] as num? ?? 0) * 100).round();

  final BigInt predicted;
  final BigInt low;
  final BigInt high;
  final String? level;
  final int chance;

  bool get warning => const ['over', 'likely', 'watch'].contains(level);

  String get title => switch (level) {
    'over' => 'Đã vượt ngân sách tháng này',
    'likely' => 'Nhiều khả năng vượt ngân sách tháng này',
    'watch' => 'Vẫn cần để ý ngân sách tháng này',
    'unsure' => 'Chưa rõ tháng này có vượt ngân sách không',
    'unlikely' => 'Nhiều khả năng trong ngân sách tháng này',
    _ => 'Tổng chi dự kiến cả tháng',
  };

  String get range => 'từ ${_about(low)} đến ${_about(high)}';
  String get chanceText =>
      'khả năng vượt ${level == 'watch' ? 'đã giảm còn ' : ''}khoảng $chance%';
}

class MonthReview {
  MonthReview(Map<String, dynamic> data)
    : month = parseDay(data['month'] as String)!,
      warnedOn = parseDay(data['warned_on'] as String? ?? ''),
      overOn = parseDay(data['over_on'] as String? ?? ''),
      result = data['result'] as String;

  final DateTime month;
  final DateTime? warnedOn;
  final DateTime? overOn;
  final String result;

  bool get right => result == 'warned' || result == 'calm';

  String get text {
    final name = 'Tháng ${month.month}';
    return switch (result) {
      'warned' =>
        '$name: báo từ ngày ${warnedOn!.day}, vượt thật ngày ${overOn!.day}.',
      'missed' => '$name: vượt ngày ${overOn!.day} nhưng không báo trước được.',
      'false_alarm' =>
        '$name: có báo từ ngày ${warnedOn!.day} nhưng cuối tháng không vượt.',
      _ => '$name: không báo và cũng không vượt.',
    };
  }
}

/// Everything from `/forecast/month`.
class MonthOutlook {
  MonthOutlook(Map<String, dynamic> data)
    : status = data['status'] as String,
      asOf = parseDay(data['as_of_date'] as String)!,
      budget = _vnd((data['room'] as Map)['budget_vnd']),
      spent = _vnd((data['room'] as Map)['spent_vnd']),
      bills = _vnd((data['room'] as Map)['bills_vnd']),
      perDay = _vnd((data['room'] as Map)['per_day_vnd']),
      daily = [for (final value in data['daily_vnd'] as List) _vnd(value)],
      usualByNow = _vnd(data['usual_by_now_vnd']),
      monthsUsed = data['months_used'] as int,
      expected = data['expected'] == null
          ? null
          : MonthExpectation(data['expected'] as Map<String, dynamic>),
      warnedOn = parseDay(data['warned_on'] as String? ?? ''),
      reviews = [
        for (final row
            in (data['reviews'] as List).cast<Map<String, dynamic>>())
          MonthReview(row),
      ];

  final String status;
  final DateTime asOf;
  final BigInt budget;
  final BigInt spent;
  final BigInt bills;
  final BigInt perDay;
  final List<BigInt> daily;
  final BigInt usualByNow;
  final int monthsUsed;
  final MonthExpectation? expected;
  final DateTime? warnedOn;
  final List<MonthReview> reviews;

  int get length => DateTime.utc(asOf.year, asOf.month + 1, 0).day;
}

/// The "end of this month" block on the forecast screen.
class MonthOutlookPanel extends StatefulWidget {
  const MonthOutlookPanel({
    required this.repository,
    required this.entries,
    this.onOpenWallets,
    super.key,
  });

  final ApiRepository repository;
  final List<Entry> entries;
  final VoidCallback? onOpenWallets;

  @override
  State<MonthOutlookPanel> createState() => _MonthOutlookPanelState();
}

class _MonthOutlookPanelState extends State<MonthOutlookPanel> {
  late Future<MonthOutlook> _outlook = _load();

  Future<MonthOutlook> _load() async => MonthOutlook(
    await widget.repository.bankingRequest('GET', '/forecast/month'),
  );

  @override
  void didUpdateWidget(MonthOutlookPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.entries, widget.entries)) _outlook = _load();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<MonthOutlook>(
    future: _outlook,
    builder: (context, snapshot) {
      if (snapshot.hasError) {
        return RetryPanel(retry: () => setState(() => _outlook = _load()));
      }
      final outlook = snapshot.data;
      if (outlook == null) return const LinearProgressIndicator();
      final expected = outlook.expected;
      if (expected == null) {
        return InformationPanel(
          title: 'Chưa ước tính được cuối tháng này',
          message: switch (outlook.status) {
            'short_history' =>
              'Cần ghi đủ ít nhất một tháng, từ ngày 1, để so với tháng này. '
                  'Trong Ví, đặt số dư đầu kỳ, hoặc xác nhận lịch sử nếu bạn đã ghi đủ từ trước.',
            'no_spending' =>
              'Các tháng trước chưa có khoản chi nào để so với tháng này.',
            _ => 'Mô hình chưa sẵn sàng. Các con số khác vẫn dùng được.',
          },
          icon: Icons.calendar_month_outlined,
          action:
              outlook.status == 'short_history' && widget.onOpenWallets != null
              ? OutlinedButton(
                  onPressed: widget.onOpenWallets,
                  child: const Text('Mở Ví'),
                )
              : null,
        );
      }
      return _panel(context, outlook, expected);
    },
  );

  Widget _panel(
    BuildContext context,
    MonthOutlook outlook,
    MonthExpectation expected,
  ) {
    final palette = SomayColor.of(context);
    final muted = TextStyle(color: palette.muted);
    final level = expected.level;
    return Panel(
      title: 'Cuối tháng này',
      icon: Icons.calendar_month_outlined,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ResponsivePair(
            first: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Dự kiến chi cả tháng ${outlook.asOf.month}',
                  style: muted,
                ),
                Text(
                  _about(expected.predicted),
                  style: numberStyle(context, size: 30, color: palette.accent),
                ),
                const SizedBox(height: SomayGap.line),
                Text('Có thể ${expected.range}.'),
                if (level != null) ...[
                  const SizedBox(height: SomayGap.field),
                  _verdict(context, outlook, expected),
                ],
              ],
            ),
            second: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _amount('Đã chi', money(outlook.spent)),
                _amount('Khoản định kỳ sắp tới', _about(outlook.bills)),
                _amount('Chi khác tới cuối tháng', _about(_others(outlook))),
                const SizedBox(height: SomayGap.line),
                Text(_comparison(outlook), style: muted),
              ],
            ),
          ),
          const SizedBox(height: SomayGap.section),
          MonthChart(outlook: outlook, expected: expected),
          if (outlook.reviews.isNotEmpty) ...[
            const Divider(height: SomayGap.section * 2),
            const Text(
              'Các tháng trước, hệ thống báo đúng không?',
              style: TextStyle(fontWeight: FontWeight.w700),
            ),
            for (final review in outlook.reviews)
              Padding(
                padding: const EdgeInsets.only(top: SomayGap.control),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Icon(
                      review.right
                          ? Icons.check_circle_outline
                          : Icons.error_outline,
                      size: 20,
                      color: review.right ? palette.accent : palette.amber,
                      semanticLabel: review.right ? 'Đúng' : 'Chưa đúng',
                    ),
                    const SizedBox(width: SomayGap.control),
                    Expanded(child: Text(review.text)),
                  ],
                ),
              ),
          ],
        ],
      ),
    );
  }

  /// What is left of the expected total after known spending and known bills.
  BigInt _others(MonthOutlook outlook) {
    final rest = outlook.expected!.predicted - outlook.spent - outlook.bills;
    return rest.isNegative ? BigInt.zero : rest;
  }

  Widget _amount(String label, String value) => Padding(
    padding: const EdgeInsets.only(bottom: SomayGap.control),
    child: Wrap(
      alignment: WrapAlignment.spaceBetween,
      spacing: SomayGap.control,
      children: [
        Text(label),
        Text(value, style: const TextStyle(fontWeight: FontWeight.w700)),
      ],
    ),
  );

  Widget _verdict(
    BuildContext context,
    MonthOutlook outlook,
    MonthExpectation expected,
  ) {
    final over = expected.level == 'over';
    final since = outlook.warnedOn;
    return InformationPanel(
      title: expected.title,
      message: [
        if (over)
          'Đã chi quá ${money(outlook.spent - outlook.budget)}.'
        else
          'Ngân sách ${money(outlook.budget)}, ${expected.chanceText}.',
        if (!over && outlook.perDay > BigInt.zero)
          'Để không vượt, chi thường ngày nên tối đa ${_about(outlook.perDay)} mỗi ngày.',
        if (expected.warning && since != null)
          'Hệ thống bắt đầu báo từ ngày ${since.day}.',
      ].join(' '),
      warning: expected.warning,
      icon: expected.warning
          ? Icons.warning_amber_rounded
          : expected.level == 'unsure'
          ? Icons.help_outline
          : Icons.check_circle_outline,
    );
  }

  String _comparison(MonthOutlook outlook) {
    final gap = outlook.spent - outlook.usualByNow;
    final source = outlook.monthsUsed == 1
        ? 'tháng trước'
        : 'trung bình ${outlook.monthsUsed} tháng trước';
    return gap == BigInt.zero
        ? 'Bằng cùng thời điểm $source.'
        : '${gap.isNegative ? 'Ít' : 'Nhiều'} hơn cùng thời điểm $source ${_about(gap.abs())}.';
  }
}

/// Spending so far, the expected range to the end of the month and the budget.
class MonthChart extends StatefulWidget {
  const MonthChart({required this.outlook, required this.expected, super.key});

  final MonthOutlook outlook;
  final MonthExpectation expected;

  @override
  State<MonthChart> createState() => _MonthChartState();
}

class _MonthChartState extends State<MonthChart> {
  static const _height = 190.0;
  int? _day;

  late List<BigInt> _total = _running();

  List<BigInt> _running() {
    var sum = BigInt.zero;
    return [for (final value in widget.outlook.daily) sum += value];
  }

  @override
  void didUpdateWidget(MonthChart oldWidget) {
    super.didUpdateWidget(oldWidget);
    _total = _running();
    _day = null;
  }

  void _point(Offset position, double width) {
    final days = widget.outlook.length;
    final day = (position.dx / width * (days - 1)).round() + 1;
    setState(() => _day = day.clamp(1, days));
  }

  String _reading() {
    final outlook = widget.outlook;
    final day = _day ?? outlook.asOf.day;
    final date = '$day/${outlook.asOf.month}';
    if (day <= _total.length) return '$date: đã chi ${money(_total[day - 1])}';
    final part = (day - _total.length) / (outlook.length - _total.length);
    BigInt at(BigInt end) =>
        outlook.spent + BigInt.from((end - outlook.spent).toDouble() * part);
    return '$date: dự kiến từ ${_about(at(widget.expected.low))} đến ${_about(at(widget.expected.high))}';
  }

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final outlook = widget.outlook;
    final expected = widget.expected;
    final highest = [
      outlook.budget,
      expected.high,
      outlook.spent,
      BigInt.one,
    ].reduce((a, b) => a > b ? a : b);
    final (step, ticks) = ColumnChart.scale(highest);
    final axis = TextStyle(
      fontSize: 11,
      color: palette.muted,
      fontWeight: FontWeight.w500,
    );
    Widget key(Widget mark, String label) => Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        SizedBox(width: 18, height: 10, child: mark),
        const SizedBox(width: 6),
        Flexible(child: Text(label, style: axis)),
      ],
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          spacing: 14,
          runSpacing: 6,
          children: [
            key(
              Center(child: Container(height: 2, color: palette.accent)),
              'Đã chi cộng dồn',
            ),
            if (_total.length < outlook.length)
              key(
                ColoredBox(color: palette.accent.withValues(alpha: .2)),
                'Khoảng dự kiến',
              ),
            if (outlook.budget > BigInt.zero)
              key(
                CustomPaint(painter: _DashPainter(palette.muted)),
                'Ngân sách ${money(outlook.budget)}',
              ),
          ],
        ),
        const SizedBox(height: SomayGap.control),
        Text(_reading(), style: const TextStyle(fontWeight: FontWeight.w700)),
        const SizedBox(height: SomayGap.control),
        Semantics(
          label:
              'Biểu đồ tháng ${outlook.asOf.month}: đã chi ${money(outlook.spent)}, '
              'dự kiến cuối tháng ${expected.range}'
              '${outlook.budget > BigInt.zero ? ', ngân sách ${money(outlook.budget)}' : ''}.',
          child: ExcludeSemantics(
            child: LayoutBuilder(
              builder: (context, bounds) => MouseRegion(
                onHover: (event) =>
                    _point(event.localPosition, bounds.maxWidth),
                onExit: (_) => setState(() => _day = null),
                child: GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onTapDown: (event) =>
                      _point(event.localPosition, bounds.maxWidth),
                  child: CustomPaint(
                    size: Size(bounds.maxWidth, _height),
                    painter: _MonthPainter(
                      total: [for (final value in _total) value.toDouble()],
                      days: outlook.length,
                      low: expected.low.toDouble(),
                      middle: expected.predicted.toDouble(),
                      high: expected.high.toDouble(),
                      budget: outlook.budget.toDouble(),
                      ceiling: step.toDouble() * ticks,
                      labels: [
                        for (var tick = 1; tick <= ticks; tick++)
                          ColumnChart.tickLabel(step * BigInt.from(tick)),
                      ],
                      selected: _day,
                      palette: palette,
                      style: DefaultTextStyle.of(context).style.merge(axis),
                      scaler: MediaQuery.textScalerOf(context),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
        const SizedBox(height: SomayGap.line),
        ExcludeSemantics(
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('1/${outlook.asOf.month}', style: axis),
              Text('${outlook.length}/${outlook.asOf.month}', style: axis),
            ],
          ),
        ),
      ],
    );
  }
}

void _dashes(Canvas canvas, double y, double width, Color color) {
  final paint = Paint()
    ..color = color
    ..strokeWidth = 1.5;
  for (var x = 0.0; x < width; x += 10) {
    canvas.drawLine(Offset(x, y), Offset(math.min(x + 6, width), y), paint);
  }
}

class _DashPainter extends CustomPainter {
  const _DashPainter(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) =>
      _dashes(canvas, size.height / 2, size.width, color);

  @override
  bool shouldRepaint(_DashPainter old) => color != old.color;
}

class _MonthPainter extends CustomPainter {
  const _MonthPainter({
    required this.total,
    required this.days,
    required this.low,
    required this.middle,
    required this.high,
    required this.budget,
    required this.ceiling,
    required this.labels,
    required this.selected,
    required this.palette,
    required this.style,
    required this.scaler,
  });

  final List<double> total;
  final int days;
  final double low;
  final double middle;
  final double high;
  final double budget;
  final double ceiling;
  final List<String> labels;
  final int? selected;
  final SomayColor palette;
  final TextStyle style;
  final TextScaler scaler;

  @override
  void paint(Canvas canvas, Size size) {
    Offset at(int day, double value) => Offset(
      size.width * (day - 1) / (days - 1),
      size.height * (1 - value / ceiling),
    );
    final grid = Paint()
      ..color = palette.line
      ..strokeWidth = 1;
    for (var tick = 0; tick <= labels.length; tick++) {
      final y = size.height * (1 - tick / labels.length);
      canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
    }
    final today = at(total.length, total.last);
    if (total.length < days) {
      canvas.drawPath(
        Path()..addPolygon([today, at(days, high), at(days, low)], true),
        Paint()..color = palette.accent.withValues(alpha: .2),
      );
      canvas.drawLine(
        today,
        at(days, middle),
        Paint()
          ..color = palette.accent.withValues(alpha: .6)
          ..strokeWidth = 1.5,
      );
    }
    if (budget > 0) {
      _dashes(canvas, at(1, budget).dy, size.width, palette.muted);
    }
    final line = Path();
    for (final (index, value) in total.indexed) {
      final point = at(index + 1, value);
      index == 0
          ? line.moveTo(point.dx, point.dy)
          : line.lineTo(point.dx, point.dy);
    }
    canvas.drawPath(
      line,
      Paint()
        ..color = palette.accent
        ..strokeWidth = 2
        ..style = PaintingStyle.stroke
        ..strokeJoin = StrokeJoin.round
        ..strokeCap = StrokeCap.round,
    );
    // Labels sit on the left, where spending is still low, just under their grid line.
    for (final (index, label) in labels.indexed) {
      final text = TextPainter(
        text: TextSpan(text: label, style: style),
        textDirection: TextDirection.ltr,
        textScaler: scaler,
      )..layout();
      final gridline = size.height * (1 - (index + 1) / labels.length);
      final limit = at(1, budget).dy;
      // The budget line would strike through the label: write it above instead.
      final struck =
          budget > 0 && limit > gridline && limit < gridline + text.height + 4;
      text.paint(
        canvas,
        Offset(0, struck ? gridline - text.height - 2 : gridline + 2),
      );
      text.dispose();
    }
    final day = selected;
    if (day != null) {
      canvas.drawLine(
        at(day, 0),
        at(day, ceiling),
        grid..color = palette.muted,
      );
    }
    final marked = day != null && day <= total.length
        ? at(day, total[day - 1])
        : today;
    canvas
      ..drawCircle(marked, 6, Paint()..color = palette.surface)
      ..drawCircle(marked, 4, Paint()..color = palette.accent);
  }

  @override
  bool shouldRepaint(_MonthPainter old) =>
      total != old.total ||
      selected != old.selected ||
      palette != old.palette ||
      high != old.high ||
      budget != old.budget ||
      scaler != old.scaler;
}
