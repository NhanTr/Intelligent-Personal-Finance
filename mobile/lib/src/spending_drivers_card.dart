import 'dart:math' as math;
import 'package:flutter/material.dart';
import 'app_repository.dart';
import 'column_chart.dart';
import 'dashboard_charts.dart';
import 'design.dart';
import 'finance.dart';
import 'ledger_browser.dart';
import 'spending_drivers.dart';

const _gap = SizedBox(height: 12);
String _signed(int n) => '${n > 0 ? "+" : ""}${money(n)}';
String _dates(Period p) => '1–${dateLabel(p.end)}';
String _month(DateTime date) => 'Tháng ${date.month}/${date.year}';
String _percent(Json row) {
  final pct = row['change_percent'] as num?;
  return pct == null
      ? (row['current_count'] == 0 ? 'Không phát sinh' : 'Mới phát sinh')
      : '${pct > 0 ? "+" : ""}${pct.toStringAsFixed(1).replaceAll(".", ",")}%';
}

Widget _signal(Json row, {bool explain = false}) {
  final signal = row['anomaly'] as Json;
  final z = signal['z_score'] as num?;
  final text = switch (signal['level']) {
    'unusual' => 'Tăng bất thường',
    'elevated' => 'Cao hơn thói quen',
    'insufficient' =>
      signal['history_count'] < 6
          ? 'Chưa đủ 6 kỳ lịch sử'
          : 'Lịch sử ít biến động, chưa thể chấm điểm',
    _ => 'Trong mức thông thường',
  };
  if (z == null) return explain ? Text(text) : const SizedBox.shrink();
  final tone = switch (signal['level']) {
    'unusual' => DeltaTone.negative,
    'elevated' => DeltaTone.accent,
    _ => DeltaTone.neutral,
  };
  if (!explain && tone == DeltaTone.neutral) return const SizedBox.shrink();
  return DeltaBadge(
    label: explain
        ? '$text · Z = ${z.toStringAsFixed(2).replaceAll(".", ",")}'
        : text,
    tone: tone,
  );
}

Widget _driverMethod(Json row) => Column(
  crossAxisAlignment: CrossAxisAlignment.start,
  children: [
    _signal(row, explain: true),
    _gap,
    const Text(
      'Điểm Z dùng trung vị và độ lệch tuyệt đối trung vị của 6 kỳ. Khi chi tăng, từ 2 là cao hơn thói quen, từ 3,5 là bất thường.',
    ),
  ],
);

String _reason(Driver driver) {
  final d = driver.data;
  final name = driver.name;
  final n = d['previous_count'], m = d['current_count'];
  if (n == 0) {
    return '$name có $m khoản chi, tổng cộng ${money(d["current_vnd"])}. Kỳ trước chưa phát sinh.';
  }
  if (m == 0) return 'Kỳ này chưa có khoản chi nào cho $name.';
  final a = money(d['previous_average_vnd']),
      b = money(d['current_average_vnd']);
  final frequency = d['frequency_vnd'] as int;
  final amount = d['average_effect_vnd'] as int;
  final reason = switch (driver.delta) {
    0 => 'Tổng chi không đổi.',
    < 0 => 'Tổng chi giảm.',
    _ when frequency == amount =>
      'Số lần chi và mức chi trung bình đóng góp ngang nhau.',
    _ when frequency > amount => 'Tăng chủ yếu do chi nhiều lần hơn.',
    _ => 'Tăng chủ yếu do mỗi lần chi nhiều hơn.',
  };
  return '$name · $reason Số lần chi $n → $m, trung bình $a → $b.';
}

Driver _highlight(List<Driver> drivers) => drivers.firstWhere(
  (d) => d.data['anomaly']['level'] == 'unusual',
  orElse: () => drivers.first,
);

class SpendingDriversCard extends StatefulWidget {
  const SpendingDriversCard({
    super.key,
    required this.repository,
    required this.entries,
    this.through,
  });
  final AppRepository repository;
  final List<Entry> entries;
  final DateTime? through;
  @override
  State<SpendingDriversCard> createState() => _SpendingDriversCardState();
}

class _SpendingDriversCardState extends State<SpendingDriversCard> {
  DateTime? _override;
  DateTime? _limit;
  late Future<DriverReport> _request;
  Future<DriverReport> _load() => loadDrivers(
    widget.repository,
    widget.entries,
    _override ?? widget.through,
  );
  @override
  void initState() {
    super.initState();
    _request = _load();
  }

  @override
  void didUpdateWidget(SpendingDriversCard old) {
    super.didUpdateWidget(old);
    if (old.through != widget.through || old.repository != widget.repository) {
      _override = null;
      _limit = null;
    } else if (identical(widget.entries, old.entries)) {
      return;
    }
    _request = _load();
  }

  void _go(DateTime? end) => setState(() {
    _override = end;
    _request = _load();
  });
  Future<void> _open(DriverReport shown, String? category) async {
    try {
      final report = await loadDrivers(
        widget.repository,
        widget.entries,
        shown.asOf,
      );
      if (!mounted) return;
      if (!report.ready || report.drivers.isEmpty) {
        _go(_override);
        return;
      }
      final owner = widget.repository;
      if (owner is ApiRepository && !owner.signedIn) return;
      await Navigator.of(context).push(
        MaterialPageRoute<void>(
          builder: (_) =>
              _Analysis(report: report, category: category, repository: owner),
        ),
      );
    } on Exception {
      if (mounted) _go(_override);
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<DriverReport>(
    future: _request,
    builder: (context, snapshot) {
      if (snapshot.hasError) {
        return Panel(
          child: TextButton.icon(
            onPressed: () => _go(_override),
            icon: const Icon(Icons.refresh),
            label: const Text('Thử tải lại phân tích chi tiêu'),
          ),
        );
      }
      final report = snapshot.data;
      if (report == null) return const LinearProgressIndicator();
      if (_override == null) _limit = report.asOf;
      final month = report.current.start;
      final next = DateTime.utc(month.year, month.month + 2, 0);
      final canAdvance =
          _limit != null &&
          DateTime.utc(
            month.year,
            month.month + 1,
          ).isBefore(_limit!.add(const Duration(days: 1)));
      final top = report.drivers.where((d) => d.delta > 0).take(3).toList();
      final highlighted = top.isEmpty ? null : _highlight(top);
      final rest = report.delta - top.fold<int>(0, (s, e) => s + e.delta);
      final palette = SomayColor.of(context);
      final summary = report.summary;
      final hasData = report.ready && report.drivers.isNotEmpty;
      return Panel(
        title: hasData && report.delta > 0
            ? 'Vì sao chi tiêu tăng?'
            : 'Biến động chi tiêu',
        icon: Icons.insights_rounded,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    IconButton(
                      tooltip: 'Xem tháng trước',
                      onPressed: month.year <= 1
                          ? null
                          : () => _go(DateTime.utc(month.year, month.month, 0)),
                      icon: const Icon(Icons.chevron_left),
                    ),
                    Flexible(
                      child: Text(
                        _month(month),
                        textAlign: TextAlign.center,
                        style: const TextStyle(fontWeight: FontWeight.bold),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Xem tháng sau',
                      onPressed: canAdvance
                          ? () => _go(next.isBefore(_limit!) ? next : null)
                          : null,
                      icon: const Icon(Icons.chevron_right),
                    ),
                  ],
                ),
                Text(
                  '${_dates(report.current)} so với ${_dates(report.previous)}',
                  style: TextStyle(color: palette.muted),
                ),
              ],
            ),
            if (!report.ready)
              const Text(
                'Chưa theo dõi đủ từ đầu tháng trước để so sánh hai kỳ.',
              )
            else if (!hasData)
              const Text('Chưa phát sinh chi tiêu trong hai kỳ.')
            else ...[
              _gap,
              ResponsivePair(
                first: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Wrap(
                      spacing: 10,
                      runSpacing: 6,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        Text(
                          _signed(report.delta),
                          style: Theme.of(context).textTheme.headlineSmall
                              ?.copyWith(fontWeight: FontWeight.w800),
                        ),
                        DeltaBadge(
                          label: _percent(summary),
                          tone: report.delta > 0
                              ? DeltaTone.negative
                              : report.delta < 0
                              ? DeltaTone.positive
                              : DeltaTone.neutral,
                        ),
                      ],
                    ),
                    Text(
                      '${money(summary["previous_vnd"])} → ${money(summary["current_vnd"])}',
                    ),
                    _gap,
                    _signal(summary),
                    if (summary['pending_count'] > 0)
                      Text(
                        '${summary["pending_count"]} khoản trong hai kỳ cần xác nhận danh mục.',
                        style: TextStyle(color: palette.amber),
                      ),
                  ],
                ),
                second: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (final driver in top)
                      _DriverRow(
                        driver: driver,
                        onTap: () => _open(report, driver.data['category']),
                      ),
                    if (rest != 0)
                      Text(
                        'Các danh mục còn lại  ${_signed(rest)}',
                        style: TextStyle(color: palette.muted),
                      ),
                  ],
                ),
              ),
              _gap,
              Wrap(
                crossAxisAlignment: WrapCrossAlignment.center,
                spacing: SomayGap.control,
                children: [
                  if (highlighted != null)
                    ExplanationButton(
                      label: 'Vì sao?',
                      title: 'Nguyên nhân tăng chi',
                      body: Text(_reason(highlighted)),
                      technical: _driverMethod(highlighted.data),
                    ),
                  FilledButton.tonalIcon(
                    onPressed: () => _open(report, null),
                    icon: const Icon(Icons.bar_chart_rounded),
                    label: const Text('Xem phân tích chi tiết'),
                  ),
                ],
              ),
            ],
          ],
        ),
      );
    },
  );
}

class _DriverRow extends StatelessWidget {
  const _DriverRow({
    required this.driver,
    required this.onTap,
    this.selected = false,
  });
  final Driver driver;
  final VoidCallback onTap;
  final bool selected;
  @override
  Widget build(BuildContext context) {
    final colors = SomayColor.of(context);
    return Material(
      color: selected ? colors.wash : Colors.transparent,
      borderRadius: BorderRadius.circular(12),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 10),
          child: Row(
            children: [
              Expanded(
                child: Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      driver.name,
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                    _signal(driver.data),
                  ],
                ),
              ),
              Text(
                _signed(driver.delta),
                style: TextStyle(
                  fontWeight: FontWeight.bold,
                  color: driver.delta > 0 ? colors.rose : colors.ink,
                ),
              ),
              const Icon(Icons.chevron_right, size: 18),
            ],
          ),
        ),
      ),
    );
  }
}

class _Analysis extends StatefulWidget {
  const _Analysis({
    required this.report,
    required this.category,
    required this.repository,
  });
  final DriverReport report;
  final String? category;
  final AppRepository repository;
  @override
  State<_Analysis> createState() => _AnalysisState();
}

class _AnalysisState extends State<_Analysis> {
  late Driver selected = widget.report.drivers.firstWhere(
    (d) => d.data['category'] == widget.category,
    orElse: () => _highlight(widget.report.drivers),
  );
  late bool current = selected.data['current_count'] > 0;
  String? service;
  final evidenceKey = GlobalKey();
  void select(Driver d) {
    setState(() {
      selected = d;
      current = d.data['current_count'] > 0;
      service = null;
    });
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && evidenceKey.currentContext != null) {
        Scrollable.ensureVisible(
          evidenceKey.currentContext!,
          alignment: 0.05,
          duration: const Duration(milliseconds: 240),
        );
      }
    });
  }

  Future<void> _details(Entry entry) async {
    final api = widget.repository;
    if (api is ApiRepository) {
      try {
        await api.ledgerPage({
          'limit': '1',
          'revision': widget.report.data['revision'],
        });
      } on RequestFailure catch (e) {
        if (!mounted) return;
        final messenger = ScaffoldMessenger.of(context);
        if (e.status == 409) Navigator.pop(context);
        messenger.showSnackBar(SnackBar(content: Text(e.message)));
        return;
      }
    }
    if (mounted) await showEntryDetails(context, entry, _source(entry));
  }

  String _source(Entry e) => switch (e.source) {
    'sepay' => 'Ngân hàng · SePay',
    'cash' => 'Tiền mặt',
    'legacy' when e.providerContent?.startsWith('Sao kê MB · ') == true =>
      'Sao kê MB',
    _ => 'Sổ thu chi',
  };

  @override
  Widget build(BuildContext context) {
    final r = widget.report, d = selected.data;
    final colors = SomayColor.of(context);
    final scope = selected.items.where(
      (i) => service == null || i.service == service,
    );
    final list = scope
        .where((i) => i.current == current)
        .map((i) => i.entry)
        .toList();
    final summary = r.summary;
    return Scaffold(
      appBar: AppBar(title: const Text('Phân tích chi tiêu')),
      body: SafeArea(
        child: SmoothScrollView(
          padding: const EdgeInsets.all(16),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 1040),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    '${_dates(r.current)} so với ${_dates(r.previous)}',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  _gap,
                  ResponsivePair(
                    first: Panel(
                      title: 'Tổng chi hai kỳ',
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${money(summary["previous_vnd"])} → ${money(summary["current_vnd"])}',
                          ),
                          Text(
                            '${_signed(r.delta)} · ${_percent(summary)}',
                            style: Theme.of(context).textTheme.titleLarge,
                          ),
                          _gap,
                          ColumnChart(
                            groups: [
                              ChartGroup(
                                shortDate(r.previous.end),
                                r.previous,
                                [BigInt.from(summary['previous_vnd'])],
                              ),
                              ChartGroup(shortDate(r.current.end), r.current, [
                                BigInt.from(summary['current_vnd']),
                              ]),
                            ],
                            series: [
                              ChartSeries('Chi đến cuối kỳ', colors.accent),
                            ],
                            emptyMessage: 'Chưa có chi tiêu.',
                          ),
                          _signal(summary),
                          ExplanationButton(
                            label: 'Cách xác định mức bất thường',
                            body: const Text(
                              'Sổ Mây so cùng số ngày với 6 tháng đủ dữ liệu gần nhất trong 12 tháng trước. Nếu lịch sử chưa đủ hoặc quá ít biến động, hệ thống chưa thể đánh giá.',
                            ),
                            technical: _driverMethod(summary),
                          ),
                        ],
                      ),
                    ),
                    second: Panel(
                      title: 'Chi tích lũy theo ngày',
                      child: _Trend(report: r),
                    ),
                  ),
                  _gap,
                  Panel(
                    title: 'Thay đổi theo danh mục',
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        if (summary['pending_count'] > 0)
                          Text(
                            'Có ${summary["pending_count"]} khoản cần xác nhận. Mức tăng theo danh mục có thể thay đổi sau khi phân loại.',
                            style: TextStyle(color: colors.amber),
                          ),
                        for (final driver in r.drivers)
                          _DriverRow(
                            driver: driver,
                            onTap: () => select(driver),
                            selected: selected == driver,
                          ),
                      ],
                    ),
                  ),
                  _gap,
                  Panel(
                    key: evidenceKey,
                    title: selected.name,
                    icon: Icons.manage_search,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Wrap(children: [_signal(d)]),
                        ExplanationButton(
                          label: 'Vì sao?',
                          title: selected.name,
                          body: Text(_reason(selected)),
                          technical: _driverMethod(d),
                        ),
                        Text(
                          '${money(d["previous_vnd"])} → ${money(d["current_vnd"])} · ${_signed(selected.delta)}',
                        ),
                        if (d['frequency_vnd'] != null) ...[
                          _gap,
                          Text(
                            'Do số lần chi    ${_signed(d["frequency_vnd"])}',
                          ),
                          Text(
                            'Do mức chi trung bình    ${_signed(d["average_effect_vnd"])}',
                          ),
                        ],
                        if (d['pending_count'] > 0)
                          Text(
                            '${d["pending_count"]} khoản cần xác nhận danh mục.',
                            style: TextStyle(color: colors.amber),
                          ),
                        const Divider(height: 32),
                        Text(
                          'Giao dịch đối chiếu',
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        if (selected.services.isNotEmpty) ...[
                          _gap,
                          Wrap(
                            spacing: 8,
                            runSpacing: 4,
                            children: [
                              ChoiceChip(
                                label: const Text('Tất cả'),
                                selected: service == null,
                                onSelected: (_) =>
                                    setState(() => service = null),
                              ),
                              for (final name in selected.services)
                                ChoiceChip(
                                  label: Text(
                                    '$name · ${selected.items.where((i) => i.service == name && !i.current).length} → ${selected.items.where((i) => i.service == name && i.current).length} lần',
                                  ),
                                  selected: service == name,
                                  onSelected: (v) =>
                                      setState(() => service = v ? name : null),
                                ),
                            ],
                          ),
                        ],
                        _gap,
                        SegmentedButton<bool>(
                          showSelectedIcon: false,
                          segments: [
                            for (final now in [true, false])
                              ButtonSegment(
                                value: now,
                                label: Text(
                                  '${now ? "Kỳ này" : "Kỳ trước"} (${scope.where((i) => i.current == now).length})',
                                ),
                              ),
                          ],
                          selected: {current},
                          onSelectionChanged: (v) =>
                              setState(() => current = v.single),
                        ),
                        _gap,
                        Text(
                          '${_dates(current ? r.current : r.previous)} · ${money(sumAmounts(list))}',
                          style: const TextStyle(fontWeight: FontWeight.bold),
                        ),
                        if (list.isEmpty)
                          const Text('Không có khoản chi khớp trong kỳ này.'),
                        for (final e in list)
                          ListTile(
                            contentPadding: EdgeInsets.zero,
                            onTap: () => _details(e),
                            title: Text(
                              '${money(e.amount)} · ${e.displayCategory}',
                            ),
                            subtitle: Text(
                              '${e.timestamp == null ? dateLabel(e.day) : friendlyTime(e.timestamp)} · ${_source(e)}'
                              '${e.needsReview ? " · Cần phân loại" : ""}${e.note.isEmpty ? "" : "\n${e.note}"}',
                              maxLines: 3,
                              overflow: TextOverflow.ellipsis,
                            ),
                            trailing: const Icon(Icons.chevron_right),
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Trend extends StatefulWidget {
  const _Trend({required this.report});
  final DriverReport report;
  @override
  State<_Trend> createState() => _TrendState();
}

class _TrendState extends State<_Trend> {
  int? day;
  @override
  Widget build(BuildContext context) {
    final colors = SomayColor.of(context);
    final a = widget.report.cumulative('previous'),
        b = widget.report.cumulative('current');
    final index = day ?? a.length - 1;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Đến ngày ${index + 1}'),
        _gap,
        Wrap(
          spacing: 8,
          runSpacing: 6,
          children: [
            ChartLegendPill(
              label: 'Kỳ trước · ${money(a[index])}',
              color: colors.muted,
            ),
            ChartLegendPill(
              label: 'Kỳ này · ${money(b[index])}',
              color: colors.accent,
            ),
          ],
        ),
        _gap,
        SizedBox(
          height: 150,
          child: CustomPaint(painter: _Lines(a, b, index, colors)),
        ),
        if (a.length > 1)
          Slider(
            value: index.toDouble(),
            max: (a.length - 1).toDouble(),
            divisions: a.length - 1,
            semanticFormatterCallback: (v) => 'Ngày ${v.toInt() + 1}',
            onChanged: (v) => setState(() => day = v.round()),
          ),
        if (a.length > 1)
          Text(
            'Kéo để so sánh từng ngày',
            style: TextStyle(color: colors.muted),
          ),
      ],
    );
  }
}

class _Lines extends CustomPainter {
  _Lines(this.a, this.b, this.index, this.colors);
  final List<int> a, b;
  final int index;
  final SomayColor colors;
  @override
  void paint(Canvas canvas, Size size) {
    final max = math.max(1, math.max(a.last, b.last));
    double x(int i) =>
        a.length == 1 ? size.width / 2 : size.width * i / (a.length - 1);
    Offset point(int i, int value) =>
        Offset(x(i), size.height - 6 - (size.height - 12) * value / max);
    final grid = Paint()..color = colors.line;
    for (var i = 0; i <= 4; i++) {
      final y = 6 + (size.height - 12) * i / 4;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
    }
    canvas.drawLine(
      Offset(x(index), 0),
      Offset(x(index), size.height),
      grid..color = colors.muted,
    );
    for (final pair in [(a, colors.muted), (b, colors.accent)]) {
      final line = Paint()
        ..color = pair.$2
        ..strokeWidth = 2.5
        ..strokeCap = StrokeCap.round;
      for (var i = 1; i < a.length; i++) {
        canvas.drawLine(
          point(i - 1, pair.$1[i - 1]),
          point(i, pair.$1[i]),
          line,
        );
      }
      canvas.drawCircle(point(index, pair.$1[index]), 4, line);
    }
  }

  @override
  bool shouldRepaint(_Lines old) =>
      index != old.index || colors != old.colors || a != old.a || b != old.b;
}
