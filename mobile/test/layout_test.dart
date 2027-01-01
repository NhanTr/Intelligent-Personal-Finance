import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/main.dart';
import 'package:so_may/src/demo_repository.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/entry_amount.dart';

void size(WidgetTester tester, double width, {double height = 900}) {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = Size(width, height);
  addTearDown(tester.view.reset);
}

Future<void> openDemo(WidgetTester tester) async {
  await tester.runAsync(() async {
    await tester.pumpWidget(
      const SomayApp(offlineDemo: true, initialThemeMode: ThemeMode.light),
    );
    await DemoRepository.load(rootBundle);
  });
  await tester.pumpAndSettle();
  await tester.enterText(find.byType(TextFormField), 'demo');
  final submit = find.text('Vào không gian tài chính');
  await tester.ensureVisible(submit);
  await tester.tap(submit);
  await tester.pumpAndSettle();
}

Future<void> openPage(WidgetTester tester, String label) async {
  final wide = tester.view.physicalSize.width >= 900;
  await tester.tap(
    wide
        ? find.widgetWithText(ListTile, label)
        : find.widgetWithText(NavigationDestination, label),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Giảm hiệu ứng tắt làm mờ mà vẫn giữ nội dung', (tester) async {
    final old = reducedGlass.value;
    addTearDown(() => reducedGlass.value = old);
    reducedGlass.value = false;
    await tester.pumpWidget(MaterialApp(
      theme: somayTheme(),
      home: const GlassBackground(
        child: Scaffold(
          body: Column(children: [
            GlassSurface(blur: true, child: Text('Điều hướng')),
            GlassSurface(child: Text('Dữ liệu')),
          ]),
        ),
      ),
    ));
    expect(find.byType(BackdropFilter), findsOneWidget);
    reducedGlass.value = true;
    await tester.pumpAndSettle();
    expect(find.byType(BackdropFilter), findsNothing);
    expect(find.text('Điều hướng'), findsOneWidget);
    expect(find.text('Dữ liệu'), findsOneWidget);
    expect(glassMotion(tester.element(find.text('Dữ liệu'))), Duration.zero);
  });

  testWidgets('Mọi loại nút cao ít nhất 48px', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(),
        home: Scaffold(
          body: ActionRow(
            primary: FilledButton(onPressed: () {}, child: const Text('Lưu')),
            secondary: [
              OutlinedButton(onPressed: () {}, child: const Text('Sửa')),
              TextButton(onPressed: () {}, child: const Text('Hủy')),
            ],
          ),
        ),
      ),
    );
    for (final type in [FilledButton, OutlinedButton, TextButton]) {
      expect(
        tester.getSize(find.byType(type)).height,
        greaterThanOrEqualTo(48),
      );
    }
  });

  testWidgets(
    'Nhóm nút: trải hết ngang trên điện thoại, một hàng trên máy tính',
    (tester) async {
      Future<void> show() => tester.pumpWidget(
        MaterialApp(
          theme: somayTheme(),
          home: Scaffold(
            body: ActionRow(
              primary: FilledButton(onPressed: () {}, child: const Text('Lưu')),
              secondary: [
                TextButton(onPressed: () {}, child: const Text('Hủy')),
              ],
            ),
          ),
        ),
      );
      final save = find.byType(FilledButton);
      final cancel = find.byType(TextButton);

      size(tester, 390);
      await show();
      expect(tester.getSize(save).width, 390);
      expect(
        tester.getTopLeft(cancel).dy - tester.getBottomLeft(save).dy,
        SomayGap.control,
      );

      size(tester, 1360);
      await show();
      await tester.pumpAndSettle();
      expect(tester.getCenter(save).dy, tester.getCenter(cancel).dy);
      expect(
        tester.getTopLeft(cancel).dx - tester.getTopRight(save).dx,
        SomayGap.control,
      );
    },
  );

  for (final width in [390.0, 1360.0]) {
    testWidgets('Các khối cách đều 16px ở ${width.toInt()}px', (tester) async {
      size(tester, width);
      await openDemo(tester);
      for (final page in ['Tổng quan', 'Thu chi', 'Phân tích']) {
        await openPage(tester, page);
        final content = find.byType(ScreenContent).hitTestable().first;
        final column = find
            .descendant(of: content, matching: find.byType(Column))
            .first;
        final boxes = tester
            .widget<Column>(column)
            .children
            .whereType<SizedBox>()
            .where((box) => box.child == null && box.height != null);
        expect(boxes.map((box) => box.height).toSet(), {SomayGap.block});
        final children = tester.widget<Column>(column).children;
        for (var i = 1; i < children.length; i++) {
          expect(
            children[i] is SizedBox && children[i - 1] is SizedBox,
            isFalse,
            reason: '$page có hai khoảng trống liền nhau',
          );
        }
      }
    });
  }

  testWidgets('Số tiền thẳng cột bên phải ở Tổng quan và Thu chi', (
    tester,
  ) async {
    for (final width in [390.0, 1360.0]) {
      size(tester, width, height: 2400);
      await tester.pumpWidget(const SizedBox());
      await openDemo(tester);
      for (final page in ['Tổng quan', 'Thu chi']) {
        await openPage(tester, page);
        final amounts = find.byType(EntryAmount).hitTestable();
        expect(amounts, findsAtLeastNWidgets(2));
        final edges = {
          for (var i = 0; i < amounts.evaluate().length; i++)
            tester.getTopRight(amounts.at(i)).dx.round(),
        };
        expect(edges, hasLength(1), reason: '$page ở ${width.toInt()}px');
      }
    }
  });

  for (final width in [390.0, 768.0, 1360.0]) {
    testWidgets('Chữ phóng 200% không tràn ở ${width.toInt()}px', (
      tester,
    ) async {
      size(tester, width);
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await openDemo(tester);
      for (final page in ['Tổng quan', 'Thu chi', 'Ví', 'Phân tích']) {
        await openPage(tester, page);
        expect(tester.takeException(), isNull, reason: page);
      }
      for (final tab in ['Cảnh báo', 'Tiết kiệm']) {
        await tester.tap(find.widgetWithText(Tab, tab));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: tab);
      }
    });
  }
}
