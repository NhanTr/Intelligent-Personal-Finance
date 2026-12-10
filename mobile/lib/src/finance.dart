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

List<SavingsScenario> savings({
  required int goal,
  required int saved,
  required int income,
  required int essential,
  required int optional,
}) {
  final remaining = BigInt.from(goal) - BigInt.from(saved);
  return [0, 10, 20]
      .map((discount) {
        final discounted = _divideUp(
          BigInt.from(optional) * BigInt.from(100 - discount),
          BigInt.from(100),
        );
        final cost = BigInt.from(essential) + discounted;
        final monthly = BigInt.from(income) - cost;
        final months = remaining <= BigInt.zero
            ? BigInt.zero
            : monthly > BigInt.zero
            ? _divideUp(remaining, monthly)
            : null;
        return SavingsScenario(discount, cost, monthly, months);
      })
      .toList(growable: false);
}
