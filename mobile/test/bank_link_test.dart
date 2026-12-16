import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/bank_link_flow.dart';
import 'package:so_may/src/design.dart';

class EmptyBankRepository extends ApiRepository {
  EmptyBankRepository() : super(onExpired: () {});
  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, dynamic>? body,
  }) async => path == '/balances'
      ? {'items': <Map<String, dynamic>>[]}
      : {'connection': null};
}

void main() {
  for (final width in [390.0, 768.0, 1360.0, 1920.0]) {
    testWidgets('Bank wizard fits $width at 200% text', (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 1000);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final repo = EmptyBankRepository();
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
            body: BankLinkFlow(
              repository: repo,
              onComplete: () {},
              onClose: () {},
              onChange: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      final next = find.widgetWithText(
        FilledButton,
        'Tôi đã liên kết trên SePay',
      );
      await tester.ensureVisible(next);
      await tester.tap(next);
      await tester.pumpAndSettle();
      expect(find.text('Mã kết nối SePay — API token'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
      repo.dispose();
    });
  }
  test('VND accepts whole amounts with Vietnamese grouping only', () {
    expect(parseBankAmount('1.000.000'), 1000000);
    expect(parseBankAmount('1000000'), 1000000);
    expect(parseBankAmount('0'), 0);
    for (final invalid in [
      '',
      '1.5',
      '1,5',
      '-5',
      '1.00.000',
      '9007199254740992',
    ]) {
      expect(parseBankAmount(invalid), isNull, reason: invalid);
    }
  });
  test('Connection validity and queued work never imply sync completion', () {
    final connection = <String, dynamic>{
      'status': 'active',
      'sync_status': 'succeeded',
      'accounts': [
        <String, dynamic>{
          'selected': true,
          'needs_opening_balance': false,
          'last_success_at': '2026-12-16T12:00:00+07:00',
          'sync_error': null,
        },
      ],
    };
    expect(bankSetupComplete(connection), isTrue);
    for (final state in [
      'queued',
      'running',
      'error',
      'setup_required',
      'idle',
    ]) {
      expect(bankSetupComplete({...connection, 'sync_status': state}), isFalse);
    }
    expect(
      bankSetupComplete({...connection, 'status': 'disconnected'}),
      isFalse,
    );
    expect(bankSetupComplete({...connection, 'accounts': []}), isFalse);
    (connection['accounts'] as List).first['last_success_at'] = null;
    expect(bankSetupComplete(connection), isFalse);
  });
  test('Repository preserves provider error code and retry timing', () async {
    final repo = ApiRepository(
      onExpired: () {},
      base: Uri.parse('http://localhost'),
      client: MockClient(
        (request) async => http.Response(
          jsonEncode({
            'error': {'code': 'SEPAY_RATE_LIMITED', 'message': 'Thử lại sau'},
          }),
          503,
          headers: {
            'Retry-After': '42',
            'content-type': 'application/json; charset=utf-8',
          },
        ),
      ),
    );
    await expectLater(
      repo.initialize(),
      throwsA(
        isA<RequestFailure>()
            .having((e) => e.code, 'code', 'SEPAY_RATE_LIMITED')
            .having((e) => e.retryAfter, 'retryAfter', 42),
      ),
    );
    repo.dispose();
  });
}
