import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'src/app.dart';
import 'src/design.dart';

void main() => runApp(const SomayApp());

class SomayApp extends StatelessWidget {
  const SomayApp({super.key});

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Sổ Mây',
    debugShowCheckedModeBanner: false,
    locale: const Locale('vi', 'VN'),
    supportedLocales: const [Locale('vi', 'VN')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    theme: somayTheme(),
    home: const DemoApp(),
  );
}
