import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'category_icons.dart';
import 'classification_suggestions.dart';
import 'design.dart';

const categoryColors = <String, Color>{
  'blue': Color(0xFF245BC0),
  'teal': Color(0xFF13766E),
  'rose': Color(0xFFAF365B),
  'amber': Color(0xFF996000),
  'violet': Color(0xFF7552B5),
};

bool categoryMatches(String code, String kind) =>
    code != 'transfer' &&
    (code == 'other' ||
        (kind == 'income') == (code == 'salary' || code == 'bonus'));

Future<T?> showLedgerSheet<T>(BuildContext context, Widget child) {
  if (MediaQuery.sizeOf(context).width < 600) {
    return showModalBottomSheet<T>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (context) => Padding(
        padding: EdgeInsets.only(
          bottom: MediaQuery.viewInsetsOf(context).bottom,
        ),
        child: SizedBox(
          height: MediaQuery.sizeOf(context).height * .82,
          child: child,
        ),
      ),
    );
  }
  return showDialog<T>(
    context: context,
    builder: (_) => Dialog(
      clipBehavior: Clip.antiAlias,
      child: SizedBox(width: 620, height: 680, child: child),
    ),
  );
}

IconData _iconOf(Map<String, dynamic> category) => categoryIcon(
  group: category['category'] as String?,
  icon: category['icon'] as String?,
  // Built-in groups have their own icon; only a personal name needs reading.
  name: category['category_id'] == null ? null : category['name'] as String?,
);

Future<List<Map<String, dynamic>>> loadCustomCategories(
  ApiRepository repo,
) async {
  final data = await repo.bankingRequest('GET', '/custom-categories');
  return (data['items'] as List).cast<Map<String, dynamic>>();
}

Future<Map<String, dynamic>?> chooseLedgerCategory(
  BuildContext context,
  ApiRepository repo,
  String kind, {
  String? transactionId,
  String content = '',
  bool bank = false,
}) => showLedgerSheet<Map<String, dynamic>>(
  context,
  _CategoryPicker(
    repo: repo,
    kind: kind,
    transactionId: transactionId,
    content: content,
    bank: bank,
  ),
);

class _CategoryPicker extends StatefulWidget {
  const _CategoryPicker({
    required this.repo,
    required this.kind,
    this.transactionId,
    this.content = '',
    this.bank = false,
  });
  final ApiRepository repo;
  final String kind;
  final String? transactionId;
  final String content;

  /// Only a bank line can be the owner's own money moving; cash transfers link two wallets.
  final bool bank;
  @override
  State<_CategoryPicker> createState() => _CategoryPickerState();
}

class _CategoryPickerState extends State<_CategoryPicker> {
  late Future<List<Map<String, dynamic>>> _custom = loadCustomCategories(
    widget.repo,
  );
  String _search = '';
  @override
  Widget build(BuildContext context) => Column(
    children: [
      _SheetHeader('Chọn danh mục'),
      if (widget.transactionId != null && widget.content.isNotEmpty)
        Padding(
          padding: const EdgeInsets.fromLTRB(24, 0, 24, SomayGap.control),
          child: ClassificationSuggestions(
            repository: widget.repo,
            kind: widget.kind,
            content: widget.content,
            transactionId: widget.transactionId,
            onSelected: (selection) => Navigator.pop(context, selection),
          ),
        ),
      Padding(
        padding: const EdgeInsets.fromLTRB(24, 0, 24, SomayGap.control),
        child: TextField(
          autofocus: false,
          decoration: const InputDecoration(
            labelText: 'Tìm danh mục',
            prefixIcon: Icon(Icons.search),
          ),
          onChanged: (s) => setState(() => _search = s.toLowerCase()),
        ),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(24, 0, 24, SomayGap.control),
        child: Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton.icon(
            icon: const Icon(Icons.add),
            label: const Text('Tạo danh mục'),
            onPressed: () async {
              final created = await editCustomCategory(
                context,
                widget.repo,
                kind: widget.kind,
              );
              if (created != null && mounted) Navigator.pop(context, created);
            },
          ),
        ),
      ),
      Expanded(
        child: FutureBuilder<List<Map<String, dynamic>>>(
          future: _custom,
          builder: (context, snap) {
            if (snap.hasError)
              return _LoadError(
                snap.error,
                () =>
                    setState(() => _custom = loadCustomCategories(widget.repo)),
              );
            if (!snap.hasData)
              return const Center(child: CircularProgressIndicator());
            final options =
                [
                      for (final c in snap.data!)
                        if (c['type'] == widget.kind && c['archived'] != true)
                          c,
                      for (final c in widget.repo.categories.entries)
                        if (categoryMatches(c.key, widget.kind) ||
                            widget.bank && c.key == 'transfer')
                          <String, dynamic>{
                            'name': c.value,
                            'category': c.key,
                            'color': 'blue',
                          },
                    ]
                    .where(
                      (c) =>
                          (c['name'] as String).toLowerCase().contains(_search),
                    )
                    .toList();
            if (options.isEmpty)
              return const Center(
                child: Text('Không tìm thấy danh mục. Bạn có thể tạo mới.'),
              );
            return ListView.builder(
              padding: const EdgeInsets.fromLTRB(8, 0, 8, 24),
              itemCount: options.length,
              itemBuilder: (context, i) {
                final c = options[i];
                return ListTile(
                  minVerticalPadding: 12,
                  leading: Icon(_iconOf(c), color: categoryColors[c['color']]),
                  title: Text(c['name'] as String),
                  subtitle: c['category_id'] == null
                      ? null
                      : Text(
                          'Nhóm ${widget.repo.categories[c['category']] ?? c['category']}',
                        ),
                  onTap: () => Navigator.pop(context, c),
                );
              },
            );
          },
        ),
      ),
    ],
  );
}

Future<Map<String, dynamic>?> editCustomCategory(
  BuildContext context,
  ApiRepository repo, {
  String kind = 'expense',
  Map<String, dynamic>? original,
}) => showLedgerSheet<Map<String, dynamic>>(
  context,
  _CategoryForm(repo: repo, kind: kind, original: original),
);

class _CategoryForm extends StatefulWidget {
  const _CategoryForm({required this.repo, required this.kind, this.original});
  final ApiRepository repo;
  final String kind;
  final Map<String, dynamic>? original;
  @override
  State<_CategoryForm> createState() => _CategoryFormState();
}

class _CategoryFormState extends State<_CategoryForm> {
  final _form = GlobalKey<FormState>();
  late final _name = TextEditingController(
    text: widget.original?['name'] as String? ?? '',
  );
  late String _kind = widget.original?['type'] as String? ?? widget.kind;
  late String _group = widget.original?['category'] as String? ?? 'other';
  late String _icon = widget.original?['icon'] as String? ?? 'category';

  /// Until someone picks an icon, it follows the name.
  late bool _iconPicked = _icon != 'category';

  void _named(String name) {
    if (_iconPicked) return;
    final icon = iconKeyForName(name) ?? 'category';
    if (icon != _icon) setState(() => _icon = icon);
  }

  @override
  void initState() {
    super.initState();
    if (!_iconPicked) _icon = iconKeyForName(_name.text) ?? 'category';
  }

  late String _color = widget.original?['color'] as String? ?? 'blue';
  bool _busy = false;
  String? _error;
  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final old = widget.original;
      final result = await widget.repo.bankingRequest(
        old == null ? 'POST' : 'PATCH',
        old == null
            ? '/custom-categories'
            : '/custom-categories/${old['category_id']}',
        body: {
          'name': _name.text.trim(),
          'icon': _icon,
          'color': _color,
          if (old == null) 'type': _kind,
          if (old == null) 'category': _group,
        },
      );
      if (mounted) Navigator.pop(context, result);
    } on RequestFailure catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_busy,
    child: Column(
      children: [
        _SheetHeader(
          widget.original == null ? 'Tạo danh mục' : 'Sửa danh mục',
          busy: _busy,
        ),
        Expanded(
          child: SmoothScrollView(
            padding: const EdgeInsets.fromLTRB(24, 8, 24, 8),
            child: Form(
              key: _form,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  TextFormField(
                    controller: _name,
                    maxLength: 60,
                    enabled: !_busy,
                    onChanged: _named,
                    decoration: const InputDecoration(
                      labelText: 'Tên danh mục',
                      hintText: 'Ví dụ: Cà phê',
                    ),
                    validator: (s) => s == null || s.trim().isEmpty
                        ? 'Nhập tên danh mục.'
                        : null,
                  ),
                  const SizedBox(height: 12),
                  DropdownButtonFormField<String>(
                    initialValue: _kind,
                    decoration: const InputDecoration(labelText: 'Thu hay chi'),
                    items: const [
                      DropdownMenuItem(value: 'expense', child: Text('Chi')),
                      DropdownMenuItem(value: 'income', child: Text('Thu')),
                    ],
                    onChanged: _busy || widget.original != null
                        ? null
                        : (s) => setState(() {
                            _kind = s!;
                            _group = 'other';
                          }),
                  ),
                  const SizedBox(height: 16),
                  DropdownButtonFormField<String>(
                    key: ValueKey((_kind, _group)),
                    initialValue: _group,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Thuộc nhóm'),
                    items: [
                      for (final c in widget.repo.categories.entries)
                        if (categoryMatches(c.key, _kind))
                          DropdownMenuItem(value: c.key, child: Text(c.value)),
                    ],
                    onChanged: _busy || widget.original != null
                        ? null
                        : (s) => setState(() => _group = s!),
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    'Báo cáo tổng quan gộp theo nhóm này. Nhóm được giữ cố định sau khi tạo.',
                  ),
                  const SizedBox(height: 20),
                  const Text('Biểu tượng'),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: SomayGap.control,
                    runSpacing: SomayGap.control,
                    children: [
                      for (final c in categoryIcons.entries)
                        ChoiceChip(
                          label: Icon(c.value),
                          tooltip: c.key,
                          selected: _icon == c.key,
                          onSelected: _busy
                              ? null
                              : (_) => setState(() {
                                  _icon = c.key;
                                  _iconPicked = true;
                                }),
                        ),
                    ],
                  ),
                  const SizedBox(height: 20),
                  const Text('Màu sắc'),
                  const SizedBox(height: SomayGap.control),
                  Wrap(
                    spacing: SomayGap.control,
                    runSpacing: SomayGap.control,
                    children: [
                      for (final c in categoryColors.entries)
                        ChoiceChip(
                          label: Icon(Icons.circle, color: c.value),
                          tooltip: c.key,
                          selected: _color == c.key,
                          onSelected: _busy
                              ? null
                              : (_) => setState(() => _color = c.key),
                        ),
                    ],
                  ),
                  if (_error != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 16),
                      child: Text(
                        _error!,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(24, 12, 24, 24),
          child: SizedBox(
            width: double.infinity,
            child: FilledButton(
              onPressed: _busy ? null : _save,
              child: Text(_busy ? 'Đang lưu…' : 'Lưu danh mục'),
            ),
          ),
        ),
      ],
    ),
  );
}

Future<void> editCategoryRule(
  BuildContext context,
  ApiRepository repo, {
  Map<String, dynamic>? original,
  Map<String, dynamic>? selection,
  String kind = 'expense',
}) => showLedgerSheet<void>(
  context,
  _RuleForm(repo: repo, original: original, selection: selection, kind: kind),
);

class _RuleForm extends StatefulWidget {
  const _RuleForm({
    required this.repo,
    required this.kind,
    this.original,
    this.selection,
  });
  final ApiRepository repo;
  final String kind;
  final Map<String, dynamic>? original, selection;
  @override
  State<_RuleForm> createState() => _RuleFormState();
}

class _RuleFormState extends State<_RuleForm> {
  late final _keyword = TextEditingController(
    text: widget.original?['keyword'] as String? ?? '',
  );
  late String _kind = widget.original?['type'] as String? ?? widget.kind;
  late Map<String, dynamic>? _selection =
      widget.selection ??
      (widget.original == null
          ? null
          : {
              'category': widget.original!['category'],
              'category_id': widget.original!['custom_category_id'],
              'name':
                  widget.original!['display_name'] ??
                  widget.repo.categories[widget.original!['category']],
            });
  bool _busy = false;
  String? _error;
  @override
  void dispose() {
    _keyword.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_keyword.text.trim().length < 2 || _selection == null) {
      setState(() => _error = 'Nhập từ khóa ít nhất 2 ký tự và chọn danh mục.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await widget.repo.bankingRequest(
        widget.original == null ? 'POST' : 'PATCH',
        widget.original == null
            ? '/category-rules'
            : '/category-rules/${widget.original!['rule_id']}',
        body: {
          'keyword': _keyword.text.trim(),
          'type': _kind,
          'category': _selection!['category'],
          'custom_category_id': _selection!['category_id'],
        },
      );
      if (mounted) Navigator.pop(context);
    } on RequestFailure catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_busy,
    child: Column(
      children: [
        _SheetHeader(
          widget.original == null ? 'Ghi nhớ phân loại' : 'Sửa quy tắc',
          busy: _busy,
        ),
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(24, 0, 24, 8),
            children: [
              const Text(
                'Áp dụng cho giao dịch mới và giao dịch đang chờ phân loại. Danh mục đã có được giữ nguyên.',
              ),
              const SizedBox(height: 20),
              TextField(
                controller: _keyword,
                maxLength: 200,
                enabled: !_busy,
                decoration: const InputDecoration(
                  labelText: 'Nội dung có từ khóa',
                  hintText: 'Ví dụ: HIGHLANDS',
                ),
              ),
              const SizedBox(height: 16),
              DropdownButtonFormField<String>(
                initialValue: _kind,
                decoration: const InputDecoration(labelText: 'Chiều giao dịch'),
                items: const [
                  DropdownMenuItem(value: 'expense', child: Text('Tiền ra')),
                  DropdownMenuItem(value: 'income', child: Text('Tiền vào')),
                ],
                onChanged: _busy
                    ? null
                    : (s) => setState(() {
                        _kind = s!;
                        _selection = null;
                      }),
              ),
              const SizedBox(height: 20),
              OutlinedButton.icon(
                icon: const Icon(Icons.category_outlined),
                label: Text(_selection?['name'] as String? ?? 'Chọn danh mục'),
                onPressed: _busy
                    ? null
                    : () async {
                        final selected = await chooseLedgerCategory(
                          context,
                          widget.repo,
                          _kind,
                        );
                        if (selected != null && mounted)
                          setState(() => _selection = selected);
                      },
              ),
              const SizedBox(height: 16),
              const Text(
                'Nếu nhiều quy tắc cùng khớp nhưng khác danh mục, giao dịch sẽ được đánh dấu Cần phân loại.',
              ),
              if (_error != null)
                Padding(
                  padding: const EdgeInsets.only(top: 16),
                  child: Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(24, 12, 24, 24),
          child: SizedBox(
            width: double.infinity,
            child: FilledButton(
              onPressed: _busy ? null : _save,
              child: Text(_busy ? 'Đang lưu…' : 'Lưu quy tắc'),
            ),
          ),
        ),
      ],
    ),
  );
}

Future<void> openCategoryManagement(BuildContext context, ApiRepository repo) =>
    showLedgerSheet<void>(context, _CategoryManagement(repo: repo));

class _CategoryManagement extends StatefulWidget {
  const _CategoryManagement({required this.repo});
  final ApiRepository repo;
  @override
  State<_CategoryManagement> createState() => _CategoryManagementState();
}

class _CategoryManagementState extends State<_CategoryManagement> {
  List<Map<String, dynamic>>? _custom, _rules;
  bool _rulesTab = false, _busy = false;
  String? _error;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final results = await Future.wait([
        loadCustomCategories(widget.repo),
        widget.repo
            .bankingRequest('GET', '/category-rules')
            .then((r) => (r['items'] as List).cast<Map<String, dynamic>>()),
      ]);
      if (mounted)
        setState(() {
          _custom = results[0];
          _rules = results[1];
          _error = null;
        });
    } on RequestFailure catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _mutate(Future<void> Function() action) async {
    setState(() => _busy = true);
    try {
      await action();
      await _load();
    } on RequestFailure catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _delete(Map<String, dynamic> category) async {
    final used = category['transaction_count'] as int? ?? 0;
    final rules = category['rule_count'] as int? ?? 0;
    final group = widget.repo.categories[category['category']];
    final confirm = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(
          'Xóa danh mục ${category['type'] == 'income' ? 'Thu' : 'Chi'} “${category['name']}”?',
        ),
        content: Text(
          [
            used == 0
                ? 'Chưa có giao dịch nào dùng danh mục này.'
                : '$used giao dịch đang dùng sẽ được giữ lại và chuyển về nhóm $group.',
            if (rules > 0)
              '$rules quy tắc tự động dùng danh mục này cũng bị xóa.',
            'Không thể hoàn tác.',
          ].join('\n\n'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('Hủy'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('Xóa'),
          ),
        ],
      ),
    );
    if (confirm != true || !mounted) return;
    await _mutate(
      () => widget.repo.bankingRequest(
        'DELETE',
        '/custom-categories/${category['category_id']}',
      ),
    );
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_busy,
    child: Column(
      children: [
        _SheetHeader('Danh mục & quy tắc', busy: _busy),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 24),
          child: Align(
            alignment: Alignment.centerLeft,
            child: Wrap(
              spacing: SomayGap.control,
              runSpacing: SomayGap.control,
              children: [
                ChoiceChip(
                  label: const Text('Danh mục riêng'),
                  selected: !_rulesTab,
                  onSelected: (_) => setState(() => _rulesTab = false),
                ),
                ChoiceChip(
                  label: const Text('Quy tắc tự động'),
                  selected: _rulesTab,
                  onSelected: (_) => setState(() => _rulesTab = true),
                ),
              ],
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(24, 12, 24, 12),
          child: Align(
            alignment: Alignment.centerLeft,
            child: FilledButton.icon(
              icon: const Icon(Icons.add),
              label: Text(_rulesTab ? 'Thêm quy tắc' : 'Tạo danh mục'),
              onPressed: _busy
                  ? null
                  : () async {
                      if (_rulesTab) {
                        await editCategoryRule(context, widget.repo);
                      } else {
                        await editCustomCategory(context, widget.repo);
                      }
                      await _load();
                    },
            ),
          ),
        ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 0, 24, 12),
            child: Text(
              _error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
        Expanded(
          child: _custom == null || _rules == null
              ? _error == null
                    ? const Center(child: CircularProgressIndicator())
                    : _LoadError(_error, _load)
              : ListView(
                  padding: const EdgeInsets.fromLTRB(8, 0, 8, 24),
                  children: [
                    if ((_rulesTab ? _rules! : _custom!).isEmpty)
                      const Padding(
                        padding: EdgeInsets.symmetric(horizontal: 16),
                        child: Text(
                          'Chưa có mục nào. Bấm nút phía trên để bắt đầu.',
                        ),
                      ),
                    if (_rulesTab) ...[
                      const Padding(
                        padding: EdgeInsets.fromLTRB(16, 0, 16, 12),
                        child: Text(
                          'Quy tắc áp dụng cho giao dịch mới và giao dịch đang chờ phân loại. Danh mục đã lưu trữ sẽ ngừng áp dụng.',
                        ),
                      ),
                      for (final r in _rules!)
                        Builder(
                          builder: (context) {
                            final custom = _custom!
                                .where(
                                  (c) =>
                                      c['category_id'] ==
                                      r['custom_category_id'],
                                )
                                .firstOrNull;
                            final name =
                                custom?['name'] ??
                                widget.repo.categories[r['category']];
                            return ListTile(
                              title: Text('${r['keyword']} → $name'),
                              subtitle: Text(
                                '${r['type'] == 'income'
                                    ? 'Tiền vào'
                                    : r['type'] == 'expense'
                                    ? 'Tiền ra'
                                    : 'Cả hai chiều'}${custom?['archived'] == true ? ' · Đã ngừng áp dụng' : ''}',
                              ),
                              onTap: _busy
                                  ? null
                                  : () async {
                                      await editCategoryRule(
                                        context,
                                        widget.repo,
                                        original: {...r, 'display_name': name},
                                      );
                                      await _load();
                                    },
                              trailing: IconButton(
                                tooltip: 'Xóa quy tắc',
                                icon: const Icon(Icons.delete_outline),
                                onPressed: _busy
                                    ? null
                                    : () async {
                                        final confirm = await showDialog<bool>(
                                          context: context,
                                          builder: (c) => AlertDialog(
                                            title: const Text('Xóa quy tắc?'),
                                            content: const Text(
                                              'Giao dịch đã phân loại vẫn được giữ nguyên.',
                                            ),
                                            actions: [
                                              TextButton(
                                                onPressed: () =>
                                                    Navigator.pop(c, false),
                                                child: const Text('Hủy'),
                                              ),
                                              FilledButton(
                                                onPressed: () =>
                                                    Navigator.pop(c, true),
                                                child: const Text('Xóa'),
                                              ),
                                            ],
                                          ),
                                        );
                                        if (confirm == true)
                                          await _mutate(() async {
                                            await widget.repo.bankingRequest(
                                              'DELETE',
                                              '/category-rules/${r['rule_id']}',
                                            );
                                          });
                                      },
                              ),
                            );
                          },
                        ),
                    ] else
                      for (final c in _custom!)
                        ListTile(
                          leading: Icon(
                            _iconOf(c),
                            color: categoryColors[c['color']],
                          ),
                          title: Text(c['name'] as String),
                          subtitle: Text(
                            '${c['type'] == 'income' ? 'Thu' : 'Chi'} · Nhóm ${widget.repo.categories[c['category']]}${c['archived'] == true ? ' · Đã lưu trữ' : ''}',
                          ),
                          onTap: _busy
                              ? null
                              : () async {
                                  await editCustomCategory(
                                    context,
                                    widget.repo,
                                    original: c,
                                  );
                                  await _load();
                                },
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              IconButton(
                                tooltip: c['archived'] == true
                                    ? 'Khôi phục danh mục'
                                    : 'Lưu trữ danh mục',
                                icon: Icon(
                                  c['archived'] == true
                                      ? Icons.unarchive_outlined
                                      : Icons.archive_outlined,
                                ),
                                onPressed: _busy
                                    ? null
                                    : () => _mutate(() async {
                                        await widget.repo.bankingRequest(
                                          'PATCH',
                                          '/custom-categories/${c['category_id']}',
                                          body: {
                                            'archived': c['archived'] != true,
                                          },
                                        );
                                      }),
                              ),
                              IconButton(
                                tooltip: 'Xóa danh mục',
                                icon: const Icon(Icons.delete_outline),
                                onPressed: _busy ? null : () => _delete(c),
                              ),
                            ],
                          ),
                        ),
                  ],
                ),
        ),
      ],
    ),
  );
}

class _SheetHeader extends StatelessWidget {
  const _SheetHeader(this.title, {this.busy = false});
  final String title;
  final bool busy;
  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(24, 12, 8, 12),
    child: Row(
      children: [
        Expanded(
          child: Text(title, style: Theme.of(context).textTheme.titleLarge),
        ),
        IconButton(
          tooltip: 'Đóng',
          onPressed: busy ? null : () => Navigator.pop(context),
          icon: const Icon(Icons.close),
        ),
      ],
    ),
  );
}

class _LoadError extends StatelessWidget {
  const _LoadError(this.error, this.retry);
  final Object? error;
  final VoidCallback retry;
  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(20),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            error is RequestFailure
                ? (error as RequestFailure).message
                : 'Không tải được danh mục.',
          ),
          const SizedBox(height: SomayGap.field),
          OutlinedButton(onPressed: retry, child: const Text('Thử lại')),
        ],
      ),
    ),
  );
}
