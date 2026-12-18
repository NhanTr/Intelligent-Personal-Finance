import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/ledger_browser.dart';
import 'package:so_may/src/design.dart';

class LedgerTestRepository extends ApiRepository {
  LedgerTestRepository() : super(onExpired: () {});
  final requests = <Map<String, dynamic>>[];
  Completer<Map<String, dynamic>>? slow;
  @override
  Map<String, String> get categories => {
    'food': 'Ăn uống',
    'salary': 'Lương',
    'other': 'Khác',
    'transfer': 'Chuyển nội bộ',
  };
  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async => {'items': <Map<String, dynamic>>[]};
  @override
  Future<Map<String, dynamic>> ledgerPage(Map<String, dynamic> query) async {
    requests.add(query);
    if (query['q'] == 'slow' && query['review_state'] == null)
      return slow!.future;
    return page(query['q'] == 'fast' ? 2 : 1);
  }

  Map<String, dynamic> page(int total) => {
    'items': <Map<String, dynamic>>[],
    'total': total,
    'revision': '1',
    'next_cursor': null,
    'summary': {'income_vnd': '0', 'expense_vnd': '0', 'net_vnd': '0'},
  };
}

void main() {
  test('VND filter rejects decimal and malformed grouping', () {
    expect(ledgerAmount('1.000.000'), 1000000);
    expect(ledgerAmount('1000000'), 1000000);
    for (final value in ['1.5', '1,5', '1.00.000', '-1', '9007199254740992'])
      expect(ledgerAmount(value), isNull);
  });
  for (final width in [390.0, 768.0, 1360.0]) {
    testWidgets('Ledger filters and category form fit $width at 200%', (
      tester,
    ) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 1100);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final repo = LedgerTestRepository();
      await tester.pumpWidget(
        MaterialApp(
          theme: somayTheme(),
          builder: (context, child) => MediaQuery(
            data: MediaQuery.of(
              context,
            ).copyWith(textScaler: const TextScaler.linear(2)),
            child: child!,
          ),
          home: Scaffold(
            body: LedgerBrowser(
              repository: repo,
              entries: const [],
              onChange: () {},
              add: () async {},
              edit: (_) async {},
              remove: (_) async {},
              unlink: (_) async {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      final filter = find.widgetWithText(OutlinedButton, 'Bộ lọc');
      await tester.ensureVisible(filter);
      await tester.tap(filter);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await tester.tap(find.byTooltip('Đóng'));
      await tester.pumpAndSettle();
      final manage = find.widgetWithText(OutlinedButton, 'Danh mục & quy tắc');
      await tester.ensureVisible(manage);
      await tester.tap(manage);
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(FilledButton, 'Tạo danh mục'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      repo.dispose();
    });
  }
  testWidgets('Late search response cannot replace current results', (
    tester,
  ) async {
    final repo = LedgerTestRepository();
    repo.slow = Completer<Map<String, dynamic>>();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: LedgerBrowser(
            repository: repo,
            entries: const [],
            onChange: () {},
            add: () async {},
            edit: (_) async {},
            remove: (_) async {},
            unlink: (_) async {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'slow');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.enterText(find.byType(TextField), 'fast');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();
    expect(find.textContaining('2 giao dịch ·'), findsOneWidget);
    repo.slow!.complete(repo.page(999));
    await tester.pumpAndSettle();
    expect(find.textContaining('2 giao dịch ·'), findsOneWidget);
    expect(find.textContaining('999 giao dịch'), findsNothing);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });
}
