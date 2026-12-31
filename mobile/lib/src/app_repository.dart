import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:csv/csv.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'demo_repository.dart';
import 'finance.dart';

class RequestFailure implements Exception {
  const RequestFailure(this.message, {this.status, this.code, this.retryAfter});
  final String message;
  final int? status;
  final String? code;
  final int? retryAfter;

  @override
  String toString() => message;
}

const budgetFields = [
  'target_vnd',
  'current_savings_vnd',
  'monthly_income_vnd',
  'essential_expense_vnd',
  'discretionary_expense_vnd',
];

String apiDay(DateTime day) => utcDay(day).toIso8601String().split('T').first;

abstract interface class AppRepository {
  bool get sample;
  DateTime? get forecastOrigin;
  Map<String, String> get categories;

  Future<void> signIn(DemoAccount account, String password);
  Future<void> signOut();
  Future<List<Entry>> entries();
  String newEntryId();
  Future<void> writeEntry(Entry entry, {required bool editing});
  Future<void> deleteEntry(String id);
  Future<LedgerSummary?> stats(Period period);
  Future<ForecastSample?> forecast(ForecastMode mode);
  Future<AlertBatch?> alerts(AlertMode mode);
  Future<void> reviewAlert(String id, bool value, AlertBatch batch);
  bool? feedback(String id, String version);
  Future<Uint8List?> exportFeedback();
  Future<List<int>?> budget();
  Future<List<int>> saveBudget(List<int> amounts);
  void dispose();
}

class FixtureRepository implements AppRepository {
  FixtureRepository(this.data);

  final DemoRepository data;
  late DemoAccount _account;
  @override
  bool get sample => true;
  @override
  DateTime? get forecastOrigin => null;
  @override
  Map<String, String> get categories => const {};

  @override
  Future<void> signIn(DemoAccount account, String password) async {
    if (password != 'demo')
      throw const RequestFailure('Mật khẩu demo là demo.');
    _account = account;
  }

  @override
  Future<void> signOut() async {}
  @override
  Future<List<Entry>> entries() async => data.entries(_account);
  @override
  String newEntryId() => data.newEntryId(_account);
  @override
  Future<void> writeEntry(Entry entry, {required bool editing}) async =>
      data.save(_account, entry);
  @override
  Future<void> deleteEntry(String id) async => data.remove(_account, id);
  @override
  Future<LedgerSummary?> stats(Period period) async => null;
  @override
  Future<ForecastSample?> forecast(ForecastMode mode) async =>
      data.forecast(_account, mode);
  @override
  Future<AlertBatch?> alerts(AlertMode mode) async {
    final source = data.alerts;
    return source?.withItems(
      mode == AlertMode.flagged ||
              (mode == AlertMode.account && _account == DemoAccount.u001)
          ? source.items
          : const [],
      unavailable: mode == AlertMode.unavailable,
    );
  }

  @override
  Future<void> reviewAlert(String id, bool value, AlertBatch batch) async =>
      data.saveFeedback(_account, id, value);
  @override
  bool? feedback(String id, String version) => data.feedback(_account, id);
  @override
  Future<Uint8List?> exportFeedback() async => null;
  @override
  Future<List<int>?> budget() async => null;
  @override
  Future<List<int>> saveBudget(List<int> amounts) async => amounts;
  @override
  void dispose() {}
}

class ApiRepository implements AppRepository {
  ApiRepository({required this.onExpired, http.Client? client, Uri? base})
    : _client = client ?? http.Client(),
      _base = base ?? _apiBase();

  final VoidCallback onExpired;
  final http.Client _client;
  final Uri _base;
  String? _token;
  String? _csrf;
  bool _cookieSession = false;
  int _generation = 0;
  Map<String, dynamic> authConfig = const {};
  Map<String, dynamic> profile = const {};
  Map<String, dynamic> onboarding = const {};
  Uri get googleLoginUrl => _uri('/auth/google/start');
  bool get signedIn => userId != null;
  String get displayName =>
      (profile['display_name'] as String?)?.isNotEmpty == true
      ? profile['display_name'] as String
      : userId ?? '';

  Future<void> initialize() async {
    authConfig = _json(
      await _request('GET', '/auth/config', authenticated: false),
    );
    if (kIsWeb) await restoreSession();
  }

  Future<bool> restoreSession() async {
    try {
      final data = _json(
        await _request('GET', '/auth/session', authenticated: false),
      );
      _cookieSession = true;
      _csrf = data['csrf_token'] as String?;
      profile = (data['profile'] as Map<String, dynamic>?) ?? {};
      await _acceptUser(data['user'] as Map<String, dynamic>);
      return true;
    } on RequestFailure catch (e) {
      if (e.status != 401) rethrow;
      _clear();
      return false;
    }
  }

  Future<void> refreshOnboarding() async {
    if (!isDemo) onboarding = await bankingRequest('GET', '/onboarding');
  }

  Future<Uri> linkGoogle(String password) async {
    final data = _json(
      await _request('POST', '/auth/google/link', body: {'password': password}),
    );
    return Uri.parse(data['authorization_url'] as String);
  }

  Future<void> _acceptUser(Map<String, dynamic> user) async {
    userId = user['user_id'] as String;
    final demo = user['demo_context'] as Map<String, dynamic>?;
    isDemo = demo != null;
    // Only demo data has a fixed origin; the server uses today for everyone else.
    _forecastOrigin = demo == null
        ? null
        : parseDay(demo['forecast_as_of_date'] as String);
    final result = _json(await _request('GET', '/categories'));
    _categories = Map.unmodifiable({
      for (final row in (result['items'] as List).cast<Map<String, dynamic>>())
        row['code'] as String: row['label'] as String,
    });
    await refreshOnboarding();
  }

  DateTime? _forecastOrigin;
  Map<String, String> _categories = const {};
  String? userId;
  bool isDemo = true;
  final _responses = <(String, String), bool>{};
  static final _random = Random.secure();
  static const _timeout = Duration(seconds: 20);

  static Uri _apiBase() {
    const configured = String.fromEnvironment('SOMAY_API_URL');
    if (configured.isNotEmpty) return Uri.parse(configured);
    if (kIsWeb) return Uri.parse(Uri.base.origin);
    return Uri.parse(
      defaultTargetPlatform == TargetPlatform.android
          ? 'http://10.0.2.2:8000'
          : 'http://127.0.0.1:8000',
    );
  }

  @override
  bool get sample => false;
  @override
  DateTime? get forecastOrigin => _forecastOrigin;
  @override
  Map<String, String> get categories => _categories;

  Uri _uri(String path, [Map<String, dynamic>? query]) =>
      _base.resolve(path).replace(queryParameters: query);

  Future<http.Response> _send(
    http.BaseRequest request, {
    bool authenticated = true,
    bool notifyExpired = true,
  }) async {
    final generation = _generation;
    final token = authenticated ? _token : null;
    if (authenticated && token == null && !_cookieSession)
      throw const RequestFailure('Phiên đã kết thúc.', status: 401);
    if (token != null) request.headers['Authorization'] = 'Bearer $token';
    if (authenticated && _cookieSession && _csrf != null)
      request.headers['X-CSRF-Token'] = _csrf!;
    final http.Response response;
    try {
      response = await _client
          .send(request)
          .then(http.Response.fromStream)
          .timeout(_timeout);
    } on TimeoutException {
      throw const RequestFailure(
        'Máy chủ phản hồi quá lâu. Kiểm tra lại trước khi thử lại.',
      );
    } on http.ClientException {
      throw const RequestFailure(
        'Không kết nối được máy chủ. Kiểm tra kết nối rồi thử lại.',
      );
    }
    if (authenticated && (_token != token || generation != _generation)) {
      throw const RequestFailure('Phiên đã thay đổi.', status: 401);
    }
    final status = response.statusCode;
    if (status >= 200 && status < 300) return response;
    if (status == 401 && authenticated && notifyExpired) {
      _clear();
      onExpired();
    }
    Map<String, dynamic>? error;
    try {
      error = _json(response)['error'] as Map<String, dynamic>?;
    } on FormatException {
      // A proxy can return a non-JSON error response.
    }
    throw RequestFailure(
      error?['message'] as String? ?? 'Máy chủ trả lỗi HTTP $status.',
      status: status,
      code: error?['code'] as String?,
      retryAfter: int.tryParse(
        response.headers.entries
                .where((entry) => entry.key.toLowerCase() == 'retry-after')
                .map((entry) => entry.value)
                .firstOrNull ??
            '',
      ),
    );
  }

  static Map<String, dynamic> _json(http.Response response) =>
      jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;

  Future<http.Response> _request(
    String method,
    String path, {
    Map<String, dynamic>? query,
    Map<String, Object?>? body,
    bool authenticated = true,
    bool notifyExpired = true,
  }) {
    final request = http.Request(method, _uri(path, query));
    if (body != null) {
      request.headers['Content-Type'] = 'application/json; charset=utf-8';
      request.bodyBytes = utf8.encode(jsonEncode(body));
    }
    return _send(
      request,
      authenticated: authenticated,
      notifyExpired: notifyExpired,
    );
  }

  void _clear() {
    _generation++;
    _cookieSession = false;
    _csrf = null;
    profile = const {};
    onboarding = const {};
    _token = null;
    userId = null;
    isDemo = true;
    _forecastOrigin = null;
    _categories = const {};
    _responses.clear();
  }

  @override
  Future<void> signIn(DemoAccount account, String password) =>
      signInPersonal('user_${account.id.substring(1)}', password);

  Future<void> signInPersonal(String id, String password) async {
    _clear();
    final response = await _request(
      'POST',
      kIsWeb ? '/auth/web/login' : '/auth/login',
      authenticated: false,
      body: {'user_id': id, 'password': password},
    );
    final data = _json(response);
    if (kIsWeb) {
      await restoreSession();
    } else {
      _token = data['access_token'] as String;
      try {
        await _acceptUser(data['user'] as Map<String, dynamic>);
      } on Exception {
        await signOut();
        rethrow;
      }
    }
  }

  @override
  Future<void> signOut() async {
    try {
      if (_token != null || _cookieSession)
        await _request('POST', '/auth/logout', notifyExpired: false);
    } finally {
      _clear();
    }
  }

  @override
  Future<List<Entry>> entries() async {
    for (var attempt = 0; attempt < 3; attempt++) {
      final result = <Entry>[];
      String? cursor;
      String? revision;
      try {
        do {
          final page = _json(
            await _request(
              'GET',
              '/transactions',
              query: {
                'limit': '100',
                if (cursor != null) 'cursor': cursor,
                if (revision != null) 'revision': revision,
              },
            ),
          );
          revision = page['revision'] as String?;
          result.addAll(
            (page['items'] as List).cast<Map<String, dynamic>>().map(_entry),
          );
          cursor = page['next_cursor'] as String?;
        } while (cursor != null);
        return result;
      } on RequestFailure catch (error) {
        if (error.status != 409 || attempt == 2) rethrow;
      }
    }
    throw const RequestFailure('Danh sách đang thay đổi. Hãy tải lại.');
  }

  Future<Map<String, dynamic>> ledgerPage(Map<String, dynamic> query) async =>
      _json(await _request('GET', '/transactions', query: query));

  Entry decodeEntry(Map<String, dynamic> row) => _entry(row);

  Future<void> classifyEntry(
    String id,
    String category,
    String? customId, {
    String? fingerprint,
  }) async {
    await _request(
      'PATCH',
      '/transactions/${Uri.encodeComponent(id)}',
      body: {
        'category': category,
        if (fingerprint != null) 'classification_fingerprint': fingerprint,
        'custom_category_id': customId,
        'is_internal_transfer': category == 'transfer',
      },
    );
  }

  Entry _entry(Map<String, dynamic> row) {
    final code = row['category'] as String;
    final time = row['timestamp'] as String;
    final day = utcDay(
      DateTime.parse(time).toUtc().add(const Duration(hours: 7)),
    );
    final incoming = row['type'] == 'income';
    return Entry(
      id: row['transaction_id'] as String,
      day: day,
      kind: row['is_internal_transfer'] == true
          ? EntryKind.transfer
          : incoming
          ? EntryKind.income
          : EntryKind.expense,
      amount: decodeTransactionAmount(row['amount_vnd']),
      category: categories[code] ?? code,
      note: row['note'] as String? ?? '',
      timestamp: time,
      categoryCode: code,
      incomingTransfer: incoming,
      source: row['source'] as String? ?? 'legacy',
      walletId: row['wallet_id'] as String?,
      providerContent: row['provider_content'] as String?,
      needsReview: row['needs_review'] == true,
      transferId: row['transfer_id'] as String?,
      customCategoryId: row['custom_category_id'] as String?,
      customCategoryName: row['custom_category_name'] as String?,
      customCategoryIcon: row['custom_category_icon'] as String?,
      customCategoryColor: row['custom_category_color'] as String?,
      classificationSource: row['classification_source'] as String? ?? 'manual',
    );
  }

  @override
  String newEntryId() =>
      'fl-${DateTime.now().microsecondsSinceEpoch}-${_random.nextInt(1 << 30)}';

  @override
  Future<void> writeEntry(Entry entry, {required bool editing}) async {
    final timestamp = entry.timestamp;
    if (timestamp == null || parseTransactionTimestamp(timestamp) == null) {
      throw const RequestFailure('Nhập đầy đủ ngày, giờ và múi giờ giao dịch.');
    }
    final transfer = entry.kind == EntryKind.transfer;
    final body = <String, Object?>{
      if (!editing) 'transaction_id': entry.id,
      if (!entry.bank) 'timestamp': timestamp,
      if (!entry.bank)
        'type': transfer
            ? (entry.incomingTransfer ? 'income' : 'expense')
            : entry.kind.name,
      if (!entry.bank) 'amount_vnd': entry.amount,
      if (entry.transferId == null) 'category': entry.categoryCode,
      if (entry.transferId == null)
        'custom_category_id': entry.customCategoryId,
      if (entry.transferId == null) 'is_internal_transfer': transfer,
      'note': entry.note.isEmpty ? null : entry.note,
    };
    if (editing && entry.transferId == null) {
      final current = _json(
        await _request('GET', '/transactions/${Uri.encodeComponent(entry.id)}'),
      );
      if (current['category'] == entry.categoryCode &&
          current['custom_category_id'] == entry.customCategoryId &&
          current['is_internal_transfer'] == transfer) {
        body.remove('category');
        body.remove('custom_category_id');
        body.remove('is_internal_transfer');
      }
    }
    if (!editing && entry.classificationMode == 'auto') {
      body.remove('category');
      body.remove('custom_category_id');
      body['classification_mode'] = 'auto';
    }
    await _request(
      editing ? 'PATCH' : 'POST',
      editing
          ? '/transactions/${Uri.encodeComponent(entry.id)}'
          : '/transactions',
      body: body,
    );
  }

  @override
  Future<void> deleteEntry(String id) async {
    await _request('DELETE', '/transactions/${Uri.encodeComponent(id)}');
  }

  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async {
    final response = await _request(method, path, body: body);
    return response.statusCode == 204 ? <String, dynamic>{} : _json(response);
  }

  @override
  Future<LedgerSummary> stats(Period period) async {
    final data = _json(
      await _request(
        'GET',
        '/stats',
        query: {
          'start_date': apiDay(period.start),
          'end_date': apiDay(period.end),
        },
      ),
    );
    final totals = data['totals'] as Map<String, dynamic>;
    return LedgerSummary.fromTotals(
      income: BigInt.from(totals['income_vnd'] as int),
      expenses: BigInt.from(totals['expense_vnd'] as int),
      categories: {
        for (final row in (data['categories'] as List).cast<Map>())
          categories[row['category']] ?? row['category'] as String: BigInt.from(
            row['expense_vnd'] as int,
          ),
      },
    );
  }

  @override
  Future<ForecastSample> forecast(ForecastMode mode) async {
    final origin = _forecastOrigin;
    return ForecastSample.fromJson(
      _json(
        await _request(
          'GET',
          '/forecast',
          query: origin == null ? null : {'as_of_date': apiDay(origin)},
        ),
      ),
    );
  }

  Future<void> rateForecast(
    ForecastSample forecast,
    String rating,
    String? reason,
  ) => bankingRequest(
    'PUT',
    '/forecast/feedback',
    body: {
      'as_of_date': apiDay(forecast.asOf),
      'model_version': forecast.version,
      'rating': rating,
      'reason': reason,
    },
  );

  Future<void> confirmHistory(DateTime start, DateTime end) => bankingRequest(
    'PUT',
    '/tracking-window',
    body: {
      'start_date': apiDay(start),
      'end_date': apiDay(end),
      'confirmed': true,
    },
  );

  @override
  Future<AlertBatch> alerts(AlertMode mode) async {
    final result = AlertBatch(_json(await _request('GET', '/anomalies')));
    await exportFeedback();
    return result;
  }

  @override
  Future<void> reviewAlert(String id, bool value, AlertBatch batch) async {
    final response = await _request(
      'GET',
      '/anomalies',
      query: {'transaction_id': id},
    );
    final detail = AlertBatch(_json(response));
    final item = detail.items.firstOrNull;
    final displayed = batch.items.where((item) => item.id == id).firstOrNull;
    final fingerprint = response.headers['transaction-fingerprint'];
    if (detail.version != batch.version ||
        item == null ||
        displayed == null ||
        fingerprint == null ||
        !item.matches(displayed)) {
      throw const RequestFailure(
        'Cảnh báo đã thay đổi. Tải lại và xác nhận lần nữa.',
        status: 409,
      );
    }
    await _request(
      'POST',
      '/anomalies/${Uri.encodeComponent(id)}/feedback',
      body: {
        'transaction_fingerprint': fingerprint,
        'model_version': detail.version,
        'is_confirmed_anomaly': value,
      },
    );
    _responses[(id, detail.version)] = value;
  }

  @override
  bool? feedback(String id, String version) => _responses[(id, version)];

  @override
  Future<Uint8List> exportFeedback() async {
    final response = await _request('GET', '/feedback/export');
    final rows = const CsvToListConverter(shouldParseNumbers: false).convert(
      utf8.decode(response.bodyBytes).replaceAll('\r\n', '\n'),
      eol: '\n',
    );
    _responses.clear();
    for (final row in rows.skip(1).where((row) => row.length == 5)) {
      _responses[(row[0].toString(), row[3].toString())] =
          row[2].toString().toLowerCase() == 'true';
    }
    return response.bodyBytes;
  }

  @override
  Future<List<int>?> budget() async =>
      _budget(_json(await _request('GET', '/budget')));

  @override
  Future<List<int>> saveBudget(List<int> amounts) async => _budget(
    _json(
      await _request(
        'PUT',
        '/budget',
        body: {
          for (var i = 0; i < budgetFields.length; i++)
            budgetFields[i]: amounts[i],
        },
      ),
    ),
  )!;

  static List<int>? _budget(Map<String, dynamic> data) {
    final budget = data['budget'] as Map<String, dynamic>?;
    return budget == null
        ? null
        : [for (final key in budgetFields) budget[key] as int];
  }

  @override
  void dispose() {
    _clear();
    _client.close();
  }
}
