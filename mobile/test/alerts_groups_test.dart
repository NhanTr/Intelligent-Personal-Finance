import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/demo_repository.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/finance.dart';
import 'package:so_may/src/insights.dart';

class AlertsRepository extends ApiRepository {
  AlertsRepository() : super(onExpired: () {});
  final answers = <String, bool>{};
  final decisions = <Object?>[];
  int loads = 0;
  @override
  Map<String, String> get categories => {
    'housing': 'Nhà ở',
    'shopping': 'Mua sắm',
  };

  Map<String, dynamic> item(String id, String day, String group) => {
    'transaction_id': id,
    'timestamp': '${day}T10:00:00+07:00',
    'amount_vnd': id == 'rent' ? 3000000 : 1500000,
    'category': id == 'rent' ? 'housing' : 'shopping',
    'anomaly_score': .2,
    'threshold': .1,
    'is_anomaly': true,
    'review_group': group,
    'reasons': ['Lý do $id'],
  };

  @override
  Future<AlertBatch> alerts(AlertMode mode) async {
    loads++;
    return AlertBatch({
      'status': 'ok',
      'model_version': 'v1',
      'total_evaluated': 40,
      'disclaimer': 'Chỉ để tham khảo.',
      'items': [
        item('old', '2026-01-02', 'review'),
        item('new', '2026-08-10', 'review'),
        item('rent', '2026-08-02', 'recurring'),
        item('alike', '2026-08-03', 'known'),
      ],
    });
  }

  @override
  Future<void> reviewAlert(String id, bool value, AlertBatch batch) async =>
      answers[id] = value;
  @override
  bool? feedback(String id, String version) => answers[id];
  @override
  Future<Uint8List> exportFeedback() async => Uint8List(0);

  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async {
    if (method == 'PUT') decisions.add((path, body?['status']));
    return {
      'as_of_date': '2026-08-21',
      'items': [
        {
          'transaction_id': 'rent',
          'category': 'housing',
          'label': 'Tiền thuê nhà',
          'amount_vnd': 3000000,
          'payments': 8,
          'last_date': '2026-08-02',
          'next_date': '2026-09-02',
          'status': decisions.isEmpty ? 'detected' : 'dismissed',
        },
      ],
    };
  }
}

void main() {
  for (final width in [390.0, 1280.0]) {
    testWidgets('Alerts are grouped, newest first, at $width', (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 1400);
      addTearDown(tester.view.reset);
      final repo = AlertsRepository();
      await tester.pumpWidget(
        MaterialApp(
          theme: somayTheme(),
          home: Scaffold(
            body: SingleChildScrollView(
              child: AlertsScreen(
                repository: repo,
                entries: [
                  Entry(
                    id: 'new',
                    day: DateTime.utc(2026, 8, 10),
                    kind: EntryKind.expense,
                    amount: 1500000,
                    category: 'Mua sắm',
                    note: 'Mua tủ lạnh',
                  ),
                ],
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Cần xem (2)'), findsOneWidget);
      expect(find.text('Định kỳ'), findsOneWidget);
      expect(find.text('Đã xem (1)'), findsOneWidget);
      expect(find.text('Để sau'), findsNothing);
      expect(find.text('Lý do new'), findsNothing);
      expect(find.text('Mua tủ lạnh'), findsWidgets);
      await tester.tap(find.text('Vì sao bị đánh dấu?'));
      await tester.pumpAndSettle();
      expect(find.text('Lý do new'), findsOneWidget);
      expect(find.textContaining('Mô hình v1'), findsNothing);
      await tester.tap(find.text('Chi tiết kỹ thuật'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Mô hình v1'), findsOneWidget);
      await tester.tap(find.byTooltip('Đóng'));
      await tester.pumpAndSettle();
      expect(find.text('Sao chép phản hồi cảnh báo'), findsNothing);

      await tester.tap(find.text('Sai · bình thường'));
      await tester.pumpAndSettle();
      expect(repo.answers, {'new': false});
      expect(find.text('Cần xem (1)'), findsOneWidget);
      // The answered item is still shown with its new state.
      expect(find.text('Mua tủ lạnh'), findsWidgets);
      expect(find.textContaining('Đã đánh giá bình thường'), findsWidgets);

      await tester.tap(find.text('Đã xem (2)'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Định kỳ'));
      await tester.pumpAndSettle();
      expect(find.text('Tiền thuê nhà'), findsOneWidget);
      expect(find.textContaining('lần tới khoảng 02/09/2026'), findsOneWidget);
      expect(find.text('1 khoản trong danh sách'), findsOneWidget);
      await tester.tap(find.text('Cách nhận biết'));
      await tester.pumpAndSettle();
      expect(find.textContaining('lặp lại hằng tháng'), findsOneWidget);
      await tester.tap(find.byTooltip('Đóng'));
      await tester.pumpAndSettle();
      final before = repo.loads;
      await tester.ensureVisible(find.text('Không phải'));
      await tester.tap(find.text('Không phải'));
      await tester.pumpAndSettle();
      expect(repo.decisions, [('/recurring/rent', 'dismissed')]);
      expect(repo.loads, before + 1);
      expect(find.text('Đây là khoản định kỳ'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
