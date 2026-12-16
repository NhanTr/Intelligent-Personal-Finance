import 'dart:async';

import 'package:url_launcher/url_launcher.dart';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'app_repository.dart';
import 'bank_link_flow.dart';
import 'design.dart';
import 'finance.dart';

enum WalletSection {
  tracking,
  account,
  wallets,
  connection,
  transfers,
  rules,
  history,
}

class BalancePanel extends StatelessWidget {
  const BalancePanel({required this.data, super.key});
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) => Panel(
    blur: true,
    title: 'Tiền đang theo dõi',
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 24,
          runSpacing: 12,
          children: [
            for (final item in [
              ('Tiền mặt', 'cash_vnd'),
              ('Ngân hàng', 'bank_vnd'),
              ('Tổng tiền', 'total_vnd'),
            ])
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(item.$1),
                  Text(
                    data[item.$2] == null
                        ? 'Chưa xác định'
                        : money(data[item.$2] as int),
                    style: const TextStyle(
                      fontSize: 20,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
          ],
        ),
        const SizedBox(height: 12),
        Text(
          data['complete'] == true
              ? 'Số dư tính toán từ mốc đã xác nhận và giao dịch phát sinh.'
              : 'Tổng tiền chưa đầy đủ hoặc đang chờ đồng bộ. Kiểm tra từng ví.',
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
  final _token = TextEditingController();
  final _url = TextEditingController();
  final _keyword = TextEditingController();
  String _category = 'other';
  String? _ruleType;
  Map<String, dynamic>? _balances;
  Map<String, dynamic>? _connection;
  List<Map<String, dynamic>> _rules = [];
  List<Map<String, dynamic>> _suggestions = [];
  final _selected = <String>{};
  bool _busy = false;
  int _step = 0;
  bool _stepRestored = false;
  bool _bankFlow = false;
  bool _bankFinished = false;
  bool _manageAdvanced = false;
  bool _showToken = false;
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
    for (final controller in [_token, _url, _keyword]) {
      controller.dispose();
    }
    super.dispose();
  }

  Future<void> _load() async {
    final repo = api;
    if (repo == null || _loading) return;
    _loading = true;
    try {
      final responses = await Future.wait([
        repo.bankingRequest('GET', '/balances'),
        repo.bankingRequest('GET', '/integrations/sepay'),
        _manageAdvanced
            ? repo.bankingRequest('GET', '/category-rules')
            : Future.value(<String, dynamic>{'items': []}),
        _manageAdvanced
            ? repo.bankingRequest('GET', '/transfers/suggestions')
            : Future.value(<String, dynamic>{'items': []}),
        repo.bankingRequest('GET', '/onboarding'),
      ]);
      if (!mounted) return;
      setState(() {
        _onboarding = responses[4];
        repo.onboarding = responses[4];
        _balances = responses[0];
        _connection = responses[1]['connection'] as Map<String, dynamic>?;
        _rules = (responses[2]['items'] as List).cast<Map<String, dynamic>>();
        _suggestions = (responses[3]['items'] as List)
            .cast<Map<String, dynamic>>();
        // A refresh must not overwrite account selections being edited.
        for (final a in (_connection?['accounts'] as List? ?? []).cast<Map>()) {
          if (a['selected'] == true) _selected.add(a['id'] as String);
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
      if (mounted) setState(() => _error = error.message);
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
    await _write((repo) async {
      final queued = await repo.bankingRequest(
        'POST',
        '/integrations/sepay/sync',
      );
      final requested = queued['request_id'] as int;
      if (mounted) setState(() => _syncMessage = 'Đang đồng bộ…');
      for (var attempt = 0; attempt < 15; attempt++) {
        await Future<void>.delayed(const Duration(seconds: 2));
        if (!mounted) return;
        final result = await repo.bankingRequest('GET', '/integrations/sepay');
        final connection = result['connection'] as Map<String, dynamic>?;
        if ((connection?['completed'] as int? ?? 0) >= requested) {
          setState(
            () => _syncMessage =
                'Đã kiểm tra giao dịch từ SePay. Nếu chưa thấy khoản mới, kiểm tra giao dịch trên SePay trước.',
          );
          return;
        }
      }
      if (mounted)
        setState(
          () => _syncMessage =
              'Đang chờ đồng bộ. Bạn có thể tiếp tục sử dụng app.',
        );
    });
  }

  Future<void> _opening(Map wallet) async {
    final amount = TextEditingController();
    final date = TextEditingController(
      text: DateTime.now().toUtc().toIso8601String(),
    );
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
                TextButton.icon(
                  icon: const Icon(Icons.calendar_month),
                  label: const Text('Chọn ngày và giờ (Việt Nam)'),
                  onPressed: () async {
                    final now = DateTime.now().toUtc().add(
                      const Duration(hours: 7),
                    );
                    final day = await showDatePicker(
                      context: context,
                      initialDate: now,
                      firstDate: DateTime(2000),
                      lastDate: now,
                    );
                    if (day == null || !context.mounted) return;
                    final time = await showTimePicker(
                      context: context,
                      initialTime: TimeOfDay(
                        hour: now.hour,
                        minute: now.minute,
                      ),
                    );
                    if (time == null) return;
                    String two(int n) => n.toString().padLeft(2, '0');
                    date.text =
                        '${day.year}-${two(day.month)}-${two(day.day)}T${two(time.hour)}:${two(time.minute)}:00+07:00';
                  },
                ),
                ValueListenableBuilder<TextEditingValue>(
                  valueListenable: date,
                  builder: (context, value, _) {
                    final d = DateTime.tryParse(
                      value.text,
                    )?.toUtc().add(const Duration(hours: 7));
                    return Text(
                      d == null
                          ? 'Chọn mốc số dư'
                          : '${d.day}/${d.month}/${d.year} · ${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')} (Việt Nam)',
                    );
                  },
                ),
                ExpansionTile(
                  title: const Text('Thời điểm nâng cao'),
                  children: [
                    TextFormField(
                      controller: date,
                      decoration: const InputDecoration(
                        labelText: 'Mốc số dư (có múi giờ)',
                      ),
                      validator: (v) =>
                          parseTransactionTimestamp(v ?? '') == null
                          ? 'Nhập thời điểm ISO-8601 có múi giờ.'
                          : null,
                    ),
                  ],
                ),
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
          'Bạn đã nhập đủ tiền mặt và kiểm tra đồng bộ ngân hàng trong toàn bộ khoảng này, kể cả ngày không phát sinh? Dự báo cần tối thiểu 28 ngày.',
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
    final connection = _connection;
    final accounts = (connection?['accounts'] as List? ?? []).cast<Map>();
    final trackingBank =
        _onboarding['tracking_mode'] == 'bank' ||
        _onboarding['tracking_mode'] == 'both';
    if (_bankFlow ||
        (widget.setup && trackingBank && _step > 0 && !_bankFinished)) {
      return BankLinkFlow(
        repository: api!,
        onChange: widget.onChange,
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
                    const SizedBox(height: 12),
                    OutlinedButton.icon(
                      onPressed: _busy ? null : () => _chooseMode('cash'),
                      icon: const Icon(Icons.payments_outlined),
                      label: const Text('Dùng ví tiền mặt'),
                    ),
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
    final sections = <Widget>[
      if (_error != null)
        Text(
          _error!,
          style: TextStyle(color: Theme.of(context).colorScheme.error),
        ),
      if (_busy) const LinearProgressIndicator(),
      if (_balances != null) BalancePanel(data: _balances!),
      if (api?.isDemo == false)
        Panel(
          key: const ValueKey(WalletSection.tracking),
          title: _onboarding['complete'] == true
              ? 'Thiết lập theo dõi'
              : 'Bắt đầu với ví của bạn',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'Chọn nguồn tiền muốn theo dõi. Sau đó tạo ví và xác nhận số dư; ngân hàng được liên kết qua SePay của bạn.',
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                children: [
                  for (final choice in [
                    ('cash', 'Tiền mặt'),
                    ('bank', 'Ngân hàng'),
                    ('both', 'Cả hai'),
                  ])
                    ChoiceChip(
                      label: Text(choice.$2),
                      selected: _onboarding['tracking_mode'] == choice.$1,
                      onSelected: _busy ? null : (_) => _chooseMode(choice.$1),
                    ),
                ],
              ),
            ],
          ),
        ),
      if (api?.isDemo == false)
        Panel(
          key: const ValueKey(WalletSection.account),
          title: 'Tài khoản',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(api!.displayName),
              if (api!.profile['google_linked'] == true)
                const Text('Đã liên kết Google')
              else
                TextButton.icon(
                  onPressed: _busy || api!.authConfig['google_enabled'] != true
                      ? null
                      : _linkGoogle,
                  icon: const Icon(Icons.link),
                  label: const Text('Liên kết Google — giữ ví hiện tại'),
                ),
            ],
          ),
        ),
      Panel(
        key: const ValueKey(WalletSection.wallets),
        title: 'Các ví của bạn',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            for (final w in (_balances?['items'] as List? ?? []).cast<Map>())
              Padding(
                padding: const EdgeInsets.only(bottom: 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${w['name']}${w['account_number'] == null ? '' : ' · ${w['bank_code']} ${w['account_number']}'}',
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    Text(
                      w['balance_vnd'] == null
                          ? 'Chưa xác nhận số dư đầu kỳ'
                          : money(w['balance_vnd'] as int),
                    ),
                    Text(
                      '${w['balance_status'] == 'calculated'
                          ? 'Số dư tính toán'
                          : w['balance_status'] == 'stale'
                          ? 'Đang chờ cập nhật'
                          : 'Chưa xác định'} · ${friendlyBankTime(w['as_of'])}',
                      style: TextStyle(color: SomayColor.of(context).muted),
                    ),
                    Wrap(
                      spacing: 8,
                      children: [
                        TextButton(
                          onPressed: _busy ? null : () => _opening(w),
                          child: const Text('Xác nhận số dư'),
                        ),
                        TextButton(
                          onPressed: _busy ? null : () => _history(w),
                          child: const Text('Lịch sử xác nhận'),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            if ((!widget.setup || _step == 1) &&
                !(_balances?['items'] as List? ?? []).cast<Map>().any(
                  (w) => w['kind'] == 'cash',
                ))
              OutlinedButton(
                onPressed: _busy
                    ? null
                    : () => _write((repo) async {
                        await repo.bankingRequest(
                          'POST',
                          '/wallets',
                          body: {'name': 'Tiền mặt'},
                        );
                      }),
                child: const Text('Tạo ví tiền mặt'),
              ),
            TextButton(
              onPressed: _busy ? null : _load,
              child: const Text('Tải lại số dư'),
            ),
          ],
        ),
      ),
      Panel(
        key: const ValueKey(WalletSection.connection),
        title: 'Liên kết ngân hàng qua SePay',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (!widget.setup || _step == 1) ...[
              const Text(
                '1. Chuẩn bị tài khoản SePay riêng. 2. Nhập token. 3. Chọn ngân hàng. 4. Xác nhận số dư. 5. Đồng bộ giao dịch. Webhook là tùy chọn nâng cao.',
              ),
              TextButton.icon(
                onPressed: () => launchUrl(
                  Uri.parse(
                    'https://developer.sepay.vn/vi/sepay-api/v2/tao-api-token',
                  ),
                  webOnlyWindowName: '_blank',
                ),
                icon: const Icon(Icons.open_in_new),
                label: const Text('Hướng dẫn tạo token SePay'),
              ),
              TextButton(
                onPressed: () => launchUrl(
                  Uri.parse('https://my.sepay.vn'),
                  webOnlyWindowName: '_blank',
                ),
                child: const Text('Mở SePay để liên kết MB'),
              ),
              TextField(
                controller: _token,
                obscureText: !_showToken,
                autocorrect: false,
                enableSuggestions: false,
                decoration: InputDecoration(
                  suffixIcon: IconButton(
                    onPressed: () => setState(() => _showToken = !_showToken),
                    icon: Icon(
                      _showToken ? Icons.visibility_off : Icons.visibility,
                    ),
                    tooltip: 'Hiện hoặc ẩn token',
                  ),
                  labelText: 'API token SePay',
                  helperText: 'Token chỉ gửi tới máy chủ khi lưu.',
                ),
              ),
              const SizedBox(height: 8),
              FilledButton(
                onPressed: _busy
                    ? null
                    : () => _write((repo) async {
                        final token = _token.text.trim();
                        if (token.isEmpty)
                          throw const RequestFailure('Nhập API token.');
                        final result = await repo.bankingRequest(
                          'PUT',
                          '/integrations/sepay',
                          body: {'api_token': token},
                        );
                        _token.clear();
                        _secret = result['webhook_secret'] as String?;
                      }),
                child: Text(
                  connection == null
                      ? 'Kiểm tra và lưu kết nối'
                      : 'Cập nhật token',
                ),
              ),
            ],
            if (connection != null) ...[
              const SizedBox(height: 12),
              Text(
                '${connection['setup_status'] == 'ready'
                    ? 'Đã thiết lập'
                    : connection['setup_status'] == 'opening_balance'
                    ? 'Cần xác nhận số dư'
                    : connection['setup_status'] == 'disconnected'
                    ? 'Đã ngắt kết nối'
                    : 'Chọn tài khoản để theo dõi'} · ${connection['environment']}',
              ),
              Text(
                'Webhook: ${connection['webhook_verified_at'] ?? 'Chưa xác minh'}',
              ),
              Text(
                'Đồng bộ gần nhất: ${friendlyBankTime(connection['last_sync_at'])}',
              ),
              if (connection['last_error'] != null)
                Text(connection['last_error'] as String),
              if (_syncMessage != null) Text(_syncMessage!),
              Text(
                'Đồng bộ: ${connection['sync_status'] == 'succeeded'
                    ? 'Đã đọc giao dịch từ SePay'
                    : connection['sync_status'] == 'running'
                    ? 'Đang chạy'
                    : connection['sync_status'] == 'queued'
                    ? 'Đang chờ'
                    : connection['sync_status'] == 'error'
                    ? 'Cần kiểm tra lỗi'
                    : 'Chưa sẵn sàng'}',
              ),
              const Text(
                'App kiểm tra SePay mỗi 60 giây khi máy chủ chạy. Lần đồng bộ thành công không chứng minh ngân hàng đã chuyển mọi giao dịch sang SePay.',
              ),
              if (!widget.setup || _step == 2) ...[
                for (final a in accounts)
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      '${a['name']} · ${a['bank_code']} ${a['account_number']}',
                    ),
                    subtitle: Text(
                      a['needs_opening_balance'] == true
                          ? 'Cần xác nhận số dư ở phần Các ví của bạn.'
                          : 'Giao dịch gần nhất: ${friendlyBankTime(a['last_transaction_at'])} · Trạng thái SePay: ${(a['provider_metadata'] as Map?)?['active'] ?? 'Chưa biết'}',
                    ),
                    value: _selected.contains(a['id']),
                    onChanged: _busy || a['selected'] == true
                        ? null
                        : (v) => setState(
                            () => v == true
                                ? _selected.add(a['id'] as String)
                                : _selected.remove(a['id']),
                          ),
                  ),
                OutlinedButton(
                  onPressed: _busy || _selected.isEmpty
                      ? null
                      : () => _write((repo) async {
                          await repo.bankingRequest(
                            'POST',
                            '/integrations/sepay/accounts',
                            body: {'account_ids': _selected.toList()},
                          );
                        }),
                  child: const Text('Theo dõi tài khoản đã chọn'),
                ),
              ],
              const SizedBox(height: 12),
              if (!widget.setup)
                SwitchListTile(
                  title: const Text('Webhook nâng cao (không bắt buộc)'),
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
                TextButton(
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
                if (connection['webhook_url'] != null)
                  SelectableText(connection['webhook_url'] as String),
                if (_secret != null) ...[
                  const Text(
                    'Khóa webhook mới — sao chép sang SePay trước khi rời trang:',
                  ),
                  SelectableText(_secret!),
                  TextButton(
                    onPressed: () =>
                        Clipboard.setData(ClipboardData(text: _secret!)),
                    child: const Text('Sao chép khóa webhook'),
                  ),
                ],
                const Text(
                  'Trên SePay: chọn JSON, HMAC-SHA256; dùng địa chỉ và khóa ở đây. Chọn cả tiền vào/ra, bật gửi lại khi lỗi, không lọc mã thanh toán hoặc nội dung. Dùng kiểm tra webhook của SePay rồi xem trạng thái xác minh.',
                ),
              ],
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  OutlinedButton(
                    onPressed: _busy ? null : _syncNow,
                    child: const Text('Đồng bộ ngay'),
                  ),
                  if (_advanced)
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
                  TextButton(
                    onPressed: _busy
                        ? null
                        : () async {
                            final ok = await showDialog<bool>(
                              context: context,
                              builder: (context) => AlertDialog(
                                title: const Text('Ngắt kết nối SePay?'),
                                content: const Text(
                                  'Dừng đồng bộ và xóa token. Lịch sử giao dịch vẫn được giữ lại.',
                                ),
                                actions: [
                                  TextButton(
                                    onPressed: () => Navigator.pop(context),
                                    child: const Text('Hủy'),
                                  ),
                                  FilledButton(
                                    onPressed: () =>
                                        Navigator.pop(context, true),
                                    child: const Text('Ngắt kết nối'),
                                  ),
                                ],
                              ),
                            );
                            if (ok == true && mounted)
                              await _write((repo) async {
                                await repo.bankingRequest(
                                  'DELETE',
                                  '/integrations/sepay',
                                );
                                _secret = null;
                              });
                          },
                    child: const Text('Ngắt kết nối'),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
      Panel(
        key: const ValueKey(WalletSection.transfers),
        title: 'Chuyển giữa tài khoản của bạn',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'Gợi ý dựa trên hai giao dịch cùng số tiền, ngược chiều và gần thời điểm. Chỉ xác nhận khi cả hai là tài khoản của bạn. Phí ngân hàng là khoản chi riêng.',
            ),
            if (_suggestions.isEmpty)
              const Text('Chưa có cặp giao dịch cần xác nhận.'),
            for (final s in _suggestions)
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(
                  '${s['outgoing_wallet']} → ${s['incoming_wallet']}',
                ),
                subtitle: Text(money(s['amount_vnd'] as int)),
                trailing: TextButton(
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
        key: const ValueKey(WalletSection.rules),
        title: 'Quy tắc phân loại',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text(
              'Quy tắc chỉ áp dụng cho giao dịch nhận mới. Sửa danh mục trên một giao dịch không tự tạo quy tắc.',
            ),
            TextField(
              controller: _keyword,
              decoration: const InputDecoration(
                labelText: 'Nội dung có từ khóa',
              ),
            ),
            DropdownButtonFormField<String>(
              initialValue: _category,
              decoration: const InputDecoration(labelText: 'Danh mục'),
              items: [
                for (final e in widget.repository.categories.entries)
                  DropdownMenuItem(value: e.key, child: Text(e.value)),
              ],
              onChanged: (v) {
                if (v != null) _category = v;
              },
            ),
            DropdownButtonFormField<String>(
              initialValue: 'both',
              decoration: const InputDecoration(labelText: 'Chiều giao dịch'),
              items: const [
                DropdownMenuItem(value: 'both', child: Text('Cả hai')),
                DropdownMenuItem(value: 'income', child: Text('Tiền vào')),
                DropdownMenuItem(value: 'expense', child: Text('Tiền ra')),
              ],
              onChanged: (v) => _ruleType = v == 'both' ? null : v,
            ),
            TextButton(
              onPressed: _busy
                  ? null
                  : () => _write((repo) async {
                      await repo.bankingRequest(
                        'POST',
                        '/category-rules',
                        body: {
                          'keyword': _keyword.text.trim(),
                          'category': _category,
                          'type': _ruleType,
                        },
                      );
                      _keyword.clear();
                    }),
              child: const Text('Thêm quy tắc'),
            ),
            for (final r in _rules)
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(
                  '${r['keyword']} → ${widget.repository.categories[r['category']] ?? r['category']}',
                ),
                subtitle: Text(
                  r['type'] == 'income'
                      ? 'Tiền vào'
                      : r['type'] == 'expense'
                      ? 'Tiền ra'
                      : 'Cả hai',
                ),
                trailing: IconButton(
                  tooltip: 'Xóa quy tắc',
                  icon: const Icon(Icons.delete_outline),
                  onPressed: _busy
                      ? null
                      : () => _write((repo) async {
                          await repo.bankingRequest(
                            'DELETE',
                            '/category-rules/${r['rule_id']}',
                          );
                        }),
                ),
              ),
          ],
        ),
      ),
      Panel(
        key: const ValueKey(WalletSection.history),
        title: 'Lịch sử dùng cho dự báo',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Chỉ xác nhận khi đã ghi đầy đủ cả tiền mặt và ngân hàng. Ngày không có giao dịch không tự được coi là đã theo dõi đầy đủ.',
            ),
            TextButton(
              onPressed: _busy ? null : _confirmHistory,
              child: const Text('Xác nhận khoảng lịch sử đầy đủ'),
            ),
          ],
        ),
      ),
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
            wallets.every((w) => w['opening_at'] != null || w['as_of'] != null),
      _ => _onboarding['complete'] == true,
    };
    bool visible(Widget item) {
      if (item is! Panel) {
        return item is! BalancePanel || (!widget.setup && !widget.settingsOnly);
      }
      final section = (item.key as ValueKey<WalletSection>?)?.value;
      if (widget.settingsOnly) return section == WalletSection.account;
      if (widget.setup) {
        return switch (_step) {
          0 => section == WalletSection.tracking,
          1 || 3 => section == WalletSection.wallets,
          _ => false,
        };
      }
      return section == WalletSection.wallets ||
          _manageAdvanced &&
              {
                WalletSection.connection,
                WalletSection.transfers,
                WalletSection.rules,
                WalletSection.history,
              }.contains(section);
    }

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
          : widget.settingsOnly
          ? 'Không gian của bạn, theo cách bạn muốn.'
          : 'Số dư và kết nối ngân hàng trong một nơi.',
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
        if (!widget.setup && !widget.settingsOnly)
          Wrap(
            spacing: 12,
            runSpacing: 8,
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
              TextButton(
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
        ...sections.where(visible),
        if (!widget.setup &&
            !widget.settingsOnly &&
            connection != null &&
            !_manageAdvanced)
          Panel(
            title: 'Ngân hàng của bạn',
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
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(
                        connection['status'] != 'active'
                            ? 'Đã ngắt kết nối'
                            : bankSetupComplete(connection)
                            ? 'Đã kiểm tra giao dịch từ SePay'
                            : connection['sync_status'] == 'running' ||
                                  connection['sync_status'] == 'queued'
                            ? 'Đang kiểm tra giao dịch'
                            : 'Cần hoàn tất thiết lập hoặc kiểm tra lại',
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                for (final a in accounts.where((a) => a['selected'] == true))
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text('${a['bank_code']} · ${a['account_number']}'),
                    subtitle: Text(
                      'Lần kiểm tra: ${friendlyBankTime(a['last_success_at'])}',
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
                if (_syncMessage != null) Text(_syncMessage!),
                if (connection['setup_status'] == 'ready')
                  OutlinedButton.icon(
                    onPressed: _busy ? null : _syncNow,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Kiểm tra giao dịch mới'),
                  ),
                BankTroubleshooting(
                  onOpenSepay: () => launchUrl(
                    Uri.parse('https://my.sepay.vn/transactions'),
                    webOnlyWindowName: '_blank',
                  ),
                ),
                const Text(
                  'Tự kiểm tra khoảng 60 giây/lần khi máy chủ hoạt động. Số dư được tính từ mốc bạn đã xác nhận.',
                ),
                if (connection['status'] == 'active')
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton(
                      onPressed: _busy
                          ? null
                          : () async {
                              final confirmed = await showDialog<bool>(
                                context: context,
                                builder: (context) => AlertDialog(
                                  title: const Text('Ngắt kết nối ngân hàng?'),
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
                                });
                            },
                      child: const Text('Ngắt kết nối'),
                    ),
                  ),
              ],
            ),
          ),
        if (widget.settingsOnly)
          Panel(
            title: 'Trải nghiệm',
            child: ValueListenableBuilder<bool>(
              valueListenable: reducedGlass,
              builder: (context, value, _) => SwitchListTile(
                title: const Text('Giảm hiệu ứng'),
                subtitle: const Text('Nền rõ hơn, ít hiệu ứng kính hơn.'),
                value: value,
                onChanged: setReducedGlass,
              ),
            ),
          ),
        if (widget.setup)
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            spacing: 12,
            runSpacing: 12,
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

String friendlyBankTime(Object? value) {
  final date = DateTime.tryParse(
    value?.toString() ?? '',
  )?.toUtc().add(const Duration(hours: 7));
  if (date == null) return 'Chưa cập nhật';
  return '${dateLabel(date)} · ${date.hour.toString().padLeft(2, '0')}:${date.minute.toString().padLeft(2, '0')}';
}
