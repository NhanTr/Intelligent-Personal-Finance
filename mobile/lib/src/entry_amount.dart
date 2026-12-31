import 'package:flutter/material.dart';

import 'design.dart';
import 'finance.dart';

/// Số tiền của một giao dịch: có dấu, có màu, chữ số thẳng cột.
class EntryAmount extends StatelessWidget {
  const EntryAmount(this.entry, {this.size = 16, super.key});

  final Entry entry;
  final double size;

  @override
  Widget build(BuildContext context) {
    final palette = SomayColor.of(context);
    final (sign, color) = switch (entry.kind) {
      EntryKind.income => ('+', palette.positive),
      EntryKind.expense => ('−', palette.rose),
      EntryKind.transfer => ('', palette.muted),
    };
    return Text(
      '$sign${money(entry.amount)}',
      textAlign: TextAlign.end,
      style: numberStyle(context, color: color, size: size),
    );
  }
}
