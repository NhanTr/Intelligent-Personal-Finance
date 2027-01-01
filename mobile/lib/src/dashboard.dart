import 'package:flutter/material.dart';

import 'advice.dart';
import 'app_repository.dart';
import 'assistant.dart';
import 'column_chart.dart';
import 'dashboard_charts.dart';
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
    this.openLedgerForPeriod,
    this.openNeedsReview,
    this.openAlerts,
    this.risk,
    this.openRisk,
    this.openRecurringAlerts,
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
  final void Function(Period? period)? openLedgerForPeriod;
  final VoidCallback? openNeedsReview;
  final VoidCallback? openAlerts;
  final RiskSummary? risk;
  final ValueChanged<RiskAlert>? openRisk;
  final VoidCallback? openRecurringAlerts;
  final VoidCallback? openSavings;
  final VoidCallback? openForecast;
  final VoidCallback? openWallets;
  final Future<bool> Function(Entry entry, {required bool edit})? recordDraft;

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  Period? _selected;
  LedgerSummary? _statsData;
  List<Entry>? _statsEntries;
  Period? _statsPeriod;
  bool _statsLoading = false;
  bool _statsError = false;
  bool _statsRefreshFailed = false;
  Map<String, dynamic>? _balancesData;
  bool _balancesError = false;
  TodayAdvice? _todayData;
  bool _todayError = false;
  BigInt? _weeklyBudget;
  bool _categoriesExpanded = false;
  bool _balanceExpanded = false;
  bool _billsExpanded = false;
  int _loadGen = 0;
  Period get _period => _selected ?? _defaultPeriod;

  void _loadStats({bool resetPeriod = false}) {
    final gen = ++_loadGen;
    final period = _period;
    final entriesSnapshot = widget.entries;
    if (resetPeriod) {
      _statsData = null;
      _statsEntries = null;
      _statsPeriod = null;
      _statsError = false;
      _statsRefreshFailed = false;
      _statsLoading = !widget.repository.sample;
    } else if (!widget.repository.sample && _statsData == null) {
      _statsLoading = true;
      _statsError = false;
      _statsRefreshFailed = false;
    }
    if (!widget.repository.sample) {
      widget.repository
          .stats(period)
          .then((result) {
            if (!mounted || gen != _loadGen) return;
            setState(() {
              if (result != null) {
                _statsData = result;
                _statsEntries = entriesSnapshot;
                _statsPeriod = period;
                _statsError = false;
                _statsRefreshFailed = false;
              } else if (_statsData == null) {
                _statsError = true;
              } else {
                _statsRefreshFailed = true;
              }
              _statsLoading = false;
            });
          })
          .catchError((Object _) {
            if (!mounted || gen != _loadGen) return;
            setState(() {
              if (_statsData == null) {
                _statsError = true;
              } else {
                _statsRefreshFailed = true;
              }
              _statsLoading = false;
            });
          });
    }
    final repository = widget.repository;
    if (repository is ApiRepository) {
      if (_balancesData == null) _balancesError = false;
      repository
          .bankingRequest('GET', '/balances')
          .then((data) {
            if (!mounted || gen != _loadGen) return;
            setState(() {
              _balancesData = data;
              _balancesError = false;
            });
          })
          .catchError((Object _) {
            if (!mounted || gen != _loadGen) return;
            if (_balancesData == null) setState(() => _balancesError = true);
          });
      if (_todayData == null) _todayError = false;
      loadTodayAdvice(repository)
          .then((advice) {
            if (!mounted || gen != _loadGen) return;
            setState(() {
              _todayData = advice;
              _todayError = false;
            });
          })
          .catchError((Object _) {
            if (!mounted || gen != _loadGen) return;
            if (_todayData == null) setState(() => _todayError = true);
          });
      repository
          .budget()
          .then((amounts) {
            if (!mounted || gen != _loadGen || amounts == null || amounts.length < 5) {
              return;
            }
            final monthly = BigInt.from(amounts[3] + amounts[4]);
            final weekly = monthly > BigInt.zero
                ? (monthly * BigInt.from(7)) ~/ BigInt.from(30)
                : null;
            if (weekly != _weeklyBudget) setState(() => _weeklyBudget = weekly);
          })
          .catchError((Object _) {
            // Optional budget reference line never blocks the dashboard.
          });
    }
  }

  @override
  void initState() {
    super.initState();
    _loadStats(resetPeriod: true);
  }

  @override
  void didUpdateWidget(DashboardScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.entries, widget.entries)) {
      _loadStats(resetPeriod: false);
    }
  }

  void _changePeriod(Period? period) => setState(() {
    _selected = period;
    _loadStats(resetPeriod: true);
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
    if (picked != null && mounted) {
      _changePeriod(Period(picked.start, picked.end));
    }
  }

  @override
  Widget build(BuildContext context) {
    final period = widget.repository.sample
        ? _period
        : (_statsPeriod ?? _period);
    final displayEntries = widget.repository.sample
        ? widget.entries
        : (_statsEntries ?? widget.entries);
    final current = displayEntries
        .where((item) => period.contains(item.day))
        .toList();
    final previous = displayEntries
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
        if (widget.repository.sample)
          _buildOverviewBody(
            period: period,
            displayEntries: displayEntries,
            current: current,
            previous: previous,
            totals: LedgerSummary(current),
            previousTotals: previousTotals,
          )
        else if (_statsData == null && _statsLoading)
          const Center(child: CircularProgressIndicator())
        else if (_statsData == null && _statsError)
          RetryPanel(retry: () => setState(() => _loadStats(resetPeriod: true)))
        else if (_statsData != null)
          _buildOverviewBody(
            period: period,
            displayEntries: displayEntries,
            current: current,
            previous: previous,
            totals: _statsData!,
            previousTotals: previousTotals,
          )
        else
          const Center(child: CircularProgressIndicator()),
      ],
    );
  }

  Widget _buildOverviewBody({
    required Period period,
    required List<Entry> displayEntries,
    required List<Entry> current,
    required List<Entry> previous,
    required LedgerSummary totals,
    required LedgerSummary previousTotals,
  }) {
    final categories = totals.expenseByCategory.entries.toList()
      ..sort((a, b) => b.value.compareTo(a.value));
    final canExpandCategories = categories.length > 4;

    final spendingCard = current.isEmpty
        ? InformationPanel(
            title: 'Chưa có dữ liệu trong kỳ',
            message:
                'Nhập giao dịch tiền mặt hoặc kết nối SePay để xem tổng quan tài chính.',
            icon: Icons.receipt_long_outlined,
            action: OutlinedButton(
              onPressed: widget.openLedger,
              child: const Text('Mở Thu chi'),
            ),
          )
        : _SpendingTrendCard(
            allEntries: displayEntries,
            period: period,
            totals: totals,
            previous: previousTotals,
            hasPrevious: previous.isNotEmpty,
            weeklyBudget: _weeklyBudget,
          );

    final largeText = MediaQuery.textScalerOf(context).scale(14) > 18;
    final categoryToggle = canExpandCategories
        ? TextButton(
            onPressed: () =>
                setState(() => _categoriesExpanded = !_categoriesExpanded),
            child: Text(_categoriesExpanded ? 'Thu gọn' : 'Xem tất cả ›'),
          )
        : null;

    final categoryCard = Panel(
      title: 'Chi theo danh mục',
      icon: Icons.donut_large,
      trailing: largeText ? null : categoryToggle,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          CategoryDonutChart(
            categories: categories,
            totalExpenses: totals.expenses,
            expanded: _categoriesExpanded,
            emptyMessage: 'Kỳ này chưa phát sinh khoản chi.',
          ),
          if (largeText && categoryToggle != null) ...[
            const SizedBox(height: SomayGap.control),
            Align(alignment: Alignment.centerLeft, child: categoryToggle),
          ],
        ],
      ),
    );

    final summaryCard = _OverviewSummaryCard(
      totals: totals,
      hasEntries: current.isNotEmpty,
    );

    final recentList =
        ((current.isNotEmpty ? current : displayEntries).toList()
              ..sort((a, b) => b.day.compareTo(a.day)))
            .take(5)
            .toList();

    final recentAction = TextButton(
      onPressed: () =>
          (widget.openLedgerForPeriod ?? (_) => widget.openLedger())(
            current.isNotEmpty ? period : null,
          ),
      child: const Text('Xem tất cả ›'),
    );

    final recentCard = displayEntries.isEmpty
        ? null
        : Panel(
            title: current.isNotEmpty
                ? 'Giao dịch trong kỳ'
                : 'Giao dịch gần đây',
            icon: Icons.swap_horiz_rounded,
            trailing: largeText ? null : recentAction,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final (index, entry) in recentList.indexed) ...[
                  if (index > 0)
                    Divider(height: 1, color: SomayColor.of(context).line),
                  _RecentEntry(
                    entry: entry,
                    category:
                        entry.customCategoryName ??
                        widget.repository.categories[entry.category] ??
                        entry.category,
                  ),
                ],
                if (largeText) ...[
                  const SizedBox(height: SomayGap.control),
                  Align(alignment: Alignment.centerLeft, child: recentAction),
                ],
              ],
            ),
          );

    final isApi = widget.repository is ApiRepository;
    final attentionCard = !isApi
        ? null
        : _todayData != null
        ? _AttentionCard(
            advice: _todayData!,
            billsExpanded: _billsExpanded,
            onToggleBills: () =>
                setState(() => _billsExpanded = !_billsExpanded),
            openLedger: widget.openLedger,
            openNeedsReview: widget.openNeedsReview ?? widget.openLedger,
            openAlerts: widget.openAlerts ?? () {},
            openRecurringAlerts:
                widget.openRecurringAlerts ?? widget.openAlerts ?? () {},
            openSavings: widget.openSavings ?? () {},
            openForecast: widget.openForecast ?? () {},
          )
        : _todayError
        ? RetryPanel(retry: () => setState(() => _loadStats(resetPeriod: false)))
        : const LinearProgressIndicator();

    final balanceBar = !isApi
        ? null
        : _balancesData != null
        ? _CurrentBalanceBar(
            data: _balancesData!,
            expanded: _balanceExpanded,
            onToggle: () =>
                setState(() => _balanceExpanded = !_balanceExpanded),
          )
        : _balancesError
        ? RetryPanel(retry: () => setState(() => _loadStats(resetPeriod: false)))
        : const LinearProgressIndicator();

    final blocks = <Widget>[
      if (_statsRefreshFailed)
        Panel(
          child: Wrap(
            spacing: SomayGap.field,
            runSpacing: SomayGap.control,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Icon(
                Icons.cloud_off_outlined,
                size: 18,
                color: SomayColor.of(context).amber,
              ),
              Text(
                'Chưa cập nhật được thống kê mới nhất. Đang hiển thị số liệu đồng bộ gần nhất.',
                style: TextStyle(
                  fontSize: 13,
                  color: SomayColor.of(context).ink,
                ),
              ),
              OutlinedButton(
                onPressed: () =>
                    setState(() => _loadStats(resetPeriod: false)),
                child: const Text('Thử lại'),
              ),
            ],
          ),
        ),
      ResponsivePair(
        firstFlex: 11,
        secondFlex: 10,
        first: spendingCard,
        second: categoryCard,
      ),
      if (recentCard != null)
        ResponsivePair(first: summaryCard, second: recentCard)
      else
        summaryCard,
      ?attentionCard,
      ?balanceBar,
      if (displayEntries.isNotEmpty)
        _CalendarComparison(entries: displayEntries, through: period.end),
    ];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final (index, block) in blocks.indexed) ...[
          if (index > 0) const SizedBox(height: SomayGap.block),
          block,
        ],
      ],
    );
  }
}

class _SpendingTrendCard extends StatelessWidget {
  const _SpendingTrendCard({
    required this.allEntries,
    required this.period,
    required this.totals,
    required this.previous,
    required this.hasPrevious,
    this.weeklyBudget,
  });

  final List<Entry> allEntries;
  final Period period;
  final LedgerSummary totals;
  final LedgerSummary previous;
  final bool hasPrevious;
  final BigInt? weeklyBudget;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final endWeek = weekStart(period.end);
    final periodFirstWeek = weekStart(period.start);
    final capStart = endWeek.subtract(const Duration(days: 7 * 25)); // up to 26 weeks
    final truncatedToCap = periodFirstWeek.isBefore(capStart);
    final startWeek = truncatedToCap ? capStart : periodFirstWeek;

    final periodExpenses = allEntries.where(
      (entry) =>
          entry.kind == EntryKind.expense && period.contains(entry.day),
    );

    final weekTotals = <DateTime, BigInt>{
      for (
        var day = startWeek;
        !day.isAfter(endWeek);
        day = day.add(const Duration(days: 7))
      )
        day: BigInt.zero,
    };
    for (final entry in periodExpenses) {
      final week = weekStart(entry.day);
      final current = weekTotals[week];
      if (current != null) {
        weekTotals[week] = current + BigInt.from(entry.amount);
      }
    }

    final delta = totals.expenses - previous.expenses;
    final hasBaseline = hasPrevious && previous.expenses > BigInt.zero;
    final pct = hasBaseline
        ? delta.toDouble() / previous.expenses.toDouble() * 100
        : 0.0;
    final arrow = delta.isNegative ? '↓' : delta > BigInt.zero ? '↑' : '';

    final largeText = MediaQuery.textScalerOf(context).scale(14) > 18;
    final rangeLabel = Text(
      truncatedToCap
          ? '26 tuần gần nhất'
          : weekTotals.length > 5
          ? '5 tuần / lần'
          : 'Theo tuần',
      style: TextStyle(
        fontSize: 12.5,
        color: palette.accent,
        fontWeight: FontWeight.w700,
      ),
    );

    return Panel(
      icon: Icons.show_chart_rounded,
      title: 'Chi tiêu trong kỳ',
      trailing: largeText ? null : rangeLabel,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (largeText) ...[
            rangeLabel,
            const SizedBox(height: 4),
          ],
          Align(
            alignment: Alignment.centerLeft,
            child: FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              child: Text(
                money(totals.expenses),
                style: numberStyle(context, size: 28, color: palette.ink),
              ),
            ),
          ),
          const SizedBox(height: 6),
          if (!hasPrevious)
            Text(
              'Chưa có giao dịch trong kỳ trước để đối chiếu.',
              style: TextStyle(fontSize: 13, color: palette.muted),
            )
          else if (hasBaseline)
            Wrap(
              spacing: 8,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                DeltaBadge(
                  label:
                      '${arrow.isEmpty ? '' : '$arrow '}'
                      '${pct.abs().toStringAsFixed(1).replaceAll('.', ',')}%',
                  tone: delta == BigInt.zero
                      ? DeltaTone.neutral
                      : delta.isNegative
                      ? DeltaTone.positive
                      : DeltaTone.negative,
                ),
                Text(
                  'so với kỳ trước',
                  style: TextStyle(fontSize: 13, color: palette.muted),
                ),
              ],
            )
          else
            Text(
              'Chi kỳ trước ${money(previous.expenses)}',
              style: TextStyle(fontSize: 13, color: palette.muted),
            ),
          const SizedBox(height: 12),
          if (truncatedToCap) ...[
            Text(
              'Biểu đồ hiển thị 26 tuần gần nhất (${shortDate(startWeek)} – ${shortDate(period.end)})',
              style: TextStyle(fontSize: 12, color: palette.muted),
            ),
            const SizedBox(height: 8),
          ],
          AreaTrendChart(
            groups: weekTotals.entries.map((row) {
              final from = row.key.isBefore(period.start)
                  ? period.start
                  : row.key;
              final sunday = row.key.add(const Duration(days: 6));
              final to = sunday.isAfter(period.end) ? period.end : sunday;
              return ChartGroup(shortDate(from), Period(from, to), [row.value]);
            }).toList(),
            budgetReference: weeklyBudget,
            lineColor: palette.accent,
            emptyMessage: 'Kỳ này chưa phát sinh khoản chi.',
          ),
        ],
      ),
    );
  }
}

class _OverviewSummaryCard extends StatelessWidget {
  const _OverviewSummaryCard({required this.totals, required this.hasEntries});

  final LedgerSummary totals;
  final bool hasEntries;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final balanceColor = !hasEntries || totals.balance == BigInt.zero
        ? palette.muted
        : totals.balance.isNegative
        ? palette.rose
        : palette.accent;

    return Panel(
      title: 'Thu chi trong kỳ',
      icon: Icons.payments_outlined,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _SummaryLine(
            icon: Icons.north_east,
            iconColor: palette.positive,
            iconBackground: palette.positiveWash,
            label: 'Tổng thu',
            value: hasEntries ? money(totals.income) : '—',
            valueColor: palette.ink,
          ),
          const SizedBox(height: SomayGap.field),
          _SummaryLine(
            icon: Icons.south_west,
            iconColor: palette.rose,
            iconBackground: palette.roseWash,
            label: 'Tổng chi',
            value: hasEntries ? money(totals.expenses) : '—',
            valueColor: palette.rose,
          ),
          const SizedBox(height: SomayGap.field),
          Divider(height: 1, color: palette.line),
          const SizedBox(height: SomayGap.field),
          Row(
            children: [
              Expanded(
                child: Text(
                  'Chênh lệch',
                  style: TextStyle(
                    fontSize: 15,
                    color: palette.ink,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              const SizedBox(width: SomayGap.field),
              Flexible(
                child: Text(
                  hasEntries ? money(totals.balance) : '—',
                  textAlign: TextAlign.end,
                  style: numberStyle(context, size: 18, color: balanceColor),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _SummaryLine extends StatelessWidget {
  const _SummaryLine({
    required this.icon,
    required this.iconColor,
    required this.iconBackground,
    required this.label,
    required this.value,
    required this.valueColor,
  });

  final IconData icon;
  final Color iconColor;
  final Color iconBackground;
  final String label;
  final String value;
  final Color valueColor;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      IconTile(icon, foreground: iconColor, background: iconBackground, size: 32),
      const SizedBox(width: SomayGap.field),
      Expanded(
        child: Text(
          label,
          style: TextStyle(
            fontSize: 14,
            color: SomayColor.of(context).muted,
            fontWeight: FontWeight.w500,
          ),
        ),
      ),
      const SizedBox(width: SomayGap.field),
      Flexible(
        child: Text(
          value,
          textAlign: TextAlign.end,
          style: numberStyle(context, size: 16, color: valueColor),
        ),
      ),
    ],
  );
}

class _RecentEntry extends StatelessWidget {
  const _RecentEntry({required this.entry, required this.category});

  final Entry entry;
  final String category;

  (IconData, Color, Color) _visual(BuildContext context) {
    final p = SomayColor.of(context);
    final isDark = Theme.of(context).brightness == Brightness.dark;
    if (entry.kind == EntryKind.income) {
      return (Icons.south_west, p.positive, p.positiveWash);
    }
    if (entry.kind == EntryKind.transfer) {
      return (Icons.swap_horiz, p.accent, p.wash);
    }
    return switch (entry.category) {
      'food' => (
        Icons.restaurant_outlined,
        p.positive,
        p.positiveWash,
      ),
      'transport' => (Icons.directions_car_outlined, p.accent, p.wash),
      'housing' => (
        Icons.home_outlined,
        isDark ? const Color(0xFFD5E2F8) : p.ink,
        isDark ? const Color(0xFF23324B) : const Color(0xFFEDF1F7),
      ),
      'utilities' => (Icons.bolt_outlined, p.amber, p.amberWash),
      'shopping' => (Icons.shopping_bag_outlined, p.rose, p.roseWash),
      'health' => (Icons.favorite_border, p.rose, p.roseWash),
      'entertainment' => (
        Icons.movie_outlined,
        isDark ? const Color(0xFFC4B5FD) : const Color(0xFF6D28D9),
        isDark ? const Color(0xFF2D2546) : const Color(0xFFF3EEFF),
      ),
      'education' => (Icons.school_outlined, p.accent, p.wash),
      _ => (Icons.north_east, p.rose, p.roseWash),
    };
  }

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final (icon, color, background) = _visual(context);
    final note = entry.note.trim();
    final hasNote = note.isNotEmpty;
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
                  hasNote ? note : category,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                Text(
                  hasNote ? category : dateLabel(entry.day),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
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

class _AttentionCard extends StatelessWidget {
  const _AttentionCard({
    required this.advice,
    required this.billsExpanded,
    required this.onToggleBills,
    required this.openLedger,
    required this.openNeedsReview,
    required this.openAlerts,
    required this.openRecurringAlerts,
    required this.openSavings,
    required this.openForecast,
  });

  final TodayAdvice advice;
  final bool billsExpanded;
  final VoidCallback onToggleBills;
  final VoidCallback openLedger;
  final VoidCallback openNeedsReview;
  final VoidCallback openAlerts;
  final VoidCallback openRecurringAlerts;
  final VoidCallback openSavings;
  final VoidCallback openForecast;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final rows = <Widget>[];
    final visibleBills = billsExpanded
        ? advice.bills
        : advice.bills.take(2).toList();

    for (final bill in visibleBills) {
      rows.add(
        _AttentionRow(
          icon: Icons.calendar_today_outlined,
          iconColor: palette.accent,
          label: '${bill.title} · ${shortDate(bill.due)}',
          trailing: Text(
            money(bill.amount),
            style: numberStyle(context, size: 14, color: palette.ink),
          ),
        ),
      );
    }

    if (advice.bills.length > 2) {
      rows.add(
        _AttentionRow(
          icon: billsExpanded
              ? Icons.expand_less_rounded
              : Icons.expand_more_rounded,
          iconColor: palette.accent,
          label: billsExpanded
              ? 'Thu gọn khoản sắp đến hạn'
              : 'Xem tất cả ${advice.bills.length} khoản sắp đến hạn (+${advice.bills.length - 2})',
          onTap: onToggleBills,
        ),
      );
    }

    if (advice.alerts > 0) {
      rows.add(
        _AttentionRow(
          icon: Icons.notifications_none_rounded,
          iconColor: palette.amber,
          label: '${advice.alerts} khoản chi khác thói quen',
          onTap: openAlerts,
        ),
      );
    }

    if (advice.uncategorized > 0) {
      rows.add(
        _AttentionRow(
          icon: Icons.local_offer_outlined,
          iconColor: palette.accent,
          label: '${advice.uncategorized} giao dịch cần phân loại',
          onTap: openNeedsReview,
        ),
      );
    }

    if (advice.billQuestions > 0) {
      rows.add(
        _AttentionRow(
          icon: Icons.event_repeat_outlined,
          iconColor: palette.accent,
          label: '${advice.billQuestions} khoản có thể là định kỳ',
          onTap: openRecurringAlerts,
        ),
      );
    }

    final monthCard = switch (advice.month) {
      final month? when month.level != null && month.level != 'over' =>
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
      _ => null,
    };

    if (advice.status == 'not_configured') {
      rows.add(
        _AttentionRow(
          icon: Icons.savings_outlined,
          iconColor: palette.positive,
          label: 'Đặt ngân sách tháng để biết hạn mức/ngày',
          onTap: openSavings,
        ),
      );
    } else if (advice.status == 'ok') {
      rows.add(
        _AttentionRow(
          icon: Icons.check_circle_outline,
          iconColor: palette.positive,
          label: 'Còn được tiêu mỗi ngày',
          trailing: Text(
            money(advice.perDay),
            style: numberStyle(context, size: 14, color: palette.positive),
          ),
        ),
      );
    } else if (advice.status == 'over') {
      rows.add(
        _AttentionRow(
          icon: Icons.warning_amber_rounded,
          iconColor: palette.rose,
          label: 'Vượt ngân sách tháng',
          trailing: Text(
            money(advice.left.abs()),
            style: numberStyle(context, size: 14, color: palette.rose),
          ),
          onTap: openSavings,
        ),
      );
    }

    return Panel(
      title: 'Cần chú ý',
      icon: Icons.notifications_none_rounded,
      child: rows.isEmpty && monthCard == null
          ? Text(
              'Mọi khoản chi đều gọn gàng hôm nay.',
              style: TextStyle(color: palette.muted),
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final (index, row) in rows.indexed) ...[
                  if (index > 0) Divider(height: 1, color: palette.line),
                  row,
                ],
                if (monthCard != null) ...[
                  if (rows.isNotEmpty) const SizedBox(height: SomayGap.field),
                  monthCard,
                ],
              ],
            ),
    );
  }
}

class _AttentionRow extends StatelessWidget {
  const _AttentionRow({
    required this.icon,
    required this.iconColor,
    required this.label,
    this.trailing,
    this.onTap,
  });

  final IconData icon;
  final Color iconColor;
  final String label;
  final Widget? trailing;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final content = Padding(
      padding: const EdgeInsets.symmetric(vertical: 12),
      child: Row(
        children: [
          Icon(icon, size: 20, color: iconColor),
          const SizedBox(width: SomayGap.field),
          Expanded(
            child: Text(
              label,
              style: TextStyle(
                fontSize: 14,
                color: palette.ink,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
          if (trailing != null) ...[
            const SizedBox(width: SomayGap.control),
            trailing!,
          ] else if (onTap != null) ...[
            const SizedBox(width: SomayGap.control),
            Icon(Icons.chevron_right_rounded, size: 20, color: palette.muted),
          ],
        ],
      ),
    );
    if (onTap == null) return content;
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(SomayRadius.control),
      child: content,
    );
  }
}

class _CurrentBalanceBar extends StatelessWidget {
  const _CurrentBalanceBar({
    required this.data,
    required this.expanded,
    required this.onToggle,
  });

  final Map<String, dynamic> data;
  final bool expanded;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    String fmt(String key) =>
        data[key] == null ? 'Chưa xác định' : money(data[key] as int);

    return Material(
      color: palette.accentPanel,
      borderRadius: BorderRadius.circular(SomayRadius.card),
      child: InkWell(
        onTap: onToggle,
        borderRadius: BorderRadius.circular(SomayRadius.card),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  const Icon(
                    Icons.account_balance_wallet_outlined,
                    size: 20,
                    color: Colors.white,
                  ),
                  const SizedBox(width: 10),
                  const Expanded(
                    child: Text(
                      'Số dư hiện tại',
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 14.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Flexible(
                    child: Text(
                      fmt('total_vnd'),
                      textAlign: TextAlign.end,
                      style: numberStyle(
                        context,
                        size: 18,
                        color: Colors.white,
                      ),
                    ),
                  ),
                  const SizedBox(width: 4),
                  Icon(
                    expanded
                        ? Icons.expand_less_rounded
                        : Icons.chevron_right_rounded,
                    color: const Color(0xFFB8C7E0),
                    size: 20,
                  ),
                ],
              ),
              if (expanded) ...[
                const SizedBox(height: 12),
                Divider(height: 1, color: Colors.white.withValues(alpha: 0.14)),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 16,
                  runSpacing: 6,
                  alignment: WrapAlignment.spaceBetween,
                  children: [
                    Text(
                      'Tiền mặt · ${fmt('cash_vnd')}',
                      style: const TextStyle(
                        color: Color(0xFFD6E3FA),
                        fontSize: 13,
                        fontFeatures: [FontFeature.tabularFigures()],
                      ),
                    ),
                    Text(
                      'Ngân hàng · ${fmt('bank_vnd')}',
                      style: const TextStyle(
                        color: Color(0xFFD6E3FA),
                        fontSize: 13,
                        fontFeatures: [FontFeature.tabularFigures()],
                      ),
                    ),
                  ],
                ),
              ],
            ],
          ),
        ),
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
              ChartSeries('Chi', SomayColor.of(context).rose),
            ],
            emptyMessage: 'Chưa phát sinh thu hoặc chi trong hai kỳ này.',
          ),
          const SizedBox(height: 16),
          _ComparisonAmounts(prior: prior, active: active),
        ],
      ),
    );
  }
}

String _percentDeltaLabel(BigInt delta, BigInt baseline) {
  final pct = delta.toDouble() / baseline.toDouble() * 100;
  final sign = pct > 0
      ? '+'
      : pct < 0
      ? '−'
      : '';
  return '$sign${pct.abs().toStringAsFixed(1).replaceAll('.', ',')}%';
}

class _ComparisonAmounts extends StatelessWidget {
  const _ComparisonAmounts({required this.prior, required this.active});

  final LedgerSummary prior;
  final LedgerSummary active;

  DeltaTone _toneFor(String label, BigInt change) {
    if (change == BigInt.zero) return DeltaTone.neutral;
    if (label == 'Chi') {
      return change.isNegative ? DeltaTone.positive : DeltaTone.negative;
    }
    return change.isNegative ? DeltaTone.negative : DeltaTone.positive;
  }

  String _deltaText(BigInt before, BigInt now) {
    final diff = now - before;
    if (before > BigInt.zero && diff != BigInt.zero) {
      return '${compactMoney(diff, showPlus: true)} '
          '(${_percentDeltaLabel(diff, before)})';
    }
    return compactMoney(diff, showPlus: true);
  }

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final rows = [
      ('Thu', prior.income, active.income),
      ('Chi', prior.expenses, active.expenses),
      ('Chênh lệch', prior.balance, active.balance),
    ];

    return LayoutBuilder(
      builder: (context, bounds) {
        final scaled = MediaQuery.textScalerOf(context).scale(14) > 18;
        final compact = bounds.maxWidth < 480 || scaled;
        if (compact) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (final (index, (label, before, now)) in rows.indexed) ...[
                if (index > 0) Divider(height: 1, color: palette.line),
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 10),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Wrap(
                        spacing: 8,
                        runSpacing: 6,
                        alignment: WrapAlignment.spaceBetween,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          Text(
                            label,
                            style: TextStyle(
                              color: palette.ink,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          DeltaBadge(
                            label: _deltaText(before, now),
                            tone: _toneFor(label, now - before),
                          ),
                        ],
                      ),
                      const SizedBox(height: 4),
                      Wrap(
                        spacing: 12,
                        runSpacing: 2,
                        children: [
                          Text(
                            'Kỳ trước ${money(before)}',
                            style: TextStyle(
                              fontSize: 12.5,
                              color: palette.muted,
                              fontFeatures: const [
                                FontFeature.tabularFigures(),
                              ],
                            ),
                          ),
                          Text(
                            'Kỳ này ${money(now)}',
                            style: TextStyle(
                              fontSize: 12.5,
                              color: palette.ink,
                              fontWeight: FontWeight.w600,
                              fontFeatures: const [
                                FontFeature.tabularFigures(),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ],
          );
        }

        TableRow headerRow() => TableRow(
          decoration: BoxDecoration(
            color: palette.input,
            borderRadius: const BorderRadius.vertical(top: Radius.circular(10)),
          ),
          children: [
            for (final (index, text) in [
              'VND',
              'Kỳ trước',
              'Kỳ này',
              'Thay đổi',
            ].indexed)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 9, horizontal: 8),
                child: Text(
                  text,
                  textAlign: index == 0 ? TextAlign.start : TextAlign.end,
                  style: TextStyle(
                    fontSize: 12.5,
                    color: palette.muted,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
          ],
        );

        TableRow dataRow(String label, BigInt before, BigInt now) {
          final diff = now - before;
          return TableRow(
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(
                  vertical: 10,
                  horizontal: 8,
                ),
                child: Text(
                  label,
                  style: TextStyle(
                    fontSize: 13,
                    color: palette.ink,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(
                  vertical: 10,
                  horizontal: 8,
                ),
                child: Text(
                  digitsVnd(before),
                  textAlign: TextAlign.end,
                  style: TextStyle(
                    fontSize: 13,
                    color: palette.muted,
                    fontFeatures: const [FontFeature.tabularFigures()],
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(
                  vertical: 10,
                  horizontal: 8,
                ),
                child: Text(
                  digitsVnd(now),
                  textAlign: TextAlign.end,
                  style: TextStyle(
                    fontSize: 13,
                    color: palette.ink,
                    fontWeight: FontWeight.w700,
                    fontFeatures: const [FontFeature.tabularFigures()],
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 7, horizontal: 8),
                child: Align(
                  alignment: Alignment.centerRight,
                  child: DeltaBadge(
                    label: compactMoney(diff, showPlus: true),
                    tone: _toneFor(label, diff),
                  ),
                ),
              ),
            ],
          );
        }

        return ClipRRect(
          borderRadius: BorderRadius.circular(10),
          child: Table(
            columnWidths: const {
              0: FlexColumnWidth(1.0),
              1: FlexColumnWidth(1.2),
              2: FlexColumnWidth(1.2),
              3: FlexColumnWidth(1.3),
            },
            defaultVerticalAlignment: TableCellVerticalAlignment.middle,
            border: TableBorder(
              horizontalInside: BorderSide(color: palette.line),
            ),
            children: [
              headerRow(),
              for (final (label, before, now) in rows)
                dataRow(label, before, now),
            ],
          ),
        );
      },
    );
  }
}
