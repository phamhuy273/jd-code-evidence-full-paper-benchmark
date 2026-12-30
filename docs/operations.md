# Nhận diện sáu thao tác

`repo_evidence.operations.locate(files, operation)` liệt kê vị trí để người chấm kiểm lại. Đây không phải đáp án. Người chấm chỉ xem danh sách này sau khi đã nộp phiếu độc lập.

- **Java** đọc cây cú pháp. Một lời gọi chỉ được tính khi đối tượng gọi có kiểu import từ thư viện hỗ trợ.
- **Python** lần tên từ import qua phép gán, chú thích kiểu, `with` và `self`.
- Mã kiểm thử, token không ký và builder dở dang không được tính. Giải mã JWT không kiểm tra chữ ký không phải là xác minh.

## Giới hạn đã biết

- Chỉ xét trong một tệp, nên bỏ sót hàm bọc và đối tượng tạo ở tệp khác.
- Java: bỏ sót controller chỉ có annotation ở interface. `jwt.parse(token)` của jjwt không được tính.
- Python: bỏ sót view Django thường và tệp dùng cú pháp Python 2.
- Chưa chạy trên kho nào của nghiên cứu.
