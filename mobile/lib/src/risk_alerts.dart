import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';

/// Mức do máy chủ quyết định. Ứng dụng chỉ chọn màu, biểu tượng và chữ.
enum RiskLevel {
  low('LOW', 'Thấp', Icons.check_circle_outline),
  medium('MEDIUM', 'Trung bình', Icons.info_outline),
  high('HIGH', 'Cao', Icons.warning_amber_rounded),
  critical('CRITICAL', 'Khẩn cấp', Icons.gpp_maybe_outlined);

  const RiskLevel(this.code, this.label, this.icon);
  final String code;
  final String label;
  final IconData icon;

  static RiskLevel of(Object? code) =>
      values.firstWhere((level) => level.code == code);

  Color color(BuildContext context) {
    final palette = SomayColor.of(context);
    return switch (this) {
      low => palette.positive,
      medium => palette.amber,
      high => palette.orange,
      critical => palette.rose,
    };
  }

  Color wash(BuildContext context) {
    final palette = SomayColor.of(context);
    return switch (this) {
      low => palette.positiveWash,
      medium => palette.amberWash,
      high => palette.orangeWash,
      critical => palette.roseWash,
    };
  }
}

const _legitimate = 'CONFIRMED_LEGITIMATE';
const _unauthorized = 'REPORTED_UNAUTHORIZED';
const _statuses = {
  'UNREAD': 'Chưa đọc',
  'READ': 'Đã đọc',
  _legitimate: 'Đúng là tôi',
  _unauthorized: 'Không phải tôi',
};

class RiskAlert {
  RiskAlert(Map<String, dynamic> data)
    : id = data['alert_id'] as String,
      transactionId = data['transaction_id'] as String,
      amount = data['amount_vnd'] as int,
      // Giờ Việt Nam, không phụ thuộc múi giờ của máy.
      at = DateTime.parse(
        data['timestamp'] as String,
      ).toUtc().add(const Duration(hours: 7)),
      source = [
        data['bank_name'],
        data['account_masked'],
      ].whereType<String>().join(' '),
      score = data['risk_score'] as int,
      level = RiskLevel.of(data['risk_level']),
      status = data['status'] as String,
      needsConfirmation = data['needs_confirmation'] as bool,
      monthlyBill = data['monthly_bill'] as bool,
      reasons = (data['reasons'] as List).cast<String>(),
      actions = (data['actions'] as List? ?? const []).cast<String>(),
      personalization =
          (data['assessment'] as Map?)?['personalization_reason'] as String?,
      rulesOnly =
          (data['assessment'] as Map?)?['detection_mode'] == 'rules_only';

  final String id;
  final String transactionId;
  final int amount;
  final DateTime at;
  final String source;
  final int score;
  final RiskLevel level;
  final String status;
  final bool needsConfirmation;
  final bool monthlyBill;
  final List<String> reasons;
  final List<String> actions;
  final String? personalization;
  final bool rulesOnly;

  bool get answered => status == _legitimate || status == _unauthorized;
  String get time =>
      '${at.hour.toString().padLeft(2, '0')}:${at.minute.toString().padLeft(2, '0')}'
      ' · ${dateLabel(at)}';
}

class RiskSummary {
  RiskSummary(Map<String, dynamic> data)
    : unread = data['unread_count'] as int,
      waiting = data['pending_confirmation_count'] as int,
      pending = [
        for (final row in (data['pending'] as List))
          RiskAlert(row as Map<String, dynamic>),
      ];

  final int unread;
  final int waiting;
  final List<RiskAlert> pending;
}

/// Không có gì khi máy chủ tắt tính năng hoặc là bản cũ.
Future<RiskSummary?> loadRiskSummary(ApiRepository repository) async {
  try {
    final data = await repository.bankingRequest('GET', '/risk-alerts/summary');
    return data.containsKey('unread_count') ? RiskSummary(data) : null;
  } on RequestFailure catch (error) {
    if (error.status == 404) return null;
    rethrow;
  }
}

Future<({List<RiskAlert> items, int total})> loadRiskAlerts(
  ApiRepository repository, {
  RiskLevel? level,
  String? status,
  int limit = 20,
}) async {
  final query = Uri(
    queryParameters: {
      'limit': '$limit',
      'risk_level': ?level?.code,
      'status': ?status,
    },
  ).query;
  try {
    final data = await repository.bankingRequest('GET', '/risk-alerts?$query');
    if (!data.containsKey('total')) return (items: <RiskAlert>[], total: 0);
    return (
      items: [
        for (final row in data['items'] as List)
          RiskAlert(row as Map<String, dynamic>),
      ],
      total: data['total'] as int,
    );
  } on RequestFailure catch (error) {
    if (error.status == 404) return (items: <RiskAlert>[], total: 0);
    rethrow;
  }
}

/// Số cảnh báo chưa đọc trên biểu tượng của thanh điều hướng.
class UnreadBadge extends StatelessWidget {
  const UnreadBadge({required this.count, required this.child, super.key});
  final int count;
  final Widget child;

  @override
  Widget build(BuildContext context) => count == 0
      ? child
      : Semantics(
          label: '$count cảnh báo chưa đọc',
          excludeSemantics: true,
          child: Badge(
            label: Text(count > 99 ? '99+' : '$count'),
            backgroundColor: SomayColor.of(context).rose,
            textColor: SomayColor.of(context).surface,
            child: child,
          ),
        );
}

class _LevelChip extends StatelessWidget {
  const _LevelChip(this.level);
  final RiskLevel level;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
    decoration: BoxDecoration(
      color: level.wash(context),
      borderRadius: BorderRadius.circular(SomayRadius.control),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(level.icon, size: 16, color: level.color(context)),
        const SizedBox(width: 6),
        Flexible(
          child: Text(
            'Mức ${level.label.toLowerCase()}',
            style: TextStyle(
              color: level.color(context),
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
      ],
    ),
  );
}

/// Thẻ đầu Tổng quan, chỉ hiện khi có giao dịch mức Cao hoặc Khẩn cấp đang chờ.
class RiskBanner extends StatelessWidget {
  const RiskBanner({required this.summary, required this.open, super.key});
  final RiskSummary summary;
  final ValueChanged<RiskAlert> open;

  @override
  Widget build(BuildContext context) {
    final first = summary.pending.first;
    final color = first.level.color(context);
    final more = summary.waiting - 1;
    return Semantics(
      liveRegion: true,
      container: true,
      child: Container(
        padding: const EdgeInsets.all(SomayGap.block),
        decoration: BoxDecoration(
          color: first.level.wash(context),
          borderRadius: BorderRadius.circular(SomayRadius.card),
          border: Border.all(color: color),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(first.level.icon, color: color, size: 28),
            const SizedBox(width: SomayGap.field),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    first.level == RiskLevel.critical
                        ? 'Cần kiểm tra ngay một giao dịch'
                        : 'Có giao dịch cần bạn xác nhận',
                    style: TextStyle(
                      color: color,
                      fontSize: 17,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: SomayGap.line),
                  Text(
                    '${money(first.amount)} lúc ${first.time}'
                    '${first.source.isEmpty ? '' : ' · ${first.source}'}',
                  ),
                  if (more > 0) Text('Và $more giao dịch khác đang chờ.'),
                  const SizedBox(height: SomayGap.field),
                  FilledButton(
                    onPressed: () => open(first),
                    child: const Text('Xem chi tiết'),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Mục Cảnh báo: giao dịch ngân hàng rủi ro và chi tiêu khác thói quen nằm ở
/// hai phần riêng. Chưa từng có cảnh báo ngân hàng thì chỉ còn phần chi tiêu.
class AlertsHub extends StatefulWidget {
  const AlertsHub({
    required this.repository,
    required this.summary,
    required this.revision,
    required this.onAnswered,
    required this.openLedger,
    required this.spending,
    super.key,
  });

  final AppRepository repository;
  final RiskSummary? summary;

  /// Đổi mỗi lần dữ liệu được làm mới.
  final Object revision;
  final VoidCallback onAnswered;
  final VoidCallback openLedger;
  final Widget spending;

  @override
  State<AlertsHub> createState() => AlertsHubState();
}

class AlertsHubState extends State<AlertsHub> {
  bool _any = false;
  bool? _bank;

  void showSpending() {
    setState(() => _bank = false);
  }

  @override
  void initState() {
    super.initState();
    _check();
  }

  @override
  void didUpdateWidget(AlertsHub oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!_any &&
        (!identical(oldWidget.revision, widget.revision) ||
            oldWidget.summary == null && widget.summary != null)) {
      _check();
    }
  }

  Future<void> _check() async {
    final repository = widget.repository;
    if (repository is! ApiRepository || widget.summary == null) return;
    try {
      final found = await loadRiskAlerts(repository, limit: 1);
      if (mounted && found.total > 0) setState(() => _any = true);
    } on RequestFailure {
      // Lần làm mới sau sẽ thử lại; phần chi tiêu vẫn dùng được.
    }
  }

  @override
  Widget build(BuildContext context) {
    final repository = widget.repository;
    if (!_any || repository is! ApiRepository) return widget.spending;
    final bank = _bank ?? true;
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
          child: Wrap(
            spacing: SomayGap.control,
            runSpacing: SomayGap.control,
            children: [
              ChoiceChip(
                label: const Text('Giao dịch ngân hàng'),
                selected: bank,
                onSelected: (_) => setState(() => _bank = true),
              ),
              ChoiceChip(
                label: const Text('Chi tiêu khác thói quen'),
                selected: !bank,
                onSelected: (_) => setState(() => _bank = false),
              ),
            ],
          ),
        ),
        Expanded(
          child: IndexedStack(
            index: bank ? 0 : 1,
            children: [
              RiskAlertsScreen(
                repository: repository,
                revision: widget.revision,
                onAnswered: widget.onAnswered,
                openLedger: widget.openLedger,
              ),
              widget.spending,
            ],
          ),
        ),
      ],
    );
  }
}

class RiskAlertsScreen extends StatefulWidget {
  const RiskAlertsScreen({
    required this.repository,
    required this.revision,
    required this.onAnswered,
    required this.openLedger,
    super.key,
  });

  final ApiRepository repository;
  final Object revision;
  final VoidCallback onAnswered;
  final VoidCallback openLedger;

  @override
  State<RiskAlertsScreen> createState() => _RiskAlertsScreenState();
}

class _RiskAlertsScreenState extends State<RiskAlertsScreen> {
  RiskLevel? _level;
  String? _status;
  int _limit = 20;
  late var _request = _load();

  Future<({List<RiskAlert> items, int total})> _load() => loadRiskAlerts(
    widget.repository,
    level: _level,
    status: _status,
    limit: _limit,
  );

  void _reload() => setState(() {
    // Màn hình nhận lỗi ở lần vẽ sau, nên lỗi tới sớm không bị coi là bỏ sót.
    _request = _load()..ignore();
  });

  @override
  void didUpdateWidget(RiskAlertsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.revision, widget.revision)) {
      _request = _load()..ignore();
    }
  }

  Future<void> _open(RiskAlert alert) async {
    await showRiskDetail(
      context,
      widget.repository,
      alert.id,
      openLedger: widget.openLedger,
    );
    if (!mounted) return;
    _reload();
    widget.onAnswered();
  }

  Widget _filters() => Wrap(
    spacing: SomayGap.field,
    runSpacing: SomayGap.field,
    children: [
      SizedBox(
        width: 180,
        child: DropdownButtonFormField<RiskLevel?>(
          initialValue: _level,
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Mức độ'),
          items: [
            const DropdownMenuItem(value: null, child: Text('Tất cả')),
            for (final level in [
              RiskLevel.critical,
              RiskLevel.high,
              RiskLevel.medium,
            ])
              DropdownMenuItem(value: level, child: Text(level.label)),
          ],
          onChanged: (value) {
            _level = value;
            _reload();
          },
        ),
      ),
      SizedBox(
        width: 180,
        child: DropdownButtonFormField<String?>(
          initialValue: _status,
          isExpanded: true,
          decoration: const InputDecoration(labelText: 'Trạng thái'),
          items: [
            const DropdownMenuItem(value: null, child: Text('Tất cả')),
            for (final status in _statuses.entries)
              DropdownMenuItem(value: status.key, child: Text(status.value)),
          ],
          onChanged: (value) {
            _status = value;
            _reload();
          },
        ),
      ),
    ],
  );

  @override
  Widget build(BuildContext context) => ScreenContent(
    title: 'Giao dịch ngân hàng cần kiểm tra',
    description:
        'Điểm cho biết nên xem kỹ đến mức nào, không phải khả năng tài khoản bị xâm nhập.',
    actions: ActionRow(
      secondary: [
        OutlinedButton.icon(
          onPressed: _reload,
          icon: const Icon(Icons.refresh, size: 18),
          label: const Text('Tải lại'),
        ),
      ],
    ),
    children: [
      _filters(),
      FutureBuilder(
        future: _request,
        builder: (context, snapshot) {
          // Giữ danh sách cũ trong lúc tải lại.
          final page = snapshot.data;
          if (snapshot.hasError &&
              snapshot.connectionState == ConnectionState.done) {
            return RetryPanel(retry: _reload);
          }
          if (page == null) {
            return const Center(child: CircularProgressIndicator());
          }
          if (page.items.isEmpty) {
            return const InformationPanel(
              title: 'Không có cảnh báo nào',
              message: 'Không có giao dịch ngân hàng nào khớp với lựa chọn.',
              icon: Icons.verified_user_outlined,
            );
          }
          return Panel(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final alert in page.items) _row(alert),
                if (page.total > page.items.length && _limit < 100)
                  Padding(
                    padding: const EdgeInsets.only(top: SomayGap.control),
                    child: TextButton(
                      onPressed: () {
                        _limit = (_limit + 20).clamp(20, 100);
                        _reload();
                      },
                      child: Text(
                        'Xem thêm (${page.total - page.items.length})',
                      ),
                    ),
                  ),
              ],
            ),
          );
        },
      ),
    ],
  );

  Widget _row(RiskAlert alert) => Material(
    type: MaterialType.transparency,
    child: ListTile(
      contentPadding: const EdgeInsets.symmetric(vertical: SomayGap.line),
      leading: IconTile(
        alert.level.icon,
        foreground: alert.level.color(context),
        background: alert.level.wash(context),
      ),
      title: Text(
        money(alert.amount),
        style: TextStyle(
          fontWeight: alert.status == 'UNREAD'
              ? FontWeight.w800
              : FontWeight.w600,
        ),
      ),
      subtitle: Text(
        'Mức ${alert.level.label.toLowerCase()} · ${alert.time}\n'
        '${_statuses[alert.status]}${alert.monthlyBill ? ' · Giống khoản hằng tháng' : ''}',
      ),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => _open(alert),
    ),
  );
}

Future<void> showRiskDetail(
  BuildContext context,
  ApiRepository repository,
  String id, {
  required VoidCallback openLedger,
}) => showDialog<void>(
  context: context,
  builder: (context) =>
      _RiskDetail(repository: repository, id: id, openLedger: openLedger),
);

class _RiskDetail extends StatefulWidget {
  const _RiskDetail({
    required this.repository,
    required this.id,
    required this.openLedger,
  });
  final ApiRepository repository;
  final String id;
  final VoidCallback openLedger;

  @override
  State<_RiskDetail> createState() => _RiskDetailState();
}

class _RiskDetailState extends State<_RiskDetail> {
  // Mở chi tiết cũng là đánh dấu đã đọc.
  late Future<RiskAlert> _request = _send('read');
  RiskAlert? _answered;
  bool _saving = false;
  bool _changing = false;
  String? _error;

  Future<RiskAlert> _send(String action, [Map<String, Object?>? body]) async =>
      RiskAlert(
        await widget.repository.bankingRequest(
          'POST',
          '/risk-alerts/${widget.id}/$action',
          body: body,
        ),
      );

  Future<void> _answer(RiskAlert alert, String feedback) async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    String? failure;
    try {
      final saved = await _send('feedback', {
        'feedback_type': feedback,
        'change': alert.answered,
      });
      if (!mounted) return;
      setState(() {
        _answered = saved;
        _changing = false;
      });
    } on RequestFailure catch (error) {
      failure = error.message;
    }
    if (!mounted) return;
    setState(() {
      _saving = false;
      _error = failure == null ? null : 'Chưa lưu được câu trả lời. $failure';
    });
    // Mất mạng vẫn phải xem được hướng dẫn, vì đây là lúc cần nhất.
    if (feedback == _unauthorized) {
      final ledger = await showDialog<bool>(
        context: context,
        builder: (context) => ProtectionGuide(saved: failure == null),
      );
      if (ledger == true && mounted) {
        Navigator.pop(context);
        widget.openLedger();
      }
    } else if (failure == null) {
      showNotice(context, 'Đã ghi nhận đây là giao dịch của bạn.');
    }
  }

  @override
  Widget build(BuildContext context) => Dialog(
    insetPadding: const EdgeInsets.all(SomayGap.block),
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 560),
      child: FutureBuilder(
        future: _request,
        builder: (context, snapshot) {
          final alert = _answered ?? snapshot.data;
          return SingleChildScrollView(
            padding: const EdgeInsets.all(SomayGap.section),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (alert != null)
                  ..._content(context, alert)
                else if (snapshot.hasError)
                  RetryPanel(
                    retry: () => setState(() {
                      _request = _send('read')..ignore();
                    }),
                  )
                else
                  const Center(child: CircularProgressIndicator()),
                const SizedBox(height: SomayGap.control),
                Align(
                  alignment: AlignmentDirectional.centerEnd,
                  child: TextButton(
                    onPressed: () => Navigator.pop(context),
                    child: const Text('Đóng'),
                  ),
                ),
              ],
            ),
          );
        },
      ),
    ),
  );

  List<Widget> _content(BuildContext context, RiskAlert alert) {
    final muted = TextStyle(color: SomayColor.of(context).muted);
    const strong = TextStyle(fontWeight: FontWeight.w800);
    Widget bullet(String text) => Padding(
      padding: const EdgeInsets.only(top: SomayGap.control),
      child: Text('• $text'),
    );
    return [
      Semantics(
        header: true,
        child: Text(
          'Cảnh báo giao dịch rủi ro',
          style: Theme.of(
            context,
          ).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w800),
        ),
      ),
      const SizedBox(height: SomayGap.field),
      Wrap(
        spacing: SomayGap.field,
        runSpacing: SomayGap.control,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          _LevelChip(alert.level),
          Text('Điểm rủi ro ${alert.score}/100'),
        ],
      ),
      const SizedBox(height: SomayGap.field),
      Text(money(alert.amount), style: numberStyle(context, size: 30)),
      Text(
        [alert.time, if (alert.source.isNotEmpty) alert.source].join(' · '),
        style: muted,
      ),
      const SizedBox(height: SomayGap.block),
      const Text('Vì sao có cảnh báo này?', style: strong),
      for (final reason in alert.reasons) bullet(reason),
      if (alert.monthlyBill) bullet('Giống khoản hằng tháng của bạn.'),
      if (alert.personalization case final reason?) bullet(reason),
      if (alert.rulesOnly)
        Padding(
          padding: const EdgeInsets.only(top: SomayGap.control),
          child: Text(
            'Lần này chưa so được với thói quen chi tiêu của bạn.',
            style: muted,
          ),
        ),
      const SizedBox(height: SomayGap.block),
      const Text('Bạn nên làm gì?', style: strong),
      for (final action in alert.actions) bullet(action),
      const SizedBox(height: SomayGap.section),
      if (_error case final error?)
        Padding(
          padding: const EdgeInsets.only(bottom: SomayGap.field),
          child: Text(
            error,
            style: TextStyle(color: SomayColor.of(context).rose),
          ),
        ),
      if (alert.answered && !_changing)
        ..._done(context, alert)
      else ...[
        const Text('Bạn có thực hiện giao dịch này không?', style: strong),
        const SizedBox(height: SomayGap.field),
        Wrap(
          spacing: SomayGap.field,
          runSpacing: SomayGap.control,
          children: [
            FilledButton(
              onPressed: _saving ? null : () => _answer(alert, _legitimate),
              child: const Text('Đúng là tôi'),
            ),
            OutlinedButton(
              style: OutlinedButton.styleFrom(
                foregroundColor: SomayColor.of(context).rose,
              ),
              onPressed: _saving ? null : () => _answer(alert, _unauthorized),
              child: const Text('Không phải tôi'),
            ),
          ],
        ),
      ],
    ];
  }

  List<Widget> _done(BuildContext context, RiskAlert alert) => [
    Text(
      alert.status == _legitimate
          ? 'Bạn đã xác nhận đây là giao dịch của mình.'
          : 'Bạn đã báo không thực hiện giao dịch này.',
      style: const TextStyle(fontWeight: FontWeight.w800),
    ),
    const SizedBox(height: SomayGap.field),
    Wrap(
      spacing: SomayGap.field,
      runSpacing: SomayGap.control,
      children: [
        if (alert.status == _unauthorized)
          FilledButton(
            onPressed: () => showDialog<void>(
              context: context,
              builder: (context) => const ProtectionGuide(saved: true),
            ),
            child: const Text('Xem hướng dẫn bảo vệ tài khoản'),
          ),
        TextButton(
          onPressed: () => setState(() => _changing = true),
          child: const Text('Đổi câu trả lời'),
        ),
      ],
    ),
  ];
}

/// Năm bước khi người dùng nói không thực hiện giao dịch. Không có số điện
/// thoại hay đường dẫn nào, vì ứng dụng không xác minh được chúng.
class ProtectionGuide extends StatefulWidget {
  const ProtectionGuide({required this.saved, super.key});
  final bool saved;

  static const steps = [
    'Mở ứng dụng ngân hàng chính thức.',
    'Khóa dịch vụ ngân hàng điện tử hoặc thẻ liên quan nếu ngân hàng hỗ trợ.',
    'Liên hệ ngân hàng qua kênh chính thức để báo cáo.',
    'Kiểm tra các giao dịch gần đây.',
    'Không cung cấp mật khẩu, OTP hoặc mã PIN cho người khác.',
  ];

  @override
  State<ProtectionGuide> createState() => _ProtectionGuideState();
}

class _ProtectionGuideState extends State<ProtectionGuide> {
  bool _more = false;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    return AlertDialog(
      icon: Icon(Icons.gpp_maybe_outlined, color: palette.rose, size: 36),
      title: const Text('Bảo vệ tài khoản ngay'),
      content: SizedBox(
        width: 480,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                'Bạn vừa xác nhận không thực hiện giao dịch này. Hãy nhanh chóng kiểm tra và bảo vệ tài khoản ngân hàng.',
              ),
              const SizedBox(height: SomayGap.field),
              for (final (index, step) in ProtectionGuide.steps.indexed)
                Padding(
                  padding: const EdgeInsets.only(bottom: SomayGap.control),
                  child: Text('${index + 1}. $step'),
                ),
              if (_more)
                const Text(
                  'Dùng số điện thoại in sau thẻ hoặc trong ứng dụng ngân hàng, không dùng số trong tin nhắn lạ. '
                  'Ghi lại giờ gọi và mã giao dịch. Đổi mật khẩu sau khi ngân hàng đã khóa dịch vụ.',
                )
              else
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: TextButton(
                    onPressed: () => setState(() => _more = true),
                    child: const Text('Xem hướng dẫn bảo vệ tài khoản'),
                  ),
                ),
              const SizedBox(height: SomayGap.control),
              Text(
                'Sổ Mây không thể khóa tài khoản thay bạn.'
                '${widget.saved ? '' : ' Câu trả lời chưa lưu được, hãy thử lại khi có mạng.'}',
                style: TextStyle(color: palette.muted),
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context, true),
          child: const Text('Xem giao dịch liên quan'),
        ),
        FilledButton(
          onPressed: () => Navigator.pop(context, false),
          child: const Text('Đã hiểu'),
        ),
      ],
    );
  }
}
