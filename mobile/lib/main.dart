import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'src/app.dart';
import 'src/design.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  if (kIsWeb) SemanticsBinding.instance.ensureSemantics();
  runApp(const SomayApp());
}

class SomayApp extends StatelessWidget {
  const SomayApp({this.offlineDemo = false, super.key});

  final bool offlineDemo;

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Sổ Mây',
    debugShowCheckedModeBanner: false,
    locale: const Locale('vi', 'VN'),
    supportedLocales: const [Locale('vi', 'VN')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    theme: somayTheme(),
    home: DemoApp(offlineDemo: offlineDemo),
  );
}
