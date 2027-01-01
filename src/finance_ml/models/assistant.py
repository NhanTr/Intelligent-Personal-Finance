"""Understand one short Vietnamese sentence about the owner's money (F6).

Two parts that can be checked separately:
- a small text model decides WHAT is asked (12 kinds) and abstains when it is not sure;
- fixed rules read the amount, the day and the period.

No sentence leaves the computer. What the owner teaches is used only for their own account, and a
retrained model is used only when it does not do worse than before on shared sentences it never saw.
"""

from __future__ import annotations

import calendar
import csv
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re
import unicodedata

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[3]
SENTENCES = ROOT / "data/assistant/cau-mau.csv"
DEFAULT_POINTER = ROOT / "artifacts/assistant/active.json"
MEANINGS = ("expense", "income", "spent", "left", "balance", "forecast", "bills", "unusual", "largest",
            "savings", "afford", "other")
OUTSIDE = "other"
# One taught sentence must outweigh the shared sentences that only look similar.
OWN_WEIGHT = 6.0
MAX_OWN = 200
IDEA_WEIGHT = 0.4

UNITS = {"k": 1_000, "nghin": 1_000, "ngan": 1_000, "ngin": 1_000, "tram": 100_000, "lit": 100_000,
         "tr": 1_000_000, "trieu": 1_000_000, "cu": 1_000_000, "ty": 1_000_000_000, "ti": 1_000_000_000}
DIGITS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4, "nam": 5, "lam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9}
_WORD = "|".join(DIGITS)
_NUMBER = r"\d{1,3}(?:[.,]\d{3})+(?!\d)|\d+(?:[.,]\d{1,2})?"
AMOUNT = re.compile(
    rf"(?<![\w/.,])(?P<number>{_NUMBER})\s?(?P<unit>tram(?:\s?(?:k|nghin|ngan))?|trieu|nghin|ngan|ngin|tr|k|cu|ty|ti|lit)"
    rf"(?:(?P<half>\s?ruoi)|\s?(?P<tail>\d{{1,3}})(?!\d|[/.,]\d)(?:\s?(?:k|nghin|ngan)\b)?)?(?![a-z0-9])"
    rf"|(?<![\w/.,])(?P<plain>\d{{1,3}}(?:[.,]\d{{3}})+|\d{{4,12}})\s?(?:vnd|dong|d)?(?![\w/])"
    rf"|\b(?P<words>(?:(?:{_WORD}|muoi|chuc|tram|le|linh)\s+){{1,6}}?)(?P<wunit>nghin|ngan|trieu|cu|ty)\b(?P<whalf>\s?ruoi)?"
    rf"|\b(?P<hundreds>{_WORD})\s+tram\b(?P<hhalf>\s?ruoi)?"
    rf"|\bnua\s+(?P<halfunit>trieu|ty)\b")
# "het 40": a short number without a unit means thousands, but only where a price is expected.
SHORT = re.compile(r"(?:(?<=\bhet )|(?<=\bmat )|(?<=\bgia )|(?<=\bton ))(?P<a>\d{1,3})(?![\w/.,])|(?<![\w/.,])(?<!thang )(?<!ngay )(?<!so )(?<!tuan )(?<!lan )(?P<b>\d{2,3})$")
WEEKDAYS = {"hai": 0, "ba": 1, "tu": 2, "nam": 3, "sau": 4, "bay": 5, **{str(i): i - 2 for i in range(2, 8)}}
DATE = re.compile(r"(?:\bngay\s+)?(?<![\d/])(?P<d>\d{1,2})\s?/\s?(?P<m>\d{1,2})(?:\s?/\s?(?P<y>\d{4}|\d{2}))?(?![\d/])(?!\s?(?:trieu|tr)\b)"
                  r"|\b(?:ngay|mung|mong|hom)\s+(?P<d2>\d{1,2})\b(?!\s?(?:k|tr|trieu|nghin|ngan)\b)(?:\s+thang\s+(?P<m2>\d{1,2})\b)?")
NEAR_DAY = re.compile(r"\b(?:(?P<today>hom nay|hnay|bua nay|(?:sang|trua|chieu|toi|dem) nay|vua nay|(?<!thang )(?<!tuan )(?<!nam )(?<!dao )nay)"
                      r"|(?P<yesterday>hom qua|hqua|(?:sang|trua|chieu|toi|dem) (?:hom )?qua)|(?P<before>hom kia)|(?P<tomorrow>ngay mai|mai))\b")
WEEKDAY = re.compile(r"\b(?:sang |trua |chieu |toi )?(?:(?:thu|t)\s?(?P<w>hai|ba|tu|nam|sau|bay|[2-7])|(?P<sunday>chu nhat|cn))\b(?P<last>\s+tuan (?:truoc|roi))?")
DAY_PARTS = (("sáng", 8), ("trưa", 12), ("chiều", 16), ("tối", 20), ("đêm", 21), ("khuya", 22))
FILLER_START = re.compile(r"^(?:(?:ghi|lưu|thêm|nhập)(?: giúp| giùm| hộ)?(?: (?:mình|em|tôi|tui))?(?: (?:khoản|chi tiêu|thu nhập|giao dịch|chi|thu))*"
                          r"|vừa|mới|chi tiêu|chi|mất|tốn|hết|có|sáng|trưa|chiều|tối)(?:\s+|$)")
FILLER_END = re.compile(r"(?:^|\s+)(?:hết|mất|tốn|giá|là|tổng|khoảng|tầm|có|được|rồi|nha|nhé|ạ|nè|luôn|đó)$")


def plain(text: str) -> str:
    """Lower case without accents, one character for each character of `clean(text)`."""
    return "".join(unicodedata.normalize("NFD", "d" if c == "đ" else c)[0] for c in text)


def clean(text: str) -> str:
    text = " ".join(unicodedata.normalize("NFC", text).split())
    # A few letters change length in lower case; they never occur in Vietnamese.
    return "".join(low if len(low := c.lower()) == 1 else c for c in text)


def _words_value(words: str) -> int:
    total = current = 0
    for word in words.split():
        if word in DIGITS:
            current += DIGITS[word]
        elif word == "tram":
            total, current = total + max(current, 1) * 100, 0
        elif word in ("muoi", "chuc"):
            total, current = total + max(current, 1) * 10, 0
    return total + current


@dataclass(frozen=True)
class Amount:
    value: int
    start: int
    end: int
    assumed: bool = False  # "40" was read as 40.000


def _amount(match: re.Match) -> float:
    part = match.groupdict()
    if part["number"]:
        digits, unit = part["number"], UNITS[part["unit"].split()[0].rstrip("k") if part["unit"] != "k" else "k"]
        grouped = re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", digits)
        value = float(re.sub(r"[.,]", "", digits) if grouped else digits.replace(",", ".")) * unit
        if part["half"]:
            return value + unit / 2
        return value + (int(part["tail"]) * unit / 10 ** len(part["tail"]) if part["tail"] else 0)
    if part["plain"]:
        return float(re.sub(r"[.,]", "", part["plain"]))
    if part["words"]:
        unit = UNITS[part["wunit"]]
        return _words_value(part["words"]) * unit + (unit / 2 if part["whalf"] else 0)
    if part["hundreds"]:
        return DIGITS[part["hundreds"]] * 100_000 + (50_000 if part["hhalf"] else 0)
    return UNITS[part["halfunit"]] / 2


def read_amounts(text: str) -> list[Amount]:
    """Every amount of money in the sentence, in order."""
    flat, found = plain(clean(text)), []
    days = [m.span() for m in DATE.finditer(flat)]
    for match in AMOUNT.finditer(flat):
        # "3 lit xang" is petrol, not 300.000.
        if match["unit"] == "lit" and re.match(r"\s*(?:xang|sua|nuoc|dau|ruou|bia)", flat[match.end():]):
            continue
        if any(match.start() < end and start < match.end() for start, end in days):
            continue
        value = round(_amount(match))
        if 0 < value <= 10 ** 12:
            found.append(Amount(value, match.start(), match.end()))
    if not found:
        for match in SHORT.finditer(flat):
            group = "a" if match["a"] else "b"
            value = int(match[group])
            if value and not any(match.start() < end and start < match.end() for start, end in days):
                found.append(Amount(value * 1000, match.start(group), match.end(group), True))
                break
    return found


def _past(day: int, month: int | None, year: int | None, today: date) -> date | None:
    """The latest such day that is not in the future."""
    if year is not None and year < 100:
        year += 2000
    for back in range(0, 13 if month is None else 5):
        if month is None:
            index = today.year * 12 + today.month - 1 - back
            y, m = index // 12, index % 12 + 1
        else:
            y, m = year or today.year - back, month
        try:
            result = date(y, m, day)
        except ValueError:
            if month is not None and (year or not (day == 29 and month == 2)):
                return None
            continue
        if result <= today or year is not None:
            return result
    return None


def read_day(text: str, today: date) -> tuple[date | None, list[tuple[int, int]]]:
    """The day that the sentence names, and where it is named. None: no day was named."""
    flat = plain(clean(text))
    for match in DATE.finditer(flat):
        day, month = int(match["d"] or match["d2"]), match["m"] or match["m2"]
        found = _past(day, int(month) if month else None, int(match["y"]) if match["y"] else None, today)
        if found:
            return found, [match.span()]
    match = NEAR_DAY.search(flat)
    # "cái này" points at a thing, not at today.
    if match and clean(text)[match.start():match.end()] != "này":
        shift = {"today": 0, "yesterday": -1, "before": -2, "tomorrow": 1}[match.lastgroup]
        return today + timedelta(days=shift), [match.span()]
    match = WEEKDAY.search(flat)
    if match:
        back = (today.weekday() - (6 if match["sunday"] else WEEKDAYS[match["w"]])) % 7
        found = today - timedelta(days=back)
        if match["last"] and back <= today.weekday():
            found -= timedelta(days=7)
        return found, [match.span()]
    return None, []


def read_hour(text: str) -> int | None:
    """Hour for "sáng", "trưa"... Without accents only "sang nay" or "toi qua" is clear enough."""
    low = clean(text)
    for word, hour in DAY_PARTS:
        if re.search(rf"\b{word}\b", low) or re.search(rf"\b{plain(word)} (?:nay|qua|hom qua)\b", plain(low)):
            return hour
    return None


@dataclass(frozen=True)
class Period:
    start: date | None  # None: everything up to `end`
    end: date
    label: str
    previous: tuple[date, date] | None = None
    previous_label: str = ""
    named: bool = True


def _month(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def read_period(text: str, today: date) -> Period:
    """The period in a question. Without one, this month up to today."""
    flat = plain(clean(text))
    first = today.replace(day=1)
    last_end = first - timedelta(days=1)
    last_start = last_end.replace(day=1)
    monday = today - timedelta(days=today.weekday())

    def month(start: date, end: date, label: str) -> Period:
        before = start - timedelta(days=1)
        return Period(start, end, label, _month(before.year, before.month), f"tháng {before.month}")

    if re.search(r"\b(?:tung|tu truoc (?:toi|den) (?:gio|nay)|tat ca thoi gian)\b", flat):
        return Period(None, today, "từ trước tới nay")
    if match := re.search(r"\b(\d{1,3}) ngay (?:qua|vua qua|gan day|truoc|vua roi|gan nhat)\b", flat):
        days = max(1, int(match[1]))
        start = today - timedelta(days=days - 1)
        return Period(start, today, f"{days} ngày qua", (start - timedelta(days=days), start - timedelta(days=1)),
                      f"{days} ngày trước đó")
    if re.search(r"\b(?:nam nay|dau nam)\b", flat):
        return Period(date(today.year, 1, 1), today, f"năm {today.year}")
    if re.search(r"\bnam (?:ngoai|truoc|roi)\b", flat):
        return Period(date(today.year - 1, 1, 1), date(today.year - 1, 12, 31), f"năm {today.year - 1}")
    if re.search(r"\btuan (?:truoc|roi|vua roi|qua|vua qua)\b", flat):
        return Period(monday - timedelta(days=7), monday - timedelta(days=1), "tuần trước",
                      (monday - timedelta(days=14), monday - timedelta(days=8)), "tuần trước nữa")
    if re.search(r"\btuan nay\b|\btu (?:thu (?:hai|2)|t2)\b", flat):
        return Period(monday, today, "tuần này", (monday - timedelta(days=7), today - timedelta(days=7)),
                      "cùng những ngày này tuần trước")
    if re.search(r"(?<!hon )(?<!voi )\bthang (?:truoc|roi|vua roi|qua|vua qua)\b", flat):
        return month(last_start, last_end, f"tháng {last_start.month}")
    if match := re.search(r"(?<!/)\bthang (1[0-2]|[1-9])\b(?![/.,]?\d)", flat):
        number = int(match[1])
        if not (number == today.month):
            year = today.year - (number > today.month)
            return month(*_month(year, number), f"tháng {number}" + (f"/{year}" if year != today.year and number != last_start.month else ""))
    if not re.search(r"\b(?:thang nay|dau thang)\b", flat):
        day, _ = read_day(text, today)
        if day is not None and day <= today:
            name = {0: "hôm nay", 1: "hôm qua"}.get((today - day).days, f"ngày {day.day}/{day.month}")
            return Period(day, day, name)
    same_day = last_start.replace(day=min(today.day, last_end.day))
    return Period(first, today, f"tháng {today.month} tới nay", (last_start, same_day), f"cùng thời điểm tháng {last_start.month}",
                  bool(re.search(r"\bthang nay\b|\bdau thang\b", flat)))


def read_note(text: str, today: date) -> str:
    """What the money was for: the sentence without amount, day and filler words."""
    low = " ".join(unicodedata.normalize("NFC", text).split())
    spans = [(a.start, a.end) for a in read_amounts(text)[:1]] + read_day(text, today)[1]
    for start, end in sorted(spans, reverse=True):
        low = low[:start] + " " + low[end:]
    low = " ".join(low.split()).strip(" ,.;:!?-")
    flat = plain(clean(low)) == clean(low)  # Typed without accents.
    for pattern in (FILLER_START, FILLER_END):
        pattern = re.compile(plain(pattern.pattern)) if flat else pattern
        while match := pattern.search(clean(low)):
            low = (low[:match.start()] + low[match.end():]).strip(" ,.;:!?-")
    return low[:1].upper() + low[1:]


# Words that become another word without their accent. They keep a name of their own when typed with it.
APART = {"lạ": "khacla", "là": "", "bán": "banhang", "chợ": "dicho", "ví": "vitien", "thẻ": "thenganhang", "tôi": "minh",
         "bị": "bibi", "âm": "amtien", "lố": "quada", "dư": "conthua", "đồ": "dodac", "bà": "nguoinha", "bố": "nguoinha",
         "ba": "ba", "mẹ": "nguoinha", "chị": "nguoinha", "anh": "nguoinha", "nhà": "nhacua", "đá": "daduoc", "trả": "tratien"}


def mask(text: str) -> str:
    """The sentence as the model sees it: no accents, amounts and dates replaced by one word each."""
    full = clean(text)
    low = plain(full)
    spans = [(a.start, a.end, "sotien") for a in read_amounts(text)]
    spans += [(*m.span(), "ngaythang") for m in DATE.finditer(low)
              if not any(m.start() < end and start < m.end() for start, end, _ in spans)]
    spans += [(*m.span(), APART[m[0]]) for m in re.finditer(r"\w+", full) if m[0] in APART]
    for start, end, word in sorted(spans, reverse=True):
        low = f"{low[:start]} {word} {low[end:]}"
    low = re.sub(r"\d+", " so ", low)
    return " ".join(re.findall(r"[a-z]+", low))


# Different words for the same idea. The model sees the idea next to the words, so "xài" teaches it
# about "tiêu" without needing an example of every sentence with both.
IDEAS = {
    "chitieu": r"tieu|xai|ton|dot|chi|het|mat|ngon|thanh toan",
    "hoimay": r"bao nhieu|nhieu (?:tien|roi|vay|nhi)|nhieu$|may|co nao|nhung gi",
    "nhat": r"(?:lon|to|dat|mac|cao|nhieu|nang|ton|bu|khung)(?: tien)? nhat|top|(?:khoan|cac khoan) lon",
    "la": r"khacla|(?:khoan|dich|chi|tien|gi|nao) la|la (?:khong|gan day)|bat thuong|dang ngo|dang nghi|kha nghi|canh bao"
          r"|khac thuong|sai sai|xem lai|kiem tra|vo ly|vo co|bat on|dot nhien|binh thuong|khong nho",
    "aido": r"ai (?:do|xai|dung|tru)|trom|bi tru|bibi tru",
    "sapden": r"cuoi thang|het thang|(?:tuan|ngay|may ngay) (?:toi|sau|nua)|sap toi|se|lieu|cu da nay|toc do",
    "dudoan": r"du bao|du doan|du kien|uoc (?:tinh|chung)|kha nang|nguy co|xac suat|chac|doan",
    "denhan": r"(?:toi|den|sap den) (?:han|ky)|han|hoa don|dinh ky|co dinh|phai (?:dong|tra|tratien|thanh toan)"
              r"|hang thang|dong (?:tien|khong|gi)|chua dong|lich|gia han|tru tien",
    "dedanh": r"tiet kiem|de danh|de ra|cat(?: giam)?|giam|bot|muc tieu|du tien|(?:du|conthua) (?:them|tien)|it lai|hop ly hon",
    "mua": r"mua|sam|tau|dat ve|lay cai|di choi|du lich|them",
    "duockhong": r"(?:duoc|on|noi|nen|sao|hop ly|vuot|du)\b.{0,24}\b(?:khong|chua|chu)|co nen|thi sao|noi khong|kham noi"
                 r"|du (?:suc|tien|kha nang)|phi qua|anh huong",
    "dinh": r"muon|dinh|tinh|neu|gio ma|thu",
    "vi": r"so (?:du|conthua)|vitien|vi|tai khoan|ngan hang|thenganhang|the|tien mat|tui|tk|bank|(?:dang|hien|minh|tong|cong) co",
    "ngansach": r"ngan sach|han muc|gioi han|cham tran|quy chi tieu",
    "con": r"con(?: lai)?|conthua",
    "duoctieu": r"(?:duoc|nen|de) (?:\w+ ){0,2}?(?:tieu|xai|chi)|(?:tieu|xai|chi) (?:\w+ ){0,2}?duoc|(?:tieu|xai|chi) toi da"
                r"|(?:moi|mot) ngay",
    "vuot": r"vuot|lo|quada|qua (?:ngan sach|khong)|amtien",
    "nhantien": r"nhan|lanh|luong|thuong|hoan|thu|lai|ve|tra lai|li xi|banhang|ban (?:do|hang)|hoc bong|phu cap|trung|no minh",
    "nguoicho": r"(?:nguoinha|ba|bo|me|co|chu|ban|khach|sep|cong ty|ong|nguoi|shop|hai|ngoai) (?:\w+ ){0,2}?"
                r"(?:cho|gui|tra|tratien|chuyen|dui|bieu|tang)",
    "qua": r"da|(?:thang|tuan|nam) (?:truoc|roi|qua|vua)|hom (?:qua|kia)|tu dau|gan day|thang so|so sanh|thong ke|bao cao|tong ket",
    "nay": r"(?:thang|tuan|nam|hom) nay|nay",
}
IDEAS = {name: re.compile(rf"\b(?:{pattern})\b") for name, pattern in IDEAS.items()}


NAMES = [*IDEAS, "cotien", "khongtien"]


def ideas(masked: str) -> str:
    found = [name for name, pattern in IDEAS.items() if pattern.search(masked)]
    found.append("cotien" if "sotien" in masked.split() else "khongtien")
    return " ".join([*found, *(f"{a}_{b}" for a, b in combinations(found, 2))])


def read_sentences(path: Path = SENTENCES) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


class SentenceModel:
    """TF-IDF of words and letter groups, then logistic regression."""

    def __init__(self, texts: list[str], meanings: list[str], weights: list[float] | None = None):
        self.words = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"[a-z]+")
        self.letters = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
        self.ideas = CountVectorizer(token_pattern=r"\S+", vocabulary=[*NAMES, *(f"{a}_{b}" for a, b in combinations(NAMES, 2))])
        self.words.fit(texts)
        self.letters.fit(texts)
        self.model = LogisticRegression(C=10, class_weight="balanced", max_iter=300)
        self.model.fit(self._features(texts), meanings, sample_weight=weights)
        self.meanings = [str(c) for c in self.model.classes_]

    def chances(self, texts: list[str]) -> np.ndarray:
        return self.model.predict_proba(self._features(texts))

    def _features(self, texts: list[str]):
        found = self.ideas.transform([ideas(text) for text in texts]) * IDEA_WEIGHT
        return hstack([self.words.transform(texts), self.letters.transform(texts), found]).tocsr()


@dataclass(frozen=True)
class Understood:
    ranked: tuple[tuple[str, float], ...]  # Every kind with its chance, most likely first.
    sure: bool
    source: str  # shared, personal (because of what the owner taught) or memory (the same sentence)

    @property
    def meaning(self) -> str:
        return self.ranked[0][0]


@dataclass
class Check:
    """Result on the shared sentences that no model is trained on."""
    right: int
    wrong_when_sure: int


@dataclass
class Assistant:
    version: str
    sure_at: float
    train: list[tuple[str, str]]
    check: list[tuple[str, str]]
    shared: SentenceModel = field(init=False)
    shared_check: Check = field(init=False)

    def __post_init__(self):
        self.shared = SentenceModel(*map(list, zip(*self.train)))
        self.shared_check = self.score(self.shared)
        self.personal = lru_cache(maxsize=32)(self._personal)

    def score(self, model: SentenceModel) -> Check:
        chances, truth = model.chances([text for text, _ in self.check]), [meaning for _, meaning in self.check]
        guess = [model.meanings[i] for i in chances.argmax(1)]
        sure = (chances.max(1) >= self.sure_at) & (np.array(guess) != OUTSIDE)
        return Check(sum(g == t for g, t in zip(guess, truth)), sum(s and g != t for s, g, t in zip(sure, guess, truth)))

    def _personal(self, own: tuple[tuple[str, str], ...]) -> SentenceModel | None:
        """Retrained with the owner's sentences, or None when it would do worse on the shared ones."""
        texts, meanings = map(list, zip(*self.train, *own))
        candidate = SentenceModel(texts, meanings, [1.0] * len(self.train) + [OWN_WEIGHT] * len(own))
        result = self.score(candidate)
        better = result.right >= self.shared_check.right and result.wrong_when_sure <= self.shared_check.wrong_when_sure
        return candidate if better else None

    def _ranked(self, model: SentenceModel, text: str) -> list[tuple[str, float]]:
        return sorted(zip(model.meanings, map(float, model.chances([text])[0])), key=lambda item: -item[1])

    def understand(self, sentence: str, own: dict[str, str] | None = None) -> Understood:
        """`own`: what this owner taught, as masked sentence -> meaning, oldest first."""
        text, own = mask(sentence), own or {}
        ranked, source = self._ranked(self.shared, text), "shared"
        if not text:
            return Understood(tuple(ranked), False, source)
        if text in own:
            return Understood(((own[text], 1.0), *((m, c) for m, c in ranked if m != own[text])), True, "memory")
        model = self.personal(tuple(list(own.items())[-MAX_OWN:])) if own else None
        if model is not None:
            before, ranked = ranked, self._ranked(model, text)
            if ranked[0][0] != before[0][0] or before[0][1] < self.sure_at:
                source = "personal"
        # An unknown way of speaking looks like an unrelated sentence. So the model never refuses on its
        # own: it says what it thinks and still offers the other meanings.
        return Understood(tuple(ranked), ranked[0][1] >= self.sure_at and ranked[0][0] != OUTSIDE, source)


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def build(version: str, sure_at: float, rows: list[dict]) -> Assistant:
    pairs = {part: [(mask(r["cau"]), r["loai"]) for r in rows if r["dung_de"] == part] for part in ("mau", "doi_chieu")}
    return Assistant(version, sure_at, pairs["mau"], pairs["doi_chieu"])


@lru_cache(maxsize=4)
def load_assistant(pointer: str = str(DEFAULT_POINTER)) -> Assistant | None:
    """Fits the shared model from the sentence file, about 0.2 s, and refuses a file it was not checked on."""
    try:
        config = json.loads(Path(pointer).read_text(encoding="utf-8"))
        if config["sentences_sha256"] != file_hash(SENTENCES):
            return None
        return build(config["version"], float(config["sure_at"]), read_sentences())
    except Exception:
        return None
