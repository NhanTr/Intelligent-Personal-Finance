enum EntryKind {
  income('Thu', ['Lương']),
  expense('Chi', ['Ăn uống', 'Di chuyển', 'Mua sắm']),
  transfer('Chuyển nội bộ', ['Chuyển nội bộ']);

  const EntryKind(this.label, this.categories);

  final String label;
  final List<String> categories;
}

class Entry {
  const Entry({
    required this.id,
    required this.day,
    required this.kind,
    required this.amount,
    required this.category,
    this.note = '',
    this.timestamp,
    this.categoryCode,
    this.incomingTransfer = false,
    this.source = 'legacy',
    this.walletId,
    this.providerContent,
    this.needsReview = false,
    this.transferId,
    this.customCategoryId,
    this.customCategoryName,
    this.customCategoryIcon,
    this.customCategoryColor,
    this.classificationSource = 'manual',
    this.classificationMode = 'manual',
  });

  final String id;
  final DateTime day;
  final EntryKind kind;
  final int amount;
  final String category;
  final String note;
  final String? timestamp;
  final String? categoryCode;
  final bool incomingTransfer;
  final String source;
  final String? walletId;
  final String? providerContent;
  final bool needsReview;
  final String? transferId;
  final String? customCategoryId;
  final String? customCategoryName;
  final String? customCategoryIcon;
  final String? customCategoryColor;
  final String classificationSource;
  final String classificationMode;
  String get displayCategory => customCategoryName ?? category;
  bool get bank => source == 'sepay';

  /// Filed without asking, and not yet confirmed or changed by the owner.
  bool get autoFiled =>
      !needsReview &&
      const {'rule', 'memory', 'svm'}.contains(classificationSource);

  /// Reads bundled D1 fixture rows.
  factory Entry.fromJson(Map<String, dynamic> json) => Entry(
    id: json['transaction_id'] as String,
    day: parseDay(json['date'] as String)!,
    kind: EntryKind.values.byName(json['type'] as String),
    amount: decodeTransactionAmount(json['amount']),
    category: json['category'] as String,
    note: json['note'] as String? ?? '',
  );
}

const maxVnd = 9007199254740991;
final _digits = RegExp(r'^[0-9]+$');

int decodeTransactionAmount(Object? value) {
  if (value is! num ||
      !value.isFinite ||
      value <= 0 ||
      value > maxVnd ||
      value != value.truncate()) {
    throw const FormatException(
      'Số tiền giao dịch phải là số nguyên VND dương và trong giới hạn.',
    );
  }
  return value.toInt();
}

int? parseVnd(String text) {
  final value = text.trim();
  if (!_digits.hasMatch(value)) return null;
  final number = int.tryParse(value);
  return number != null && number >= 0 && number <= maxVnd ? number : null;
}

String digitsVnd(Object amount) => amount.toString().replaceAllMapped(
  RegExp(r'\B(?=(\d{3})+(?!\d))'),
  (_) => '.',
);

String money(Object amount) => '${digitsVnd(amount)} ₫';

/// Đọc số VND có hoặc không có dấu chấm phân cách nghìn.
int? parseGroupedVnd(String text) {
  final value = text.trim();
  return RegExp(r'^\d{1,3}(\.\d{3})+$').hasMatch(value)
      ? parseVnd(value.replaceAll('.', ''))
      : parseVnd(value);
}

DateTime utcDay(DateTime date) => DateTime.utc(date.year, date.month, date.day);

DateTime weekStart(DateTime date) =>
    utcDay(date).subtract(Duration(days: date.weekday - DateTime.monday));

DateTime? parseDay(String text) {
  if (!RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(text)) return null;
  final date = DateTime.tryParse('${text}T00:00:00Z');
  if (date == null ||
      date.year < 1 ||
      date.toIso8601String().split('T').first != text) {
    return null;
  }
  return date;
}

final _transactionTimestamp = RegExp(
  r'^(\d{4}-\d{2}-\d{2})T(?:[01]\d|2[0-3]):[0-5]\d:'
  r'([0-5]\d(?:\.\d{1,6})?)(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$',
);

DateTime? parseTransactionTimestamp(String value) {
  final match = _transactionTimestamp.firstMatch(value);
  if (match == null || parseDay(match[1]!) == null) return null;
  final instant = DateTime.tryParse(value);
  final year = instant?.toUtc().add(const Duration(hours: 7)).year;
  return year != null && year >= 1 && year <= 9999 ? instant : null;
}

/// Applies the picker selections in Vietnam time, preserving the original precision.
String timestampFromPicker(
  String previous, {
  required DateTime day,
  required int hour,
  required int minute,
}) {
  final value = previous.trim();
  final local = parseTransactionTimestamp(value)?.add(const Duration(hours: 7));
  final selectedDay = utcDay(day);
  if (local != null &&
      utcDay(local) == selectedDay &&
      local.hour == hour &&
      local.minute == minute) {
    return previous;
  }

  final date = selectedDay.toIso8601String().split('T').first;
  final hours = hour.toString().padLeft(2, '0');
  final minutes = minute.toString().padLeft(2, '0');
  // Keep the original fractional digits on Web without a DateTime round trip.
  final seconds = local == null
      ? '00'
      : _transactionTimestamp.firstMatch(value)![2]!;
  return '${date}T$hours:$minutes:$seconds+07:00';
}

String dateLabel(DateTime date) =>
    '${date.day.toString().padLeft(2, '0')}/'
    '${date.month.toString().padLeft(2, '0')}/${date.year}';

String shortDate(DateTime date) => '${date.day}/${date.month}';

class Period {
  Period(DateTime start, DateTime end)
    : start = utcDay(start),
      end = utcDay(end);

  final DateTime start;
  final DateTime end;

  String get label => '${dateLabel(start)} – ${dateLabel(end)}';

  Period get previous {
    final days = end.difference(start).inDays + 1;
    return Period(
      start.subtract(Duration(days: days)),
      start.subtract(const Duration(days: 1)),
    );
  }

  bool contains(DateTime day) => !day.isBefore(start) && !day.isAfter(end);
}

enum ComparisonUnit {
  week('Tuần'),
  month('Tháng');

  const ComparisonUnit(this.label);
  final String label;

  ({Period previous, Period current}) periodsEndingAt(DateTime date) {
    final end = utcDay(date);
    final start = switch (this) {
      ComparisonUnit.week => weekStart(end),
      ComparisonUnit.month => DateTime.utc(end.year, end.month),
    };
    final previousStart = switch (this) {
      ComparisonUnit.week => start.subtract(const Duration(days: 7)),
      ComparisonUnit.month => DateTime.utc(start.year, start.month - 1),
    };
    return (
      previous: Period(previousStart, start.subtract(const Duration(days: 1))),
      current: Period(start, end),
    );
  }
}

class LedgerSummary {
  LedgerSummary(Iterable<Entry> entries) {
    for (final entry in entries) {
      final amount = BigInt.from(entry.amount);
      switch (entry.kind) {
        case EntryKind.income:
          income += amount;
        case EntryKind.expense:
          expenses += amount;
          expenseByCategory.update(
            entry.category,
            (total) => total + amount,
            ifAbsent: () => amount,
          );
        case EntryKind.transfer:
          break;
      }
    }
  }

  LedgerSummary.fromTotals({
    required this.income,
    required this.expenses,
    required Map<String, BigInt> categories,
  }) {
    expenseByCategory.addAll(categories);
  }

  BigInt income = BigInt.zero;
  BigInt expenses = BigInt.zero;
  final Map<String, BigInt> expenseByCategory = {};
  BigInt get balance => income - expenses;
}

class SavingsScenario {
  const SavingsScenario(this.discount, this.cost, this.monthly, this.months);

  final int discount;
  final BigInt cost;
  final BigInt monthly;
  final BigInt? months;

  String get label =>
      discount == 0 ? 'Giữ nguyên' : 'Giảm $discount% chi tùy chọn';
}

BigInt _divideUp(BigInt value, BigInt unit) =>
    (value + unit - BigInt.one) ~/ unit;

/// Whole months until the goal, or null when nothing is left to save each month.
BigInt? monthsToGoal({
  required int goal,
  required int saved,
  required BigInt monthly,
}) {
  final remaining = BigInt.from(goal) - BigInt.from(saved);
  if (remaining <= BigInt.zero) return BigInt.zero;
  return monthly > BigInt.zero ? _divideUp(remaining, monthly) : null;
}

List<SavingsScenario> savings({
  required int goal,
  required int saved,
  required int income,
  required int essential,
  required int optional,
}) {
  return [0, 10, 20]
      .map((discount) {
        final discounted = _divideUp(
          BigInt.from(optional) * BigInt.from(100 - discount),
          BigInt.from(100),
        );
        final cost = BigInt.from(essential) + discounted;
        final monthly = BigInt.from(income) - cost;
        return SavingsScenario(
          discount,
          cost,
          monthly,
          monthsToGoal(goal: goal, saved: saved, monthly: monthly),
        );
      })
      .toList(growable: false);
}

/// Thời điểm theo giờ Việt Nam, ví dụ 31/12/2026 · 21:08.
String friendlyTime(Object? value, {String missing = 'Chưa cập nhật'}) {
  final date = DateTime.tryParse(
    value?.toString() ?? '',
  )?.toUtc().add(const Duration(hours: 7));
  if (date == null) return missing;
  return '${dateLabel(date)} · ${date.hour.toString().padLeft(2, '0')}:${date.minute.toString().padLeft(2, '0')}';
}
