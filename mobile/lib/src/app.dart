import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'app_repository.dart';
import 'banking_screen.dart';
import 'dashboard.dart';
import 'demo_repository.dart';
import 'design.dart';
import 'finance.dart';
import 'insights.dart';
import 'ledger.dart';
import 'savings_screen.dart';

class DemoApp extends StatefulWidget {
  const DemoApp({required this.offlineDemo, super.key});

  final bool offlineDemo;

  @override
  State<DemoApp> createState() => _DemoAppState();
}

class _DemoAppState extends State<DemoApp> {
  late Future<AppRepository> _data = _load();
  ApiRepository? _api;
  DemoAccount? _account;
  bool _closing = false;

  Future<AppRepository> _load() async {
    if (widget.offlineDemo)
      return FixtureRepository(await DemoRepository.load(rootBundle));
    return _api ??= ApiRepository(onExpired: _expired);
  }

  void _expired() {
    if (!mounted || _account == null) return;
    setState(() => _account = null);
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text('Phiên đã hết hạn. Vui lòng đăng nhập lại.'),
      ),
    );
  }

  Future<void> _logout(AppRepository repository) async {
    if (_closing) return;
    _closing = true;
    try {
      await repository.signOut();
    } on RequestFailure catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(error.message)));
      }
    } finally {
      _closing = false;
      if (mounted) setState(() => _account = null);
    }
  }

  @override
  void dispose() {
    _api?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<AppRepository>(
    future: _data,
    builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) {
        return const Scaffold(body: Center(child: CircularProgressIndicator()));
      }
      final repository = snapshot.data;
      if (repository == null) {
        return Scaffold(
          body: Center(
            child: RetryPanel(retry: () => setState(() => _data = _load())),
          ),
        );
      }
      final account = _account;
      return account == null
          ? _Login(
              repository: repository,
              onLogin: (account) => setState(() => _account = account),
            )
          : _Workspace(
              key: ValueKey(account),
              account: account,
              repository: repository,
              onLogout: () => _logout(repository),
            );
    },
  );
}

class _Login extends StatefulWidget {
  const _Login({required this.repository, required this.onLogin});
  final AppRepository repository;
  final ValueChanged<DemoAccount> onLogin;

  @override
  State<_Login> createState() => _LoginState();
}

class _LoginState extends State<_Login> {
  final _form = GlobalKey<FormState>();
  final _password = TextEditingController();
  final _userId = TextEditingController();
  bool _personal = false;
  DemoAccount _account = DemoAccount.u001;
  bool _showPassword = false;
  bool _submitting = false;
  String? _error;

  @override
  void dispose() {
    _password.dispose();
    _userId.dispose();
    super.dispose();
  }

  Future<void> _enter() async {
    if (_submitting || !_form.currentState!.validate()) return;
    final account = _account;
    setState(() {
      _error = null;
      _submitting = true;
    });
    try {
      final repo = widget.repository;
      if (_personal && repo is ApiRepository) {
        await repo.signInPersonal(_userId.text.trim(), _password.text);
      } else {
        await repo.signIn(account, _password.text);
      }
      if (mounted) widget.onLogin(account);
    } on RequestFailure catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: LayoutBuilder(
        builder: (context, bounds) {
          final padding = bounds.maxWidth >= 720 ? 32.0 : 16.0;
          return SingleChildScrollView(
            padding: EdgeInsets.all(padding),
            child: ConstrainedBox(
              constraints: BoxConstraints(
                minHeight: (bounds.maxHeight - padding * 2)
                    .clamp(0.0, double.infinity)
                    .toDouble(),
              ),
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 900),
                  child: ResponsivePair(
                    first: const _Welcome(),
                    second: Panel(
                      title: 'Đăng nhập',
                      child: Form(
                        key: _form,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (!widget.repository.sample)
                              SwitchListTile(
                                contentPadding: EdgeInsets.zero,
                                title: const Text('Tài khoản cá nhân'),
                                value: _personal,
                                onChanged: _submitting
                                    ? null
                                    : (v) => setState(() => _personal = v),
                              ),
                            if (_personal)
                              TextFormField(
                                controller: _userId,
                                decoration: const InputDecoration(
                                  labelText: 'Tên đăng nhập',
                                ),
                                validator: (v) => (v ?? '').trim().isEmpty
                                    ? 'Nhập tên đăng nhập.'
                                    : null,
                              )
                            else
                              DropdownButtonFormField<DemoAccount>(
                                initialValue: _account,
                                isExpanded: true,
                                decoration: const InputDecoration(
                                  labelText: 'Tài khoản demo',
                                ),
                                items: [
                                  for (final account in DemoAccount.values)
                                    DropdownMenuItem(
                                      value: account,
                                      child: Text(
                                        '${account.id} · ${account.description}',
                                        overflow: TextOverflow.ellipsis,
                                      ),
                                    ),
                                ],
                                onChanged: (account) {
                                  if (account != null) _account = account;
                                },
                              ),
                            const SizedBox(height: 12),
                            TextFormField(
                              controller: _password,
                              obscureText: !_showPassword,
                              autocorrect: false,
                              enableSuggestions: false,
                              textInputAction: TextInputAction.done,
                              onFieldSubmitted: (_) => _enter(),
                              decoration: InputDecoration(
                                labelText: _personal
                                    ? 'Mật khẩu'
                                    : 'Mật khẩu demo',
                                helperText: _personal
                                    ? null
                                    : 'Mật khẩu mẫu là demo',
                                suffixIcon: IconButton(
                                  onPressed: () => setState(
                                    () => _showPassword = !_showPassword,
                                  ),
                                  tooltip: _showPassword
                                      ? 'Ẩn mật khẩu'
                                      : 'Hiện mật khẩu',
                                  icon: Icon(
                                    _showPassword
                                        ? Icons.visibility_off_outlined
                                        : Icons.visibility_outlined,
                                  ),
                                ),
                              ),
                              validator: (value) => (value ?? '').isEmpty
                                  ? 'Nhập mật khẩu.'
                                  : null,
                            ),
                            const SizedBox(height: 18),
                            if (_error case final error?) ...[
                              Text(
                                error,
                                style: TextStyle(
                                  color: Theme.of(context).colorScheme.error,
                                ),
                              ),
                              const SizedBox(height: 8),
                            ],
                            FilledButton(
                              onPressed: _submitting ? null : _enter,
                              child: Text(
                                _submitting
                                    ? 'Đang đăng nhập…'
                                    : 'Vào không gian tài chính',
                              ),
                            ),
                            const SizedBox(height: 10),
                            Text(
                              widget.repository.sample
                                  ? 'Bản mô phỏng dùng dữ liệu mẫu trong phiên.'
                                  : 'Bản Flutter kết nối máy chủ Sổ Mây.',
                              style: const TextStyle(color: SomayColor.muted),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          );
        },
      ),
    ),
  );
}

class _Welcome extends StatelessWidget {
  const _Welcome();

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(24),
    decoration: BoxDecoration(
      color: SomayColor.deep,
      borderRadius: BorderRadius.circular(14),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const DefaultTextStyle(
          style: TextStyle(color: Colors.white),
          child: Brand(),
        ),
        const SizedBox(height: 28),
        Text(
          'Hiểu dòng tiền.\nChủ động kế hoạch.',
          style: Theme.of(context).textTheme.headlineMedium?.copyWith(
            color: Colors.white,
            fontWeight: FontWeight.w800,
          ),
        ),
        const SizedBox(height: 12),
        const Text(
          'Theo dõi thu chi, xem xu hướng và tính thời gian dành dụm cho mục tiêu.',
          style: TextStyle(color: Color(0xFFC4DBD1), height: 1.5),
        ),
      ],
    ),
  );
}

enum _Destination {
  dashboard('Tổng quan', Icons.dashboard_outlined),
  ledger('Thu chi', Icons.receipt_long_outlined),
  forecast('Dự báo', Icons.show_chart),
  alerts('Cảnh báo', Icons.notifications_none_outlined),
  savings('Tiết kiệm', Icons.savings_outlined),
  banking('Ví & NH', Icons.account_balance_wallet_outlined);

  const _Destination(this.label, this.icon);
  final String label;
  final IconData icon;
}

class _Workspace extends StatefulWidget {
  const _Workspace({
    required this.account,
    required this.repository,
    required this.onLogout,
    super.key,
  });

  final DemoAccount account;
  final AppRepository repository;
  final VoidCallback onLogout;

  @override
  State<_Workspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<_Workspace> with WidgetsBindingObserver {
  final _ledger = GlobalKey<LedgerScreenState>();
  _Destination _page = _Destination.dashboard;
  bool _offline = false;
  late Future<List<Entry>> _entries = widget.repository.entries();

  Timer? _poll;
  bool _refreshing = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (!widget.repository.sample)
      _poll = Timer.periodic(const Duration(seconds: 15), (_) {
        if (WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed)
          _refresh();
      });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && !widget.repository.sample)
      _refresh();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _poll?.cancel();
    super.dispose();
  }

  Future<void> _refresh() async {
    if (_refreshing) return;
    _refreshing = true;
    try {
      final entries = await widget.repository.entries();
      if (mounted) setState(() => _entries = Future.value(entries));
    } on RequestFailure {
      // Preserve visible data during a transient polling failure.
    } finally {
      _refreshing = false;
    }
  }

  void _select(_Destination page) {
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() => _page = page);
  }

  void _newEntry() {
    _select(_Destination.ledger);
    _ledger.currentState?.addEntry();
  }

  Future<void> _settings() async {
    final value = await showDialog<bool>(
      context: context,
      builder: (context) => SimpleDialog(
        title: const Text('Kiểm thử bản demo'),
        children: [
          SwitchListTile(
            title: const Text('Giả lập lỗi kết nối'),
            value: _offline,
            onChanged: (value) => Navigator.pop(context, value),
          ),
        ],
      ),
    );
    if (value != null && mounted) setState(() => _offline = value);
  }

  @override
  Widget build(BuildContext context) {
    final account = widget.account;
    final wide = MediaQuery.sizeOf(context).width >= 900;
    final body = FutureBuilder<List<Entry>>(
      future: _entries,
      builder: (context, snapshot) {
        if (snapshot.hasError) {
          return ScreenContent(
            title: _page.label,
            description: 'Không tải được dữ liệu tài khoản.',
            children: [RetryPanel(retry: _refresh)],
          );
        }
        final entries = snapshot.data;
        if (entries == null)
          return const Center(child: CircularProgressIndicator());
        if (_offline && _page != _Destination.savings) {
          return ScreenContent(
            title: _page.label,
            description: 'Đang giả lập lỗi kết nối trong phiên demo.',
            children: [
              RetryPanel(retry: () => setState(() => _offline = false)),
            ],
          );
        }
        return IndexedStack(
          index: _page.index,
          children: [
            DashboardScreen(
              repository: widget.repository,
              entries: entries,
              openLedger: () => _select(_Destination.ledger),
              addEntry: _newEntry,
            ),
            LedgerScreen(
              key: _ledger,
              repository: widget.repository,
              account: account,
              entries: entries,
              onChange: _refresh,
            ),
            ForecastScreen(repository: widget.repository, entries: entries),
            AlertsScreen(repository: widget.repository, entries: entries),
            SavingsScreen(repository: widget.repository),
            BankingScreen(repository: widget.repository, onChange: _refresh),
          ],
        );
      },
    );

    return Scaffold(
      appBar: wide
          ? null
          : AppBar(
              title: const Brand(),
              actions: [
                Tooltip(
                  message: 'Tài khoản',
                  child: Text(
                    widget.repository is ApiRepository
                        ? (widget.repository as ApiRepository).userId ??
                              account.id
                        : account.id,
                  ),
                ),
                PopupMenuButton<String>(
                  tooltip: 'Tùy chọn tài khoản',
                  onSelected: (value) {
                    if (value == 'demo') {
                      _settings();
                    } else {
                      widget.onLogout();
                    }
                  },
                  itemBuilder: (context) => [
                    if (widget.repository.sample)
                      const PopupMenuItem(
                        value: 'demo',
                        child: Text('Kiểm thử bản demo'),
                      ),
                    const PopupMenuItem(
                      value: 'logout',
                      child: Text('Đổi tài khoản'),
                    ),
                  ],
                ),
              ],
            ),
      body: SafeArea(
        top: wide,
        bottom: wide,
        child: Row(
          children: [
            if (wide)
              _Sidebar(
                key: const ValueKey('navigation'),
                account: account,
                userId: widget.repository is ApiRepository
                    ? (widget.repository as ApiRepository).userId
                    : null,
                personal:
                    widget.repository is ApiRepository &&
                    !(widget.repository as ApiRepository).isDemo,
                page: _page,
                select: _select,
                settings: widget.repository.sample ? _settings : null,
                logout: widget.onLogout,
              ),
            Expanded(key: const ValueKey('content'), child: body),
          ],
        ),
      ),
      bottomNavigationBar: wide
          ? null
          : NavigationBar(
              selectedIndex: _page.index,
              onDestinationSelected: (index) =>
                  _select(_Destination.values[index]),
              labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
              destinations: [
                for (final page in _Destination.values)
                  NavigationDestination(
                    icon: Icon(page.icon),
                    label: page.label,
                  ),
              ],
            ),
    );
  }
}

class _Sidebar extends StatelessWidget {
  const _Sidebar({
    required this.account,
    required this.page,
    required this.select,
    required this.settings,
    required this.logout,
    this.userId,
    this.personal = false,
    super.key,
  });

  final DemoAccount account;
  final _Destination page;
  final ValueChanged<_Destination> select;
  final VoidCallback? settings;
  final VoidCallback logout;
  final String? userId;
  final bool personal;

  @override
  Widget build(BuildContext context) => Container(
    width: 224,
    decoration: const BoxDecoration(
      color: Color(0xFFF5F8F6),
      border: Border(right: BorderSide(color: SomayColor.line)),
    ),
    child: ListView(
      padding: const EdgeInsets.symmetric(vertical: 22, horizontal: 14),
      children: [
        const Padding(padding: EdgeInsets.only(left: 6), child: Brand()),
        const SizedBox(height: 6),
        Padding(
          padding: const EdgeInsets.only(left: 6),
          child: Text(
            personal ? 'Tài chính cá nhân' : 'Tài chính cá nhân · Demo',
            style: TextStyle(color: SomayColor.muted),
          ),
        ),
        const SizedBox(height: 22),
        for (final item in _Destination.values)
          ListTile(
            selected: page == item,
            selectedTileColor: SomayColor.wash,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(8),
            ),
            leading: Icon(item.icon),
            title: Text(item.label),
            onTap: () => select(item),
          ),
        const SizedBox(height: 12),
        const Divider(),
        ListTile(
          title: Text(userId ?? account.id),
          subtitle: Text(personal ? "Tài khoản cá nhân" : account.description),
          leading: const Icon(Icons.person_outline),
        ),
        if (settings != null)
          ListTile(
            title: const Text('Kiểm thử demo'),
            leading: const Icon(Icons.science_outlined),
            onTap: settings,
          ),
        ListTile(
          title: const Text('Đổi tài khoản'),
          leading: const Icon(Icons.logout),
          onTap: logout,
        ),
      ],
    ),
  );
}
