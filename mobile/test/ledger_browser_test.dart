import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/finance.dart';
import 'package:so_may/src/ledger_browser.dart';
import 'package:so_may/src/ledger.dart';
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

class PagedLedgerTestRepository extends ApiRepository {
  PagedLedgerTestRepository({required this.total, this.holdNext})
    : super(onExpired: () {});
  final int total;
  final Completer<void>? holdNext;
  final requests = <Map<String, dynamic>>[];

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

  Map<String, dynamic> _item(int index) {
    final day = 30 - (index % 28);
    return {
      'transaction_id': 'tx-$index',
      'timestamp': '2026-12-${day.toString().padLeft(2, '0')}T10:00:00+07:00',
      'type': 'expense',
      'amount_vnd': 50000 + index * 1000,
      'category': 'food',
      'is_internal_transfer': false,
      'note': 'Giao dịch số $index',
      'source': 'cash',
      'classification_source': 'svm',
      'needs_review': false,
    };
  }

  @override
  Future<Map<String, dynamic>> ledgerPage(Map<String, dynamic> query) async {
    requests.add(Map<String, dynamic>.from(query));
    if (query['review_state'] == 'needs_review') {
      return {
        'items': <Map<String, dynamic>>[],
        'total': 0,
        'revision': 'rev-1',
        'next_cursor': null,
        'summary': {'income_vnd': '0', 'expense_vnd': '0', 'net_vnd': '0'},
      };
    }
    final limit = int.parse('${query['limit'] ?? 12}');
    final cursor = query['cursor'] as String?;
    final offset = cursor == null ? 0 : int.parse(cursor.replaceFirst('c-', ''));
    if (cursor != null && holdNext != null && !holdNext!.isCompleted) {
      await holdNext!.future;
    }
    final end = (offset + limit).clamp(0, total);
    final items = [for (var i = offset; i < end; i++) _item(i)];
    return {
      'items': items,
      'total': total,
      'revision': 'rev-1',
      'next_cursor': end < total ? 'c-$end' : null,
      'summary': {'income_vnd': '0', 'expense_vnd': '1500000', 'net_vnd': '-1500000'},
    };
  }
}

class BankOnlyRepository extends LedgerTestRepository {
  BankOnlyRepository() {
    isDemo = false;
  }

  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async => path == '/onboarding'
      ? {'tracking_mode': 'bank'}
      : {'items': <Map<String, dynamic>>[]};

  @override
  Map<String, dynamic> page(int total) => {
    ...super.page(1),
    'items': [
      <String, dynamic>{
        'transaction_id': 'test-transfer',
        'timestamp': '2026-12-05T10:00:00+07:00',
        'type': 'expense',
        'amount_vnd': 50000,
        'category': 'transfer',
        'is_internal_transfer': true,
        'source': 'sepay',
        'transfer_id': 'linked',
        'note': 'Test',
      },
    ],
  };
}

void main() {
  testWidgets(
    'Chuyển nội bộ đã ghép bị khóa, tài khoản chỉ có ngân hàng mở được Ví',
    (tester) async {
      final repo = BankOnlyRepository();
      addTearDown(repo.dispose);
      var opened = 0;
      await tester.pumpWidget(
        MaterialApp(
          theme: somayTheme(),
          home: Scaffold(
            body: LedgerScreen(
              repository: repo,
              entries: const [],
              onChange: () {},
              openWallet: () => opened++,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final chip = tester.widget<ActionChip>(find.byType(ActionChip).first);
      expect(chip.onPressed, isNull);
      expect(find.textContaining('Hủy liên kết trong menu'), findsOneWidget);
      await tester.tap(find.text('Thêm giao dịch'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Mở Ví'));
      await tester.pumpAndSettle();
      expect(opened, 1);
      expect(find.byType(AlertDialog), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('Tìm kiếm và bộ lọc nhanh giữ nguyên khi đổi chiều rộng', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    addTearDown(tester.view.reset);
    final repo = LedgerTestRepository();
    addTearDown(repo.dispose);
    await tester.pumpWidget(MaterialApp(
      theme: somayTheme(),
      home: Scaffold(body: LedgerBrowser(
        repository: repo,
        entries: const [],
        onChange: () {},
        add: () async {},
        edit: (_) async {},
        remove: (_) async {},
        unlink: (_) async {},
      )),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Bộ lọc').hitTestable(), findsOneWidget);
    await tester.enterText(find.byType(TextField).first, 'fast');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.tap(find.text('Chi'));
    await tester.pumpAndSettle();
    tester.view.physicalSize = const Size(1360, 900);
    await tester.pumpAndSettle();
    expect(find.text('fast'), findsOneWidget);
    expect(repo.requests.last['q'], 'fast');
    expect(repo.requests.last['kind'], 'expense');
    await tester.tap(find.text('Bỏ lọc'));
    await tester.pumpAndSettle();
    expect(repo.requests.last.containsKey('q'), isFalse);
    expect(repo.requests.last.containsKey('kind'), isFalse);
    expect(tester.takeException(), isNull);
  });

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
            data: MediaQuery.of(context)
                .copyWith(textScaler: const TextScaler.linear(2)),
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

  testWidgets('Initial load uses compact page size 12', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final repo = PagedLedgerTestRepository(total: 30);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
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
    final mainRequests = repo.requests
        .where((r) => r['review_state'] != 'needs_review')
        .toList();
    expect(mainRequests, hasLength(1));
    expect(mainRequests.first['limit'], '12');
    expect(find.text('Xem thêm · Đang hiển thị 12/30'), findsOneWidget);
    expect(find.text('Giao dịch số 0'), findsOneWidget);
    expect(find.text('Giao dịch số 11'), findsOneWidget);
    expect(find.text('Giao dịch số 12'), findsNothing);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });

  testWidgets('Scrolling near bottom auto-loads next page once', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final gate = Completer<void>();
    final repo = PagedLedgerTestRepository(total: 30, holdNext: gate);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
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
    final scroll = find.byType(SingleChildScrollView).first;
    await tester.drag(scroll, const Offset(0, -1400));
    await tester.pump();
    // Scroll again while the next page request is still in flight.
    await tester.drag(scroll, const Offset(0, -600));
    await tester.pump();
    final inFlight = repo.requests
        .where((r) => r['review_state'] != 'needs_review')
        .toList();
    expect(inFlight, hasLength(2));
    expect(inFlight[1]['cursor'], 'c-12');
    expect(inFlight[1]['revision'], 'rev-1');
    expect(inFlight[1]['limit'], '12');
    expect(find.text('Đang tải thêm…'), findsOneWidget);
    gate.complete();
    await tester.pumpAndSettle();
    expect(find.text('Xem thêm · Đang hiển thị 24/30'), findsOneWidget);
    expect(find.text('Giao dịch số 23'), findsOneWidget);
    expect(find.text('Giao dịch số 24'), findsNothing);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });

  testWidgets('Manual Xem thêm button works once on tall viewport', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1360, 2400);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final gate = Completer<void>();
    final repo = PagedLedgerTestRepository(total: 30, holdNext: gate);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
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
    final loadMore = find.widgetWithText(
      OutlinedButton,
      'Xem thêm · Đang hiển thị 12/30',
    );
    expect(loadMore, findsOneWidget);
    await tester.tap(loadMore);
    await tester.pump();
    final inFlight = repo.requests
        .where((r) => r['review_state'] != 'needs_review')
        .toList();
    expect(inFlight, hasLength(2));
    expect(inFlight[1]['cursor'], 'c-12');
    expect(find.text('Đang tải thêm…'), findsOneWidget);
    gate.complete();
    await tester.pumpAndSettle();
    expect(find.text('Xem thêm · Đang hiển thị 24/30'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });

  testWidgets('FE-02 & FE-04: applyFilter clears old search and sets target filter', (
    tester,
  ) async {
    final key = GlobalKey<LedgerBrowserState>();
    final repo = PagedLedgerTestRepository(total: 5);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: LedgerBrowser(
            key: key,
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
    await tester.enterText(find.byType(TextField), 'old query');
    await tester.pump(const Duration(milliseconds: 350));
    await tester.pumpAndSettle();

    // FE-02: Open ledger for exact period.
    key.currentState!.applyFilter(
      period: Period(DateTime.utc(2026, 12, 2), DateTime.utc(2027, 1, 1)),
    );
    await tester.pumpAndSettle();
    final periodReq = repo.requests
        .where((r) => r['review_state'] != 'needs_review')
        .last;
    expect(periodReq['start_date'], '2026-12-02');
    expect(periodReq['end_date'], '2027-01-01');
    expect(periodReq['q'], isNull);

    // FE-04: Open ledger for needs_review across all time.
    key.currentState!.applyFilter(clearPeriod: true, review: 'needs_review');
    await tester.pumpAndSettle();
    final reviewReq = repo.requests.last;
    expect(reviewReq['review_state'], 'needs_review');
    expect(reviewReq['start_date'], isNull);
    expect(reviewReq['end_date'], isNull);
    expect(reviewReq['q'], isNull);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });

  testWidgets('Nhãn máy tự gán có nền xanh nhạt, nhãn tự chọn giữ nền cũ', (
    tester,
  ) async {
    final repo = LabelledRepository();
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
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
    Color? background(String name) => tester
        .widget<ActionChip>(find.widgetWithText(ActionChip, name))
        .backgroundColor;
    expect(background('svm'), SomayColor.light.autoWash);
    expect(background('memory'), SomayColor.light.autoWash);
    expect(background('rule'), SomayColor.light.autoWash);
    expect(background('manual'), SomayColor.light.input);
    expect(background('default'), SomayColor.light.amberWash);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });
}

/// One row per way a category can be filed, named after it.
class LabelledRepository extends LedgerTestRepository {
  @override
  Map<String, dynamic> page(int total) => {
    ...super.page(5),
    'items': [
      for (final source in ['svm', 'memory', 'rule', 'manual', 'default'])
        {
          'transaction_id': source,
          'timestamp': '2026-12-01T10:00:00+07:00',
          'type': 'expense',
          'amount_vnd': 50000,
          'category': 'other',
          'custom_category_id': source,
          'custom_category_name': source,
          'is_internal_transfer': false,
          'note': 'Ghi chú',
          'source': 'cash',
          'classification_source': source,
          'needs_review': source == 'default',
        },
    ],
  };
}
