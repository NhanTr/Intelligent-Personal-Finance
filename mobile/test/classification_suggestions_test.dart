import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/classification_suggestions.dart';

class SuggestionRepository extends ApiRepository {
  SuggestionRepository() : super(onExpired: () {});
  final pending = <String, Completer<Map<String, dynamic>>>{};
  @override
  Map<String, String> get categories => {
    'food': 'Ăn uống',
    'health': 'Sức khỏe',
  };
  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) {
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
    expect(
      find.text('Theo lần bạn chọn trước cho nội dung này.'),
      findsOneWidget,
    );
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
}
