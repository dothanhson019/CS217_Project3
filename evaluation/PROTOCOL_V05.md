# Protocol V05 · Đánh giá chính thức (bản dự thảo chờ Sơn duyệt)

| Hệ | Runner | Cấu hình sinh |
| --- | --- | --- |
| A | `llm_a` | Gemini `gemini-3.5-flash-lite`, temperature 0, 2048 token |
| B | `llm_b` | Groq `openai/gpt-oss-120b`, 6144 token (gồm token suy luận), temperature không truyền |
| R | `basic_rag` | Như A, hybrid top 5 trực tiếp, không S04, không ghim |
| H | `full` | Pipeline đầy đủ, Gemini cho router và tổng hợp, cùng chỉ mục nền với R |

Trần sinh của B khác A/R/H. Không coi ngân sách token là bằng nhau.

- Timeout 120 giây. Cách nhau 10 giây giữa các lần bắt đầu lượt (giới hạn token mỗi phút của Groq), chờ 30 giây trước retry. Không đổi giữa lô.
- Thử lại tối đa một lần ở tầng runner với timeout hoặc HTTP 408, 429, 500, 502, 503, 504. Lưu cả hai lần, chọn lần hợp lệ đầu tiên. Không retry vì điểm kém hoặc bị giới hạn sinh.
- 70 ca giữ riêng x 4 hệ = 280 cặp. Một máy điều phối, một lô. Không bật `--offline-full`.
- Cờ áp dụng khóa trước khi xem đầu ra, dùng chung bốn hệ.
- Mỗi chiều `100 * n1 / (n1 + n0)`, mẫu số 0 ghi NA. RQ1 so R với A trên phần giao chấm được. RQ2 so H với A/B/R. Đúng đầy đủ tính trên mọi ca nhãn `answer` đã khóa: kết luận 1 và mọi chiều phiên bản, căn cứ có áp dụng đều 1. RQ3 đối chiếu hành vi thực nhận với nhãn khóa. Báo mẫu số, lỗi, NA, fallback riêng.
- Recall@5: chưa đo (chưa có trace top 5 trước ghim của H và chưa khóa tập ID thiết yếu).
- Sơn chấm 120 đầu ra của 30 ca Việt, Việt chấm 160 đầu ra của 40 ca Sơn. Giải mã chỉ sau khi hai phiếu đã nộp, xác nhận SHA và Sơn duyệt.
