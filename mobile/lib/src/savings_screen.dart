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
      .map((amount) => TextEditingController(text: digitsVnd(amount)))
      .toList(growable: false);

  List<int>? _saved;
  bool _busy = true;
  bool _loadFailed = false;
  bool _saveFailed = false;
  String? _message;

  late final _focus = [
    for (final input in _inputs) FocusNode()..addListener(() => _group(input)),
  ];

  @override
  void initState() {
    super.initState();
    _fetch();
  }

  /// Thêm dấu chấm phân cách nghìn khi rời ô, không đổi chữ lúc đang gõ.
  void _group(TextEditingController input) {
    if (_focus[_inputs.indexOf(input)].hasFocus) return;
    final amount = parseGroupedVnd(input.text);
    if (amount != null && input.text != digitsVnd(amount)) {
      input.text = digitsVnd(amount);
    }
  }

  void _setInputs(List<int> values) {
    for (var i = 0; i < _inputs.length; i++) {
      _inputs[i].text = digitsVnd(values[i]);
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
      _saveFailed = false;
      _message = null;
    });
    try {
      final saved = await widget.repository.saveBudget(amounts);
      if (!mounted) return;
      _saved = saved;
      _setInputs(saved);
      _message = 'Đã lưu giả định.';
    } on RequestFailure catch (error) {
      if (mounted) {
        _saveFailed = true;
        _message = error.message;
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    for (final input in _inputs) {
      input.dispose();
    }
    for (final node in _focus) {
      node.dispose();
    }
    super.dispose();
  }

  void _reset() {
    setState(() => _setInputs(_example));
  }

  @override
  Widget build(BuildContext context) {
    final amounts = _inputs
        .map((input) => parseGroupedVnd(input.text))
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
                        focusNode: _focus[i],
                        enabled: !_busy,
                        keyboardType: TextInputType.number,
                        onChanged: (_) => setState(() {}),
                        decoration: InputDecoration(
                          labelText: _labels[i],
                          suffixText: 'VND',
                        ),
                        validator: (value) =>
                            parseGroupedVnd(value ?? '') == null
                            ? 'Nhập số nguyên VND từ 0 trở lên.'
                            : null,
                      ),
                    ),
                  const SizedBox(height: SomayGap.line),
                  ActionRow(
                    primary: widget.repository.sample
                        ? null
                        : FilledButton(
                            onPressed: !_busy && valid && !_loadFailed
                                ? () => _save(amounts.cast<int>())
                                : null,
                            child: Text(
                              _busy ? 'Đang xử lý…' : 'Lưu và so sánh kịch bản',
                            ),
                          ),
                    secondary: [
                      if (_loadFailed)
                        OutlinedButton(
                          onPressed: _fetch,
                          child: const Text('Tải lại'),
                        ),
                      TextButton.icon(
                        onPressed: _busy ? null : _reset,
                        icon: const Icon(Icons.restart_alt),
                        label: const Text('Khôi phục mẫu'),
                      ),
                    ],
                  ),
                  if (_message case final message?) ...[
                    const SizedBox(height: SomayGap.field),
                    Text(
                      message,
                      style: TextStyle(
                        color: _saveFailed || _loadFailed
                            ? SomayColor.of(context).rose
                            : SomayColor.of(context).positive,
                      ),
                    ),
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
                        !listEquals(_saved, amounts)) ...[
                      const Text(
                        'Bạn đã đổi số liệu. Bấm “Lưu và so sánh kịch bản” để cập nhật kết quả.',
                      ),
                      const SizedBox(height: SomayGap.control),
                    ],
                    _Comparison(scenarios: scenarios),
                  ],
                )
              : const InformationPanel(
                  title: 'Chưa thể tính kịch bản',
                  message:
                      'Điền đủ năm khoản tiền rồi bấm “Lưu và so sánh kịch bản”.',
                  warning: true,
                ),
        ),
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
            if (scenario.discount != 0)
              const Divider(height: SomayGap.section + 8),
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
        const SizedBox(height: SomayGap.line),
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
          const SizedBox(height: SomayGap.control),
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
