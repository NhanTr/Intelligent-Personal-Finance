import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import 'advice.dart';
import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';

class SavingsScreen extends StatefulWidget {
  const SavingsScreen({required this.repository, this.onSaved, super.key});
  final AppRepository repository;
  final VoidCallback? onSaved;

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
  late final _inputs = [
    for (final amount in _example)
      TextEditingController(
        text: widget.repository.sample ? digitsVnd(amount) : '',
      ),
  ];

  List<int>? _saved;
  SavingsAdvice? _advice;
  bool _manual = true;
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
      final repository = widget.repository;
      final (budget, advice) = await (
        repository.budget(),
        repository is ApiRepository
            ? loadSavingsAdvice(repository)
            : Future<SavingsAdvice?>.value(),
      ).wait;
      if (!mounted) return;
      _saved = budget;
      _advice = advice;
      _manual = !(advice?.ready ?? false);
      if (budget != null) {
        _setInputs(budget);
      } else if (advice != null) {
        _inputs[1].text = '0';
        if (advice.ready) {
          final usual = advice.options.first;
          _inputs[2].text = digitsVnd(advice.income);
          _inputs[3].text = digitsVnd(usual.essential);
          _inputs[4].text = digitsVnd(usual.optional);
        }
      }
    } on ParallelWaitError {
      if (mounted) {
        _loadFailed = true;
        _message = 'Chưa tải được dữ liệu. Kiểm tra kết nối rồi thử lại.';
      }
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
      _message = _manual
          ? 'Đã lưu giả định.'
          : 'Đã đặt ngân sách tháng: ${money(BigInt.from(saved[3]) + BigInt.from(saved[4]))}.';
      widget.onSaved?.call();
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

    final advice = _advice;
    return ScreenContent(
      title: 'Kế hoạch tiết kiệm',
      description:
          'So sánh thời gian đạt mục tiêu khi thay đổi mức chi tùy chọn.',
      children: [
        if (advice != null && advice.ready)
          Align(
            alignment: Alignment.centerLeft,
            child: SegmentedButton<bool>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: false, label: Text('Theo lịch sử')),
                ButtonSegment(value: true, label: Text('Tự nhập')),
              ],
              selected: {_manual},
              onSelectionChanged: (choice) => setState(() {
                _manual = choice.single;
                _message = null;
              }),
            ),
          )
        else if (advice != null)
          InformationPanel(
            title: advice.status == 'no_income'
                ? 'Chưa thấy khoản thu nào'
                : 'Chưa đủ lịch sử để đề xuất',
            message: advice.status == 'no_income'
                ? 'Ghi khoản thu của bạn để nhận ba phương án tính từ chi tiêu thật. Trong lúc đó, bạn tự nhập số liệu bên dưới.'
                : 'Đã có ${advice.monthsUsed}/${advice.monthsRequired} tháng ghi trọn vẹn. Đủ ${advice.monthsRequired} tháng, hệ thống sẽ đưa ba phương án tính từ chi tiêu thật. Trong lúc đó, bạn tự nhập số liệu bên dưới.',
          ),
        if (!_manual && advice != null)
          ..._fromHistory(context, advice)
        else ...[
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
                                _busy
                                    ? 'Đang xử lý…'
                                    : 'Lưu và so sánh kịch bản',
                              ),
                            ),
                      secondary: [
                        if (_loadFailed)
                          OutlinedButton(
                            onPressed: _fetch,
                            child: const Text('Tải lại'),
                          ),
                        if (widget.repository.sample)
                          TextButton.icon(
                            onPressed: _busy ? null : _reset,
                            icon: const Icon(Icons.restart_alt),
                            label: const Text('Khôi phục mẫu'),
                          ),
                      ],
                    ),
                    if (_message case final message?) ...[
                      const SizedBox(height: SomayGap.field),
                      _status(context, message),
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
      ],
    );
  }

  Widget _status(BuildContext context, String message) => Text(
    message,
    style: TextStyle(
      color: _saveFailed || _loadFailed
          ? SomayColor.of(context).rose
          : SomayColor.of(context).positive,
    ),
  );

  Widget _goalField(int index, String hint) => TextFormField(
    controller: _inputs[index],
    focusNode: _focus[index],
    enabled: !_busy,
    keyboardType: TextInputType.number,
    onChanged: (_) => setState(() {}),
    decoration: InputDecoration(
      labelText: _labels[index],
      hintText: hint,
      suffixText: 'VND',
    ),
    validator: (value) =>
        value!.trim().isNotEmpty && parseGroupedVnd(value) == null
        ? 'Nhập số nguyên VND từ 0 trở lên.'
        : null,
  );

  /// Goal and saved amount; an empty field counts as 0.
  int? _goalAmount(int index) => _inputs[index].text.trim().isEmpty
      ? 0
      : parseGroupedVnd(_inputs[index].text);

  List<Widget> _fromHistory(BuildContext context, SavingsAdvice advice) {
    final goal = _goalAmount(0), saved = _goalAmount(1);
    final first = advice.firstMonth!, last = advice.lastMonth!;
    return [
      Panel(
        title: 'Bạn muốn để dành bao nhiêu?',
        icon: Icons.flag_outlined,
        child: Form(
          autovalidateMode: AutovalidateMode.onUserInteraction,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              ResponsivePair(
                first: _goalField(0, 'Ví dụ 10.000.000'),
                second: _goalField(1, '0'),
              ),
              const SizedBox(height: SomayGap.field),
              Text(
                'Thu nhập trung bình ${money(BigInt.from(advice.income))}/tháng, tính từ ${advice.monthsUsed} tháng trọn vẹn gần nhất (${first.month}/${first.year} – ${last.month}/${last.year}).',
                style: TextStyle(color: SomayColor.of(context).muted),
              ),
              if (_message case final message?) ...[
                const SizedBox(height: SomayGap.field),
                _status(context, message),
              ],
            ],
          ),
        ),
      ),
      LayoutBuilder(
        builder: (context, bounds) {
          final wide =
              bounds.maxWidth >= 960 &&
              MediaQuery.textScalerOf(context).scale(14) <= 16;
          final cards = [
            for (final option in advice.options)
              _OptionCard(
                wide: wide,
                option: option,
                income: advice.income,
                goal: goal ?? 0,
                saved: saved ?? 0,
                recommended: option.key == advice.recommended,
                applied:
                    _saved != null &&
                    goal != null &&
                    saved != null &&
                    listEquals(_saved, [
                      goal,
                      saved,
                      advice.income,
                      option.essential,
                      option.optional,
                    ]),
                apply: _busy || goal == null || saved == null
                    ? null
                    : () => _save([
                        goal,
                        saved,
                        advice.income,
                        option.essential,
                        option.optional,
                      ]),
              ),
          ];
          if (wide) {
            return IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final (i, card) in cards.indexed) ...[
                    if (i > 0) const SizedBox(width: SomayGap.block),
                    Expanded(child: card),
                  ],
                ],
              ),
            );
          }
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (final (i, card) in cards.indexed) ...[
                if (i > 0) const SizedBox(height: SomayGap.block),
                card,
              ],
            ],
          );
        },
      ),
      const DetailPanel(
        title: 'Cách tính',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '1. Giữ nguyên: mức chi trung bình của từng danh mục trong các tháng đã xét.',
            ),
            SizedBox(height: 8),
            Text(
              '2. Như tháng tiết kiệm nhất: lấy tháng thấp nhất của chính bạn cho Ăn uống, Di chuyển, Mua sắm và Giải trí, không giảm quá một nửa. Các khoản khác giữ nguyên.',
            ),
            SizedBox(height: 8),
            Text('3. Vừa sức: giảm một nửa của mức trên.'),
            SizedBox(height: 8),
            Text(
              'Số tháng = số tiền còn thiếu chia cho số để dành mỗi tháng, làm tròn lên. Chưa tính lãi suất.',
            ),
          ],
        ),
      ),
    ];
  }
}

class _OptionCard extends StatelessWidget {
  const _OptionCard({
    required this.option,
    required this.income,
    required this.goal,
    required this.wide,
    required this.saved,
    required this.recommended,
    required this.applied,
    required this.apply,
  });

  final SavingsOption option;
  final int income;
  final int goal;
  final int saved;
  final bool wide;
  final bool recommended;
  final bool applied;
  final VoidCallback? apply;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final cost = BigInt.from(option.essential) + BigInt.from(option.optional);
    final monthly = BigInt.from(income) - cost;
    final months = monthsToGoal(goal: goal, saved: saved, monthly: monthly);
    return Panel(
      blur: recommended,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            spacing: SomayGap.control,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(
                option.label,
                style: const TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w800,
                ),
              ),
              if (recommended)
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    color: palette.wash,
                    borderRadius: BorderRadius.circular(SomayRadius.card),
                  ),
                  child: Text(
                    'Đề xuất',
                    style: TextStyle(
                      color: palette.onWash,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
            ],
          ),
          if (goal > 0) ...[
            const SizedBox(height: SomayGap.control),
            Text(
              months == null ? 'Chưa thể đạt' : '${digitsVnd(months)} tháng',
              style: numberStyle(
                context,
                size: months == null ? 17 : 25,
                color: palette.accent,
              ),
            ),
          ],
          const SizedBox(height: SomayGap.control),
          Text('Chi ${money(cost)}/tháng'),
          Text(
            monthly < BigInt.zero
                ? 'Vượt thu nhập ${money(-monthly)}/tháng'
                : 'Để dành ${money(monthly)}/tháng',
            style: TextStyle(
              fontWeight: FontWeight.w700,
              color: monthly < BigInt.zero ? palette.rose : palette.positive,
            ),
          ),
          if (recommended || option.changes.isNotEmpty)
            const SizedBox(height: SomayGap.control),
          if (recommended)
            Text(
              option.key == 'balanced'
                  ? 'Đề xuất vì bạn chỉ cần giảm bằng một nửa mức đã làm được ở tháng tiết kiệm nhất.'
                  : 'Đề xuất vì đây là mức duy nhất giúp bạn để dành được mỗi tháng.',
            ),
          for (final change in option.changes)
            Padding(
              padding: const EdgeInsets.only(top: SomayGap.line),
              child: Text(
                '${change.category}: ${money(change.usual)} → ${money(change.planned)}',
                style: TextStyle(color: palette.muted),
              ),
            ),
          if (wide) const Spacer(),
          const SizedBox(height: SomayGap.field),
          Align(
            alignment: Alignment.centerLeft,
            child: applied
                ? Text(
                    'Đang áp dụng',
                    style: TextStyle(
                      color: palette.positive,
                      fontWeight: FontWeight.w700,
                    ),
                  )
                : recommended
                ? FilledButton(
                    onPressed: apply,
                    child: Text('Áp dụng “${option.label}”'),
                  )
                : OutlinedButton(
                    onPressed: apply,
                    child: Text('Áp dụng “${option.label}”'),
                  ),
          ),
        ],
      ),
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
            minHeight: 8,
            color: saved != null && saved > BigInt.zero
                ? SomayColor.of(context).positive
                : SomayColor.of(context).accent,
            borderRadius: BorderRadius.circular(4),
            backgroundColor: SomayColor.of(context).wash,
            semanticsLabel: '${scenario.label} · ${digitsVnd(months)} tháng',
          ),
        ],
      ],
    );
  }
}
