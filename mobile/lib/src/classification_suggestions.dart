import 'dart:async';

import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'design.dart';

/// Why the server answered this way, in words the owner can check.
String? classificationReason(Map<String, dynamic> result, String kind) {
  final person = kind == 'income' ? 'người gửi' : 'người nhận';
  return switch (result['reason']) {
    'past_choice' => 'Theo lần bạn chọn trước cho nội dung này.',
    'past_choice_party' => 'Theo lần bạn chọn trước cho $person này.',
    'different_past_choices' =>
      'Bạn từng chọn nhiều danh mục cho giao dịch giống vậy.',
    'conflicting_rules' =>
      'Các quy tắc của bạn đang chọn nhiều danh mục khác nhau.',
    'wallet_topup' => 'Nạp tiền vào ví điện tử, chưa phải chi tiêu.',
    'wallet_cashout' => 'Rút tiền từ ví điện tử về, không phải thu nhập.',
    'cash' =>
      kind == 'income'
          ? 'Giao dịch tiền mặt, không phải thu nhập.'
          : 'Rút tiền mặt, chưa phải chi tiêu.',
    'bank_fee' => 'Phí dịch vụ của ngân hàng.',
    'bank_interest' => 'Lãi tiền gửi ngân hàng.',
    'category_name' => 'Nội dung có tên danh mục bạn đã tạo.',
    'several_category_names' => 'Nội dung khớp tên nhiều danh mục bạn đã tạo.',
    'similar_category_name' => 'Nội dung gần giống tên danh mục bạn đã tạo.',
    'own_name' => 'Tên $person giống tên bạn. Đây có phải tài khoản của bạn?',
    'unclear_purpose' => 'Nội dung không nói rõ khoản này dùng vào việc gì.',
    _ => null,
  };
}

/// Debounced, read-only predictions. Selecting a chip is explicit confirmation.
class ClassificationSuggestions extends StatefulWidget {
  const ClassificationSuggestions({
    required this.repository,
    required this.kind,
    required this.content,
    required this.onSelected,
    this.transactionId,
    super.key,
  });
  final ApiRepository repository;
  final String kind;
  final String content;
  final String? transactionId;
  final ValueChanged<Map<String, dynamic>> onSelected;
  @override
  State<ClassificationSuggestions> createState() =>
      _ClassificationSuggestionsState();
}

class _ClassificationSuggestionsState extends State<ClassificationSuggestions> {
  Timer? _timer;
  int _epoch = 0;
  Map<String, dynamic>? _result;
  bool _busy = false;
  bool _failed = false;
  @override
  void initState() {
    super.initState();
    _schedule();
  }

  @override
  void didUpdateWidget(ClassificationSuggestions oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.content != widget.content ||
        oldWidget.kind != widget.kind ||
        oldWidget.transactionId != widget.transactionId)
      _schedule();
  }

  void _schedule() {
    _timer?.cancel();
    final epoch = ++_epoch;
    _result = null;
    _failed = false;
    _busy = widget.content.trim().isNotEmpty;
    if (!_busy) return;
    _timer = Timer(const Duration(milliseconds: 400), () => _load(epoch));
  }

  Future<void> _load(int epoch) async {
    try {
      final id = widget.transactionId;
      final result = await widget.repository.bankingRequest(
        id == null ? 'POST' : 'GET',
        id == null
            ? '/classification/preview'
            : '/transactions/${Uri.encodeComponent(id)}/classification',
        body: id == null
            ? {'type': widget.kind, 'content': widget.content}
            : null,
      );
      if (!mounted || epoch != _epoch) return;
      setState(() {
        _result = result;
        _busy = false;
      });
    } on RequestFailure {
      if (!mounted || epoch != _epoch) return;
      setState(() {
        _failed = true;
        _busy = false;
      });
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _epoch++;
    super.dispose();
  }

  /// Every state fills the same space, so the controls around the panel never
  /// move while a suggestion is loading. The space is measured from an invisible
  /// copy of the largest answer, so it also follows text size and screen width.
  Widget _panel(BuildContext context, Widget child) => Container(
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: Theme.of(context).colorScheme.primary.withValues(alpha: .06),
      borderRadius: BorderRadius.circular(16),
    ),
    child: Stack(
      children: [
        Visibility(
          visible: false,
          maintainSize: true,
          maintainAnimation: true,
          maintainState: true,
          child: _largest(),
        ),
        child,
      ],
    ),
  );

  /// A personal category goes by its own name, a built-in one by its group.
  String _nameOf(Map item) =>
      item['custom_category_name'] as String? ??
      widget.repository.categories[item['category']] ??
      item['category'].toString();

  Widget _largest() {
    final labels = [
      for (final label in widget.repository.categories.values)
        'n' * label.length,
    ]..sort((a, b) => b.length.compareTo(a.length));
    return SizedBox(
      width: double.infinity,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Danh mục đề xuất: ${labels.firstOrNull ?? ''}',
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 6),
          // As long as the longest reason, which sits above the suggestions.
          Text('n ' * 29),
          const SizedBox(height: 6),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final label in labels.take(3)) Chip(label: Text(label)),
            ],
          ),
          TextButton.icon(
            icon: const Icon(Icons.info_outline, size: 16),
            label: const Text('nnnnnnnnnnnnnn'),
            onPressed: null,
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (widget.content.trim().isEmpty)
      return _panel(
        context,
        const Text('Nhập nội dung để nhận gợi ý danh mục.'),
      );
    if (_busy) return _panel(context, const Text('Đang tìm danh mục phù hợp…'));
    if (_failed)
      return _panel(
        context,
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Chưa tải được gợi ý. Bạn vẫn có thể chọn danh mục.'),
            TextButton(
              onPressed: () => setState(_schedule),
              child: const Text('Thử lại'),
            ),
          ],
        ),
      );
    final result = _result;
    if (result == null) return _panel(context, const SizedBox.shrink());
    final confident = result['needs_review'] == false;
    final candidates = (result['candidates'] as List? ?? []).cast<Map>();
    final remembered = result['source'] == 'memory';
    final reason = classificationReason(result, widget.kind);
    final options = confident && (result['source'] == 'rule' || remembered)
        ? [
            <String, dynamic>{
              'category': result['category'],
              'custom_category_id': result['custom_category_id'],
              'custom_category_name': result['custom_category_name'],
            },
          ]
        : candidates;
    return _panel(
      context,
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            confident
                ? 'Danh mục đề xuất: ${_nameOf(result)}'
                : 'Cần bạn xác nhận danh mục',
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 6),
          if (options.isEmpty && !confident)
            const Text('Nội dung chưa đủ rõ. Hãy chọn danh mục phù hợp.'),
          const SizedBox(height: 6),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final item in options)
                ActionChip(
                  label: Text(_nameOf(item)),
                  onPressed: () => widget.onSelected({
                    'category': item['category'],
                    'category_id': item['custom_category_id'],
                    'name': _nameOf(item),
                    'classification_fingerprint': result['fingerprint'],
                  }),
                ),
            ],
          ),
          ExplanationButton(
            label: 'Cách phân loại',
            title: 'Gợi ý danh mục',
            body: Text(
              reason ??
                  switch (result['source']) {
                    'rule' => 'Nội dung khớp quy tắc bạn đã đặt.',
                    'memory' =>
                      'Gợi ý dựa trên lần bạn chọn danh mục cho giao dịch tương tự.',
                    'svm' =>
                      'Mô hình gợi ý từ nội dung giao dịch. Bạn có thể chọn lại danh mục phù hợp.',
                    _ =>
                      'Sổ Mây đối chiếu nội dung với các từ khóa và mẫu giao dịch có sẵn.',
                  },
            ),
            technical: Text(
              result['source'] == 'svm'
                  ? 'SVM ${result['model_version']} học từ dữ liệu tiếng Việt biên soạn cho bản demo. Điểm mô hình không biểu thị xác suất đúng trên sao kê thực tế.'
                  : 'Hệ thống ưu tiên quy tắc cá nhân và các lựa chọn đã lưu trước khi dùng mẫu giao dịch và mô hình chung.',
            ),
          ),
        ],
      ),
    );
  }
}
