import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';

enum BankLinkStep { prepare, connect, accounts, balance, verify }

int? parseBankAmount(String text) => parseGroupedVnd(text);

bool bankSetupComplete(Map<String, dynamic>? connection) {
  final accounts = (connection?['accounts'] as List? ?? [])
      .cast<Map>()
      .where((a) => a['selected'] == true)
      .toList();
  return connection?['status'] == 'active' &&
      connection?['sync_status'] == 'succeeded' &&
      connection?['last_error'] == null &&
      accounts.isNotEmpty &&
      accounts.every(
        (a) =>
            a['needs_opening_balance'] != true &&
            a['last_success_at'] != null &&
            a['sync_error'] == null,
      );
}

bool bankCanSync(Map<String, dynamic>? connection) =>
    connection?['status'] == 'active' &&
    connection?['setup_status'] == 'ready' &&
    connection?['sync_status'] != 'running' &&
    connection?['sync_status'] != 'queued';

String bankTime(Object? value) => friendlyTime(value, missing: 'Chưa kiểm tra');

/// The server only supplies this key on creation or explicit rotation.
class WebhookKey extends StatelessWidget {
  const WebhookKey({required this.value, super.key});
  final String value;

  @override
  Widget build(BuildContext context) => ExpansionTile(
    tilePadding: EdgeInsets.zero,
    title: const Text('Khóa webhook mới'),
    children: [
      const Text(
        'Nếu dùng webhook, hãy sao chép khóa sang SePay trước khi rời trang. Giữ khóa này riêng tư.',
      ),
      SelectableText(value),
      OutlinedButton.icon(
        icon: const Icon(Icons.copy_outlined),
        label: const Text('Sao chép khóa webhook'),
        onPressed: () async {
          try {
            await Clipboard.setData(ClipboardData(text: value));
            if (context.mounted)
              showNotice(context, 'Đã sao chép khóa webhook.');
          } on PlatformException {
            if (context.mounted)
              showNotice(context, 'Hãy chọn và sao chép khóa thủ công.');
          }
        },
      ),
    ],
  );
}

/// The same resumable flow is used by onboarding and by the wallet screen.
/// Only server-owned data determines readiness. Secrets never enter local storage.
class BankLinkFlow extends StatefulWidget {
  const BankLinkFlow({
    required this.repository,
    required this.onComplete,
    required this.onClose,
    required this.onChange,
    this.onWebhookKey,
    super.key,
  });
  final ApiRepository repository;
  final VoidCallback onComplete;
  final VoidCallback onClose;
  final VoidCallback onChange;
  final ValueChanged<String>? onWebhookKey;

  @override
  State<BankLinkFlow> createState() => _BankLinkFlowState();
}

class _BankLinkFlowState extends State<BankLinkFlow>
    with WidgetsBindingObserver {
  static const _labels = [
    'Chuẩn bị',
    'Kết nối',
    'Tài khoản',
    'Số dư',
    'Kiểm tra',
  ];
  final _token = TextEditingController();
  final _amount = TextEditingController();
  final _selected = <String>{};
  final _form = GlobalKey<FormState>();
  BankLinkStep _step = BankLinkStep.prepare;
  Map<String, dynamic>? _connection;
  String? _issuedKey;
  List<Map<String, dynamic>> _wallets = [];
  bool _loading = true, _busy = false, _showToken = false, _mb = true;
  bool _restored = false;
  Future<void>? _loadingFuture;
  RequestFailure? _error;
  DateTime _balanceAt = DateTime.now().toUtc();
  String? _balanceWallet;
  int? _requestId;
  DateTime? _requestedAt;
  DateTime? _retryAt;
  Timer? _poll;
  final _headingFocus = FocusNode();

  List<Map<String, dynamic>> get _accounts =>
      (_connection?['accounts'] as List? ?? []).cast<Map<String, dynamic>>();
  List<Map<String, dynamic>> get _chosen =>
      _accounts.where((a) => a['selected'] == true).toList();
  List<Map<String, dynamic>> get _missing => _wallets
      .where(
        (w) =>
            w['kind'] == 'bank' &&
            w['active'] == true &&
            w['opening_at'] == null &&
            _chosen.any((a) => a['wallet_id'] == w['wallet_id']),
      )
      .toList();
  bool get _ready =>
      bankSetupComplete(_connection) &&
      (_requestId == null ||
          (_connection?['completed'] as int? ?? 0) >= _requestId!);
  bool get _canRetry => _retryAt == null || !DateTime.now().isBefore(_retryAt!);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load();
    _poll = Timer.periodic(const Duration(seconds: 3), (_) {
      if (!_busy &&
          WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed) {
        if (_retryAt != null && _canRetry) {
          setState(() => _retryAt = null);
        }
        if (_step == BankLinkStep.verify) _load();
      }
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _load();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _poll?.cancel();
    _token.clear();
    _token.dispose();
    _amount.dispose();
    _headingFocus.dispose();
    super.dispose();
  }

  Future<void> _load() =>
      _loadingFuture ??= _fetch().whenComplete(() => _loadingFuture = null);

  Future<void> _fetch() async {
    try {
      final data = await Future.wait([
        widget.repository.bankingRequest('GET', '/integrations/sepay'),
        widget.repository.bankingRequest('GET', '/balances'),
      ]);
      if (!mounted) return;
      setState(() {
        _connection = data[0]['connection'] as Map<String, dynamic>?;
        if (_connection?['status'] != 'active') _issuedKey = null;
        _wallets = (data[1]['items'] as List).cast<Map<String, dynamic>>();
        _selected.retainWhere((id) => _accounts.any((a) => a['id'] == id));
        _selected.addAll(_chosen.map((a) => a['id'] as String));
        if (!_restored) {
          _restored = true;
          _step = _connection?['status'] != 'active'
              ? BankLinkStep.prepare
              : _chosen.isEmpty
              ? BankLinkStep.accounts
              : _missing.isNotEmpty
              ? BankLinkStep.balance
              : BankLinkStep.verify;
        }
        _loading = false;
      });
    } on RequestFailure catch (e) {
      if (mounted)
        setState(() {
          _error = e;
          _loading = false;
        });
    }
  }

  Future<bool> _run(Future<void> Function() action) async {
    if (_busy) return false;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await action();
      if (_loadingFuture != null) await _loadingFuture;
      await _load();
      widget.onChange();
      return mounted && _error == null;
    } on RequestFailure catch (e) {
      if (mounted)
        setState(() {
          _error = e;
          if (e.retryAfter != null) {
            _retryAt = DateTime.now().add(Duration(seconds: e.retryAfter!));
          }
        });
      return false;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _go(BankLinkStep step) {
    if (_step == BankLinkStep.connect && step != BankLinkStep.connect)
      _token.clear();
    setState(() {
      _step = step;
      _error = null;
    });
    _headingFocus.requestFocus();
  }

  Future<void> _open(String url) async {
    final opened = await launchUrl(Uri.parse(url), webOnlyWindowName: '_blank');
    if (!opened && mounted) {
      setState(
        () => _error = const RequestFailure(
          'Không mở được SePay. Cho phép mở tab mới rồi thử lại.',
        ),
      );
    }
  }

  Future<void> _saveToken() async {
    if (_token.text.trim().isEmpty) {
      setState(
        () => _error = const RequestFailure(
          'Dán API token từ SePay để tiếp tục.',
        ),
      );
      return;
    }
    if (await _run(() async {
      final saved = await widget.repository.bankingRequest(
        'PUT',
        '/integrations/sepay',
        body: {'api_token': _token.text.trim()},
      );
      if (!mounted) return;
      _token.clear();
      if (saved['webhook_secret'] case final String key) {
        _issuedKey = key;
        widget.onWebhookKey?.call(key);
      }
    }))
      _go(BankLinkStep.accounts);
  }

  Future<void> _saveAccounts() async {
    if (await _run(() async {
      await widget.repository.bankingRequest(
        'POST',
        '/integrations/sepay/accounts',
        body: {'account_ids': _selected.toList()},
      );
    })) {
      _go(_missing.isEmpty ? BankLinkStep.verify : BankLinkStep.balance);
      if (_missing.isEmpty) await _sync();
    }
  }

  Future<void> _saveBalance() async {
    if (!_form.currentState!.validate() || _missing.isEmpty) return;
    final wallet = _missing.first;
    if (await _run(() async {
      await widget.repository.bankingRequest(
        'PUT',
        '/wallets/${wallet['wallet_id']}/opening-balance',
        body: {
          'amount_vnd': parseBankAmount(_amount.text),
          'as_of': _balanceAt.toIso8601String(),
          'reason': 'Thiết lập ví ngân hàng',
        },
      );
      _amount.clear();
      _balanceWallet = null;
    })) {
      if (_missing.isEmpty) {
        _go(BankLinkStep.verify);
        await _sync();
      }
    }
  }

  Future<void> _sync() async {
    if (!_canRetry || !bankCanSync(_connection)) return;
    await _run(() async {
      final result = await widget.repository.bankingRequest(
        'POST',
        '/integrations/sepay/sync',
      );
      if (mounted)
        setState(() {
          _requestId = result['request_id'] as int;
          _requestedAt = DateTime.now();
        });
    });
  }

  Future<void> _date() async {
    final vn = _balanceAt.toUtc().add(const Duration(hours: 7));
    final now = DateTime.now().toUtc().add(const Duration(hours: 7));
    final day = await showDatePicker(
      context: context,
      initialDate: vn,
      firstDate: DateTime(2000),
      lastDate: now,
      helpText: 'Ngày xác nhận số dư',
    );
    if (day == null || !mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay(hour: vn.hour, minute: vn.minute),
      helpText: 'Giờ Việt Nam',
    );
    if (time == null || !mounted) return;
    setState(
      () => _balanceAt = DateTime.utc(
        day.year,
        day.month,
        day.day,
        time.hour,
        time.minute,
      ).subtract(const Duration(hours: 7)),
    );
  }

  Widget _notice(String text, {bool warning = false}) => Container(
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: warning
          ? SomayColor.of(context).amberWash
          : SomayColor.of(context).wash,
      borderRadius: BorderRadius.circular(SomayRadius.control),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(
          warning ? Icons.info_outline : Icons.shield_outlined,
          size: 20,
          color: warning
              ? SomayColor.of(context).amber
              : SomayColor.of(context).accent,
        ),
        const SizedBox(width: 12),
        Expanded(child: Text(text)),
      ],
    ),
  );

  Widget _prepare() => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        'Ngân hàng bạn muốn theo dõi',
        style: Theme.of(context).textTheme.titleLarge,
      ),
      const SizedBox(height: 16),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          ChoiceChip(
            label: const Text('MB Bank'),
            selected: _mb,
            onSelected: (_) => setState(() => _mb = true),
          ),
          ChoiceChip(
            label: const Text('Ngân hàng khác'),
            selected: !_mb,
            onSelected: (_) => setState(() => _mb = false),
          ),
        ],
      ),
      const SizedBox(height: 20),
      Text(
        _mb ? 'Kết nối MB một lần trên SePay' : 'Kết nối ngân hàng trên SePay',
        style: Theme.of(context).textTheme.titleMedium,
      ),
      const SizedBox(height: 12),
      const Text(
        '1. Đăng nhập hoặc tạo tài khoản SePay của bạn.\n\n'
        '2. Vào Ngân hàng → Kết nối thêm, chọn ngân hàng và tài khoản chính.\n\n'
        '3. Làm theo hướng dẫn xác thực của SePay, sau đó quay lại đây.',
      ),
      const SizedBox(height: 20),
      OutlinedButton.icon(
        onPressed: () => _open('https://my.sepay.vn'),
        icon: const Icon(Icons.open_in_new),
        label: const Text('Mở SePay để liên kết'),
      ),
      const SizedBox(height: SomayGap.control),
      TextButton(
        onPressed: () => _open(
          _mb
              ? 'https://docs.sepay.vn/ket-noi-mb-api.html'
              : 'https://docs.sepay.vn/them-tai-khoan-ngan-hang.html',
        ),
        child: const Text('Xem hướng dẫn có hình ảnh'),
      ),
      const SizedBox(height: 16),
      _notice(
        'Bạn xác thực ngân hàng tại SePay. Sổ Mây không yêu cầu mật khẩu ngân hàng hoặc mã OTP.',
      ),
    ],
  );

  Widget _connect() => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        'Cho phép Sổ Mây đọc giao dịch',
        style: Theme.of(context).textTheme.titleLarge,
      ),
      const SizedBox(height: 12),
      const Text(
        'Lấy API token trên SePay rồi dán vào ô bên dưới. Bạn chỉ cần làm một lần cho kết nối này.',
      ),
      const SizedBox(height: 16),
      ExpansionTile(
        tilePadding: EdgeInsets.zero,
        title: const Text('Lấy mã kết nối ở đâu?'),
        childrenPadding: const EdgeInsets.only(bottom: 16),
        children: [
          const Text(
            'Trên SePay: Cấu hình Công ty → API Access → Thêm API. '
            'Đặt tên “Sổ Mây”, chọn Hoạt động, lưu rồi sao chép API token. '
            'Dùng chế độ thật, không bật Test mode.',
          ),
          TextButton.icon(
            onPressed: () => _open(
              'https://developer.sepay.vn/vi/sepay-api/v2/tao-api-token',
            ),
            icon: const Icon(Icons.open_in_new),
            label: const Text('Mở hướng dẫn lấy API token'),
          ),
        ],
      ),
      const SizedBox(height: 12),
      TextField(
        controller: _token,
        obscureText: !_showToken,
        autocorrect: false,
        enableSuggestions: false,
        enableIMEPersonalizedLearning: false,
        onSubmitted: (_) {
          if (!_busy && _canRetry) _saveToken();
        },
        decoration: InputDecoration(
          labelText: 'Mã kết nối SePay — API token',
          helperText: 'Dán mã đã sao chép từ SePay.',
          suffixIcon: IconButton(
            tooltip: _showToken ? 'Ẩn mã kết nối' : 'Hiện mã kết nối',
            onPressed: () => setState(() => _showToken = !_showToken),
            icon: Icon(_showToken ? Icons.visibility_off : Icons.visibility),
          ),
        ),
      ),
      const SizedBox(height: 20),
      _notice(
        'Mã được mã hóa trên máy chủ Sổ Mây. App dùng mã để đọc tài khoản và giao dịch; '
        'API token SePay có quyền rộng, vì vậy hãy giữ mã riêng tư.',
      ),
    ],
  );

  bool _unavailable(Map a) {
    final metadata = a['provider_metadata'] as Map? ?? {};
    return metadata['active'] == false ||
        metadata['active'] == 0 ||
        metadata['va_only'] == true ||
        metadata['va_only'] == 1;
  }

  Widget _accountList() => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        'Chọn tài khoản để tạo ví',
        style: Theme.of(context).textTheme.titleLarge,
      ),
      const SizedBox(height: 12),
      const Text('Chỉ các tài khoản bạn chọn mới được theo dõi trong Sổ Mây.'),
      const SizedBox(height: 16),
      if (_accounts.isEmpty)
        _notice(
          'Chưa thấy tài khoản. Hãy kết nối ngân hàng trên SePay rồi làm mới danh sách.',
          warning: true,
        ),
      for (final a in _accounts)
        Padding(
          padding: const EdgeInsets.only(bottom: SomayGap.control),
          child: Container(
            decoration: BoxDecoration(
              color: _selected.contains(a['id'])
                  ? SomayColor.of(context).wash
                  : SomayColor.of(context).input,
              border: Border.all(color: SomayColor.of(context).line),
              borderRadius: BorderRadius.circular(SomayRadius.control),
            ),
            child: CheckboxListTile(
              value: a['selected'] == true || _selected.contains(a['id']),
              title: Text('${a['bank_code']} · ${a['account_number']}'),
              subtitle: Text(
                '${a['name']}\n${a['selected'] == true
                    ? 'Đang theo dõi'
                    : _unavailable(a)
                    ? 'Chưa hỗ trợ đầy đủ thu–chi. Kiểm tra tài khoản chính trên SePay.'
                    : 'Có thể thêm vào Sổ Mây'}',
              ),
              controlAffinity: ListTileControlAffinity.leading,
              onChanged: _busy || a['selected'] == true || _unavailable(a)
                  ? null
                  : (checked) => setState(() {
                      if (checked == true) {
                        _selected.add(a['id'] as String);
                      } else {
                        _selected.remove(a['id']);
                      }
                    }),
            ),
          ),
        ),
      OutlinedButton.icon(
        onPressed: _busy || !_canRetry
            ? null
            : () => _run(() async {
                await widget.repository.bankingRequest(
                  'POST',
                  '/integrations/sepay/refresh-accounts',
                );
              }),
        icon: const Icon(Icons.refresh),
        label: const Text('Làm mới danh sách'),
      ),
      const SizedBox(height: SomayGap.control),
      ActionRow(
        secondary: [
          TextButton(
            onPressed: () => _open('https://my.sepay.vn/bankaccount'),
            child: const Text('Thêm ngân hàng trên SePay'),
          ),
          TextButton(
            onPressed: _busy ? null : () => _go(BankLinkStep.connect),
            child: const Text('Đổi mã kết nối'),
          ),
        ],
      ),
    ],
  );

  Widget _balance() {
    if (_missing.isEmpty)
      return _notice(
        'Các ví đã có số dư bắt đầu. Tiếp tục để kiểm tra giao dịch.',
      );
    final w = _missing.first;
    if (_balanceWallet != w['wallet_id']) {
      _balanceWallet = w['wallet_id'] as String;
      _amount.clear();
      _balanceAt = DateTime.now().toUtc();
    }
    return Form(
      key: _form,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'Số dư bắt đầu của bạn',
            style: Theme.of(context).textTheme.titleLarge,
          ),
          const SizedBox(height: 12),
          Text(
            '${w['bank_code']} · ${w['account_number']}',
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 8),
          Text(
            'Còn ${_missing.length} ví cần xác nhận. Xem số dư trên app ngân hàng và nhập bên dưới.',
          ),
          const SizedBox(height: 20),
          TextFormField(
            controller: _amount,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
              labelText: 'Số dư bắt đầu',
              suffixText: '₫',
              hintText: 'Ví dụ: 1.000.000',
            ),
            onChanged: (_) => setState(() {}),
            validator: (value) => parseBankAmount(value ?? '') == null
                ? 'Nhập số tiền VND từ 0, không có phần thập phân.'
                : null,
          ),
          const SizedBox(height: 8),
          Text(
            parseBankAmount(_amount.text) == null
                ? 'Số tiền chưa được xác nhận'
                : money(parseBankAmount(_amount.text)!),
          ),
          const SizedBox(height: 16),
          const Text('Số dư này được xác nhận tại'),
          Text(
            bankTime(_balanceAt.toIso8601String()),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const Text('Giờ Việt Nam (UTC+7)'),
          Wrap(
            spacing: 8,
            children: [
              TextButton.icon(
                onPressed: _date,
                icon: const Icon(Icons.calendar_month_outlined),
                label: const Text('Đổi ngày giờ'),
              ),
              TextButton(
                onPressed: () =>
                    setState(() => _balanceAt = DateTime.now().toUtc()),
                child: const Text('Dùng thời điểm hiện tại'),
              ),
            ],
          ),
          const SizedBox(height: 12),
          _notice(
            'Sổ Mây theo dõi giao dịch sau mốc này. Các giao dịch đã nằm trong số dư bắt đầu sẽ không được cộng lại. '
            'Nếu vừa chuyển tiền, kiểm tra lại cả số dư và thời điểm trước khi xác nhận.',
          ),
        ],
      ),
    );
  }

  Widget _verify() {
    final pending =
        _connection?['sync_status'] == 'queued' ||
        (_connection?['sync_status'] != 'error' &&
            _connection?['status'] == 'active' &&
            _requestId != null &&
            (_connection?['completed'] as int? ?? 0) < _requestId!);
    final longWait =
        _requestedAt != null &&
        DateTime.now().difference(_requestedAt!).inSeconds >= 30;
    final title = _ready
        ? 'Ví ngân hàng đã sẵn sàng'
        : pending
        ? 'Đang kiểm tra giao dịch'
        : 'Kiểm tra kết nối của bạn';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            Icon(
              _ready ? Icons.check_circle_outline : Icons.sync,
              color: _ready
                  ? SomayColor.of(context).positive
                  : SomayColor.of(context).accent,
              size: 32,
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Text(title, style: Theme.of(context).textTheme.titleLarge),
            ),
          ],
        ),
        const SizedBox(height: 20),
        for (final a in _chosen)
          ListTile(
            contentPadding: EdgeInsets.zero,
            title: Text('${a['bank_code']} · ${a['account_number']}'),
            subtitle: Text(
              'Lần kiểm tra: ${bankTime(a['last_success_at'])}\n'
              'Giao dịch gần nhất: ${a['last_transaction_at'] == null ? 'Chưa có sau mốc bắt đầu' : bankTime(a['last_transaction_at'])}',
            ),
          ),
        if (_ready)
          _notice(
            'Đã kiểm tra dữ liệu từ SePay. Khi có giao dịch mới do SePay cung cấp, Sổ Mây sẽ tự cập nhật.',
          ),
        if (!_ready && pending) ...[
          const LinearProgressIndicator(),
          const SizedBox(height: 16),
          Text(
            longWait
                ? 'Đồng bộ đang cần thêm thời gian. Bạn có thể về Ví và tiếp tục sử dụng app.'
                : 'Đang chờ kết quả từ máy chủ. Bạn không cần giữ màn hình này mở.',
          ),
        ],
        if (_connection?['last_error'] != null) ...[
          const SizedBox(height: 16),
          _notice(
            'Thông báo lần kiểm tra gần nhất: ${_connection!['last_error']}',
            warning: true,
          ),
        ],
        const SizedBox(height: 16),
        if (!pending && bankCanSync(_connection))
          OutlinedButton.icon(
            onPressed: _busy || !_canRetry ? null : _sync,
            icon: const Icon(Icons.refresh),
            label: const Text('Kiểm tra giao dịch mới'),
          ),
        const SizedBox(height: SomayGap.control),
        ActionRow(
          secondary: [
            TextButton(
              onPressed: _busy ? null : () => _go(BankLinkStep.accounts),
              child: const Text('Thêm tài khoản theo dõi'),
            ),
            TextButton(
              onPressed: _busy ? null : () => _go(BankLinkStep.connect),
              child: const Text('Cập nhật mã kết nối'),
            ),
          ],
        ),
        BankTroubleshooting(
          onOpenSepay: () => _open('https://my.sepay.vn/transactions'),
        ),
        const SizedBox(height: 12),
        Text(
          'Tự kiểm tra khoảng 15–60 giây/lần khi máy chủ hoạt động. '
          'Thời gian nhận giao dịch còn phụ thuộc ngân hàng và SePay.',
          style: TextStyle(color: SomayColor.of(context).muted),
        ),
      ],
    );
  }

  Widget _errorPanel() {
    final error = _error!;
    final help = switch (error.code) {
      'NO_BANK_ACCOUNTS' => 'Mở SePay, liên kết tài khoản chính rồi thử lại.',
      'SEPAY_TOKEN_INVALID' =>
        'Kiểm tra mã còn hoạt động và được tạo ở chế độ thật. Bạn có thể lấy mã mới trên SePay.',
      'ACCOUNT_ALREADY_CONNECTED' =>
        'Đăng nhập tài khoản Sổ Mây đã sở hữu ví này. Không cần tạo thêm một kết nối.',
      'SEPAY_RATE_LIMITED' =>
        'SePay đang giới hạn truy cập. Vui lòng chờ trước khi thử lại.',
      _ => 'Các bước đã lưu vẫn được giữ. Kiểm tra thông tin rồi thử lại.',
    };
    return Semantics(
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: SomayColor.of(context).roseWash,
          borderRadius: BorderRadius.circular(SomayRadius.control),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.error_outline, color: SomayColor.of(context).rose),
                const SizedBox(width: SomayGap.field),
                Expanded(child: Text(error.message)),
              ],
            ),
            const SizedBox(height: 8),
            Text(help),
            if (!_canRetry)
              const Text('Nút thử lại sẽ khả dụng sau thời gian chờ.'),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (!_restored)
      return ScreenContent(
        title: 'Liên kết ngân hàng',
        children: [
          if (_error != null) _errorPanel(),
          FilledButton(onPressed: _load, child: const Text('Thử tải lại')),
          TextButton(onPressed: widget.onClose, child: const Text('Về Ví')),
        ],
      );
    final body = switch (_step) {
      BankLinkStep.prepare => _prepare(),
      BankLinkStep.connect => _connect(),
      BankLinkStep.accounts => _accountList(),
      BankLinkStep.balance => _balance(),
      BankLinkStep.verify => _verify(),
    };
    final primaryLabel = switch (_step) {
      BankLinkStep.prepare => 'Tôi đã liên kết trên SePay',
      BankLinkStep.connect => 'Kiểm tra và tiếp tục',
      BankLinkStep.accounts => 'Theo dõi tài khoản đã chọn',
      BankLinkStep.balance =>
        _missing.isEmpty ? 'Tiếp tục kiểm tra' : 'Xác nhận số dư',
      BankLinkStep.verify => _ready ? 'Xem ví của tôi' : 'Về Ví, kiểm tra sau',
    };
    Future<void> next() async {
      switch (_step) {
        case BankLinkStep.prepare:
          _go(BankLinkStep.connect);
        case BankLinkStep.connect:
          await _saveToken();
        case BankLinkStep.accounts:
          await _saveAccounts();
        case BankLinkStep.balance:
          if (_missing.isEmpty) {
            _go(BankLinkStep.verify);
            await _sync();
          } else {
            await _saveBalance();
          }
        case BankLinkStep.verify:
          if (_ready) {
            widget.onComplete();
          } else {
            widget.onClose();
          }
      }
    }

    final disabled =
        _busy ||
        !_canRetry ||
        (_step == BankLinkStep.accounts && _selected.isEmpty);
    final panel = GlassSurface(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Focus(
            focusNode: _headingFocus,
            child: Semantics(
              header: true,
              child: Text(
                'Bước ${_step.index + 1} / 5 · ${_labels[_step.index]}',
                style: TextStyle(
                  color: SomayColor.of(context).accent,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ),
          const SizedBox(height: 12),
          LinearProgressIndicator(value: (_step.index + 1) / 5),
          const SizedBox(height: 24),
          body,
          if (_error != null) ...[const SizedBox(height: 16), _errorPanel()],
          const SizedBox(height: 24),
          ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 52),
            child: FilledButton(
              onPressed: disabled ? null : next,
              child: _busy
                  ? const SizedBox(
                      width: 22,
                      height: 22,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : Text(primaryLabel, textAlign: TextAlign.center),
            ),
          ),
          const SizedBox(height: 8),
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            spacing: 8,
            children: [
              if (_step.index > 0)
                TextButton(
                  onPressed: _busy
                      ? null
                      : () => _go(BankLinkStep.values[_step.index - 1]),
                  child: const Text('Quay lại'),
                ),
              if (_step != BankLinkStep.verify)
                TextButton(
                  onPressed: _busy ? null : widget.onClose,
                  child: const Text('Thiết lập sau'),
                ),
            ],
          ),
          if (_issuedKey case final key?) WebhookKey(value: key),
        ],
      ),
    );
    return ScreenContent(
      title: 'Liên kết ngân hàng',
      description: 'Tự động ghi nhận thu–chi, bắt đầu từ ngân hàng của bạn.',
      children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 960),
            child: LayoutBuilder(
              builder: (context, bounds) {
                if (bounds.maxWidth < 900) return panel;
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    SizedBox(
                      width: 220,
                      child: Padding(
                        padding: const EdgeInsets.only(top: 16, right: 24),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            for (var i = 0; i < _labels.length; i++)
                              Padding(
                                padding: const EdgeInsets.only(bottom: 24),
                                child: Row(
                                  children: [
                                    Icon(
                                      i == _step.index
                                          ? Icons.radio_button_checked
                                          : Icons.radio_button_unchecked,
                                      size: 20,
                                      color: i == _step.index
                                          ? SomayColor.of(context).accent
                                          : SomayColor.of(context).muted,
                                    ),
                                    const SizedBox(width: 12),
                                    Expanded(
                                      child: Text(
                                        '${i + 1}. ${_labels[i]}',
                                        style: TextStyle(
                                          fontWeight: i == _step.index
                                              ? FontWeight.w700
                                              : FontWeight.w400,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            const Text(
                              'Thực hiện một lần.\nCác bước đã lưu được giữ lại khi bạn quay lại.',
                            ),
                          ],
                        ),
                      ),
                    ),
                    Expanded(child: panel),
                  ],
                );
              },
            ),
          ),
        ),
      ],
    );
  }
}

class BankTroubleshooting extends StatelessWidget {
  const BankTroubleshooting({required this.onOpenSepay, super.key});
  final VoidCallback onOpenSepay;
  @override
  Widget build(BuildContext context) => ExpansionTile(
    tilePadding: EdgeInsets.zero,
    title: const Text('Chưa thấy giao dịch?'),
    children: [
      const Text(
        '1. Kiểm tra khoản tiền đã xuất hiện trong giao dịch SePay chưa.\n\n'
        '2. Kiểm tra đúng tài khoản đang theo dõi trong Sổ Mây.\n\n'
        '3. Giao dịch phải sau mốc số dư bắt đầu.\n\n'
        '4. Bấm “Kiểm tra giao dịch mới” và xem kết quả. '
        'Nếu SePay chưa có dữ liệu, Sổ Mây cũng chưa thể nhận khoản này.',
      ),
      TextButton.icon(
        onPressed: onOpenSepay,
        icon: const Icon(Icons.open_in_new),
        label: const Text('Xem giao dịch trên SePay'),
      ),
    ],
  );
}
