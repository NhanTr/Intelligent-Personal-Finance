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
import 'savings_screen.dart';

class DemoApp extends StatefulWidget {
  const DemoApp({
    required this.offlineDemo,
    required this.themeButton,
    required this.location,
    required this.onLocationChanged,
    super.key,
  });

  final bool offlineDemo;
  final Widget themeButton;

  /// The open page, kept in the browser address so a reload returns to it.
  final String location;
  final ValueChanged<String> onLocationChanged;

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
      widget.onLocationChanged('');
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
              location: widget.location,
              onLocationChanged: widget.onLocationChanged,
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
  Uri? _googleUrl;
  @override
  void initState() {
    super.initState();
    final repo = widget.repository;
    _personal = repo is ApiRepository && repo.authConfig['mode'] == 'personal';
    if (repo is ApiRepository && repo.supportsGoogle) {
      _googleUrl = repo.googleLoginUrl;
    }
    _legacy = _googleUrl == null;
    final result = Uri.base.queryParameters['auth'];
    if (result == 'failed')
      _error =
          'Đăng nhập Google chưa hoàn tất. Thử lại hoặc liên kết Google từ tài khoản cũ.';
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
          return SmoothScrollView(
            padding: EdgeInsets.all(padding),
            child: ConstrainedBox(
              constraints: BoxConstraints(
                minHeight: (bounds.maxHeight - padding * 2)
                    .clamp(0.0, double.infinity)
                    .toDouble(),
              ),
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 940),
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
                            if (_googleUrl case final url?) ...[
                              FilledButton.icon(
                                icon: const Icon(Icons.login),
                                onPressed: _submitting
                                    ? null
                                    : () => launchUrl(
                                        url,
                                        webOnlyWindowName: '_self',
                                      ),
                                label: const Text('Đăng nhập với Google'),
                              ),
                              const SizedBox(height: SomayGap.control),
                              Text(
                                'Lần đầu đăng nhập sẽ tạo không gian tài chính riêng của bạn.',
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
    padding: MediaQuery.sizeOf(context).width < 600 ? 16 : 28,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Brand(onAccent: true),
        if (MediaQuery.sizeOf(context).width >= 600) ...[
          const SizedBox(height: SomayGap.section),
          Text(
            'Quản lý thu chi cá nhân',
            style: Theme.of(context).textTheme.headlineMedium?.copyWith(
              color: Colors.white,
              fontWeight: FontWeight.w800,
            ),
          ),
          const SizedBox(height: 8),
          const Text(
            'Theo dõi giao dịch, xem cảnh báo và lập kế hoạch tiết kiệm.',
            style: TextStyle(color: Colors.white, height: 1.45),
          ),
        ],
      ],
    ),
  );
}

enum _Destination {
  dashboard('Tổng quan', Icons.dashboard_outlined, 'tong-quan'),
  ledger('Thu chi', Icons.receipt_long_outlined, 'thu-chi'),
  banking('Ví', Icons.account_balance_wallet_outlined, 'vi'),
  analysis('Phân tích', Icons.insights_outlined, 'phan-tich');

  const _Destination(this.label, this.icon, this.slug);
  final String label;
  final IconData icon;

  /// This page's name in the browser address.
  final String slug;
}

const _analysisSlugs = ['canh-bao', 'tiet-kiem'];
const _settingsSlug = 'tai-khoan';

class _Workspace extends StatefulWidget {
  const _Workspace({
    required this.account,
    required this.repository,
    required this.onLogout,
    required this.themeButton,
    required this.location,
    required this.onLocationChanged,
    super.key,
  });

  final String account;
  final String location;
  final ValueChanged<String> onLocationChanged;
  final AppRepository repository;
  final VoidCallback onLogout;
  final Widget themeButton;

  @override
  State<_Workspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<_Workspace> with WidgetsBindingObserver {
  final _ledger = GlobalKey<LedgerScreenState>();
  final _alerts = GlobalKey<AlertsScreenState>();
  final _analysisTabs = GlobalKey();
  _Destination _page = _Destination.dashboard;
  int _analysisTab = 0;
  bool _offline = false;
  bool _setup = false;
  bool _accountSettings = false;
  late Future<List<Entry>> _entries = widget.repository.entries();

  Timer? _poll;
  bool _refreshing = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _restore(widget.location);
    final repo = widget.repository;
    if (repo is ApiRepository &&
        !repo.isDemo &&
        repo.onboarding['complete'] != true &&
        repo.onboarding['dismissed'] != true &&
        (repo.onboarding['has_wallets'] != true ||
            repo.onboarding['tracking_mode'] != null)) {
      _setup = true;
      _accountSettings = false;
    }
    if (!widget.repository.sample) {
      _poll = Timer.periodic(const Duration(seconds: 5), (timer) {
        if (WidgetsBinding.instance.lifecycleState !=
            AppLifecycleState.resumed) {
          return;
        }
        // Everything reloads every 15 seconds, or as soon as the ledger changes.
        timer.tick % 3 == 0 ? _refresh() : _refreshIfNewer();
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

  Future<void> _refreshIfNewer() async {
    final repository = widget.repository;
    if (_refreshing || repository is! ApiRepository) return;
    try {
      if (await repository.hasNewer(await _entries) && mounted) {
        await _refresh();
      }
    } on RequestFailure {
      // The next full refresh tries again.
    }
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
  }

  /// An unknown or outdated address opens the dashboard.
  void _restore(String location) {
    final parts = location.split('/').where((part) => part.isNotEmpty).toList();
    if (parts.isEmpty) return;
    if (parts.first == _settingsSlug && !widget.repository.sample) {
      _accountSettings = true;
      return;
    }
    for (final page in _Destination.values) {
      if (page.slug == parts.first) _page = page;
    }
    if (_page == _Destination.analysis && parts.length > 1) {
      final tab = _analysisSlugs.indexOf(parts[1]);
      if (tab >= 0) _analysisTab = tab;
    }
  }

  String get _here => _accountSettings
      ? '/$_settingsSlug'
      : _page == _Destination.analysis
      ? '/${_page.slug}/${_analysisSlugs[_analysisTab]}'
      : '/${_page.slug}';

  void _reportLocation() {
    if (_here != widget.location) widget.onLocationChanged(_here);
  }

  @override
  void didUpdateWidget(_Workspace oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Signing out clears the address while this page is still closing.
    if (widget.location == oldWidget.location ||
        widget.location == _here ||
        widget.location.isEmpty) {
      return;
    }
    _page = _Destination.dashboard;
    _setup = _accountSettings = false;
    _restore(widget.location);
    final tabs = _analysisTabs.currentContext;
    if (tabs != null) DefaultTabController.of(tabs).animateTo(_analysisTab);
  }

  void _select(_Destination page) {
    FocusManager.instance.primaryFocus?.unfocus();
    setState(() {
      _page = page;
      _setup = false;
      _accountSettings = false;
    });
    _reportLocation();
  }

  void _openSettings() {
    setState(() {
      _accountSettings = true;
      _setup = false;
    });
    _reportLocation();
  }

  void _openAnalysis(int tab) {
    _analysisTab = tab;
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
    _openAnalysis(0);
    final alerts = _alerts.currentState;
    if (alerts != null) {
      alerts.openGroup(group);
      return;
    }
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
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
              openLedgerForPeriod: (period) =>
                  _openLedgerWith(period: period, clearPeriod: period == null),
              openNeedsReview: () =>
                  _openLedgerWith(clearPeriod: true, review: 'needs_review'),
              addEntry: _newEntry,
              openAlerts: () => _openAlertsGroup(AlertGroup.review),
              openRecurringAlerts: () => _openAlertsGroup(AlertGroup.monthly),
              openSavings: () => _openAnalysis(1),
            ),
            LedgerScreen(
              key: _ledger,
              repository: widget.repository,
              entries: entries,
              onChange: _refresh,
              openWallet: () => _select(_Destination.banking),
            ),
            BankingScreen(repository: widget.repository, onChange: _refresh),
            DefaultTabController(
              length: 2,
              initialIndex: _analysisTab,
              child: Column(
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
                    child: Center(
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 520),
                        child: GlassSurface(
                          blur: true,
                          radius: 32,
                          padding: const EdgeInsets.all(SomayGap.line),
                          child: TabBar(
                            key: _analysisTabs,
                            onTap: (tab) {
                              _analysisTab = tab;
                              _reportLocation();
                            },
                            dividerHeight: 0,
                            indicatorSize: TabBarIndicatorSize.tab,
                            indicator: ShapeDecoration(
                              color: palette.accent,
                              shape: const StadiumBorder(),
                            ),
                            splashBorderRadius: BorderRadius.circular(30),
                            labelColor: palette.onAccent,
                            unselectedLabelColor: palette.muted,
                            labelStyle: const TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                            ),
                            labelPadding: const EdgeInsets.symmetric(
                              horizontal: 4,
                            ),
                            tabs: const [
                              Tab(text: 'Cảnh báo'),
                              Tab(text: 'Tiết kiệm'),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                  Expanded(
                    child: Builder(
                      builder: (context) => AnimatedBuilder(
                        animation: DefaultTabController.of(context),
                        builder: (context, _) => IndexedStack(
                          index: DefaultTabController.of(context).index,
                          children: [
                            AlertsScreen(
                              key: _alerts,
                              repository: widget.repository,
                              entries: entries,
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
              backgroundColor: Colors.transparent,
              shape: const Border(),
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
                      _openSettings();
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
                settings: widget.repository.sample ? _settings : _openSettings,
                guide: personal
                    ? () => setState(() {
                        _setup = true;
                        _accountSettings = false;
                      })
                    : null,
                sample: widget.repository.sample,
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
          : Padding(
              padding: const EdgeInsets.fromLTRB(12, 4, 12, 10),
              child: GlassSurface(
                blur: true,
                radius: 32,
                padding: EdgeInsets.zero,
                child: NavigationBar(
                  animationDuration: glassMotion(context),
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
  final VoidCallback logout;
  final Widget themeButton;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 16, 0, 16),
      child: SizedBox(
        width: 248,
        child: GlassSurface(
          radius: 28,
          blur: true,
          padding: EdgeInsets.zero,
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
                  icon: sample
                      ? Icons.science_outlined
                      : Icons.settings_outlined,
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
        ),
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
  });

  final IconData icon;
  final String label;
  final VoidCallback? onTap;
  final bool selected;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    return AnimatedContainer(
      duration: glassMotion(context),
      decoration: BoxDecoration(
        color: selected ? palette.accent : Colors.transparent,
        borderRadius: BorderRadius.circular(16),
        boxShadow: selected && !reducedGlass.value
            ? [
                BoxShadow(
                  color: palette.accent.withValues(alpha: .17),
                  blurRadius: 12,
                  offset: const Offset(0, 5),
                ),
              ]
            : null,
      ),
      child: Material(
        type: MaterialType.transparency,
        child: ListTile(
          minTileHeight: 48,
          contentPadding: const EdgeInsets.symmetric(
            horizontal: SomayGap.field,
          ),
          selected: selected,
          textColor: palette.muted,
          iconColor: palette.muted,
          selectedColor: palette.onAccent,
          selectedTileColor: Colors.transparent,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(SomayRadius.control),
          ),
          leading: Icon(icon, size: 22),
          title: Text(
            label,
            style: TextStyle(
              fontSize: 15,
              fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
            ),
          ),
          onTap: onTap,
        ),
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
