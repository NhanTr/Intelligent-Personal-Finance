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
};

const empty = {
  'sorting': {'months': [], 'from_your_choices': 0, 'choices_kept': 0},
  'alerts': [],
  'bills': {'confirmed': 0, 'rejected': 0},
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
    expect(find.text('Phân loại giao dịch'), findsNothing);
    await tester.tap(find.text('Hệ thống đã học gì?'));
    await tester.pumpAndSettle();
    expect(find.text('Phân loại giao dịch'), findsOneWidget);
  }

  testWidgets('Nêu mức đúng theo tháng và cách đang điều chỉnh', (
    tester,
  ) async {
    await show(tester, full);
    for (final text in [
      '4/20 tự chọn · bạn sửa 1',
      '16/20 tự chọn',
      'Đang nhớ 12 lựa chọn của bạn, đã dùng lại 9 lần để không phải hỏi.',
      '3/5 đáng xem',
      'Khoản định kỳ: bạn xác nhận 2, loại bỏ 1.',
    ]) {
      expect(find.text(text), findsOneWidget, reason: text);
    }
    await tester.tap(find.byTooltip('Đóng'));
    await tester.pumpAndSettle();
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
    await tester.tap(find.text('Sao chép phản hồi cảnh báo'));
    await tester.pumpAndSettle();
    expect(copied, 'user_id');
  });

  testWidgets('Tài khoản mới thấy hướng dẫn, chữ lớn không tràn', (
    tester,
  ) async {
    await show(tester, empty, width: 360, text: 2);
    expect(find.text('Bạn chưa đánh giá cảnh báo nào.'), findsOneWidget);
    await tester.tap(find.byTooltip('Đóng'));
    await tester.pumpAndSettle();
    await show(tester, full, width: 360, text: 2);
    expect(tester.takeException(), isNull);
  });
}
