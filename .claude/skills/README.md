# Skill nghiên cứu dùng trong repo

Claude Code tự nạp các skill này khi mở repo. Đây là mã của bên thứ ba, giấy phép MIT, chép từ đúng commit ghi bên dưới và chỉ sửa ở mục "Khác bản gốc". Mỗi thư mục giữ tệp giấy phép gốc.

| Skill | Dùng khi | Nguồn |
| --- | --- | --- |
| `experimental-design` | Thiết kế thí nghiệm, bốc mẫu, chia khối, tránh lặp giả | [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills) `cf1d86a151032053f89089b79f24642240b754cb` |
| `statistical-analysis` | Chọn kiểm định, cỡ ảnh hưởng, khoảng tin cậy, cách báo cáo | như trên |
| `citation-management` | Tìm bài, lấy BibTeX từ DOI hoặc arXiv, kiểm tra tài liệu tham khảo | như trên |
| `research-paper-writing` | Viết, sửa từng phần của bài và tự phản biện trước khi nộp | [Master-cai/Research-Paper-Writing-Skills](https://github.com/Master-cai/Research-Paper-Writing-Skills) `77e7c2c1ba06f7d71844873147665437a03aac1b` |

## Khác bản gốc

- Bỏ mục "Citing Scientific Agent Skills" trong ba skill của K-Dense, vì mục này bảo Claude tự thêm bài của K-Dense vào tài liệu tham khảo.
- Bỏ `agents/openai.yaml` của `research-paper-writing`, tệp này chỉ dành cho Codex.

## Lưu ý

- Quy định của hội nghị và kế hoạch nghiên cứu được ưu tiên hơn lời khuyên chung trong skill.
- `research-paper-writing` viết theo kiểu bài ML/CV/NLP. Với bài thực nghiệm kỹ nghệ phần mềm, không cần ép theo khuôn "phương pháp mới hơn baseline".
- `citation-management` cần gói `requests` và mạng tới Crossref, OpenAlex, arXiv, DataCite, doi.org. Không dùng `--use-proxy` của `search_google_scholar.py`, vì tùy chọn này đi qua proxy miễn phí không rõ chủ.
- Cài thư viện thống kê trong môi trường ảo riêng như hướng dẫn của từng skill, không trộn vào môi trường của benchmark.
- Khi cập nhật, đọc lại phần thay đổi rồi mới đổi commit ở bảng trên.
