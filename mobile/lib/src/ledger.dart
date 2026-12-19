import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';
import 'ledger_browser.dart';
import 'classification_suggestions.dart';

class LedgerScreen extends StatefulWidget {
  const LedgerScreen({
    required this.repository,
    required this.entries,
    required this.onChange,
    super.key,
  });

  final AppRepository repository;
  final List<Entry> entries;
  final VoidCallback onChange;

  @override
  State<LedgerScreen> createState() => LedgerScreenState();
}

enum _EntryAction { edit, remove, unlink }

class LedgerScreenState extends State<LedgerScreen> {
  static const _pageSize = 30;
  EntryKind? _kind;
  String? _category;
  Period? _period;
  bool _writing = false;
  Map<String, String> _walletNames = {};
  int _visible = _pageSize;

  @override
  void initState() {
    super.initState();
    _loadWalletNames();
  }

  @override
  void didUpdateWidget(LedgerScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.entries, widget.entries)) _loadWalletNames();
  }

  Future<void> _loadWalletNames() async {
    final repository = widget.repository;
    if (repository is! ApiRepository) return;
    try {
      final data = await repository.bankingRequest('GET', '/wallets');
      if (!mounted) return;
      setState(
        () => _walletNames = {
          for (final wallet in (data['items'] as List).cast<Map>())
            wallet['wallet_id'] as String:
                '${wallet['name']}${wallet['account_number'] == null ? '' : ' · ${wallet['account_number']}'}',
        },
      );
    } on RequestFailure {
      // The transaction list still works if wallet names are unavailable.
    }
  }

  Future<void> addEntry() async {
    final repo = widget.repository;
    if (repo is ApiRepository && !repo.isDemo) {
      try {
        final setup = await repo.bankingRequest('GET', '/onboarding');
        final wallets = await repo.bankingRequest('GET', '/wallets');
        if (!mounted) return;
        if (setup['tracking_mode'] == 'bank' &&
            !(wallets['items'] as List).cast<Map>().any(
              (w) => w['kind'] == 'cash',
            )) {
          await showDialog<void>(
            context: context,
            builder: (context) => AlertDialog(
              title: const Text('Thiết lập ví tiền mặt'),
              content: const Text(
                'Bạn đang chỉ theo dõi ngân hàng. Mở Ví & NH, tạo ví tiền mặt và xác nhận số dư để nhập giao dịch này.',
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(context),
                  child: const Text('Đã hiểu'),
                ),
              ],
            ),
          );
          return;
        }
      } on RequestFailure catch (error) {
        if (mounted)
          ScaffoldMessenger.of(
            context,
          ).showSnackBar(SnackBar(content: Text(error.message)));
        return;
      }
    }
    await _edit();
  }

  Future<void> _edit([Entry? existing]) async {
    if (_writing) return;
    final draft = await showDialog<Entry>(
      context: context,
      builder: (context) => _EntryEditor(
        original: existing,
        repository: widget.repository is ApiRepository
            ? widget.repository as ApiRepository
            : null,
        id: existing?.id ?? widget.repository.newEntryId(),
        apiCategories: widget.repository.categories,
      ),
    );
    if (draft == null || !mounted) return;
    await _write(
      () => widget.repository.writeEntry(draft, editing: existing != null),
      existing == null ? 'Đã thêm giao dịch.' : 'Đã cập nhật giao dịch.',
    );
  }

  Future<void> _unlink(Entry entry) async {
    final repository = widget.repository;
    if (repository is! ApiRepository || entry.transferId == null) return;
    await _write(() async {
      await repository.bankingRequest(
        'DELETE',
        '/transfers/${entry.transferId}',
      );
    }, 'Đã hủy liên kết. Hai giao dịch cần được phân loại lại.');
  }

  Future<void> _remove(Entry entry) async {
    if (_writing) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Xóa giao dịch?'),
        content: Text(
          '${entry.category} · ${money(entry.amount)} · ${dateLabel(entry.day)}',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Hủy'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Xóa'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    await _write(
      () => widget.repository.deleteEntry(entry.id),
      'Đã xóa giao dịch.',
    );
  }

  Future<void> _write(Future<void> Function() request, String message) async {
    if (_writing) return;
    setState(() => _writing = true);
    try {
      await request();
      if (!mounted) return;
      widget.onChange();
      _notify(message);
    } on RequestFailure catch (error) {
      if (mounted) _notify(error.message);
    } finally {
      if (mounted) setState(() => _writing = false);
    }
  }

  Future<void> _choosePeriod() async {
    final current = _period;
    final result = await showDateRangePicker(
      context: context,
      firstDate: DateTime(1),
      lastDate: DateTime(9999, 12, 31),
      helpText: 'Lọc theo ngày giao dịch',
      initialDateRange: current == null
          ? null
          : DateTimeRange(start: current.start, end: current.end),
    );
    if (result != null && mounted) {
      setState(() {
        _period = Period(result.start, result.end);
        _visible = _pageSize;
      });
    }
  }

  void _notify(String message) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }

  void _clearFilters() {
    _period = null;
    _kind = null;
    _category = null;
    _visible = _pageSize;
  }

  @override
  Widget build(BuildContext context) {
    final repo = widget.repository;
    if (repo is ApiRepository) {
      return LedgerBrowser(
        repository: repo,
        entries: widget.entries,
        onChange: widget.onChange,
        add: addEntry,
        edit: _edit,
        remove: _remove,
        unlink: _unlink,
      );
    }
    final categories =
        widget.entries.map((entry) => entry.category).toSet().toList()..sort();
    final category = categories.contains(_category) ? _category : null;
    final filtered = widget.entries
        .where(
          (entry) =>
              (_kind == null || entry.kind == _kind) &&
              (category == null || entry.category == category) &&
              (_period?.contains(entry.day) ?? true),
        )
        .toList();
    final summary = LedgerSummary(filtered);
    return ScreenContent(
      title: 'Thu chi',
      description: 'Tiền mặt nhập tay · Ngân hàng tự cập nhật qua SePay.',
      actions: Wrap(
        spacing: 8,
        runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          FilledButton.icon(
            onPressed: _writing ? null : addEntry,
            icon: const Icon(Icons.add),
            label: const Text('Thêm giao dịch'),
          ),
        ],
      ),
      children: [
        if (widget.entries.isNotEmpty)
          Panel(
            child: LayoutBuilder(
              builder: (context, bounds) {
                final filterWidth = bounds.maxWidth < 420
                    ? (bounds.maxWidth - 12) / 2
                    : 184.0;
                return Wrap(
                  spacing: 12,
                  runSpacing: 12,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    SizedBox(
                      width: filterWidth,
                      child: DropdownButtonFormField<EntryKind?>(
                        key: ValueKey(_kind),
                        initialValue: _kind,
                        isExpanded: true,
                        decoration: const InputDecoration(
                          labelText: 'Loại giao dịch',
                        ),
                        items: [
                          const DropdownMenuItem(
                            value: null,
                            child: Text('Tất cả'),
                          ),
                          for (final kind in EntryKind.values)
                            DropdownMenuItem(
                              value: kind,
                              child: Text(kind.label),
                            ),
                        ],
                        onChanged: (value) => setState(() {
                          _kind = value;
                          _visible = _pageSize;
                        }),
                        hint: const Text('Tất cả'),
                      ),
                    ),
                    SizedBox(
                      width: filterWidth,
                      child: DropdownButtonFormField<String?>(
                        key: ValueKey((category, categories.join('|'))),
                        initialValue: category,
                        isExpanded: true,
                        decoration: const InputDecoration(
                          labelText: 'Danh mục',
                        ),
                        items: [
                          const DropdownMenuItem(
                            value: null,
                            child: Text('Tất cả'),
                          ),
                          for (final option in categories)
                            DropdownMenuItem(
                              value: option,
                              child: Text(
                                option,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),
                        ],
                        onChanged: (value) => setState(() {
                          _category = value;
                          _visible = _pageSize;
                        }),
                        hint: const Text('Tất cả'),
                      ),
                    ),
                    OutlinedButton.icon(
                      onPressed: _choosePeriod,
                      icon: const Icon(Icons.date_range_outlined),
                      label: Text(_period?.label ?? 'Khoảng ngày'),
                    ),
                    if (_period != null || _kind != null || category != null)
                      TextButton(
                        onPressed: () => setState(_clearFilters),
                        child: const Text('Bỏ lọc'),
                      ),
                  ],
                );
              },
            ),
          ),
        if (widget.entries.isNotEmpty) const SizedBox(height: 16),
        if (filtered.isEmpty)
          InformationPanel(
            title: widget.entries.isEmpty
                ? 'Chưa có giao dịch'
                : 'Không có giao dịch phù hợp',
            message: widget.entries.isEmpty
                ? 'Nhập giao dịch tiền mặt hoặc kết nối SePay để bắt đầu.'
                : 'Bạn có thể đổi khoảng ngày, loại hoặc danh mục để xem giao dịch khác.',
            icon: Icons.receipt_long_outlined,
          )
        else
          Panel(
            title: 'Giao dịch',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final entry in filtered.take(_visible))
                  _EntryRow(
                    entry: entry,
                    walletName: _walletNames[entry.walletId],
                    edit: () => _edit(entry),
                    remove: () => _remove(entry),
                    unlink: () => _unlink(entry),
                  ),
                if (filtered.length > _visible)
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton(
                      onPressed: () => setState(() => _visible += _pageSize),
                      child: Text(
                        'Xem thêm · Đang hiển thị $_visible/${filtered.length}',
                      ),
                    ),
                  ),
                const SizedBox(height: 8),
                DefaultTextStyle.merge(
                  style: TextStyle(
                    color: SomayColor.of(context).muted,
                    fontSize: 12,
                  ),
                  child: Wrap(
                    spacing: 14,
                    runSpacing: 6,
                    children: [
                      Text('${filtered.length} giao dịch'),
                      Text('Thu ${money(summary.income)}'),
                      Text('Chi ${money(summary.expenses)}'),
                      Text('Chênh ${money(summary.balance)}'),
                    ],
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

class _EntryRow extends StatelessWidget {
  const _EntryRow({
    required this.entry,
    required this.edit,
    required this.remove,
    required this.unlink,
    this.walletName,
  });
  final Entry entry;
  final VoidCallback edit;
  final VoidCallback remove;
  final VoidCallback unlink;
  final String? walletName;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final note = entry.note.trim();
    final title = note.isEmpty ? entry.category : note;
    final details = [
      if (note.isNotEmpty) entry.category,
      dateLabel(entry.day),
      entry.kind.label,
    ].join(' · ');
    final (sign, color, icon) = switch (entry.kind) {
      EntryKind.income => ('+', palette.positive, Icons.south_west),
      EntryKind.expense => ('−', palette.rose, Icons.north_east),
      EntryKind.transfer => ('', palette.muted, Icons.swap_horiz),
    };
    return Column(
      children: [
        Row(
          children: [
            IconTile(icon),
            const SizedBox(width: 9),
            Expanded(
              flex: 4,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      title,
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      details,
                      style: TextStyle(color: palette.muted, fontSize: 12),
                    ),
                    Text(
                      entry.bank
                          ? 'SePay · ${entry.needsReview ? 'Cần xem lại' : 'Đã phân loại'}'
                          : entry.source == 'cash'
                          ? 'Tiền mặt'
                          : 'Dữ liệu cũ',
                      style: TextStyle(color: palette.muted, fontSize: 12),
                    ),
                    if (walletName != null)
                      Text(
                        walletName!,
                        style: TextStyle(color: palette.muted, fontSize: 12),
                      ),
                    if (entry.providerContent != null)
                      Text(
                        entry.providerContent!,
                        style: TextStyle(color: palette.muted),
                      ),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 6),
            Expanded(
              flex: 3,
              child: Text(
                '$sign${money(entry.amount)}',
                textAlign: TextAlign.right,
                style: numberStyle(context, color: color, size: 14),
              ),
            ),
            const SizedBox(width: 8),
            PopupMenuButton<_EntryAction>(
              padding: EdgeInsets.zero,
              tooltip: 'Thao tác với ${entry.category}',
              itemBuilder: (context) => [
                const PopupMenuItem(
                  value: _EntryAction.edit,
                  child: Text('Sửa'),
                ),
                if (!entry.bank)
                  const PopupMenuItem(
                    value: _EntryAction.remove,
                    child: Text('Xóa'),
                  ),
                if (entry.transferId != null)
                  const PopupMenuItem(
                    value: _EntryAction.unlink,
                    child: Text('Hủy liên kết chuyển nội bộ'),
                  ),
              ],
              onSelected: (action) {
                switch (action) {
                  case _EntryAction.edit:
                    edit();
                  case _EntryAction.remove:
                    remove();
                  case _EntryAction.unlink:
                    unlink();
                }
              },
            ),
          ],
        ),
        const Divider(height: 1),
      ],
    );
  }
}

class _EntryEditor extends StatefulWidget {
  const _EntryEditor({
    required this.id,
    required this.apiCategories,
    this.original,
    this.repository,
  });
  final Map<String, String> apiCategories;
  final String id;
  final Entry? original;
  final ApiRepository? repository;

  @override
  State<_EntryEditor> createState() => _EntryEditorState();
}

class _EntryEditorState extends State<_EntryEditor> {
  final _form = GlobalKey<FormState>();
  late final _amount = TextEditingController(
    text: widget.original?.amount.toString() ?? '',
  );
  late final _note = TextEditingController(text: widget.original?.note ?? '');
  static const _utcPlus7 = Duration(hours: 7);
  late DateTime _day =
      widget.original?.day ?? utcDay(DateTime.now().toUtc().add(_utcPlus7));
  late final _timestamp = TextEditingController(
    text: widget.original?.timestamp ?? '',
  );
  late bool _incoming = widget.original?.incomingTransfer ?? false;
  late EntryKind _kind = widget.original?.kind ?? EntryKind.expense;
  late String? _category = _live
      ? (widget.original?.categoryCode ??
            (widget.repository != null ? '__auto__' : null))
      : widget.original?.category;
  bool get _automatic => _category == '__auto__' && _kind != EntryKind.transfer;
  String? _suggestedCustomId;
  bool _advancedTime = false;
  bool _showTimeError = false;
  bool get _live => widget.apiCategories.isNotEmpty;
  bool get _bank => widget.original?.bank ?? false;
  bool get _linked => widget.original?.transferId != null;

  @override
  void dispose() {
    _amount.dispose();
    _note.dispose();
    _timestamp.dispose();
    super.dispose();
  }

  Future<void> _selectDay() async {
    final previous = _timestamp.text;
    final instant = parseTransactionTimestamp(previous.trim());
    final local = instant?.toUtc().add(_utcPlus7);
    final day = await showDatePicker(
      context: context,
      initialDate: local ?? _day,
      firstDate: DateTime(1),
      // The picker generates UTC+7 times, including the last day of 9999.
      lastDate: DateTime(9999, 12, 31),
    );
    if (day == null || !mounted) return;
    if (!_live) {
      setState(() => _day = utcDay(day));
      return;
    }

    final time = await showTimePicker(
      context: context,
      helpText: 'Chọn giờ giao dịch (UTC+7)',
      initialTime: TimeOfDay.fromDateTime(
        local ?? DateTime.now().toUtc().add(_utcPlus7),
      ),
    );
    if (time == null || !mounted) return;
    final timestamp = timestampFromPicker(
      previous,
      day: day,
      hour: time.hour,
      minute: time.minute,
    );
    setState(() {
      _day = utcDay(day);
      if (timestamp != previous) _timestamp.text = timestamp;
    });
  }

  void _submit() {
    final valid = _form.currentState!.validate();
    final timestamp = _live ? _timestamp.text.trim() : null;
    final instant = timestamp == null
        ? null
        : parseTransactionTimestamp(timestamp);
    final invalidTime = _live && instant == null;
    if (invalidTime != _showTimeError) {
      setState(() => _showTimeError = invalidTime);
    }
    if (!valid || invalidTime) return;
    final day = instant == null ? _day : utcDay(instant.toUtc().add(_utcPlus7));
    Navigator.pop(
      context,
      Entry(
        id: widget.id,
        day: day,
        kind: _kind,
        amount: parseVnd(_amount.text)!,
        category: _automatic
            ? 'Khác'
            : widget.apiCategories[_category] ?? _category!,
        classificationMode: _automatic ? 'auto' : 'manual',
        note: _note.text.trim(),
        categoryCode: _live ? (_automatic ? 'other' : _category) : null,
        timestamp: timestamp,
        incomingTransfer: _bank ? widget.original!.incomingTransfer : _incoming,
        source: widget.original?.source ?? 'cash',
        walletId: widget.original?.walletId,
        providerContent: widget.original?.providerContent,
        needsReview: widget.original?.needsReview ?? false,
        transferId: widget.original?.transferId,
        customCategoryId:
            _suggestedCustomId ??
            (_category == widget.original?.categoryCode &&
                    _kind == widget.original?.kind
                ? widget.original?.customCategoryId
                : null),
        customCategoryName:
            _category == widget.original?.categoryCode &&
                _kind == widget.original?.kind
            ? widget.original?.customCategoryName
            : null,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final categories = _live
        ? widget.apiCategories.keys.where(
            (code) => (code == 'transfer') == (_kind == EntryKind.transfer),
          )
        : {..._kind.categories, if (_category != null) _category!};
    final narrow = MediaQuery.sizeOf(context).width < 600;
    final cancel = TextButton(
      onPressed: () => Navigator.pop(context),
      child: const Text('Hủy'),
    );
    final save = FilledButton(onPressed: _submit, child: const Text('Lưu'));
    return AlertDialog(
      title: Text(widget.original == null ? 'Thêm giao dịch' : 'Sửa giao dịch'),
      insetPadding: EdgeInsets.symmetric(
        horizontal: narrow ? 16 : 40,
        vertical: 24,
      ),
      scrollable: true,
      content: SizedBox(
        width: 390,
        child: Form(
          key: _form,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextFormField(
                controller: _amount,
                readOnly: _bank,
                keyboardType: TextInputType.number,
                style: numberStyle(context, size: 22),
                decoration: const InputDecoration(labelText: 'Số tiền (VND)'),
                validator: (value) {
                  final amount = parseVnd(value ?? '');
                  return amount == null || amount <= 0
                      ? 'Nhập số nguyên VND lớn hơn 0.'
                      : null;
                },
              ),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: _bank ? null : _selectDay,
                icon: const Icon(Icons.calendar_today_outlined),
                label: Text(
                  _live ? 'Chọn ngày và giờ' : 'Ngày ${dateLabel(_day)}',
                ),
              ),
              if (_live) ...[
                ValueListenableBuilder(
                  valueListenable: _timestamp,
                  builder: (context, value, child) {
                    final local = parseTransactionTimestamp(
                      value.text.trim(),
                    )?.toUtc().add(_utcPlus7);
                    if (local != null) {
                      final time = TimeOfDay.fromDateTime(
                        local,
                      ).format(context);
                      return Text(
                        '${dateLabel(local)} · $time (UTC+7)',
                        style: TextStyle(color: SomayColor.of(context).muted),
                      );
                    }
                    if (_showTimeError && !_advancedTime) {
                      return Text(
                        'Chọn ngày và giờ giao dịch.',
                        style: TextStyle(color: SomayColor.of(context).rose),
                      );
                    }
                    return const SizedBox.shrink();
                  },
                ),
                Align(
                  alignment: Alignment.centerLeft,
                  child: TextButton.icon(
                    onPressed: () =>
                        setState(() => _advancedTime = !_advancedTime),
                    icon: Icon(
                      _advancedTime ? Icons.expand_less : Icons.expand_more,
                    ),
                    label: Text(
                      _advancedTime
                          ? 'Ẩn thời điểm nâng cao'
                          : 'Thời điểm nâng cao',
                    ),
                  ),
                ),
                if (_advancedTime)
                  TextFormField(
                    controller: _timestamp,
                    readOnly: _bank,
                    decoration: const InputDecoration(
                      labelText: 'Thời điểm (ISO-8601)',
                      helperText: 'Ví dụ 2026-11-01T12:00:00+07:00',
                    ),
                    validator: (value) =>
                        parseTransactionTimestamp((value ?? '').trim()) == null
                        ? 'Nhập đầy đủ ngày, giờ và múi giờ giao dịch.'
                        : null,
                  ),
              ],
              const SizedBox(height: 12),
              DropdownButtonFormField<EntryKind>(
                initialValue: _kind,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Loại giao dịch'),
                items: [
                  for (final kind in EntryKind.values.where(
                    (kind) =>
                        !_bank ||
                        kind == EntryKind.transfer ||
                        kind.name ==
                            (widget.original!.incomingTransfer
                                ? 'income'
                                : 'expense'),
                  ))
                    DropdownMenuItem(value: kind, child: Text(kind.label)),
                ],
                onChanged: _linked
                    ? null
                    : (value) {
                        if (_bank &&
                            value != EntryKind.transfer &&
                            value?.name !=
                                (widget.original!.incomingTransfer
                                    ? 'income'
                                    : 'expense'))
                          return;
                        if (value == null || value == _kind) return;
                        setState(() {
                          _kind = value;
                          _suggestedCustomId = null;
                          _category =
                              widget.original == null &&
                                  widget.repository != null &&
                                  value != EntryKind.transfer
                              ? '__auto__'
                              : null;
                        });
                      },
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                key: ValueKey('${_kind.name}:$_category'),
                initialValue: _category,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Danh mục'),
                items: [
                  if (widget.original == null &&
                      widget.repository != null &&
                      _kind != EntryKind.transfer)
                    const DropdownMenuItem(
                      value: '__auto__',
                      child: Text('Tự phân loại theo nội dung'),
                    ),
                  for (final name in categories)
                    DropdownMenuItem(
                      value: name,
                      child: Text(widget.apiCategories[name] ?? name),
                    ),
                ],
                onChanged: _linked
                    ? null
                    : (value) => setState(() {
                        _category = value;
                        _suggestedCustomId = null;
                      }),
                validator: (value) => value == null ? 'Chọn danh mục.' : null,
              ),
              if (_live && _kind == EntryKind.transfer)
                SwitchListTile(
                  title: const Text('Tiền chuyển vào'),
                  value: _incoming,
                  onChanged: _bank
                      ? null
                      : (value) => setState(() => _incoming = value),
                ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _note,
                decoration: const InputDecoration(labelText: 'Ghi chú'),
                onChanged: (_) => setState(() {}),
              ),
              if (widget.repository != null &&
                  _kind != EntryKind.transfer &&
                  !_linked) ...[
                const SizedBox(height: 12),
                ClassificationSuggestions(
                  repository: widget.repository!,
                  kind: _kind.name,
                  content: _bank
                      ? (widget.original?.providerContent ?? '')
                      : _note.text,
                  onSelected: (selection) => setState(() {
                    _category = selection['category'] as String;
                    _suggestedCustomId = selection['category_id'] as String?;
                  }),
                ),
              ],
            ],
          ),
        ),
      ),
      actions: narrow
          ? [
              Row(
                children: [
                  cancel,
                  const SizedBox(width: 8),
                  Expanded(child: save),
                ],
              ),
            ]
          : [cancel, save],
    );
  }
}
