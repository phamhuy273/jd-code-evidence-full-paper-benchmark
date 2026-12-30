"""Check two independently completed label sheets and list what needs adjudication."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path

from openpyxl import load_workbook

from ..analysis.statistics import cohen_kappa


LABELS = ("CÓ", "KHÔNG", "CHƯA RÕ")


@dataclass(frozen=True)
class Sheet:
    labels: dict
    notes: dict
    spans: dict
    minutes: dict
    problems: list


def read_sheet(path):
    book = load_workbook(path, data_only=True)
    labels, notes, spans, minutes, problems = {}, {}, {}, {}, []
    for row in book["Nhãn"].iter_rows(min_row=2, max_col=5, values_only=True):
        identifier, _, _, label, note = row
        if not identifier or identifier == "VD":
            continue
        labels[identifier] = str(label).strip().upper() if label else None
        notes[identifier] = str(note or "").strip()
        if labels[identifier] is None:
            problems.append(f"{identifier}: chưa chọn nhãn")
        elif labels[identifier] not in LABELS:
            problems.append(f"{identifier}: nhãn không hợp lệ {label!r}")
        if not notes[identifier]:
            problems.append(f"{identifier}: thiếu ghi chú")
    for row in book["Vị trí"].iter_rows(min_row=2, max_col=4, values_only=True):
        identifier, file, first, last = row
        if identifier == "VD" or not any(row):
            continue
        if identifier not in labels:
            problems.append(f"{identifier}: mã câu không có trong tab Nhãn")
        elif not file or type(first) is not int or type(last) is not int or not 1 <= first <= last:
            problems.append(f"{identifier}: vị trí không hợp lệ {row[1:]}")
        else:
            spans.setdefault(identifier, []).append((str(file).strip().replace("\\", "/").lstrip("/"), first, last))
    for identifier, label in labels.items():
        if label == "CÓ" and identifier not in spans:
            problems.append(f"{identifier}: thiếu vị trí bằng chứng")
        if label == "KHÔNG" and identifier in spans:
            problems.append(f"{identifier}: nhãn KHÔNG nhưng có vị trí")
    for row in book["Thời gian"].iter_rows(min_row=2, max_col=5, values_only=True):
        name, _, start, end, _ = row
        if name and start is not None and end is not None and hasattr(start, "hour") and hasattr(end, "hour"):
            minutes[name] = ((end.hour - start.hour) * 60 + end.minute - start.minute) % 1440
    return Sheet(labels, notes, spans, minutes, problems)


def _unmatched(spans, others):
    return [span for span in spans if not any(span[0] == other[0] and span[1] <= other[2] and other[1] <= span[2]
                                              for other in others)]


def compare(first, second):
    if set(first.labels) != set(second.labels):
        raise ValueError("The two sheets do not contain the same questions.")
    identifiers = [i for i in first.labels if first.labels[i] in LABELS and second.labels[i] in LABELS]
    if not identifiers:
        raise ValueError("No question has been labeled in both sheets.")
    one, two = [first.labels[i] for i in identifiers], [second.labels[i] for i in identifiers]
    span_rows = []
    for i in identifiers:
        if first.labels[i] == second.labels[i] == "CÓ":
            left, right = first.spans.get(i, []), second.spans.get(i, [])
            only = _unmatched(left, right), _unmatched(right, left)
            if any(only):
                span_rows.append({"id": i, "only_first": only[0], "only_second": only[1]})
    return {
        "questions": len(identifiers),
        "agreement": sum(a == b for a, b in zip(one, two)) / len(identifiers),
        "kappa": cohen_kappa(one, two),
        # Kappa can be near zero when almost every label is the same, so agreement is shown per label too.
        "agreement_by_label": {label: 2 * sum(a == b == label for a, b in zip(one, two)) / total for label in LABELS
                               if (total := one.count(label) + two.count(label))},
        "label_disagreements": [{"id": i, "first": first.labels[i], "second": second.labels[i],
                                 "first_note": first.notes[i], "second_note": second.notes[i]}
                                for i in identifiers if first.labels[i] != second.labels[i]],
        "span_disagreements": span_rows,
        "minutes": [first.minutes, second.minutes],
    }


def main():
    parser = argparse.ArgumentParser(description="Compare two independently completed label sheets.")
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    sheets = read_sheet(args.first), read_sheet(args.second)
    problems = [f"{path.name}: {problem}" for path, sheet in zip((args.first, args.second), sheets) for problem in sheet.problems]
    print(json.dumps({"problems": problems, **compare(*sheets)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
