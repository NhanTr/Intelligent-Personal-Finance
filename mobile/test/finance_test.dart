import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/column_chart.dart';
import 'package:so_may/src/demo_repository.dart';
import 'package:so_may/src/finance.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test(
    'Fixture giao dịch chỉ chấp nhận số nguyên VND dương trong giới hạn',
    () {
      Entry decodeAmount(String amount) => Entry.fromJson(
        jsonDecode(
              '{"transaction_id":"T1","date":"2026-09-15",'
              '"type":"expense","category":"Ăn uống","amount":$amount}',
            )
            as Map<String, dynamic>,
      );

      expect(decodeAmount('845000').amount, 845000);
      expect(decodeAmount('845000.0').amount, 845000);
      expect(decodeAmount('9007199254740991').amount, maxVnd);
      for (final invalid in [
        '845000.9',
        '0',
        '-1',
        '9007199254740992',
        '"845000"',
      ]) {
        expect(() => decodeAmount(invalid), throwsFormatException);
      }
    },
  );

  test('Thời điểm ghi giao dịch cần giờ, múi giờ và tối đa 6 số lẻ', () {
    expect(
      parseTransactionTimestamp('2026-11-14T12:34:56.123456+07:00'),
      DateTime.utc(2026, 11, 14, 5, 34, 56, 123, 456),
    );
    for (final invalid in [
      '',
      '2026-11-14',
      '2026-11-14T12:34:56',
      '2026-02-30T12:34:56Z',
      '2026-11-14T12:34:56.1234567+07:00',
      '9999-12-31T23:59:59Z',
    ]) {
      expect(parseTransactionTimestamp(invalid), isNull, reason: invalid);
    }
  });

  test('Chọn ngày giờ giữ giây và microsecond của giao dịch', () {
    const timestamp = '2026-11-14T12:34:56.123456+07:00';
    final day = DateTime.utc(2026, 11, 14);

    expect(
      timestampFromPicker(timestamp, day: day, hour: 12, minute: 34),
      timestamp,
    );
    expect(
      timestampFromPicker(
        '2026-11-13T22:07:35.987654Z',
        day: day,
        hour: 5,
        minute: 7,
      ),
      '2026-11-13T22:07:35.987654Z',
    );
    expect(
      timestampFromPicker(timestamp, day: day, hour: 13, minute: 5),
      '2026-11-14T13:05:56.123456+07:00',
    );
    expect(
      timestampFromPicker(
        timestamp,
        day: day.add(const Duration(days: 1)),
        hour: 12,
        minute: 34,
      ),
      '2026-11-15T12:34:56.123456+07:00',
    );
  });

  test('Ngày cuối năm 9999 hợp lệ khi chọn giờ theo UTC+7', () {
    final value = timestampFromPicker(
      '',
      day: DateTime.utc(9999, 12, 31),
      hour: 23,
      minute: 59,
    );
    expect(value, '9999-12-31T23:59:00+07:00');
    expect(
      parseTransactionTimestamp(value),
      DateTime.utc(9999, 12, 31, 16, 59),
    );
    expect(parseTransactionTimestamp('9999-12-31T23:59:00Z'), isNull);
  });

  testWidgets('Trục tiền dùng đơn vị tiếng Việt ở màn hình hẹp', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);

    final day = DateTime.utc(2026, 11, 14);
    for (final (value, label) in [
      (1500, '1,5 nghìn'),
      (1500000, '1,5 triệu'),
      (1500000000, '1,5 tỷ'),
    ]) {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ColumnChart(
              groups: [
                ChartGroup('Kỳ này', Period(day, day), [BigInt.from(value)]),
              ],
              series: const [ChartSeries('Chi', Colors.red)],
              emptyMessage: 'Chưa có dữ liệu',
            ),
          ),
        ),
      );
      expect(find.text(label), findsOneWidget);
      expect(tester.takeException(), isNull);
    }
  });

  test('Cảnh báo dịch mã danh mục và quy đổi đúng giờ Việt Nam', () {
    AlertSample alert(String timestamp, String category) => AlertSample({
      'transaction_id': 'T1',
      'timestamp': timestamp,
      'amount_vnd': 1000,
      'category': category,
      'anomaly_score': 0.8,
      'threshold': 0.4,
      'reasons': ["Cao hơn mức chi thường gặp của danh mục '$category'"],
    });

    final housing = alert('2026-09-14T20:45:00Z', 'housing');
    expect(housing.category, 'Nhà ở');
    expect(housing.reasons.single, endsWith('Nhà ở'));
    expect(housing.timeLabel, '15/09/2026 · 03:45 (UTC+7)');
    expect(
      alert('2026-09-14 19:30:00+07:00', 'bonus').timeLabel,
      '14/09/2026 · 19:30 (UTC+7)',
    );
    expect(alert('2026-09-14', 'future_code').timeLabel, 'Không rõ thời điểm');
    expect(
      alert('2026-02-30T20:45:00Z', 'food').timeLabel,
      'Không rõ thời điểm',
    );
    expect(alert('2026-09-14', 'future_code').category, 'Chưa phân loại');
  });

  test('Biểu đồ so sánh tuần từ thứ Hai đến ngày kết thúc đã chọn', () {
    final periods = ComparisonUnit.week.periodsEndingAt(DateTime(2026, 11, 11));
    expect(periods.previous.start, DateTime.utc(2026, 11, 2));
    expect(periods.previous.end, DateTime.utc(2026, 11, 8));
    expect(periods.current.start, DateTime.utc(2026, 11, 9));
    expect(periods.current.end, DateTime.utc(2026, 11, 11));
  });

  test('Biểu đồ so sánh tháng trước trọn tháng và tháng này tới ngày chọn', () {
    final periods = ComparisonUnit.month.periodsEndingAt(DateTime(2024, 3, 9));
    expect(periods.previous.start, DateTime.utc(2024, 2, 1));
    expect(periods.previous.end, DateTime.utc(2024, 2, 29));
    expect(periods.current.start, DateTime.utc(2024, 3, 1));
    expect(periods.current.end, DateTime.utc(2024, 3, 9));
  });

  test('D2 tính đúng bộ mẫu 10, 8 và 7 tháng', () {
    final scenarios = savings(
      goal: 12000000,
      saved: 2000000,
      income: 8000000,
      essential: 4000000,
      optional: 3000000,
    );
    expect(scenarios.map((row) => row.months), [10, 8, 7].map(BigInt.from));
  });

  test('D2 làm tròn chi lên đến đồng trước khi tính số tháng', () {
    final scenarios = savings(
      goal: 11,
      saved: 0,
      income: 7,
      essential: 0,
      optional: 6,
    );
    expect(scenarios.map((row) => row.cost), [6, 6, 5].map(BigInt.from));
    expect(scenarios.map((row) => row.months), [11, 11, 6].map(BigInt.from));
  });

  test('Mục tiêu đã đủ là 0 tháng, tiết kiệm không dương thì chưa đạt', () {
    final reached = savings(
      goal: 3,
      saved: 3,
      income: 0,
      essential: 0,
      optional: 1,
    );
    expect(reached.every((row) => row.months == BigInt.zero), isTrue);
    final unreachable = savings(
      goal: 1,
      saved: 0,
      income: 1,
      essential: 0,
      optional: 1,
    );
    expect(unreachable.every((row) => row.months == null), isTrue);
  });

  test(
    'CSV nhập nguyên lô, quy về tài khoản hiện tại và chặn khóa trùng',
    () async {
      final repository = await DemoRepository.load(rootBundle);
      const header = 'transaction_id,user_id,date,type,amount,category,note\n';
      const income =
          'FL001,U002,2026-11-01,income,8000000,Lương,"Lương, tháng 11"\n';
      const expense = 'FL002,U002,2026-11-02,expense,750000,Ăn uống,\n';
      const transfer = 'FL003,U002,2026-11-03,transfer,500000,Chuyển nội bộ,\n';
      const badDay = 'FL004,U002,2026-02-30,expense,100,Ăn uống,\n';

      final rejected = repository.importCsv(
        DemoAccount.u003,
        header + income + badDay,
      );
      expect(rejected.count, 0);
      expect(rejected.errors.single, contains('Dòng 3'));
      expect(repository.entries(DemoAccount.u003), isEmpty);

      final good = header + income + expense + transfer;
      final accepted = repository.importCsv(DemoAccount.u003, good);
      expect(accepted.count, 3);
      expect(accepted.ignoredOwner, isTrue);
      final entries = repository.entries(DemoAccount.u003);
      expect(entries.last.note, 'Lương, tháng 11');
      expect(
        repository.entries(DemoAccount.u002).any((row) => row.id == 'FL001'),
        isFalse,
      );
      final summary = LedgerSummary(entries);
      expect(summary.income, BigInt.from(8000000));
      expect(summary.expenses, BigInt.from(750000));
      expect(summary.balance, BigInt.from(7250000));

      final duplicate = repository.importCsv(DemoAccount.u003, good);
      expect(duplicate.count, 0);
      expect(duplicate.errors, hasLength(3));
      expect(repository.entries(DemoAccount.u003), hasLength(3));
    },
  );

  test('Dự báo và phản hồi cảnh báo dùng dữ liệu đúng phiên demo', () async {
    final repository = await DemoRepository.load(rootBundle);
    final forecast = repository.forecast(
      DemoAccount.u001,
      ForecastMode.account,
    )!;
    expect(forecast.total.toString(), '845000');
    expect(forecast.end.difference(forecast.start).inDays + 1, 7);
    expect(
      repository.forecast(DemoAccount.u002, ForecastMode.account)!.total,
      isNull,
    );

    final batch = repository.alerts!;
    expect(batch.evaluated, 2);
    final flagged = batch.items.single.id;
    repository.saveFeedback(DemoAccount.u001, flagged, true);
    expect(repository.feedback(DemoAccount.u001, flagged), isTrue);
    expect(repository.feedback(DemoAccount.u002, flagged), isNull);
  });

  test(
    'Baseline dùng đúng tài khoản, khoảng bảy ngày và chỉ tính chi',
    () async {
      final repository = await DemoRepository.load(rootBundle);
      ForecastSample sample(DemoAccount account) =>
          repository.forecast(account, ForecastMode.baseline)!;

      expect(sample(DemoAccount.u001).total.toString(), '1100000');
      expect(sample(DemoAccount.u002).total.toString(), '820000');
      expect(sample(DemoAccount.u003).insufficient, isTrue);
      expect(sample(DemoAccount.u003).total, isNull);

      for (final (id, day, kind, amount) in [
        ('before', 8, EntryKind.expense, 10000),
        ('start', 9, EntryKind.expense, 1000),
        ('end', 15, EntryKind.expense, 2000),
        ('after', 16, EntryKind.expense, 10000),
        ('move', 15, EntryKind.transfer, 10000),
        ('income', 15, EntryKind.income, 10000),
      ]) {
        repository.save(
          DemoAccount.u001,
          Entry(
            id: id,
            day: DateTime.utc(2026, 9, day),
            kind: kind,
            amount: amount,
            category: 'Khác',
          ),
        );
      }
      expect(sample(DemoAccount.u001).total.toString(), '1103000');
      expect(sample(DemoAccount.u002).total.toString(), '820000');

      repository.save(
        DemoAccount.u003,
        Entry(
          id: 'short',
          day: DateTime.utc(2026, 9, 14),
          kind: EntryKind.expense,
          amount: 500,
          category: 'Khác',
        ),
      );
      expect(sample(DemoAccount.u003).availableDays, 2);
      expect(sample(DemoAccount.u003).total, isNull);
    },
  );
}
