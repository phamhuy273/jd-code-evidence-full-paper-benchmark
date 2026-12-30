# Dữ liệu

Git chỉ giữ cây thư mục. Nội dung bên trong nằm trên máy, nên cần tự sao lưu, nhất là `04-labels/`.

| Thư mục | Lưu gì | Tạo lại được không |
| --- | --- | --- |
| `01-candidates/` | Danh sách kho tìm được | Kết quả tìm kiếm thay đổi theo thời gian, nên giữ bản gốc |
| `02-selected/` | Danh sách đã khóa: `dev.csv`, `main.csv`, `natural.csv` | Không sửa sau khi khóa |
| `03-raw/` | Kho gốc theo commit, tên dạng `chu__kho` | Tải lại được khi kho còn công khai |
| `04-labels/` | Phiếu của từng người chấm và bản đã phân xử | **Không** |
| `05-patches/` | Bản vá tạo ra từng phiên bản | Có, khi đã có mã tạo phiên bản |
| `06-variants/` | Kho đã sửa, mỗi phiên bản là một kho Git có một commit | Có, từ kho gốc và bản vá |
| `07-manifests/` | Câu hỏi và đáp án cho mỗi lần chạy | Có, từ nhãn |
| `08-cache/` | Vector đã tính | Có, xóa được |

Hai người chấm không mở thư mục của nhau và không xem `results/` trước khi nộp phiếu.

## Manifest

`checkout` tính từ `data/`. `present` phải khớp với việc có hay không có `evidence`. Số dòng bắt đầu từ 1.

```json
{"snapshots": [{
  "repository": "K1",
  "variant": "original",
  "checkout": "03-raw/chu__kho",
  "commit": "0123456789abcdef0123456789abcdef01234567",
  "questions": [{
    "operation": "jwt_sign",
    "present": true,
    "evidence": [{"path": "src/main/java/demo/Tokens.java", "start_line": 12, "end_line": 15}]
  }]
}]}
```

Các thao tác: `jwt_sign`, `jwt_verify`, `http_server`, `http_client`, `message_publish`, `message_consume`.
