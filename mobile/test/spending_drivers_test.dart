import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/finance.dart';
import 'package:so_may/src/spending_drivers.dart';
import 'package:so_may/src/spending_drivers_card.dart';

class _Offline extends Fake implements AppRepository {}

void main() {
  final rows =
      (jsonDecode(File('test/fixtures/drivers.json').readAsStringSync())
              as List)
          .map(
            (e) => Entry(
              id: e['id'],
              day: parseDay(e['date'])!,
              kind: EntryKind.expense,
              amount: e['amount'],
              category: 'Ăn uống',
              note: e['note'] ?? '',
            ),
          )
          .toList();
  final day = DateTime.utc(2026, 7, 5);
  test(
    'Shared ledger excludes future spending and explains the exact increase',
    () {
      final report = offlineDrivers(rows, day);
      final item = report.drivers.single;
      expect(report.delta, 305000);
      expect(report.cumulative('current').last, 365000);
      expect(item.data['frequency_vnd'], 121250);
      expect(item.data['average_effect_vnd'], 183750);
      expect(item.data['anomaly']['level'], 'unusual');
      expect(item.services, ['GrabFood']);
      expect(
        item.items
            .where((i) => i.service == 'GrabFood' && i.current)
            .single
            .entry
            .id,
        'g',
      );
    },
  );

  testWidgets('Danh mục mới được giải thích theo lịch sử riêng', (
    tester,
  ) async {
    final entries = [
      ...rows.where((e) => e.day.month < 7),
      Entry(
        id: 'new',
        day: day,
        kind: EntryKind.expense,
        amount: 230000,
        category: 'Mua sắm',
        note: '',
      ),
    ];
    final report = offlineDrivers(entries, day);
    expect(report.summary['anomaly']['level'], 'unusual');
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ListView(
            children: [
              SpendingDriversCard(
                repository: _Offline(),
                entries: entries,
                through: day,
              ),
            ],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Vì sao?'));
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Mua sắm có 1 khoản chi, tổng cộng 230.000'),
      findsOneWidget,
    );
    await tester.tap(find.text('Chi tiết kỹ thuật'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Lịch sử ít biến động'), findsOneWidget);
  });

  for (final width in [390.0, 1360.0]) {
    testWidgets('Compare both months and open source at $width', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(Size(width, 844));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        MaterialApp(
          theme: width == 390 ? ThemeData.dark() : ThemeData.light(),
          home: Scaffold(
            body: ListView(
              children: [
                SpendingDriversCard(
                  repository: _Offline(),
                  entries: rows,
                  through: day,
                ),
              ],
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Vì sao chi tiêu tăng?'), findsOneWidget);
      expect(find.byType(Dialog), findsNothing);
      await tester.tap(find.text('Vì sao?'));
      await tester.pumpAndSettle();
      expect(find.text('Nguyên nhân tăng chi'), findsOneWidget);
      expect(find.textContaining('Số lần chi'), findsOneWidget);
      await tester.tap(find.byTooltip('Đóng'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Xem phân tích chi tiết'));
      await tester.pumpAndSettle();
      expect(find.text('Chi tích lũy theo ngày'), findsOneWidget);
      Future<void> press(Finder target) async {
        await tester.ensureVisible(target);
        await tester.pumpAndSettle();
        await tester.tap(target);
        await tester.pumpAndSettle();
      }

      await press(find.textContaining('GrabFood ·'));
      await press(find.text('Kỳ trước (1)'));
      await press(find.text('60.000 ₫ · Ăn uống'));
      expect(find.text('Chi tiết giao dịch'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
