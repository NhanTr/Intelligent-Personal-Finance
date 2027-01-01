import 'package:flutter/gestures.dart'
    show PointerScrollEvent, PointerDeviceKind;
import 'package:flutter/rendering.dart' show ScrollDirection;
import 'package:flutter/scheduler.dart' show Ticker;
import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';

final reducedGlass = ValueNotifier<bool>(false);
Future<void> setReducedGlass(bool value) async {
  reducedGlass.value = value;
  try {
    await SharedPreferencesAsync().setBool('somay.reducedGlass', value);
  } catch (_) {}
}

bool _allowsMotion(BuildContext context) =>
    !MediaQuery.disableAnimationsOf(context) &&
    !MediaQuery.highContrastOf(context);

Duration glassMotion(BuildContext context) =>
    !reducedGlass.value && _allowsMotion(context)
    ? const Duration(milliseconds: 210)
    : Duration.zero;

/// Let Flutter resolve nested scrolling, axis modifiers and scroll boundaries.
/// Only ease discrete mouse wheel input on desktop.
class SmoothScrollView extends StatefulWidget {
  const SmoothScrollView({required this.child, this.padding, super.key});

  final Widget child;
  final EdgeInsetsGeometry? padding;

  @override
  State<SmoothScrollView> createState() => _SmoothScrollViewState();
}

class _SmoothScrollViewState extends State<SmoothScrollView> {
  final _controller = _WheelController();

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final inherit = PrimaryScrollController.shouldInherit(
      context,
      Axis.vertical,
    );
    final view = SingleChildScrollView(
      controller: inherit ? null : _controller,
      padding: widget.padding,
      child: widget.child,
    );
    if (inherit) return view;
    final animations = _allowsMotion(context);
    return Listener(
      onPointerSignal: (event) {
        // Runs before Flutter resolves the signal to the winning scrollable.
        _controller.easeWheel =
            animations &&
            !reducedGlass.value &&
            event is PointerScrollEvent &&
            event.kind == PointerDeviceKind.mouse &&
            event.scrollDelta.dy.abs() >= 24;
      },
      child: view,
    );
  }
}

class _WheelController extends ScrollController {
  bool easeWheel = false;

  @override
  ScrollPosition createScrollPosition(
    ScrollPhysics physics,
    ScrollContext context,
    ScrollPosition? oldPosition,
  ) => _WheelPosition(
    this,
    physics: physics,
    context: context,
    oldPosition: oldPosition,
  );
}

class _WheelPosition extends ScrollPositionWithSingleContext {
  _WheelPosition(
    this.controller, {
    required super.physics,
    required super.context,
    super.oldPosition,
  });

  final _WheelController controller;

  @override
  void pointerScroll(double delta) {
    if (!controller.easeWheel || delta == 0 || outOfRange) {
      super.pointerScroll(delta);
      return;
    }
    updateUserScrollDirection(
      delta > 0 ? ScrollDirection.reverse : ScrollDirection.forward,
    );
    final current = activity;
    if (current is _WheelActivity) {
      current.add(delta);
    } else {
      beginActivity(_WheelActivity(this, delta));
    }
  }
}

/// Reuse one ticker so rapid input cannot keep restarting the first frame.
class _WheelActivity extends ScrollActivity {
  _WheelActivity(_WheelPosition position, double delta) : super(position) {
    _target = position.pixels;
    add(delta);
    _ticker = position.context.vsync.createTicker(_tick)..start();
  }

  static const _duration = Duration(milliseconds: 130);
  late final Ticker _ticker;
  late double _from, _target;
  Duration _last = Duration.zero, _start = Duration.zero;

  _WheelPosition get _position => delegate as _WheelPosition;

  void add(double delta) {
    _from = _position.pixels;
    final base = (_target - _from).sign == delta.sign ? _target : _from;
    _target = (base + delta).clamp(
      _position.minScrollExtent,
      _position.maxScrollExtent,
    );
    _start = _last;
  }

  void _tick(Duration elapsed) {
    _last = elapsed;
    final progress =
        ((elapsed - _start).inMicroseconds / _duration.inMicroseconds).clamp(
          0.0,
          1.0,
        );
    final next =
        _from + (_target - _from) * Curves.easeOutCubic.transform(progress);
    final overflow = delegate.setPixels(next);
    if (progress == 1 || overflow != 0) delegate.goBallistic(0);
  }

  @override
  bool get isScrolling => true;

  @override
  bool get shouldIgnorePointer => false;

  @override
  double get velocity => 0;

  @override
  void dispose() {
    _ticker.dispose();
    super.dispose();
  }
}
