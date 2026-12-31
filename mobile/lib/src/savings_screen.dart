import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';

class SavingsScreen extends StatefulWidget {
  const SavingsScreen({required this.repository, super.key});
  final AppRepository repository;

  @override
  State<SavingsScreen> createState() => _SavingsScreenState();
}

class _SavingsScreenState extends State<SavingsScreen> {
  static const _example = [12000000, 2000000, 8000000, 4000000, 3000000];
  static const _labels = [
    'Mục tiêu',
    'Đã tiết kiệm',
    'Thu nhập mỗi tháng',
    'Chi thiết yếu mỗi tháng',
    'Chi tùy chọn mỗi tháng',
  ];
  late final _inputs = _example
      .map((amount) => TextEditingController(text: amount.toString()))
      .toList(growable: false);

  List<int>? _saved;
  bool _busy = true;
  bool _loadFailed = false;
  String? _message;

  @override
  void initState() {
    super.initState();
    _fetch();
  }

  void _setInputs(List<int> values) {
    for (var i = 0; i < _inputs.length; i++) {
      _inputs[i].text = values[i].toString();
    }
  }

  Future<void> _fetch() async {
    setState(() {
      _busy = true;
      _loadFailed = false;
      _message = null;
    });
    try {
      final budget = await widget.repository.budget();
      if (!mounted) return;
      _saved = budget;
      if (budget != null) _setInputs(budget);
    } on RequestFailure catch (error) {
      if (mounted) {
        _loadFailed = true;
        _message = error.message;
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save(List<int> amounts) async {
    if (_busy || _loadFailed) return;
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      final saved = await widget.repository.saveBudget(amounts);
      if (!mounted) return;
      _saved = saved;
      _setInputs(saved);
      _message = 'Đã lưu giả định.';
    } on RequestFailure catch (error) {
      if (mounted) _message = error.message;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    for (final input in _inputs) {
      input.dispose();
    }
    super.dispose();
  }

  void _reset() {
    setState(() {
      for (var i = 0; i < _inputs.length; i++) {
        _inputs[i].text = _example[i].toString();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final amounts = _inputs
        .map((input) => parseVnd(input.text))
        .toList(growable: false);
    final valid = amounts.every((amount) => amount != null);
    final current = widget.repository.sample && valid
        ? amounts.cast<int>()
        : _saved;
    final scenarios = current == null
        ? const <SavingsScenario>[]
        : savings(
            goal: current[0],
            saved: current[1],
            income: current[2],
            essential: current[3],
            optional: current[4],
          );

    return ScreenContent(
      title: 'Kế hoạch tiết kiệm',
      description:
          'So sánh thời gian đạt mục tiêu khi thay đổi mức chi tùy chọn.',
      children: [
        ResponsivePair(
          firstFlex: 2,
          secondFlex: 3,
          first: Panel(
            title: 'Giả định của bạn',
            icon: Icons.edit_note,
            child: Form(
              autovalidateMode: AutovalidateMode.onUserInteraction,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (var i = 0; i < _inputs.length; i++)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: TextFormField(
                        controller: _inputs[i],
                        enabled: !_busy,
                        keyboardType: TextInputType.number,
                        onChanged: (_) => setState(() {}),
                        decoration: InputDecoration(
                          labelText: _labels[i],
                          suffixText: 'VND',
                        ),
                        validator: (value) => parseVnd(value ?? '') == null
                            ? 'Nhập số nguyên VND từ 0 trở lên.'
                            : null,
                      ),
                    ),
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton.icon(
                      onPressed: _busy ? null : _reset,
                      icon: const Icon(Icons.restart_alt),
                      label: const Text('Khôi phục mẫu'),
                    ),
                  ),
                  if (!widget.repository.sample) ...[
                    FilledButton(
                      onPressed: !_busy && valid && !_loadFailed
                          ? () => _save(amounts.cast<int>())
                          : null,
                      child: Text(
                        _busy ? 'Đang xử lý…' : 'Lưu và so sánh kịch bản',
                      ),
                    ),
                    if (_loadFailed)
                      TextButton(
                        onPressed: _fetch,
                        child: const Text('Tải lại'),
                      ),
                    if (_message case final message?) Text(message),
                  ],
                ],
              ),
            ),
          ),
          second: current != null
              ? Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (!widget.repository.sample &&
                        !listEquals(_saved, amounts))
                      const Text('Đang hiển thị kết quả của giả định đã lưu.'),
                    _Comparison(scenarios: scenarios),
                  ],
                )
              : const InformationPanel(
                  title: 'Chưa thể tính kịch bản',
                  message: 'Điền và lưu đủ năm khoản tiền bằng số nguyên VND từ 0 trở lên.',
                  warning: true,
                ),
        ),
        const SizedBox(height: 16),
        const DetailPanel(
          title: 'Cách tính',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '1. Làm tròn lên chi tùy chọn sau giảm đến đồng nguyên. Ví dụ 2.700.000,9 ₫ thành 2.700.001 ₫.',
              ),
              SizedBox(height: 8),
              Text(
                '2. Tiết kiệm mỗi tháng = thu nhập − chi thiết yếu − chi tùy chọn đã làm tròn.',
              ),
              SizedBox(height: 8),
              Text(
                '3. Số tháng = số tiền còn thiếu chia cho tiết kiệm mỗi tháng, làm tròn lên.',
              ),
              SizedBox(height: 8),
              Text(
                'Đã đủ mục tiêu thì cần 0 tháng. Nếu còn thiếu và mức tiết kiệm bằng 0 hoặc âm, mục tiêu chưa thể đạt với giả định này. Kết quả chưa tính lãi suất.',
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _Comparison extends StatelessWidget {
  const _Comparison({required this.scenarios});
  final List<SavingsScenario> scenarios;

  @override
  Widget build(BuildContext context) {
    final baseline = scenarios.first.months;
    final max = scenarios
        .map((row) => row.months)
        .whereType<BigInt>()
        .fold(BigInt.zero, (max, value) => value > max ? value : max);
    return Panel(
      title: 'So sánh kịch bản',
      icon: Icons.savings_outlined,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final scenario in scenarios) ...[
            if (scenario.discount != 0) const Divider(height: 26),
            _ScenarioResult(scenario: scenario, baseline: baseline, max: max),
          ],
        ],
      ),
    );
  }
}

class _ScenarioResult extends StatelessWidget {
  const _ScenarioResult({
    required this.scenario,
    required this.baseline,
    required this.max,
  });
  final SavingsScenario scenario;
  final BigInt? baseline;
  final BigInt max;

  @override
  Widget build(BuildContext context) {
    final months = scenario.months;
    final saved = months == null || baseline == null
        ? null
        : baseline! - months;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          spacing: 14,
          runSpacing: 2,
          children: [
            Text(
              scenario.label,
              style: const TextStyle(fontWeight: FontWeight.w800),
            ),
            Text(
              months == null ? 'Chưa thể đạt' : '${digitsVnd(months)} tháng',
              style: numberStyle(
                context,
                size: months == null ? 17 : 25,
                color: SomayColor.of(context).accent,
              ),
            ),
          ],
        ),
        const SizedBox(height: 5),
        Text(
          'Chi ${money(scenario.cost)}/tháng · Tiết kiệm ${money(scenario.monthly)}/tháng',
          style: TextStyle(color: SomayColor.of(context).muted),
        ),
        if (saved != null && saved > BigInt.zero)
          Text(
            'Nhanh hơn ${digitsVnd(saved)} tháng so với giữ nguyên',
            style: TextStyle(color: SomayColor.of(context).positive),
          ),
        if (months != null && max > BigInt.zero) ...[
          const SizedBox(height: 9),
          LinearProgressIndicator(
            value: months.toDouble() / max.toDouble(),
            minHeight: 5,
            borderRadius: BorderRadius.circular(4),
            backgroundColor: SomayColor.of(context).wash,
            semanticsLabel: '${scenario.label} · ${digitsVnd(months)} tháng',
          ),
        ],
      ],
    );
  }
}
