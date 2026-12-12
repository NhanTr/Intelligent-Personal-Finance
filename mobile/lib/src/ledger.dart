import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'demo_repository.dart';
import 'design.dart';
import 'finance.dart';

class LedgerScreen extends StatefulWidget {
  const LedgerScreen({
    required this.repository,
    required this.account,
    required this.entries,
    required this.onChange,
    super.key,
  });

  final AppRepository repository;
  final DemoAccount account;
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
    final repo = widget.repository;
    if (repo is! ApiRepository) return;
    try {
      final data = await repo.bankingRequest('GET', '/wallets');
      if (!mounted) return;
      setState(
        () => _walletNames = {
          for (final w in (data['items'] as List).cast<Map>())
            w['wallet_id'] as String:
                '${w['name']}${w['account_number'] == null ? '' : ' · ${w['account_number']}'}',
        },
      );
    } on RequestFailure {
      /* The transaction list still works if wallet names are unavailable. */
    }
  }

  int _visible = _pageSize;

  Future<void> addEntry() => _edit();

  Future<void> _edit([Entry? existing]) async {
    if (_writing) return;
    final draft = await showDialog<Entry>(
      context: context,
      builder: (context) => _EntryEditor(
        original: existing,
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
    final repo = widget.repository;
    if (repo is! ApiRepository || entry.transferId == null) return;
    await _write(() async {
      await repo.bankingRequest('DELETE', '/transfers/${entry.transferId}');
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
      children: [
        Wrap(
          spacing: 10,
          runSpacing: 8,
          children: [
            FilledButton.icon(
              onPressed: _writing ? null : addEntry,
              icon: const Icon(Icons.add),
              label: const Text('Thêm giao dịch'),
            ),
          ],
        ),
        const SizedBox(height: 16),
        if (widget.entries.isNotEmpty)
          Panel(
            child: Wrap(
              spacing: 12,
              runSpacing: 12,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                SizedBox(
                  width: 184,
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
                        child: Text('Tất cả loại'),
                      ),
                      for (final kind in EntryKind.values)
                        DropdownMenuItem(value: kind, child: Text(kind.label)),
                    ],
                    onChanged: (value) => setState(() {
                      _kind = value;
                      _visible = _pageSize;
                    }),
                    hint: const Text('Tất cả loại'),
                  ),
                ),
                SizedBox(
                  width: 184,
                  child: DropdownButtonFormField<String?>(
                    key: ValueKey((category, categories.join('|'))),
                    initialValue: category,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Danh mục'),
                    items: [
                      const DropdownMenuItem(
                        value: null,
                        child: Text('Tất cả danh mục'),
                      ),
                      for (final option in categories)
                        DropdownMenuItem(value: option, child: Text(option)),
                    ],
                    onChanged: (value) => setState(() {
                      _category = value;
                      _visible = _pageSize;
                    }),
                    hint: const Text('Tất cả danh mục'),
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
                Wrap(
                  spacing: 14,
                  runSpacing: 6,
                  children: [
                    Text('${filtered.length} giao dịch'),
                    Text('Thu ${money(summary.income)}'),
                    Text('Chi ${money(summary.expenses)}'),
                    Text('Chênh ${money(summary.balance)}'),
                  ],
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
    final (sign, color) = switch (entry.kind) {
      EntryKind.income => ('+', SomayColor.teal),
      EntryKind.expense => ('−', SomayColor.rose),
      EntryKind.transfer => ('', SomayColor.muted),
    };
    return Column(
      children: [
        Row(
          children: [
            Expanded(
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      entry.category,
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      '${dateLabel(entry.day)} · ${entry.kind.label}',
                      style: const TextStyle(
                        color: SomayColor.muted,
                        fontSize: 12,
                      ),
                    ),
                    Text(
                      entry.bank
                          ? 'SePay · ${entry.needsReview ? 'Cần xem lại' : 'Đã phân loại'}'
                          : entry.source == 'cash'
                          ? 'Tiền mặt'
                          : 'Dữ liệu cũ',
                      style: const TextStyle(
                        color: SomayColor.muted,
                        fontSize: 12,
                      ),
                    ),
                    if (walletName != null)
                      Text(
                        walletName!,
                        style: const TextStyle(
                          color: SomayColor.muted,
                          fontSize: 12,
                        ),
                      ),
                    if (entry.providerContent != null)
                      Text(
                        entry.providerContent!,
                        style: const TextStyle(color: SomayColor.muted),
                      ),
                    if (entry.note.isNotEmpty)
                      Text(
                        entry.note,
                        style: const TextStyle(color: SomayColor.muted),
                      ),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 6),
            Flexible(
              child: Text(
                '$sign${money(entry.amount)}',
                textAlign: TextAlign.right,
                style: numberStyle(context, color: color, size: 14),
              ),
            ),
            PopupMenuButton<_EntryAction>(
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
  });
  final Map<String, String> apiCategories;
  final String id;
  final Entry? original;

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
      ? widget.original?.categoryCode
      : widget.original?.category;
  bool get _bank => widget.original?.bank ?? false;
  bool get _linked => widget.original?.transferId != null;
  bool get _live => widget.apiCategories.isNotEmpty;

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
    if (!_form.currentState!.validate()) return;
    final timestamp = _live ? _timestamp.text.trim() : null;
    final instant = timestamp == null
        ? null
        : parseTransactionTimestamp(timestamp);
    final day = instant == null ? _day : utcDay(instant.toUtc().add(_utcPlus7));
    Navigator.pop(
      context,
      Entry(
        id: widget.id,
        day: day,
        kind: _kind,
        amount: parseVnd(_amount.text)!,
        category: widget.apiCategories[_category] ?? _category!,
        note: _note.text.trim(),
        categoryCode: _live ? _category : null,
        timestamp: timestamp,
        incomingTransfer: _bank ? widget.original!.incomingTransfer : _incoming,
        source: widget.original?.source ?? 'cash',
        walletId: widget.original?.walletId,
        providerContent: widget.original?.providerContent,
        needsReview: widget.original?.needsReview ?? false,
        transferId: widget.original?.transferId,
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
    return AlertDialog(
      title: Text(widget.original == null ? 'Thêm giao dịch' : 'Sửa giao dịch'),
      scrollable: true,
      content: SizedBox(
        width: 390,
        child: Form(
          key: _form,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              OutlinedButton.icon(
                onPressed: _bank ? null : _selectDay,
                icon: const Icon(Icons.calendar_today_outlined),
                label: Text(
                  _live ? 'Chọn ngày và giờ' : 'Ngày ${dateLabel(_day)}',
                ),
              ),
              const SizedBox(height: 12),
              if (_live) ...[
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
                const SizedBox(height: 12),
              ],
              DropdownButtonFormField<EntryKind>(
                initialValue: _kind,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Loại giao dịch'),
                items: [
                  for (final kind in EntryKind.values.where(
                    (k) =>
                        !_bank ||
                        k == EntryKind.transfer ||
                        k.name ==
                            (widget.original!.incomingTransfer
                                ? "income"
                                : "expense"),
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
                                    ? "income"
                                    : "expense"))
                          return;
                        if (value != null && value != _kind)
                          setState(() {
                            _kind = value;
                            _category = null;
                          });
                      },
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                key: ValueKey(_kind),
                initialValue: _category,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Danh mục'),
                items: [
                  for (final name in categories)
                    DropdownMenuItem(
                      value: name,
                      child: Text(widget.apiCategories[name] ?? name),
                    ),
                ],
                onChanged: _linked ? null : (value) => _category = value,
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
                controller: _amount,
                readOnly: _bank,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: 'Số tiền (VND)'),
                validator: (value) {
                  final amount = parseVnd(value ?? '');
                  return amount == null || amount <= 0
                      ? 'Nhập số nguyên VND lớn hơn 0.'
                      : null;
                },
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _note,
                decoration: const InputDecoration(labelText: 'Ghi chú'),
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Hủy'),
        ),
        FilledButton(onPressed: _submit, child: const Text('Lưu')),
      ],
    );
  }
}
