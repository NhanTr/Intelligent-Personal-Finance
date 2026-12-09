import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'dashboard.dart';
import 'demo_repository.dart';
import 'design.dart';
import 'insights.dart';
import 'ledger.dart';
import 'savings_screen.dart';

class DemoApp extends StatefulWidget {
  const DemoApp({super.key});

  @override
  State<DemoApp> createState() => _DemoAppState();
}

class _DemoAppState extends State<DemoApp> {
  late Future<DemoRepository> _data = DemoRepository.load(rootBundle);
  DemoAccount? _account;

  @override
  Widget build(BuildContext context) => FutureBuilder<DemoRepository>(
    future: _data,
    builder: (context, snapshot) {
      if (snapshot.connectionState != ConnectionState.done) {
        return const Scaffold(body: Center(child: CircularProgressIndicator(semanticsLabel: 'Đang tải dữ liệu mẫu')));
      }
      final repository = snapshot.data;
      if (repository == null) {
        return Scaffold(
          body: SafeArea(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 440),
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: RetryPanel(retry: () => setState(() => _data = DemoRepository.load(rootBundle))),
                ),
              ),
            ),
          ),
        );
      }
      final account = _account;
      return account == null
          ? _Login(onLogin: (account) => setState(() => _account = account))
          : _Workspace(
              key: ValueKey(account),
              account: account, repository: repository,
              onLogout: () {
                ScaffoldMessenger.of(context).clearSnackBars();
                setState(() => _account = null);
              },
            );
    },
  );
}

class _Login extends StatefulWidget {
  const _Login({required this.onLogin});
  final ValueChanged<DemoAccount> onLogin;

  @override
  State<_Login> createState() => _LoginState();
}

class _LoginState extends State<_Login> {
  final _form = GlobalKey<FormState>();
  final _password = TextEditingController();
  DemoAccount _account = DemoAccount.u001;
  bool _showPassword = false;

  @override
  void dispose() {
    _password.dispose();
    super.dispose();
  }

  void _enter() {
    if (_form.currentState!.validate()) widget.onLogin(_account);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: LayoutBuilder(builder: (context, bounds) {
        final padding = bounds.maxWidth >= 720 ? 32.0 : 16.0;
        return SingleChildScrollView(
          padding: EdgeInsets.all(padding),
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: (bounds.maxHeight - padding * 2).clamp(0.0, double.infinity).toDouble()),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 900),
                child: ResponsivePair(
                  first: const _Welcome(),
                  second: Panel(
                    title: 'Đăng nhập demo',
                    child: Form(
                      key: _form,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          DropdownButtonFormField<DemoAccount>(
                            initialValue: _account, isExpanded: true,
                            decoration: const InputDecoration(labelText: 'Tài khoản demo'),
                            items: [
                              for (final account in DemoAccount.values)
                                DropdownMenuItem(
                                  value: account,
                                  child: Text('${account.id} · ${account.description}', overflow: TextOverflow.ellipsis),
                                ),
                            ],
                            onChanged: (account) { if (account != null) _account = account; },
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
                              labelText: 'Mật khẩu demo',
                              helperText: 'Mật khẩu mẫu là demo',
                              suffixIcon: IconButton(
                                onPressed: () => setState(() => _showPassword = !_showPassword),
                                tooltip: _showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu',
                                icon: Icon(_showPassword ? Icons.visibility_off_outlined : Icons.visibility_outlined),
                              ),
                            ),
                            validator: (value) => value == 'demo' ? null : 'Mật khẩu demo là demo.',
                          ),
                          const SizedBox(height: 18),
                          FilledButton(onPressed: _enter, child: const Text('Vào không gian tài chính')),
                          const SizedBox(height: 10),
                          const Text('Bản mô phỏng dùng dữ liệu mẫu trong phiên.',
                            style: TextStyle(color: SomayColor.muted)),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
      }),
    ),
  );
}

class _Welcome extends StatelessWidget {
  const _Welcome();

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(24),
    decoration: BoxDecoration(color: SomayColor.deep, borderRadius: BorderRadius.circular(14)),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const DefaultTextStyle(
          style: TextStyle(color: Colors.white),
          child: Brand(),
        ),
        const SizedBox(height: 28),
        Text('Hiểu dòng tiền.\nChủ động kế hoạch.',
          style: Theme.of(context).textTheme.headlineMedium?.copyWith(
            color: Colors.white, fontWeight: FontWeight.w800,
          )),
        const SizedBox(height: 12),
        const Text('Theo dõi thu chi, xem xu hướng và tính thời gian dành dụm cho mục tiêu.',
          style: TextStyle(color: Color(0xFFC4DBD1), height: 1.5)),
      ],
    ),
  );
}

enum _Destination {
  dashboard('Tổng quan', Icons.dashboard_outlined),
  ledger('Thu chi', Icons.receipt_long_outlined),
  forecast('Dự báo', Icons.show_chart),
  alerts('Cảnh báo', Icons.notifications_none_outlined),
  savings('Tiết kiệm', Icons.savings_outlined);

  const _Destination(this.label, this.icon);
  final String label;
  final IconData icon;
}

class _Workspace extends StatefulWidget {
  const _Workspace({
    required this.account, required this.repository, required this.onLogout, super.key,
  });

  final DemoAccount account;
  final DemoRepository repository;
  final VoidCallback onLogout;

  @override
  State<_Workspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<_Workspace> {
  final _ledger = GlobalKey<LedgerScreenState>();
  _Destination _page = _Destination.dashboard;
  bool _offline = false;

  void _select(_Destination page) {
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() => _page = page);
  }

  void _newEntry() {
    _select(_Destination.ledger);
    _ledger.currentState?.addEntry();
  }

  Future<void> _retryMl() async {
    await widget.repository.reloadMl(rootBundle);
    if (mounted) setState(() {});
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
    final entries = widget.repository.entries(account);
    final wide = MediaQuery.sizeOf(context).width >= 900;
    final simulationError = _offline && _page != _Destination.savings;
    final screens = IndexedStack(
      index: _page.index,
      children: [
        DashboardScreen(entries: entries, openLedger: () => _select(_Destination.ledger), addEntry: _newEntry),
        LedgerScreen(
          key: _ledger, repository: widget.repository, account: account, entries: entries,
          onChange: () => setState(() {}),
        ),
        ForecastScreen(
          repository: widget.repository, account: account, entries: entries, retry: _retryMl,
        ),
        AlertsScreen(repository: widget.repository, account: account, retry: _retryMl),
        const SavingsScreen(),
      ],
    );
    final body = Stack(
      fit: StackFit.expand,
      children: [
        Offstage(offstage: simulationError, child: screens),
        if (simulationError)
          ScreenContent(
            title: _page.label,
            description: 'Đang giả lập lỗi kết nối trong phiên demo.',
            children: [RetryPanel(retry: () => setState(() => _offline = false))],
          ),
      ],
    );

    return Scaffold(
      appBar: wide ? null : AppBar(
        title: const Brand(),
        actions: [
          Tooltip(message: 'Tài khoản demo ${account.id}', child: Text(account.id)),
          PopupMenuButton<String>(
            tooltip: 'Tùy chọn tài khoản',
            onSelected: (value) {
              if (value == 'demo') {
                _settings();
              } else {
                widget.onLogout();
              }
            },
            itemBuilder: (context) => const [
              PopupMenuItem(value: 'demo', child: Text('Kiểm thử bản demo')),
              PopupMenuItem(value: 'logout', child: Text('Đổi tài khoản')),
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
                account: account, page: _page, select: _select,
                settings: _settings, logout: widget.onLogout,
              ),
            Expanded(key: const ValueKey('content'), child: body),
          ],
        ),
      ),
      bottomNavigationBar: wide ? null : NavigationBar(
        selectedIndex: _page.index,
        onDestinationSelected: (index) => _select(_Destination.values[index]),
        labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
        destinations: [
          for (final page in _Destination.values)
            NavigationDestination(icon: Icon(page.icon), label: page.label),
        ],
      ),
    );
  }
}

class _Sidebar extends StatelessWidget {
  const _Sidebar({
    required this.account, required this.page, required this.select,
    required this.settings, required this.logout, super.key,
  });

  final DemoAccount account;
  final _Destination page;
  final ValueChanged<_Destination> select;
  final VoidCallback settings;
  final VoidCallback logout;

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
        const Padding(
          padding: EdgeInsets.only(left: 6),
          child: Text('Tài chính cá nhân · Demo', style: TextStyle(color: SomayColor.muted)),
        ),
        const SizedBox(height: 22),
        for (final item in _Destination.values)
          ListTile(
            selected: page == item,
            selectedTileColor: SomayColor.wash,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
            leading: Icon(item.icon),
            title: Text(item.label),
            onTap: () => select(item),
          ),
        const SizedBox(height: 12),
        const Divider(),
        ListTile(
          title: Text(account.id),
          subtitle: Text(account.description),
          leading: const Icon(Icons.person_outline),
        ),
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
