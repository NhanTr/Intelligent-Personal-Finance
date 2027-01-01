"""Bank wording is read the same way for everyone. Every name and code here is made up."""

import pytest

from finance_ml.bank_text import read_bank_text, read_note, sender_name

OWNER = ("LE VAN MAU",)


def read(content, kind="expense", owners=OWNER):
    return read_bank_text(content, kind, owners)


@pytest.mark.parametrize("content,kind,key", [
    ("MOMO-CASHIN-0900000001-OQCIabCDefGh-100000000001", "expense", "form:wallet_topup:momo"),
    ("CUSTOMER MOMO-CASHIN-0900000001-OQCIabCDefGh -100000000001", "expense", "form:wallet_topup:momo"),
    ("AP-CASHIN-0900000001-O4CI00aaaa00-bank2wallet", "expense", "form:wallet_topup:shopeepay"),
    ("ZaloPay-CASHIN-O5CI0AAAA00A-200000000000000-B2C", "expense", "form:wallet_topup:zalopay"),
    ("MOMO-CASHOUT-0900000001-OQCOAbcdefgh-100000000002", "income", "form:wallet_cashout:momo"),
    ("Chuyen tien cashbycode mobileretail", "expense", "form:cash:"),
    ("HT PHI-THEHBTN-400000XXXXXX0000-11 - 1000000-gd thu phi thuong nien 20", "expense", "form:bank_fee:"),
    ("Tra lai tien gui, so TK: 0900000001-20250101", "income", "form:bank_interest:"),
])
def test_forms_are_recognised(content, kind, key):
    assert read(content, kind).key == key


@pytest.mark.parametrize("content", [
    "LE VAN MAU chuyen tien", "MBCT LE VAN MAU chuyen tien D 2AAAAAA/123456", "MBCT LE VAN MAU chuyen tien S2LAAAAA/582610",
    "MBCT SEVQR 83M9AAAA4CU7M2AAAA77 D2A UNMJH/352524", "173300 4CRPO", "126394 CQOYV", "Mau chuyen khoan nhanh qua Zalo",
    "LE VAN MAU chuy en tien", "POSRETAIL-600000000000-20000-VND-AUTHCODE-700000-TID-WPGTID01",
    "LE VAN MAU QRCODE VNPAY QRCODE LVMAU264 0111210000000 BP0002iaaaaa", "ZaloPay TTDV O5PM0A0AA00A Thanh toan cho giao dich 2604110 00000000", "",
])
def test_lines_that_do_not_say_what_was_bought_have_no_key(content):
    meaning = read(content)
    assert meaning.key is None and meaning.model_text == ""


def test_owner_is_not_needed_to_drop_the_sender_of_an_outgoing_transfer():
    assert read("LE VAN MAU chuyen tien", owners=()).key is None
    assert sender_name("MBCT LE VAN MAU chuyen tien D 2AAAAAA/123456") == "le van mau"
    assert sender_name("tien nha thang 5 chuyen khoan") is None


def test_the_payee_is_the_key_whatever_the_code_or_line_wrap():
    first = read("LE VAN MAU chuyen tien. DEN: TRAN THI BICH")
    wrapped = read("MBCT LE VAN MAU chuyen tien D 2BBBBBB/654321. DEN: TRAN THI B  ICH")
    assert first.key == wrapped.key == "party:tranthibich"
    assert not first.shop and first.model_text == ""  # a person's name says nothing about the purchase
    assert read("LE VAN MAU chuyen tien. DEN: TRAN THI BINH").key != first.key


@pytest.mark.parametrize("name,text", [
    ("QUAN COM BA SAU NGUYEN VAN TAM", "quan com ba sau"), ("HKD TRA SUA MAY XANH", "tra sua may xanh"),
    ("CONG TY CP TM SIEU THI SAO MAI", "sieu thi sao mai"), ("CTY CP TM SIEU THI SAO MAI", "sieu thi sao mai"),
    ("MOMO BANH MI 99 PHAM THI HOA", "banh mi 99"), ("KHO SAU BA TU NGUYEN THI HOA", "kho sau ba tu"),
    ("CUA HANG MAY TRANG 01234", "may trang"),
])
def test_a_shop_keeps_its_trade_name_only(name, text):
    meaning = read("LE VAN MAU chuyen tien. DEN: " + name)
    assert meaning.shop and meaning.party == meaning.model_text == text


@pytest.mark.parametrize("name", ["TRAN THI THU HANG", "ZEN THI HOA", "HKD TRAN THI BICH", "CA NHAN 07"])
def test_a_persons_name_is_never_read_as_a_shop(name):
    """A middle name ("Thị", "Hằng") can look like a shop word, and some surnames are rare."""
    meaning = read("LE VAN MAU chuyen tien. DEN: " + name)
    assert meaning.party and not meaning.shop and meaning.model_text == ""


def test_masked_people_stay_apart():
    assert read("CHUYEN TIEN. DEN: CA NHAN 07").key != read("CHUYEN TIEN. DEN: CA NHAN 08").key


@pytest.mark.parametrize("name", ["CONG TY CO PHAN DICH VU DI DONG TRUC TUYEN", "CONG TY CO PHAN ZION",
                                  "CONG TY CO PHAN GIAI PHAP THANH TOAN VIET NAM", "VNPAY.,JSC#CTY CP GIAI PHAP THANH TOAN VN"])
def test_a_payment_company_is_not_a_payee(name):
    meaning = read("LE VAN MAU thanh toan. DEN: " + name)
    assert meaning.form == "gateway" and meaning.key is None


def test_who_sent_money_in():
    for content in ("TRAN THI BICH chuyen tien", "TRAN THI BICH chuyen tien P2TAAAAA/428630",
                    "100000000003-TRAN THI BICH chuyen tien qua MoMo-CHUYEN TIEN-OQCH000AAAAA-MOMO100000000003MOMO",
                    "QR   TRAN THI BICH chuyen tien- Ma GD ACSP/ 8l000000",
                    "MBVCB.10000000000.700000.TRAN THI BICH chuyen tien.CT tu 1000000001 TRAN THI BICH toi 0900000001 LE VAN MAU tai MB"):
        assert read(content, "income").key == "party:tranthibich", content
    assert read("LE VAN MAU chuyen tien", "income").own
    assert read("LE VAN MAU chuyen tien. DEN: MOMO TKTH Le Van Mau").own


def test_a_senders_name_is_not_read_as_a_bonus():
    """Without accents "Thương" and "thưởng" are the same word."""
    for content in ("TRAN THI THUONG thuong", "TRAN THI THUONG QR thuong chuyen tien"):
        meaning = read(content, "income")
        assert meaning.party.startswith("tran thi thuong") and meaning.model_text in ("", "thuong"), content
    assert read("LUONG THANG 12 CONG TY MAY XANH", "income").model_text.startswith("luong thang")
    assert read("HO TRO SINH VIEN", "income").model_text == "ho tro sinh vien"


def test_words_with_a_meaning_survive():
    assert read("MBCT LE VAN MAU tien thue nha thang 10 D 2AAAAAA/123456").model_text == "tien thue nha thang"
    assert read("khám bệnh tại phòng khám").model_text == "kham benh tai phong kham"
    assert read("CAFE").key == "text:cafe"


@pytest.mark.parametrize("content,text", [
    ("MBCT giai tri S2AAAAA5/123456", "giai tri"), ("MBCT an trua D 2AAAAAA/123456", "an trua"),
    ("MBCT LE VAN MAU chuyen tien hoc phi S2AAAAA5/123456", "hoc phi"),
])
def test_a_reference_code_does_not_take_the_word_before_it(content, text):
    assert read(content).model_text == text


def test_typed_notes_keep_their_wording_but_not_bare_transfers():
    assert read_note("Highlands Coffee HD00123 ngày 05/12").key == "text:highlands coffee"
    assert read_note("Circle K").key == "text:circle k"
    assert read_note("chuyển tiền").key is None and read_note("").key is None
    assert read_note("chuyển tiền cho mẹ").key == "text:chuyen tien cho me"
