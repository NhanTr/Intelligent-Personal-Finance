"""Read what a Vietnamese bank line really says: its form, the other side, and the words that carry meaning.

Most outgoing transfers say only "<owner> chuyen tien" plus a code. Such a line has no memory key, so an
answer given for one of them is never reused for another. Everything here is fixed wording from banks and
wallets; nothing is learned from anyone's statement.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata

from finance_ml.models.categorization import normalize_content

# Money that stays with its owner, or that the bank itself moves.
OWN_MONEY = ("wallet_topup", "wallet_cashout", "cash")
BANK_ITEMS = ("bank_fee", "bank_interest")

SURNAMES = frozenset("""nguyen tran le pham hoang huynh phan vu vo dang bui do ho ngo duong ly dao doan lam truong dinh
    trinh mai luu cao ha ta to thai chau quach luong la thach tong vuong tang kieu phung nghiem chu ton lai khuc mac
    diep ong kim trieu tieu giang ninh hua kien danh lieu luc sam cu""".split())
# Payment companies: one of them stands for many shops, so it never identifies who was paid.
GATEWAYS = {
    "momo": ("dichvudidongtructuyen", "mservice"), "zalopay": ("congtycophanzion", "ctcpzion", "zalopay"),
    "shopeepay": ("shopeepay",), "vnpay": ("giaiphapthanhtoanvietnam", "giaiphapthanhtoanvn", "vnpay"),
    "9pay": ("9pay",), "moca": ("moca",), "payoo": ("payoo", "vietunion"), "onepay": ("onepay",), "napas": ("napas",),
}
COMPANY_WORDS = re.compile(
    r"^(?:(?:cong ?ty|cty|ctcp|co phan|cp|tnhh|mtv|mot thanh vien|thuong mai|tm|dich vu|dv|san xuat|sx|va|hkd|ho kinh doanh|"
    r"dntn|doanh nghiep tu nhan|chi nhanh|cn|cua hang|momo)\b[ .&-]*)+")
SHOP_WORDS = frozenset("""quan com pho bun banh tra cafe coffee tea nha hang bep lau nuong che kem chao mart market shop store
    sieu tap hoa bach duoc pharmacy pharmacity thuoc benh vien phong kham nha khoa truong hoc vien dai trung tam
    xang dau petrol petrolimex garage xe taxi hotel khach san spa salon cinema book sach ga mi sua sinh to""".split())


@dataclass(frozen=True)
class BankText:
    form: str | None = None      # one of OWN_MONEY, BANK_ITEMS, "card" or "gateway"
    wallet: str | None = None    # which wallet or gateway, when known
    party: str | None = None     # the person or shop on the other side
    shop: bool = False           # the other side is a business, so its name says something
    own: bool = False            # the other side carries the account owner's own name
    words: str = ""              # what is left of the text after the bank's own wording

    @property
    def key(self) -> str | None:
        """Two payments with the same key are for the same thing. None: the text cannot tell."""
        if self.form in OWN_MONEY + BANK_ITEMS:
            return f"form:{self.form}:{self.wallet or ''}"
        if self.party:
            return "party:" + self.party.replace(" ", "")
        if self.form is None and len(self.words) >= 3:
            return "text:" + self.words
        return None

    @property
    def model_text(self) -> str:
        """What the shared model may judge. A person's name says nothing about what was bought."""
        return " ".join(filter(None, (self.party if self.shop else None, self.words)))


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Mn").split())


def _loose(phrase: str) -> str:
    """Statements wrap long lines inside words ("chuy en tien"), so spaces may appear anywhere."""
    return r"\s*".join(re.escape(c) for c in phrase if c != " ")


_SEND = _loose("chuyen") + r"\s*(?:" + _loose("tien") + "|" + _loose("khoan") + ")"
_NOISE = [re.compile(pattern) for pattern in (
    _loose("chuyen khoan nhanh qua zalo"), _SEND + r"(?:\s*qua\s*momo)?",
    r"\bct\s*tu\s*\d.*$",                                    # "CT tu <account> <name> toi <account> <owner> tai MB"
    r"-?\s*" + _loose("ma giao dich") + r".*$", r"-?\s*" + _loose("ma gd") + r"\b.*$", r"\btrace\s*\d+.*$",
    r"\bsevqr\b.*$", r"\bmbvcb[.\d\s]*", r"\bqa[a-z0-9]{6,}\s.*$",
    # "D 2VAF5VH/243373": a code may be split by a space, but a whole word before it ("giai tri S2AAAAA5/123456") stays.
    r"(?:\b(?:[a-z]|[a-z]*\d[a-z0-9]*)\s)?[a-z0-9]*/\s?\d[\d\s]*",
    r"\b(?:customer|mbct|ibft|acsp|napas|cashbycode|mobileretail|qrcode|ttdv)\b", _loose("thanh toan cho giao dich"),
    r"\bthanh toan\b", r"\bqr\b",
    # The wallet company's own name, sometimes cut off after "TRU".
    r"(?:cong ty co phan|ctcp|ct cp)?\s*" + _loose("dich vu di dong tru") + r"(?:c tuyen|\s*mo\b)?",
)]
_TO, _FROM = re.compile(r"\bden:\s*([^#]+)"), re.compile(r"\btu:\s*([^#]+)")
_SENT_BY = re.compile(r"\bct\s*tu\s*\d+\s+([a-z ]+?)\s+toi\b")
_BEFORE_SEND = re.compile(r"(?:^qr\s|^|[-.\d])\s*((?:[a-z]+\s+){1,6}?)" + _SEND)
_ZALO_SENDER = re.compile(r"^.{0,40}?" + _loose("chuyen khoan nhanh qua zalo"))


def _code(word: str) -> bool:
    """Reference codes are letters nobody can pronounce, or letters mixed with digits."""
    return (any(c.isdigit() for c in word) or len(word) < 2 or re.search(r"q(?!u)|[^aeiouy]{4,}", word) is not None
            or len(word) > 2 and not re.search("[aeiouy]", word))


def _person(tokens: list[str]) -> bool:
    middle = len(tokens) >= 3 and tokens[1] in ("thi", "van") and tokens[0] not in SHOP_WORDS
    return 2 <= len(tokens) <= 6 and (tokens[0] in SURNAMES or middle)


def _starts_with_person(words: list[str]) -> bool:
    """Without accents the name Thương reads like "thưởng", so words after a sender's name prove nothing."""
    if words[:2] == ["ho", "tro"] or words[:1] == ["luong"] and words[1:2] not in (["thi"], ["van"]):
        return False
    return _person(words[:4])


def _party(raw: str) -> tuple[str, bool]:
    """(name, is it a business). A shop often adds its owner's name ("quan com ba sau nguyen van tam"); that part is dropped."""
    name = " ".join(re.findall(r"[a-z0-9]+", raw))
    short = COMPANY_WORDS.sub("", name).strip()
    company = short != name
    # Long numbers are branch or till codes; a short one ("quan 79") is part of the name.
    tokens = [word for word in short.split() if word.isdigit() and len(word) <= 2 or not any(c.isdigit() for c in word)]
    # A household business registered under its owner's name alone says nothing about what it sells.
    named = bool(SHOP_WORDS & set(tokens))
    owner_at = next((index for index in range(2, len(tokens) - 1) if _person(tokens[index:])), None)
    signed = owner_at is not None and tokens[owner_at + 1] in ("thi", "van")  # "kho sau ba tu nguyen thi hoa"
    shop = not _person(tokens) and (company or named or signed) or company and named
    return " ".join(tokens[:owner_at] if shop else tokens), shop


def _gateway(name: str) -> str | None:
    compact = re.sub(r"[^a-z0-9]", "", name)
    return next((label for label, marks in GATEWAYS.items() if any(mark in compact for mark in marks)), None)


@lru_cache(maxsize=8192)
def read_bank_text(content: str, kind: str, owners: tuple[str, ...] = ()) -> BankText:
    """`kind` is expense or income; `owners` are the names on the person's own bank accounts."""
    text = _plain(content or "")
    compact = text.replace(" ", "")
    owners = tuple(name for name in (normalize_content(owner) for owner in owners) if len(name.split()) >= 2)
    if "tralaitiengui" in compact:
        return BankText("bank_interest")
    if re.search(r"^(?:customer)?htphi|phithuongnien|phismsbanking|phiduytritaikhoan|phiquanlytaikhoan", compact):
        return BankText("bank_fee")
    if "cashbycode" in compact or re.search(r"ruttien(?:mat|atm|taiatm)|\batmwdl", compact):
        return BankText("cash")
    if "cashin" in compact or "cashout" in compact:
        wallet = next((name for name in ("zalopay", "momo", "shopeepay") if name in compact), None)
        if wallet is None and re.search(r"ap-cash(?:in|out)", compact):
            wallet = "shopeepay"
        if wallet:
            return BankText("wallet_topup" if "cashin" in compact else "wallet_cashout", wallet)
    if "posretail" in compact:
        return BankText("card")

    marked = (_TO if kind == "expense" else _FROM).findall(text)
    party, gateway = None, None
    if marked:
        gateway = _gateway(marked[-1])
        party = None if gateway and not marked[-1].startswith("momo ") else marked[-1]
    if kind == "income" and party is None:
        # A friend paying through a wallet, or from another bank, is named in the text itself.
        for found in (*_SENT_BY.findall(text), *_BEFORE_SEND.findall(text)):
            found = found.split(" qr ")[0]
            if _person(found.split()):
                party = found
                break
    if re.search(r"vnpayqrcode|zalopayttdv|momopb\d", compact):
        gateway, party = gateway or _gateway(compact), None
    body = _FROM.sub(" ", _TO.sub(" ", text))
    own = party is not None and any(owner.replace(" ", "") in party.replace(" ", "") for owner in owners)
    shop = False
    if own:
        party = next(owner for owner in owners if owner.replace(" ", "") in party.replace(" ", ""))
    elif party is not None:
        party, shop = _party(party)
    if kind == "expense":
        body = _ZALO_SENDER.sub(" ", body)
        sender = _BEFORE_SEND.match(body)
        if sender and _person(sender[1].split()):  # on the way out, the one sending is the owner
            body = body[sender.end(1):]
    for owner in owners:
        body = re.sub(_loose(owner), " ", body)
    for pattern in _NOISE:
        body = pattern.sub(" ", body)
    if party:
        body = re.sub(_loose(party), " ", body)
    words = [word for word in normalize_content(body).split() if not _code(word)]
    if gateway and party is None:
        return BankText("gateway", gateway)
    if kind == "income" and party is None and _starts_with_person(words):
        party, words = " ".join(words), []
    return BankText(None, None, party or None, shop, own, " ".join(words))


@lru_cache(maxsize=8192)
def sender_name(content: str) -> str | None:
    """On money going out, the person named before "chuyen tien" is the account owner."""
    text = re.sub(r"^(?:(?:customer|mbct)\s+)+", "", _plain(content or ""))
    found = re.match(r"((?:[a-z]+\s+){1,6}?)" + _SEND, text)
    return found[1].strip() if found and _person(found[1].split()) else None


def read_note(content: str) -> BankText:
    """Something a person typed: kept as typed, except that "chuyen tien" alone is not a purpose."""
    from finance_ml.recurring import stable_wording
    words = stable_wording(content or "")
    bare = re.sub(r"\b(?:chuyen tien|chuyen khoan|ck|thanh toan)\b", " ", words).split()
    return BankText(words=words if bare else "")
