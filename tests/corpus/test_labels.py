from dataclasses import replace

from openpyxl import Workbook

from repo_evidence.corpus.labels import compare, read_sheet


def sheet(path, labels, spans, note="đã tìm jwt"):
    book = Workbook()
    labels_tab, spans_tab, time_tab = book.active, book.create_sheet("Vị trí"), book.create_sheet("Thời gian")
    labels_tab.title = "Nhãn"
    labels_tab.append(["Mã câu", "Kho", "Thao tác cần tìm", "Nhãn", "Ghi chú (bắt buộc)"])
    labels_tab.append(["VD", "vi-du", "Xác minh JWT", "KHÔNG", "ví dụ"])
    for identifier, label in labels.items():
        labels_tab.append([identifier, "a/b", "x", label, note])
    spans_tab.append(["Mã câu", "Tệp", "Dòng đầu", "Dòng cuối"])
    spans_tab.append(["VD", "A.java", 1, 2])
    for span in spans:
        spans_tab.append(list(span))
    time_tab.append(["Kho", "Ngày", "Bắt đầu", "Kết thúc", "Số phút"])
    book.save(path)
    return path


def test_sheets_are_compared(tmp_path):
    span = ("K1-JWT-A", "src/A.java", 3, 5)
    one = read_sheet(sheet(tmp_path / "1.xlsx", {"K1-JWT-A": "CÓ", "K1-JWT-B": "KHÔNG"}, [span]))
    two = read_sheet(sheet(tmp_path / "2.xlsx", {"K1-JWT-A": "CÓ", "K1-JWT-B": "CHƯA RÕ"}, [("K1-JWT-A", "src\\A.java", 4, 4)]))
    assert one.problems == two.problems == []
    report = compare(one, two)
    assert report["questions"] == 2 and report["agreement"] == 0.5
    assert [row["id"] for row in report["label_disagreements"]] == ["K1-JWT-B"]
    assert report["span_disagreements"] == []
    moved = replace(two, spans={"K1-JWT-A": [("src/A.java", 30, 31)]})
    assert [row["id"] for row in compare(one, moved)["span_disagreements"]] == ["K1-JWT-A"]


def test_incomplete_sheet_lists_every_problem(tmp_path):
    result = read_sheet(sheet(tmp_path / "1.xlsx", {"K1-JWT-A": "CÓ", "K1-JWT-B": None}, [("K9-JWT-A", "A.java", 5, 2)], note=None))
    text = "\n".join(result.problems)
    assert "K1-JWT-A: thiếu vị trí" in text and "K1-JWT-B: chưa chọn nhãn" in text
    assert "K1-JWT-A: thiếu ghi chú" in text and "K9-JWT-A: mã câu không có" in text
