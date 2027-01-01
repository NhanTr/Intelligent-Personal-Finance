import 'dart:async';

import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'category_icons.dart';
import 'category_manager.dart';
import 'design.dart';
import 'entry_amount.dart';
import 'finance.dart';

Future<void> showEntryDetails(
  BuildContext context,
  Entry e,
  String walletName,
) => showLedgerSheet<void>(
  context,
  Column(
    children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(24, 12, 8, 0),
        child: Row(
          children: [
            Expanded(
              child: Text(
                'Chi tiết giao dịch',
                style: Theme.of(context).textTheme.titleLarge,
              ),
            ),
            IconButton(
              tooltip: 'Đóng',
              onPressed: () => Navigator.pop(context),
              icon: const Icon(Icons.close),
            ),
          ],
        ),
      ),
      Expanded(
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            Align(
              alignment: Alignment.centerLeft,
              child: EntryAmount(e, size: 28),
            ),
            const SizedBox(height: SomayGap.block),
            for (final (label, value) in [
              ('Danh mục', e.displayCategory),
              ('Ví', walletName),
              (
                'Thời gian',
                e.timestamp == null
                    ? dateLabel(e.day)
                    : friendlyTime(e.timestamp),
              ),
              if (e.note.isNotEmpty) ('Ghi chú', e.note),
              if (e.providerContent != null)
                ('Nội dung ngân hàng', e.providerContent!),
              ('Mã giao dịch', e.id),
            ])
              Padding(
                padding: const EdgeInsets.only(bottom: SomayGap.field),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      label,
                      style: TextStyle(
                        color: SomayColor.of(context).muted,
                        fontSize: 13,
                      ),
                    ),
                    SelectableText(value),
                  ],
                ),
              ),
            if (e.bank)
              Text(
                'Số tiền, thời gian và chiều giao dịch được giữ nguyên theo ngân hàng.',
                style: TextStyle(color: SomayColor.of(context).muted),
              ),
          ],
        ),
      ),
    ],
  ),
);

class LedgerFilter {
  LedgerFilter({
    this.period,
    this.kind,
    this.wallet,
    this.source,
    this.review,
    this.min,
    this.max,
    this.query = '',
    Set<String>? codes,
    Set<String>? custom,
  }) : codes = codes ?? {},
       custom = custom ?? {};
  Period? period;
  String? kind, wallet, source, review;
  int? min, max;
  String query;
  Set<String> codes, custom;
  LedgerFilter copy() => LedgerFilter(
    period: period,
    kind: kind,
    wallet: wallet,
    source: source,
    review: review,
    min: min,
    max: max,
    query: query,
    codes: {...codes},
    custom: {...custom},
  );
  Map<String, dynamic> toQuery() => {
    if (period != null) 'start_date': apiDay(period!.start),
    if (period != null) 'end_date': apiDay(period!.end),
    if (kind != null) 'kind': kind,
    if (wallet != null) 'wallet_id': wallet,
    if (source != null) 'source': source,
    if (review != null) 'review_state': review,
    if (min != null) 'min_amount': '$min',
    if (max != null) 'max_amount': '$max',
    if (query.trim().isNotEmpty) 'q': query.trim(),
    if (codes.isNotEmpty) 'category_codes': codes.toList()..sort(),
    if (custom.isNotEmpty) 'custom_category_ids': custom.toList()..sort(),
  };
}

DateTime ledgerToday() =>
    utcDay(DateTime.now().toUtc().add(const Duration(hours: 7)));
Period ledgerMonth(DateTime day) => Period(
  DateTime.utc(day.year, day.month),
  DateTime.utc(day.year, day.month + 1, 0),
);
int? ledgerAmount(String text) => parseGroupedVnd(text);

class LedgerBrowser extends StatefulWidget {
  const LedgerBrowser({
    required this.repository,
    required this.entries,
    required this.onChange,
    required this.add,
    required this.edit,
    required this.remove,
    required this.unlink,
    this.initialFilter,
    super.key,
  });
  final ApiRepository repository;
  final List<Entry> entries;
  final VoidCallback onChange;
  final Future<void> Function() add;
  final Future<void> Function(Entry) edit, remove, unlink;
  final LedgerFilter? initialFilter;
  @override
  State<LedgerBrowser> createState() => LedgerBrowserState();
}

class LedgerBrowserState extends State<LedgerBrowser> {
  static const int _pageSize = 12;
  static const double _loadMoreThreshold = 240;
  final _search = TextEditingController();
  late LedgerFilter _filter =
      widget.initialFilter?.copy() ??
      LedgerFilter(period: ledgerMonth(ledgerToday()));

  void applyFilter({Period? period, bool clearPeriod = false, String? review}) {
    _debounce?.cancel();
    _search.clear();
    setState(() {
      _filter = LedgerFilter(
        period: clearPeriod ? null : period,
        review: review,
      );
    });
    _load();
  }

  List<Entry> _rows = [];
  List<Map<String, dynamic>> _wallets = [], _custom = [];
  Map<String, dynamic> _summary = {};
  String? _cursor, _revision, _error, _metadataError;
  int _total = 0, _reviewCount = 0, _generation = 0;
  bool _loading = true, _more = false, _writing = false;
  Timer? _debounce;
  @override
  void initState() {
    super.initState();
    _metadata();
    _load();
  }

  int _signature(List<Entry> entries) => Object.hashAll(
    entries.map(
      (e) => Object.hash(
        e.id,
        e.timestamp,
        e.amount,
        e.categoryCode,
        e.customCategoryId,
        e.customCategoryName,
        e.note,
        e.needsReview,
        e.kind,
        e.walletId,
        e.classificationSource,
      ),
    ),
  );
  @override
  void didUpdateWidget(LedgerBrowser old) {
    super.didUpdateWidget(old);
    if (_signature(old.entries) != _signature(widget.entries) && !_writing) {
      _metadata();
      _load();
    }
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _search.dispose();
    _generation++;
    super.dispose();
  }

  Future<void> _metadata() async {
    try {
      final results = await Future.wait([
        widget.repository.bankingRequest('GET', '/wallets'),
        widget.repository.bankingRequest('GET', '/custom-categories'),
      ]);
      if (mounted)
        setState(() {
          _wallets = (results[0]['items'] as List).cast<Map<String, dynamic>>();
          _custom = (results[1]['items'] as List).cast<Map<String, dynamic>>();
          _metadataError = null;
        });
      // A deleted category must not keep filtering the list down to nothing.
      final known = {for (final c in _custom) c['category_id']};
      if (mounted && _filter.custom.any((id) => !known.contains(id))) {
        _filter.custom.removeWhere((id) => !known.contains(id));
        _load();
      }
    } on RequestFailure catch (e) {
      if (mounted) setState(() => _metadataError = e.message);
    }
  }

  Future<void> _load({bool more = false, bool retryRevision = true}) async {
    if (more && (_cursor == null || _more || _loading)) return;
    _debounce?.cancel();
    final generation = ++_generation;
    final query = _filter.toQuery();
    setState(() {
      _error = null;
      if (more) {
        _more = true;
      } else {
        _loading = true;
        _more = false;
      }
    });
    try {
      final page = await widget.repository.ledgerPage({
        ...query,
        'limit': '$_pageSize',
        if (more) 'cursor': _cursor,
        if (more) 'revision': _revision,
      });
      if (!mounted || generation != _generation) return;
      setState(() {
        final entries = (page['items'] as List)
            .cast<Map<String, dynamic>>()
            .map(widget.repository.decodeEntry)
            .toList();
        _rows = more ? [..._rows, ...entries] : entries;
        _total = page['total'] as int;
        _cursor = page['next_cursor'] as String?;
        _revision = page['revision'] as String?;
        _summary = page['summary'] as Map<String, dynamic>? ?? {};
        _loading = false;
        _more = false;
      });
      if (!more) {
        final review = await widget.repository.ledgerPage({
          ...query,
          'review_state': 'needs_review',
          'limit': '1',
        });
        if (mounted && generation == _generation)
          setState(() => _reviewCount = review['total'] as int);
      }
    } on RequestFailure catch (e) {
      if (!mounted || generation != _generation) return;
      if (e.code == 'DATA_CHANGED' && retryRevision) {
        await _load(retryRevision: false);
        return;
      }
      setState(() {
        _error = e.message;
        _loading = false;
        _more = false;
      });
    }
  }

  void _changed() {
    _load();
  }

  void _notify(String message) => showNotice(context, message);

  Future<void> _classify(Entry entry) async {
    if (_writing) return;
    if (entry.transferId != null) {
      _notify('Hủy liên kết chuyển nội bộ trước khi sửa phân loại.');
      return;
    }
    final kind = entry.kind == EntryKind.transfer
        ? (entry.incomingTransfer ? 'income' : 'expense')
        : entry.kind.name;
    final selected = await chooseLedgerCategory(
      context,
      widget.repository,
      kind,
      transactionId: entry.id,
      content: entry.bank ? (entry.providerContent ?? '') : entry.note,
      bank: entry.bank,
    );
    if (selected == null || !mounted) return;
    setState(() => _writing = true);
    try {
      await widget.repository.classifyEntry(
        entry.id,
        selected['category'] as String,
        selected['category_id'] as String?,
        fingerprint: selected['classification_fingerprint'] as String?,
      );
      if (!mounted) return;
      widget.onChange();
      await _metadata();
      await _load();
      if (!mounted) return;
      showNotice(
        context,
        'Đã cập nhật phân loại.',
        duration: const Duration(seconds: 8),
        // A rule files spending and income; moved money is remembered by itself.
        action: !entry.bank || selected['category'] == 'transfer'
            ? null
            : SnackBarAction(
                label: 'Ghi nhớ',
                onPressed: () => editCategoryRule(
                  context,
                  widget.repository,
                  selection: selected,
                  kind: kind,
                ),
              ),
      );
    } on RequestFailure catch (e) {
      if (mounted) _notify(e.message);
    } finally {
      if (mounted) setState(() => _writing = false);
    }
  }

  Future<void> _filters() async {
    final result = await showLedgerSheet<LedgerFilter>(
      context,
      _FilterSheet(
        initial: _filter,
        wallets: _wallets,
        custom: _custom,
        categories: widget.repository.categories,
      ),
    );
    if (result != null && mounted) {
      setState(() => _filter = result);
      _changed();
    }
  }

  Future<void> _period(String value) async {
    final now = ledgerToday();
    Period? result;
    switch (value) {
      case 'today':
        result = Period(now, now);
      case 'week':
        result = Period(weekStart(now), now);
      case 'month':
        result = ledgerMonth(now);
      case 'last':
        result = ledgerMonth(DateTime.utc(now.year, now.month - 1));
      case 'all':
        result = null;
      case 'custom':
        final picked = await showDateRangePicker(
          context: context,
          firstDate: DateTime(1900),
          lastDate: DateTime(2100),
          helpText: 'Lọc theo ngày giao dịch',
          initialDateRange: _filter.period == null
              ? null
              : DateTimeRange(
                  start: _filter.period!.start,
                  end: _filter.period!.end,
                ),
        );
        if (picked == null || !mounted) return;
        result = Period(utcDay(picked.start), utcDay(picked.end));
    }
    setState(() => _filter.period = result);
    _changed();
  }

  void _shift(int n) {
    final current = _filter.period?.start ?? ledgerToday();
    setState(
      () => _filter.period = ledgerMonth(
        DateTime.utc(current.year, current.month + n),
      ),
    );
    _changed();
  }

  void _reset() {
    _search.clear();
    setState(() => _filter = LedgerFilter());
    _changed();
  }

  String _walletName(String? id) =>
      _wallets
          .where((w) => w['wallet_id'] == id)
          .map((w) => w['name'] as String)
          .firstOrNull ??
      'Ví';
  String get _periodLabel {
    final p = _filter.period;
    if (p == null) return 'Tất cả thời gian';
    final now = ledgerToday();
    final m = ledgerMonth(p.start);
    if (p.start == m.start && p.end == m.end)
      return p.start.year == now.year && p.start.month == now.month
          ? 'Tháng này'
          : 'Tháng ${p.start.month}/${p.start.year}';
    return p.label;
  }

  Widget _chip(String label, VoidCallback remove) => InputChip(
    label: Text(label),
    onPressed: () {
      setState(remove);
      _changed();
    },
    onDeleted: () {
      setState(remove);
      _changed();
    },
  );
  Future<void> _details(Entry e) =>
      showEntryDetails(context, e, _walletName(e.walletId));
  bool _handleScroll(ScrollNotification notification) {
    if (notification.depth != 0 || notification.metrics.axis != Axis.vertical) {
      return false;
    }
    if (_cursor == null || _more || _loading || _error != null) {
      return false;
    }
    final metrics = notification.metrics;
    final nearBottom =
        metrics.maxScrollExtent > 0 &&
        metrics.extentAfter <= _loadMoreThreshold;
    final scrollingDown =
        (notification is ScrollUpdateNotification &&
            (notification.scrollDelta ?? 0) > 0 &&
            nearBottom) ||
        (notification is OverscrollNotification &&
            notification.overscroll > 0) ||
        (notification is ScrollEndNotification && nearBottom);
    if (scrollingDown) {
      unawaited(_load(more: true));
    }
    return false;
  }

  Widget _row(Entry e) {
    final palette = SomayColor.of(context);
    final label = e.note.isNotEmpty
        ? e.note
        : e.providerContent?.isNotEmpty == true
        ? e.providerContent!
        : e.displayCategory;
    final source = e.bank
        ? 'Ngân hàng'
        : e.source == 'cash'
        ? 'Tiền mặt'
        : 'Dữ liệu cũ';
    // Chỉ nói tới phân loại khi người dùng có việc cần xem.
    final status = e.needsReview
        ? 'Cần phân loại'
        : e.classificationSource == 'svm'
        ? 'Tự phân loại bằng mô hình'
        : e.classificationSource == 'memory'
        ? 'Theo lần bạn chọn trước'
        : e.classificationSource == 'rule'
        ? 'Tự động phân loại'
        : null;
    final description = InkWell(
      onTap: () => _details(e),
      borderRadius: BorderRadius.circular(SomayRadius.control),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 2),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              label,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: SomayGap.line),
            Text(
              {
                _walletName(e.walletId),
                source,
                if (!e.needsReview && status != null) status,
              }.join(' · '),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(color: palette.muted, fontSize: 13),
            ),
          ],
        ),
      ),
    );
    final category = ActionChip(
      backgroundColor: e.needsReview
          ? palette.amberWash
          : e.autoFiled
          ? palette.autoWash
          : palette.input,
      avatar: Icon(
        e.needsReview
            ? Icons.help_outline
            : categoryIcon(
                group: e.categoryCode,
                icon: e.customCategoryIcon,
                name: e.customCategoryName,
              ),
        size: 18,
        color: categoryColors[e.customCategoryColor],
      ),
      label: Text(e.displayCategory),
      tooltip: e.transferId == null
          ? 'Phân loại giao dịch'
          : 'Hủy liên kết chuyển nội bộ để đổi danh mục',
      onPressed: _writing || e.transferId != null ? null : () => _classify(e),
    );
    final note = e.transferId != null
        ? Text(
            'Hủy liên kết trong menu để đổi danh mục.',
            style: TextStyle(fontSize: 13, color: palette.muted),
          )
        : status == null || !e.needsReview
        ? null
        : Text(status, style: TextStyle(fontSize: 13, color: palette.amber));
    final menu = PopupMenuButton<String>(
      tooltip: 'Thao tác với ${e.category}',
      onSelected: (value) async {
        if (value == 'edit') await widget.edit(e);
        if (value == 'delete') await widget.remove(e);
        if (value == 'unlink') await widget.unlink(e);
        if (mounted) _load();
      },
      itemBuilder: (_) => [
        const PopupMenuItem(value: 'edit', child: Text('Sửa')),
        if (!e.bank) const PopupMenuItem(value: 'delete', child: Text('Xóa')),
        if (e.transferId != null)
          const PopupMenuItem(
            value: 'unlink',
            child: Text('Hủy liên kết chuyển nội bộ'),
          ),
      ],
    );
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: LayoutBuilder(
        builder: (context, bounds) {
          final scale = MediaQuery.textScalerOf(context).scale(14) / 14;
          if (bounds.maxWidth >= 640 * scale) {
            return Row(
              children: [
                Expanded(child: description),
                const SizedBox(width: SomayGap.block),
                SizedBox(
                  width: 210 * scale,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [category, ?note],
                  ),
                ),
                const SizedBox(width: SomayGap.block),
                SizedBox(width: 150 * scale, child: EntryAmount(e)),
                const SizedBox(width: SomayGap.control),
                menu,
              ],
            );
          }
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(child: description),
                  menu,
                ],
              ),
              Row(
                children: [
                  Expanded(
                    child: Align(
                      alignment: Alignment.centerLeft,
                      child: category,
                    ),
                  ),
                  const SizedBox(width: SomayGap.field),
                  Expanded(child: EntryAmount(e)),
                  const SizedBox(width: SomayGap.field),
                ],
              ),
              ?note,
            ],
          );
        },
      ),
    );
  }

  @override
  Widget build(
    BuildContext context,
  ) => NotificationListener<ScrollNotification>(
    onNotification: _handleScroll,
    child: ScreenContent(
      title: 'Thu chi',
      actions: LayoutBuilder(
        builder: (context, bounds) {
          final compact =
              bounds.maxWidth < 550 &&
              bounds.maxWidth >= 340 &&
              MediaQuery.textScalerOf(context).scale(14) <= 14;
          final add = FilledButton.icon(
            style: compact
                ? FilledButton.styleFrom(padding: const EdgeInsets.all(8))
                : null,
            onPressed: _writing ? null : widget.add,
            icon: const Icon(Icons.add),
            label: const Text('Thêm giao dịch'),
          );
          final categories = OutlinedButton(
            style: compact
                ? OutlinedButton.styleFrom(padding: const EdgeInsets.all(8))
                : null,
            onPressed: () async {
              await openCategoryManagement(context, widget.repository);
              if (mounted) {
                await _metadata();
                _load();
                widget.onChange();
              }
            },
            child: const Text('Danh mục & quy tắc'),
          );
          if (compact) {
            return Row(
              children: [
                Expanded(child: add),
                const SizedBox(width: SomayGap.control),
                Expanded(child: categories),
              ],
            );
          }
          return ActionRow(primary: add, secondary: [categories]);
        },
      ),
      children: [
        Panel(
          blur: true,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              LayoutBuilder(
                builder: (context, bounds) {
                  final search = TextField(
                    controller: _search,
                    maxLength: 200,
                    decoration: InputDecoration(
                      labelText: 'Tìm giao dịch',
                      hintText: 'Ghi chú, nội dung hoặc mã giao dịch',
                      counterText: '',
                      prefixIcon: const Icon(Icons.search),
                      suffixIcon: _search.text.isEmpty
                          ? null
                          : IconButton(
                              tooltip: 'Xóa tìm kiếm',
                              onPressed: () {
                                _search.clear();
                                _filter.query = '';
                                _changed();
                              },
                              icon: const Icon(Icons.close),
                            ),
                    ),
                    onChanged: (s) {
                      _filter.query = s;
                      _debounce?.cancel();
                      _generation++;
                      setState(() => _loading = true);
                      _debounce = Timer(
                        const Duration(milliseconds: 300),
                        _changed,
                      );
                    },
                  );
                  final period = Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      IconButton(
                        tooltip: 'Tháng trước',
                        onPressed: () => _shift(-1),
                        icon: const Icon(Icons.chevron_left),
                      ),
                      PopupMenuButton<String>(
                        tooltip: 'Chọn thời gian',
                        onSelected: _period,
                        itemBuilder: (_) => [
                          for (final p in const {
                            'today': 'Hôm nay',
                            'week': 'Tuần này',
                            'month': 'Tháng này',
                            'last': 'Tháng trước',
                            'all': 'Tất cả thời gian',
                            'custom': 'Khoảng ngày',
                          }.entries)
                            PopupMenuItem(value: p.key, child: Text(p.value)),
                        ],
                        child: ConstrainedBox(
                          constraints: const BoxConstraints(minHeight: 48),
                          child: Padding(
                            padding: const EdgeInsets.all(SomayGap.control),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Flexible(
                                  child: Text(
                                    _periodLabel,
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ),
                                const SizedBox(width: SomayGap.line),
                                const Icon(Icons.arrow_drop_down, size: 20),
                              ],
                            ),
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: 'Tháng sau',
                        onPressed: () => _shift(1),
                        icon: const Icon(Icons.chevron_right),
                      ),
                    ],
                  );
                  final filters = OutlinedButton.icon(
                    onPressed: _filters,
                    icon: const Icon(Icons.tune),
                    label: const Text('Bộ lọc'),
                  );
                  final normal =
                      MediaQuery.textScalerOf(context).scale(14) <= 18;
                  if (normal && bounds.maxWidth >= 810) {
                    return Row(
                      children: [
                        Expanded(child: search),
                        const SizedBox(width: SomayGap.block),
                        ConstrainedBox(
                          constraints: const BoxConstraints(maxWidth: 360),
                          child: period,
                        ),
                        const SizedBox(width: SomayGap.control),
                        filters,
                      ],
                    );
                  }
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (normal && bounds.maxWidth >= 310)
                        Row(
                          children: [
                            Expanded(child: search),
                            const SizedBox(width: SomayGap.control),
                            filters,
                          ],
                        )
                      else ...[
                        search,
                        const SizedBox(height: SomayGap.control),
                        filters,
                      ],
                      const SizedBox(height: SomayGap.control),
                      period,
                    ],
                  );
                },
              ),
              const SizedBox(height: SomayGap.control),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final kind in const <String, String>{
                    '': 'Tất cả',
                    'income': 'Thu',
                    'expense': 'Chi',
                    'transfer': 'Chuyển nội bộ',
                  }.entries)
                    ChoiceChip(
                      label: Text(kind.value),
                      selected: (_filter.kind ?? '') == kind.key,
                      onSelected: (_) {
                        setState(
                          () =>
                              _filter.kind = kind.key.isEmpty ? null : kind.key,
                        );
                        _changed();
                      },
                    ),
                  FilterChip(
                    label: Text('Cần phân loại ($_reviewCount)'),
                    selected: _filter.review == 'needs_review',
                    onSelected: (v) {
                      setState(
                        () => _filter.review = v ? 'needs_review' : null,
                      );
                      _changed();
                    },
                  ),
                  if (_filter.toQuery().isNotEmpty)
                    TextButton(onPressed: _reset, child: const Text('Bỏ lọc')),
                ],
              ),
              if (_filter.wallet != null ||
                  _filter.source != null ||
                  _filter.custom.isNotEmpty ||
                  _filter.codes.isNotEmpty ||
                  _filter.min != null ||
                  _filter.max != null ||
                  (_filter.review != null && _filter.review != 'needs_review'))
                Padding(
                  padding: const EdgeInsets.only(top: 12),
                  child: Wrap(
                    spacing: SomayGap.control,
                    runSpacing: SomayGap.control,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      if (_filter.wallet != null)
                        _chip(
                          _walletName(_filter.wallet),
                          () => _filter.wallet = null,
                        ),
                      if (_filter.source != null)
                        _chip(
                          {
                            'sepay': 'Ngân hàng',
                            'cash': 'Tiền mặt',
                            'legacy': 'Dữ liệu cũ',
                          }[_filter.source]!,
                          () => _filter.source = null,
                        ),
                      for (final c in _filter.codes.toList())
                        _chip(
                          widget.repository.categories[c] ?? c,
                          () => _filter.codes.remove(c),
                        ),
                      for (final id in _filter.custom.toList())
                        _chip(
                          _custom
                                  .where((c) => c['category_id'] == id)
                                  .map((c) => c['name'] as String)
                                  .firstOrNull ??
                              'Danh mục riêng',
                          () => _filter.custom.remove(id),
                        ),
                      if (_filter.min != null || _filter.max != null)
                        _chip(
                          '${money(_filter.min ?? 0)} – ${_filter.max == null ? 'Không giới hạn' : money(_filter.max!)}',
                          () {
                            _filter.min = null;
                            _filter.max = null;
                          },
                        ),
                      if (_filter.review != null &&
                          _filter.review != 'needs_review')
                        _chip(
                          {
                            'needs_review': 'Cần phân loại',
                            'automatic': 'Tự động phân loại',
                            'manual': 'Bạn đã chọn',
                          }[_filter.review]!,
                          () => _filter.review = null,
                        ),
                    ],
                  ),
                ),
            ],
          ),
        ),
        if (_metadataError != null)
          TextButton(
            onPressed: _metadata,
            child: const Text('Chưa tải được ví/danh mục. Bấm để thử lại.'),
          ),
        if (_loading)
          const Padding(
            padding: EdgeInsets.all(24),
            child: Center(child: CircularProgressIndicator()),
          )
        else ...[
          if (_error != null)
            Panel(
              child: Column(
                children: [
                  Text(_error!),
                  const SizedBox(height: SomayGap.field),
                  OutlinedButton(
                    onPressed: () => _load(),
                    child: const Text('Thử lại'),
                  ),
                ],
              ),
            ),
          if (_error == null)
            Panel(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  AmountSummary(
                    items: [
                      for (final (key, label, color) in [
                        (
                          'income_vnd',
                          'Tổng thu',
                          SomayColor.of(context).positive,
                        ),
                        (
                          'expense_vnd',
                          'Tổng chi',
                          SomayColor.of(context).rose,
                        ),
                        ('net_vnd', 'Chênh lệch', null),
                      ])
                        (
                          label: label,
                          value: money(BigInt.parse('${_summary[key] ?? 0}')),
                          color: color,
                        ),
                    ],
                  ),
                  const SizedBox(height: SomayGap.field),
                  Text(
                    '$_total giao dịch · Không tính chuyển nội bộ vào thu/chi',
                    style: TextStyle(color: SomayColor.of(context).muted),
                  ),
                ],
              ),
            ),
          if (_rows.isEmpty && _error == null)
            Panel(
              child: Column(
                children: [
                  const Icon(Icons.receipt_long_outlined, size: 36),
                  const SizedBox(height: 12),
                  Text(
                    'Không có giao dịch phù hợp',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                  const SizedBox(height: SomayGap.line),
                  const Text('Thử đổi thời gian hoặc bỏ bớt bộ lọc.'),
                  const SizedBox(height: SomayGap.field),
                  OutlinedButton(
                    onPressed: _reset,
                    child: const Text('Xem tất cả giao dịch'),
                  ),
                ],
              ),
            ),
          if (_rows.isNotEmpty)
            Panel(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (var i = 0; i < _rows.length; i++) ...[
                    if (i == 0 || _rows[i].day != _rows[i - 1].day)
                      Padding(
                        padding: EdgeInsets.only(
                          top: i == 0 ? 0 : 14,
                          bottom: 4,
                        ),
                        child: Semantics(
                          header: true,
                          child: Row(
                            children: [
                              Flexible(
                                child: Text(
                                  dateLabel(_rows[i].day),
                                  style: TextStyle(
                                    color: SomayColor.of(context).muted,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                              const SizedBox(width: SomayGap.field),
                              const Expanded(child: Divider()),
                            ],
                          ),
                        ),
                      ),
                    _row(_rows[i]),
                    if (i + 1 < _rows.length &&
                        _rows[i].day == _rows[i + 1].day)
                      const Divider(height: 1),
                  ],
                  if (_cursor != null) ...[
                    const SizedBox(height: SomayGap.field),
                    if (_more)
                      const Padding(
                        padding: EdgeInsets.symmetric(vertical: 12),
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            ),
                            SizedBox(width: 10),
                            Text('Đang tải thêm…'),
                          ],
                        ),
                      )
                    else
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            'Cuộn xuống để tự tải thêm',
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              color: SomayColor.of(context).muted,
                              fontSize: 12,
                            ),
                          ),
                          const SizedBox(height: SomayGap.control),
                          OutlinedButton(
                            onPressed: () => _load(more: true),
                            child: Text(
                              'Xem thêm · Đang hiển thị ${_rows.length}/$_total',
                            ),
                          ),
                        ],
                      ),
                  ] else if (_rows.length > _pageSize) ...[
                    const SizedBox(height: SomayGap.field),
                    Text(
                      'Đã hiển thị tất cả $_total giao dịch',
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        color: SomayColor.of(context).muted,
                        fontSize: 12,
                      ),
                    ),
                  ],
                ],
              ),
            ),
        ],
      ],
    ),
  );
}

class _FilterSheet extends StatefulWidget {
  const _FilterSheet({
    required this.initial,
    required this.wallets,
    required this.custom,
    required this.categories,
  });
  final LedgerFilter initial;
  final List<Map<String, dynamic>> wallets, custom;
  final Map<String, String> categories;
  @override
  State<_FilterSheet> createState() => _FilterSheetState();
}

class _FilterSheetState extends State<_FilterSheet> {
  late LedgerFilter _draft = widget.initial.copy();
  late final _min = TextEditingController(
    text: _draft.min == null ? '' : digitsVnd(_draft.min!),
  );
  late final _max = TextEditingController(
    text: _draft.max == null ? '' : digitsVnd(_draft.max!),
  );
  final _form = GlobalKey<FormState>();
  @override
  void dispose() {
    _min.dispose();
    _max.dispose();
    super.dispose();
  }

  Widget _select(
    String title,
    String? value,
    Map<String, String> values,
    void Function(String?) change,
  ) => Padding(
    padding: const EdgeInsets.only(bottom: 16),
    child: DropdownButtonFormField<String>(
      key: ValueKey((title, value)),
      initialValue: value ?? '',
      isExpanded: true,
      decoration: InputDecoration(labelText: title),
      items: [
        const DropdownMenuItem(value: '', child: Text('Tất cả')),
        for (final v in values.entries)
          DropdownMenuItem(
            value: v.key,
            child: Text(v.value, maxLines: 1, overflow: TextOverflow.ellipsis),
          ),
      ],
      onChanged: (v) => setState(() => change(v == '' ? null : v)),
    ),
  );
  @override
  Widget build(BuildContext context) => Column(
    children: [
      Padding(
        padding: const EdgeInsets.all(16),
        child: Row(
          children: [
            const Expanded(
              child: Text(
                'Bộ lọc giao dịch',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
              ),
            ),
            IconButton(
              tooltip: 'Đóng',
              onPressed: () => Navigator.pop(context),
              icon: const Icon(Icons.close),
            ),
          ],
        ),
      ),
      Expanded(
        child: SmoothScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: Form(
            key: _form,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _select('Ví / tài khoản', _draft.wallet, {
                  for (final w in widget.wallets)
                    w['wallet_id'] as String:
                        '${w['name']}${w['account_number'] == null ? '' : ' · ${w['account_number']}'}',
                }, (v) => _draft.wallet = v),
                _select('Nguồn giao dịch', _draft.source, {
                  'sepay': 'Ngân hàng',
                  'cash': 'Tiền mặt',
                  'legacy': 'Dữ liệu cũ',
                }, (v) => _draft.source = v),
                _select('Trạng thái phân loại', _draft.review, {
                  'needs_review': 'Cần phân loại',
                  'automatic': 'Tự động phân loại',
                  'manual': 'Bạn đã chọn',
                }, (v) => _draft.review = v),
                TextFormField(
                  controller: _min,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Số tiền từ (VND)',
                    hintText: 'Ví dụ: 50.000',
                  ),
                  validator: (s) =>
                      s!.trim().isNotEmpty && ledgerAmount(s) == null
                      ? 'Nhập số nguyên VND hợp lệ.'
                      : null,
                ),
                const SizedBox(height: 16),
                TextFormField(
                  controller: _max,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(
                    labelText: 'Số tiền đến (VND)',
                    hintText: 'Để trống nếu không giới hạn',
                  ),
                  validator: (s) {
                    if (s!.trim().isEmpty) return null;
                    final max = ledgerAmount(s);
                    if (max == null) return 'Nhập số nguyên VND hợp lệ.';
                    if (max < (ledgerAmount(_min.text) ?? 0))
                      return 'Số tiền đến phải lớn hơn hoặc bằng số tiền từ.';
                    return null;
                  },
                ),
                const SizedBox(height: 20),
                const Text(
                  'Danh mục · Có thể chọn nhiều',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: SomayGap.control),
                Wrap(
                  spacing: SomayGap.control,
                  runSpacing: SomayGap.control,
                  children: [
                    for (final c in widget.categories.entries)
                      FilterChip(
                        label: Text(c.value),
                        selected: _draft.codes.contains(c.key),
                        onSelected: (v) => setState(() {
                          if (v) {
                            _draft.codes.add(c.key);
                          } else {
                            _draft.codes.remove(c.key);
                          }
                        }),
                      ),
                  ],
                ),
                if (widget.custom.isNotEmpty) ...[
                  const SizedBox(height: 20),
                  const Text('Danh mục riêng'),
                  const SizedBox(height: SomayGap.control),
                  Wrap(
                    spacing: SomayGap.control,
                    runSpacing: SomayGap.control,
                    children: [
                      for (final c in widget.custom)
                        FilterChip(
                          label: Text(
                            '${c['name']}${c['archived'] == true ? ' · lưu trữ' : ''}',
                          ),
                          selected: _draft.custom.contains(c['category_id']),
                          onSelected: (v) => setState(() {
                            if (v) {
                              _draft.custom.add(c['category_id'] as String);
                            } else {
                              _draft.custom.remove(c['category_id']);
                            }
                          }),
                        ),
                    ],
                  ),
                ],
                const SizedBox(height: 20),
              ],
            ),
          ),
        ),
      ),
      Padding(
        padding: const EdgeInsets.all(20),
        child: Wrap(
          spacing: SomayGap.control,
          runSpacing: SomayGap.control,
          alignment: WrapAlignment.end,
          children: [
            TextButton(
              onPressed: () => setState(() {
                _draft = LedgerFilter(
                  period: widget.initial.period,
                  kind: widget.initial.kind,
                  query: widget.initial.query,
                );
                _min.clear();
                _max.clear();
              }),
              child: const Text('Đặt lại'),
            ),
            FilledButton(
              onPressed: () {
                if (!_form.currentState!.validate()) return;
                _draft.min = _min.text.trim().isEmpty
                    ? null
                    : ledgerAmount(_min.text);
                _draft.max = _max.text.trim().isEmpty
                    ? null
                    : ledgerAmount(_max.text);
                Navigator.pop(context, _draft);
              },
              child: const Text('Áp dụng'),
            ),
          ],
        ),
      ),
    ],
  );
}
