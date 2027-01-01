import 'dart:async';

import 'package:url_launcher/url_launcher.dart';

import 'package:flutter/material.dart';

import 'app_repository.dart';
import 'bank_link_flow.dart';
import 'design.dart';
import 'finance.dart';
import 'learning.dart';
import 'moment_field.dart';

class BalancePanel extends StatelessWidget {
  const BalancePanel({required this.data, super.key});
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) => Panel(
    blur: true,
    title: 'Tiền đang theo dõi',
    icon: Icons.account_balance_wallet_outlined,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        AmountSummary(
          items: [
            for (final (label, key) in const [
              ('Tổng tiền', 'total_vnd'),
              ('Tiền mặt', 'cash_vnd'),
              ('Ngân hàng', 'bank_vnd'),
            ])
              (
                label: label,
                value: data[key] == null
                    ? 'Chưa xác định'
                    : money(data[key] as int),
                color: key == 'total_vnd'
                    ? SomayColor.of(context).accent
                    : null,
              ),
          ],
        ),
        const SizedBox(height: SomayGap.field),
        Text(
          data['complete'] == true
              ? 'Tính từ số dư bạn đã xác nhận và các giao dịch sau đó.'
              : 'Chưa đủ dữ liệu. Mở Ví để xác nhận số dư hoặc chờ đồng bộ xong.',
          style: TextStyle(color: SomayColor.of(context).muted),
        ),
      ],
    ),
  );
}

class BankingScreen extends StatefulWidget {
  const BankingScreen({
    required this.repository,
    required this.onChange,
    this.onDone,
    this.setup = false,
    this.settingsOnly = false,
    super.key,
  });
  final AppRepository repository;
  final VoidCallback onChange;
  final VoidCallback? onDone;
  final bool setup;
  final bool settingsOnly;

  @override
  State<BankingScreen> createState() => _BankingScreenState();
}

class _BankingScreenState extends State<BankingScreen>
    with WidgetsBindingObserver {
  ApiRepository? get api => widget.repository is ApiRepository
      ? widget.repository as ApiRepository
      : null;
  bool get _personal =>
      api?.isDemo == false && api?.authConfig['mode'] != 'demo';
  final _url = TextEditingController();
  Map<String, dynamic>? _balances;
  Map<String, dynamic>? _connection;
  List<Map<String, dynamic>> _suggestions = [];
  bool _busy = false;
  int _step = 0;
  bool _stepRestored = false;
  bool _bankFlow = false;
  bool _bankFinished = false;
  bool _manageAdvanced = false;
  bool _advanced = false;
  String? _syncMessage;
  Map<String, dynamic> _onboarding = {};
  bool _loading = false;
  String? _error;
  String? _secret;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    if (widget.settingsOnly) return;
    WidgetsBinding.instance.addObserver(this);
    _load();
    _timer = Timer.periodic(const Duration(seconds: 15), (_) {
      if (!_busy &&
          WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed)
        _load();
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _load();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    _url.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final repo = api;
    if (repo == null || widget.settingsOnly || _loading) return;
    _loading = true;
    try {
      final responses = await Future.wait([
        repo.bankingRequest('GET', '/balances'),
        _personal
            ? repo.bankingRequest('GET', '/integrations/sepay')
            : Future.value(<String, dynamic>{'connection': null}),
        _manageAdvanced
            ? repo.bankingRequest('GET', '/transfers/suggestions')
            : Future.value(<String, dynamic>{'items': []}),
        repo.bankingRequest('GET', '/onboarding'),
      ]);
      if (!mounted) return;
      setState(() {
        _onboarding = responses[3];
        repo.onboarding = responses[3];
        _balances = responses[0];
        _connection = responses[1]['connection'] as Map<String, dynamic>?;
        _suggestions = (responses[2]['items'] as List)
            .cast<Map<String, dynamic>>();
        if (_connection?['status'] != 'active') {
          _secret = null;
          _advanced = false;
          _syncMessage = null;
        } else if (bankSetupComplete(_connection) ||
            _connection?['last_error'] != null) {
          _syncMessage = null;
        }
        _error = null;
        if (widget.setup && !_stepRestored) {
          _stepRestored = true;
          final mode = _onboarding['tracking_mode'];
          final bank = mode == 'bank' || mode == 'both';
          final wallets = (_balances?['items'] as List? ?? []).cast<Map>();
          final accounts = (_connection?['accounts'] as List? ?? [])
              .cast<Map>();
          _step = mode == null
              ? 0
              : _onboarding['complete'] == true
              ? 4
              : ((mode == 'cash' || mode == 'both') &&
                        !wallets.any((w) => w['kind'] == 'cash')) ||
                    (bank && _connection?['status'] != 'active')
              ? 1
              : bank && !accounts.any((a) => a['selected'] == true)
              ? 2
              : wallets.any((w) => w['opening_at'] == null)
              ? 3
              : 4;
        }
      });
    } on RequestFailure catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      _loading = false;
    }
  }

  Future<void> _write(Future<void> Function(ApiRepository) action) async {
    final repo = api;
    if (repo == null || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action(repo);
      await _load();
      widget.onChange();
    } on RequestFailure catch (error) {
      if (mounted)
        setState(() {
          _syncMessage = null;
          _error = error.message;
        });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _chooseMode(String? mode, {bool dismiss = false}) async {
    await _write((repo) async {
      await repo.bankingRequest(
        'PUT',
        '/onboarding',
        body: {'tracking_mode': mode, 'dismissed': dismiss},
      );
      await repo.refreshOnboarding();
      if (dismiss) widget.onDone?.call();
      if (!dismiss && mounted)
        setState(() {
          _step = 1;
          _bankFinished = false;
        });
    });
  }

  Future<void> _openBankFlow() async {
    if (_connection?['status'] == 'active') {
      setState(() => _bankFlow = true);
      return;
    }
    await _write((repo) async {
      final hasCash = (_balances?['items'] as List? ?? []).cast<Map>().any(
        (w) => w['kind'] == 'cash',
      );
      await repo.bankingRequest(
        'PUT',
        '/onboarding',
        body: {
          'tracking_mode': hasCash || _onboarding['tracking_mode'] == 'both'
              ? 'both'
              : 'bank',
          'dismissed': true,
        },
      );
      if (mounted) setState(() => _bankFlow = true);
    });
  }

  Future<void> _leaveBankFlow({required bool complete}) async {
    await _load();
    if (!mounted) return;
    setState(() {
      _bankFlow = false;
      _bankFinished = true;
      _step = 3;
    });
    if (widget.setup) {
      if (complete && _onboarding['complete'] == true) {
        widget.onDone?.call();
      } else if (!complete) {
        await _chooseMode(
          _onboarding['tracking_mode'] as String?,
          dismiss: true,
        );
      }
    }
    widget.onChange();
  }

  Future<void> _linkGoogle() async {
    final password = TextEditingController();
    final confirmed = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Liên kết Google với tài khoản này'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              'Ví và lịch sử hiện tại được giữ nguyên. Xác nhận mật khẩu rồi chọn tài khoản Google.',
            ),
            TextField(
              controller: password,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'Mật khẩu hiện tại'),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Hủy'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, password.text),
            child: const Text('Tiếp tục với Google'),
          ),
        ],
      ),
    );
    await Future<void>.delayed(const Duration(milliseconds: 250));
    password.dispose();
    if (confirmed != null && mounted)
      await _write((repo) async {
        final url = await repo.linkGoogle(confirmed);
        await launchUrl(url, webOnlyWindowName: '_self');
      });
  }

  Future<void> _syncNow() async {
    if (!bankCanSync(_connection)) return;
    await _write((repo) async {
      final queued = await repo.bankingRequest(
        'POST',
        '/integrations/sepay/sync',
      );
      final requested = queued['request_id'] as int;
      if (mounted) setState(() => _syncMessage = 'Đang chờ kết quả từ SePay…');
      for (var attempt = 0; attempt < 15; attempt++) {
        await Future<void>.delayed(const Duration(seconds: 2));
        if (!mounted) return;
        final result = await repo.bankingRequest('GET', '/integrations/sepay');
        final connection = result['connection'] as Map<String, dynamic>?;
        if (!mounted) return;
        if (connection?['status'] != 'active' ||
            connection?['last_error'] != null ||
            (connection?['completed'] as int? ?? 0) >= requested) {
          setState(() {
            _connection = connection;
            _syncMessage = null;
          });
          return;
        }
      }
      if (mounted)
        setState(
          () => _syncMessage =
              'Vẫn đang đồng bộ. Bạn có thể tiếp tục dùng Sổ Mây.',
        );
    });
  }

  Future<void> _opening(Map wallet) async {
    final amount = TextEditingController();
    final date = TextEditingController(text: currentTimestamp());
    final reason = TextEditingController(text: 'Xác nhận số dư');
    final form = GlobalKey<FormState>();
    final value = await showDialog<Map<String, Object?>>(
      context: context,
      barrierDismissible: false,
      builder: (context) => AlertDialog(
        title: Text('Xác nhận số dư ${wallet['name']}'),
        scrollable: true,
        content: SizedBox(
          width: 390,
          child: Form(
            key: form,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Text(
                  'Số dư đã bao gồm các giao dịch đến hết mốc này. Điều chỉnh không tạo khoản thu hoặc chi.',
                ),
                TextFormField(
                  controller: amount,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'Số dư (VND)'),
                  validator: (v) => parseVnd(v ?? '') == null
                      ? 'Nhập số nguyên VND từ 0.'
                      : null,
                ),
                const SizedBox(height: SomayGap.field),
                MomentField(
                  timestamp: date,
                  lastDay: DateTime.now().toUtc().add(const Duration(hours: 7)),
                ),
                const SizedBox(height: SomayGap.field),
                TextFormField(
                  controller: reason,
                  decoration: const InputDecoration(
                    labelText: 'Lý do xác nhận',
                  ),
                  validator: (v) =>
                      (v ?? '').trim().isEmpty ? 'Nhập lý do.' : null,
                ),
              ],
            ),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Hủy'),
          ),
          FilledButton(
            onPressed: () {
              if (form.currentState!.validate())
                Navigator.pop(context, <String, Object?>{
                  'amount_vnd': parseVnd(amount.text),
                  'as_of': date.text.trim(),
                  'reason': reason.text.trim(),
                });
            },
            child: const Text('Xác nhận'),
          ),
        ],
      ),
    );
    // Controllers stay valid until the closing route animation finishes.
    await Future<void>.delayed(const Duration(milliseconds: 250));
    amount.dispose();
    date.dispose();
    reason.dispose();
    if (value != null && mounted)
      await _write((repo) async {
        await repo.bankingRequest(
          'PUT',
          '/wallets/${wallet['wallet_id']}/opening-balance',
          body: value,
        );
      });
  }

  Future<void> _history(Map wallet) async {
    await _write((repo) async {
      final result = await repo.bankingRequest(
        'GET',
        '/wallets/${wallet['wallet_id']}/checkpoints',
      );
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Lịch sử xác nhận số dư'),
          scrollable: true,
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (final row in (result['items'] as List).cast<Map>())
                ListTile(
                  title: Text(money(row['amount_vnd'] as int)),
                  subtitle: Text('${row['as_of']}\n${row['reason']}'),
                ),
              if ((result['items'] as List).isEmpty)
                const Text('Chưa có mốc xác nhận.'),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Đóng'),
            ),
          ],
        ),
      );
    });
  }

  Future<void> _confirmHistory() async {
    final range = await showDateRangePicker(
      context: context,
      firstDate: DateTime(2020),
      lastDate: DateTime.now(),
      helpText: 'Khoảng đã nhập đầy đủ tiền mặt và ngân hàng',
    );
    if (range == null || !mounted) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Xác nhận lịch sử đầy đủ?'),
        content: const Text(
          'Bạn đã nhập đủ tiền mặt và kiểm tra đồng bộ ngân hàng trong toàn bộ khoảng này, kể cả ngày không phát sinh?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Hủy'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Đã kiểm tra đầy đủ'),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted)
      await _write((repo) async {
        await repo.bankingRequest(
          'PUT',
          '/tracking-window',
          body: {
            'start_date': apiDay(range.start),
            'end_date': apiDay(range.end),
            'confirmed': true,
          },
        );
      });
  }

  @override
  Widget build(BuildContext context) {
    if (api == null)
      return const ScreenContent(
        title: 'Ví & ngân hàng',
        description: 'Kết nối SePay có trên bản sử dụng máy chủ.',
        children: [],
      );
    final personal = _personal;
    final connection = personal ? _connection : null;
    final accounts = (connection?['accounts'] as List? ?? []).cast<Map>();
    final trackingBank =
        _onboarding['tracking_mode'] == 'bank' ||
        _onboarding['tracking_mode'] == 'both';
    if (personal &&
        (_bankFlow ||
            (widget.setup && trackingBank && _step > 0 && !_bankFinished))) {
      return BankLinkFlow(
        repository: api!,
        onChange: widget.onChange,
        onWebhookKey: (key) {
          if (mounted) _secret = key;
        },
        onComplete: () => _leaveBankFlow(complete: true),
        onClose: () => _leaveBankFlow(complete: false),
      );
    }
    if (widget.setup && _step == 0) {
      return ScreenContent(
        title: 'Bắt đầu với Sổ Mây',
        description:
            'Chọn cách theo dõi tiền phù hợp với bạn. Có thể bổ sung sau.',
        children: [
          Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640),
              child: GlassSurface(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Icon(Icons.account_balance_wallet_outlined, size: 40),
                    const SizedBox(height: 20),
                    Text(
                      'Ví của bạn, theo cách của bạn',
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    const SizedBox(height: 12),
                    const Text(
                      'Liên kết ngân hàng để tự động ghi nhận thu–chi, hoặc bắt đầu đơn giản bằng ví tiền mặt.',
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 24),
                    FilledButton.icon(
                      onPressed: _busy ? null : () => _chooseMode('bank'),
                      icon: const Icon(Icons.account_balance_outlined),
                      label: const Text('Liên kết ngân hàng'),
                    ),
                    const SizedBox(height: SomayGap.control),
                    OutlinedButton.icon(
                      onPressed: _busy ? null : () => _chooseMode('cash'),
                      icon: const Icon(Icons.payments_outlined),
                      label: const Text('Dùng ví tiền mặt'),
                    ),
                    const SizedBox(height: SomayGap.control),
                    TextButton(
                      onPressed: _busy
                          ? null
                          : () => _chooseMode(null, dismiss: true),
                      child: const Text('Thiết lập sau'),
                    ),
                    if (_error != null)
                      Text(
                        _error!,
                        style: TextStyle(color: SomayColor.of(context).rose),
                      ),
                  ],
                ),
              ),
            ),
          ),
        ],
      );
    }
    final modeNeedsCash = _onboarding['tracking_mode'] == 'both';
    final walletPage = !widget.setup && !widget.settingsOnly;
    final advanced = walletPage && personal && _manageAdvanced;
    final sections = <Widget>[
      if (_error != null)
        Text(
          _error!,
          style: TextStyle(color: Theme.of(context).colorScheme.error),
        ),
      if (_busy) const LinearProgressIndicator(),
      if (widget.settingsOnly && personal)
        Panel(
          title: 'Tài khoản',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                api!.displayName,
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: SomayGap.line),
              if (api!.profile['google_linked'] == true)
                const Text('Đã liên kết Google')
              else if (api!.canLinkGoogle)
                OutlinedButton.icon(
                  onPressed: _busy ? null : _linkGoogle,
                  icon: const Icon(Icons.link),
                  label: const Text('Liên kết Google — giữ ví hiện tại'),
                ),
            ],
          ),
        ),
      if (walletPage || (widget.setup && (_step == 1 || _step == 3)))
        Panel(
          title: 'Các ví của bạn',
          icon: Icons.wallet_outlined,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              _CardGrid(
                children: [
                  for (final w
                      in (_balances?['items'] as List? ?? []).cast<Map>())
                    _WalletCard(
                      wallet: w,
                      confirm: _busy ? null : () => _opening(w),
                      history: _busy ? null : () => _history(w),
                    ),
                ],
              ),
              const SizedBox(height: SomayGap.block),
              ActionRow(
                secondary: [
                  if ((!widget.setup || _step == 1 || modeNeedsCash) &&
                      !(_balances?['items'] as List? ?? []).cast<Map>().any(
                        (w) => w['kind'] == 'cash',
                      ))
                    OutlinedButton.icon(
                      icon: const Icon(Icons.add),
                      onPressed: _busy
                          ? null
                          : () => _write((repo) async {
                              await repo.bankingRequest(
                                'POST',
                                '/wallets',
                                body: {'name': 'Tiền mặt'},
                              );
                            }),
                      label: const Text('Tạo ví tiền mặt'),
                    ),
                  TextButton.icon(
                    icon: const Icon(Icons.refresh),
                    onPressed: _busy ? null : _load,
                    label: const Text('Tải lại số dư'),
                  ),
                ],
              ),
            ],
          ),
        ),
      if (advanced) ...[
        if (connection != null && connection['status'] == 'active')
          Panel(
            title: 'Webhook SePay',
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Webhook nâng cao (không bắt buộc)'),
                  subtitle: Text(
                    connection['webhook_verified_at'] == null
                        ? 'Chưa xác minh'
                        : 'Đã xác minh ${friendlyTime(connection['webhook_verified_at'])}',
                  ),
                  value: _advanced,
                  onChanged: (value) => setState(() => _advanced = value),
                ),
                if (_advanced) ...[
                  TextField(
                    controller: _url,
                    decoration: const InputDecoration(
                      labelText: 'Địa chỉ HTTPS tunnel',
                      hintText: 'https://ten-tunnel.trycloudflare.com',
                    ),
                  ),
                  ActionRow(
                    secondary: [
                      OutlinedButton(
                        onPressed: _busy
                            ? null
                            : () => _write((repo) async {
                                await repo.bankingRequest(
                                  'POST',
                                  '/integrations/sepay/webhook-url',
                                  body: {'url': _url.text.trim()},
                                );
                              }),
                        child: const Text('Cập nhật địa chỉ webhook'),
                      ),
                      TextButton(
                        onPressed: _busy
                            ? null
                            : () => _write((repo) async {
                                final r = await repo.bankingRequest(
                                  'POST',
                                  '/integrations/sepay/rotate-secret',
                                );
                                _secret = r['webhook_secret'] as String;
                              }),
                        child: const Text('Tạo khóa webhook mới'),
                      ),
                    ],
                  ),
                  if (connection['webhook_url'] != null)
                    SelectableText(connection['webhook_url'] as String),
                  if (_secret != null) WebhookKey(value: _secret!),
                  const ExplanationButton(
                    label: 'Cách thiết lập webhook',
                    body: Text(
                      'Chọn JSON và HMAC-SHA256 trên SePay, nhập địa chỉ và khóa rồi kiểm tra kết nối. Bật thông báo tiền vào, tiền ra và gửi lại khi lỗi. Để trống bộ lọc mã thanh toán và nội dung.',
                    ),
                  ),
                ],
              ],
            ),
          ),
        Panel(
          title: 'Chuyển giữa tài khoản của bạn',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                'Gợi ý dựa trên hai giao dịch cùng số tiền, ngược chiều và gần thời điểm. Chỉ xác nhận khi cả hai là tài khoản của bạn. Phí ngân hàng là khoản chi riêng.',
              ),
              const SizedBox(height: SomayGap.field),
              if (_suggestions.isEmpty)
                Text(
                  'Chưa có cặp giao dịch cần xác nhận.',
                  style: TextStyle(color: SomayColor.of(context).muted),
                ),
              for (final s in _suggestions)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(
                    '${s['outgoing_wallet']} → ${s['incoming_wallet']}',
                  ),
                  subtitle: Text(money(s['amount_vnd'] as int)),
                  trailing: OutlinedButton(
                    onPressed: _busy
                        ? null
                        : () => _write((repo) async {
                            await repo.bankingRequest(
                              'POST',
                              '/transfers',
                              body: {
                                'outgoing_id': s['outgoing_id'],
                                'incoming_id': s['incoming_id'],
                              },
                            );
                          }),
                    child: const Text('Xác nhận'),
                  ),
                ),
            ],
          ),
        ),
        Panel(
          title: 'Khoảng thời gian đã ghi đủ thu chi',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'Chỉ xác nhận khi đã ghi đầy đủ cả tiền mặt và ngân hàng. Ngày không có giao dịch không tự được coi là đã theo dõi đầy đủ.',
              ),
              const SizedBox(height: SomayGap.field),
              OutlinedButton(
                onPressed: _busy ? null : _confirmHistory,
                child: const Text('Xác nhận khoảng lịch sử đầy đủ'),
              ),
            ],
          ),
        ),
      ],
    ];
    final mode = _onboarding['tracking_mode'];
    final bank = mode == 'bank' || mode == 'both';
    final wallets = (_balances?['items'] as List? ?? []).cast<Map>();
    final chosen = (connection?['accounts'] as List? ?? []).cast<Map>().where(
      (a) => a['selected'] == true,
    );
    final ready = switch (_step) {
      0 => mode != null,
      1 =>
        (!bank || connection?['status'] == 'active') &&
            (mode != 'cash' && mode != 'both' ||
                wallets.any((w) => w['kind'] == 'cash')),
      2 => !bank || chosen.isNotEmpty,
      3 =>
        wallets.isNotEmpty &&
            (!modeNeedsCash || wallets.any((w) => w['kind'] == 'cash')) &&
            wallets.every((w) => w['opening_at'] != null || w['as_of'] != null),
      _ => _onboarding['complete'] == true,
    };
    const labels = [
      'Bạn muốn theo dõi gì?',
      'Chuẩn bị ví của bạn',
      'Chọn ngân hàng',
      'Số dư ban đầu',
      'Sẵn sàng bắt đầu',
    ];
    return ScreenContent(
      title: widget.settingsOnly
          ? 'Tài khoản & cài đặt'
          : widget.setup
          ? labels[_step]
          : 'Ví & ngân hàng',
      description: widget.setup
          ? 'Từng bước nhỏ để hiểu rõ tiền của bạn.'
          : null,
      children: [
        if (widget.setup)
          GlassSurface(
            blur: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Bước ${_step + 1} / 5',
                  style: TextStyle(
                    color: SomayColor.of(context).accent,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 12),
                LinearProgressIndicator(value: (_step + 1) / 5),
                const SizedBox(height: 12),
                Text(
                  _step == 3
                      ? 'Nhập số tiền bạn có tại mốc bắt đầu. Giao dịch đã nằm trong số dư này sẽ không được cộng lại.'
                      : _step == 4
                      ? (_onboarding['complete'] == true
                            ? 'Ví của bạn đã sẵn sàng. Bắt đầu ghi chép và xem dòng tiền tại Tổng quan.'
                            : 'Kiểm tra đồng bộ trước khi hoàn tất. Bạn luôn có thể thiết lập tiếp sau.')
                      : 'Bạn có thể quay lại hoặc thiết lập sau. Các bước đã lưu được giữ nguyên.',
                ),
              ],
            ),
          ),
        if (walletPage && _balances != null) BalancePanel(data: _balances!),
        if (personal && walletPage)
          Wrap(
            spacing: SomayGap.control,
            runSpacing: SomayGap.control,
            children: [
              FilledButton.icon(
                onPressed: _busy ? null : _openBankFlow,
                icon: const Icon(Icons.link),
                label: Text(
                  connection?['status'] == 'active'
                      ? 'Quản lý kết nối'
                      : 'Liên kết ngân hàng',
                ),
              ),
              OutlinedButton(
                onPressed: () {
                  setState(() => _manageAdvanced = !_manageAdvanced);
                  _load();
                },
                child: Text(
                  _manageAdvanced ? 'Ẩn quản lý nâng cao' : 'Quản lý nâng cao',
                ),
              ),
            ],
          ),
        ...sections,
        if (walletPage && connection != null)
          Panel(
            title: 'Ngân hàng của bạn',
            icon: Icons.account_balance_outlined,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Icon(
                      bankSetupComplete(connection)
                          ? Icons.check_circle_outline
                          : Icons.info_outline,
                      color: bankSetupComplete(connection)
                          ? SomayColor.of(context).positive
                          : SomayColor.of(context).amber,
                    ),
                    const SizedBox(width: SomayGap.field),
                    Expanded(
                      child: Text(
                        _syncMessage ??
                            (connection['status'] != 'active'
                                ? 'Đã ngắt kết nối'
                                : bankSetupComplete(connection)
                                ? 'Đã kiểm tra giao dịch từ SePay'
                                : connection['sync_status'] == 'running' ||
                                      connection['sync_status'] == 'queued'
                                ? 'Đang kiểm tra giao dịch'
                                : 'Cần hoàn tất thiết lập hoặc kiểm tra lại'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                if (connection['status'] == 'active')
                  for (final a in accounts.where((a) => a['selected'] == true))
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      title: Text('${a['bank_code']} · ${a['account_number']}'),
                      subtitle: Text(
                        'Lần kiểm tra: ${friendlyTime(a['last_success_at'])}',
                      ),
                    ),
                if (connection['environment'] == 'sandbox')
                  const Text(
                    'Môi trường thử nghiệm — không nhận giao dịch thật.',
                  ),
                if (connection['last_error'] != null)
                  Text(
                    connection['last_error'] as String,
                    style: TextStyle(color: SomayColor.of(context).rose),
                  ),
                if (connection['status'] == 'active') ...[
                  const SizedBox(height: SomayGap.control),
                  Text(
                    'Lần đồng bộ gần nhất · ${bankTime(connection['last_sync_at'])}',
                    style: TextStyle(color: SomayColor.of(context).muted),
                  ),
                  BankTroubleshooting(
                    onOpenSepay: () => launchUrl(
                      Uri.parse('https://my.sepay.vn/transactions'),
                      webOnlyWindowName: '_blank',
                    ),
                  ),
                ],
                const SizedBox(height: SomayGap.control),
                ActionRow(
                  secondary: [
                    if (bankCanSync(connection))
                      OutlinedButton.icon(
                        onPressed: _busy ? null : _syncNow,
                        icon: const Icon(Icons.refresh),
                        label: const Text('Kiểm tra giao dịch mới'),
                      ),
                    if (connection['status'] == 'active')
                      TextButton(
                        style: TextButton.styleFrom(
                          foregroundColor: SomayColor.of(context).rose,
                        ),
                        onPressed: _busy
                            ? null
                            : () async {
                                final confirmed = await showDialog<bool>(
                                  context: context,
                                  builder: (context) => AlertDialog(
                                    title: const Text(
                                      'Ngắt kết nối ngân hàng?',
                                    ),
                                    content: const Text(
                                      'Dừng đồng bộ và xóa mã kết nối trên Sổ Mây. Ví và lịch sử đã ghi nhận vẫn được giữ. '
                                      'Muốn thu hồi API token, bạn thực hiện trên SePay.',
                                    ),
                                    actions: [
                                      TextButton(
                                        onPressed: () =>
                                            Navigator.pop(context, false),
                                        child: const Text('Giữ kết nối'),
                                      ),
                                      FilledButton(
                                        onPressed: () =>
                                            Navigator.pop(context, true),
                                        child: const Text('Ngắt kết nối'),
                                      ),
                                    ],
                                  ),
                                );
                                if (confirmed == true && mounted)
                                  await _write((repo) async {
                                    await repo.bankingRequest(
                                      'DELETE',
                                      '/integrations/sepay',
                                    );
                                    _secret = null;
                                    _advanced = false;
                                    _url.clear();
                                  });
                              },
                        child: const Text('Ngắt kết nối'),
                      ),
                  ],
                ),
              ],
            ),
          ),
        if (widget.settingsOnly) LearningPanel(repository: api!),
        if (widget.settingsOnly)
          Panel(
            title: 'Trải nghiệm',
            child: ValueListenableBuilder<bool>(
              valueListenable: reducedGlass,
              builder: (context, value, _) => SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Giảm hiệu ứng'),
                subtitle: const Text('Nền rõ hơn, ít hiệu ứng kính hơn.'),
                value: value,
                onChanged: setReducedGlass,
              ),
            ),
          ),
        if (widget.setup)
          Wrap(
            alignment: WrapAlignment.end,
            spacing: SomayGap.control,
            runSpacing: SomayGap.control,
            children: [
              TextButton(
                onPressed: _busy
                    ? null
                    : () => _chooseMode(mode as String?, dismiss: true),
                child: const Text('Thiết lập sau'),
              ),
              if (_step > 0)
                OutlinedButton(
                  onPressed: _busy
                      ? null
                      : () => setState(
                          () => _step -= _step == 3 && !bank ? 2 : 1,
                        ),
                  child: const Text('Quay lại'),
                ),
              FilledButton(
                onPressed: _busy || !ready
                    ? null
                    : () {
                        if (_step == 4) {
                          widget.onDone?.call();
                        } else {
                          setState(() => _step += _step == 1 && !bank ? 2 : 1);
                        }
                      },
                child: Text(_step == 4 ? 'Vào Tổng quan' : 'Tiếp tục'),
              ),
            ],
          ),
      ],
    );
  }
}

/// Các thẻ nhỏ: hai cột khi đủ rộng, một cột trên điện thoại.
class _CardGrid extends StatelessWidget {
  const _CardGrid({required this.children});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, bounds) {
      final columns = bounds.maxWidth >= 680 && children.length > 1 ? 2 : 1;
      final width =
          (bounds.maxWidth - SomayGap.block * (columns - 1)) / columns;
      return Wrap(
        spacing: SomayGap.block,
        runSpacing: SomayGap.block,
        children: [
          for (final child in children) SizedBox(width: width, child: child),
        ],
      );
    },
  );
}

class _WalletCard extends StatelessWidget {
  const _WalletCard({
    required this.wallet,
    required this.confirm,
    required this.history,
  });
  final Map wallet;
  final VoidCallback? confirm;
  final VoidCallback? history;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final bank = wallet['account_number'] != null;
    final balance = wallet['balance_vnd'] as int?;
    final status = wallet['balance_status'];
    final confirmButton = balance == null
        ? FilledButton(onPressed: confirm, child: const Text('Xác nhận số dư'))
        : OutlinedButton(
            onPressed: confirm,
            child: const Text('Xác nhận số dư'),
          );
    return Container(
      padding: const EdgeInsets.all(SomayGap.block),
      decoration: BoxDecoration(
        color: palette.input,
        border: Border.all(color: palette.line),
        borderRadius: BorderRadius.circular(SomayRadius.control),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              IconTile(
                bank ? Icons.account_balance_outlined : Icons.payments_outlined,
              ),
              const SizedBox(width: SomayGap.field),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${wallet['name']}',
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    Text(
                      bank
                          ? '${wallet['bank_code']} · ${wallet['account_number']}'
                          : 'Ví nhập tay',
                      style: TextStyle(color: palette.muted, fontSize: 13),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: SomayGap.field),
          Text(
            balance == null ? 'Chưa có số dư' : money(balance),
            style: numberStyle(
              context,
              size: 24,
              color: balance == null ? palette.muted : null,
            ),
          ),
          const SizedBox(height: SomayGap.line),
          Text(
            balance == null
                ? 'Nhập số dư ban đầu để bắt đầu theo dõi.'
                : '${status == 'calculated'
                      ? 'Số dư tính toán'
                      : status == 'stale'
                      ? 'Đang chờ cập nhật'
                      : 'Chưa xác định'} · ${friendlyTime(wallet['as_of'])}',
            style: TextStyle(color: palette.muted, fontSize: 13),
          ),
          const SizedBox(height: SomayGap.field),
          ActionRow(
            secondary: [
              confirmButton,
              TextButton(
                onPressed: history,
                child: const Text('Lịch sử xác nhận'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
