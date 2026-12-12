import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'app_repository.dart';
import 'design.dart';
import 'finance.dart';

class BalancePanel extends StatelessWidget {
  const BalancePanel({required this.data, super.key});
  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) => Panel(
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
    super.key,
  });
  final AppRepository repository;
  final VoidCallback onChange;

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
        repo.bankingRequest('GET', '/category-rules'),
        repo.bankingRequest('GET', '/transfers/suggestions'),
      ]);
      if (!mounted) return;
      setState(() {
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

  Future<void> _opening(Map wallet) async {
    final amount = TextEditingController();
    final date = TextEditingController(
      text: DateTime.now().toUtc().toIso8601String(),
    );
    final reason = TextEditingController(text: 'Xác nhận số dư');
    final form = GlobalKey<FormState>();
    final value = await showDialog<Map<String, Object?>>(
      context: context,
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
                TextFormField(
                  controller: date,
                  decoration: const InputDecoration(
                    labelText: 'Mốc số dư (có múi giờ)',
                  ),
                  validator: (v) => parseTransactionTimestamp(v ?? '') == null
                      ? 'Nhập thời điểm ISO-8601 có múi giờ.'
                      : null,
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
    return ScreenContent(
      title: 'Ví & ngân hàng',
      description:
          'Tiền mặt nhập tay. Giao dịch ngân hàng tự cập nhật qua SePay.',
      children: [
        if (_error != null)
          Text(
            _error!,
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        if (_busy) const LinearProgressIndicator(),
        if (_balances != null) BalancePanel(data: _balances!),
        Panel(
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
                            : 'Chưa xác định'} · ${w['as_of'] ?? 'Chưa đồng bộ'}',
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
              if (!(_balances?['items'] as List? ?? []).cast<Map>().any(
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
          title: 'Kết nối SePay',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text(
                '1. Kết nối ngân hàng tại SePay. 2. Tạo API token trong API Access và nhập tại đây. 3. Chọn tài khoản và xác nhận số dư. 4. Cấu hình webhook theo hướng dẫn dưới.',
              ),
              TextField(
                controller: _token,
                obscureText: true,
                autocorrect: false,
                enableSuggestions: false,
                decoration: const InputDecoration(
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
              if (connection != null) ...[
                const SizedBox(height: 12),
                Text(
                  'API: ${connection['status']} · ${connection['environment']}',
                ),
                Text(
                  'Webhook: ${connection['webhook_verified_at'] ?? 'Chưa xác minh'}',
                ),
                Text(
                  'Đồng bộ gần nhất: ${connection['last_sync_at'] ?? 'Chưa đồng bộ'}',
                ),
                if (connection['last_error'] != null)
                  Text(connection['last_error'] as String),
                for (final a in accounts)
                  CheckboxListTile(
                    contentPadding: EdgeInsets.zero,
                    title: Text(
                      '${a['name']} · ${a['bank_code']} ${a['account_number']}',
                    ),
                    subtitle: a['selected'] == true
                        ? const Text(
                            'Đã theo dõi; lịch sử được giữ lại khi ngắt kết nối.',
                          )
                        : null,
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
                const SizedBox(height: 12),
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
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    OutlinedButton(
                      onPressed: _busy
                          ? null
                          : () => _write((repo) async {
                              await repo.bankingRequest(
                                'POST',
                                '/integrations/sepay/sync',
                              );
                            }),
                      child: const Text('Đồng bộ ngay'),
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
      ],
    );
  }
}
