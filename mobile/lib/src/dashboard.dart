import 'dart:collection';

import 'package:flutter/material.dart';

import 'advice.dart';
import 'app_repository.dart';
import 'assistant.dart';
import 'banking_screen.dart';
import 'column_chart.dart';
import 'design.dart';
import 'entry_amount.dart';
import 'finance.dart';
import 'risk_alerts.dart';

class DashboardScreen extends StatefulWidget {
  const DashboardScreen({
    required this.entries,
    required this.repository,
    required this.openLedger,
    required this.addEntry,
    this.openAlerts,
    this.risk,
    this.openRisk,
    this.openSavings,
    this.openForecast,
    this.openWallets,
    this.recordDraft,
    super.key,
  });

  final List<Entry> entries;
  final AppRepository repository;
  final VoidCallback openLedger;
  final VoidCallback addEntry;
  final VoidCallback? openAlerts;
  final RiskSummary? risk;
  final ValueChanged<RiskAlert>? openRisk;
  final VoidCallback? openSavings;
  final VoidCallback? openForecast;
  final VoidCallback? openWallets;
  final Future<bool> Function(Entry entry, {required bool edit})? recordDraft;

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  Period? _selected;
  Future<LedgerSummary?>? _stats;
  Future<Map<String, dynamic>>? _balances;
  Future<TodayAdvice>? _today;
  Period get _period => _selected ?? _defaultPeriod;

  void _loadStats() {
    if (!widget.repository.sample) _stats = widget.repository.stats(_period);
    final repository = widget.repository;
    if (repository is ApiRepository) {
      _balances = repository.bankingRequest('GET', '/balances');
      _today = loadTodayAdvice(repository);
    }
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
    final latest = utcDay(
      widget.entries.firstOrNull?.day ??
          DateTime.now().toUtc().add(const Duration(hours: 7)),
    );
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
      actions: ActionRow(
        primary: FilledButton.icon(
          onPressed: widget.addEntry,
          icon: const Icon(Icons.add, size: 20),
          label: const Text('Thêm giao dịch'),
        ),
        secondary: [
          if (_selected != null)
            TextButton(
              onPressed: () => _changePeriod(null),
              child: const Text('Về kỳ mặc định'),
            ),
          OutlinedButton.icon(
            onPressed: () => _choosePeriod(period),
            icon: const Icon(Icons.date_range_outlined, size: 18),
            label: Text(period.label),
          ),
        ],
      ),
      children: [
        if ((widget.risk, widget.openRisk) case (
          final risk?,
          final open?,
        ) when risk.pending.isNotEmpty)
          RiskBanner(summary: risk, open: open),
        if ((widget.repository, widget.recordDraft) case (
          final ApiRepository repository,
          final record?,
        ))
          AssistantCard(
            repository: repository,
            record: record,
            open: (screen) => switch (screen) {
              'wallets' => widget.openWallets,
              'forecast' => widget.openForecast,
              'alerts' => widget.openAlerts,
              'savings' => widget.openSavings,
              _ => widget.openLedger,
            }?.call(),
          ),
        if (_today != null)
          FutureBuilder<TodayAdvice>(
            future: _today,
            builder: (context, snapshot) {
              final advice = snapshot.data;
              if (advice != null) {
                return TodayCard(
                  advice: advice,
                  openLedger: widget.openLedger,
                  openAlerts: widget.openAlerts ?? () {},
                  openSavings: widget.openSavings ?? () {},
                  openForecast: widget.openForecast ?? () {},
                );
              }
              return snapshot.hasError
                  ? RetryPanel(retry: () => setState(_loadStats))
                  : const LinearProgressIndicator();
            },
          ),
        if (widget.repository.sample)
          _Overview(
            totals: LedgerSummary(current),
            hasEntries: current.isNotEmpty,
          )
        else
          FutureBuilder<LedgerSummary?>(
            future: _stats,
            builder: (context, snapshot) {
              if (snapshot.connectionState != ConnectionState.done) {
                return const Center(child: CircularProgressIndicator());
              }
              final totals = snapshot.data;
              return totals == null
                  ? RetryPanel(retry: () => setState(_loadStats))
                  : _Overview(totals: totals, hasEntries: current.isNotEmpty);
            },
          ),
        if (_balances != null)
          FutureBuilder<Map<String, dynamic>>(
            future: _balances,
            builder: (context, snapshot) => snapshot.hasError
                ? RetryPanel(retry: () => setState(_loadStats))
                : snapshot.data == null
                ? const LinearProgressIndicator()
                : BalancePanel(data: snapshot.data!),
          ),
        if (widget.entries.isNotEmpty) _recent(),
        if (widget.repository.sample)
          _details(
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
              final totals = snapshot.data;
              if (snapshot.connectionState != ConnectionState.done ||
                  totals == null) {
                return const SizedBox.shrink();
              }
              return _details(
                period,
                current,
                previous,
                totals,
                previousTotals,
              );
            },
          ),
      ],
    );
  }

  Widget _recent() {
    final recent =
        (widget.entries.toList()..sort((a, b) => b.day.compareTo(a.day)))
            .take(5)
            .toList();
    return Panel(
      title: 'Giao dịch gần đây',
      icon: Icons.receipt_long_outlined,
      trailing: TextButton(
        onPressed: widget.openLedger,
        child: const Text('Xem tất cả'),
      ),
      child: Column(
        children: [
          for (final (index, entry) in recent.indexed) ...[
            if (index > 0) const Divider(height: 1),
            _RecentEntry(
              entry: entry,
              category:
                  entry.customCategoryName ??
                  widget.repository.categories[entry.category] ??
                  entry.category,
            ),
          ],
        ],
      ),
    );
  }

  Widget _details(
    Period period,
    List<Entry> current,
    List<Entry> previous,
    LedgerSummary totals,
    LedgerSummary previousTotals,
  ) {
    final categories = totals.expenseByCategory.entries.toList()
      ..sort((a, b) => b.value.compareTo(a.value));
    final shares = Panel(
      title: 'Chi tiêu theo danh mục',
      icon: Icons.donut_large,
      child: categories.isEmpty
          ? const Text('Kỳ này chưa phát sinh khoản chi.')
          : Column(
              children: [
                for (final category in categories)
                  _CategoryShare(
                    label: category.key,
                    value: category.value,
                    ratio:
                        category.value.toDouble() / totals.expenses.toDouble(),
                  ),
              ],
            ),
    );

    final sections = <Widget>[
      if (current.isEmpty)
        InformationPanel(
          title: 'Chưa có dữ liệu trong kỳ',
          message: 'Nhập giao dịch tiền mặt hoặc kết nối SePay để xem tổng quan tài chính.',
          icon: Icons.receipt_long_outlined,
          action: OutlinedButton(
            onPressed: widget.openLedger,
            child: const Text('Mở Thu chi'),
          ),
        )
      else
        ResponsivePair(
          firstFlex: 3,
          secondFlex: 2,
          first: _WeeklyTrend(entries: current, period: period),
          second: shares,
        ),
      if (widget.entries.isNotEmpty) ...[
        if (current.isEmpty) shares,
        ResponsivePair(
          first: _CalendarComparison(
            entries: widget.entries,
            through: period.end,
          ),
          second: _PeriodComparison(
            current: totals,
            previous: previousTotals,
            previousPeriod: period.previous,
            hasPrevious: previous.isNotEmpty,
          ),
        ),
      ],
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (index, section) in sections.indexed) ...[
          if (index > 0) const SizedBox(height: SomayGap.block),
          section,
        ],
      ],
    );
  }
}

class _RecentEntry extends StatelessWidget {
  const _RecentEntry({required this.entry, required this.category});

  final Entry entry;
  final String category;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final (icon, color, background) = switch (entry.kind) {
      EntryKind.income => (
        Icons.south_west,
        palette.positive,
        palette.positiveWash,
      ),
      EntryKind.expense => (Icons.north_east, palette.rose, palette.roseWash),
      EntryKind.transfer => (Icons.swap_horiz, palette.accent, palette.wash),
    };
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: SomayGap.field),
      child: Row(
        children: [
          IconTile(icon, foreground: color, background: background),
          const SizedBox(width: SomayGap.field),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  category,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                Text(
                  dateLabel(entry.day),
                  style: TextStyle(color: palette.muted, fontSize: 13),
                ),
              ],
            ),
          ),
          const SizedBox(width: SomayGap.field),
          Expanded(child: EntryAmount(entry)),
        ],
      ),
    );
  }
}

class _Overview extends StatelessWidget {
  const _Overview({required this.totals, required this.hasEntries});

  final LedgerSummary totals;
  final bool hasEntries;

  @override
  Widget build(BuildContext context) {
    final balance = AccentPanel(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Text(
            'Chênh lệch thu − chi',
            style: TextStyle(color: Colors.white, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 6),
          Text(
            hasEntries ? money(totals.balance) : '—',
            style: numberStyle(
              context,
              size: 36,
              color: Colors.white,
            ).copyWith(fontWeight: FontWeight.w900),
          ),
        ],
      ),
    );
    final metrics = IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(
            child: _Metric(
              label: 'Tổng thu',
              value: hasEntries ? money(totals.income) : '—',
              icon: Icons.south_west,
              color: SomayColor.of(context).positive,
              background: SomayColor.of(context).positiveWash,
            ),
          ),
          const SizedBox(width: SomayGap.block),
          Expanded(
            child: _Metric(
              label: 'Tổng chi',
              value: hasEntries ? money(totals.expenses) : '—',
              icon: Icons.north_east,
              color: SomayColor.of(context).rose,
              background: SomayColor.of(context).roseWash,
            ),
          ),
        ],
      ),
    );
    return LayoutBuilder(
      builder: (context, bounds) {
        if (bounds.maxWidth >= 800) {
          return IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(flex: 5, child: balance),
                const SizedBox(width: SomayGap.block),
                Expanded(flex: 6, child: metrics),
              ],
            ),
          );
        }
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            balance,
            const SizedBox(height: SomayGap.block),
            metrics,
          ],
        );
      },
    );
  }
}

class _Metric extends StatelessWidget {
  const _Metric({
    required this.label,
    required this.value,
    required this.icon,
    required this.color,
    required this.background,
  });

  final String label;
  final String value;
  final IconData icon;
  final Color color;
  final Color background;

  @override
  Widget build(BuildContext context) => Panel(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Row(
          children: [
            IconTile(icon, foreground: color, background: background, size: 30),
            const SizedBox(width: SomayGap.control),
            Expanded(
              child: Text(
                label,
                style: TextStyle(color: SomayColor.of(context).muted),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        Text(value, style: numberStyle(context, size: 21)),
      ],
    ),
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
    padding: const EdgeInsets.only(bottom: SomayGap.block),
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
          backgroundColor: SomayColor.of(context).wash,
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
      icon: Icons.history,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            previousPeriod.label,
            style: TextStyle(color: SomayColor.of(context).muted),
          ),
          const SizedBox(height: SomayGap.field),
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
                color: delta > BigInt.zero
                    ? SomayColor.of(context).rose
                    : SomayColor.of(context).positive,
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
      icon: Icons.stacked_bar_chart,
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
            style: TextStyle(color: SomayColor.of(context).muted),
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
            series: [
              ChartSeries('Thu', SomayColor.of(context).positive),
              ChartSeries('Chi', SomayColor.of(context).accent),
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
                fontSize: 13,
                color: header
                    ? SomayColor.of(context).muted
                    : SomayColor.of(context).ink,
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
      border: TableBorder(
        horizontalInside: BorderSide(color: SomayColor.of(context).line),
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
      icon: Icons.bar_chart_outlined,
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
        series: [ChartSeries('Chi', SomayColor.of(context).accent)],
        emptyMessage: 'Chưa phát sinh chi trong các tuần hiển thị.',
      ),
    );
  }
}
