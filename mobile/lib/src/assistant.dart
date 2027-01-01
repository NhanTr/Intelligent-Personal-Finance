import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';

/// One reply from `/assistant/ask`. Every sentence in it is written by the server.
class AssistantReply {
  AssistantReply(Map<String, dynamic> data)
    : questionId = data['question_id'] as int?,
      status = data['status'] as String,
      meaning = data['meaning'] as String?,
      understoodAs = data['understood_as'] as String? ?? '',
      learned = data['learned'] as bool? ?? false,
      title = data['title'] as String? ?? '',
      message = data['message'] as String? ?? '',
      warning = data['warning'] as bool? ?? false,
      open = data['open'] as String?,
      draft = data['draft'] as Map<String, dynamic>?,
      facts = [
        for (final fact in (data['facts'] as List? ?? []).cast<Map>())
          (label: fact['label'] as String, value: fact['value'] as String),
      ],
      choices = [
        for (final choice in (data['choices'] as List? ?? []).cast<Map>())
          (
            meaning: choice['meaning'] as String,
            label: choice['label'] as String,
          ),
      ];

  final int? questionId;
  final String status;
  final String? meaning;
  final String understoodAs;
  final bool learned;
  final String title;
  final String message;
  final bool warning;
  final String? open;
  final Map<String, dynamic>? draft;
  final List<({String label, String value})> facts;
  final List<({String meaning, String label})> choices;

  /// The prepared payment. The category is left to the classifier, as in "Thêm giao dịch".
  Entry? entry(String id) {
    final data = draft;
    if (data == null) return null;
    final timestamp = data['timestamp'] as String;
    return Entry(
      id: id,
      day: parseDay(timestamp.substring(0, 10))!,
      kind: data['type'] == 'income' ? EntryKind.income : EntryKind.expense,
      amount: (data['amount_vnd'] as num).round(),
      category: 'Khác',
      categoryCode: 'other',
      classificationMode: 'auto',
      note: data['note'] as String,
      timestamp: timestamp,
      source: 'cash',
    );
  }
}

/// "Hỏi Sổ Mây": type a question or a payment in everyday words.
class AssistantCard extends StatefulWidget {
  const AssistantCard({
    required this.repository,
    required this.open,
    required this.record,
    super.key,
  });

  final ApiRepository repository;

  /// Opens the screen that an answer comes from.
  final ValueChanged<String> open;

  /// Saves a prepared payment, or opens the editor first. True: it is in the ledger.
  final Future<bool> Function(Entry entry, {required bool edit}) record;

  @override
  State<AssistantCard> createState() => _AssistantCardState();
}

class _AssistantCardState extends State<AssistantCard> {
  static const _examples = [
    'Trưa nay ăn bún 45k',
    'Tháng này ăn uống hết bao nhiêu?',
    'Còn được tiêu bao nhiêu?',
    'Mua tai nghe 1 triệu được không?',
  ];

  final _text = TextEditingController();
  final _focus = FocusNode();
  String _asked = '';
  AssistantReply? _reply;
  Entry? _entry;
  String? _category;
  String? _error;
  bool _busy = false;
  bool _choosing = false;
  bool _all = false;
  bool _saved = false;

  @override
  void dispose() {
    _text.dispose();
    _focus.dispose();
    super.dispose();
  }

  Future<void> _ask(String text, {String? meaning}) async {
    text = text.trim();
    if (text.isEmpty || _busy) return;
    final questionId = meaning == null ? null : _reply?.questionId;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final reply = AssistantReply(
        await widget.repository.bankingRequest(
          'POST',
          '/assistant/ask',
          body: {
            'text': text,
            if (meaning != null) 'meaning': meaning,
            if (questionId != null) 'question_id': questionId,
          },
        ),
      );
      final entry = reply.entry(widget.repository.newEntryId());
      final category = entry == null ? null : await _categoryOf(entry);
      if (!mounted) return;
      setState(() {
        _asked = text;
        _reply = reply;
        _entry = entry;
        _category = category;
        _choosing = reply.status == 'choose';
        _all = _saved = false;
        _text.clear();
      });
    } on RequestFailure catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// The category that saving will give, so the owner sees it before pressing Lưu.
  Future<String?> _categoryOf(Entry entry) async {
    try {
      final result = await widget.repository.bankingRequest(
        'POST',
        '/classification/preview',
        body: {'type': entry.kind.name, 'content': entry.note},
      );
      return result['needs_review'] == true
          ? null
          : widget.repository.categories[result['category']];
    } on RequestFailure {
      return null;
    }
  }

  Future<void> _record({required bool edit}) async {
    final entry = _entry;
    if (entry == null || _busy) return;
    setState(() => _busy = true);
    final saved = await widget.record(entry, edit: edit);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _saved = saved;
    });
  }

  @override
  Widget build(BuildContext context) => Panel(
    title: 'Hỏi Sổ Mây',
    icon: Icons.forum_outlined,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          controller: _text,
          focusNode: _focus,
          maxLength: 200,
          textInputAction: TextInputAction.send,
          onSubmitted: (value) {
            _ask(value);
            _focus.requestFocus();
          },
          decoration: InputDecoration(
            labelText: 'Hỏi hoặc ghi một khoản',
            hintText: 'Ví dụ: trưa nay ăn bún 45k',
            counterText: '',
            suffixIcon: _busy
                ? const Padding(
                    padding: EdgeInsets.all(14),
                    child: SizedBox.square(
                      dimension: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    ),
                  )
                : IconButton(
                    tooltip: 'Gửi câu hỏi',
                    onPressed: () => _ask(_text.text),
                    icon: const Icon(Icons.send_outlined),
                  ),
          ),
        ),
        if (_error != null) ...[
          const SizedBox(height: SomayGap.control),
          Text(
            _error!,
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        ],
        const SizedBox(height: SomayGap.field),
        if (_reply case final reply?)
          _answer(context, reply)
        else
          Wrap(
            spacing: SomayGap.control,
            runSpacing: SomayGap.control,
            children: [
              for (final example in _examples)
                ActionChip(
                  label: Text(example),
                  onPressed: _busy ? null : () => _ask(example),
                ),
            ],
          ),
      ],
    ),
  );

  Widget _answer(BuildContext context, AssistantReply reply) {
    final palette = SomayColor.of(context);
    final muted = TextStyle(color: palette.muted);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('“$_asked”', style: muted),
        const SizedBox(height: SomayGap.control),
        if (_choosing)
          ..._choices(reply)
        else ...[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (reply.warning) ...[
                Icon(Icons.warning_amber_rounded, color: palette.amber),
                const SizedBox(width: SomayGap.control),
              ],
              Expanded(
                child: Text(
                  _saved ? 'Đã ghi vào sổ' : reply.title,
                  style: const TextStyle(
                    fontSize: 17,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
          if (reply.message.isNotEmpty && !_saved) ...[
            const SizedBox(height: SomayGap.line),
            Text(reply.message),
          ],
          if (_entry case final entry?) ..._payment(entry),
          if (reply.facts.isNotEmpty) const SizedBox(height: SomayGap.field),
          for (final fact in reply.facts) _line(fact.label, fact.value),
          const SizedBox(height: SomayGap.field),
          Wrap(
            spacing: SomayGap.control,
            runSpacing: SomayGap.control,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              if (_entry != null && !_saved) ...[
                FilledButton(
                  onPressed: _busy ? null : () => _record(edit: false),
                  child: const Text('Lưu'),
                ),
                OutlinedButton(
                  onPressed: _busy ? null : () => _record(edit: true),
                  child: const Text('Sửa trước khi lưu'),
                ),
              ],
              if (reply.open case final screen?)
                OutlinedButton(
                  onPressed: () => widget.open(screen),
                  child: const Text('Xem chi tiết'),
                ),
              if (!_saved)
                TextButton(
                  onPressed: _busy
                      ? null
                      : () => setState(() => _choosing = true),
                  child: const Text('Không phải ý này'),
                ),
            ],
          ),
          const SizedBox(height: SomayGap.control),
          Text(
            reply.learned
                ? 'Hiểu là: ${reply.understoodAs}. Nhờ câu bạn đã chỉ trước đó.'
                : 'Hiểu là: ${reply.understoodAs}.',
            style: muted,
          ),
        ],
      ],
    );
  }

  List<Widget> _payment(Entry entry) => [
    const SizedBox(height: SomayGap.field),
    _line(entry.kind == EntryKind.income ? 'Thu' : 'Chi', money(entry.amount)),
    if (entry.note.isNotEmpty) _line('Nội dung', entry.note),
    _line('Ngày', dateLabel(entry.day)),
    _line('Danh mục', _category ?? 'Chưa rõ, bạn chọn sau khi lưu'),
  ];

  List<Widget> _choices(AssistantReply reply) {
    final others = [
      for (final choice in reply.choices)
        if (reply.status == 'choose' || choice.meaning != reply.meaning) choice,
    ];
    return [
      const Text(
        'Ý bạn là…?',
        style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
      ),
      const SizedBox(height: SomayGap.line),
      if (reply.status == 'choose' && reply.message.isNotEmpty) ...[
        Text(reply.message),
        const SizedBox(height: SomayGap.line),
      ],
      const Text(
        'Hệ thống sẽ nhớ lựa chọn để hiểu câu này và các câu gần giống, chỉ cho tài khoản của bạn.',
      ),
      const SizedBox(height: SomayGap.field),
      Wrap(
        spacing: SomayGap.control,
        runSpacing: SomayGap.control,
        children: [
          for (final choice in _all ? others : others.take(3))
            OutlinedButton(
              onPressed: _busy
                  ? null
                  : () => _ask(_asked, meaning: choice.meaning),
              child: Text(choice.label),
            ),
          if (!_all)
            TextButton(
              onPressed: () => setState(() => _all = true),
              child: const Text('Ý khác'),
            ),
        ],
      ),
    ];
  }

  Widget _line(String label, String value) => Padding(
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
}
