import 'app_repository.dart';
import 'finance.dart';

/// Numbers from `/advice/today`: every one is a sum of the owner's own records.
class TodayAdvice {
  TodayAdvice(Map<String, dynamic> data, Map<String, String> categories)
    : asOf = parseDay(data['as_of_date'] as String)!,
      status = (data['room'] as Map)['status'] as String,
      daysLeft = (data['room'] as Map)['days_left'] as int,
      budget = _vnd((data['room'] as Map)['budget_vnd']),
      spent = _vnd((data['room'] as Map)['spent_vnd']),
      billsLeft = _vnd((data['room'] as Map)['bills_vnd']),
      left = _vnd((data['room'] as Map)['left_vnd']),
      perDay = _vnd((data['room'] as Map)['per_day_vnd']),
      bills = [
        for (final bill in (data['bills'] as List).cast<Map>())
          (
            title: (bill['label'] as String).isEmpty
                ? categories[bill['category']] ?? 'Khoản định kỳ'
                : bill['label'] as String,
            amount: _vnd(bill['amount_vnd']),
            due: parseDay(bill['due_date'] as String)!,
          ),
      ],
      uncategorized = data['uncategorized'] as int,
      alerts = data['alerts'] as int,
      billQuestions = data['bill_questions'] as int;

  final DateTime asOf;
  final String status;
  final int daysLeft;
  final BigInt budget;
  final BigInt spent;
  final BigInt billsLeft;
  final BigInt left;
  final BigInt perDay;
  final List<({String title, BigInt amount, DateTime due})> bills;
  final int uncategorized;
  final int alerts;
  final int billQuestions;
}

/// One way to spend each month, from `/advice/savings`.
class SavingsOption {
  SavingsOption(Map<String, dynamic> data, Map<String, String> categories)
    : key = data['key'] as String,
      essential = data['essential_vnd'] as int,
      optional = data['optional_vnd'] as int,
      changes = [
        for (final row in (data['categories'] as List).cast<Map>())
          if (row['usual_vnd'] != row['planned_vnd'])
            (
              category: categories[row['category']] ?? '${row['category']}',
              usual: _vnd(row['usual_vnd']),
              planned: _vnd(row['planned_vnd']),
            ),
      ];

  final String key;
  final int essential;
  final int optional;
  final List<({String category, BigInt usual, BigInt planned})> changes;

  String get label => switch (key) {
    'keep' => 'Giữ nguyên',
    'balanced' => 'Vừa sức',
    _ => 'Như tháng tiết kiệm nhất',
  };
}

class SavingsAdvice {
  SavingsAdvice(Map<String, dynamic> data, Map<String, String> categories)
    : status = data['status'] as String,
      monthsUsed = data['months_used'] as int,
      monthsRequired = data['months_required'] as int,
      firstMonth = parseDay(data['first_month'] as String? ?? ''),
      lastMonth = parseDay(data['last_month'] as String? ?? ''),
      income = data['income_vnd'] as int,
      recommended = data['recommended'] as String?,
      options = [
        for (final row
            in (data['options'] as List).cast<Map<String, dynamic>>())
          SavingsOption(row, categories),
      ];

  final String status;
  final int monthsUsed;
  final int monthsRequired;
  final DateTime? firstMonth;
  final DateTime? lastMonth;
  final int income;
  final String? recommended;
  final List<SavingsOption> options;
  bool get ready => status == 'ready';
}

BigInt _vnd(Object? value) => BigInt.from((value as num).round());

Future<TodayAdvice> loadTodayAdvice(ApiRepository repository) async =>
    TodayAdvice(
      await repository.bankingRequest('GET', '/advice/today'),
      repository.categories,
    );

Future<SavingsAdvice> loadSavingsAdvice(ApiRepository repository) async =>
    SavingsAdvice(
      await repository.bankingRequest('GET', '/advice/savings'),
      repository.categories,
    );
