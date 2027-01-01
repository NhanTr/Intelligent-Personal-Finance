import 'dart:math' as math;

import 'app_repository.dart';
import 'finance.dart';

typedef Json = Map<String, dynamic>;

class DriverReport {
  DriverReport(this.data, List<Entry> entries, Map<String, String> categories) {
    final byId = {for (final entry in entries) entry.id: entry};
    for (final row in (data['drivers'] as List).cast<Json>()) {
      final name = row['category'] as String;
      final items = <({Entry entry, bool current, String? service})>[];
      for (final group in (row['evidence'] as List).cast<Json>()) {
        for (final now in [true, false]) {
          for (final id in group[now ? 'current_ids' : 'previous_ids']) {
            final entry = byId[id];
            if (entry == null ||
                entry.kind != EntryKind.expense ||
                (entry.categoryCode ?? entry.category) != name ||
                !(now ? current : previous).contains(entry.day)) {
              throw const RequestFailure(
                'Sổ thu chi đã thay đổi. Hãy tải lại.',
              );
            }
            items.add((
              entry: entry,
              current: now,
              service: group['service'] as String?,
            ));
          }
        }
      }
      items.sort(
        (a, b) => (b.entry.timestamp ?? apiDay(b.entry.day)).compareTo(
          a.entry.timestamp ?? apiDay(a.entry.day),
        ),
      );
      drivers.add(Driver(categories[name] ?? name, row, items));
    }
  }
  final Json data;
  final drivers = <Driver>[];
  bool get ready => data['comparison_ready'] as bool;
  Json get summary => data['summary'] as Json;
  int get delta => summary['delta_vnd'] as int;
  Period _period(String key) => Period(
    parseDay(data[key]['start_date'])!,
    parseDay(data[key]['end_date'])!,
  );
  Period get previous => _period('previous_period');
  Period get current => _period('current_period');
  DateTime get asOf => parseDay(data['as_of_date'])!;
  List<int> cumulative(String key) {
    var total = 0;
    return [
      for (final n in (data['daily_totals'][key] as List).cast<int>())
        total += n,
    ];
  }
}

class Driver {
  Driver(this.name, this.data, this.items);
  final String name;
  final Json data;
  final List<({Entry entry, bool current, String? service})> items;
  int get delta => data['delta_vnd'];
  List<String> get services =>
      items.map((e) => e.service).whereType<String>().toSet().toList()..sort();
}

Future<DriverReport> loadDrivers(
  AppRepository repo,
  List<Entry> entries,
  DateTime? through,
) async {
  if (repo is ApiRepository) {
    for (var attempt = 0; attempt < 2; attempt++) {
      final data = await repo.spendingDrivers(through);
      if (repo.revisionOf(entries) == data['revision']) {
        return DriverReport(data, entries, repo.categories);
      }
      if (attempt == 0) entries = await repo.entries();
    }
    throw const RequestFailure('Sổ thu chi đang thay đổi.');
  }
  return offlineDrivers(entries, through);
}

// Local fixtures have no backend. Use only full observed months for the baseline.
DriverReport offlineDrivers(List<Entry> entries, DateTime? through) {
  final latest = entries
      .map((e) => e.day)
      .reduce((a, b) => a.isAfter(b) ? a : b);
  final first = entries
      .map((e) => e.day)
      .reduce((a, b) => a.isBefore(b) ? a : b);
  final day = through != null && through.isBefore(latest) ? through : latest;
  final current = DateTime.utc(day.year, day.month);
  final previous = DateTime.utc(day.year, day.month - 1);
  final days = math.min(day.day, current.subtract(const Duration(days: 1)).day);
  final history = <DateTime>[];
  for (var i = 1; i <= 12 && history.length < 6; i++) {
    final month = DateTime.utc(day.year, day.month - i);
    if (month.isBefore(first)) break;
    if (DateTime.utc(month.year, month.month + 1, 0).day >= days) {
      history.add(month);
    }
  }
  final groups = <DateTime, List<Entry>>{};
  for (final e in entries) {
    if (e.kind != EntryKind.expense || e.day.day > days || e.day.isAfter(day)) {
      continue;
    }
    (groups[DateTime.utc(e.day.year, e.day.month)] ??= []).add(e);
  }
  List<Entry> rows(DateTime month, String? name) => (groups[month] ?? <Entry>[])
      .where((e) => name == null || (e.categoryCode ?? e.category) == name)
      .toList();
  Json period(DateTime month) => {
    'start_date': apiDay(month),
    'end_date': apiDay(DateTime.utc(month.year, month.month, days)),
  };
  List<int> daily(DateTime month) {
    final result = List.filled(days, 0);
    for (final e in rows(month, null)) {
      result[e.day.day - 1] += e.amount;
    }
    return result;
  }

  Json change(String? name) {
    final before = rows(previous, name), after = rows(current, name);
    final a = sumAmounts(before), b = sumAmounts(after);
    final n = before.length, m = after.length;
    final frequency = n * m == 0
        ? null
        : _nearest((m - n) * (a * m + b * n), 2 * n * m);
    final evidence = <String?, Json>{};
    if (name != null) {
      for (final e in [...before, ...after]) {
        final service = _service(e);
        final group = evidence.putIfAbsent(
          service,
          () => {
            'service': service,
            'previous_ids': <String>[],
            'current_ids': <String>[],
          },
        );
        group[e.day.isBefore(current) ? 'previous_ids' : 'current_ids'].add(
          e.id,
        );
      }
    }
    return {
      'category': name,
      'previous_vnd': a,
      'current_vnd': b,
      'delta_vnd': b - a,
      'change_percent': a == 0 ? null : (b - a) * 100 / a,
      'previous_count': n,
      'current_count': m,
      'previous_average_vnd': n == 0 ? null : _nearest(a, n),
      'current_average_vnd': m == 0 ? null : _nearest(b, m),
      'frequency_vnd': frequency,
      'average_effect_vnd': frequency == null ? null : b - a - frequency,
      'pending_count': [...before, ...after].where((e) => e.needsReview).length,
      'anomaly': _signal(a, b, [
        for (final month in history) sumAmounts(rows(month, name)),
      ]),
      'evidence': evidence.values.toList(),
    };
  }

  final names = {
    for (final e in [...rows(previous, null), ...rows(current, null)])
      e.categoryCode ?? e.category,
  };
  final drivers = names.map(change).toList()
    ..sort((a, b) {
      final cmp = (b['delta_vnd'] as int).compareTo(a['delta_vnd']);
      return cmp != 0
          ? cmp
          : (a['category'] as String).compareTo(b['category']);
    });
  return DriverReport(
    {
      'as_of_date': apiDay(day),
      'current_period': period(current),
      'previous_period': period(previous),
      'comparison_ready': !previous.isBefore(first),
      'summary': change(null),
      'drivers': drivers,
      'daily_totals': {'current': daily(current), 'previous': daily(previous)},
    },
    entries,
    const {},
  );
}

int sumAmounts(Iterable<Entry> entries) =>
    entries.fold<int>(0, (v, e) => v + e.amount);

int _nearest(int value, int denominator) {
  final n = value.abs() ~/ denominator;
  final twice = (value.abs() % denominator) * 2;
  return value.sign *
      (n + ((twice > denominator || twice == denominator && n.isOdd) ? 1 : 0));
}

Json _signal(int before, int after, List<int> history) {
  double median(List<double> numbers) {
    numbers.sort();
    return (numbers[2] + numbers[3]) / 2;
  }

  double? z;
  if (history.length == 6) {
    final center = median(history.map((e) => e.toDouble()).toList());
    final mad = median(history.map((e) => (e - center).abs()).toList());
    if (mad > 0) z = .67449 * (after - center) / mad;
  }
  return {
    'history_count': history.length,
    'z_score': z,
    'level': z == null
        ? 'insufficient'
        : after <= before || z < 2
        ? 'normal'
        : z >= 3.5
        ? 'unusual'
        : 'elevated',
  };
}

String? _service(Entry entry) {
  if (entry.needsReview ||
      (entry.categoryCode ?? entry.category) != 'food' &&
          entry.category != 'Ăn uống') {
    return null;
  }
  const labels = {
    'grabfood': 'GrabFood',
    'shopeefood': 'ShopeeFood',
    'befood': 'beFood',
  };
  final matches = <String>{};
  for (final text in [entry.note, entry.providerContent ?? '']) {
    final normal = text.toLowerCase().replaceAll(RegExp('[^a-z0-9]+'), ' ');
    for (final match in RegExp(
      r'\b(?:grab|shopee|be) ?food\b',
    ).allMatches(normal)) {
      matches.add(match[0]!.replaceAll(' ', ''));
    }
  }
  return matches.length == 1 ? labels[matches.single] : null;
}
