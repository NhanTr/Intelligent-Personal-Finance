import 'dart:ui' show FontFeature;

import 'package:flutter/material.dart';

abstract final class SomayColor {
  static const ink = Color(0xFF12261F);
  static const deep = Color(0xFF0F2E26);
  static const teal = Color(0xFF0D6B60);
  static const wash = Color(0xFFE6F2ED);
  static const canvas = Color(0xFFFAFBFA);
  static const line = Color(0xFFE2EAE6);
  static const muted = Color(0xFF53675E);
  static const amber = Color(0xFF854A0A);
  static const amberWash = Color(0xFFFDF4E5);
  static const rose = Color(0xFFB91C1C);
}

ThemeData somayTheme() {
  final colors = ColorScheme.fromSeed(seedColor: SomayColor.teal).copyWith(
    primary: SomayColor.teal,
    onPrimary: Colors.white,
    surface: Colors.white,
    onSurface: SomayColor.ink,
    onSurfaceVariant: SomayColor.muted,
    primaryContainer: SomayColor.wash,
    onPrimaryContainer: SomayColor.deep,
    outlineVariant: SomayColor.line,
    error: SomayColor.rose,
  );
  final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(10));
  const inputBorder = OutlineInputBorder(
    borderRadius: BorderRadius.all(Radius.circular(10)),
    borderSide: BorderSide(color: SomayColor.line),
  );
  return ThemeData(
    useMaterial3: true,
    colorScheme: colors,
    scaffoldBackgroundColor: SomayColor.canvas,
    dividerColor: SomayColor.line,
    appBarTheme: const AppBarThemeData(
      backgroundColor: SomayColor.canvas,
      surfaceTintColor: Colors.transparent,
      centerTitle: false,
    ),
    inputDecorationTheme: const InputDecorationThemeData(
      filled: true,
      fillColor: Colors.white,
      border: inputBorder,
      enabledBorder: inputBorder,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(shape: shape, minimumSize: const Size(0, 48)),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(shape: shape, minimumSize: const Size(0, 48)),
    ),
    navigationBarTheme: const NavigationBarThemeData(
      backgroundColor: Colors.white,
      indicatorColor: SomayColor.wash,
      labelTextStyle: WidgetStatePropertyAll(TextStyle(fontSize: 11)),
    ),
  );
}

class Brand extends StatelessWidget {
  const Brand({super.key});

  @override
  Widget build(BuildContext context) {
    return const Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        DecoratedBox(
          decoration: BoxDecoration(
            color: SomayColor.wash,
            borderRadius: BorderRadius.all(Radius.circular(9)),
          ),
          child: Padding(
            padding: EdgeInsets.all(8),
            child: Icon(Icons.account_balance_wallet_outlined, color: SomayColor.teal, size: 20),
          ),
        ),
        SizedBox(width: 9),
        Text('Sổ Mây', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
      ],
    );
  }
}

class ScreenContent extends StatelessWidget {
  const ScreenContent({
    required this.title,
    required this.description,
    required this.children,
    super.key,
  });

  final String title;
  final String description;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, bounds) {
      final padding = bounds.maxWidth >= 720 ? 32.0 : 16.0;
      return SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(padding, padding, padding, 32),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 1120),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Semantics(
                  header: true,
                  child: Text(
                    title,
                    style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
                const SizedBox(height: 6),
                Text(description, style: const TextStyle(color: SomayColor.muted)),
                const SizedBox(height: 24),
                ...children,
              ],
            ),
          ),
        ),
      );
    },
  );
}

class Panel extends StatelessWidget {
  const Panel({required this.child, this.title, super.key});

  final Widget child;
  final String? title;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: Colors.white,
      border: Border.all(color: SomayColor.line),
      borderRadius: BorderRadius.circular(14),
    ),
    child: title == null
        ? child
        : Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(title!, style: Theme.of(context).textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w800,
              )),
              const SizedBox(height: 14),
              child,
            ],
          ),
  );
}

class InformationPanel extends StatelessWidget {
  const InformationPanel({
    required this.title,
    required this.message,
    this.icon = Icons.info_outline,
    this.warning = false,
    this.action,
    super.key,
  });

  final String title;
  final String message;
  final IconData icon;
  final bool warning;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final color = warning ? SomayColor.amber : SomayColor.deep;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: warning ? SomayColor.amberWash : SomayColor.wash,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: color),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title, style: TextStyle(color: color, fontWeight: FontWeight.w800)),
                const SizedBox(height: 5),
                Text(message, style: TextStyle(color: color)),
                if (action != null) ...[const SizedBox(height: 12), action!],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class ResponsivePair extends StatelessWidget {
  const ResponsivePair({
    required this.first,
    required this.second,
    this.firstFlex = 1,
    this.secondFlex = 1,
    super.key,
  });

  final Widget first;
  final Widget second;
  final int firstFlex;
  final int secondFlex;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, bounds) => bounds.maxWidth >= 620
        ? Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(flex: firstFlex, child: first),
              const SizedBox(width: 16),
              Expanded(flex: secondFlex, child: second),
            ],
          )
        : Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [first, const SizedBox(height: 16), second],
          ),
  );
}

TextStyle numberStyle(BuildContext context, {double size = 24, Color? color}) =>
    Theme.of(context).textTheme.titleLarge!.copyWith(
      fontSize: size,
      color: color,
      fontWeight: FontWeight.w800,
      fontFeatures: const [FontFeature.tabularFigures()],
    );

class RetryPanel extends StatelessWidget {
  const RetryPanel({required this.retry, super.key});
  final VoidCallback retry;

  @override
  Widget build(BuildContext context) => InformationPanel(
    title: 'Không tải được dữ liệu',
    message: 'Nguồn dữ liệu demo đang không khả dụng. Bạn có thể thử tải lại.',
    warning: true,
    icon: Icons.cloud_off_outlined,
    action: OutlinedButton.icon(
      onPressed: retry, icon: const Icon(Icons.refresh), label: const Text('Thử lại'),
    ),
  );
}
