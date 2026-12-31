import 'package:flutter/material.dart';

import 'design.dart';
import 'finance.dart';

const _vietnam = Duration(hours: 7);

/// A timestamp for the current minute in Vietnam.
String currentTimestamp() {
  final now = DateTime.now().toUtc().add(_vietnam);
  return timestampFromPicker('', day: now, hour: now.hour, minute: now.minute);
}

DateTime? _typedDay(String text) {
  final match = RegExp(
    r'^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$',
  ).firstMatch(text.trim());
  return match == null
      ? null
      : parseDay(
          '${match[3]}-${match[2]!.padLeft(2, '0')}-${match[1]!.padLeft(2, '0')}',
        );
}

TimeOfDay? _typedTime(String text) {
  final match = RegExp(r'^(\d{1,2})[:hg](\d{2})$').firstMatch(text.trim());
  if (match == null) return null;
  final hour = int.parse(match[1]!), minute = int.parse(match[2]!);
  return hour < 24 && minute < 60
      ? TimeOfDay(hour: hour, minute: minute)
      : null;
}

/// Date and time in Vietnam, typed as 31/12/2026 and 21:05 or picked with the icons.
/// [timestamp] keeps the full stored value: it only changes when the minute changes.
class MomentField extends StatefulWidget {
  const MomentField({
    required this.timestamp,
    this.readOnly = false,
    this.lastDay,
    super.key,
  });

  final TextEditingController timestamp;
  final bool readOnly;
  final DateTime? lastDay;

  @override
  State<MomentField> createState() => _MomentFieldState();
}

class _MomentFieldState extends State<MomentField> {
  late final DateTime? _start = parseTransactionTimestamp(
    widget.timestamp.text.trim(),
  )?.toUtc().add(_vietnam);
  late final _day = TextEditingController(
    text: _start == null ? '' : dateLabel(_start),
  );
  late final _time = TextEditingController(
    text: _start == null
        ? ''
        : _timeText(TimeOfDay(hour: _start.hour, minute: _start.minute)),
  );

  static String _timeText(TimeOfDay time) =>
      '${time.hour.toString().padLeft(2, '0')}:${time.minute.toString().padLeft(2, '0')}';

  @override
  void dispose() {
    _day.dispose();
    _time.dispose();
    super.dispose();
  }

  void _update() {
    final day = _typedDay(_day.text), time = _typedTime(_time.text);
    if (day == null || time == null) return;
    widget.timestamp.text = timestampFromPicker(
      widget.timestamp.text,
      day: day,
      hour: time.hour,
      minute: time.minute,
    );
  }

  Future<void> _pickDay() async {
    final last = widget.lastDay ?? DateTime(9999, 12, 31);
    final typed = _typedDay(_day.text) ?? DateTime.now().toUtc().add(_vietnam);
    final day = await showDatePicker(
      context: context,
      initialDate: typed.isAfter(last) ? last : typed,
      firstDate: DateTime(1),
      lastDate: last,
    );
    if (day == null || !mounted) return;
    _day.text = dateLabel(day);
    _update();
  }

  Future<void> _pickTime() async {
    final time = await showTimePicker(
      context: context,
      helpText: 'Chọn giờ (Việt Nam)',
      initialTime: _typedTime(_time.text) ?? TimeOfDay.now(),
    );
    if (time == null || !mounted) return;
    _time.text = _timeText(time);
    _update();
  }

  @override
  Widget build(BuildContext context) {
    final day = TextFormField(
      controller: _day,
      readOnly: widget.readOnly,
      keyboardType: TextInputType.datetime,
      onChanged: (_) => _update(),
      decoration: InputDecoration(
        labelText: 'Ngày',
        hintText: '31/12/2026',
        errorMaxLines: 2,
        suffixIcon: IconButton(
          tooltip: 'Chọn ngày',
          onPressed: widget.readOnly ? null : _pickDay,
          icon: const Icon(Icons.calendar_today_outlined, size: 20),
        ),
      ),
      validator: (value) {
        final typed = _typedDay(value ?? '');
        if (typed == null) return 'Nhập ngày dạng 31/12/2026.';
        return widget.lastDay != null && typed.isAfter(utcDay(widget.lastDay!))
            ? 'Chưa đến ngày này.'
            : null;
      },
    );
    final time = TextFormField(
      controller: _time,
      readOnly: widget.readOnly,
      keyboardType: TextInputType.datetime,
      onChanged: (_) => _update(),
      decoration: InputDecoration(
        labelText: 'Giờ',
        hintText: '21:05',
        errorMaxLines: 2,
        suffixIcon: IconButton(
          tooltip: 'Chọn giờ',
          onPressed: widget.readOnly ? null : _pickTime,
          icon: const Icon(Icons.schedule, size: 20),
        ),
      ),
      validator: (value) =>
          _typedTime(value ?? '') == null ? 'Nhập giờ dạng 21:05.' : null,
    );
    if (MediaQuery.textScalerOf(context).scale(14) > 14 * 1.4) {
      return Column(
        children: [
          day,
          const SizedBox(height: SomayGap.field),
          time,
        ],
      );
    }
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(flex: 4, child: day),
        const SizedBox(width: SomayGap.control),
        Expanded(flex: 3, child: time),
      ],
    );
  }
}
