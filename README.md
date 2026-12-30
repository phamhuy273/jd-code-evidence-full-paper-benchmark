# Repo Evidence Benchmark

Hỏi nhiều công cụ xem một kho mã có thực hiện một thao tác hay không, rồi đối chiếu câu trả lời với mã thật. Mỗi kho có thể có nhiều phiên bản để so với chính nó.

## Cài đặt

Cần Python 3.11 trở lên và Git. Công cụ dùng vector cần Ollama có model `bge-m3`.

```console
python -m pip install -e ".[dev]"
python -m pytest -q
```

## Quy trình

| Bước | Lệnh hoặc việc làm | Kết quả lưu ở |
| --- | --- | --- |
| 1. Thu thập ứng viên | `python -m repo_evidence.corpus.candidates data/01-candidates/candidates.csv` | `data/01-candidates/` |
| 2. Chọn kho | Bốc mẫu rồi khóa danh sách, cần cột `repository` và `commit` | `data/02-selected/` |
| 3. Tải kho | `python -m repo_evidence.corpus.checkout data/02-selected/dev.csv` | `data/03-raw/` |
| 4. Gán nhãn | Hai người chấm độc lập, sau đó so hai phiếu bằng `python -m repo_evidence.corpus.labels PHIEU_1 PHIEU_2` | `data/04-labels/` |
| 5. Tạo phiên bản | `python -m repo_evidence.variants.build CA.json --manifest data/07-manifests/CA.json`, theo [mô tả một ca](data/README.md#một-ca) | `data/05-patches/`, `data/06-variants/` |
| 6. Lập manifest | Theo [định dạng dữ liệu](data/README.md) | `data/07-manifests/` |
| 7. Chạy công cụ | Xem lệnh bên dưới | `results/dev/`, `results/main/` |
| 8. Phân tích | Hàm trong `repo_evidence.analysis` | `results/analysis/` |

```console
python -m repo_evidence data/07-manifests/dev.json --tool neutral:TEN_MODEL --tool lines:TEN_MODEL --repeat 3 --temperature 0.7 --output results/dev/run-001.jsonl
```

| `--tool` | Cách trả lời |
| --- | --- |
| `bm25`, `embedding` | Có đoạn nào vượt ngưỡng hay không |
| `neutral:MODEL` | A. LLM đọc 5 đoạn tìm được, hỏi bình thường |
| `strict:MODEL` | B. Như A, nhắc thêm rằng tên và import chưa phải bằng chứng |
| `lines:MODEL` | C. Như A, rồi với mỗi đoạn được trích, che mọi tên do kho tự đặt và hỏi dòng nào thực hiện. Không có dòng nào thì chưa đủ bằng chứng |
| `agent:MODEL` | LLM tự liệt kê, tìm và đọc tệp trong kho, không có quyền nào khác |
| `oracle:MODEL` | Chỉ để chẩn đoán. LLM được đưa thẳng đoạn đã gán nhãn, trên bản `original` và `removed` |

Thứ tự câu hỏi được trộn theo `--seed`. Khi bị ngắt, chạy lại đúng lệnh đó và thêm `--resume`. Nhiệt độ 0 thường cho các lần chạy gần giống nhau. Mỗi câu trả lời thô được lưu kèm số token và thời gian.

Các đoạn mã được chia lại trong mỗi lần chạy. Vector được lưu trong `data/08-cache/`, nên đoạn không đổi giữa các phiên bản chỉ phải tính một lần.

## Cấu trúc mã

| Thư mục trong `src/repo_evidence/` | Nội dung |
| --- | --- |
| `operations/` | Sáu thao tác và bộ tìm vị trí của chúng trong Java, Python |
| `corpus/` | Thu thập, tải kho, đọc commit, đọc phiếu nhãn, kiểm tra manifest |
| `variants/` | Gỡ thao tác, che dấu hiệu, tạo bản đối chứng |
| `tools/` | Các công cụ được đo: BM25, vector, LLM đọc đoạn tìm được, agent đọc kho |
| `analysis/` | Kết quả theo kho, khoảng tin cậy, kiểm định, Kappa |

`tests/` chia theo cùng cấu trúc và tự tạo dữ liệu mẫu, không dùng dữ liệu nghiên cứu.

## Chưa có

- Nối phần đối sánh của web đang chạy.
- Chưa chạy thử `agent:` và `lines:` với model thật.

Xem thêm [cách nhận diện sáu thao tác](docs/operations.md) và [nguồn mã](docs/provenance.md).
