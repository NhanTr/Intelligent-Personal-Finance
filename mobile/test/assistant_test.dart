import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:so_may/src/app_repository.dart';
import 'package:so_may/src/assistant.dart';
import 'package:so_may/src/design.dart';
import 'package:so_may/src/finance.dart';

const choices = [
  {'meaning': 'left', 'label': 'Xem còn được tiêu bao nhiêu'},
  {'meaning': 'balance', 'label': 'Xem số dư các ví'},
  {'meaning': 'forecast', 'label': 'Dự báo chi tiêu sắp tới'},
  {'meaning': 'other', 'label': 'Chuyện khác'},
];
const draft = {
  'question_id': 1,
  'status': 'draft',
  'meaning': 'expense',
  'understood_as': 'Ghi một khoản chi',
  'title': 'Kiểm tra rồi bấm Lưu',
  'draft': {
    'type': 'expense',
    'amount_vnd': 45000,
    'timestamp': '2027-01-01T12:00:00+07:00',
    'note': 'Ăn bún',
  },
  'choices': choices,
};
const unsure = {
  'question_id': 7,
  'status': 'choose',
  'title': 'Ý bạn là…?',
  'choices': choices,
};
const answer = {
  'question_id': 7,
  'status': 'answer',
  'meaning': 'left',
  'understood_as': 'Xem còn được tiêu bao nhiêu',
  'learned': true,
  'title': 'Còn 2.000.000 ₫, mỗi ngày nên tối đa 100.000 ₫',
  'message': 'Tính cho 20 ngày còn lại của tháng, khả năng vượt khoảng 45%.',
  'warning': true,
  'open': 'forecast',
  'facts': [
    {
      'label': 'Khoản định kỳ sắp tới, đã tính cả tiền nhà',
      'value': '4.067.000 ₫',
    },
  ],
  'choices': choices,
};

class ChatRepository extends ApiRepository {
  ChatRepository(this.replies) : super(onExpired: () {});
  final List<Map<String, dynamic>?> replies;
  final asked = <Map<String, Object?>>[];

  @override
  Map<String, String> get categories => const {'food': 'Ăn uống'};

  @override
  Future<Map<String, dynamic>> bankingRequest(
    String method,
    String path, {
    Map<String, Object?>? body,
  }) async {
    if (path == '/classification/preview') {
      return {'category': 'food', 'needs_review': false};
    }
    asked.add(body!);
    return replies.removeAt(0) ?? (throw RequestFailure('Mất kết nối.'));
  }
}

void main() {
  late List<(Entry, bool)> recorded;
  late List<String> opened;

  Future<ChatRepository> show(
    WidgetTester tester,
    List<Map<String, dynamic>?> replies, {
    double width = 390,
    double text = 1,
    Brightness brightness = Brightness.light,
  }) async {
    recorded = [];
    opened = [];
    final repository = ChatRepository(replies);
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = Size(width, 1400);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: somayTheme(brightness: brightness),
        home: MediaQuery(
          data: MediaQueryData(
            size: Size(width, 1400),
            textScaler: TextScaler.linear(text),
          ),
          child: Scaffold(
            body: SingleChildScrollView(
              child: AssistantCard(
                repository: repository,
                open: opened.add,
                record: (entry, {required edit}) async {
                  recorded.add((entry, edit));
                  return true;
                },
              ),
            ),
          ),
        ),
      ),
    );
    return repository;
  }

  Future<void> type(WidgetTester tester, String text) async {
    await tester.enterText(find.byType(TextField), text);
    await tester.testTextInput.receiveAction(TextInputAction.send);
    await tester.pumpAndSettle();
  }

  testWidgets('Khoản chi chỉ được ghi sau khi bấm Lưu', (tester) async {
    await show(tester, [draft]);
    await type(tester, 'trưa nay ăn bún 45k');
    for (final text in ['45.000 ₫', 'Ăn bún', 'Ăn uống', '01/01/2027']) {
      expect(find.text(text), findsOneWidget, reason: text);
    }
    expect(recorded, isEmpty);
    await tester.tap(find.text('Lưu'));
    await tester.pumpAndSettle();
    final (entry, edit) = recorded.single;
    expect((entry.amount, entry.note, edit), (45000, 'Ăn bún', false));
    expect(entry.classificationMode, 'auto');
    expect(find.text('Đã ghi vào sổ'), findsOneWidget);
    expect(find.text('Lưu'), findsNothing);
  });

  testWidgets('Không chắc thì hỏi lại, lựa chọn được gửi về để học', (
    tester,
  ) async {
    final repository = await show(tester, [unsure, answer]);
    await type(tester, 'sắp cháy túi chưa');
    expect(find.text('Ý bạn là…?'), findsOneWidget);
    expect(find.byType(OutlinedButton), findsNWidgets(3));
    await tester.tap(find.text('Ý khác'));
    await tester.pump();
    expect(find.text('Chuyện khác'), findsOneWidget);
    await tester.tap(find.text('Xem còn được tiêu bao nhiêu'));
    await tester.pumpAndSettle();
    expect(repository.asked.last, {
      'text': 'sắp cháy túi chưa',
      'meaning': 'left',
      'question_id': 7,
    });
    expect(find.textContaining('Nhờ câu bạn đã chỉ'), findsOneWidget);
    await tester.tap(find.text('Xem chi tiết'));
    expect(opened, ['forecast']);
    await tester.tap(find.text('Không phải ý này'));
    await tester.pump();
    // The reading that was just rejected is not offered again.
    expect(find.text('Xem còn được tiêu bao nhiêu'), findsNothing);
  });

  testWidgets('Lỗi mạng giữ nguyên câu đã gõ', (tester) async {
    await show(tester, [null]);
    await type(tester, 'số dư');
    expect(find.text('Mất kết nối.'), findsOneWidget);
    expect(find.text('số dư'), findsOneWidget);
  });

  for (final width in [320.0, 390.0, 1360.0]) {
    for (final brightness in Brightness.values) {
      testWidgets('Thẻ vừa màn $width ${brightness.name}, chữ 200%', (
        tester,
      ) async {
        await show(
          tester,
          [draft, unsure, answer],
          width: width,
          text: 2,
          brightness: brightness,
        );
        for (final text in ['ăn bún 45k', 'sắp cháy túi chưa', 'còn nhiêu']) {
          await type(tester, text);
          expect(tester.takeException(), isNull);
        }
      });
    }
  }
}
