import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';

/// What the system learned from this person, and how often it was right.
class LearningPanel extends StatefulWidget {
  const LearningPanel({required this.repository, super.key});
  final ApiRepository repository;

  @override
  State<LearningPanel> createState() => _LearningPanelState();
}

class _LearningPanelState extends State<LearningPanel> {
  bool _copying = false;

  void _message(String text) =>
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));

  Future<void> _copyFeedback() async {
    setState(() => _copying = true);
    try {
      final bytes = await widget.repository.exportFeedback();
      await Clipboard.setData(ClipboardData(text: utf8.decode(bytes)));
      if (mounted) _message('Đã sao chép CSV phản hồi.');
    } on RequestFailure catch (error) {
      if (mounted) _message(error.message);
    } on PlatformException {
      if (mounted) {
        _message('Không sao chép được CSV phản hồi trên thiết bị này.');
      }
    } finally {
      if (mounted) setState(() => _copying = false);
    }
  }

  @override
  Widget build(BuildContext context) => Panel(
    title: 'Phản hồi cá nhân',
    icon: Icons.school_outlined,
    child: Wrap(
      spacing: SomayGap.field,
      children: [
        ExplanationButton(
          label: 'Hệ thống đã học gì?',
          body: _LearningReport(repository: widget.repository),
        ),
        TextButton.icon(
          onPressed: _copying ? null : _copyFeedback,
          icon: const Icon(Icons.copy_outlined, size: 18),
          label: const Text('Sao chép phản hồi cảnh báo'),
        ),
      ],
    ),
  );
}

class _LearningReport extends StatefulWidget {
  const _LearningReport({required this.repository});
  final ApiRepository repository;

  @override
  State<_LearningReport> createState() => _LearningReportState();
}

class _LearningReportState extends State<_LearningReport> {
  late Future<Map<String, dynamic>> _report = _load();
  Future<Map<String, dynamic>> _load() =>
      widget.repository.bankingRequest('GET', '/learning');

  @override
  Widget build(BuildContext context) => FutureBuilder<Map<String, dynamic>>(
    future: _report,
    builder: (context, snapshot) {
      if (snapshot.hasError) {
        return RetryPanel(retry: () => setState(() => _report = _load()));
      }
      final report = snapshot.data;
      if (report == null) return const LinearProgressIndicator();
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Text(
            'Sổ Mây ghi nhớ các lần bạn sửa và xác nhận. Kết quả chỉ áp dụng cho tài khoản của bạn.',
          ),
          const SizedBox(height: SomayGap.block),
          ..._sorting(context, report['sorting'] as Map),
          const Divider(height: SomayGap.section * 2),
          ..._alerts(
            context,
            (report['alerts'] as List).cast<Map>(),
            report['bills'] as Map,
          ),
        ],
      );
    },
  );

  List<Widget> _sorting(BuildContext context, Map data) {
    final months = (data['months'] as List).cast<Map>();
    final kept = data['choices_kept'] as int;
    final reused = data['from_your_choices'] as int;
    return [
      const _Heading('Phân loại giao dịch'),
      if (months.isEmpty)
        const _Muted(
          'Chưa có gì để tính. Ghi giao dịch kèm nội dung để hệ thống bắt đầu học.',
        )
      else
        for (final month in months)
          _Share(
            label: monthLabel(month['month'] as String),
            value:
                '${month['automatic']}/${month['total']} tự chọn'
                '${month['corrected'] == 0 ? '' : ' · bạn sửa ${month['corrected']}'}',
            share: (month['automatic'] as int) / (month['total'] as int),
          ),
      if (kept > 0)
        _Muted(
          'Đang nhớ $kept lựa chọn của bạn, đã dùng lại $reused lần để không phải hỏi.',
        ),
    ];
  }

  List<Widget> _alerts(BuildContext context, List<Map> months, Map bills) {
    final confirmed = bills['confirmed'] as int;
    final rejected = bills['rejected'] as int;
    return [
      const _Heading('Cảnh báo và khoản định kỳ'),
      if (months.isEmpty)
        const _Muted('Bạn chưa đánh giá cảnh báo nào.')
      else
        for (final month in months)
          _Share(
            label: monthLabel(month['month'] as String),
            value: '${month['useful']}/${month['answered']} đáng xem',
            share: (month['useful'] as int) / (month['answered'] as int),
          ),
      if (confirmed + rejected > 0)
        _Muted('Khoản định kỳ: bạn xác nhận $confirmed, loại bỏ $rejected.'),
    ];
  }
}

String monthLabel(String day) {
  final month = parseDay(day)!;
  return 'Tháng ${month.month}/${month.year}';
}

class _Heading extends StatelessWidget {
  const _Heading(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: SomayGap.control),
    child: Text(
      text,
      style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
    ),
  );
}

class _Muted extends StatelessWidget {
  const _Muted(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: SomayGap.line),
    child: Text(text, style: TextStyle(color: SomayColor.of(context).muted)),
  );
}

class _Share extends StatelessWidget {
  const _Share({required this.label, required this.value, required this.share});
  final String label;
  final String value;
  final double share;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: SomayGap.control),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          spacing: SomayGap.control,
          children: [
            Text(label),
            Text(value, style: const TextStyle(fontWeight: FontWeight.w700)),
          ],
        ),
        const SizedBox(height: SomayGap.line),
        LinearProgressIndicator(
          value: share,
          minHeight: 5,
          borderRadius: BorderRadius.circular(4),
          backgroundColor: SomayColor.of(context).wash,
          semanticsLabel: '$label: $value',
        ),
      ],
    ),
  );
}
