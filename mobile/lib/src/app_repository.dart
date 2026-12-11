import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:csv/csv.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'demo_repository.dart';
import 'finance.dart';

class RequestFailure implements Exception {
  const RequestFailure(this.message, {this.status});
  final String message;
  final int? status;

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
  Future<CsvResult> importFile(String name, Uint8List bytes);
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
  Future<CsvResult> importFile(String name, Uint8List bytes) async =>
      data.importCsv(_account, utf8.decode(bytes));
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
  DateTime? _forecastOrigin;
  Map<String, String> _categories = const {};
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

  Uri _uri(String path, [Map<String, String>? query]) =>
      _base.resolve(path).replace(queryParameters: query);

  Future<http.Response> _send(
    http.BaseRequest request, {
    bool authenticated = true,
    bool csvErrors = false,
    bool notifyExpired = true,
  }) async {
    final token = authenticated ? _token : null;
    if (authenticated && token == null)
      throw const RequestFailure('Phiên đã kết thúc.', status: 401);
    if (token != null) request.headers['Authorization'] = 'Bearer $token';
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
    if (authenticated && _token != token) {
      throw const RequestFailure('Phiên đã thay đổi.', status: 401);
    }
    final status = response.statusCode;
    if (status >= 200 && status < 300) return response;
    if (csvErrors && (status == 409 || status == 422)) {
      final result = _json(response);
      if (result.containsKey('accepted')) return response;
    }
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
    );
  }

  static Map<String, dynamic> _json(http.Response response) =>
      jsonDecode(utf8.decode(response.bodyBytes)) as Map<String, dynamic>;

  Future<http.Response> _request(
    String method,
    String path, {
    Map<String, String>? query,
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
    _token = null;
    _forecastOrigin = null;
    _categories = const {};
    _responses.clear();
  }

  @override
  Future<void> signIn(DemoAccount account, String password) async {
    final response = await _request(
      'POST',
      '/auth/login',
      authenticated: false,
      body: {
        'user_id': 'user_${account.id.substring(1)}',
        'password': password,
      },
    );
    final data = _json(response);
    final user = data['user'] as Map<String, dynamic>;
    final demo = user['demo_context'] as Map<String, dynamic>?;
    _token = data['access_token'] as String;
    _forecastOrigin = demo == null
        ? null
        : parseDay(demo['forecast_as_of_date'] as String);
    try {
      final result = _json(await _request('GET', '/categories'));
      _categories = Map.unmodifiable({
        for (final row
            in (result['items'] as List).cast<Map<String, dynamic>>())
          row['code'] as String: row['label'] as String,
      });
    } on Exception {
      try {
        await signOut();
      } on RequestFailure {
        // signOut clears local state even if the backend is unavailable.
      }
      rethrow;
    }
  }

  @override
  Future<void> signOut() async {
    try {
      if (_token != null)
        await _request('POST', '/auth/logout', notifyExpired: false);
    } finally {
      _clear();
    }
  }

  @override
  Future<List<Entry>> entries() async {
    final entries = <Entry>[];
    final seen = <String>{};
    for (var offset = 0; ; offset += 100) {
      final page = _json(
        await _request(
          'GET',
          '/transactions',
          query: {'limit': '100', 'offset': '$offset'},
        ),
      );
      final items = (page['items'] as List).cast<Map<String, dynamic>>();
      for (final row in items) {
        if (!seen.add(row['transaction_id'] as String)) {
          throw const RequestFailure(
            'Danh sách giao dịch không nhất quán. Hãy tải lại.',
          );
        }
      }
      entries.addAll(items.map(_entry));
      if (offset + items.length >= (page['total'] as int) || items.isEmpty) {
        break;
      }
    }
    return entries;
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
      'timestamp': timestamp,
      'type': transfer
          ? (entry.incomingTransfer ? 'income' : 'expense')
          : entry.kind.name,
      'amount_vnd': entry.amount,
      'category': entry.categoryCode,
      'is_internal_transfer': transfer,
      'note': entry.note.isEmpty ? null : entry.note,
    };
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

  @override
  Future<CsvResult> importFile(String name, Uint8List bytes) async {
    final request = http.MultipartRequest('POST', _uri('/transactions/import'))
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: name));
    final data = _json(await _send(request, csvErrors: true));
    String describe(Map row) =>
        'Dòng ${row['line']} · ${row['field']} — ${row['message']}';
    return CsvResult(
      count: data['accepted'] as int,
      errors: (data['errors'] as List).cast<Map>().map(describe).toList(),
      warnings: (data['warnings'] as List).cast<Map>().map(describe).toList(),
    );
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
