import 'dart:collection';

import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'banking_screen.dart';
import 'column_chart.dart';
import 'design.dart';
import 'finance.dart';

class DashboardScreen extends StatefulWidget {
  const DashboardScreen({
    required this.entries,
    required this.repository,
    required this.openLedger,
    required this.addEntry,
    super.key,
  });

  final List<Entry> entries;
  final AppRepository repository;
  final VoidCallback openLedger;
  final VoidCallback addEntry;

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  Period? _selected;
  Future<LedgerSummary?>? _stats;
  Future<Map<String, dynamic>>? _balances;
  Period get _period => _selected ?? _defaultPeriod;

  void _loadStats() {
    if (!widget.repository.sample) _stats = widget.repository.stats(_period);
    final repo = widget.repository;
    if (repo is ApiRepository)
      _balances = repo.bankingRequest('GET', '/balances');
  }

  @override
  void initState() {
    super.initState();
    _loadStats();
  }

  @override
  void didUpdateWidget(DashboardScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.entries, widget.entries)) _loadStats();
  }

  void _changePeriod(Period? period) => setState(() {
    _selected = period;
    _loadStats();
  });

  Period get _defaultPeriod {
    final latest = utcDay(widget.entries.firstOrNull?.day ?? DateTime.now());
    return Period(latest.subtract(const Duration(days: 30)), latest);
  }

  Future<void> _choosePeriod(Period current) async {
    final picked = await showDateRangePicker(
      context: context,
      firstDate: DateTime(1),
      lastDate: DateTime(9999, 12, 31),
      initialDateRange: DateTimeRange(start: current.start, end: current.end),
      helpText: 'Chọn kỳ thống kê',
    );
    if (picked != null && mounted)
      _changePeriod(Period(picked.start, picked.end));
  }

  @override
  Widget build(BuildContext context) {
    final period = _period;
    final current = widget.entries
        .where((item) => period.contains(item.day))
        .toList();
    final previous = widget.entries
        .where((item) => period.previous.contains(item.day))
        .toList();
    final previousTotals = LedgerSummary(previous);
    return ScreenContent(
      title: 'Tổng quan tài chính',
      description: 'Theo dõi chênh lệch thu chi và tiền đang đi đâu trong kỳ.',
      children: [
        if (_balances != null)
          FutureBuilder<Map<String, dynamic>>(
            future: _balances,
            builder: (context, snapshot) => snapshot.hasError
                ? RetryPanel(retry: () => setState(_loadStats))
                : snapshot.data == null
                ? const LinearProgressIndicator()
                : BalancePanel(data: snapshot.data!),
          ),
        Wrap(
          spacing: 12,
          runSpacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            OutlinedButton.icon(
              onPressed: () => _choosePeriod(period),
              icon: const Icon(Icons.date_range_outlined),
              label: Text(period.label),
            ),
            if (_selected != null)
              TextButton(
                onPressed: () => _changePeriod(null),
                child: const Text('Về kỳ mặc định'),
              ),
          ],
        ),
        const SizedBox(height: 16),
        if (widget.repository.sample)
          ..._summary(
            context,
            period,
            current,
            previous,
            LedgerSummary(current),
            previousTotals,
          )
        else
          FutureBuilder<LedgerSummary?>(
            future: _stats,
            builder: (context, snapshot) {
              if (snapshot.connectionState != ConnectionState.done) {
                return const Center(child: CircularProgressIndicator());
              }
              final totals = snapshot.data;
              if (totals == null)
                return RetryPanel(retry: () => setState(_loadStats));
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: _summary(
                  context,
                  period,
                  current,
                  previous,
                  totals,
                  previousTotals,
                ),
              );
            },
          ),
      ],
    );
  }

  List<Widget> _summary(
    BuildContext context,
    Period period,
    List<Entry> current,
    List<Entry> previous,
    LedgerSummary totals,
    LedgerSummary previousTotals,
  ) {
    final categories = totals.expenseByCategory.entries.toList()
      ..sort((a, b) => b.value.compareTo(a.value));
    return [
      _Overview(totals: totals, hasEntries: current.isNotEmpty),
      const SizedBox(height: 20),
      if (current.isEmpty)
        InformationPanel(
          title: 'Chưa có dữ liệu trong kỳ',
          message:
              'Nhập giao dịch tiền mặt hoặc kết nối SePay để xem tổng quan tài chính.',
          icon: Icons.receipt_long_outlined,
          action: Wrap(
            spacing: 10,
            runSpacing: 8,
            children: [
              FilledButton(
                onPressed: widget.addEntry,
                child: const Text('Thêm giao dịch'),
              ),
              OutlinedButton(
                onPressed: widget.openLedger,
                child: const Text('Mở Thu chi'),
              ),
            ],
          ),
        ),
      if (widget.entries.isNotEmpty) ...[
        if (current.isEmpty) const SizedBox(height: 16),
        ResponsivePair(
          firstFlex: 4,
          secondFlex: 3,
          first: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Panel(
                title: 'Chi tiêu theo danh mục',
                child: categories.isEmpty
                    ? const Text('Kỳ này chưa phát sinh khoản chi.')
                    : Column(
                        children: categories
                            .map(
                              (row) => _CategoryShare(
                                label: row.key,
                                value: row.value,
                                ratio:
                                    row.value.toDouble() /
                                    totals.expenses.toDouble(),
                              ),
                            )
                            .toList(),
                      ),
              ),
              const SizedBox(height: 16),
              _PeriodComparison(
                current: totals,
                previous: previousTotals,
                previousPeriod: period.previous,
                hasPrevious: previous.isNotEmpty,
              ),
            ],
          ),
          second: _CalendarComparison(
            entries: widget.entries,
            through: period.end,
          ),
        ),
        if (current.isNotEmpty) ...[
          const SizedBox(height: 16),
          _WeeklyTrend(entries: current, period: period),
        ],
      ],
    ];
  }
}

class _Overview extends StatelessWidget {
  const _Overview({required this.totals, required this.hasEntries});

  final LedgerSummary totals;
  final bool hasEntries;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Container(
        padding: const EdgeInsets.all(20),
        decoration: const BoxDecoration(
          color: SomayColor.deep,
          borderRadius: BorderRadius.vertical(top: Radius.circular(14)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Chênh lệch thu − chi',
              style: TextStyle(color: Color(0xFFC4DBD1)),
            ),
            const SizedBox(height: 8),
            Text(
              hasEntries ? money(totals.balance) : '—',
              style: numberStyle(context, size: 36, color: Colors.white),
            ),
            const SizedBox(height: 4),
            const Text(
              'Theo giao dịch trong kỳ',
              style: TextStyle(color: Color(0xFFC4DBD1)),
            ),
          ],
        ),
      ),
      Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: SomayColor.wash,
          border: Border.all(color: SomayColor.line),
          borderRadius: const BorderRadius.vertical(
            bottom: Radius.circular(14),
          ),
        ),
        child: Wrap(
          spacing: 48,
          runSpacing: 12,
          children: [
            _Metric(
              label: 'Tổng thu',
              value: hasEntries ? money(totals.income) : '—',
            ),
            _Metric(
              label: 'Tổng chi',
              value: hasEntries ? money(totals.expenses) : '—',
            ),
          ],
        ),
      ),
    ],
  );
}

class _Metric extends StatelessWidget {
  const _Metric({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    mainAxisSize: MainAxisSize.min,
    children: [
      Text(label, style: const TextStyle(color: SomayColor.muted)),
      Text(value, style: numberStyle(context, size: 20)),
    ],
  );
}

class _CategoryShare extends StatelessWidget {
  const _CategoryShare({
    required this.label,
    required this.value,
    required this.ratio,
  });
  final String label;
  final BigInt value;
  final double ratio;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          spacing: 8,
          children: [
            Text(label),
            Text(
              '${money(value)} · ${(ratio * 100).toStringAsFixed(1).replaceAll('.', ',')}%',
              style: numberStyle(context, size: 13),
            ),
          ],
        ),
        const SizedBox(height: 6),
        LinearProgressIndicator(
          value: ratio,
          minHeight: 5,
          borderRadius: BorderRadius.circular(4),
          backgroundColor: SomayColor.wash,
          semanticsLabel: label,
        ),
      ],
    ),
  );
}

class _PeriodComparison extends StatelessWidget {
  const _PeriodComparison({
    required this.current,
    required this.previous,
    required this.previousPeriod,
    required this.hasPrevious,
  });
  final LedgerSummary current;
  final LedgerSummary previous;
  final Period previousPeriod;
  final bool hasPrevious;

  @override
  Widget build(BuildContext context) {
    final delta = current.expenses - previous.expenses;
    final changes =
        current.expenseByCategory.entries
            .map(
              (row) => MapEntry(
                row.key,
                row.value -
                    (previous.expenseByCategory[row.key] ?? BigInt.zero),
              ),
            )
            .where((row) => row.value > BigInt.zero)
            .toList()
          ..sort((a, b) => b.value.compareTo(a.value));
    final largest = changes.firstOrNull;
    return Panel(
      title: 'So với khoảng ngày trước',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            previousPeriod.label,
            style: const TextStyle(color: SomayColor.muted),
          ),
          const SizedBox(height: 10),
          if (!hasPrevious)
            const Text('Chưa có giao dịch trong kỳ trước để đối chiếu.')
          else ...[
            Text('Chi kỳ trước ${money(previous.expenses)}'),
            const SizedBox(height: 6),
            Text(
              delta == BigInt.zero
                  ? 'Tổng chi bằng kỳ trước'
                  : '${delta.isNegative ? 'Giảm' : 'Tăng'} ${money(delta.abs())}',
              style: numberStyle(
                context,
                size: 19,
                color: delta > BigInt.zero ? SomayColor.rose : SomayColor.teal,
              ),
            ),
            const SizedBox(height: 6),
            Text(
              largest == null
                  ? 'Không có danh mục tăng chi.'
                  : '${largest.key} tăng nhiều nhất · +${money(largest.value)}',
            ),
          ],
        ],
      ),
    );
  }
}

class _CalendarComparison extends StatefulWidget {
  const _CalendarComparison({required this.entries, required this.through});

  final List<Entry> entries;
  final DateTime through;

  @override
  State<_CalendarComparison> createState() => _CalendarComparisonState();
}

class _CalendarComparisonState extends State<_CalendarComparison> {
  ComparisonUnit _unit = ComparisonUnit.week;

  @override
  Widget build(BuildContext context) {
    final periods = _unit.periodsEndingAt(widget.through);
    final prior = LedgerSummary(
      widget.entries.where((item) => periods.previous.contains(item.day)),
    );
    final active = LedgerSummary(
      widget.entries.where((item) => periods.current.contains(item.day)),
    );

    return Panel(
      title: 'So sánh thu và chi',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Align(
            alignment: Alignment.centerLeft,
            child: SegmentedButton<ComparisonUnit>(
              segments: [
                for (final unit in ComparisonUnit.values)
                  ButtonSegment(value: unit, label: Text(unit.label)),
              ],
              selected: {_unit},
              showSelectedIcon: false,
              onSelectionChanged: (selection) =>
                  setState(() => _unit = selection.single),
            ),
          ),
          const SizedBox(height: 12),
          Text('Kỳ này · ${periods.current.label}'),
          Text(
            'Kỳ trước · ${periods.previous.label}',
            style: const TextStyle(color: SomayColor.muted),
          ),
          const SizedBox(height: 16),
          ColumnChart(
            groups: [
              ChartGroup('Kỳ trước', periods.previous, [
                prior.income,
                prior.expenses,
              ]),
              ChartGroup('Kỳ này', periods.current, [
                active.income,
                active.expenses,
              ]),
            ],
            series: const [
              ChartSeries('Thu', Color(0xFF5C5153)),
              ChartSeries('Chi', Color(0xFFA1263D)),
            ],
            emptyMessage: 'Chưa phát sinh thu hoặc chi trong hai kỳ này.',
          ),
          const SizedBox(height: 12),
          _ComparisonAmounts(prior: prior, active: active),
        ],
      ),
    );
  }
}

class _ComparisonAmounts extends StatelessWidget {
  const _ComparisonAmounts({required this.prior, required this.active});

  final LedgerSummary prior;
  final LedgerSummary active;

  @override
  Widget build(BuildContext context) {
    TableRow row(List<String> values, {bool header = false}) => TableRow(
      children: [
        for (var index = 0; index < values.length; index++)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 2),
            child: Text(
              values[index],
              textAlign: index == 0 ? TextAlign.start : TextAlign.end,
              style: TextStyle(
                fontSize: 11,
                color: header ? SomayColor.muted : SomayColor.ink,
                fontWeight: header ? FontWeight.w700 : FontWeight.w500,
              ),
            ),
          ),
      ],
    );

    final rows = [
      ('Thu', prior.income, active.income),
      ('Chi', prior.expenses, active.expenses),
      ('Chênh lệch', prior.balance, active.balance),
    ];
    return Table(
      border: const TableBorder(
        horizontalInside: BorderSide(color: SomayColor.line),
      ),
      children: [
        row(['VND', 'Kỳ trước', 'Kỳ này', 'Thay đổi'], header: true),
        for (final (label, before, now) in rows)
          row([
            label,
            digitsVnd(before),
            digitsVnd(now),
            digitsVnd(now - before),
          ]),
      ],
    );
  }
}

class _WeeklyTrend extends StatelessWidget {
  const _WeeklyTrend({required this.entries, required this.period});
  final List<Entry> entries;
  final Period period;

  @override
  Widget build(BuildContext context) {
    final endWeek = weekStart(period.end);
    final firstWeek = weekStart(period.start);
    final limit = endWeek.subtract(const Duration(days: 49));
    final startWeek = firstWeek.isBefore(limit) ? limit : firstWeek;
    final totals = <DateTime, BigInt>{
      for (
        var day = startWeek;
        !day.isAfter(endWeek);
        day = day.add(const Duration(days: 7))
      )
        day: BigInt.zero,
    };
    for (final entry in entries.where(
      (entry) => entry.kind == EntryKind.expense,
    )) {
      final week = weekStart(entry.day);
      final current = totals[week];
      if (current != null) totals[week] = current + BigInt.from(entry.amount);
    }
    return Panel(
      title: firstWeek.isBefore(limit)
          ? 'Chi tiêu 8 tuần gần nhất trong kỳ'
          : 'Xu hướng chi theo tuần',
      child: ColumnChart(
        groups: totals.entries.map((row) {
          final from = row.key.isBefore(period.start) ? period.start : row.key;
          final sunday = row.key.add(const Duration(days: 6));
          final to = sunday.isAfter(period.end) ? period.end : sunday;
          return ChartGroup(shortDate(from), Period(from, to), [row.value]);
        }).toList(),
        series: const [ChartSeries('Chi', Color(0xFFA1263D))],
        emptyMessage: 'Chưa phát sinh chi trong các tuần hiển thị.',
      ),
    );
  }
}
