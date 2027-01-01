import 'dart:async';
import 'dart:ui' show Tristate;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/column_chart.dart';
import 'package:so_may/src/dashboard.dart';
import 'package:so_may/src/dashboard_charts.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/finance.dart';

class _FakeDashboardRepository extends ApiRepository {
  _FakeDashboardRepository({
    this.bills = const [],
    this.statsHandler,
  }) : super(onExpired: () {});

  final List<Map<String, dynamic>> bills;
  Completer<void>? statsGate;
  Object? statsError;
  bool balancesOffline = false;
  LedgerSummary Function(Period period)? statsHandler;
  int statsCalls = 0;

  @override
  Map<String, String> get categories => {
    'food': 'Ăn uống',
    'housing': 'Nhà ở',
    'salary': 'Lương',
    'other': 'Khác',
  };

  @override
  Future<LedgerSummary> stats(Period period) async {
    statsCalls++;
    final gate = statsGate;
    if (gate != null && !gate.isCompleted) await gate.future;
    final error = statsError;
    if (error != null) throw error;
    return statsHandler?.call(period) ?? LedgerSummary(const []);
  }

  @override
  Future<List<int>?> budget() async => null;

  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async {
    if (path == '/balances') {
      if (balancesOffline) throw const RequestFailure('Mất kết nối');
      return {
        'total_vnd': 15612000,
        'wallets': <Map<String, dynamic>>[],
      };
    }
    if (path == '/advice/today') {
      return {
        'as_of_date': '2027-01-01',
        'room': {
          'status': 'ok',
          'days_left': 31,
          'budget_vnd': 10000000,
          'spent_vnd': 441000,
          'bills_vnd': 3200000,
          'left_vnd': 6359000,
          'per_day_vnd': 205129,
        },
        'bills': bills,
        'uncategorized': 1,
        'alerts': 2,
        'bill_questions': 2,
      };
    }
    return {'items': <Map<String, dynamic>>[]};
  }
}

void _setViewport(WidgetTester tester, double width, double height) {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = Size(width, height);
  addTearDown(tester.view.reset);
}

Widget _wrap(Widget child, {Brightness brightness = Brightness.light}) =>
    MaterialApp(
      theme: somayTheme(brightness: brightness),
      home: Scaffold(
        body: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: child,
        ),
      ),
    );

List<ChartGroup> _sampleWeeks() => [
  ChartGroup('2/12', Period(DateTime.utc(2026, 12, 2), DateTime.utc(2026, 12, 6)), [BigInt.from(4950000)]),
  ChartGroup('7/12', Period(DateTime.utc(2026, 12, 7), DateTime.utc(2026, 12, 13)), [BigInt.from(1500000)]),
  ChartGroup('14/12', Period(DateTime.utc(2026, 12, 14), DateTime.utc(2026, 12, 20)), [BigInt.from(1950000)]),
  ChartGroup('21/12', Period(DateTime.utc(2026, 12, 21), DateTime.utc(2026, 12, 27)), [BigInt.from(2432000)]),
  ChartGroup('28/12', Period(DateTime.utc(2026, 12, 28), DateTime.utc(2027, 1, 1)), [BigInt.from(3468000)]),
];

void main() {
  testWidgets('Giữ số dư gần nhất khi mất mạng và cho thử lại', (tester) async {
    _setViewport(tester, 390, 844);
    final repo = _FakeDashboardRepository();
    addTearDown(repo.dispose);
    Future<void> refresh() async {
      await tester.pumpWidget(MaterialApp(
        theme: somayTheme(brightness: Brightness.dark),
        home: Scaffold(
          body: DashboardScreen(
            entries: <Entry>[],
            repository: repo,
            openLedger: () {},
            addEntry: () {},
          ),
        ),
      ));
      await tester.pumpAndSettle();
    }

    await refresh();
    repo.balancesOffline = true;
    await refresh();
    final notice = find.textContaining('Đang hiển thị số liệu gần nhất');
    expect(notice, findsOneWidget);
    expect(find.text('15.612.000 ₫'), findsOneWidget);
    repo.balancesOffline = false;
    await tester.tap(find.text('Thử lại'));
    await tester.pumpAndSettle();
    expect(notice, findsNothing);
    expect(tester.takeException(), isNull);
  });

  for (final width in [390.0, 768.0, 1360.0, 1920.0]) {
    testWidgets('Số dư và hạn mức đứng trước báo cáo ở $width', (tester) async {
      _setViewport(tester, width, 844);
      final repo = _FakeDashboardRepository();
      addTearDown(repo.dispose);
      var added = 0, savings = 0;
      await tester.pumpWidget(
        MaterialApp(
          theme: somayTheme(),
          home: Scaffold(
            body: DashboardScreen(
              entries: const [],
              repository: repo,
              openLedger: () {},
              addEntry: () => added++,
              openSavings: () => savings++,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final report = tester.getTopLeft(find.text('Thu chi trong kỳ')).dy;
      for (final text in ['15.612.000 ₫', '205.129 ₫', 'Thêm giao dịch']) {
        expect(find.text(text).hitTestable(), findsOneWidget);
        expect(tester.getBottomLeft(find.text(text)).dy, lessThan(report));
      }
      await tester.tap(find.text('Số dư hiện tại'));
      await tester.pumpAndSettle();
      expect(find.text('Tiền mặt · Chưa xác định'), findsOneWidget);
      final breakdown = find.textContaining('Ngân sách tháng 10.000.000');
      expect(breakdown, findsNothing);
      await tester.tap(find.byTooltip('Cách tính hạn mức hôm nay'));
      await tester.pumpAndSettle();
      expect(breakdown, findsOneWidget);
      await tester.tap(find.byTooltip('Đóng'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Hạn mức hôm nay'));
      await tester.tap(find.text('Thêm giao dịch'));
      expect((added, savings), (1, 1));
      expect(tester.takeException(), isNull);
    });
  }

  test('compactMoney và formatShortAxis định dạng gọn số tiền Việt Nam', () {
    expect(compactMoney(BigInt.from(14290000)), '14,29 tr ₫');
    expect(compactMoney(BigInt.from(3000000)), '3 tr ₫');
    expect(compactMoney(BigInt.from(206000), showPlus: true), '+206k ₫');
    expect(compactMoney(BigInt.from(-45000)), '−45k ₫');
    expect(compactMoney(BigInt.from(850)), '850 ₫');
    expect(compactMoney(BigInt.from(1500000000)), '1,5 tỷ ₫');

    expect(formatShortAxis(BigInt.zero), '0');
    expect(formatShortAxis(BigInt.from(6000000)), '6 tr');
    expect(formatShortAxis(BigInt.from(1500000)), '1,5 tr');
    expect(formatShortAxis(BigInt.from(500000)), '500k');
  });

  testWidgets('AreaTrendChart mặc định tuần mới nhất, có tooltip nổi và đổi khi chạm', (
    tester,
  ) async {
    _setViewport(tester, 390, 844);

    await tester.pumpWidget(
      _wrap(
        const AreaTrendChart(
          groups: [],
          emptyMessage: 'Chưa phát sinh chi trong các tuần hiển thị.',
        ),
      ),
    );
    expect(
      find.text('Chưa phát sinh chi trong các tuần hiển thị.'),
      findsOneWidget,
    );

    await tester.pumpWidget(
      _wrap(
        AreaTrendChart(
          groups: _sampleWeeks(),
          budgetReference: BigInt.from(2800000),
          emptyMessage: 'Chưa có dữ liệu',
        ),
      ),
    );
    expect(find.textContaining('Ngân sách 2,8 tr ₫'), findsOneWidget);
    // Latest week (28/12) is active by default with floating full VND tooltip.
    expect(find.text('3.468.000 ₫'), findsOneWidget);
    expect(find.text('02/12'), findsOneWidget);

    final secondWeek = find.bySemanticsLabel(RegExp('^Tuần 7/12'));
    await tester.tap(secondWeek);
    await tester.pump();
    expect(find.text('1.500.000 ₫'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('AreaTrendChart hỗ trợ nút lùi/tiến trượt cửa sổ 5 tuần', (
    tester,
  ) async {
    _setViewport(tester, 390, 844);
    final start = DateTime.utc(2026, 11, 2);
    final amounts = [
      1000000,
      0,
      1200000,
      1800000,
      4950000,
      1500000,
      2432000,
      3468000,
    ];
    final groups = [
      for (var i = 0; i < amounts.length; i++)
        ChartGroup(
          shortDate(start.add(Duration(days: i * 7))),
          Period(
            start.add(Duration(days: i * 7)),
            start.add(Duration(days: i * 7 + 6)),
          ),
          [BigInt.from(amounts[i])],
        ),
    ];

    await tester.pumpWidget(
      _wrap(AreaTrendChart(groups: groups, emptyMessage: 'Không có dữ liệu')),
    );

    final back = find.widgetWithIcon(IconButton, Icons.chevron_left_rounded);
    final forward = find.widgetWithIcon(
      IconButton,
      Icons.chevron_right_rounded,
    );
    expect(tester.widget<IconButton>(back).onPressed, isNotNull);
    expect(tester.widget<IconButton>(forward).onPressed, isNull);
    expect(find.text('3.468.000 ₫'), findsOneWidget);
    expect(find.text('02/11'), findsNothing);

    // Step backward all the way to the first week (index 0).
    for (var i = 0; i < 7; i++) {
      await tester.tap(back);
      await tester.pump();
    }
    expect(tester.widget<IconButton>(back).onPressed, isNull);
    expect(tester.widget<IconButton>(forward).onPressed, isNotNull);
    expect(find.text('1.000.000 ₫'), findsOneWidget);
    expect(find.text('02/11'), findsOneWidget);

    // Step forward once into the 0 ₫ week and ensure chart stays visible.
    await tester.tap(forward);
    await tester.pump();
    expect(find.text('0 ₫'), findsOneWidget);
    expect(find.text('Không có dữ liệu'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('AreaTrendChart chạy an toàn với 1 tuần và chữ phóng 200%', (
    tester,
  ) async {
    _setViewport(tester, 390, 844);
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);

    final day = DateTime.utc(2026, 12, 2);
    await tester.pumpWidget(
      _wrap(
        AreaTrendChart(
          groups: [ChartGroup('2/12', Period(day, day), [BigInt.from(500000)])],
          emptyMessage: 'Chưa có dữ liệu',
        ),
      ),
    );
    expect(find.text('500.000 ₫'), findsOneWidget);
    expect(tester.takeException(), isNull);

    await tester.pumpWidget(
      _wrap(
        AreaTrendChart(
          groups: _sampleWeeks(),
          budgetReference: BigInt.from(3000000),
          emptyMessage: 'Chưa có dữ liệu',
        ),
        brightness: Brightness.dark,
      ),
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('CategoryDonutChart nhóm Top 3 + Còn lại và mở rộng được', (
    tester,
  ) async {
    final categories = [
      MapEntry('Ăn uống', BigInt.from(5721000)),
      MapEntry('Nhà ở', BigInt.from(3200000)),
      MapEntry('Di chuyển', BigInt.from(2422000)),
      MapEntry('Mua sắm', BigInt.from(1128000)),
      MapEntry('Điện nước', BigInt.from(771000)),
      MapEntry('Sức khỏe', BigInt.from(450000)),
      MapEntry('Giải trí', BigInt.from(417000)),
      MapEntry('Khác', BigInt.from(185000)),
    ];
    final total = BigInt.from(14294000);

    _setViewport(tester, 390, 844);
    await tester.pumpWidget(
      _wrap(
        CategoryDonutChart(
          categories: const [],
          totalExpenses: BigInt.zero,
          emptyMessage: 'Kỳ này chưa phát sinh khoản chi.',
        ),
      ),
    );
    expect(find.text('Kỳ này chưa phát sinh khoản chi.'), findsOneWidget);

    // Compact Top-3 + Còn lại mode.
    await tester.pumpWidget(
      _wrap(
        CategoryDonutChart(
          categories: categories,
          totalExpenses: total,
          emptyMessage: '',
        ),
      ),
    );
    expect(find.text('14.294.000 ₫'), findsOneWidget);
    expect(find.text('Còn lại'), findsOneWidget);
    expect(find.text('Mua sắm'), findsNothing);

    await tester.tap(find.text('Ăn uống'));
    await tester.pump();
    expect(find.text('5.721.000 ₫'), findsOneWidget);

    await tester.tap(find.text('Ăn uống').last);
    await tester.pump();
    expect(find.text('14.294.000 ₫'), findsOneWidget);

    // Expanded mode shows all 8 categories cleanly in dark mode.
    await tester.pumpWidget(
      _wrap(
        CategoryDonutChart(
          categories: categories,
          totalExpenses: total,
          expanded: true,
          emptyMessage: '',
        ),
        brightness: Brightness.dark,
      ),
    );
    expect(find.text('Mua sắm'), findsOneWidget);
    expect(find.text('Còn lại'), findsNothing);
    expect(tester.takeException(), isNull);

    // Mobile 390px at 200% text scale (compact mode).
    _setViewport(tester, 390, 844);
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await tester.pumpWidget(
      _wrap(
        CategoryDonutChart(
          categories: categories,
          totalExpenses: total,
          emptyMessage: '',
        ),
      ),
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('DeltaBadge hiển thị đúng màu và không tràn', (tester) async {
    _setViewport(tester, 390, 844);
    await tester.pumpWidget(
      _wrap(
        const Wrap(
          spacing: 8,
          children: [
            DeltaBadge(label: '↓ 10,8%', tone: DeltaTone.positive),
            DeltaBadge(label: '↑ 7,6%', tone: DeltaTone.negative),
            DeltaBadge(label: '0%', tone: DeltaTone.neutral),
          ],
        ),
      ),
    );
    expect(find.text('↓ 10,8%'), findsOneWidget);
    expect(find.text('↑ 7,6%'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('FE-01: Biểu đồ chi tiêu trong kỳ loại bỏ giao dịch trước ngày bắt đầu kỳ', (
    tester,
  ) async {
    _setViewport(tester, 390, 2200);
    final entries = [
      // Newest first (matches repository.entries() ordering) -> default period 02/12/2026 – 01/01/2027.
      Entry(
        id: 'w5',
        day: DateTime.utc(2027, 1, 1),
        kind: EntryKind.expense,
        amount: 3468000,
        category: 'Ăn uống',
      ),
      Entry(
        id: 'w4',
        day: DateTime.utc(2026, 12, 22),
        kind: EntryKind.expense,
        amount: 2432000,
        category: 'Ăn uống',
      ),
      Entry(
        id: 'w3',
        day: DateTime.utc(2026, 12, 15),
        kind: EntryKind.expense,
        amount: 1935000,
        category: 'Ăn uống',
      ),
      Entry(
        id: 'w2',
        day: DateTime.utc(2026, 12, 8),
        kind: EntryKind.expense,
        amount: 1504000,
        category: 'Ăn uống',
      ),
      Entry(
        id: 'w1',
        day: DateTime.utc(2026, 12, 2),
        kind: EntryKind.expense,
        amount: 4955000,
        category: 'Nhà ở',
      ),
      // Before period start (02/12/2026) — MUST NOT be included.
      Entry(
        id: 'pre-2',
        day: DateTime.utc(2026, 12, 1),
        kind: EntryKind.expense,
        amount: 61000,
        category: 'Ăn uống',
      ),
      Entry(
        id: 'pre-1',
        day: DateTime.utc(2026, 11, 30),
        kind: EntryKind.expense,
        amount: 200000,
        category: 'Ăn uống',
      ),
    ];
    final period = Period(DateTime.utc(2026, 12, 2), DateTime.utc(2027, 1, 1));
    final repo = _FakeDashboardRepository(
      statsHandler: (_) => LedgerSummary(
        entries.where((e) => period.contains(e.day)).toList(),
      ),
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: DashboardScreen(
            entries: entries,
            repository: repo,
            openLedger: () {},
            addEntry: () {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // First week starts at 02/12 (clamped to period start) and equals 4.955.000 ₫.
    final firstWeek = find.bySemanticsLabel(RegExp('^Tuần 2/12 · '));
    expect(firstWeek, findsOneWidget);
    await tester.tap(firstWeek);
    await tester.pump();
    expect(find.text('4.955.000 ₫'), findsOneWidget);
    expect(find.text('5.216.000 ₫'), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });

  testWidgets('FE-03: Giữ tuần đang chọn và không nháy spinner khi làm mới nền', (
    tester,
  ) async {
    _setViewport(tester, 390, 844);
    final entries1 = [
      // Newest first so default period ends 30/12/2026.
      Entry(
        id: 'w2',
        day: DateTime.utc(2026, 12, 30),
        kind: EntryKind.expense,
        amount: 3468000,
        category: 'Ăn uống',
      ),
      Entry(
        id: 'w1',
        day: DateTime.utc(2026, 12, 22),
        kind: EntryKind.expense,
        amount: 2432000,
        category: 'Ăn uống',
      ),
    ];
    final entries2 = [
      Entry(
        id: 'w3',
        day: DateTime.utc(2026, 12, 31),
        kind: EntryKind.expense,
        amount: 100000,
        category: 'Ăn uống',
      ),
      ...entries1,
    ];
    final repo = _FakeDashboardRepository(
      statsHandler: (_) => LedgerSummary(entries1),
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: DashboardScreen(
            entries: entries1,
            repository: repo,
            openLedger: () {},
            addEntry: () {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Select week 21/12 (amount 2.432.000 ₫).
    final week21 = find.bySemanticsLabel(RegExp('^Tuần 21/12 · '));
    await tester.ensureVisible(week21);
    await tester.tap(week21);
    await tester.pumpAndSettle();

    // Scroll to a real non-zero offset and record it.
    final scrollableFinder = find.byType(SingleChildScrollView).first;
    await tester.drag(scrollableFinder, const Offset(0, -180));
    await tester.pumpAndSettle();
    final offsetBefore = tester
        .state<ScrollableState>(find.byType(Scrollable).first)
        .position
        .pixels;
    expect(offsetBefore, greaterThan(0));
    expect(find.text('Tuần 21/12 – 27/12'), findsOneWidget);
    expect(find.text('2.432.000 ₫'), findsWidgets);
    expect(
      tester
          .getSemantics(find.bySemanticsLabel(RegExp('^Tuần 21/12 · ')))
          .flagsCollection
          .isSelected,
      Tristate.isTrue,
    );
    expect(
      tester
          .getSemantics(find.bySemanticsLabel(RegExp('^Tuần 28/12 · ')))
          .flagsCollection
          .isSelected,
      Tristate.isFalse,
    );

    // Trigger a slow background stats refresh (simulating 15s poll).
    repo.statsGate = Completer<void>();
    repo.statsHandler = (_) => LedgerSummary(entries2);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: DashboardScreen(
            entries: entries2,
            repository: repo,
            openLedger: () {},
            addEntry: () {},
          ),
        ),
      ),
    );
    await tester.pump();
    // Existing content, selected week, and scroll offset stay intact while loading.
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(
      tester
          .state<ScrollableState>(find.byType(Scrollable).first)
          .position
          .pixels,
      closeTo(offsetBefore, 0.5),
    );
    expect(find.text('Tuần 21/12 – 27/12'), findsOneWidget);
    expect(find.text('2.432.000 ₫'), findsWidgets);

    repo.statsGate!.complete();
    await tester.pumpAndSettle();
    // Selected week and scroll offset stay intact after refresh completes.
    expect(
      tester
          .state<ScrollableState>(find.byType(Scrollable).first)
          .position
          .pixels,
      closeTo(offsetBefore, 0.5),
    );
    expect(
      tester
          .getSemantics(find.bySemanticsLabel(RegExp('^Tuần 21/12 · ')))
          .flagsCollection
          .isSelected,
      Tristate.isTrue,
    );
    expect(
      tester
          .getSemantics(find.bySemanticsLabel(RegExp('^Tuần 28/12 · ')))
          .flagsCollection
          .isSelected,
      Tristate.isFalse,
    );
    expect(find.text('Tuần 21/12 – 27/12'), findsOneWidget);
    expect(find.text('2.432.000 ₫'), findsWidgets);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });

  testWidgets('FE-06: Giữ snapshot đồng nhất giữa tổng chi và biểu đồ khi API thống kê lỗi 503', (
    tester,
  ) async {
    _setViewport(tester, 390, 2200);
    final entries1 = [
      Entry(
        id: 'w2',
        day: DateTime.utc(2026, 12, 30),
        kind: EntryKind.expense,
        amount: 3468000,
        category: 'Ăn uống',
      ),
      Entry(
        id: 'w1',
        day: DateTime.utc(2026, 12, 22),
        kind: EntryKind.expense,
        amount: 2432000,
        category: 'Ăn uống',
      ),
    ];
    final entries2 = [
      Entry(
        id: 'w3',
        day: DateTime.utc(2026, 12, 31),
        kind: EntryKind.expense,
        amount: 100000,
        category: 'Ăn uống',
      ),
      ...entries1,
    ];
    final repo = _FakeDashboardRepository(
      statsHandler: (_) => LedgerSummary(entries1),
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: DashboardScreen(
            entries: entries1,
            repository: repo,
            openLedger: () {},
            addEntry: () {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('5.900.000 ₫'), findsWidgets);
    expect(find.text('3.468.000 ₫'), findsOneWidget);

    // Entries update (+100.000 ₫), but /statistics fails with HTTP 503.
    repo.statsError = const RequestFailure('Dịch vụ tạm bận', status: 503);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: DashboardScreen(
            entries: entries2,
            repository: repo,
            openLedger: () {},
            addEntry: () {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Chart and KPI MUST stay on the same last-synced snapshot (no 100.000 ₫ skew).
    expect(find.text('5.900.000 ₫'), findsWidgets);
    expect(find.text('3.468.000 ₫'), findsOneWidget);
    expect(find.text('3.568.000 ₫'), findsNothing);
    expect(find.text('6.000.000 ₫'), findsNothing);
    expect(
      find.text(
        'Chưa cập nhật được thống kê mới nhất. Đang hiển thị số liệu đồng bộ gần nhất.',
      ),
      findsOneWidget,
    );
    expect(find.widgetWithText(OutlinedButton, 'Thử lại'), findsOneWidget);

    // Retry succeeds -> both KPI and chart advance together atomically.
    repo.statsError = null;
    repo.statsHandler = (_) => LedgerSummary(entries2);
    await tester.tap(find.widgetWithText(OutlinedButton, 'Thử lại'));
    await tester.pumpAndSettle();
    expect(find.text('6.000.000 ₫'), findsWidgets);
    expect(find.text('3.568.000 ₫'), findsOneWidget);
    expect(
      find.text(
        'Chưa cập nhật được thống kê mới nhất. Đang hiển thị số liệu đồng bộ gần nhất.',
      ),
      findsNothing,
    );
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });

  testWidgets('FE-05: Thẻ Cần chú ý cho xem đầy đủ khi có hơn 2 khoản đến hạn', (
    tester,
  ) async {
    _setViewport(tester, 390, 2200);
    final bills = [
      for (var i = 1; i <= 5; i++)
        {
          'label': 'Hóa đơn $i',
          'category': 'utilities',
          'amount_vnd': i * 100000,
          'due_date': '2027-01-0$i',
        },
    ];
    final entries = [
      Entry(
        id: 'e1',
        day: DateTime.utc(2027, 1, 1),
        kind: EntryKind.income,
        amount: 8000000,
        category: 'Lương',
      ),
      Entry(
        id: 'e2',
        day: DateTime.utc(2027, 1, 1),
        kind: EntryKind.expense,
        amount: 750000,
        category: 'Ăn uống',
      ),
    ];
    final repo = _FakeDashboardRepository(
      bills: bills,
      statsHandler: (_) => LedgerSummary(entries),
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: DashboardScreen(
            entries: entries,
            repository: repo,
            openLedger: () {},
            addEntry: () {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // QA-01: Positive net balance formats cleanly without leading '+'.
    expect(find.text('7.250.000 ₫'), findsOneWidget);
    expect(find.text('+7.250.000 ₫'), findsNothing);

    // Initially only 2 bills shown with expand toggle (+3).
    expect(find.textContaining('Hóa đơn 1'), findsOneWidget);
    expect(find.textContaining('Hóa đơn 2'), findsOneWidget);
    expect(find.textContaining('Hóa đơn 3'), findsNothing);
    expect(find.text('Xem tất cả 5 khoản sắp đến hạn (+3)'), findsOneWidget);

    await tester.tap(find.text('Xem tất cả 5 khoản sắp đến hạn (+3)'));
    await tester.pump();
    for (var i = 1; i <= 5; i++) {
      expect(find.textContaining('Hóa đơn $i'), findsOneWidget);
    }
    expect(find.text('Thu gọn khoản sắp đến hạn'), findsOneWidget);

    await tester.tap(find.text('Thu gọn khoản sắp đến hạn'));
    await tester.pump();
    expect(find.textContaining('Hóa đơn 3'), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
    repo.dispose();
  });
}
