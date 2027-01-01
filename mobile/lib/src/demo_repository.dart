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

enum AlertMode {
  account('Theo tài khoản'),
  flagged('Có cảnh báo'),
  empty('Không có cảnh báo'),
  unavailable('Mô hình chưa sẵn sàng');

  const AlertMode(this.label);
  final String label;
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
      alerts = AlertBatch(
        await _read(bundle, 'anomaly_response') as Map<String, dynamic>,
      );
    } catch (_) {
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
