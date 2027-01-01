import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/demo_repository.dart';
import 'package:so_may/src/finance.dart';

http.Response loginResponse() => http.Response(
  jsonEncode({
    'access_token': 'test-session',
    'user': {'user_id': 'qa_a', 'demo_context': null, 'tracking_window': null},
  }),
  200,
);

void main() {
  test(
    'failed transaction write is sent once and never reports success',
    () async {
      final writes = <http.Request>[];
      var expired = false;
      final client = MockClient((request) async {
        if (request.url.path == '/auth/login') return loginResponse();
        if (request.url.path == '/categories') {
          return http.Response('{"items":[]}', 200);
        }
        if (request.url.path == '/onboarding') return http.Response('{}', 200);
        writes.add(request);
        throw http.ClientException(
          'Connection lost after request',
          request.url,
        );
      });
      final repository = ApiRepository(
        base: Uri.parse('http://local'),
        client: client,
        onExpired: () => expired = true,
      );
      addTearDown(repository.dispose);
      await repository.signInPersonal('qa_a', 'test-password');

      await expectLater(
        repository.writeEntry(
          Entry(
            id: 'manual-001',
            day: DateTime.utc(2026, 12, 15),
            kind: EntryKind.expense,
            amount: 50000,
            category: 'Ăn uống',
            categoryCode: 'food',
            timestamp: '2026-12-15T10:00:00+07:00',
          ),
          editing: false,
        ),
        throwsA(isA<RequestFailure>()),
      );
      expect(writes, hasLength(1));
      expect(writes.single.method, 'POST');
      expect(writes.single.url.path, '/transactions');
      expect(jsonDecode(writes.single.body)['transaction_id'], 'manual-001');
      expect(expired, isFalse);
    },
  );

  test('401 clears session and requires login before another request', () async {
    var expired = 0;
    var protectedRequests = 0;
    final client = MockClient((request) async {
      if (request.url.path == '/auth/login') return loginResponse();
      if (request.url.path == '/categories') {
        return http.Response('{"items":[]}', 200);
      }
      if (request.url.path == '/onboarding') return http.Response('{}', 200);
      protectedRequests++;
      expect(request.headers['Authorization'], 'Bearer test-session');
      return http.Response(
        '{"error":{"code":"UNAUTHENTICATED","message":"Expired","details":[]}}',
        401,
      );
    });
    final repository = ApiRepository(
      base: Uri.parse('http://local'),
      client: client,
      onExpired: () => expired++,
    );
    addTearDown(repository.dispose);
    await repository.signInPersonal('qa_a', 'test-password');

    await expectLater(repository.entries(), throwsA(isA<RequestFailure>()));
    expect(expired, 1);
    expect(repository.userId, isNull);
    expect(repository.categories, isEmpty);
    await expectLater(repository.entries(), throwsA(isA<RequestFailure>()));
    expect(protectedRequests, 1);
    expect(expired, 1);
  });

  test('demo login maps UI account to the canonical API user', () async {
    final client = MockClient((request) async {
      if (request.url.path == '/auth/login') {
        expect(jsonDecode(request.body), {
          'user_id': 'user_002',
          'password': 'demo',
        });
        return http.Response(
          jsonEncode({
            'access_token': 'demo-session',
            'user': {
              'user_id': 'user_002',
              'demo_context': {'forecast_as_of_date': '2026-08-21'},
              'tracking_window': null,
            },
          }),
          200,
        );
      }
      expect(request.url.path, '/categories');
      return http.Response('{"items":[]}', 200);
    });
    final repository = ApiRepository(
      base: Uri.parse('http://local'),
      client: client,
      onExpired: () {},
    );
    addTearDown(repository.dispose);
    await repository.signIn(DemoAccount.u002, 'demo');
    expect(repository.userId, 'user_002');
    expect(repository.isDemo, isTrue);
  });

  test('hasNewer only reports a ledger that moved on', () async {
    var revision = 'r1';
    final client = MockClient((request) async {
      if (request.url.path == '/auth/login') return loginResponse();
      if (request.url.path == '/transactions') {
        return http.Response(
          jsonEncode({'items': [], 'next_cursor': null, 'revision': revision}),
          200,
        );
      }
      return http.Response('{"items":[]}', 200);
    });
    final repository = ApiRepository(
      base: Uri.parse('http://local'),
      client: client,
      onExpired: () {},
    );
    addTearDown(repository.dispose);
    await repository.signInPersonal('qa_a', 'test-password');
    final entries = await repository.entries();
    expect(await repository.hasNewer(entries), isFalse);
    revision = 'r2';
    expect(await repository.hasNewer(entries), isTrue);
  });
}
