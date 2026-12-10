import 'dart:convert';

import 'package:csv/csv.dart';
import 'package:flutter/services.dart';

import 'finance.dart';

enum DemoAccount {
  u001('U001', 'Dữ liệu mẫu đầy đủ'),
  u002('U002', 'Mẫu dự báo thiếu lịch sử'),
  u003('U003', 'Tài khoản trống');

  const DemoAccount(this.id, this.description);

  final String id;
  final String description;
}

enum ForecastMode {
  account('Theo tài khoản'),
  model('Mô hình thành công'),
  baseline('Dự báo cơ sở'),
  insufficient('Chưa đủ dữ liệu');

  const ForecastMode(this.label);
  final String label;
}

enum AlertMode {
  account('Theo tài khoản'),
  flagged('Có cảnh báo'),
  empty('Không có cảnh báo'),
  unavailable('Mô hình chưa sẵn sàng');

  const AlertMode(this.label);
  final String label;
}

class CsvResult {
  const CsvResult({
    this.count = 0,
    this.errors = const [],
    this.ignoredOwner = false,
    this.warnings = const [],
  });

  final int count;
  final List<String> errors;
  final bool ignoredOwner;
  final List<String> warnings;
}

class ForecastSample {
  const ForecastSample({
    required this.status,
    required this.total,
    required this.horizon,
    required this.availableDays,
    required this.minimumDays,
    required this.asOf,
    required this.start,
    required this.end,
    required this.model,
    required this.version,
    required this.explanation,
  });

  factory ForecastSample.fromJson(Map<String, dynamic> data) {
    final predicted = data['predicted_total_vnd'] as num?;
    return ForecastSample(
      status: data['status'] as String,
      total: predicted == null ? null : BigInt.from(predicted.round()),
      horizon: data['horizon_days'] as int,
      availableDays: data['days_available'] as int,
      minimumDays: data['min_days_required'] as int,
      asOf: parseDay(data['as_of_date'] as String)!,
      start: parseDay(data['forecast_start_date'] as String)!,
      end: parseDay(data['forecast_end_date'] as String)!,
      model: data['model_name'] as String,
      version: data['model_version'] as String,
      explanation: data['limitations_note'] as String,
    );
  }

  final String status;
  final BigInt? total;
  final int horizon;
  final int availableDays;
  final int minimumDays;
  final DateTime asOf;
  final DateTime start;
  final DateTime end;
  final String model;
  final String version;
  final String explanation;

  bool get baseline => status == 'fallback_baseline';
  bool get insufficient => status == 'insufficient_data';
}

const _categoryLabels = {
  'food': 'Ăn uống',
  'transport': 'Di chuyển',
  'housing': 'Nhà ở',
  'utilities': 'Điện nước',
  'shopping': 'Mua sắm',
  'entertainment': 'Giải trí',
  'health': 'Sức khỏe',
  'education': 'Giáo dục',
  'salary': 'Lương',
  'bonus': 'Thưởng',
  'transfer': 'Chuyển nội bộ',
  'other': 'Khác',
};
final _quotedCategory = RegExp(r"""(['"])([a-z_]+)\1""");
final _zonedTimestamp = RegExp(
  r'^(\d{4}-\d{2}-\d{2})[T ](?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d'
  r'(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$',
);

String _localizeAlertReason(String reason) => reason.replaceAllMapped(
  _quotedCategory,
  (match) => _categoryLabels[match[2]] ?? match[0]!,
);

String _alertTimeLabel(Object? timestamp) {
  final match = timestamp is String
      ? _zonedTimestamp.firstMatch(timestamp)
      : null;
  final instant = match == null || parseDay(match[1]!) == null
      ? null
      : DateTime.tryParse(match[0]!);
  if (instant == null) return 'Không rõ thời điểm';

  final local = instant.toUtc().add(const Duration(hours: 7));
  final hour = local.hour.toString().padLeft(2, '0');
  final minute = local.minute.toString().padLeft(2, '0');
  return '${dateLabel(local)} · $hour:$minute (UTC+7)';
}

class AlertSample {
  AlertSample(Map<String, dynamic> data)
    : id = data['transaction_id'] as String,
      timestamp = data['timestamp'] as String,
      categoryCode = data['category'] as String,
      timeLabel = _alertTimeLabel(data['timestamp']),
      amount = decodeTransactionAmount(data['amount_vnd']),
      category = _categoryLabels[data['category']] ?? 'Chưa phân loại',
      score = (data['anomaly_score'] as num).toDouble(),
      threshold = (data['threshold'] as num).toDouble(),
      reasons = (data['reasons'] as List)
          .cast<String>()
          .map(_localizeAlertReason)
          .toList(growable: false);

  final String id;
  final String timestamp;
  final String categoryCode;
  final String timeLabel;
  final int amount;
  final String category;
  final double score;
  final double threshold;
  final List<String> reasons;

  bool matches(AlertSample other) =>
      id == other.id && timestamp == other.timestamp && categoryCode == other.categoryCode &&
      amount == other.amount && score == other.score && threshold == other.threshold &&
      reasons.join('\n') == other.reasons.join('\n');
}

class AlertBatch {
  AlertBatch(Map<String, dynamic> data)
    : unavailable = data['status'] == 'model_unavailable',
      version = data['model_version'] as String,
      evaluated = data['total_evaluated'] as int,
      disclaimer = data['disclaimer'] as String,
      items = (data['items'] as List<dynamic>)
          .cast<Map<String, dynamic>>()
          .where((item) => item['is_anomaly'] == true)
          .map(AlertSample.new)
          .toList(growable: false);

  final String version;
  final int evaluated;
  final String disclaimer;
  final List<AlertSample> items;
  final bool unavailable;

  AlertBatch._(this.version, this.evaluated, this.disclaimer, this.items, this.unavailable);

  AlertBatch withItems(List<AlertSample> items, {required bool unavailable}) =>
      AlertBatch._(version, evaluated, disclaimer, items, unavailable);
}

class DemoRepository {
  DemoRepository._(this._entries);

  final Map<DemoAccount, Map<String, Entry>> _entries;
  ForecastSample? _forecast;
  ForecastSample? _shortForecast;
  AlertBatch? alerts;
  final Map<(DemoAccount, String, String), bool> _feedback = {};
  int _nextId = 1;

  static Future<DemoRepository> load(AssetBundle bundle) async {
    final accounts = {for (final account in DemoAccount.values) account: <String, Entry>{}};
    final source = (await _read(bundle, 'transactions') as List<dynamic>)
        .cast<Map<String, dynamic>>();
    for (final account in DemoAccount.values) {
      for (final row in source.where((row) => row['user_id'] == account.id)) {
        final entry = Entry.fromJson(row);
        accounts[account]![entry.id] = entry;
      }
    }
    final repository = DemoRepository._(accounts);
    await repository.reloadMl(bundle);
    return repository;
  }

  Future<void>? _loadingMl;

  Future<void> reloadMl(AssetBundle bundle) =>
      _loadingMl ??= _loadMl(bundle).whenComplete(() { _loadingMl = null; });

  Future<void> _loadMl(AssetBundle bundle) async {
    try {
      final files = await Future.wait([
        _read(bundle, 'forecast_response_ok'),
        _read(bundle, 'forecast_response_insufficient'),
        _read(bundle, 'anomaly_response'),
      ]);
      final incomingAlerts = AlertBatch(files[2] as Map<String, dynamic>);
      _forecast = ForecastSample.fromJson(files[0] as Map<String, dynamic>);
      _shortForecast = ForecastSample.fromJson(files[1] as Map<String, dynamic>);
      alerts = incomingAlerts;
    } catch (_) {
      _forecast = null;
      _shortForecast = null;
      alerts = null;
    }
  }

  static Future<dynamic> _read(AssetBundle bundle, String name) async =>
      jsonDecode(_withoutBom(await bundle.loadString('assets/demo/$name.json')));

  List<Entry> entries(DemoAccount account) =>
      _entries[account]!.values.toList()..sort((a, b) {
        final dayOrder = b.day.compareTo(a.day);
        return dayOrder == 0 ? a.id.compareTo(b.id) : dayOrder;
      });

  String newEntryId(DemoAccount account) {
    String id;
    do {
      id = '${account.id}-APP-${_nextId++}';
    } while (_entries[account]!.containsKey(id));
    return id;
  }

  void save(DemoAccount account, Entry entry) {
    _entries[account]![entry.id] = entry;
  }

  void remove(DemoAccount account, String id) {
    _entries[account]!.remove(id);
  }

  ForecastSample? forecast(DemoAccount account, ForecastMode mode) {
    final short = mode == ForecastMode.insufficient ||
        (mode == ForecastMode.account && account != DemoAccount.u001);
    final sample = short ? _shortForecast : _forecast;
    if (sample == null || mode != ForecastMode.baseline) return sample;

    final history = _entries[account]!.values.where(
      (entry) => !entry.day.isAfter(sample.asOf),
    );
    final firstDay = history.fold<DateTime?>(
      null,
      (first, entry) => first == null || entry.day.isBefore(first) ? entry.day : first,
    );
    final days = firstDay == null
        ? 0
        : sample.asOf.difference(firstDay).inDays + 1;
    final enoughHistory = days >= sample.minimumDays;
    final start = sample.asOf.subtract(const Duration(days: 6));
    return ForecastSample(
      status: enoughHistory ? 'fallback_baseline' : 'insufficient_data',
      total: enoughHistory
          ? LedgerSummary(history.where((entry) => !entry.day.isBefore(start))).expenses
          : null,
      horizon: sample.horizon,
      availableDays: days,
      minimumDays: sample.minimumDays,
      asOf: sample.asOf,
      start: sample.start,
      end: sample.end,
      model: enoughHistory ? 'baseline_last_7d' : 'none',
      version: sample.version,
      explanation: 'Dự báo cơ sở dùng tổng chi 7 ngày của tài khoản demo đến mốc dữ liệu.',
    );
  }

  bool? feedback(DemoAccount account, String id) {
    final batch = alerts;
    return batch == null ? null : _feedback[(account, id, batch.version)];
  }

  void saveFeedback(DemoAccount account, String id, bool confirmed) {
    final batch = alerts;
    if (batch == null || !batch.items.any((item) => item.id == id)) {
      throw ArgumentError.value(id, 'id', 'Cảnh báo không có trong dữ liệu mẫu');
    }
    _feedback[(account, id, batch.version)] = confirmed;
  }

  CsvResult importCsv(DemoAccount account, String text) {
    const requiredColumns = ['transaction_id', 'date', 'type', 'amount', 'category'];
    final source = _withoutBom(text);
    final List<List<dynamic>> rows;
    try {
      rows = CsvToListConverter(
        shouldParseNumbers: false,
        allowInvalid: false,
        eol: source.contains('\r\n') ? '\r\n' : '\n',
      ).convert(source);
    } on FormatException {
      return const CsvResult(errors: ['CSV sai định dạng.']);
    } on ArgumentError {
      return const CsvResult(errors: ['CSV sai định dạng.']);
    }
    if (rows.isEmpty || rows.first.isEmpty) {
      return const CsvResult(errors: ['Tệp CSV trống.']);
    }
    final header = rows.first.map((cell) => cell.toString().trim()).toList();
    final columns = {for (var i = 0; i < header.length; i++) header[i]: i};
    if (columns.length != header.length) {
      return const CsvResult(errors: ['Tên cột bị lặp trong CSV.']);
    }
    final missing = requiredColumns.where((field) => !columns.containsKey(field)).toList();
    if (missing.isNotEmpty) {
      return CsvResult(errors: ['Thiếu cột ${missing.join(', ')}.']);
    }
    String field(List<dynamic> row, String name) {
      final i = columns[name];
      return i == null || i >= row.length ? '' : row[i].toString().trim();
    }

    final existing = _entries[account]!;
    final candidates = <Entry>[];
    final countById = <String, int>{};
    final errors = <String>[];
    var ignoredOwner = false;
    for (final row in rows.skip(1)) {
      final id = field(row, 'transaction_id');
      if (id.isNotEmpty) countById.update(id, (count) => count + 1, ifAbsent: () => 1);
    }
    for (var index = 1; index < rows.length; index++) {
      final row = rows[index];
      if (row.isEmpty || (row.length == 1 && row.single.toString().trim().isEmpty)) continue;
      final id = field(row, 'transaction_id');
      final day = parseDay(field(row, 'date'));
      final amount = parseVnd(field(row, 'amount'));
      final kind = EntryKind.values.asNameMap()[field(row, 'type')];
      final category = field(row, 'category');
      final owner = field(row, 'user_id');
      ignoredOwner |= owner.isNotEmpty && owner != account.id;
      final issues = [
        if (row.length != header.length) 'số cột không khớp',
        if (id.isEmpty) 'thiếu transaction_id',
        if (id.isNotEmpty && ((countById[id] ?? 0) > 1 || existing.containsKey(id)))
          'trùng transaction_id',
        if (day == null) 'ngày phải hợp lệ và theo YYYY-MM-DD',
        if (amount == null || amount <= 0) 'số tiền phải là số nguyên VND dương',
        if (kind == null) 'type phải là income, expense hoặc transfer',
        if (category.isEmpty) 'thiếu danh mục',
      ];
      if (issues.isNotEmpty) {
        errors.add('Dòng ${index + 1} · ${issues.join(', ')}');
      } else {
        candidates.add(Entry(
          id: id, day: day!, kind: kind!, amount: amount!, category: category,
          note: field(row, 'note'),
        ));
      }
    }
    if (errors.isNotEmpty) return CsvResult(errors: errors, ignoredOwner: ignoredOwner);
    if (candidates.isEmpty) {
      return const CsvResult(errors: ['Tệp CSV không có giao dịch.']);
    }
    existing.addEntries(candidates.map((entry) => MapEntry(entry.id, entry)));
    return CsvResult(count: candidates.length, ignoredOwner: ignoredOwner);
  }
}

String _withoutBom(String text) => text.startsWith('\uFEFF') ? text.substring(1) : text;
