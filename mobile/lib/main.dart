import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'src/app.dart';
import 'src/design.dart';

const _themeModeKey = 'somay.themeMode';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  if (kIsWeb) SemanticsBinding.instance.ensureSemantics();

  final preferences = SharedPreferencesAsync();
  var initialMode = ThemeMode.light;
  try {
    reducedGlass.value =
        await preferences.getBool('somay.reducedGlass') ?? false;
    final saved = await preferences.getString(_themeModeKey);
    initialMode = ThemeMode.values.asNameMap()[saved] ?? ThemeMode.light;
  } catch (error) {
    debugPrint('Could not load the theme preference: $error');
  }

  runApp(
    SomayApp(
      initialThemeMode: initialMode,
      initialLocation: kIsWeb ? Uri.base.fragment : '',
      onLocationChanged: kIsWeb
          ? (location) => SystemNavigator.routeInformationUpdated(
              uri: Uri(path: location.isEmpty ? '/' : location),
              replace: true,
            )
          : null,
      onThemeModeChanged: (mode) async {
        try {
          await preferences.setString(_themeModeKey, mode.name);
        } catch (error) {
          debugPrint('Could not save the theme preference: $error');
        }
      },
    ),
  );
}

class SomayApp extends StatefulWidget {
  const SomayApp({
    this.offlineDemo = false,
    this.initialThemeMode = ThemeMode.light,
    this.onThemeModeChanged,
    this.initialLocation = '',
    this.onLocationChanged,
    super.key,
  });

  final String initialLocation;
  final ValueChanged<String>? onLocationChanged;

  final bool offlineDemo;
  final ThemeMode initialThemeMode;
  final ValueChanged<ThemeMode>? onThemeModeChanged;

  @override
  State<SomayApp> createState() => _SomayAppState();
}

class _SomayAppState extends State<SomayApp> with WidgetsBindingObserver {
  static final _lightTheme = somayTheme();
  static final _darkTheme = somayTheme(brightness: Brightness.dark);
  late ThemeMode _mode = widget.initialThemeMode;
  late String _location = widget.initialLocation;

  // Registered before MaterialApp, which has no named routes to open.
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  /// Someone typed or pasted a page address into the open tab.
  @override
  Future<bool> didPushRouteInformation(RouteInformation information) async {
    _moved(information.uri.path);
    return true;
  }

  void _moved(String location) {
    setState(() => _location = location);
    widget.onLocationChanged?.call(location);
  }

  void _selectTheme(ThemeMode mode) {
    if (_mode == mode) return;
    setState(() => _mode = mode);
    widget.onThemeModeChanged?.call(mode);
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Sổ Mây',
    builder: (context, child) => GlassBackground(child: child!),
    debugShowCheckedModeBanner: false,
    locale: const Locale('vi', 'VN'),
    supportedLocales: const [Locale('vi', 'VN')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    theme: _lightTheme,
    darkTheme: _darkTheme,
    themeMode: _mode,
    onGenerateRoute: (_) => null,
    // One unnamed route: a named one would reset the browser address on start,
    // and the address is where the open page is kept across reloads.
    onGenerateInitialRoutes: (_) => [
      MaterialPageRoute<void>(builder: (_) => _home()),
    ],
  );

  Widget _home() => DemoApp(
    offlineDemo: widget.offlineDemo,
    themeButton: _ThemeModeButton(mode: _mode, onSelected: _selectTheme),
    location: _location,
    onLocationChanged: _moved,
  );
}

class _ThemeModeButton extends StatelessWidget {
  const _ThemeModeButton({required this.mode, required this.onSelected});

  final ThemeMode mode;
  final ValueChanged<ThemeMode> onSelected;

  @override
  Widget build(BuildContext context) => PopupMenuButton<ThemeMode>(
    tooltip: 'Giao diện',
    icon: Icon(
      Theme.of(context).brightness == Brightness.dark
          ? Icons.dark_mode_outlined
          : Icons.light_mode_outlined,
    ),
    onSelected: onSelected,
    itemBuilder: (context) => [
      CheckedPopupMenuItem(
        value: ThemeMode.system,
        checked: mode == ThemeMode.system,
        child: const Text('Theo hệ thống'),
      ),
      CheckedPopupMenuItem(
        value: ThemeMode.light,
        checked: mode == ThemeMode.light,
        child: const Text('Sáng'),
      ),
      CheckedPopupMenuItem(
        value: ThemeMode.dark,
        checked: mode == ThemeMode.dark,
        child: const Text('Tối'),
      ),
    ],
  );
}
