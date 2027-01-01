import 'package:flutter/gestures.dart'
    show PointerScrollEvent, PointerDeviceKind;
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/motion.dart';

Future<ScrollPosition> page(
  WidgetTester tester, {
  bool disableAnimations = false,
}) async {
  final old = reducedGlass.value;
  addTearDown(() => reducedGlass.value = old);
  reducedGlass.value = false;
  await tester.pumpWidget(
    Directionality(
      textDirection: TextDirection.ltr,
      child: MediaQuery(
        data: MediaQueryData(disableAnimations: disableAnimations),
        child: ScrollConfiguration(
          behavior: const ScrollBehavior().copyWith(
            platform: TargetPlatform.windows,
          ),
          child: const SmoothScrollView(child: SizedBox(height: 3000)),
        ),
      ),
    ),
  );
  return tester.state<ScrollableState>(find.byType(Scrollable)).position;
}

Future<void> wheel(
  WidgetTester tester,
  double delta, {
  PointerDeviceKind kind = PointerDeviceKind.mouse,
}) async {
  await tester.sendEventToBinding(
    PointerScrollEvent(
      position: const Offset(120, 200),
      kind: kind,
      scrollDelta: Offset(0, delta),
    ),
  );
  await tester.pump();
}

void main() {
  testWidgets('Con lăn cuộn dần, cộng dồn nhiều nấc và dừng ở cuối trang', (
    tester,
  ) async {
    final position = await page(tester);
    await wheel(tester, 120);
    await tester.pump(const Duration(milliseconds: 32));
    expect(position.pixels, inExclusiveRange(0, 120));
    await wheel(tester, 120);
    await wheel(tester, 120);
    await tester.pumpAndSettle();
    expect(position.pixels, closeTo(360, .01));
    await wheel(tester, 3000);
    await tester.pumpAndSettle();
    expect(position.pixels, position.maxScrollExtent);
    expect(position.isScrollingNotifier.value, isFalse);
  });

  testWidgets('Đảo chiều con lăn hủy phần cuộn còn dư', (tester) async {
    final position = await page(tester);
    await wheel(tester, 480);
    await tester.pump(const Duration(milliseconds: 40));
    final halfway = position.pixels;
    await wheel(tester, -120);
    await tester.pumpAndSettle();
    expect(position.pixels, closeTo(halfway - 120, .01));
  });

  testWidgets('Trackpad, bước nhỏ và Giảm hiệu ứng cuộn trực tiếp', (
    tester,
  ) async {
    final position = await page(tester);
    await wheel(tester, 120, kind: PointerDeviceKind.trackpad);
    expect(position.pixels, 120);
    await wheel(tester, 6);
    expect(position.pixels, 126);
    reducedGlass.value = true;
    await wheel(tester, 120);
    expect(position.pixels, 246);
    expect(position.isScrollingNotifier.value, isFalse);
  });

  testWidgets('Tôn trọng yêu cầu tắt chuyển động từ hệ điều hành', (
    tester,
  ) async {
    final position = await page(tester, disableAnimations: true);
    await wheel(tester, 120);
    expect(position.pixels, 120);
    expect(position.isScrollingNotifier.value, isFalse);
  });
}
