import 'dart:convert';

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

class ForecastPeriod {
  ForecastPeriod.fromJson(Map<String, dynamic> data)
    : asOf = parseDay(data['as_of_date'] as String)!,
      predicted = _vnd(data['predicted_total_vnd'])!,
      actual = _vnd(data['actual_total_vnd'])!,
      withinRange = data['within_range'] as bool;
  final DateTime asOf;
  final BigInt predicted;
  final BigInt actual;
  final bool withinRange;
}

class ForecastAccuracy {
  ForecastAccuracy.fromJson(Map<String, dynamic> data)
    : periods = data['periods'] as int,
      error = _vnd(data['mean_absolute_error_vnd'])!,
      withinRange = data['within_range_count'] as int,
      recent = [
        for (final row in (data['recent'] as List).cast<Map<String, dynamic>>())
          ForecastPeriod.fromJson(row),
      ];
  final int periods;
  final BigInt error;
  final int withinRange;
  final List<ForecastPeriod> recent;
}

class ForecastBill {
  ForecastBill.fromJson(Map<String, dynamic> data)
    : title = (data['label'] as String).isEmpty
          ? _categoryLabels[data['category']] ?? 'Khoản định kỳ'
          : data['label'] as String,
      amount = _vnd(data['amount_vnd'])!,
      due = parseDay(data['due_date'] as String)!;

  final String title;
  final BigInt amount;
  final DateTime due;
}

class PersonalForecast {
  PersonalForecast.fromJson(Map<String, dynamic> data)
    : stage = data['stage'] as String,
      fullDays = data['full_days_required'] as int,
      estimated = data['history_source'] == 'estimated',
      historyStart = parseDay(data['history_start_date'] as String? ?? ''),
      nextStep = data['next_step'] as String?,
      confidence = data['confidence'] as String?,
      low = _vnd(data['low_vnd']),
      high = _vnd(data['high_vnd']),
      usualWeek = _vnd(data['usual_week_vnd']),
      averageMethod = data['method'] == 'usual_week',
      correction = (data['correction_factor'] as num).toDouble(),
      effects = {
        for (final row in (data['effects'] as List).cast<Map>())
          row['factor'] as String: _vnd(row['effect_vnd'])!,
      },
      bills = [
        for (final row
            in (data['bills'] as List? ?? []).cast<Map<String, dynamic>>())
          ForecastBill.fromJson(row),
      ],
      live = _accuracy(data['live_accuracy']),
      replay = _accuracy(data['replay_accuracy']),
      budgetStatus = (data['budget'] as Map?)?['status'] as String?,
      periodBudget = _vnd((data['budget'] as Map?)?['period_budget_vnd']),
      dailyLimit = _vnd((data['budget'] as Map?)?['daily_limit_vnd']),
      canRate = data['can_give_feedback'] as bool,
      rating = (data['feedback'] as Map?)?['rating'] as String?,
      reason = (data['feedback'] as Map?)?['reason'] as String?;

  static ForecastAccuracy? _accuracy(Object? data) =>
      data is Map<String, dynamic> ? ForecastAccuracy.fromJson(data) : null;

  final String stage;
  final int fullDays;
  final bool estimated;
  final DateTime? historyStart;
  final String? nextStep;
  final String? confidence;
  final BigInt? low;
  final BigInt? high;
  final BigInt? usualWeek;
  final bool averageMethod;
  final double correction;
  final Map<String, BigInt> effects;
  final List<ForecastBill> bills;
  final ForecastAccuracy? live;
  final ForecastAccuracy? replay;
  final String? budgetStatus;
  final BigInt? periodBudget;
  final BigInt? dailyLimit;
  final bool canRate;
  final String? rating;
  final String? reason;
}

BigInt? _vnd(Object? value) =>
    value == null ? null : BigInt.from((value as num).round());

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
    this.personal,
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
      personal: switch (data['personal']) {
        final Map<String, dynamic> detail => PersonalForecast.fromJson(detail),
        _ => null,
      },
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

  /// Present only for personal accounts.
  final PersonalForecast? personal;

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
      group = data['review_group'] as String? ?? 'review',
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

  /// `review`, `recurring` (part of a monthly bill) or `known` (like something
  /// the owner already called normal).
  final String group;
  final List<String> reasons;

  DateTime get instant =>
      DateTime.tryParse(timestamp)?.toUtc() ?? DateTime.utc(1);

  bool matches(AlertSample other) =>
      id == other.id &&
      timestamp == other.timestamp &&
      categoryCode == other.categoryCode &&
      amount == other.amount &&
      score == other.score &&
      threshold == other.threshold &&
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
          // F4.1 đã hỏi về khoản này ở phần Giao dịch ngân hàng.
          .where((item) => item['risk_alert_id'] == null)
          .map(AlertSample.new)
          .toList(growable: false);

  final String version;
  final int evaluated;
  final String disclaimer;
  final List<AlertSample> items;
  final bool unavailable;

  AlertBatch._(
    this.version,
    this.evaluated,
    this.disclaimer,
    this.items,
    this.unavailable,
  );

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
    final accounts = {
      for (final account in DemoAccount.values) account: <String, Entry>{},
    };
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
      _loadingMl ??= _loadMl(bundle).whenComplete(() {
        _loadingMl = null;
      });

  Future<void> _loadMl(AssetBundle bundle) async {
    try {
      final files = await Future.wait([
        _read(bundle, 'forecast_response_ok'),
        _read(bundle, 'forecast_response_insufficient'),
        _read(bundle, 'anomaly_response'),
      ]);
      final incomingAlerts = AlertBatch(files[2] as Map<String, dynamic>);
      _forecast = ForecastSample.fromJson(files[0] as Map<String, dynamic>);
      _shortForecast = ForecastSample.fromJson(
        files[1] as Map<String, dynamic>,
      );
      alerts = incomingAlerts;
    } catch (_) {
      _forecast = null;
      _shortForecast = null;
      alerts = null;
    }
  }

  static Future<dynamic> _read(AssetBundle bundle, String name) async =>
      jsonDecode(
        _withoutBom(await bundle.loadString('assets/demo/$name.json')),
      );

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
    final short =
        mode == ForecastMode.insufficient ||
        (mode == ForecastMode.account && account != DemoAccount.u001);
    final sample = short ? _shortForecast : _forecast;
    if (sample == null || mode != ForecastMode.baseline) return sample;

    final history = _entries[account]!.values.where(
      (entry) => !entry.day.isAfter(sample.asOf),
    );
    final firstDay = history.fold<DateTime?>(
      null,
      (first, entry) =>
          first == null || entry.day.isBefore(first) ? entry.day : first,
    );
    final days = firstDay == null
        ? 0
        : sample.asOf.difference(firstDay).inDays + 1;
    final enoughHistory = days >= sample.minimumDays;
    final start = sample.asOf.subtract(const Duration(days: 6));
    return ForecastSample(
      status: enoughHistory ? 'fallback_baseline' : 'insufficient_data',
      total: enoughHistory
          ? LedgerSummary(history.where((entry) => !entry.day.isBefore(start)))
                .expenses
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
      throw ArgumentError.value(
        id,
        'id',
        'Cảnh báo không có trong dữ liệu mẫu',
      );
    }
    _feedback[(account, id, batch.version)] = confirmed;
  }
}

String _withoutBom(String text) =>
    text.startsWith('\uFEFF') ? text.substring(1) : text;
