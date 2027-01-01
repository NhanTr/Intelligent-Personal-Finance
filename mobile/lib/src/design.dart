import 'dart:ui';

import 'package:flutter/material.dart';

import 'motion.dart';

export 'motion.dart';

enum SomayColor {
  light(
    ink: Color(0xFF0C1830),
    muted: Color(0xFF3E4F6B),
    canvas: Color(0xFFF0F6FF),
    surface: Colors.white,
    input: Color(0xFFF9FAFB),
    line: Color(0xFFE4E7EC),
    accent: Color(0xFF154FC5),
    onAccent: Colors.white,
    wash: Color(0xFFE6EFFF),
    onWash: Color(0xFF103C9A),
    accentPanel: Color(0xFF0C1830),
    positive: Color(0xFF076D3F),
    positiveWash: Color(0xFFE7F6ED),
    autoWash: Color(0xFFEFFBF3),
    amber: Color(0xFF804409),
    amberWash: Color(0xFFFFF2DA),
    orange: Color(0xFFA33A00),
    orangeWash: Color(0xFFFFE8D9),
    rose: Color(0xFFAA1F22),
    roseWash: Color(0xFFFFEDEC),
  ),
  dark(
    ink: Color(0xFFF3F6FF),
    muted: Color(0xFFBCCBE0),
    canvas: Color(0xFF0B1220),
    surface: Color(0xFF131E31),
    input: Color(0xFF1A2940),
    line: Color(0xFF344561),
    accent: Color(0xFF94B8FF),
    onAccent: Color(0xFF081B3C),
    wash: Color(0xFF213A64),
    onWash: Color(0xFFD9E7FF),
    accentPanel: Color(0xFF0C1830),
    positive: Color(0xFF84DFAB),
    positiveWash: Color(0xFF173B31),
    autoWash: Color(0xFF17302F),
    amber: Color(0xFFFFCB81),
    amberWash: Color(0xFF3B2B1D),
    orange: Color(0xFFFFB07A),
    orangeWash: Color(0xFF43281A),
    rose: Color(0xFFFFB0AE),
    roseWash: Color(0xFF44242D),
  );

  const SomayColor({
    required this.ink,
    required this.muted,
    required this.canvas,
    required this.surface,
    required this.input,
    required this.line,
    required this.accent,
    required this.onAccent,
    required this.wash,
    required this.onWash,
    required this.accentPanel,
    required this.positive,
    required this.positiveWash,
    required this.autoWash,
    required this.amber,
    required this.amberWash,
    required this.orange,
    required this.orangeWash,
    required this.rose,
    required this.roseWash,
  });

  final Color ink;
  final Color muted;
  final Color canvas;
  final Color surface;
  final Color input;
  final Color line;
  final Color accent;
  final Color onAccent;
  final Color wash;
  final Color onWash;
  final Color accentPanel;
  final Color positive;
  final Color positiveWash;

  /// Danh mục do máy tự gán; nhạt hơn [positiveWash] để không lấn nội dung.
  final Color autoWash;
  final Color amber;
  final Color amberWash;
  final Color orange;
  final Color orangeWash;
  final Color rose;
  final Color roseWash;

  static SomayColor of(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? dark : light;
}

abstract final class SomayRadius {
  static const control = 14.0;
  static const card = 20.0;
  static const dialog = 24.0;
}

/// Khoảng cách dùng chung cho mọi màn hình (xem docs/GLASS_UI.md).
abstract final class SomayGap {
  /// Dòng phụ đi liền dòng chính.
  static const line = 4.0;

  /// Giữa các nút, chip trong cùng một nhóm.
  static const control = 8.0;

  /// Giữa các ô nhập, giữa tiêu đề và nội dung.
  static const field = 12.0;

  /// Giữa các khối.
  static const block = 16.0;

  /// Giữa các phần trong một khối lớn.
  static const section = 24.0;
}

ThemeData somayTheme({Brightness brightness = Brightness.light}) {
  final palette = brightness == Brightness.dark
      ? SomayColor.dark
      : SomayColor.light;
  final colors =
      ColorScheme.fromSeed(
        seedColor: SomayColor.light.accent,
        brightness: brightness,
      ).copyWith(
        primary: palette.accent,
        onPrimary: palette.onAccent,
        surface: palette.surface,
        surfaceContainer: palette.surface,
        surfaceContainerHigh: palette.input,
        onSurface: palette.ink,
        onSurfaceVariant: palette.muted,
        primaryContainer: palette.wash,
        onPrimaryContainer: palette.onWash,
        outline: palette.muted,
        outlineVariant: palette.line,
        error: palette.rose,
        errorContainer: palette.roseWash,
        onErrorContainer: palette.rose,
      );

  const shape = RoundedRectangleBorder(
    borderRadius: BorderRadius.all(Radius.circular(SomayRadius.control)),
  );
  const buttonText = TextStyle(
    fontFamily: 'Inter',
    fontSize: 14,
    height: 1.35,
    letterSpacing: 0,
    fontWeight: FontWeight.w700,
  );
  const buttonPadding = EdgeInsets.symmetric(
    horizontal: SomayGap.block,
    vertical: SomayGap.control,
  );
  final inputBorder = OutlineInputBorder(
    borderRadius: const BorderRadius.all(Radius.circular(SomayRadius.control)),
    borderSide: BorderSide(color: palette.line),
  );
  final theme = ThemeData(
    fontFamily: 'Inter',
    colorScheme: colors,
    scaffoldBackgroundColor: Colors.transparent,
    dividerColor: palette.line,
    focusColor: palette.accent.withValues(alpha: .18),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: palette.surface,
      surfaceTintColor: Colors.transparent,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(
          top: Radius.circular(SomayRadius.dialog),
        ),
      ),
    ),
    appBarTheme: AppBarThemeData(
      backgroundColor: palette.surface,
      foregroundColor: palette.ink,
      surfaceTintColor: Colors.transparent,
      shape: Border(bottom: BorderSide(color: palette.line)),
      centerTitle: false,
    ),
    inputDecorationTheme: InputDecorationThemeData(
      filled: true,
      fillColor: palette.input,
      border: inputBorder,
      enabledBorder: inputBorder,
      focusedBorder: inputBorder.copyWith(
        borderSide: BorderSide(color: palette.accent, width: 2),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        shape: shape,
        minimumSize: const Size(48, 48),
        visualDensity: VisualDensity.standard,
        padding: buttonPadding,
        textStyle: buttonText,
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        shape: shape,
        minimumSize: const Size(48, 48),
        visualDensity: VisualDensity.standard,
        padding: buttonPadding,
        textStyle: buttonText,
        backgroundColor: palette.surface,
        side: BorderSide(color: palette.line),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        shape: shape,
        minimumSize: const Size(48, 48),
        visualDensity: VisualDensity.standard,
        padding: const EdgeInsets.symmetric(
          horizontal: SomayGap.field,
          vertical: SomayGap.control,
        ),
        textStyle: buttonText,
      ),
    ),
    chipTheme: ChipThemeData(
      backgroundColor: palette.surface,
      selectedColor: palette.wash,
      checkmarkColor: palette.onWash,
      side: BorderSide(color: palette.line),
      shape: const StadiumBorder(),
      labelStyle: buttonText.copyWith(
        color: palette.ink,
        fontWeight: FontWeight.w600,
      ),
      secondaryLabelStyle: buttonText.copyWith(color: palette.onWash),
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 6),
    ),
    listTileTheme: ListTileThemeData(
      iconColor: palette.muted,
      horizontalTitleGap: SomayGap.field,
      minVerticalPadding: SomayGap.control,
      contentPadding: const EdgeInsets.symmetric(horizontal: SomayGap.block),
    ),
    expansionTileTheme: const ExpansionTileThemeData(
      shape: Border(),
      collapsedShape: Border(),
      expandedAlignment: Alignment.centerLeft,
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: SomayColor.light.accentPanel,
      contentTextStyle: buttonText.copyWith(
        color: Colors.white,
        fontWeight: FontWeight.w500,
      ),
      actionTextColor: SomayColor.dark.accent,
      closeIconColor: Colors.white,
      shape: shape,
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: SegmentedButton.styleFrom(
        shape: shape,
        side: BorderSide(color: palette.line),
        selectedBackgroundColor: palette.wash,
        selectedForegroundColor: palette.onWash,
        textStyle: buttonText,
      ),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: palette.surface,
      surfaceTintColor: Colors.transparent,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.all(Radius.circular(SomayRadius.dialog)),
      ),
      actionsPadding: const EdgeInsets.fromLTRB(24, 0, 24, 24),
      titleTextStyle: TextStyle(
        fontFamily: 'Inter',
        fontSize: 20,
        height: 1.35,
        fontWeight: FontWeight.w800,
        color: palette.ink,
      ),
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: palette.surface,
      surfaceTintColor: Colors.transparent,
    ),
    navigationBarTheme: NavigationBarThemeData(
      height: 68,
      elevation: 0,
      backgroundColor: Colors.transparent,
      indicatorColor: palette.wash,
      indicatorShape: const StadiumBorder(),
      iconTheme: WidgetStateProperty.resolveWith(
        (states) => IconThemeData(
          size: 22,
          color: states.contains(WidgetState.selected)
              ? palette.accent
              : palette.muted,
        ),
      ),
      labelTextStyle: WidgetStateProperty.resolveWith(
        (states) => TextStyle(
          fontSize: 11,
          fontWeight: states.contains(WidgetState.selected)
              ? FontWeight.w800
              : FontWeight.w600,
          color: states.contains(WidgetState.selected)
              ? palette.onWash
              : palette.muted,
        ),
      ),
    ),
  );
  final text = theme.textTheme.apply(
    bodyColor: palette.ink,
    displayColor: palette.ink,
  );
  return theme.copyWith(
    textTheme: text.copyWith(
      bodyLarge: text.bodyLarge?.copyWith(
        fontWeight: FontWeight.w500,
        letterSpacing: 0,
        height: 1.5,
      ),
      bodyMedium: text.bodyMedium?.copyWith(
        fontWeight: FontWeight.w500,
        letterSpacing: 0,
        height: 1.5,
      ),
      bodySmall: text.bodySmall?.copyWith(
        fontWeight: FontWeight.w500,
        letterSpacing: 0,
        height: 1.45,
      ),
      titleMedium: text.titleMedium?.copyWith(
        fontWeight: FontWeight.w700,
        letterSpacing: 0,
      ),
      titleSmall: text.titleSmall?.copyWith(
        fontWeight: FontWeight.w700,
        letterSpacing: 0,
      ),
      labelLarge: text.labelLarge?.copyWith(
        fontWeight: FontWeight.w700,
        letterSpacing: 0,
      ),
      labelMedium: text.labelMedium?.copyWith(letterSpacing: 0),
      labelSmall: text.labelSmall?.copyWith(letterSpacing: 0),
    ),
  );
}

class IconTile extends StatelessWidget {
  const IconTile(
    this.icon, {
    this.foreground,
    this.background,
    this.size = 34,
    super.key,
  });

  final IconData icon;
  final Color? foreground;
  final Color? background;
  final double size;

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      color: background ?? SomayColor.of(context).wash,
      borderRadius: BorderRadius.circular(SomayRadius.control),
    ),
    alignment: Alignment.center,
    child: Icon(
      icon,
      color: foreground ?? SomayColor.of(context).accent,
      size: size * .56,
    ),
  );
}

class Brand extends StatelessWidget {
  const Brand({this.onAccent = false, super.key});

  final bool onAccent;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 38,
          height: 38,
          decoration: BoxDecoration(
            gradient: const LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              colors: [Color(0xFF238EDC), Color(0xFF2346C3)],
            ),
            borderRadius: BorderRadius.circular(13),
            border: Border.all(color: Colors.white54),
          ),
          child: const Icon(Icons.cloud_rounded, size: 25, color: Colors.white),
        ),
        const SizedBox(width: 10),
        Flexible(
          child: Text(
            'Sổ Mây',
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              color: onAccent ? Colors.white : palette.ink,
              fontSize: 21,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
      ],
    );
  }
}

class AccentPanel extends StatelessWidget {
  const AccentPanel({required this.child, this.padding = 20, super.key});

  final Widget child;
  final double padding;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<bool>(
    valueListenable: reducedGlass,
    child: Padding(padding: EdgeInsets.all(padding), child: child),
    builder: (context, reduced, content) {
      final plain = reduced || MediaQuery.highContrastOf(context);
      return Container(
        clipBehavior: Clip.antiAlias,
        decoration: BoxDecoration(
          color: const Color(0xFF122E5D),
          gradient: plain
              ? null
              : const LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [
                    Color(0xFF101F48),
                    Color(0xFF173E87),
                    Color(0xFF0D5069),
                  ],
                ),
          borderRadius: BorderRadius.circular(SomayRadius.dialog),
          boxShadow: plain
              ? null
              : const [
                  BoxShadow(
                    color: Color(0x20234282),
                    offset: Offset(0, 8),
                    blurRadius: 22,
                  ),
                ],
        ),
        child: CustomPaint(
          painter: plain ? null : const _GlassWaves(),
          child: Material(type: MaterialType.transparency, child: content),
        ),
      );
    },
  );
}

/// Thin translucent waves drawn once behind the balance or welcome panel.
class _GlassWaves extends CustomPainter {
  const _GlassWaves();

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    for (var index = 0; index < 3; index++) {
      final y = index * .15;
      final wave = Path()
        ..moveTo(0, h * (.72 + y))
        ..cubicTo(
          w * .42,
          h * (1.52 - y),
          w * .78,
          h * (-.56 + y),
          w,
          h * (.2 + y),
        )
        ..lineTo(w, h)
        ..lineTo(0, h)
        ..close();
      canvas.drawPath(
        wave,
        Paint()
          ..shader = const LinearGradient(
            colors: [Color(0x03297FFF), Color(0x1849A1FF), Color(0x126AFDE3)],
          ).createShader(Offset.zero & size),
      );
      canvas.drawPath(
        wave,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1
          ..color = const Color(0x24E0FAFF),
      );
    }
  }

  @override
  bool shouldRepaint(_GlassWaves oldDelegate) => false;
}

class ScreenContent extends StatelessWidget {
  const ScreenContent({
    required this.title,
    required this.children,
    this.description,
    this.actions,
    super.key,
  });

  final String title;
  final String? description;
  final Widget? actions;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, bounds) {
      final wide = bounds.maxWidth >= 720;
      final padding = wide ? SomayGap.section : SomayGap.block;
      final heading = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Semantics(
            header: true,
            child: Text(
              title,
              style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                fontSize: wide ? 28 : 24,
                fontWeight: FontWeight.w800,
                letterSpacing: -.5,
              ),
            ),
          ),
          if (description case final description?) ...[
            const SizedBox(height: SomayGap.line),
            Text(
              description,
              style: TextStyle(color: SomayColor.of(context).muted),
            ),
          ],
        ],
      );
      return SmoothScrollView(
        padding: EdgeInsets.fromLTRB(padding, wide ? 28 : 18, padding, 32),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 1200),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (bounds.maxWidth >= 840 && actions != null)
                  Row(
                    children: [
                      Expanded(child: heading),
                      const SizedBox(width: 20),
                      Flexible(
                        child: Align(
                          alignment: AlignmentDirectional.centerEnd,
                          child: actions!,
                        ),
                      ),
                    ],
                  )
                else ...[
                  heading,
                  if (actions != null) ...[
                    const SizedBox(height: SomayGap.block),
                    actions!,
                  ],
                ],
                const SizedBox(height: SomayGap.block),
                for (final child in children) ...[
                  child,
                  const SizedBox(height: SomayGap.block),
                ],
              ],
            ),
          ),
        ),
      );
    },
  );
}

class Panel extends StatelessWidget {
  const Panel({
    required this.child,
    this.title,
    this.icon,
    this.trailing,
    this.blur = false,
    super.key,
  });

  final Widget child;
  final String? title;
  final IconData? icon;
  final Widget? trailing;
  final bool blur;

  @override
  Widget build(BuildContext context) {
    final narrow = MediaQuery.sizeOf(context).width < 600;
    // Chữ phóng lớn trên điện thoại: nút xuống dòng để không tràn.
    final below =
        trailing != null &&
        narrow &&
        MediaQuery.textScalerOf(context).scale(14) > 14 * 1.4;
    return GlassSurface(
      blur: blur,
      padding: EdgeInsets.all(narrow ? 16 : 24),
      child: title == null
          ? child
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    if (icon case final icon?) ...[
                      IconTile(icon),
                      const SizedBox(width: SomayGap.field),
                    ],
                    Expanded(
                      child: Semantics(
                        header: true,
                        child: Text(
                          title!,
                          style: Theme.of(context).textTheme.titleMedium
                              ?.copyWith(fontWeight: FontWeight.w800),
                        ),
                      ),
                    ),
                    if (!below) ?trailing,
                  ],
                ),
                if (below)
                  Align(alignment: Alignment.centerLeft, child: trailing),
                const SizedBox(height: SomayGap.block),
                child,
              ],
            ),
    );
  }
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
    final palette = SomayColor.of(context);
    final color = warning ? palette.amber : palette.onWash;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: warning ? palette.amberWash : palette.wash,
        borderRadius: BorderRadius.circular(SomayRadius.card),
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
                Text(
                  title,
                  style: TextStyle(color: color, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: SomayGap.line),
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
    this.sameHeight = false,
    super.key,
  });

  final Widget first;
  final Widget second;
  final int firstFlex;
  final int secondFlex;

  /// Kéo hai thẻ cao bằng nhau. Không dùng khi bên trong có LayoutBuilder.
  final bool sameHeight;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, bounds) {
      if (bounds.maxWidth < 620 ||
          MediaQuery.textScalerOf(context).scale(14) > 20) {
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            first,
            const SizedBox(height: SomayGap.block),
            second,
          ],
        );
      }
      final row = Row(
        crossAxisAlignment: sameHeight
            ? CrossAxisAlignment.stretch
            : CrossAxisAlignment.start,
        children: [
          Expanded(flex: firstFlex, child: first),
          const SizedBox(width: SomayGap.block),
          Expanded(flex: secondFlex, child: second),
        ],
      );
      return sameHeight ? IntrinsicHeight(child: row) : row;
    },
  );
}

/// Một nhóm nút. Màn rộng: các nút nằm cùng hàng, rộng theo chữ.
/// Màn hẹp: nút chính trải hết chiều ngang, các nút phụ xếp bên dưới.
class ActionRow extends StatelessWidget {
  const ActionRow({this.primary, this.secondary = const [], super.key});

  final Widget? primary;
  final List<Widget> secondary;

  @override
  Widget build(BuildContext context) {
    Widget group(List<Widget> buttons) => Wrap(
      spacing: SomayGap.control,
      runSpacing: SomayGap.control,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: buttons,
    );
    if (primary == null || MediaQuery.sizeOf(context).width >= 600) {
      return group([?primary, ...secondary]);
    }
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        primary!,
        if (secondary.isNotEmpty) ...[
          const SizedBox(height: SomayGap.control),
          group(secondary),
        ],
      ],
    );
  }
}

/// Các số tổng: xếp cột khi đủ rộng, mỗi số một dòng trên điện thoại.
class AmountSummary extends StatelessWidget {
  const AmountSummary({required this.items, super.key});

  final List<({String label, String value, Color? color})> items;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, bounds) {
      final muted = TextStyle(color: SomayColor.of(context).muted);
      if (bounds.maxWidth < 520) {
        return Column(
          children: [
            for (final (index, item) in items.indexed) ...[
              if (index > 0) const SizedBox(height: SomayGap.control),
              Row(
                children: [
                  Expanded(flex: 2, child: Text(item.label, style: muted)),
                  const SizedBox(width: SomayGap.field),
                  Expanded(
                    flex: 3,
                    child: Text(
                      item.value,
                      textAlign: TextAlign.end,
                      style: numberStyle(context, size: 18, color: item.color),
                    ),
                  ),
                ],
              ),
            ],
          ],
        );
      }
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final item in items)
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(item.label, style: muted),
                  const SizedBox(height: SomayGap.line),
                  Text(
                    item.value,
                    style: numberStyle(context, size: 20, color: item.color),
                  ),
                ],
              ),
            ),
        ],
      );
    },
  );
}

/// Thông báo nổi, không trải hết màn hình rộng.
void showNotice(
  BuildContext context,
  String message, {
  SnackBarAction? action,
  Duration duration = const Duration(seconds: 4),
}) {
  final width = MediaQuery.sizeOf(context).width;
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(
      SnackBar(
        content: Text(message),
        action: action,
        // Nút đi kèm không giữ thông báo lại mãi trên màn hình.
        persist: false,
        duration: duration,
        width: width < 600 ? null : 480,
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
    message: 'Chưa kết nối được dữ liệu. Kiểm tra kết nối rồi thử lại.',
    warning: true,
    icon: Icons.cloud_off_outlined,
    action: OutlinedButton.icon(
      onPressed: retry,
      icon: const Icon(Icons.refresh),
      label: const Text('Thử lại'),
    ),
  );
}

class GlassSurface extends StatelessWidget {
  const GlassSurface({
    required this.child,
    this.padding = const EdgeInsets.all(20),
    this.blur = false,
    this.radius = SomayRadius.card,
    super.key,
  });
  final Widget child;
  final EdgeInsetsGeometry padding;
  final bool blur;
  final double radius;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<bool>(
    valueListenable: reducedGlass,
    child: Material(type: MaterialType.transparency, child: child),
    builder: (context, reduced, content) {
      final palette = SomayColor.of(context);
      final dark = palette == SomayColor.dark;
      final plain = reduced || MediaQuery.highContrastOf(context);
      final glass = blur && !plain;
      final corners = BorderRadius.circular(radius);
      final tint = palette.surface;
      final surface = Container(
        padding: padding,
        decoration: BoxDecoration(
          borderRadius: corners,
          color: plain ? tint : null,
          gradient: plain
              ? null
              : LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [
                    tint.withValues(alpha: glass ? .88 : .98),
                    tint.withValues(alpha: glass ? (dark ? .80 : .65) : .91),
                  ],
                ),
          border: Border.all(
            color: plain
                ? palette.line
                : dark
                ? const Color(0xFF394A66)
                : const Color(0xEDFFFFFF),
          ),
        ),
        child: content,
      );
      return DecoratedBox(
        decoration: BoxDecoration(
          borderRadius: corners,
          boxShadow: plain
              ? null
              : [
                  BoxShadow(
                    color: const Color(
                      0xFF153969,
                    ).withValues(alpha: glass ? .10 : .055),
                    blurRadius: glass ? 28 : 18,
                    offset: const Offset(0, 6),
                  ),
                ],
        ),
        child: glass
            ? ClipRRect(
                borderRadius: corners,
                child: BackdropFilter(
                  filter: ImageFilter.blur(sigmaX: 14, sigmaY: 14),
                  child: surface,
                ),
              )
            : surface,
      );
    },
  );
}

class GlassBackground extends StatelessWidget {
  const GlassBackground({required this.child, super.key});
  final Widget child;
  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final dark = palette == SomayColor.dark;
    return ValueListenableBuilder<bool>(
      valueListenable: reducedGlass,
      child: child,
      builder: (context, reduced, content) {
        final plain = reduced || MediaQuery.highContrastOf(context);
        return DecoratedBox(
          decoration: BoxDecoration(
            color: palette.canvas,
            gradient: plain
                ? null
                : LinearGradient(
                    begin: Alignment.topLeft,
                    end: Alignment.bottomRight,
                    colors: dark
                        ? const [
                            Color(0xFF182F55),
                            Color(0xFF0B1220),
                            Color(0xFF0F3039),
                          ]
                        : const [
                            Color(0xFFD0E4FF),
                            Color(0xFFF2F6FF),
                            Color(0xFFD2F4EE),
                          ],
                  ),
          ),
          child: content,
        );
      },
    );
  }
}

/// Show the explanation only when requested, keeping the decision visible.
class ExplanationButton extends StatelessWidget {
  const ExplanationButton({
    required this.label,
    required this.body,
    this.title,
    this.technical,
    this.iconOnly = false,
    super.key,
  });

  final String label;
  final String? title;
  final Widget body;
  final Widget? technical;
  final bool iconOnly;

  @override
  Widget build(BuildContext context) {
    void open() => showDialog<void>(
      context: context,
      builder: (dialogContext) => Dialog(
        insetPadding: const EdgeInsets.symmetric(horizontal: 20, vertical: 24),
        backgroundColor: Colors.transparent,
        elevation: 0,
        constraints: const BoxConstraints(maxWidth: 440),
        child: GlassSurface(
          blur: true,
          padding: EdgeInsets.zero,
          child: SmoothScrollView(
            padding: const EdgeInsets.fromLTRB(20, 12, 16, 20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Semantics(
                        header: true,
                        child: Text(
                          title ?? label,
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Đóng',
                      onPressed: () => Navigator.pop(dialogContext),
                      icon: const Icon(Icons.close_rounded),
                    ),
                  ],
                ),
                const SizedBox(height: SomayGap.control),
                body,
                if (technical != null) ...[
                  const SizedBox(height: SomayGap.field),
                  ExpansionTile(
                    tilePadding: EdgeInsets.zero,
                    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                    title: const Text('Chi tiết kỹ thuật'),
                    children: [technical!],
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );

    return iconOnly
        ? IconButton(
            tooltip: label,
            icon: const Icon(Icons.info_outline_rounded, size: 19),
            color: Colors.white,
            onPressed: open,
          )
        : TextButton.icon(
            onPressed: open,
            icon: const Icon(Icons.info_outline_rounded, size: 18),
            label: Text(label),
          );
  }
}
