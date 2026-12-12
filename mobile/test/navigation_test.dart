import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/main.dart';
import 'package:so_may/src/demo_repository.dart';

void main() {
  testWidgets('Điều hướng trên màn hình hẹp sau khi đăng nhập demo', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final selectedModes = <ThemeMode>[];
    await tester.runAsync(() async {
      await tester.pumpWidget(
        SomayApp(
          offlineDemo: true,
          initialThemeMode: ThemeMode.light,
          onThemeModeChanged: selectedModes.add,
        ),
      );
      await DemoRepository.load(rootBundle);
    });
    await tester.pumpAndSettle();
    final password = find.byType(TextFormField);
    final submit = find.text('Vào không gian tài chính');

    Future<void> chooseTheme(String label) async {
      await tester.tap(find.byTooltip('Giao diện'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(CheckedPopupMenuItem<ThemeMode>, label));
      await tester.pumpAndSettle();
    }

    await chooseTheme('Tối');
    expect(Theme.of(tester.element(submit)).brightness, Brightness.dark);

    await tester.enterText(password, 'sai');
    await tester.tap(submit);
    await tester.pumpAndSettle();
    expect(find.text('Mật khẩu demo là demo.'), findsOneWidget);

    await tester.enterText(password, 'demo');
    await tester.tap(submit);
    await tester.pumpAndSettle();
    final dashboard = find.text('Tổng quan tài chính');
    expect(dashboard, findsOneWidget);
    expect(Theme.of(tester.element(dashboard)).brightness, Brightness.dark);

    Future<void> open(String label) async {
      await tester.tap(find.widgetWithText(NavigationDestination, label));
      await tester.pumpAndSettle();
    }

    await open('Thu chi');
    final ledgerActions = find.byTooltip('Tác vụ Thu chi');
    expect(ledgerActions, findsOneWidget);
    await chooseTheme('Sáng');
    expect(ledgerActions, findsOneWidget);
    expect(Theme.of(tester.element(ledgerActions)).brightness, Brightness.light);
    await tester.tap(ledgerActions);
    await tester.pumpAndSettle();
    expect(find.text('Nhập CSV'), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(selectedModes, [ThemeMode.dark, ThemeMode.light]);
    await open('Dự báo');
    expect(find.text('845.000 ₫'), findsOneWidget);
    await tester.tap(find.byType(DropdownButtonFormField<ForecastMode>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Dự báo cơ sở').last);
    await tester.pumpAndSettle();
    expect(find.text('1.100.000 ₫'), findsOneWidget);
    await open('Cảnh báo');
    expect(find.text('Vì sao bị đánh dấu?'), findsOneWidget);
    await open('Tiết kiệm');
    expect(find.text('Kế hoạch tiết kiệm'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
