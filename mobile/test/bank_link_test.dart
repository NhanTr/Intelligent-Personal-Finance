import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/bank_link_flow.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/banking_screen.dart';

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

class WalletRepository extends ApiRepository {
  WalletRepository({bool demo = false, this.connection})
    : super(onExpired: () {}) {
    isDemo = demo;
    authConfig = {'mode': demo ? 'demo' : 'personal', 'google_enabled': true};
  }

  final Map<String, dynamic>? connection;
  final calls = <String>[];

  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, dynamic>? body,
  }) async {
    calls.add('$method $path');
    return switch (path) {
      '/balances' => {'items': <Map<String, dynamic>>[], 'complete': false},
      '/integrations/sepay' => {'connection': connection},
      '/onboarding' => {'tracking_mode': 'bank', 'complete': false},
      '/transfers/suggestions' => {'items': <Map<String, dynamic>>[]},
      _ => throw StateError(path),
    };
  }
}

void main() {
  Future<void> wallet(
    WidgetTester tester,
    WalletRepository repo, {
    bool settings = false,
  }) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 1800);
    addTearDown(tester.view.reset);
    addTearDown(repo.dispose);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: BankingScreen(
            repository: repo,
            onChange: () {},
            settingsOnly: settings,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('Ví mẫu chỉ cho phép thao tác phù hợp với dữ liệu demo', (
    tester,
  ) async {
    final repo = WalletRepository(demo: true);
    await wallet(tester, repo);
    expect(find.text('Tạo ví tiền mặt'), findsOneWidget);
    expect(find.text('Liên kết ngân hàng'), findsNothing);
    expect(find.text('Quản lý nâng cao'), findsNothing);
    expect(repo.calls, isNot(contains('GET /integrations/sepay')));
  });

  testWidgets(
    'Cài đặt không mở Google trên ứng dụng native hoặc tải dữ liệu ví',
    (tester) async {
      final repo = WalletRepository();
      await wallet(tester, repo, settings: true);
      expect(find.text('Hệ thống đã học gì?'), findsOneWidget);
      expect(find.textContaining('Liên kết Google'), findsNothing);
      expect(repo.supportsGoogle, isFalse);
      expect(repo.calls, isEmpty);
    },
  );

  for (final status in [
    'disconnected',
    'setup_required',
    'queued',
    'running',
    'succeeded',
    'error',
  ]) {
    testWidgets('Ví chỉ cho đồng bộ và tạo khóa khi phù hợp · $status', (
      tester,
    ) async {
      final active = status != 'disconnected';
      final ready = active && status != 'setup_required';
      final repo = WalletRepository(
        connection: {
          'status': active ? 'active' : 'disconnected',
          'setup_status': ready ? 'ready' : 'opening_balance',
          'sync_status': status,
          'last_error': status == 'error' ? 'Cần thử lại' : null,
          'accounts': [
            <String, dynamic>{
              'selected': true,
              'name': 'Mẫu',
              'bank_code': 'MB',
              'account_number': '111',
              'last_success_at': '2026-12-01T12:00:00+07:00',
              'needs_opening_balance': !ready,
            },
          ],
        },
      );
      await wallet(tester, repo);
      await tester.tap(find.text('Quản lý nâng cao'));
      await tester.pumpAndSettle();
      expect(find.text('Đồng bộ ngay'), findsNothing);
      expect(find.text('Kiểm tra và lưu kết nối'), findsNothing);
      expect(find.text('Mở Danh mục & quy tắc'), findsNothing);
      expect(find.text('Xác nhận khoảng lịch sử đầy đủ'), findsOneWidget);
      expect(
        find.text('Webhook SePay'),
        active ? findsOneWidget : findsNothing,
      );
      expect(find.text('Ngắt kết nối'), active ? findsOneWidget : findsNothing);
      expect(
        find.text('Kiểm tra giao dịch mới'),
        status == 'succeeded' || status == 'error'
            ? findsOneWidget
            : findsNothing,
      );
      expect(
        find.text('Đã kiểm tra giao dịch từ SePay'),
        status == 'succeeded' ? findsOneWidget : findsNothing,
      );
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets(
    'Mở quản lý kết nối dùng lại hướng dẫn và không ghi đè thiết lập',
    (tester) async {
      final repo = WalletRepository(
        connection: {
          'status': 'active',
          'setup_status': 'select_accounts',
          'sync_status': 'setup_required',
          'accounts': <Map<String, dynamic>>[],
        },
      );
      await wallet(tester, repo);
      await tester.tap(find.text('Quản lý kết nối'));
      await tester.pumpAndSettle();
      expect(find.byType(BankLinkFlow), findsOneWidget);
      expect(find.text('Làm mới danh sách'), findsOneWidget);
      expect(repo.calls.where((c) => !c.startsWith('GET')), isEmpty);
    },
  );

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
            data: MediaQuery.of(context)
                .copyWith(textScaler: const TextScaler.linear(2)),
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
