import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/advice.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/month_outlook.dart';

Map<String, dynamic> expectation(String? level, [double? chance]) => {
  'predicted_vnd': 15200400,
  'low_vnd': 12100000,
  'high_vnd': 19300000,
  'level': level,
  'chance_over': chance,
};

Map<String, dynamic> outlook({
  String status = 'ok',
  Map<String, dynamic>? expected,
  int budget = 13000000,
  int days = 12,
  int daily = 500000,
  String? warnedOn,
  List<Map<String, dynamic>> reviews = const [],
}) => {
  'status': status,
  'as_of_date': '2026-12-${'$days'.padLeft(2, '0')}',
  'months_used': status == 'ok' ? 3 : 0,
  'room': {
    'status': budget == 0 ? 'not_configured' : 'ok',
    'days_left': 32 - days,
    'budget_vnd': budget,
    'spent_vnd': days * daily,
    'bills_vnd': 3200000,
    'left_vnd': 3800000,
    'per_day_vnd': 190000,
  },
  'daily_vnd': List.filled(days, daily),
  'usual_vnd': 13000000,
  'usual_by_now_vnd': 4700000,
  'expected': expected,
  'warned_on': warnedOn,
  'reviews': reviews,
};

class MonthRepository extends ApiRepository {
  MonthRepository(this.data) : super(onExpired: () {});
  final Map<String, dynamic>? data;

  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async => data ?? (throw RequestFailure('Không kết nối được.'));
}

void main() {
  Future<void> show(
    WidgetTester tester,
    Map<String, dynamic>? data, {
    double width = 390,
    double text = 1,
    Brightness brightness = Brightness.light,
    VoidCallback? onOpenWallets,
  }) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = Size(width, 1800);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(brightness: brightness),
        home: MediaQuery(
          data: MediaQueryData(
            size: Size(width, 1800),
            textScaler: TextScaler.linear(text),
          ),
          child: Scaffold(
            body: SingleChildScrollView(
              child: MonthOutlookPanel(
                repository: MonthRepository(data),
                entries: const [],
                onOpenWallets: onOpenWallets,
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('Báo trước: khả năng, mức nên giữ, ngày bắt đầu báo', (
    tester,
  ) async {
    await show(
      tester,
      outlook(expected: expectation('likely', .7), warnedOn: '2026-12-09'),
    );
    expect(find.text('15.200.000 ₫'), findsOneWidget);
    expect(find.text('Nhiều khả năng vượt ngân sách tháng này'), findsOne);
    expect(find.textContaining('khả năng vượt khoảng 70%'), findsOneWidget);
    expect(find.textContaining('tối đa 190.000 ₫ mỗi ngày'), findsOneWidget);
    expect(find.textContaining('bắt đầu báo từ ngày 9'), findsOneWidget);
    // 15,2 triệu = 6 đã chi + 3,2 định kỳ + 6 chi khác.
    expect(find.text('6.000.000 ₫'), findsNWidgets(2));
    expect(
      find.text(
        'Nhiều hơn cùng thời điểm trung bình 3 tháng trước 1.300.000 ₫.',
      ),
      findsOneWidget,
    );
  });

  testWidgets('Đã báo trước đó thì vẫn nhắc, nói rõ khả năng đã giảm', (
    tester,
  ) async {
    await show(tester, outlook(expected: expectation('watch', .5)));
    expect(find.text('Vẫn cần để ý ngân sách tháng này'), findsOneWidget);
    expect(
      find.textContaining('khả năng vượt đã giảm còn khoảng 50%'),
      findsOneWidget,
    );
  });

  testWidgets('Khoảng 50% thì nói chưa rõ, không cảnh báo', (tester) async {
    await show(tester, outlook(expected: expectation('unsure', .5)));
    expect(
      find.text('Chưa rõ tháng này có vượt ngân sách không'),
      findsOneWidget,
    );
    expect(find.byIcon(Icons.warning_amber_rounded), findsNothing);
  });

  testWidgets('Đã vượt thì nói số đã vượt, không nói phần trăm', (
    tester,
  ) async {
    await show(
      tester,
      outlook(expected: expectation('over', 1), budget: 5000000),
    );
    expect(find.textContaining('Đã chi quá 1.000.000 ₫.'), findsOneWidget);
    expect(find.textContaining('khả năng vượt'), findsNothing);
  });

  testWidgets('Chưa đặt ngân sách: chỉ có tổng dự kiến', (tester) async {
    await show(tester, outlook(expected: expectation(null), budget: 0));
    expect(find.text('15.200.000 ₫'), findsOneWidget);
    expect(find.textContaining('gân sách'), findsNothing);
  });

  testWidgets('Chưa đủ một tháng, lỗi kết nối', (tester) async {
    await show(tester, outlook(status: 'short_history'));
    expect(find.textContaining('ít nhất một tháng'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await show(tester, null);
    expect(find.byType(RetryPanel), findsOneWidget);
  });

  testWidgets('Tháng đã qua nói cả lần báo đúng và báo sai', (tester) async {
    Map<String, dynamic> review(
      int month,
      String result,
      String? warned,
      String? over,
    ) => {
      'month': '2026-${'$month'.padLeft(2, '0')}-01',
      'budget_vnd': 1,
      'total_vnd': 1,
      'warned_on': warned,
      'over_on': over,
      'result': result,
    };
    await show(
      tester,
      outlook(
        expected: expectation('unlikely', .1),
        reviews: [
          review(11, 'warned', '2026-11-09', '2026-11-24'),
          review(10, 'missed', null, '2026-10-17'),
          review(9, 'false_alarm', '2026-09-20', null),
          review(8, 'calm', null, null),
        ],
      ),
    );
    for (final text in [
      'Tháng 11: báo từ ngày 9, vượt thật ngày 24.',
      'Tháng 10: vượt ngày 17 nhưng không báo trước được.',
      'Tháng 9: có báo từ ngày 20 nhưng cuối tháng không vượt.',
      'Tháng 8: không báo và cũng không vượt.',
    ]) {
      expect(find.text(text), findsOneWidget);
    }
    expect(find.bySemanticsLabel('Chưa đúng'), findsNWidgets(2));
  });

  testWidgets('Chạm vào biểu đồ để đọc từng ngày', (tester) async {
    await show(tester, outlook(expected: expectation('unsure', .5)));
    expect(find.text('12/12: đã chi 6.000.000 ₫'), findsOneWidget);
    final chart = find.descendant(
      of: find.byType(MonthChart),
      matching: find.byType(GestureDetector),
    );
    await tester.tapAt(tester.getTopLeft(chart) + const Offset(1, 20));
    await tester.pump();
    expect(find.text('1/12: đã chi 500.000 ₫'), findsOneWidget);
    await tester.tapAt(tester.getTopRight(chart) + const Offset(-1, 20));
    await tester.pump();
    expect(
      find.text('31/12: dự kiến từ 12.100.000 ₫ đến 19.300.000 ₫'),
      findsOneWidget,
    );
  });

  for (final (width, text) in [(320.0, 2.0), (390.0, 1.0), (1200.0, 1.0)]) {
    testWidgets('Không tràn ở $width px, chữ x$text, ngày đầu và ngày cuối', (
      tester,
    ) async {
      for (final days in [1, 31]) {
        for (final brightness in Brightness.values) {
          await show(
            tester,
            outlook(expected: expectation('likely', .6), days: days),
            width: width,
            text: text,
            brightness: brightness,
          );
          expect(tester.takeException(), isNull);
          await tester.pumpWidget(const SizedBox());
        }
      }
    });
  }

  test('Thẻ Tổng quan dùng cùng cách nói', () {
    expect(MonthExpectation(expectation('unlikely', .15)).chance, 15);
    expect(
      TodayAdvice({
        'as_of_date': '2026-12-12',
        'room': outlook()['room'],
        'month': expectation('likely', .7),
        'bills': <Object>[],
        'uncategorized': 0,
        'alerts': 0,
        'bill_questions': 0,
      }, const {}).month!.warning,
      isTrue,
    );
  });

  testWidgets('Người mới được dẫn tới Ví để đặt số dư hoặc xác nhận lịch sử', (
    tester,
  ) async {
    var opened = false;
    await show(
      tester,
      outlook(status: 'short_history'),
      onOpenWallets: () => opened = true,
    );
    expect(find.textContaining('đặt số dư đầu kỳ'), findsOneWidget);
    await tester.tap(find.text('Mở Ví'));
    expect(opened, isTrue);
  });

  testWidgets('Đã theo dõi nhưng chưa chi thì không mời mở Ví', (tester) async {
    await show(tester, outlook(status: 'no_spending'), onOpenWallets: () {});
    expect(find.text('Chưa ước tính được cuối tháng này'), findsOneWidget);
    expect(find.text('Mở Ví'), findsNothing);
  });
}
