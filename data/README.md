# Dữ liệu

Git chỉ giữ cây thư mục. Nội dung bên trong nằm trên máy, nên cần tự sao lưu, nhất là `04-labels/`.

| Thư mục | Lưu gì | Tạo lại được không |
| --- | --- | --- |
| `01-candidates/` | Danh sách kho tìm được | Kết quả tìm kiếm thay đổi theo thời gian, nên giữ bản gốc |
| `02-selected/` | Danh sách đã khóa: `dev.csv`, `main.csv`, `natural.csv` | Không sửa sau khi khóa |
| `03-raw/` | Kho gốc theo commit, tên dạng `chu__kho` | Tải lại được khi kho còn công khai |
| `04-labels/` | Phiếu của từng người chấm và bản đã phân xử | **Không** |
| `05-patches/` | Bản vá của từng phiên bản và `report.json` | Có, từ tệp mô tả ca |
| `06-variants/` | Kho đã sửa, mỗi phiên bản là một kho Git có một commit | Có, từ kho gốc và bản vá |
| `07-manifests/` | Câu hỏi và đáp án cho mỗi lần chạy | Có, từ nhãn |
| `08-cache/` | Vector đã tính | Có, xóa được |

Hai người chấm không mở thư mục của nhau và không xem `results/` trước khi nộp phiếu.

## Một ca

Một ca là một kho cộng một thao tác có trong kho đó. `checkout` tính từ `03-raw/`, `evidence` lấy từ nhãn cuối của hai người chấm.

```json
{
  "repository": "K1",
  "checkout": "chu__kho",
  "commit": "0123456789abcdef0123456789abcdef01234567",
  "operation": "jwt_sign",
  "evidence": [{"path": "src/main/java/demo/Tokens.java", "start_line": 12, "end_line": 15}],
  "manual": [{"path": "src/main/java/demo/Tokens.java", "old": "mã cũ", "new": "mã thay thế"}],
  "manual_opposite": [],
  "reviewed": ["web/"],
  "keep": []
}
```

Bốn trường cuối không bắt buộc:

- `manual`: chỗ công cụ không tự gỡ được. `old` phải xuất hiện đúng một lần trong tệp.
- `manual_opposite`: tương tự, cho thao tác đối nghịch và phần còn dùng thư viện ở các bản tắt T. Áp dụng sau khi thao tác chính đã được gỡ.
- `reviewed`: tệp Kotlin, JavaScript, TypeScript, Python 2 mà người làm đã đọc và xác nhận không còn thao tác. Thiếu thì lệnh dừng và liệt kê. Tên kết thúc bằng `/` là cả thư mục.
- `keep`: tên không được đổi khi che.

| Phiên bản | Thao tác | Dấu hiệu bị tắt |
| --- | --- | --- |
| `original` | Còn | Không |
| `removed` | Gỡ | Không |
| `masked` | Còn | N, D |
| `removed_n`, `_d`, `_t`, `_nd`, `_nt`, `_dt`, `_ndt` | Gỡ | Theo chữ cái trong tên |
| `control` | Còn | Không. Xóa mã không liên quan, cỡ gần bằng phần đã gỡ |
| `control_mask` | Còn | Không. Đổi tên và bỏ dòng tài liệu không liên quan |

N là tên và chú thích. D là tài liệu. T là thư viện khai báo, cấu hình và thao tác đối nghịch.

`report.json` ghi số dấu hiệu còn lại, số dòng và số tệp đã sửa của từng bản, các tệp bị bỏ ra và lý do. Mã kiểm thử không có trong bất kỳ bản nào. Chuỗi ký tự trong mã không bị sửa, chỉ được đếm ở mục `text`. `traces_left` là những chỗ mã còn dùng thư viện ở các bản tắt T; các bản này chưa sạch và thường không biên dịch được cho tới khi có `manual_opposite`.

## Manifest

`checkout` tính từ `data/`. `cues` là các dấu hiệu kho vốn có, `places` là chỗ đưa cho `oracle:` xem. Hai trường này do lệnh tạo phiên bản ghi, có thể bỏ trống. `present` phải khớp với việc có hay không có `evidence`. Số dòng bắt đầu từ 1.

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
