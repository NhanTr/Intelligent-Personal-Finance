import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/main.dart';
import 'package:so_may/src/demo_repository.dart';

void main() {
  Future<List<String>> open(WidgetTester tester, String location) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    final visited = <String>[];
    await tester.runAsync(() async {
      await tester.pumpWidget(
        SomayApp(
          offlineDemo: true,
          initialLocation: location,
          onLocationChanged: visited.add,
        ),
      );
      await DemoRepository.load(rootBundle);
    });
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextFormField), 'demo');
    await tester.tap(find.text('Vào không gian tài chính'));
    await tester.pumpAndSettle();
    return visited;
  }

  int page(WidgetTester tester) =>
      tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex;

  testWidgets('Tải lại trang mở đúng trang đang xem', (tester) async {
    await open(tester, '/thu-chi');
    expect(page(tester), 1);
  });

  testWidgets('Tải lại trang giữ thẻ con trong Phân tích', (tester) async {
    await open(tester, '/phan-tich/tiet-kiem');
    expect(page(tester), 3);
    expect(find.text('Kế hoạch tiết kiệm'), findsOneWidget);
  });

  for (final location in ['', '/', '/khong-co-trang-nay']) {
    testWidgets('Địa chỉ "$location" mở Tổng quan', (tester) async {
      await open(tester, location);
      expect(page(tester), 0);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('Chuyển trang cập nhật địa chỉ, đăng xuất thì xóa', (
    tester,
  ) async {
    final visited = await open(tester, '');
    await tester.tap(find.widgetWithText(NavigationDestination, 'Ví'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(NavigationDestination, 'Phân tích'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(Tab, 'Tiết kiệm'));
    await tester.pumpAndSettle();
    expect(visited, ['/vi', '/phan-tich/canh-bao', '/phan-tich/tiet-kiem']);
    await tester.tap(find.byTooltip('Tùy chọn tài khoản'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Đổi tài khoản'));
    await tester.pumpAndSettle();
    expect(visited.last, '');
  });

  testWidgets('Dán địa chỉ vào thẻ đang mở thì chuyển trang', (tester) async {
    await open(tester, '');
    for (final (location, index) in [
      ('/thu-chi', 1),
      ('/phan-tich/tiet-kiem', 3),
      ('/phan-tich/canh-bao', 3),
      ('/vi', 2),
      ('/thu-chi', 1),
    ]) {
      await tester.binding.handlePushRoute(location);
      await tester.pumpAndSettle();
      expect(page(tester), index, reason: location);
    }
    await tester.tap(find.widgetWithText(NavigationDestination, 'Ví'));
    await tester.pumpAndSettle();
    await tester.binding.handlePushRoute('/thu-chi');
    await tester.pumpAndSettle();
    expect(page(tester), 1);
    expect(tester.takeException(), isNull);
  });
}
