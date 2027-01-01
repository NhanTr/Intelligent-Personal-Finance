import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/ledger.dart';

class DialogRepository extends ApiRepository {
  DialogRepository() : super(onExpired: () {});
  var preview = Completer<Map<String, dynamic>>();
  @override
  bool get isDemo => true;
  @override
  Map<String, String> get categories => {
    'food': 'Ăn uống',
    'transport': 'Di chuyển',
    'entertainment': 'Giải trí',
    'other': 'Khác',
  };
  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async {
    if (path != '/classification/preview') {
      return {'items': <Map<String, dynamic>>[]};
    }
    return preview.future;
  }
}

void main() {
  for (final width in [360.0, 1280.0]) {
    testWidgets('Suggestions never move the entry dialog controls at $width', (
      tester,
    ) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 1000);
      addTearDown(tester.view.reset);
      final repo = DialogRepository();
      final screen = GlobalKey<LedgerScreenState>();
      await tester.pumpWidget(
        MaterialApp(
          theme: somayTheme(),
          home: Scaffold(
            body: SingleChildScrollView(
              child: LedgerScreen(
                key: screen,
                repository: repo,
                entries: const [],
                onChange: () {},
              ),
            ),
          ),
        ),
      );
      unawaited(screen.currentState!.addEntry());
      await tester.pumpAndSettle();
      final controls = {
        'Hủy': find.widgetWithText(TextButton, 'Hủy'),
        'Lưu': find.widgetWithText(FilledButton, 'Lưu'),
        'Ngày': find.widgetWithText(TextFormField, 'Ngày'),
        'Số tiền (VND)': find.widgetWithText(TextFormField, 'Số tiền (VND)'),
      };
      Map<String, Offset> positions() => {
        for (final item in controls.entries)
          item.key: tester.getTopLeft(item.value),
      };
      final empty = positions();
      await tester.enterText(
        find.widgetWithText(TextFormField, 'Ghi chú'),
        'ăn phở',
      );
      await tester.pump();
      expect(find.text('Đang tìm danh mục phù hợp…'), findsOneWidget);
      expect(positions(), empty);
      await tester.pump(const Duration(milliseconds: 401));
      repo.preview.complete({
        'category': 'other',
        'source': 'default',
        'needs_review': true,
        'reason': 'low_confidence',
        'candidates': [
          {'category': 'food', 'score': .9},
          {'category': 'transport', 'score': .4},
          {'category': 'entertainment', 'score': .2},
        ],
      });
      await tester.pumpAndSettle();
      expect(find.byType(ActionChip), findsNWidgets(3));
      expect(positions(), empty);

      repo.preview = Completer()
        ..future.ignore()
        ..completeError(RequestFailure('Lỗi'));
      await tester.enterText(
        find.widgetWithText(TextFormField, 'Ghi chú'),
        'ăn bún',
      );
      await tester.pump(const Duration(milliseconds: 401));
      await tester.pumpAndSettle();
      expect(find.text('Thử lại'), findsOneWidget);
      expect(positions(), empty);
    });
  }
}
