import 'package:flutter/material.dart';

/// Icons a person can pick for their own category; the keys are stored by the API.
const categoryIcons = <String, IconData>{
  'category': Icons.category_outlined,
  'coffee': Icons.local_cafe_outlined,
  'food': Icons.restaurant_outlined,
  'shopping': Icons.shopping_bag_outlined,
  'transport': Icons.directions_car_outlined,
  'home': Icons.home_outlined,
  'utilities': Icons.bolt_outlined,
  'entertainment': Icons.movie_outlined,
  'health': Icons.favorite_border,
  'school': Icons.school_outlined,
  'gift': Icons.card_giftcard,
  'work': Icons.work_outline,
  'money': Icons.payments_outlined,
  'pets': Icons.pets_outlined,
  'travel': Icons.flight_outlined,
};

/// The built-in groups. "other" has no icon of its own on purpose.
const _groupIcons = <String, IconData>{
  'food': Icons.restaurant_outlined,
  'transport': Icons.directions_car_outlined,
  'housing': Icons.home_outlined,
  'utilities': Icons.bolt_outlined,
  'shopping': Icons.shopping_bag_outlined,
  'entertainment': Icons.movie_outlined,
  'health': Icons.favorite_border,
  'education': Icons.school_outlined,
  'salary': Icons.payments_outlined,
  'bonus': Icons.card_giftcard,
  'transfer': Icons.swap_horiz,
};

/// Words in a category name that say which icon fits. The longest match wins,
/// so "nhà thuốc" is health although "nhà" alone is home.
const _nameWords = <String, List<String>>{
  'coffee': ['ca phe', 'cafe', 'coffee', 'tra sua', 'tra da', 'do uong'],
  'food': [
    'an uong', 'an sang', 'an trua', 'an toi', 'an vat', 'tien an', 'do an', //
    'com', 'pho', 'bun', 'banh', 'nha hang', 'quan an', 'di cho', 'thuc pham',
    'trai cay', 'hoa qua',
  ],
  'shopping': [
    'mua sam', 'mua do', 'quan ao', 'giay dep', 'my pham', 'sieu thi', //
    'shopee', 'lazada', 'tiki',
  ],
  'transport': [
    'di chuyen', 'di lai', 'xe', 'xang', 'grab', 'taxi', 'gui xe', 'o to', //
  ],
  'home': ['nha', 'nha o', 'phong tro', 'noi that', 'do gia dung'],
  'utilities': [
    'dien', 'nuoc', 'dien nuoc', 'internet', 'wifi', 'dien thoai', 'gas', //
    'hoa don',
  ],
  'entertainment': [
    'giai tri', 'phim', 'game', 'tro choi', 'am nhac', 'ca nhac', 'karaoke', //
    'netflix', 'spotify',
  ],
  'health': [
    'suc khoe', 'thuoc', 'nha thuoc', 'benh vien', 'kham benh', 'nha khoa', //
    'bao hiem y te', 'the thao', 'gym',
  ],
  'school': ['hoc', 'hoc phi', 'hoc tap', 'giao duc', 'sach', 'khoa hoc'],
  'gift': [
    'qua tang',
    'tang qua',
    'sinh nhat',
    'dam cuoi',
    'li xi',
    'tu thien',
  ],
  'work': ['cong viec', 'lam them', 'freelance', 'du an', 'kinh doanh'],
  'money': [
    'luong', 'tien luong', 'thuong', 'no', 'tra no', 'thu no', 'vay', //
    'cho vay', 'tien lai', 'tiet kiem', 'dau tu', 'hoan tien', 'chung khoan',
  ],
  'pets': ['thu cung', 'cho meo', 'meo', 'pet'],
  'travel': ['du lich', 'khach san', 'may bay', 've may bay', 'nghi mat'],
};

const _accents = {
  'a': 'àáảãạăằắẳẵặâầấẩẫậ', 'e': 'èéẻẽẹêềếểễệ', 'i': 'ìíỉĩị', //
  'o': 'òóỏõọôồốổỗộơờớởỡợ', 'u': 'ùúủũụưừứửữự', 'y': 'ỳýỷỹỵ', 'd': 'đ',
};
final _plain = {
  for (final entry in _accents.entries)
    for (final letter in entry.value.split('')) letter: entry.key,
};

/// The icon key that fits a category name, or null when no word says.
String? iconKeyForName(String name) {
  final letters = name
      .toLowerCase()
      .split('')
      .map((c) => _plain[c] ?? c)
      .join();
  final text = ' ${letters.replaceAll(RegExp('[^a-z0-9]+'), ' ').trim()} ';
  String? best;
  var length = 0;
  for (final entry in _nameWords.entries) {
    for (final words in entry.value) {
      if (words.length > length && text.contains(' $words ')) {
        best = entry.key;
        length = words.length;
      }
    }
  }
  return best;
}

/// A picked icon wins, then the name, then the group; otherwise the default.
IconData categoryIcon({String? group, String? icon, String? name}) {
  final chosen = icon == null || icon == 'category'
      ? null
      : categoryIcons[icon];
  final named = name == null ? null : categoryIcons[iconKeyForName(name)];
  return chosen ?? named ?? _groupIcons[group] ?? Icons.category_outlined;
}
