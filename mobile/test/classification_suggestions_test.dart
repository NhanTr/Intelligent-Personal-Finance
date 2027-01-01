import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/category_manager.dart';
import 'package:so_may/src/classification_suggestions.dart';

class SuggestionRepository extends ApiRepository {
  SuggestionRepository() : super(onExpired: () {});
  final pending = <String, Completer<Map<String, dynamic>>>{};
  @override
  Map<String, String> get categories => {
    'food': 'Ăn uống',
    'health': 'Sức khỏe',
    'transfer': 'Chuyển nội bộ',
  };
  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) {
    if (path == '/custom-categories')
      return Future.value({'items': <Map<String, dynamic>>[]});
    final key = body?['content'] as String? ?? path;
    return (pending[key] = Completer<Map<String, dynamic>>()).future;
  }
}

Map<String, dynamic> result(String category) => {
  'category': category,
  'source': 'svm',
  'needs_review': false,
  'model_version': 'test',
  'candidates': [
    {'category': category, 'score': 1.2},
  ],
};

void main() {
  testWidgets('Debounce and late response cannot replace current content', (
    tester,
  ) async {
    final repo = SuggestionRepository();
    Map<String, dynamic>? selected;
    Widget screen(String text) => MaterialApp(
      home: Scaffold(
        body: ClassificationSuggestions(
          repository: repo,
          kind: 'expense',
          content: text,
          onSelected: (value) => selected = value,
        ),
      ),
    );
    await tester.pumpWidget(screen('old'));
    await tester.pump(const Duration(milliseconds: 399));
    expect(repo.pending, isEmpty);
    await tester.pump(const Duration(milliseconds: 2));
    expect(repo.pending.containsKey('old'), isTrue);
    await tester.pumpWidget(screen('new'));
    await tester.pump(const Duration(milliseconds: 401));
    repo.pending['new']!.complete(result('health'));
    await tester.pumpAndSettle();
    repo.pending['old']!.complete(result('food'));
    await tester.pumpAndSettle();
    expect(find.text('Danh mục đề xuất: Sức khỏe'), findsOneWidget);
    expect(find.text('Ăn uống'), findsNothing);
    expect(selected, isNull);
    await tester.tap(find.widgetWithText(ActionChip, 'Sức khỏe'));
    expect(selected?['category'], 'health');
  });

  testWidgets('Danh mục tự tạo hiện đúng tên và được chọn đúng mã', (
    tester,
  ) async {
    final repo = SuggestionRepository();
    Map<String, dynamic>? selected;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ClassificationSuggestions(
            repository: repo,
            kind: 'expense',
            content: 'nuoc lavie',
            onSelected: (value) => selected = value,
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 401));
    repo.pending['nuoc lavie']!.complete({
      'category': 'food',
      'source': 'svm',
      'needs_review': true,
      'reason': 'similar_category_name',
      'candidates': [
        {
          'category': 'food',
          'score': 0,
          'custom_category_id': 'mine',
          'custom_category_name': 'Nước uống',
        },
        {'category': 'food', 'score': .2},
      ],
    });
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ActionChip, 'Nước uống'));
    expect(selected?['category_id'], 'mine');
    expect(selected?['name'], 'Nước uống');
    await tester.tap(find.widgetWithText(ActionChip, 'Ăn uống'));
    expect(selected?['category_id'], isNull);
  });

  testWidgets('A remembered choice says where it came from', (tester) async {
    final repo = SuggestionRepository();
    Map<String, dynamic>? selected;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ClassificationSuggestions(
            repository: repo,
            kind: 'expense',
            content: 'cà phê',
            onSelected: (value) => selected = value,
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 401));
    repo.pending['cà phê']!.complete({
      'category': 'food',
      'source': 'memory',
      'needs_review': false,
      'reason': 'past_choice',
      'custom_category_id': 'mine',
      'candidates': [],
    });
    await tester.pumpAndSettle();
    final reason = find.text('Theo lần bạn chọn trước cho nội dung này.');
    expect(reason, findsNothing);
    await tester.tap(find.text('Cách phân loại'));
    await tester.pumpAndSettle();
    expect(reason, findsOneWidget);
    await tester.tap(find.byTooltip('Đóng'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ActionChip, 'Ăn uống'));
    expect(selected?['category_id'], 'mine');
  });

  testWidgets(
    'Empty input clears suggestions and dispose cancels pending request',
    (tester) async {
      final repo = SuggestionRepository();
      Widget screen(String text) => MaterialApp(
        home: Scaffold(
          body: ClassificationSuggestions(
            repository: repo,
            kind: 'income',
            content: text,
            onSelected: (_) {},
          ),
        ),
      );
      await tester.pumpWidget(screen('old'));
      await tester.pumpWidget(screen(''));
      await tester.pump(const Duration(milliseconds: 500));
      expect(repo.pending, isEmpty);
      expect(
        find.text('Nhập nội dung để nhận gợi ý danh mục.'),
        findsOneWidget,
      );
      await tester.pumpWidget(screen('new'));
      await tester.pump(const Duration(milliseconds: 401));
      await tester.pumpWidget(const SizedBox());
      repo.pending['new']!.complete(result('food'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('A bank line says why in words the owner can check', (
    tester,
  ) async {
    final cases = {
      ('wallet_topup', 'rule', 'transfer', 'expense'):
          'Nạp tiền vào ví điện tử, chưa phải chi tiêu.',
      ('past_choice_party', 'memory', 'food', 'expense'):
          'Theo lần bạn chọn trước cho người nhận này.',
      ('past_choice_party', 'memory', 'food', 'income'):
          'Theo lần bạn chọn trước cho người gửi này.',
      ('unclear_purpose', 'default', 'other', 'expense'):
          'Nội dung không nói rõ khoản này dùng vào việc gì.',
    };
    for (final MapEntry(key: (reason, source, category, kind), value: text)
        in cases.entries) {
      final repo = SuggestionRepository();
      Map<String, dynamic>? selected;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ClassificationSuggestions(
              key: ValueKey('$reason$kind'),
              repository: repo,
              kind: kind,
              content: 'dong ngan hang',
              transactionId: 'bank-1',
              onSelected: (value) => selected = value,
            ),
          ),
        ),
      );
      await tester.pump(const Duration(milliseconds: 401));
      repo.pending['/transactions/bank-1/classification']!.complete({
        'category': category,
        'source': source,
        'needs_review': source == 'default',
        'reason': reason,
        'candidates': [],
      });
      await tester.pumpAndSettle();
      expect(find.text(text), findsNothing);
      await tester.tap(find.text('Cách phân loại'));
      await tester.pumpAndSettle();
      expect(find.text(text), findsOneWidget, reason: reason);
      await tester.tap(find.byTooltip('Đóng'));
      await tester.pumpAndSettle();
      if (category == 'transfer') {
        await tester.tap(find.widgetWithText(ActionChip, 'Chuyển nội bộ'));
        expect(selected?['category'], 'transfer');
      }
    }
  });

  testWidgets('Only a bank line can be filed as moved money', (tester) async {
    for (final bank in [true, false]) {
      final repo = SuggestionRepository();
      await tester.pumpWidget(
        MaterialApp(
          key: ValueKey(bank),
          home: Scaffold(
            body: Builder(
              builder: (context) => TextButton(
                onPressed: () =>
                    chooseLedgerCategory(context, repo, 'expense', bank: bank),
                child: const Text('mở'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('mở'));
      await tester.pumpAndSettle();
      expect(
        find.widgetWithText(ListTile, 'Chuyển nội bộ'),
        bank ? findsOneWidget : findsNothing,
      );
      expect(find.widgetWithText(ListTile, 'Ăn uống'), findsOneWidget);
    }
  });
}
