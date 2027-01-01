import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/learning.dart';

class LearningRepository extends ApiRepository {
  LearningRepository(this.report) : super(onExpired: () {});
  final Map<String, dynamic> report;

  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async => report;
  @override
  Future<Uint8List> exportFeedback() async => utf8.encode('user_id');
}

Map<String, dynamic> week(String day, bool within) => {
  'as_of_date': day,
  'predicted_total_vnd': 1200000,
  'actual_total_vnd': 1000000,
  'within_range': within,
};

final full = {
  'sorting': {
    'months': [
      {'month': '2026-11-01', 'total': 20, 'automatic': 4, 'corrected': 1},
      {'month': '2026-12-01', 'total': 20, 'automatic': 16, 'corrected': 0},
    ],
    'from_your_choices': 9,
    'choices_kept': 12,
  },
  'alerts': [
    {'month': '2026-12-01', 'answered': 5, 'useful': 3},
  ],
  'bills': {'confirmed': 2, 'rejected': 1},
  'questions': {
    'months': [
      {'month': '2026-11-01', 'total': 8, 'understood': 5},
      {'month': '2026-12-01', 'total': 9, 'understood': 9},
    ],
    'sentences_taught': 3,
    'from_your_sentences': 4,
  },
  'warnings': {'months': 3, 'right': 2},
  'forecast': {
    'method': 'model',
    'correction_factor': 1.12,
    'weeks_needed': 0,
    'tracks': [
      {
        'source': 'live',
        'error_percent': 20.4,
        'usual_error_percent': 41.0,
        'within_range': 1,
        'weeks': [week('2026-12-14', false), week('2026-12-21', true)],
      },
    ],
  },
};

const empty = {
  'sorting': {'months': [], 'from_your_choices': 0, 'choices_kept': 0},
  'alerts': [],
  'bills': {'confirmed': 0, 'rejected': 0},
  'questions': {
    'months': [],
    'sentences_taught': 0,
    'from_your_sentences': 0,
  },
  'warnings': {'months': 0, 'right': 0},
  'forecast': null,
};

void main() {
  Future<void> show(
    WidgetTester tester,
    Map<String, dynamic> report, {
    double width = 390,
    double text = 1,
  }) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = Size(width, 2600);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: MediaQuery(
          data: MediaQueryData(
            size: Size(width, 2600),
            textScaler: TextScaler.linear(text),
          ),
          child: Scaffold(
            body: SingleChildScrollView(
              child: LearningPanel(repository: LearningRepository(report)),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('Nêu mức đúng theo tháng và cách đang điều chỉnh', (
    tester,
  ) async {
    await show(tester, full);
    for (final text in [
      '4/20 tự chọn · bạn sửa 1',
      '16/20 tự chọn',
      'Đang nhớ 12 lựa chọn của bạn, đã dùng lại 9 lần để không phải hỏi.',
      'Lệch trung bình 20%. Nếu chỉ lấy mức chi trung bình: 41%.',
      'Thực tế nằm trong khoảng dự báo 1/2 tuần.',
      'Đang tăng dự báo 12% theo các tuần trước của bạn.',
      '3/5 đáng xem',
      'Khoản định kỳ: bạn xác nhận 2, loại bỏ 1.',
      '5/8 câu hiểu ngay',
      'Đang nhớ 3 câu bạn đã chỉ, nhờ đó hiểu ngay thêm 4 câu.',
      'Báo trước vượt ngân sách: đúng 2/3 tháng đã qua.',
    ]) {
      expect(find.text(text), findsOneWidget, reason: text);
    }
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          copied = (call.arguments as Map)['text'] as String;
        }
        return null;
      },
    );
    await tester.tap(find.text('Sao chép CSV phản hồi'));
    await tester.pumpAndSettle();
    expect(copied, 'user_id');
  });

  testWidgets('Tài khoản mới thấy hướng dẫn, chữ lớn không tràn', (
    tester,
  ) async {
    await show(tester, empty, width: 360, text: 2);
    expect(
      find.text('Chưa có tuần nào để so dự báo với chi tiêu thật.'),
      findsOneWidget,
    );
    expect(find.text('Bạn chưa đánh giá cảnh báo nào.'), findsOneWidget);
    await show(tester, full, width: 360, text: 2);
    expect(tester.takeException(), isNull);
  });
}
