import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'design.dart';
import 'finance.dart';

class ChartSeries {
  const ChartSeries(this.label, this.color);

  final String label;
  final Color color;
}

class ChartGroup {
  const ChartGroup(this.label, this.period, this.values);

  final String label;
  final Period period;
  final List<BigInt> values;
}

/// Computes a clean axis tick step and tick count covering [max].
(BigInt, int) computeAxisScale(BigInt max) {
  final four = BigInt.from(4);
  final target = (max + four - BigInt.one) ~/ four;
  final magnitude = BigInt.from(10).pow(target.toString().length - 1);
  final step = [1, 2, 5, 10]
      .map((factor) => magnitude * BigInt.from(factor))
      .firstWhere((candidate) => candidate >= target);
  return (step, ((max + step - BigInt.one) ~/ step).toInt());
}

/// Formats VND axis tick values using Vietnamese units (nghìn, triệu, tỷ).
String formatAxisAmount(BigInt value) {
  const units = [(1000000000, 'tỷ'), (1000000, 'triệu'), (1000, 'nghìn')];
  for (final (unit, suffix) in units) {
    final divisor = BigInt.from(unit);
    if (value >= divisor) {
      final whole = digitsVnd(value ~/ divisor);
      final decimal = value.remainder(divisor) * BigInt.from(10) ~/ divisor;
      return decimal == BigInt.zero
          ? '$whole $suffix'
          : '$whole,$decimal $suffix';
    }
  }
  return value.toString();
}

/// Draws a soft dashed horizontal guide line across [width] at height [y].
void drawDashedHorizontalLine(
  Canvas canvas,
  double y,
  double width,
  Paint paint, {
  double dashWidth = 4,
  double dashGap = 4,
}) {
  var x = 0.0;
  while (x < width) {
    final end = math.min(x + dashWidth, width);
    canvas.drawLine(Offset(x, y), Offset(end, y), paint);
    x += dashWidth + dashGap;
  }
}

class ChartLegendPill extends StatelessWidget {
  const ChartLegendPill({
    required this.label,
    required this.color,
    this.dashed = false,
    super.key,
  });

  final String label;
  final Color color;
  final bool dashed;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: color.withValues(alpha: 0.22)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (dashed)
            SizedBox(
              width: 12,
              height: 2,
              child: CustomPaint(painter: _DashSwatch(color)),
            )
          else
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(color: color, shape: BoxShape.circle),
            ),
          const SizedBox(width: 6),
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 12,
                color: palette.ink,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _DashSwatch extends CustomPainter {
  const _DashSwatch(this.color);

  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = color
      ..strokeWidth = 2
      ..strokeCap = StrokeCap.round;
    drawDashedHorizontalLine(
      canvas,
      size.height / 2,
      size.width,
      paint,
      dashWidth: 4,
      dashGap: 3,
    );
  }

  @override
  bool shouldRepaint(_DashSwatch oldDelegate) => oldDelegate.color != color;
}

class ColumnChart extends StatelessWidget {
  const ColumnChart({
    super.key,
    required this.groups,
    required this.series,
    required this.emptyMessage,
  });

  final List<ChartGroup> groups;
  final List<ChartSeries> series;
  final String emptyMessage;

  static const _height = 172.0;

  @override
  Widget build(BuildContext context) {
    final maximum = groups
        .expand((group) => group.values)
        .fold(BigInt.zero, (max, value) => value > max ? value : max);
    if (maximum == BigInt.zero) return Text(emptyMessage);

    final (step, tickCount) = scale(maximum);
    final ceiling = (step * BigInt.from(tickCount)).toDouble();
    final labels = [
      for (var tick = 0; tick <= tickCount; tick++)
        tickLabel(step * BigInt.from(tick)),
    ];
    final palette = SomayColor.of(context);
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
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Wrap(
          spacing: 8,
          runSpacing: 6,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            for (final item in series)
              ChartLegendPill(label: item.label, color: item.color),
            Text('VND', style: axisStyle),
          ],
        ),
        const SizedBox(height: 14),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ExcludeSemantics(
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
            Expanded(
              child: Column(
                children: [
                  SizedBox(
                    height: _height,
                    child: CustomPaint(
                      painter: _Grid(tickCount, palette.line),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          for (final group in groups)
                            Expanded(
                              child: _Bars(
                                group: group,
                                series: series,
                                ceiling: ceiling,
                                height: _height,
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      for (final group in groups)
                        Expanded(
                          child: Text(
                            group.label,
                            textAlign: TextAlign.center,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: axisStyle.copyWith(
                              color: palette.ink,
                              fontWeight: FontWeight.w600,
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
  static (BigInt, int) scale(BigInt max) => computeAxisScale(max);

  static String tickLabel(BigInt value) => formatAxisAmount(value);
}

class _Bars extends StatelessWidget {
  const _Bars({
    required this.group,
    required this.series,
    required this.ceiling,
    required this.height,
  });

  final ChartGroup group;
  final List<ChartSeries> series;
  final double ceiling;
  final double height;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, bounds) {
      const gap = 8.0;
      final width = math
          .min(28.0, (bounds.maxWidth - gap * series.length) / series.length)
          .clamp(0.0, 28.0)
          .toDouble();
      return Row(
        mainAxisAlignment: MainAxisAlignment.center,
        crossAxisAlignment: CrossAxisAlignment.end,
        spacing: gap,
        children: [
          for (var index = 0; index < series.length; index++)
            _Bar(
              label:
                  '${group.label} · ${group.period.label}\n'
                  '${series[index].label} ${money(group.values[index])}',
              color: series[index].color,
              width: width,
              height: group.values[index].toDouble() / ceiling * height,
            ),
        ],
      );
    },
  );
}

class _Bar extends StatelessWidget {
  const _Bar({
    required this.label,
    required this.color,
    required this.width,
    required this.height,
  });

  final String label;
  final Color color;
  final double width;
  final double height;

  @override
  Widget build(BuildContext context) => Semantics(
    label: label,
    child: Tooltip(
      message: label,
      excludeFromSemantics: true,
      triggerMode: TooltipTriggerMode.tap,
      child: SizedBox(
        width: width,
        height: math.max(12.0, height),
        child: Align(
          alignment: Alignment.bottomCenter,
          child: Container(
            height: height,
            decoration: BoxDecoration(
              color: color,
              borderRadius: const BorderRadius.vertical(
                top: Radius.circular(8),
                bottom: Radius.circular(3),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

class _Grid extends CustomPainter {
  const _Grid(this.ticks, this.color);

  final int ticks;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final dashed = Paint()
      ..color = color
      ..strokeWidth = 1;
    final baseline = Paint()
      ..color = color
      ..strokeWidth = 1.2;
    for (var tick = 0; tick <= ticks; tick++) {
      final y = size.height * tick / ticks;
      if (tick == ticks) {
        canvas.drawLine(Offset(0, y), Offset(size.width, y), baseline);
      } else {
        drawDashedHorizontalLine(canvas, y, size.width, dashed);
      }
    }
  }

  @override
  bool shouldRepaint(_Grid oldDelegate) =>
      ticks != oldDelegate.ticks || color != oldDelegate.color;
}
