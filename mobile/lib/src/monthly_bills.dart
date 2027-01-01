import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';

/// A monthly payment the server found in the owner's own ledger.
class MonthlyBill {
  MonthlyBill(Map<String, dynamic> data, Map<String, String> categories)
    : id = data['transaction_id'] as String,
      category = categories[data['category']] ?? 'Khác',
      label = data['label'] as String,
      amount = data['amount_vnd'] as int,
      payments = data['payments'] as int,
      nextDate = DateTime.parse('${data['next_date']}T00:00:00Z'),
      status = data['status'] as String;

  final String id;
  final String category;
  final String label;
  final int amount;
  final int payments;
  final DateTime nextDate;
  final String status;

  String get title => label.isEmpty ? category : label;
  bool get dismissed => status == 'dismissed';
}

Future<List<MonthlyBill>> loadMonthlyBills(ApiRepository repository) async =>
    _bills(repository, await repository.bankingRequest('GET', '/recurring'));

Future<List<MonthlyBill>> decideMonthlyBill(
  ApiRepository repository,
  MonthlyBill bill, {
  required bool confirmed,
}) async => _bills(
  repository,
  await repository.bankingRequest(
    'PUT',
    '/recurring/${Uri.encodeComponent(bill.id)}',
    body: {'status': confirmed ? 'confirmed' : 'dismissed'},
  ),
);

List<MonthlyBill> _bills(ApiRepository repository, Map<String, dynamic> data) =>
    [
      for (final item in (data['items'] as List).cast<Map<String, dynamic>>())
        MonthlyBill(item, repository.categories),
    ];

class MonthlyBillsPanel extends StatefulWidget {
  const MonthlyBillsPanel({
    required this.repository,
    required this.onChanged,
    super.key,
  });
  final ApiRepository repository;

  /// Alerts are grouped by these answers, so the caller loads them again.
  final VoidCallback onChanged;

  @override
  State<MonthlyBillsPanel> createState() => _MonthlyBillsPanelState();
}

class _MonthlyBillsPanelState extends State<MonthlyBillsPanel> {
  List<MonthlyBill>? _bills;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() => _run(() => loadMonthlyBills(widget.repository));

  Future<bool> _run(Future<List<MonthlyBill>> Function() request) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final bills = await request();
      if (!mounted) return false;
      setState(() => _bills = bills);
      return true;
    } on RequestFailure catch (error) {
      if (mounted) setState(() => _error = error.message);
      return false;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _decide(MonthlyBill bill, bool confirmed) async {
    final saved = await _run(
      () => decideMonthlyBill(widget.repository, bill, confirmed: confirmed),
    );
    if (!mounted) return;
    if (!saved) {
      showNotice(context, _error ?? 'Chưa lưu được. Hãy thử lại.');
      return;
    }
    showNotice(
      context,
      confirmed
          ? 'Đã ghi nhớ khoản định kỳ.'
          : 'Đã bỏ khỏi khoản định kỳ. Các lần chi này sẽ được xét như bình thường.',
    );
    widget.onChanged();
  }

  @override
  Widget build(BuildContext context) {
    final bills = _bills;
    return Panel(
      title: 'Khoản định kỳ',
      icon: Icons.event_repeat_outlined,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              if (bills != null) Text('${bills.length} khoản trong danh sách'),
              const ExplanationButton(
                label: 'Cách nhận biết',
                body: Text(
                  'Sổ Mây tìm các khoản có nội dung tương tự lặp lại hằng tháng. Bạn có thể xác nhận hoặc loại bỏ từng khoản.',
                ),
              ),
            ],
          ),
          if (bills == null && _error != null)
            RetryPanel(retry: _load)
          else if (bills == null)
            const Center(child: CircularProgressIndicator())
          else if (bills.isEmpty)
            const Text(
              'Chưa thấy khoản nào lặp lại hằng tháng. Hệ thống cần ít nhất hai tháng ghi chép.',
            )
          else
            for (final (index, bill) in bills.indexed) ...[
              if (index > 0) const Divider(height: 24),
              _row(context, bill),
            ],
        ],
      ),
    );
  }

  Widget _row(BuildContext context, MonthlyBill bill) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Wrap(
        alignment: WrapAlignment.spaceBetween,
        spacing: SomayGap.field,
        children: [
          Text(bill.title, style: const TextStyle(fontWeight: FontWeight.w700)),
          Text(
            money(bill.amount),
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
        ],
      ),
      const SizedBox(height: SomayGap.line),
      Text(
        '${bill.category} · đã trả ${bill.payments} lần · lần tới khoảng ${dateLabel(bill.nextDate)}',
        style: TextStyle(color: SomayColor.of(context).muted),
      ),
      Text(
        switch (bill.status) {
          'confirmed' => 'Bạn đã xác nhận',
          'dismissed' => 'Bạn đã bỏ qua',
          'suggested' => 'Cần xác nhận · Có phải khoản định kỳ không?',
          _ => 'Hệ thống tự nhận diện',
        },
        style: TextStyle(
          color: bill.status == 'suggested'
              ? SomayColor.of(context).amber
              : SomayColor.of(context).muted,
          fontWeight: bill.status == 'suggested'
              ? FontWeight.w700
              : FontWeight.w400,
        ),
      ),
      const SizedBox(height: SomayGap.control),
      Wrap(
        spacing: SomayGap.control,
        runSpacing: SomayGap.control,
        children: [
          if (bill.status != 'confirmed')
            OutlinedButton(
              onPressed: _busy ? null : () => _decide(bill, true),
              child: Text(
                bill.dismissed ? 'Đây là khoản định kỳ' : 'Đúng, hằng tháng',
              ),
            ),
          if (!bill.dismissed)
            TextButton(
              onPressed: _busy ? null : () => _decide(bill, false),
              child: const Text('Không phải'),
            ),
        ],
      ),
    ],
  );
}
