import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/category_icons.dart';
import 'package:so_may/src/category_manager.dart';

class CategoryRepository extends ApiRepository {
  CategoryRepository() : super(onExpired: () {});
  final calls = <String>[];
  final items = <Map<String, dynamic>>[
    {
      'category_id': 'mine', 'name': 'Cà phê', 'category': 'food', //
      'type': 'expense', 'icon': 'category', 'color': 'blue',
      'archived': false, 'transaction_count': 2, 'rule_count': 1,
    },
  ];
  @override
  Map<String, String> get categories => {
    'food': 'Ăn uống',
    'transport': 'Di chuyển',
    'other': 'Khác',
  };
  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async {
    if (method != 'GET') calls.add('$method $path ${body?['icon'] ?? ''}');
    if (method == 'DELETE') items.clear();
    if (method == 'POST') return {...?body, 'category_id': 'new'};
    return {
      'items': path == '/custom-categories' ? [...items] : [],
    };
  }
}

void main() {
  test('Tên danh mục chọn icon phù hợp, không khớp thì để mặc định', () {
    for (final (name, key) in [
      ('Cà phê', 'coffee'),
      ('Nhà thuốc', 'health'),
      ('Nhà hàng', 'food'),
      ('Tiền nhà', 'home'),
      ('Thu hồi nợ', 'money'),
      ('Cho vay', 'money'),
      ('ĐIỆN NƯỚC', 'utilities'),
      ('Xem phim', 'entertainment'),
      ('Vé máy bay', 'travel'),
      ('a a a', null),
      ('Nội bộ', null),
      ('', null),
    ]) {
      expect(iconKeyForName(name), key, reason: name);
    }
    expect(categoryIcon(group: 'transport'), Icons.directions_car_outlined);
    expect(categoryIcon(group: 'other'), Icons.category_outlined);
    expect(
      categoryIcon(group: 'food', icon: 'gift', name: 'Cà phê'),
      Icons.card_giftcard,
    );
    expect(
      categoryIcon(group: 'food', icon: 'category', name: 'Abc'),
      Icons.restaurant_outlined,
    );
  });

  Future<CategoryRepository> open(
    WidgetTester tester,
    Future<void> Function(BuildContext, ApiRepository) show,
  ) async {
    final repo = CategoryRepository();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (context) => TextButton(
              onPressed: () => show(context, repo),
              child: const Text('Mở'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Mở'));
    await tester.pumpAndSettle();
    return repo;
  }

  testWidgets('Xóa danh mục phải xác nhận và báo số giao dịch ảnh hưởng', (
    tester,
  ) async {
    final repo = await open(tester, openCategoryManagement);
    expect(find.byIcon(Icons.local_cafe_outlined), findsOneWidget);
    expect(find.text('Chi · Nhóm Ăn uống'), findsOneWidget);
    await tester.tap(find.byTooltip('Xóa danh mục'));
    await tester.pumpAndSettle();
    expect(find.textContaining('2 giao dịch đang dùng'), findsOneWidget);
    expect(find.textContaining('1 quy tắc'), findsOneWidget);
    await tester.tap(find.text('Hủy'));
    await tester.pumpAndSettle();
    expect(repo.calls, isEmpty);
    await tester.tap(find.byTooltip('Xóa danh mục'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Xóa'));
    await tester.pumpAndSettle();
    expect(repo.calls, ['DELETE /custom-categories/mine ']);
    expect(find.text('Cà phê'), findsNothing);
  });

  testWidgets('Icon theo tên cho tới khi người dùng tự chọn', (tester) async {
    final repo = await open(tester, editCustomCategory);
    final name = find.byType(TextFormField).first;
    bool selected(String key) => tester
        .widget<ChoiceChip>(
          find.ancestor(
            of: find.byTooltip(key),
            matching: find.byType(ChoiceChip),
          ),
        )
        .selected;
    await tester.enterText(name, 'Du lịch');
    await tester.pumpAndSettle();
    expect(selected('travel'), isTrue);
    await tester.ensureVisible(find.byTooltip('gift'));
    await tester.tap(find.byTooltip('gift'));
    await tester.pumpAndSettle();
    await tester.enterText(name, 'Cà phê');
    await tester.pumpAndSettle();
    expect(selected('gift'), isTrue);
    await tester.tap(find.text('Lưu danh mục'));
    await tester.pumpAndSettle();
    expect(repo.calls, ['POST /custom-categories gift']);
  });
}
