import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/advice.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/moment_field.dart';
import 'package:so_may/src/savings_screen.dart';

const names = {'food': 'Ăn uống', 'housing': 'Nhà ở'};

Map<String, dynamic> today(
  String status, {
  int left = 0,
  int perDay = 0,
  int waiting = 0,
}) => {
  'as_of_date': '2026-08-21',
  'room': {
    'status': status,
    'days_left': 11,
    'budget_vnd': 5000000,
    'spent_vnd': 3000000,
    'bills_vnd': status == 'not_configured' ? 0 : 900000,
    'left_vnd': left,
    'per_day_vnd': perDay,
  },
  'bills': [
    if (waiting > 0)
      {
        'label': '',
        'category': 'housing',
        'amount_vnd': 900000,
        'due_date': '2026-08-25',
      },
  ],
  'uncategorized': waiting,
  'alerts': waiting,
  'bill_questions': waiting,
};

Map<String, dynamic> option(String key, int food) => {
  'key': key,
  'essential_vnd': 4000000 + food,
  'optional_vnd': 1000000,
  'categories': [
    {'category': 'food', 'usual_vnd': 2000000, 'planned_vnd': food},
  ],
};

class SavingsRepository extends ApiRepository {
  SavingsRepository(this.status) : super(onExpired: () {});
  final String status;
  List<int>? saved;

  @override
  Map<String, String> get categories => names;
  @override
  Future<List<int>?> budget() async => saved;
  @override
  Future<List<int>> saveBudget(List<int> amounts) async => saved = amounts;
  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async => status == 'ready'
      ? {
          'status': 'ready',
          'months_used': 3,
          'months_required': 3,
          'first_month': '2026-05-01',
          'last_month': '2026-07-01',
          'income_vnd': 8000000,
          'options': [
            option('keep', 2000000),
            option('balanced', 1500000),
            option('thrifty', 1000000),
          ],
          'recommended': 'balanced',
        }
      : {
          'status': status,
          'months_used': 1,
          'months_required': 3,
          'first_month': null,
          'last_month': null,
          'income_vnd': 0,
          'options': <Object>[],
          'recommended': null,
        };
}

void main() {
  Future<void> show(
    WidgetTester tester,
    Widget child, {
    double text = 1,
  }) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 2600);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: MediaQuery(
          data: MediaQueryData(
            size: const Size(390, 2600),
            textScaler: TextScaler.linear(text),
          ),
          child: Scaffold(body: child),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  group('Hôm nay bạn nên biết', () {
    Future<List<String>> card(
      WidgetTester tester,
      Map<String, dynamic> data,
    ) async {
      final opened = <String>[];
      await show(
        tester,
        SingleChildScrollView(
          child: TodayCard(
            advice: TodayAdvice(data, names),
            openLedger: () => opened.add('ledger'),
            openAlerts: () => opened.add('alerts'),
            openSavings: () => opened.add('savings'),
            openForecast: () => opened.add('forecast'),
          ),
        ),
      );
      return opened;
    }

    testWidgets('nói còn được tiêu bao nhiêu và việc cần làm', (tester) async {
      final opened = await card(
        tester,
        today('ok', left: 1100000, perDay: 100000, waiting: 2),
      );
      expect(find.text('100.000 ₫'), findsOneWidget);
      expect(
        find.text(
          'Còn 11 ngày đến hết tháng 8, còn 1.100.000 ₫. Đã trừ 900.000 ₫ khoản định kỳ chưa trả.',
        ),
        findsOneWidget,
      );
      expect(find.text('Nhà ở · 25/8'), findsOneWidget);
      await tester.tap(find.text('2 giao dịch cần chọn danh mục'));
      await tester.tap(find.text('2 khoản chi khác thói quen'));
      await tester.tap(find.text('2 khoản có thể là định kỳ'));
      expect(opened, ['ledger', 'alerts', 'alerts']);
    });

    testWidgets('báo khi vượt ngân sách', (tester) async {
      await card(tester, today('over', left: -250000));
      expect(find.text('Vượt 250.000 ₫'), findsOneWidget);
      expect(find.text('Không có khoản định kỳ nào.'), findsOneWidget);
    });

    testWidgets('mời lập ngân sách khi chưa có', (tester) async {
      final opened = await card(tester, today('not_configured'));
      await tester.tap(find.text('Lập ngân sách'));
      expect(opened, ['savings']);
    });
  });

  group('Kế hoạch tiết kiệm', () {
    testWidgets('đưa ba phương án và áp dụng một phương án', (tester) async {
      final repository = SavingsRepository('ready');
      var refreshed = 0;
      await show(
        tester,
        SavingsScreen(repository: repository, onSaved: () => refreshed++),
      );
      expect(find.text('Đề xuất'), findsOneWidget);
      expect(find.text('Ăn uống: 2.000.000 ₫ → 1.500.000 ₫'), findsOneWidget);
      expect(find.textContaining(RegExp(r'^\d+ tháng$')), findsNothing);
      await tester.enterText(find.byType(TextFormField).first, '6000000');
      await tester.pumpAndSettle();
      for (final months in ['6 tháng', '4 tháng', '3 tháng']) {
        expect(find.text(months), findsOneWidget);
      }
      await tester.tap(find.text('Áp dụng “Vừa sức”'));
      await tester.pumpAndSettle();
      expect(repository.saved, [6000000, 0, 8000000, 5500000, 1000000]);
      expect(refreshed, 1);
      expect(find.text('Đang áp dụng'), findsOneWidget);
      expect(find.text('Đã đặt ngân sách tháng: 6.500.000 ₫.'), findsOneWidget);
    });

    testWidgets('chưa đủ ba tháng thì nhập tay, không điền số giả', (
      tester,
    ) async {
      await show(
        tester,
        SavingsScreen(repository: SavingsRepository('short_history')),
      );
      expect(find.text('Chưa đủ lịch sử để đề xuất'), findsOneWidget);
      expect(find.text('Chưa thể tính kịch bản'), findsOneWidget);
      expect(find.text('Theo lịch sử'), findsNothing);
      final fields = tester.widgetList<TextFormField>(
        find.byType(TextFormField),
      );
      expect(fields.map((field) => field.controller!.text), [
        '',
        '0',
        '',
        '',
        '',
      ]);
    });
  });

  group('Ô ngày và giờ', () {
    const original = '2026-11-14T12:34:56.123456+07:00';

    Future<GlobalKey<FormState>> field(
      WidgetTester tester,
      TextEditingController timestamp, {
      DateTime? lastDay,
      double text = 1,
    }) async {
      final form = GlobalKey<FormState>();
      await show(
        tester,
        Form(
          key: form,
          child: MomentField(timestamp: timestamp, lastDay: lastDay),
        ),
        text: text,
      );
      return form;
    }

    testWidgets('gõ được và giữ giây của giao dịch cũ', (tester) async {
      final timestamp = TextEditingController(text: original);
      final form = await field(tester, timestamp);
      final day = find.byType(TextFormField).first;
      final time = find.byType(TextFormField).last;
      expect(find.text('14/11/2026'), findsOneWidget);
      await tester.enterText(time, '12:34');
      expect(timestamp.text, original);
      await tester.enterText(day, '5/3/2026');
      await tester.enterText(time, '9:05');
      expect(timestamp.text, '2026-03-05T09:05:56.123456+07:00');
      expect(form.currentState!.validate(), isTrue);
    });

    testWidgets('từ chối ngày không có thật và ngày chưa đến', (tester) async {
      final timestamp = TextEditingController(text: original);
      final form = await field(
        tester,
        timestamp,
        lastDay: DateTime(2026, 12, 31),
        text: 2,
      );
      final day = find.byType(TextFormField).first;
      await tester.enterText(day, '31/02/2026');
      expect(form.currentState!.validate(), isFalse);
      await tester.pump();
      expect(find.text('Nhập ngày dạng 31/12/2026.'), findsOneWidget);
      await tester.enterText(day, '01/01/2027');
      expect(form.currentState!.validate(), isFalse);
      await tester.pump();
      expect(find.text('Chưa đến ngày này.'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });
}
