import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'column_chart.dart';
import 'design.dart';
import 'finance.dart';

/// Compact Vietnamese currency text for tight chart callouts (e.g. `14,29 tr ₫`).
String compactMoney(BigInt amount, {bool showPlus = false}) {
  final sign = amount.isNegative
      ? '−'
      : showPlus && amount > BigInt.zero
      ? '+'
      : '';
  final abs = amount.abs();
  final billion = BigInt.from(1000000000);
  final million = BigInt.from(1000000);
  final thousand = BigInt.from(1000);

  String withDecimals(BigInt unit, String suffix, int decimals) {
    final whole = abs ~/ unit;
    if (decimals <= 0) return '$sign${digitsVnd(whole)} $suffix ₫';
    final scale = BigInt.from(math.pow(10, decimals).toInt());
    final frac = (abs.remainder(unit) * scale) ~/ unit;
    if (frac == BigInt.zero) return '$sign${digitsVnd(whole)} $suffix ₫';
    final raw = frac
        .toString()
        .padLeft(decimals, '0')
        .replaceFirst(RegExp(r'0+$'), '');
    return '$sign${digitsVnd(whole)},$raw $suffix ₫';
  }

  if (abs >= billion) return withDecimals(billion, 'tỷ', 2);
  if (abs >= million) return withDecimals(million, 'tr', 2);
  if (abs >= thousand) {
    final k = abs ~/ thousand;
    final rem = (abs.remainder(thousand) * BigInt.from(10)) ~/ thousand;
    if (rem == BigInt.zero || k >= BigInt.from(100)) {
      return '$sign${digitsVnd(k)}k ₫';
    }
    return '$sign${digitsVnd(k)},$rem k ₫';
  }
  return '$sign${digitsVnd(abs)} ₫';
}

/// Short Vietnamese axis tick formatter (`0`, `2 tr`, `500k`, `1,5 tỷ`).
String formatShortAxis(BigInt value) {
  if (value == BigInt.zero) return '0';
  const units = [(1000000000, 'tỷ'), (1000000, 'tr'), (1000, 'k')];
  for (final (unit, suffix) in units) {
    final divisor = BigInt.from(unit);
    if (value >= divisor) {
      final whole = digitsVnd(value ~/ divisor);
      final decimal = value.remainder(divisor) * BigInt.from(10) ~/ divisor;
      final num = decimal == BigInt.zero ? whole : '$whole,$decimal';
      return suffix == 'k' ? '${num}k' : '$num $suffix';
    }
  }
  return value.toString();
}

String _paddedShortDate(DateTime date) =>
    '${date.day.toString().padLeft(2, '0')}/${date.month.toString().padLeft(2, '0')}';

/// Soft-tinted semantic delta pill matching Sổ Mây's light/dark palette.
class DeltaBadge extends StatelessWidget {
  const DeltaBadge({required this.label, required this.tone, super.key});

  final String label;
  final DeltaTone tone;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final (foreground, background) = switch (tone) {
      DeltaTone.positive => (palette.positive, palette.positiveWash),
      DeltaTone.negative => (palette.rose, palette.roseWash),
      DeltaTone.accent => (palette.onWash, palette.wash),
      DeltaTone.neutral => (palette.muted, palette.input),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: foreground.withValues(alpha: 0.16)),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 12,
          color: foreground,
          fontWeight: FontWeight.w700,
          fontFeatures: const [FontFeature.tabularFigures()],
        ),
      ),
    );
  }
}

enum DeltaTone { positive, negative, accent, neutral }

/// Smooth area-line trend chart with dashed horizontal gridlines, optional
/// amber weekly budget reference line, and a floating dark-navy pointer tooltip.
class AreaTrendChart extends StatefulWidget {
  const AreaTrendChart({
    required this.groups,
    required this.emptyMessage,
    this.budgetReference,
    this.lineColor,
    this.visibleCount = 5,
    this.showNavigation = true,
    super.key,
  });

  final List<ChartGroup> groups;
  final String emptyMessage;
  final BigInt? budgetReference;
  final Color? lineColor;
  final int visibleCount;
  final bool showNavigation;

  @override
  State<AreaTrendChart> createState() => _AreaTrendChartState();
}

class _AreaTrendChartState extends State<AreaTrendChart> {
  static const _height = 172.0;
  static const _topHeadroom = 44.0;
  int? _indexOfWeek(DateTime? week) {
    if (week == null) return null;
    for (var i = 0; i < widget.groups.length; i++) {
      if (weekStart(widget.groups[i].period.start) == week) return i;
    }
    return null;
  }

  DateTime? _selectedWeek;
  DateTime? _windowEndWeek;

  int get _lastIndex => math.max(0, widget.groups.length - 1);

  int _resolvedVisibleCount() => widget.visibleCount.clamp(1, math.max(1, widget.groups.length));

  int _resolvedActiveIndex() =>
      (_indexOfWeek(_selectedWeek) ?? _lastIndex).clamp(0, _lastIndex);

  int _resolvedWindowEnd() {
    final visible = _resolvedVisibleCount();
    final minEnd = math.max(0, visible - 1);
    return (_indexOfWeek(_windowEndWeek) ?? _lastIndex).clamp(
      minEnd,
      _lastIndex,
    );
  }

  void _stepBy(int delta) {
    final visible = _resolvedVisibleCount();
    final next = (_resolvedActiveIndex() + delta).clamp(0, _lastIndex);
    var end = _resolvedWindowEnd();
    final start = math.max(0, end - visible + 1);
    if (next < start) {
      end = math.min(_lastIndex, next + visible - 1);
    } else if (next > end) {
      end = next;
    }
    setState(() {
      _selectedWeek = weekStart(widget.groups[next].period.start);
      _windowEndWeek = weekStart(widget.groups[end].period.start);
    });
  }

  @override
  void didUpdateWidget(AreaTrendChart oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (_selectedWeek != null && _indexOfWeek(_selectedWeek) == null) {
      _selectedWeek = null;
    }
    if (_windowEndWeek != null && _indexOfWeek(_windowEndWeek) == null) {
      _windowEndWeek = null;
    }
  }

  @override
  Widget build(BuildContext context) {
    final allValues = [
      for (final group in widget.groups)
        group.values.firstOrNull ?? BigInt.zero,
    ];
    final overallMax = allValues.fold(
      BigInt.zero,
      (max, value) => value > max ? value : max,
    );
    if (widget.groups.isEmpty || overallMax == BigInt.zero) {
      return Text(widget.emptyMessage);
    }

    final visibleCount = _resolvedVisibleCount();
    final windowEnd = _resolvedWindowEnd();
    final windowStart = math.max(0, windowEnd - visibleCount + 1);
    final visibleGroups = widget.groups.sublist(windowStart, windowEnd + 1);
    final values = allValues.sublist(windowStart, windowEnd + 1);

    final palette = SomayColor.of(context);
    final accent = widget.lineColor ?? palette.accent;
    final budget =
        widget.budgetReference != null && widget.budgetReference! > BigInt.zero
        ? widget.budgetReference
        : null;
    final windowMax = values.fold(
      BigInt.zero,
      (max, value) => value > max ? value : max,
    );
    final maxData = windowMax > BigInt.zero ? windowMax : overallMax;
    final maxVal = budget != null && budget > maxData ? budget : maxData;
    final (step, tickCount) = computeAxisScale(maxVal);
    final ceiling = (step * BigInt.from(tickCount)).toDouble();
    final labels = [
      for (var tick = 0; tick <= tickCount; tick++)
        formatShortAxis(step * BigInt.from(tick)),
    ];

    final globalActiveIdx = _resolvedActiveIndex().clamp(windowStart, windowEnd);
    final activeIdx = globalActiveIdx - windowStart;
    final activeGroup = visibleGroups[activeIdx];
    final activeValue = values[activeIdx];
    final activeRatio = (activeValue.toDouble() / ceiling).clamp(0.0, 1.0);
    final tooltipText = money(activeValue);
    final canGoBack = widget.groups.length > 1 && globalActiveIdx > 0;
    final canGoForward =
        widget.groups.length > 1 && globalActiveIdx < _lastIndex;
    final weekRangeText = activeGroup.period.start == activeGroup.period.end
        ? 'Tuần ${_paddedShortDate(activeGroup.period.start)}'
        : 'Tuần ${_paddedShortDate(activeGroup.period.start)} – '
              '${_paddedShortDate(activeGroup.period.end)}';

    final axisStyle = TextStyle(
      fontSize: 11,
      color: palette.muted,
      fontWeight: FontWeight.w500,
      fontFeatures: const [FontFeature.tabularFigures()],
    );
    final labelStyle = DefaultTextStyle.of(context).style.merge(axisStyle);
    final axisWidth = labels.fold<double>(0, (width, label) {
      final painter = TextPainter(
        text: TextSpan(text: label, style: labelStyle),
        textDirection: Directionality.of(context),
        textScaler: MediaQuery.textScalerOf(context),
      )..layout();
      final widest = math.max(width, painter.width);
      painter.dispose();
      return widest;
    });

    final textScale = MediaQuery.textScalerOf(context).scale(14) / 14;
    final labelStep = visibleGroups.length > 3 && textScale > 1.25 ? 2 : 1;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.showNavigation && widget.groups.length > 1) ...[
          Container(
            decoration: BoxDecoration(
              color: palette.input,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: palette.line),
            ),
            child: Row(
              children: [
                IconButton(
                  tooltip: 'Tuần trước',
                  constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                  icon: const Icon(Icons.chevron_left_rounded),
                  onPressed: canGoBack ? () => _stepBy(-1) : null,
                ),
                Expanded(
                  child: Text(
                    weekRangeText,
                    textAlign: TextAlign.center,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 13,
                      color: palette.ink,
                      fontWeight: FontWeight.w700,
                      fontFeatures: const [FontFeature.tabularFigures()],
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Tuần sau',
                  constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                  icon: const Icon(Icons.chevron_right_rounded),
                  onPressed: canGoForward ? () => _stepBy(1) : null,
                ),
              ],
            ),
          ),
          const SizedBox(height: 10),
        ],
        if (budget != null) ...[
          Align(
            alignment: Alignment.centerLeft,
            child: ChartLegendPill(
              label: 'Ngân sách ${compactMoney(budget)}',
              color: palette.amber,
              dashed: true,
            ),
          ),
          const SizedBox(height: 8),
        ],
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ExcludeSemantics(
              child: Padding(
                padding: const EdgeInsets.only(top: _topHeadroom),
                child: SizedBox(
                  width: axisWidth.ceilToDouble() + 8,
                  height: _height,
                  child: Stack(
                    clipBehavior: Clip.none,
                    children: [
                      for (var tick = 0; tick <= tickCount; tick++)
                        Positioned(
                          top: _height * (1 - tick / tickCount) - 8,
                          left: 0,
                          right: 8,
                          child: Text(
                            labels[tick],
                            textAlign: TextAlign.end,
                            style: axisStyle,
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
            Expanded(
              child: Column(
                children: [
                  SizedBox(
                    height: _height + _topHeadroom,
                    child: LayoutBuilder(
                      builder: (context, bounds) {
                        final chartWidth = bounds.maxWidth;
                        final dotX = visibleGroups.length == 1
                            ? chartWidth / 2
                            : (chartWidth / visibleGroups.length) *
                                  (activeIdx + 0.5);
                        final dotY = _topHeadroom + _height * (1 - activeRatio);

                        final tipStyle = TextStyle(
                          color: Colors.white,
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          fontFeatures: const [FontFeature.tabularFigures()],
                        );
                        final tipPainter = TextPainter(
                          text: TextSpan(text: tooltipText, style: tipStyle),
                          textDirection: Directionality.of(context),
                          textScaler: MediaQuery.textScalerOf(
                            context,
                          ).clamp(maxScaleFactor: 1.4),
                        )..layout();
                        final tipWidth = math.min(
                          chartWidth,
                          tipPainter.width + 20,
                        );
                        final tipHeight = tipPainter.height + 10;
                        tipPainter.dispose();

                        final tipLeft = (dotX - tipWidth / 2)
                            .clamp(0.0, math.max(0.0, chartWidth - tipWidth))
                            .toDouble();
                        final tipTop = math.max(0.0, dotY - tipHeight - 14);
                        final arrowX = (dotX - tipLeft)
                            .clamp(10.0, math.max(10.0, tipWidth - 10.0))
                            .toDouble();

                        return Stack(
                          clipBehavior: Clip.none,
                          children: [
                            Positioned(
                              top: _topHeadroom,
                              left: 0,
                              right: 0,
                              bottom: 0,
                              child: CustomPaint(
                                painter: _AreaTrendPainter(
                                  values: [
                                    for (final v in values) v.toDouble(),
                                  ],
                                  ceiling: ceiling,
                                  ticks: tickCount,
                                  activeIndex: activeIdx,
                                  lineColor: accent,
                                  gridColor: palette.line,
                                  dotRingColor: palette.surface,
                                  budgetValue: budget?.toDouble(),
                                  budgetColor: palette.amber,
                                ),
                              ),
                            ),
                            Positioned(
                              top: _topHeadroom,
                              left: 0,
                              right: 0,
                              bottom: 0,
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  for (var i = 0; i < visibleGroups.length; i++)
                                    Expanded(
                                      child: Semantics(
                                        button: true,
                                        selected: i == activeIdx,
                                        label:
                                            'Tuần ${visibleGroups[i].label} · '
                                            '${visibleGroups[i].period.label}, '
                                            'Chi ${money(values[i])}',
                                        child: GestureDetector(
                                          behavior: HitTestBehavior.opaque,
                                          onTap: () => setState(() {
                                            _selectedWeek = weekStart(
                                              widget
                                                  .groups[windowStart + i]
                                                  .period
                                                  .start,
                                            );
                                            _windowEndWeek = weekStart(
                                              widget
                                                  .groups[windowEnd]
                                                  .period
                                                  .start,
                                            );
                                          }),
                                        ),
                                      ),
                                    ),
                                ],
                              ),
                            ),
                            Positioned(
                              left: tipLeft,
                              top: tipTop,
                              child: IgnorePointer(
                                child: CustomPaint(
                                  painter: _BubblePointerPainter(
                                    color: palette.accentPanel,
                                    arrowX: arrowX,
                                    bodyHeight: tipHeight,
                                  ),
                                  child: Container(
                                    constraints: BoxConstraints(
                                      maxWidth: chartWidth,
                                    ),
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 10,
                                      vertical: 5,
                                    ),
                                    margin: const EdgeInsets.only(bottom: 6),
                                    child: Text(
                                      tooltipText,
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      textScaler: MediaQuery.textScalerOf(
                                        context,
                                      ).clamp(maxScaleFactor: 1.4),
                                      style: tipStyle,
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          ],
                        );
                      },
                    ),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      for (var i = 0; i < visibleGroups.length; i++)
                        Expanded(
                          child: FittedBox(
                            fit: BoxFit.scaleDown,
                            child: Text(
                              i % labelStep == 0 ||
                                      i == visibleGroups.length - 1 ||
                                      i == activeIdx
                                  ? _paddedShortDate(
                                      visibleGroups[i].period.start,
                                    )
                                  : '',
                              textAlign: TextAlign.center,
                              maxLines: 1,
                              style: axisStyle.copyWith(
                                color: i == activeIdx ? accent : palette.muted,
                                fontWeight: i == activeIdx
                                    ? FontWeight.w700
                                    : FontWeight.w500,
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ),
      ],
    );
  }
}

class _BubblePointerPainter extends CustomPainter {
  const _BubblePointerPainter({
    required this.color,
    required this.arrowX,
    required this.bodyHeight,
  });

  final Color color;
  final double arrowX;
  final double bodyHeight;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()..color = color;
    final body = Rect.fromLTWH(0, 0, size.width, bodyHeight);
    canvas.drawRRect(RRect.fromRectAndRadius(body, const Radius.circular(8)), paint);
    final arrow = Path()
      ..moveTo(arrowX - 5, bodyHeight - 0.5)
      ..lineTo(arrowX + 5, bodyHeight - 0.5)
      ..lineTo(arrowX, bodyHeight + 6)
      ..close();
    canvas.drawPath(arrow, paint);
  }

  @override
  bool shouldRepaint(_BubblePointerPainter oldDelegate) =>
      oldDelegate.color != color ||
      oldDelegate.arrowX != arrowX ||
      oldDelegate.bodyHeight != bodyHeight;
}

class _AreaTrendPainter extends CustomPainter {
  const _AreaTrendPainter({
    required this.values,
    required this.ceiling,
    required this.ticks,
    required this.activeIndex,
    required this.lineColor,
    required this.gridColor,
    required this.dotRingColor,
    required this.budgetValue,
    required this.budgetColor,
  });

  final List<double> values;
  final double ceiling;
  final int ticks;
  final int activeIndex;
  final Color lineColor;
  final Color gridColor;
  final Color dotRingColor;
  final double? budgetValue;
  final Color budgetColor;

  @override
  void paint(Canvas canvas, Size size) {
    final gridPaint = Paint()
      ..color = gridColor
      ..strokeWidth = 1;
    final baselinePaint = Paint()
      ..color = gridColor
      ..strokeWidth = 1.2;
    for (var tick = 0; tick <= ticks; tick++) {
      final y = size.height * tick / ticks;
      if (tick == ticks) {
        canvas.drawLine(Offset(0, y), Offset(size.width, y), baselinePaint);
      } else {
        drawDashedHorizontalLine(canvas, y, size.width, gridPaint);
      }
    }

    if (budgetValue != null && ceiling > 0) {
      final ratio = (budgetValue! / ceiling).clamp(0.0, 1.0);
      final budgetY = size.height * (1 - ratio);
      final budgetPaint = Paint()
        ..color = budgetColor.withValues(alpha: 0.9)
        ..strokeWidth = 1.6;
      drawDashedHorizontalLine(
        canvas,
        budgetY,
        size.width,
        budgetPaint,
        dashWidth: 6,
        dashGap: 4,
      );
    }

    if (values.isEmpty || ceiling <= 0) return;

    final stepX = values.length == 1 ? 0.0 : size.width / values.length;
    final points = <Offset>[
      for (var i = 0; i < values.length; i++)
        Offset(
          values.length == 1 ? size.width / 2 : stepX * (i + 0.5),
          size.height * (1 - (values[i] / ceiling).clamp(0.0, 1.0)),
        ),
    ];

    if (points.length == 1) {
      final p = points.single;
      canvas.drawCircle(
        p,
        8,
        Paint()..color = lineColor.withValues(alpha: 0.18),
      );
      canvas.drawCircle(p, 5.5, Paint()..color = dotRingColor);
      canvas.drawCircle(p, 4, Paint()..color = lineColor);
      return;
    }

    final linePath = Path()..moveTo(points.first.dx, points.first.dy);
    for (var i = 0; i < points.length - 1; i++) {
      final p0 = points[i];
      final p1 = points[i + 1];
      final midX = (p0.dx + p1.dx) / 2;
      linePath.cubicTo(midX, p0.dy, midX, p1.dy, p1.dx, p1.dy);
    }

    final areaPath = Path.from(linePath)
      ..lineTo(points.last.dx, size.height)
      ..lineTo(points.first.dx, size.height)
      ..close();

    final gradient = LinearGradient(
      begin: Alignment.topCenter,
      end: Alignment.bottomCenter,
      colors: [
        lineColor.withValues(alpha: 0.24),
        lineColor.withValues(alpha: 0.01),
      ],
    );
    canvas.drawPath(
      areaPath,
      Paint()..shader = gradient.createShader(Offset.zero & size),
    );

    canvas.drawPath(
      linePath,
      Paint()
        ..color = lineColor
        ..strokeWidth = 2.6
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round
        ..strokeJoin = StrokeJoin.round,
    );

    final activePoint = points[activeIndex];
    final guidePaint = Paint()
      ..color = lineColor.withValues(alpha: 0.24)
      ..strokeWidth = 1.2;
    canvas.drawLine(
      Offset(activePoint.dx, activePoint.dy),
      Offset(activePoint.dx, size.height),
      guidePaint,
    );

    for (var i = 0; i < points.length; i++) {
      if (i == activeIndex) continue;
      canvas.drawCircle(points[i], 3.8, Paint()..color = dotRingColor);
      canvas.drawCircle(
        points[i],
        2.7,
        Paint()..color = lineColor.withValues(alpha: 0.9),
      );
    }

    canvas.drawCircle(
      activePoint,
      9,
      Paint()..color = lineColor.withValues(alpha: 0.16),
    );
    canvas.drawCircle(activePoint, 5.8, Paint()..color = dotRingColor);
    canvas.drawCircle(activePoint, 4.0, Paint()..color = lineColor);
  }

  @override
  bool shouldRepaint(_AreaTrendPainter oldDelegate) =>
      oldDelegate.activeIndex != activeIndex ||
      oldDelegate.ceiling != ceiling ||
      oldDelegate.ticks != ticks ||
      oldDelegate.lineColor != lineColor ||
      oldDelegate.gridColor != gridColor ||
      oldDelegate.dotRingColor != dotRingColor ||
      oldDelegate.budgetValue != budgetValue ||
      oldDelegate.budgetColor != budgetColor ||
      oldDelegate.values.length != values.length ||
      Iterable<int>.generate(
        values.length,
      ).any((i) => oldDelegate.values[i] != values[i]);
}

/// Interactive thick Donut chart with in-slice percentage labels, centered
/// total (or selected slice), and compact Top-3 + "Còn lại" grouping.
class CategoryDonutChart extends StatefulWidget {
  const CategoryDonutChart({
    required this.categories,
    required this.totalExpenses,
    required this.emptyMessage,
    this.expanded = false,
    super.key,
  });

  final List<MapEntry<String, BigInt>> categories;
  final BigInt totalExpenses;
  final String emptyMessage;
  final bool expanded;

  @override
  State<CategoryDonutChart> createState() => _CategoryDonutChartState();
}

class _CategoryDonutChartState extends State<CategoryDonutChart> {
  String? _selectedKey;

  List<Color> _paletteFor(BuildContext context, {required bool compactRest}) {
    final p = SomayColor.of(context);
    final isDark = Theme.of(context).brightness == Brightness.dark;
    if (compactRest) {
      return [
        p.accent, // 1. Cobalt (Ăn uống)
        isDark ? const Color(0xFFD5E2F8) : p.ink, // 2. Navy / Ice (Nhà ở)
        isDark ? const Color(0xFF38BDF8) : const Color(0xFF0E7490), // 3. Teal (Di chuyển)
        isDark ? const Color(0xFF64748B) : const Color(0xFF6B7280), // 4. Slate (Còn lại)
      ];
    }
    return [
      p.accent, // 1. Cobalt
      isDark ? const Color(0xFFD5E2F8) : p.ink, // 2. Navy / Ice
      isDark ? const Color(0xFF38BDF8) : const Color(0xFF0E7490), // 3. Teal
      p.positive, // 4. Emerald
      p.amber, // 5. Amber
      p.rose, // 6. Rose
      isDark ? const Color(0xFFA78BFA) : const Color(0xFF6D28D9), // 7. Violet
      isDark ? const Color(0xFF94A3B8) : const Color(0xFF64748B), // 8. Slate
      isDark ? const Color(0xFF2DD4BF) : const Color(0xFF0F766E), // 9. Deep teal
    ];
  }

  List<MapEntry<String, BigInt>> _displayItems() {
    if (widget.expanded || widget.categories.length <= 4) {
      return widget.categories;
    }
    final top = widget.categories.take(3).toList();
    final rest = widget.categories
        .skip(3)
        .fold(BigInt.zero, (sum, entry) => sum + entry.value);
    return [...top, MapEntry('Còn lại', rest)];
  }

  @override
  void didUpdateWidget(CategoryDonutChart oldWidget) {
    super.didUpdateWidget(oldWidget);
    final items = _displayItems();
    if (_selectedKey != null && !items.any((e) => e.key == _selectedKey)) {
      _selectedKey = null;
    }
  }

  @override
  Widget build(BuildContext context) {
    if (widget.categories.isEmpty || widget.totalExpenses <= BigInt.zero) {
      return Text(widget.emptyMessage);
    }

    final palette = SomayColor.of(context);
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final items = _displayItems();
    final compactRest = !widget.expanded && widget.categories.length > 4;
    final sliceColors = _paletteFor(context, compactRest: compactRest);
    final total = widget.totalExpenses.toDouble();
    final selected = _selectedKey == null
        ? null
        : items.where((e) => e.key == _selectedKey).firstOrNull;

    final centerTitle = selected?.key;
    final centerAmount = selected?.value ?? widget.totalExpenses;
    final centerPercent = selected == null
        ? null
        : '${(selected.value.toDouble() / total * 100).toStringAsFixed(1).replaceAll('.', ',')}%';

    Widget buildDonut(double size, double stroke) => SizedBox.square(
      dimension: size,
      child: Stack(
        alignment: Alignment.center,
        children: [
          Positioned.fill(
            child: CustomPaint(
              painter: _DonutPainter(
                ratios: [for (final entry in items) entry.value.toDouble() / total],
                colors: [
                  for (var i = 0; i < items.length; i++)
                    sliceColors[i % sliceColors.length],
                ],
                labelColors: [
                  for (var i = 0; i < items.length; i++)
                    (isDark && i == 1) ? const Color(0xFF0C1830) : Colors.white,
                ],
                selectedIndex: selected == null
                    ? null
                    : items.indexWhere((e) => e.key == selected.key),
                gapColor: palette.surface,
                strokeWidth: stroke,
                textDirection: Directionality.of(context),
              ),
            ),
          ),
          Padding(
            padding: EdgeInsets.all(stroke + 12),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (centerTitle != null) ...[
                  Text(
                    centerTitle,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 10.5,
                      color: palette.muted,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 1),
                ],
                FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Text(
                    money(centerAmount),
                    maxLines: 1,
                    style: numberStyle(
                      context,
                      size: widget.expanded ? 17 : 15,
                      color: palette.ink,
                    ),
                  ),
                ),
                if (centerPercent != null) ...[
                  const SizedBox(height: 1),
                  Text(
                    centerPercent,
                    style: TextStyle(
                      fontSize: 11,
                      color: palette.accent,
                      fontWeight: FontWeight.w700,
                      fontFeatures: const [FontFeature.tabularFigures()],
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );

    Widget buildLegend({
      required bool showAmount,
      required bool twoLine,
    }) => Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        for (var i = 0; i < items.length; i++) ...[
          if (i > 0) SizedBox(height: showAmount ? 4 : 2),
          _DonutLegendRow(
            label: items[i].key,
            amount: items[i].value,
            ratio: items[i].value.toDouble() / total,
            color: sliceColors[i % sliceColors.length],
            selected: items[i].key == _selectedKey,
            showAmount: showAmount,
            twoLine: twoLine,
            onTap: () => setState(() {
              final key = items[i].key;
              _selectedKey = _selectedKey == key ? null : key;
            }),
          ),
        ],
      ],
    );

    return LayoutBuilder(
      builder: (context, bounds) {
        final textScale = MediaQuery.textScalerOf(context).scale(14) / 14;
        final canSideBySide =
            !widget.expanded && bounds.maxWidth >= 300 && textScale <= 1.35;
        if (!canSideBySide) {
          final twoLine = bounds.maxWidth < 330 || textScale > 1.35;
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Center(child: buildDonut(textScale > 1.4 ? 156 : 168, 24)),
              const SizedBox(height: SomayGap.block),
              buildLegend(showAmount: widget.expanded, twoLine: twoLine),
            ],
          );
        }
        final donutSize = bounds.maxWidth >= 420 ? 156.0 : 140.0;
        final stroke = bounds.maxWidth >= 420 ? 28.0 : 25.0;
        return Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            buildDonut(donutSize, stroke),
            const SizedBox(width: SomayGap.block),
            Expanded(child: buildLegend(showAmount: false, twoLine: false)),
          ],
        );
      },
    );
  }
}

class _DonutLegendRow extends StatelessWidget {
  const _DonutLegendRow({
    required this.label,
    required this.amount,
    required this.ratio,
    required this.color,
    required this.selected,
    required this.showAmount,
    required this.twoLine,
    required this.onTap,
  });

  final String label;
  final BigInt amount;
  final double ratio;
  final Color color;
  final bool selected;
  final bool showAmount;
  final bool twoLine;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final percentText =
        '${(ratio * 100).toStringAsFixed(1).replaceAll('.', ',')}%';

    return Semantics(
      button: true,
      selected: selected,
      label: '$label, ${money(amount)}, $percentText',
      child: Material(
        color: selected ? palette.wash : Colors.transparent,
        borderRadius: BorderRadius.circular(SomayRadius.control),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(SomayRadius.control),
          child: Padding(
            padding: EdgeInsets.symmetric(
              horizontal: 6,
              vertical: showAmount ? 7 : 6,
            ),
            child: !showAmount
                ? Row(
                    children: [
                      Container(
                        width: 10,
                        height: 10,
                        decoration: BoxDecoration(
                          color: color,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 13.5,
                            color: palette.ink,
                            fontWeight: selected
                                ? FontWeight.w800
                                : FontWeight.w500,
                          ),
                        ),
                      ),
                      const SizedBox(width: 6),
                      Text(
                        percentText,
                        style: numberStyle(
                          context,
                          size: 13,
                          color: palette.muted,
                        ).copyWith(fontWeight: FontWeight.w600),
                      ),
                    ],
                  )
                : twoLine
                ? Row(
                    crossAxisAlignment: CrossAxisAlignment.center,
                    children: [
                      Container(
                        width: 10,
                        height: 10,
                        decoration: BoxDecoration(
                          color: color,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              label,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 13.5,
                                color: palette.ink,
                                fontWeight: selected
                                    ? FontWeight.w800
                                    : FontWeight.w600,
                              ),
                            ),
                            Text(
                              money(amount),
                              style: numberStyle(
                                context,
                                size: 12.5,
                                color: palette.muted,
                              ).copyWith(fontWeight: FontWeight.w600),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 8),
                      _PercentPill(text: percentText, color: color),
                    ],
                  )
                : Row(
                    children: [
                      Container(
                        width: 10,
                        height: 10,
                        decoration: BoxDecoration(
                          color: color,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: palette.ink,
                            fontWeight: selected
                                ? FontWeight.w800
                                : FontWeight.w600,
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Text(
                        money(amount),
                        style: numberStyle(context, size: 13.5),
                      ),
                      const SizedBox(width: 8),
                      _PercentPill(text: percentText, color: color),
                    ],
                  ),
          ),
        ),
      ),
    );
  }
}

class _PercentPill extends StatelessWidget {
  const _PercentPill({required this.text, required this.color});

  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    return Container(
      constraints: const BoxConstraints(minWidth: 50),
      alignment: Alignment.center,
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 11.5,
          color: palette.ink,
          fontWeight: FontWeight.w700,
          fontFeatures: const [FontFeature.tabularFigures()],
        ),
      ),
    );
  }
}

class _DonutPainter extends CustomPainter {
  const _DonutPainter({
    required this.ratios,
    required this.colors,
    required this.labelColors,
    required this.selectedIndex,
    required this.gapColor,
    required this.strokeWidth,
    required this.textDirection,
  });

  final List<double> ratios;
  final List<Color> colors;
  final List<Color> labelColors;
  final int? selectedIndex;
  final Color gapColor;
  final double strokeWidth;
  final TextDirection textDirection;

  @override
  void paint(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height / 2);
    final radius = math.min(size.width, size.height) / 2 - strokeWidth * 0.56;
    final rect = Rect.fromCircle(center: center, radius: radius);

    canvas.drawCircle(
      center,
      radius,
      Paint()
        ..color = gapColor
        ..style = PaintingStyle.stroke
        ..strokeWidth = strokeWidth,
    );

    var startAngle = -math.pi / 2;
    final singleSlice = ratios.length == 1;
    final gapAngle = singleSlice ? 0.0 : 0.032;

    for (var i = 0; i < ratios.length; i++) {
      final rawSweep = ratios[i] * math.pi * 2;
      if (rawSweep <= 0) continue;
      final sweep = math.max(0.02, rawSweep - gapAngle);
      final isSelected = selectedIndex == i;
      final isDimmed = selectedIndex != null && !isSelected;

      final paint = Paint()
        ..color = isDimmed ? colors[i].withValues(alpha: 0.35) : colors[i]
        ..style = PaintingStyle.stroke
        ..strokeWidth = isSelected ? strokeWidth + 4 : strokeWidth
        ..strokeCap = StrokeCap.butt;

      final arcStart = startAngle + gapAngle / 2;
      final arcSweep = singleSlice ? math.pi * 2 : sweep;
      canvas.drawArc(rect, arcStart, arcSweep, false, paint);

      if (ratios[i] >= 0.10 && strokeWidth >= 20) {
        final pct = '${(ratios[i] * 100).round()}%';
        final midAngle = arcStart + arcSweep / 2;
        final labelPos = Offset(
          center.dx + radius * math.cos(midAngle),
          center.dy + radius * math.sin(midAngle),
        );
        final tp = TextPainter(
          text: TextSpan(
            text: pct,
            style: TextStyle(
              fontSize: strokeWidth >= 26 ? 10.5 : 9.5,
              fontWeight: FontWeight.w800,
              color: labelColors[i].withValues(alpha: isDimmed ? 0.65 : 1.0),
              fontFeatures: const [FontFeature.tabularFigures()],
            ),
          ),
          textDirection: textDirection,
        )..layout();
        tp.paint(canvas, labelPos - Offset(tp.width / 2, tp.height / 2));
      }

      startAngle += rawSweep;
    }
  }

  @override
  bool shouldRepaint(_DonutPainter oldDelegate) =>
      oldDelegate.selectedIndex != selectedIndex ||
      oldDelegate.gapColor != gapColor ||
      oldDelegate.strokeWidth != strokeWidth ||
      oldDelegate.ratios.length != ratios.length ||
      Iterable<int>.generate(
        ratios.length,
      ).any((i) => oldDelegate.ratios[i] != ratios[i]);
}
