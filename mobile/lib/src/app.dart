import 'dart:async';

import 'package:url_launcher/url_launcher.dart';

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
import 'risk_alerts.dart';
import 'savings_screen.dart';

class DemoApp extends StatefulWidget {
  const DemoApp({
    required this.offlineDemo,
    required this.themeButton,
    super.key,
  });

  final bool offlineDemo;
  final Widget themeButton;

  @override
  State<DemoApp> createState() => _DemoAppState();
}

class _DemoAppState extends State<DemoApp> {
  late Future<AppRepository> _data = _load();
  ApiRepository? _api;
  String? _account;
  bool _closing = false;

  Future<AppRepository> _load() async {
    if (widget.offlineDemo)
      return FixtureRepository(await DemoRepository.load(rootBundle));
    final repository = _api ??= ApiRepository(onExpired: _expired);
    await repository.initialize();
    if (repository.signedIn) _account = repository.userId;
    return repository;
  }

  void _expired() {
    if (!mounted || _account == null) return;
    setState(() => _account = null);
    showNotice(context, 'Phiên đã hết hạn. Vui lòng đăng nhập lại.');
  }

  Future<void> _logout(AppRepository repository) async {
    if (_closing) return;
    _closing = true;
    try {
      await repository.signOut();
    } on RequestFailure catch (error) {
      if (mounted) {
        showNotice(context, error.message);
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
              themeButton: widget.themeButton,
              onLogin: (account) => setState(() => _account = account),
            )
          : _Workspace(
              key: ValueKey(account),
              account: account,
              repository: repository,
              themeButton: widget.themeButton,
              onLogout: () => _logout(repository),
            );
    },
  );
}

class _Login extends StatefulWidget {
  const _Login({
    required this.repository,
    required this.onLogin,
    required this.themeButton,
  });
  final Widget themeButton;
  final AppRepository repository;
  final ValueChanged<String> onLogin;

  @override
  State<_Login> createState() => _LoginState();
}

class _LoginState extends State<_Login> {
  final _form = GlobalKey<FormState>();
  final _password = TextEditingController();
  final _userId = TextEditingController();
  bool _personal = false;
  bool _legacy = false;
  @override
  void initState() {
    super.initState();
    final repo = widget.repository;
    _personal = repo is ApiRepository && repo.authConfig['mode'] == 'personal';
    _legacy = !_personal;
    final result = Uri.base.queryParameters['auth'];
    if (result == 'failed') _error = 'Đăng nhập Google chưa hoàn tất. Thử lại hoặc liên kết Google từ tài khoản cũ.';
    if (result == 'cancelled')
      _error = 'Đã hủy đăng nhập Google. Bạn có thể thử lại.';
  }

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
      final repository = widget.repository;
      if (_personal && repository is ApiRepository) {
        await repository.signInPersonal(_userId.text.trim(), _password.text);
      } else {
        await repository.signIn(account, _password.text);
      }
      if (mounted)
        widget.onLogin(
          repository is ApiRepository ? repository.userId! : account.id,
        );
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
                    sameHeight: true,
                    first: const _Welcome(),
                    second: Panel(
                      title: 'Chào mừng đến Sổ Mây',
                      icon: Icons.lock_outline,
                      trailing: widget.themeButton,
                      child: Form(
                        key: _form,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (_personal &&
                                widget.repository is ApiRepository) ...[
                              FilledButton.icon(
                                icon: const Icon(Icons.login),
                                onPressed:
                                    (widget.repository as ApiRepository)
                                            .authConfig['google_enabled'] ==
                                        true
                                    ? () => launchUrl(
                                        (widget.repository as ApiRepository)
                                            .googleLoginUrl,
                                        webOnlyWindowName: '_self',
                                      )
                                    : null,
                                label: const Text('Đăng nhập với Google'),
                              ),
                              const SizedBox(height: SomayGap.control),
                              Text(
                                (widget.repository as ApiRepository)
                                            .authConfig['google_enabled'] ==
                                        true
                                    ? 'Lần đầu đăng nhập sẽ tạo không gian tài chính riêng của bạn.'
                                    : 'Hiện chưa dùng được Google. Bạn vẫn đăng nhập được bằng tài khoản hiện có.',
                                style: TextStyle(
                                  color: SomayColor.of(context).muted,
                                ),
                              ),
                              const SizedBox(height: SomayGap.block),
                              OutlinedButton(
                                onPressed: () =>
                                    setState(() => _legacy = !_legacy),
                                child: const Text('Dùng tài khoản hiện có'),
                              ),
                              if (_legacy)
                                const SizedBox(height: SomayGap.section),
                            ],
                            if (_legacy) ...[
                              if (_personal)
                                TextFormField(
                                  controller: _userId,
                                  decoration: const InputDecoration(
                                    labelText: 'Tên đăng nhập',
                                  ),
                                  validator: (value) =>
                                      (value ?? '').trim().isEmpty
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
                              const SizedBox(height: SomayGap.block),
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
                            ],
                            if (!_legacy && _error != null) ...[
                              const SizedBox(height: SomayGap.field),
                              Text(
                                _error!,
                                style: TextStyle(
                                  color: Theme.of(context).colorScheme.error,
                                ),
                              ),
                            ],
                            if (widget.repository.sample) ...[
                              const SizedBox(height: SomayGap.field),
                              Text(
                                'Bản mô phỏng dùng dữ liệu mẫu trong phiên.',
                                style: TextStyle(
                                  color: SomayColor.of(context).muted,
                                ),
                              ),
                            ],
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
  Widget build(BuildContext context) => AccentPanel(
    padding: 24,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Brand(onAccent: true),
        const SizedBox(height: SomayGap.section),
        Text(
          'Quản lý thu chi cá nhân',
          style: Theme.of(context).textTheme.headlineMedium
              ?.copyWith(color: Colors.white, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 8),
        const Text(
          'Theo dõi giao dịch, xem dự báo và lập kế hoạch tiết kiệm.',
          style: TextStyle(color: Colors.white, height: 1.45),
        ),
      ],
    ),
  );
}

enum _Destination {
  dashboard('Tổng quan', Icons.dashboard_outlined),
  ledger('Thu chi', Icons.receipt_long_outlined),
  banking('Ví', Icons.account_balance_wallet_outlined),
  analysis('Phân tích', Icons.insights_outlined);

  const _Destination(this.label, this.icon);
  final String label;
  final IconData icon;
}

class _Workspace extends StatefulWidget {
  const _Workspace({
    required this.account,
    required this.repository,
    required this.onLogout,
    required this.themeButton,
    super.key,
  });

  final String account;
  final AppRepository repository;
  final VoidCallback onLogout;
  final Widget themeButton;

  @override
  State<_Workspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<_Workspace> with WidgetsBindingObserver {
  final _ledger = GlobalKey<LedgerScreenState>();
  final _alertsHub = GlobalKey<AlertsHubState>();
  final _alerts = GlobalKey<AlertsScreenState>();
  final _analysisTabs = GlobalKey();
  _Destination _page = _Destination.dashboard;
  bool _offline = false;
  bool _setup = false;
  bool _accountSettings = false;
  late Future<List<Entry>> _entries = widget.repository.entries();

  Timer? _poll;
  bool _refreshing = false;
  RiskSummary? _risk;
  Set<String>? _announced;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    final repo = widget.repository;
    if (repo is ApiRepository &&
        !repo.isDemo &&
        repo.onboarding['complete'] != true &&
        repo.onboarding['dismissed'] != true &&
        (repo.onboarding['has_wallets'] != true ||
            repo.onboarding['tracking_mode'] != null)) {
      _setup = true;
    }
    _loadRisk();
    if (!widget.repository.sample) {
      _poll = Timer.periodic(const Duration(seconds: 15), (_) {
        if (WidgetsBinding.instance.lifecycleState ==
            AppLifecycleState.resumed) {
          _refresh();
        }
      });
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && !widget.repository.sample) {
      _refresh();
    }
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
      if (widget.repository is ApiRepository)
        await (widget.repository as ApiRepository).refreshOnboarding();
      if (mounted) setState(() => _entries = Future.value(entries));
    } on RequestFailure {
      // Preserve visible data during a transient polling failure.
    } finally {
      _refreshing = false;
    }
    await _loadRisk();
  }

  Future<void> _loadRisk() async {
    final repository = widget.repository;
    if (repository is! ApiRepository) return;
    final RiskSummary? risk;
    try {
      risk = await loadRiskSummary(repository);
    } on RequestFailure {
      return; // Giữ cảnh báo đang hiện; lần sau tải lại.
    }
    if (!mounted) return;
    setState(() => _risk = risk);
    final pending = risk?.pending ?? const <RiskAlert>[];
    final before = _announced;
    final fresh = pending.where(
      (alert) => !(before?.contains(alert.id) ?? false),
    );
    _announced = {...?before, for (final alert in pending) alert.id};
    // Lần tải đầu đã có thẻ ở Tổng quan. Sau đó mỗi cảnh báo chỉ báo một lần,
    // không kèm số tiền vì người khác có thể nhìn thấy màn hình.
    if (before == null || fresh.isEmpty) return;
    final alert = fresh.first;
    showNotice(
      context,
      'Có giao dịch ngân hàng cần bạn xác nhận.',
      action: SnackBarAction(label: 'Xem', onPressed: () => _openRisk(alert)),
      duration: const Duration(seconds: 8),
    );
  }

  Future<void> _openRisk(RiskAlert alert) async {
    final repository = widget.repository;
    if (!mounted || repository is! ApiRepository) return;
    await showRiskDetail(
      context,
      repository,
      alert.id,
      openLedger: () => _select(_Destination.ledger),
    );
    if (mounted) await _refresh();
  }

  void _select(_Destination page) {
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() {
      _page = page;
      _setup = false;
      _accountSettings = false;
    });
  }

  void _openAnalysis(int tab) {
    _select(_Destination.analysis);
    final tabs = _analysisTabs.currentContext;
    if (tabs != null) DefaultTabController.of(tabs).animateTo(tab);
  }

  void _openLedgerWith({
    Period? period,
    bool clearPeriod = false,
    String? review,
  }) {
    _select(_Destination.ledger);
    final ledger = _ledger.currentState;
    if (ledger != null) {
      ledger.applyFilter(
        period: period,
        clearPeriod: clearPeriod,
        review: review,
      );
      return;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      _ledger.currentState?.applyFilter(
        period: period,
        clearPeriod: clearPeriod,
        review: review,
      );
    });
  }

  void _openAlertsGroup(AlertGroup group) {
    _openAnalysis(1);
    final hub = _alertsHub.currentState;
    if (hub != null) hub.showSpending();
    final alerts = _alerts.currentState;
    if (alerts != null) {
      alerts.openGroup(group);
      return;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      _alertsHub.currentState?.showSpending();
      _alerts.currentState?.openGroup(group);
    });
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
    final repository = widget.repository;
    final personal = repository is ApiRepository && !repository.isDemo;
    final accountLabel = personal ? repository.displayName : account;
    final accountDescription = personal
        ? 'Tài khoản cá nhân'
        : DemoAccount.values
              .firstWhere(
                (a) => a.id == account,
                orElse: () => DemoAccount.u001,
              )
              .description;
    final palette = SomayColor.of(context);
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
        if (_offline && _page != _Destination.analysis) {
          return ScreenContent(
            title: _page.label,
            description: 'Đang giả lập lỗi kết nối trong phiên demo.',
            children: [
              RetryPanel(retry: () => setState(() => _offline = false)),
            ],
          );
        }
        if (_setup || _accountSettings)
          return BankingScreen(
            key: ValueKey(_setup),
            repository: widget.repository,
            onChange: _refresh,
            setup: _setup,
            settingsOnly: _accountSettings,
            onDone: () {
              _select(_Destination.dashboard);
              _refresh();
            },
          );
        return IndexedStack(
          index: _page.index,
          children: [
            DashboardScreen(
              repository: widget.repository,
              entries: entries,
              openLedger: () => _select(_Destination.ledger),
              openLedgerForPeriod: (period) => _openLedgerWith(
                period: period,
                clearPeriod: period == null,
              ),
              openNeedsReview: () =>
                  _openLedgerWith(clearPeriod: true, review: 'needs_review'),
              addEntry: _newEntry,
              openAlerts: () => _openAlertsGroup(AlertGroup.review),
              openRecurringAlerts: () => _openAlertsGroup(AlertGroup.monthly),
              risk: _risk,
              openRisk: _openRisk,
              openSavings: () => _openAnalysis(2),
              openForecast: () => _openAnalysis(0),
              openWallets: () => _select(_Destination.banking),
              recordDraft: (entry, {required edit}) async =>
                  await _ledger.currentState?.addDraft(entry, edit: edit) ??
                  false,
            ),
            LedgerScreen(
              key: _ledger,
              repository: widget.repository,
              entries: entries,
              onChange: _refresh,
            ),
            BankingScreen(repository: widget.repository, onChange: _refresh),
            DefaultTabController(
              length: 3,
              child: Column(
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                    child: TabBar(
                      key: _analysisTabs,
                      tabs: const [
                        Tab(text: 'Dự báo'),
                        Tab(text: 'Cảnh báo'),
                        Tab(text: 'Tiết kiệm'),
                      ],
                    ),
                  ),
                  Expanded(
                    child: Builder(
                      builder: (context) => AnimatedBuilder(
                        animation: DefaultTabController.of(context),
                        builder: (context, _) => IndexedStack(
                          index: DefaultTabController.of(context).index,
                          children: [
                            ForecastScreen(
                              repository: widget.repository,
                              entries: entries,
                              onOpenWallets: () =>
                                  setState(() => _page = _Destination.banking),
                            ),
                            AlertsHub(
                              key: _alertsHub,
                              repository: widget.repository,
                              summary: _risk,
                              revision: entries,
                              onAnswered: _loadRisk,
                              openLedger: () => _select(_Destination.ledger),
                              spending: AlertsScreen(
                                key: _alerts,
                                repository: widget.repository,
                                entries: entries,
                              ),
                            ),
                            SavingsScreen(
                              repository: widget.repository,
                              onSaved: _refresh,
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        );
      },
    );

    return Scaffold(
      appBar: wide
          ? null
          : AppBar(
              title: const Brand(),
              actionsPadding: const EdgeInsets.only(right: 12),
              actions: [
                widget.themeButton,
                PopupMenuButton<String>(
                  tooltip: 'Tùy chọn tài khoản',
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      vertical: 6,
                      horizontal: 4,
                    ),
                    child: _AccountBadge(id: accountLabel),
                  ),
                  onSelected: (value) {
                    if (value == 'demo') {
                      _settings();
                    } else if (value == 'settings') {
                      setState(() {
                        _accountSettings = true;
                        _setup = false;
                      });
                    } else if (value == 'guide') {
                      setState(() {
                        _setup = true;
                        _accountSettings = false;
                      });
                    } else {
                      widget.onLogout();
                    }
                  },
                  itemBuilder: (context) => [
                    if (!widget.repository.sample)
                      const PopupMenuItem(
                        value: 'settings',
                        child: Text('Tài khoản & cài đặt'),
                      ),
                    if (personal)
                      const PopupMenuItem(
                        value: 'guide',
                        child: Text('Hướng dẫn bắt đầu'),
                      ),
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
                themeButton: widget.themeButton,
                accountLabel: accountLabel,
                accountDescription: accountDescription,
                page: _accountSettings || _setup ? null : _page,
                select: _select,
                settings: widget.repository.sample
                    ? _settings
                    : () => setState(() {
                        _accountSettings = true;
                        _setup = false;
                      }),
                guide: personal
                    ? () => setState(() {
                        _setup = true;
                        _accountSettings = false;
                      })
                    : null,
                sample: widget.repository.sample,
                unread: _risk?.unread ?? 0,
                logout: widget.onLogout,
              ),
            Expanded(
              key: const ValueKey('content'),
              child: Column(
                children: [
                  if (widget.repository is ApiRepository &&
                      !(widget.repository as ApiRepository).isDemo &&
                      (widget.repository as ApiRepository)
                              .onboarding['complete'] !=
                          true &&
                      _page == _Destination.dashboard &&
                      !_setup &&
                      !_accountSettings)
                    MaterialBanner(
                      padding: const EdgeInsets.all(SomayGap.block),
                      backgroundColor: palette.surface,
                      dividerColor: palette.line,
                      content: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text(
                            'Bắt đầu với Sổ Mây',
                            style: TextStyle(fontWeight: FontWeight.w700),
                          ),
                          const SizedBox(height: SomayGap.control),
                          Wrap(
                            spacing: SomayGap.block,
                            runSpacing: SomayGap.line,
                            children: [
                              for (final step
                                  in ((widget.repository as ApiRepository)
                                                  .onboarding['steps']
                                              as List? ??
                                          [])
                                      .cast<Map>())
                                Text(
                                  '${step['complete'] == true ? '✓' : '○'} ${{'choose_mode': 'Chọn cách theo dõi', 'setup_wallets': 'Tạo ví', 'opening_balance': 'Số dư ban đầu', 'first_sync': 'Kiểm tra đồng bộ'}[step['id']]}',
                                ),
                            ],
                          ),
                        ],
                      ),
                      actions: [
                        TextButton(
                          onPressed: () => setState(() {
                            _setup = true;
                            _accountSettings = false;
                          }),
                          child: const Text('Thiết lập ví'),
                        ),
                      ],
                    ),
                  Expanded(child: body),
                ],
              ),
            ),
          ],
        ),
      ),
      bottomNavigationBar: wide
          ? null
          : DecoratedBox(
              decoration: BoxDecoration(
                border: Border(top: BorderSide(color: palette.line)),
              ),
              child: Padding(
                padding: const EdgeInsets.only(top: 1),
                child: NavigationBar(
                  selectedIndex: _page.index,
                  onDestinationSelected: (index) =>
                      _select(_Destination.values[index]),
                  labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
                  destinations: [
                    for (final page in _Destination.values)
                      NavigationDestination(
                        icon: UnreadBadge(
                          count: page == _Destination.analysis
                              ? _risk?.unread ?? 0
                              : 0,
                          child: Icon(page.icon),
                        ),
                        label: page.label,
                      ),
                  ],
                ),
              ),
            ),
    );
  }
}

class _Sidebar extends StatelessWidget {
  const _Sidebar({
    required this.accountLabel,
    required this.accountDescription,
    required this.page,
    required this.select,
    required this.settings,
    this.guide,
    this.sample = false,
    this.unread = 0,
    required this.logout,
    required this.themeButton,
    super.key,
  });

  final String accountLabel;
  final String accountDescription;
  final _Destination? page;
  final ValueChanged<_Destination> select;
  final VoidCallback? settings;
  final VoidCallback? guide;
  final bool sample;
  final int unread;
  final VoidCallback logout;
  final Widget themeButton;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    return Container(
      width: 256,
      margin: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: palette.surface.withValues(alpha: .72),
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: palette.line),
      ),
      child: ListView(
        padding: const EdgeInsets.fromLTRB(12, 20, 12, 12),
        children: [
          Padding(
            padding: const EdgeInsets.only(left: 8),
            child: Row(
              children: [
                const Expanded(child: Brand()),
                themeButton,
              ],
            ),
          ),
          const SizedBox(height: SomayGap.block),
          const Divider(height: 1),
          const SizedBox(height: SomayGap.field),
          for (final item in _Destination.values)
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: _SidebarItem(
                icon: item.icon,
                label: item.label,
                selected: page == item,
                unread: item == _Destination.analysis ? unread : 0,
                onTap: () => select(item),
              ),
            ),
          const SizedBox(height: SomayGap.field),
          const Divider(height: 1),
          const SizedBox(height: SomayGap.control),
          ListTile(
            contentPadding: const EdgeInsets.symmetric(
              horizontal: SomayGap.control,
            ),
            title: Text(
              accountLabel,
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
            subtitle: Text(accountDescription),
            leading: const IconTile(Icons.person_outline),
          ),
          if (settings != null)
            _SidebarItem(
              icon: sample ? Icons.science_outlined : Icons.settings_outlined,
              label: sample ? 'Kiểm thử demo' : 'Cài đặt',
              onTap: settings,
            ),
          if (guide != null)
            _SidebarItem(
              icon: Icons.help_outline,
              label: 'Hướng dẫn bắt đầu',
              onTap: guide,
            ),
          _SidebarItem(
            icon: Icons.logout,
            label: 'Đổi tài khoản',
            onTap: logout,
          ),
        ],
      ),
    );
  }
}

class _SidebarItem extends StatelessWidget {
  const _SidebarItem({
    required this.icon,
    required this.label,
    required this.onTap,
    this.selected = false,
    this.unread = 0,
  });

  final IconData icon;
  final String label;
  final VoidCallback? onTap;
  final bool selected;
  final int unread;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    return Material(
      type: MaterialType.transparency,
      child: ListTile(
        minTileHeight: 48,
        contentPadding: const EdgeInsets.symmetric(horizontal: SomayGap.field),
        selected: selected,
        textColor: palette.muted,
        iconColor: palette.muted,
        selectedColor: palette.onWash,
        selectedTileColor: palette.wash,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(SomayRadius.control),
        ),
        leading: UnreadBadge(count: unread, child: Icon(icon, size: 22)),
        title: Text(
          label,
          style: TextStyle(
            fontSize: 15,
            fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
          ),
        ),
        onTap: onTap,
      ),
    );
  }
}

class _AccountBadge extends StatelessWidget {
  const _AccountBadge({required this.id});

  final String id;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: SomayColor.of(context).wash,
      borderRadius: BorderRadius.circular(SomayRadius.control),
    ),
    child: Padding(
      padding: const EdgeInsets.symmetric(vertical: 9, horizontal: 11),
      child: Text(
        id,
        style: TextStyle(
          color: SomayColor.of(context).onWash,
          fontSize: 12,
          fontWeight: FontWeight.w800,
        ),
      ),
    ),
  );
}
