import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/insights.dart';

Map<String, dynamic> forecast({Map<String, dynamic>? personal, num? total}) => {
  'status': total == null ? 'insufficient_data' : 'ok',
  'user_id': 'qa_a',
  'as_of_date': '2026-12-31',
  'horizon_days': 7,
  'forecast_start_date': '2027-01-01',
  'forecast_end_date': '2027-01-07',
  'predicted_total_vnd': total,
  'unit': 'VND',
  'model_name': 'personal_model',
  'model_version': 'personal-v2.0.0',
  'days_available': total == null ? 3 : 18,
  'min_days_required': 7,
  'limitations_note': 'Dự báo là ước lượng.',
  'personal': {
    'stage': total == null ? 'collecting' : 'early',
    'full_days_required': 28,
    'history_source': 'estimated',
    'history_start_date': '2026-12-14',
    'next_step': total == null ? 'keep_recording' : 'confirm_history',
    'confidence': total == null ? null : 'low',
    'low_vnd': total == null ? null : 300000,
    'high_vnd': total == null ? null : 1400000,
    'usual_week_vnd': total == null ? null : 700000,
    'effects': [
      if (total != null) {'factor': 'trend', 'effect_vnd': -60000},
    ],
    'method': total == null ? null : 'model',
    'correction_factor': 1.0,
    'live_accuracy': null,
    'replay_accuracy': null,
    'budget': null,
    'can_give_feedback': total != null,
    'feedback': null,
    ...?personal,
  },
};

void main() {
  Future<List<http.Request>> open(
    WidgetTester tester,
    Map<String, dynamic> data, {
    double width = 390,
    VoidCallback? onOpenWallets,
  }) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = Size(width, 2400);
    addTearDown(tester.view.reset);
    final requests = <http.Request>[];
    final repository = ApiRepository(
      base: Uri.parse('http://local'),
      onExpired: () {},
      client: MockClient((request) async {
        final body = switch (request.url.path) {
          '/auth/login' => {
            'access_token': 'test-session',
            'user': {
              'user_id': 'qa_a',
              'demo_context': null,
              'tracking_window': {
                'start_date': '2026-12-01',
                'end_date': '2026-12-20',
              },
            },
          },
          '/categories' => {'items': <Object>[]},
          '/onboarding' => <String, Object>{},
          '/forecast' => data,
          _ => <String, Object>{},
        };
        requests.add(request);
        if (request.url.path == '/forecast/feedback') {
          final sent = jsonDecode(request.body) as Map<String, dynamic>;
          (data['personal'] as Map)['feedback'] = {
            'rating': sent['rating'],
            'reason': sent['reason'],
          };
        }
        return http.Response.bytes(utf8.encode(jsonEncode(body)), 200);
      }),
    );
    addTearDown(repository.dispose);
    await repository.signInPersonal('qa_a', 'test-password');
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: ForecastScreen(
            repository: repository,
            entries: const [],
            onOpenWallets: onOpenWallets,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    return requests;
  }

  for (final width in [390.0, 1360.0]) {
    testWidgets('early forecast shows range, reasons and feedback at $width', (
      tester,
    ) async {
      final requests = await open(
        tester,
        forecast(total: 620401),
        width: width,
      );
      expect(tester.takeException(), isNull);
      // A personal account always asks for today, not for a stale confirmed date.
      expect(
        requests.lastWhere((r) => r.url.path == '/forecast').url.query,
        isEmpty,
      );
      expect(find.text('620.000 ₫'), findsOneWidget);
      expect(find.text('Có thể từ 300.000 ₫ đến 1.400.000 ₫'), findsOneWidget);
      expect(find.text('Dự báo sớm · 18/28 ngày lịch sử'), findsOneWidget);
      expect(find.text('Độ tin cậy: Thấp'), findsOneWidget);
      expect(find.textContaining('giảm khoảng 60.000 ₫'), findsOneWidget);
      expect(find.text('Nhập ngân sách'), findsOneWidget);

      await tester.tap(find.text('Quá cao'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Có khoản bất thường'));
      await tester.pumpAndSettle();
      final sent = requests.where((r) => r.url.path == '/forecast/feedback');
      expect(jsonDecode(sent.last.body), {
        'as_of_date': '2026-12-31',
        'model_version': 'personal-v2.0.0',
        'rating': 'too_high',
        'reason': 'one_off_expense',
      });
      expect(find.text('Đã lưu phản hồi về dự báo.'), findsOneWidget);
    });
  }

  testWidgets('bills due next week are listed apart from daily spending', (
    tester,
  ) async {
    await open(
      tester,
      forecast(
        total: 3600000,
        personal: {
          'bills': [
            {
              'label': 'Tiền nhà',
              'category': 'housing',
              'amount_vnd': 3000000,
              'due_date': '2027-01-05',
            },
          ],
          'effects': [
            {'factor': 'bills', 'effect_vnd': 2300000},
          ],
        },
      ),
    );
    expect(find.text('Tiền nhà · khoảng 5/1'), findsOneWidget);
    expect(find.text('3.000.000 ₫'), findsOneWidget);
    expect(find.text('Chi thường ngày: khoảng 600.000 ₫'), findsOneWidget);
    expect(
      find.textContaining('Có khoản định kỳ đến hạn làm dự báo tăng'),
      findsOneWidget,
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('progress replaces a forecast before seven days', (tester) async {
    await open(tester, forecast());
    expect(find.text('Đã có 3/7 ngày lịch sử'), findsOneWidget);
    expect(find.textContaining('04/01/2027'), findsOneWidget);
    expect(find.textContaining('Có thể từ'), findsNothing);
  });

  testWidgets('missing opening balance leads to the wallet page', (
    tester,
  ) async {
    var opened = false;
    await open(
      tester,
      forecast(personal: {'next_step': 'set_opening_balance'}),
      onOpenWallets: () => opened = true,
    );
    await tester.tap(find.text('Mở ví để đặt số dư'));
    expect(opened, isTrue);
  });

  testWidgets('history is confirmed only after an explicit answer', (
    tester,
  ) async {
    final requests = await open(tester, forecast(total: 620000));
    Iterable<http.Request> writes() =>
        requests.where((r) => r.url.path == '/tracking-window');
    await tester.tap(find.text('Xác nhận lịch sử'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Chưa đủ'));
    await tester.pumpAndSettle();
    expect(writes(), isEmpty);
    await tester.tap(find.text('Xác nhận lịch sử'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Đã ghi đủ'));
    await tester.pumpAndSettle();
    expect(jsonDecode(writes().single.body), {
      'start_date': '2026-12-14',
      'end_date': '2026-12-31',
      'confirmed': true,
    });
  });

  testWidgets('replayed results are not presented as live results', (
    tester,
  ) async {
    final replay = {
      'source': 'replay',
      'periods': 1,
      'mean_absolute_error_vnd': 90000,
      'within_range_count': 1,
      'recent': [
        {
          'as_of_date': '2026-12-23',
          'predicted_total_vnd': 500000,
          'actual_total_vnd': 590000,
          'within_range': true,
        },
      ],
    };
    await open(
      tester,
      forecast(
        total: 620000,
        personal: {
          'replay_accuracy': replay,
          'budget': {
            'status': 'over',
            'period_budget_vnd': 400000,
            'daily_limit_vnd': 57143,
          },
        },
      ),
    );
    expect(
      find.textContaining('chưa phải kết quả dự báo thật'),
      findsOneWidget,
    );
    expect(find.textContaining('24/12 – 30/12'), findsOneWidget);
    expect(find.text('Dự kiến vượt ngân sách'), findsOneWidget);
    expect(find.textContaining('57.000 ₫ mỗi ngày'), findsOneWidget);
  });
}
