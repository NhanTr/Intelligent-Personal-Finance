"""Score the shared text classifier on contents labelled by people who did not write its training data.

Each CSV has the columns loai (income/expense), noi_dung and danh_muc. The files are only read, and only
totals are printed. Contents that also appear in the training corpus are left out and counted separately.

    uv run python scripts/score_labels.py labels-a.csv labels-b.csv
"""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from finance_ml.models.categorization import LABELS, load_categorizer, normalize_content  # noqa: E402

CORPUS = ROOT / "data/classification/demo.csv"


def read(path: Path) -> dict[tuple[str, str], str]:
    """(type, normalized content) -> label; the same content twice in one file must have one label."""
    labels, problems = {}, []
    with path.open(encoding="utf-8-sig", newline="") as file:
        for number, row in enumerate(csv.DictReader(file), 2):
            kind, content, label = ((row.get(name) or "").strip() for name in ("loai", "noi_dung", "danh_muc"))
            key = kind, normalize_content(content)
            if label not in LABELS.get(kind, ()) or not key[1]:
                problems.append(f"dòng {number}: loại, nội dung hoặc danh mục không hợp lệ")
            elif labels.setdefault(key, label) != label:
                problems.append(f"dòng {number}: nội dung lặp lại với danh mục khác")
    if problems:
        raise ValueError(f"{path.name}: " + "; ".join(problems[:10]))
    return labels


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa: agreement beyond what two people would reach by chance."""
    if not pairs:
        return None
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(left[name] * right[name] for name in left) / len(pairs) ** 2
    return 1.0 if chance == 1 else (sum(a == b for a, b in pairs) / len(pairs) - chance) / (1 - chance)


def score(labels: dict[tuple[str, str], str], model) -> dict:
    first = top3 = automatic = automatic_right = 0
    per_label = defaultdict(lambda: [0, 0])
    for (kind, content), label in labels.items():
        result = model.predict(content, kind)
        names = [candidate["category"] for candidate in result["candidates"]]
        right = names[:1] == [label]
        first, top3 = first + right, top3 + (label in names)
        if not result["needs_review"]:
            automatic, automatic_right = automatic + 1, automatic_right + (result["category"] == label)
        per_label[label][0] += right
        per_label[label][1] += 1
    return {"total": len(labels), "first": first, "top3": top3, "automatic": automatic,
            "automatic_right": automatic_right, "per_label": dict(per_label)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    model = load_categorizer()
    if model is None:
        parser.error("Không nạp được mô hình phân loại.")
    with CORPUS.open(encoding="utf-8-sig", newline="") as file:
        seen = {(row["type"], normalize_content(row["content"])) for row in csv.DictReader(file)}
    try:
        people = [read(path) for path in args.files]
    except (OSError, ValueError) as error:
        parser.error(str(error))
    labels, shared, unclear = {}, [], set()
    for person in people:
        for key, label in person.items():
            if key in labels:
                shared.append((labels[key], label))
                if labels[key] != label:
                    unclear.add(key)
            labels.setdefault(key, label)
    overlap = {key for key in labels if key in seen}
    result = score({key: label for key, label in labels.items() if key not in overlap | unclear}, model)
    total = result["total"]

    def rate(part, whole):
        return f"{part}/{whole}" + (f" ({100 * part / whole:.0f}%)" if whole else "")

    print(f"Mô hình {model.version}, {total} nội dung độc lập")
    print(f"  Bỏ qua: {len(overlap)} câu trùng dữ liệu huấn luyện, {len(unclear - overlap)} câu hai người gán khác nhau")
    print(f"  Đúng ở gợi ý đầu:   {rate(result['first'], total)}")
    print(f"  Đúng trong ba gợi ý: {rate(result['top3'], total)}")
    print(f"  Tự chọn không hỏi:  {rate(result['automatic'], total)}, trong đó đúng {rate(result['automatic_right'], result['automatic'])}")
    for label, (right, count) in sorted(result["per_label"].items(), key=lambda item: -item[1][1]):
        print(f"    {label:<14}{rate(right, count)}")
    if shared:
        print(f"  Đồng thuận giữa người gán: {rate(sum(a == b for a, b in shared), len(shared))}, kappa {kappa(shared):.2f}")


if __name__ == "__main__":
    main()
