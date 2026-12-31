import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/main.dart';
import 'package:so_may/src/demo_repository.dart';
import 'package:so_may/src/design.dart';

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
      await tester.tap(
        find.widgetWithText(CheckedPopupMenuItem<ThemeMode>, label),
      );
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
      if (['Dự báo', 'Cảnh báo', 'Tiết kiệm'].contains(label)) {
        await tester.tap(
          find.widgetWithText(NavigationDestination, 'Phân tích'),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.widgetWithText(Tab, label));
      } else {
        await tester.tap(find.widgetWithText(NavigationDestination, label));
      }
      await tester.pumpAndSettle();
    }

    await open('Thu chi');
    final addEntry = find.widgetWithText(FilledButton, 'Thêm giao dịch').last;
    expect(find.byTooltip('Tác vụ Thu chi'), findsNothing);
    await chooseTheme('Sáng');
    expect(Theme.of(tester.element(addEntry)).brightness, Brightness.light);
    expect(find.text('Nhập CSV'), findsNothing);
    expect(selectedModes, [ThemeMode.dark, ThemeMode.light]);
    await open('Ví');
    expect(find.text('Ví & ngân hàng'), findsOneWidget);
    await chooseTheme('Tối');
    expect(
      Theme.of(tester.element(find.text('Ví & ngân hàng'))).brightness,
      Brightness.dark,
    );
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
  for (final width in [390.0, 768.0, 1360.0, 1920.0]) {
    for (final brightness in Brightness.values) {
      testWidgets('Glass layout $width $brightness at 200 percent text', (
        tester,
      ) async {
        tester.view.devicePixelRatio = 1;
        tester.view.physicalSize = Size(width, 900);
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.view.resetPhysicalSize);
        await tester.pumpWidget(
          MaterialApp(
            theme: somayTheme(brightness: brightness),
            home: MediaQuery(
              data: MediaQueryData(
                size: Size(width, 900),
                textScaler: TextScaler.linear(2),
              ),
              child: GlassBackground(
                child: Scaffold(
                  body: ScreenContent(
                    title: 'Ví & ngân hàng',
                    children: [
                      Panel(
                        title: 'Số dư ban đầu',
                        child: Column(
                          children: [
                            const Text(
                              'Chọn thời điểm bắt đầu theo dõi số dư của bạn.',
                            ),
                            TextFormField(
                              decoration: const InputDecoration(
                                labelText: 'Số dư (VND)',
                              ),
                            ),
                            Wrap(
                              spacing: 12,
                              children: [
                                TextButton(
                                  onPressed: () {},
                                  child: const Text('Quay lại'),
                                ),
                                FilledButton(
                                  onPressed: () {},
                                  child: const Text('Tiếp tục'),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
      });
    }
  }
}
