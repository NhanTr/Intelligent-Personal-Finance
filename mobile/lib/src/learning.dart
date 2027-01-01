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
  late Future<Map<String, dynamic>> _report = _load();
  bool _copying = false;

  Future<Map<String, dynamic>> _load() =>
      widget.repository.bankingRequest('GET', '/learning');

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
  Widget build(BuildContext context) => FutureBuilder<Map<String, dynamic>>(
    future: _report,
    builder: (context, snapshot) {
      if (snapshot.hasError) {
        return RetryPanel(retry: () => setState(() => _report = _load()));
      }
      final report = snapshot.data;
      return Panel(
        title: 'Hệ thống đã học gì từ bạn',
        icon: Icons.school_outlined,
        child: report == null
            ? const LinearProgressIndicator()
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text(
                    'Tính từ các lần bạn sửa, xác nhận và chi tiêu thật. Chỉ dùng cho tài khoản của bạn.',
                  ),
                  const SizedBox(height: SomayGap.section),
                  ..._sorting(context, report['sorting'] as Map),
                  const Divider(height: SomayGap.section * 2),
                  ..._questions(report['questions'] as Map),
                  const Divider(height: SomayGap.section * 2),
                  ..._forecast(context, report['forecast'] as Map?),
                  ..._warnings(report['warnings'] as Map),
                  ..._risk(report['risk'] as Map?),
                  const Divider(height: SomayGap.section * 2),
                  ..._alerts(
                    context,
                    (report['alerts'] as List).cast<Map>(),
                    report['bills'] as Map,
                  ),
                  const SizedBox(height: SomayGap.section),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton.icon(
                      onPressed: _copying ? null : _copyFeedback,
                      icon: const Icon(Icons.copy_outlined, size: 18),
                      label: const Text('Sao chép CSV phản hồi'),
                    ),
                  ),
                ],
              ),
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

  List<Widget> _questions(Map data) {
    final months = (data['months'] as List).cast<Map>();
    final taught = data['sentences_taught'] as int;
    final reused = data['from_your_sentences'] as int;
    return [
      const _Heading('Hỏi Sổ Mây'),
      if (months.isEmpty)
        const _Muted('Chưa có câu hỏi nào. Thử gõ một câu ở đầu Tổng quan.')
      else
        for (final month in months)
          _Share(
            label: monthLabel(month['month'] as String),
            value: '${month['understood']}/${month['total']} câu hiểu ngay',
            share: (month['understood'] as int) / (month['total'] as int),
          ),
      if (taught > 0)
        _Muted(
          'Đang nhớ $taught câu bạn đã chỉ, nhờ đó hiểu ngay thêm $reused câu.',
        ),
    ];
  }

  List<Widget> _risk(Map? data) {
    final confirmed = data?['confirmed'] as int? ?? 0;
    final reported = data?['reported'] as int? ?? 0;
    final adjusted = data?['adjusted'] as int? ?? 0;
    return [
      if (confirmed + reported > 0) ...[
        const Divider(height: SomayGap.section * 2),
        const _Heading('Giao dịch ngân hàng cần kiểm tra'),
        _Muted(
          'Bạn đã nhận $confirmed giao dịch là của mình và báo $reported giao dịch không phải của mình.',
        ),
        if (adjusted > 0)
          _Muted(
            'Nhờ vậy, $adjusted giao dịch đêm quen thuộc được giảm điểm. Mức cảnh báo quan trọng không bị hạ.',
          ),
      ],
    ];
  }

  List<Widget> _warnings(Map data) {
    final months = data['months'] as int;
    return [
      if (months > 0)
        _Muted(
          'Báo trước vượt ngân sách: đúng ${data['right']}/$months tháng đã qua.',
        ),
    ];
  }

  List<Widget> _forecast(BuildContext context, Map? data) {
    final tracks = (data?['tracks'] as List? ?? []).cast<Map>();
    final factor = (data?['correction_factor'] as num? ?? 1).toDouble();
    final needed = data?['weeks_needed'] as int? ?? 0;
    return [
      const _Heading('Dự báo 7 ngày'),
      if (tracks.isEmpty)
        const _Muted('Chưa có tuần nào để so dự báo với chi tiêu thật.'),
      for (final track in tracks) ..._track(track),
      if (tracks.isNotEmpty)
        _Muted(
          needed > 0
              ? 'Cần thêm $needed tuần dự báo trước để hệ thống tự điều chỉnh cho riêng bạn.'
              : data!['method'] == 'usual_week'
              ? 'Đang dùng mức chi trung bình, vì với bạn cách này sát hơn mô hình.'
              : factor == 1
              ? 'Chưa thấy độ lệch đều đặn nên dự báo chưa cần điều chỉnh riêng.'
              : 'Đang ${factor > 1 ? 'tăng' : 'giảm'} dự báo ${_percent((factor - 1).abs() * 100)} theo các tuần trước của bạn.',
        ),
    ];
  }

  List<Widget> _track(Map track) {
    final live = track['source'] == 'live';
    final weeks = (track['weeks'] as List).cast<Map>();
    final error = track['error_percent'] as num?;
    final usual = track['usual_error_percent'] as num?;
    return [
      Text(
        live
            ? 'Dự báo trước khi tuần diễn ra'
            : 'Chạy lại mô hình trên tuần cũ (để tham khảo)',
        style: const TextStyle(fontWeight: FontWeight.w700),
      ),
      const SizedBox(height: SomayGap.line),
      if (error != null && usual != null)
        Text(
          'Lệch trung bình ${_percent(error)}. Nếu chỉ lấy mức chi trung bình: ${_percent(usual)}.',
        ),
      Text(
        'Thực tế nằm trong khoảng dự báo ${track['within_range']}/${weeks.length} tuần.',
      ),
      if (live)
        for (final week in weeks.reversed.take(4))
          _Muted(
            '7 ngày sau ${dateLabel(parseDay(week['as_of_date'] as String)!)}: dự báo ${_vnd(week['predicted_total_vnd'])}, thực tế ${_vnd(week['actual_total_vnd'])}',
          ),
      const SizedBox(height: SomayGap.field),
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

String _percent(num value) => '${value.round()}%';
String _vnd(Object? value) =>
    money(BigInt.from(((value as num) / 1000).round() * 1000));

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
