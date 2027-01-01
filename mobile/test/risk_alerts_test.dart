import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/demo_repository.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/risk_alerts.dart';

Map<String, dynamic> risk(
  String id, {
  String level = 'CRITICAL',
  int score = 70,
  String status = 'UNREAD',
}) => {
  'alert_id': id,
  'transaction_id': 'sepay-$id',
  'amount_vnd': 20000000,
  'timestamp': '2026-12-14T00:03:00+07:00',
  'category': 'other',
  'bank_name': 'MBBank',
  'wallet_name': 'MB',
  'account_masked': '••••6789',
  'risk_score': score,
  'risk_level': level,
  'status': status,
  'needs_confirmation':
      level != 'MEDIUM' && (status == 'UNREAD' || status == 'READ'),
  'monthly_bill': false,
  'reasons': [
    'Giao dịch phát sinh trong khung giờ 00:00–05:00.',
    'Số tiền gấp 200 lần mức chi thông thường của bạn (100.000 ₫).',
  ],
  'created_at': '2026-12-14T00:03:05+07:00',
};

class RiskRepository extends ApiRepository {
  RiskRepository({this.failure}) : super(onExpired: () {});

  final risks = {'a': risk('a'), 'b': risk('b', level: 'MEDIUM', score: 30)};
  final calls = <String>[];
  Object? sent;
  RequestFailure? failure;

  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async {
    calls.add('$method $path');
    if (failure case final error?) throw error;
    final uri = Uri.parse(path);
    final parts = uri.pathSegments;
    if (path == '/risk-alerts/summary') {
      final waiting = risks.values
          .where((a) => a['needs_confirmation'] == true)
          .toList();
      return {
        'unread_count': risks.values
            .where((a) => a['status'] == 'UNREAD')
            .length,
        'medium_count': 1,
        'high_count': 0,
        'critical_count': waiting.length,
        'pending_confirmation_count': waiting.length,
        'pending': waiting,
      };
    }
    if (method == 'GET') {
      final items = risks.values
          .where(
            (a) =>
                (uri.queryParameters['risk_level'] ?? a['risk_level']) ==
                    a['risk_level'] &&
                (uri.queryParameters['status'] ?? a['status']) == a['status'],
          )
          .toList();
      return {'items': items, 'total': items.length, 'limit': 20, 'offset': 0};
    }
    final alert = risks[parts[1]]!;
    if (parts[2] == 'read') {
      if (alert['status'] == 'UNREAD') alert['status'] = 'READ';
    } else {
      sent = body;
      alert['status'] = body!['feedback_type'];
      alert['needs_confirmation'] = false;
    }
    return {
      ...alert,
      'actions': ['Liên hệ ngân hàng ngay để báo giao dịch.'],
      'assessment': {
        'personalization_reason': null,
        'detection_mode': 'rules_only',
      },
    };
  }
}

Future<void> show(
  WidgetTester tester,
  Widget child, {
  double width = 390,
  Brightness brightness = Brightness.light,
}) async {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = Size(width, 1400);
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    MaterialApp(
      theme: somayTheme(brightness: brightness),
      home: Scaffold(body: child),
    ),
  );
  await tester.pumpAndSettle();
}

Future<Widget> hub(RiskRepository repository, {VoidCallback? ledger}) async =>
    AlertsHub(
      repository: repository,
      summary: await loadRiskSummary(repository),
      revision: Object(),
      onAnswered: () {},
      openLedger: ledger ?? () {},
      spending: const Text('Danh sách chi tiêu F4'),
    );

void main() {
  for (final width in [360.0, 1280.0]) {
    for (final brightness in Brightness.values) {
      testWidgets('The dashboard card says what to check, $width $brightness', (
        tester,
      ) async {
        final summary = (await loadRiskSummary(RiskRepository()))!;
        RiskAlert? opened;
        await show(
          tester,
          RiskBanner(summary: summary, open: (alert) => opened = alert),
          width: width,
          brightness: brightness,
        );
        expect(find.text('Cần kiểm tra ngay một giao dịch'), findsOneWidget);
        expect(find.textContaining('00:03'), findsOneWidget);
        expect(find.textContaining('••••6789'), findsOneWidget);
        await tester.tap(find.text('Xem chi tiết'));
        expect(opened!.id, 'a');
        expect(tester.takeException(), isNull);
      });
    }
  }

  testWidgets('"Đúng là tôi" is saved and leaves the question', (tester) async {
    final repository = RiskRepository();
    await show(tester, await hub(repository));
    expect(find.text('Giao dịch ngân hàng'), findsOneWidget);
    await tester.tap(find.textContaining('Mức khẩn cấp').first);
    await tester.pumpAndSettle();
    expect(repository.calls, contains('POST /risk-alerts/a/read'));
    expect(find.text('Điểm rủi ro 70/100'), findsOneWidget);
    expect(find.textContaining('gấp 200 lần'), findsOneWidget);
    expect(find.textContaining('hack'), findsNothing);
    await tester.tap(find.text('Đúng là tôi'));
    await tester.pumpAndSettle();
    expect(repository.sent, {
      'feedback_type': 'CONFIRMED_LEGITIMATE',
      'change': false,
    });
    expect(
      find.text('Bạn đã xác nhận đây là giao dịch của mình.'),
      findsOneWidget,
    );
    expect(find.text('Đổi câu trả lời'), findsOneWidget);
    expect((await loadRiskSummary(repository))!.pending, isEmpty);
  });

  testWidgets('"Không phải tôi" shows five steps and can open the ledger', (
    tester,
  ) async {
    final repository = RiskRepository();
    var ledger = false;
    await show(tester, await hub(repository, ledger: () => ledger = true));
    await tester.tap(find.textContaining('Mức khẩn cấp').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Không phải tôi'));
    await tester.pumpAndSettle();
    expect(find.text('Bảo vệ tài khoản ngay'), findsOneWidget);
    for (final step in ProtectionGuide.steps) {
      expect(find.textContaining(step), findsOneWidget);
    }
    expect(
      find.textContaining('Sổ Mây không thể khóa tài khoản thay bạn'),
      findsOneWidget,
    );
    await tester.tap(find.text('Xem hướng dẫn bảo vệ tài khoản').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('số điện thoại in sau thẻ'), findsOneWidget);
    await tester.tap(find.text('Xem giao dịch liên quan'));
    await tester.pumpAndSettle();
    expect(ledger, isTrue);
    expect(find.byType(Dialog), findsNothing);
  });

  testWidgets('The guide still opens when the answer could not be saved', (
    tester,
  ) async {
    final repository = RiskRepository();
    await show(tester, await hub(repository));
    await tester.tap(find.textContaining('Mức khẩn cấp').first);
    await tester.pumpAndSettle();
    repository.failure = const RequestFailure('Không kết nối được máy chủ.');
    await tester.tap(find.text('Không phải tôi'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Câu trả lời chưa lưu được'), findsOneWidget);
    await tester.tap(find.text('Đã hiểu'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Chưa lưu được câu trả lời'), findsOneWidget);
    expect(find.text('Không phải tôi'), findsOneWidget);
  });

  testWidgets('Filters reach the server and an empty list is explained', (
    tester,
  ) async {
    final repository = RiskRepository();
    await show(tester, await hub(repository));
    expect(find.byType(ListTile), findsNWidgets(2));
    await tester.tap(find.byType(DropdownButtonFormField<RiskLevel?>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cao').last);
    await tester.pumpAndSettle();
    expect(
      repository.calls,
      contains('GET /risk-alerts?limit=20&risk_level=HIGH'),
    );
    expect(find.text('Không có cảnh báo nào'), findsOneWidget);
  });

  testWidgets('A failed list can be loaded again', (tester) async {
    final repository = RiskRepository();
    final screen = await hub(repository);
    await show(tester, screen);
    repository.failure = const RequestFailure('Mất mạng.');
    await tester.tap(find.text('Tải lại'));
    await tester.pumpAndSettle();
    expect(find.byType(RetryPanel), findsOneWidget);
    repository.failure = null;
    await tester.tap(find.text('Thử lại'));
    await tester.pumpAndSettle();
    expect(find.byType(ListTile), findsNWidgets(2));
  });

  testWidgets('Without bank alerts only the spending list is shown', (
    tester,
  ) async {
    final repository = RiskRepository()..risks.clear();
    await show(tester, await hub(repository));
    expect(find.text('Danh sách chi tiêu F4'), findsOneWidget);
    expect(find.text('Giao dịch ngân hàng'), findsNothing);
  });

  testWidgets('The badge is hidden at zero and read aloud otherwise', (
    tester,
  ) async {
    await show(
      tester,
      const Row(
        children: [
          UnreadBadge(count: 0, child: Icon(Icons.abc)),
          UnreadBadge(count: 120, child: Icon(Icons.abc)),
        ],
      ),
    );
    expect(find.byType(Badge), findsOneWidget);
    expect(find.text('99+'), findsOneWidget);
    expect(find.bySemanticsLabel('120 cảnh báo chưa đọc'), findsOneWidget);
  });

  test('An older or switched-off server simply has no bank alerts', () async {
    final off = RiskRepository(
      failure: const RequestFailure('Không có.', status: 404),
    );
    expect(await loadRiskSummary(off), isNull);
    expect((await loadRiskAlerts(off)).total, 0);
  });

  test('F4 does not repeat a payment that F4.1 already asks about', () {
    Map<String, dynamic> item(String id, String? alert) => {
      'transaction_id': id,
      'timestamp': '2026-08-10T10:00:00+07:00',
      'amount_vnd': 1500000,
      'category': 'shopping',
      'anomaly_score': .2,
      'threshold': .1,
      'is_anomaly': true,
      'risk_alert_id': alert,
      'reasons': <String>[],
    };
    final batch = AlertBatch({
      'status': 'ok',
      'model_version': 'v1',
      'total_evaluated': 2,
      'disclaimer': '',
      'items': [item('bank', 'a'), item('cash', null)],
    });
    expect(batch.items.map((i) => i.id), ['cash']);
  });
}
