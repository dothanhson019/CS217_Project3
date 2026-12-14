# Đối chiếu yêu cầu TH2 với báo cáo và bộ CSTT

| Nội dung | Vị trí trong báo cáo | Sản phẩm / bằng chứng |
|---|---|---|
| Bài toán, người dùng, mục tiêu và phạm vi | Chương I, trang 3 | `manifest.json`, `sources.json` |
| Kế thừa và điều chỉnh tri thức TH1 | Mục 1.2, trang 3 | `revision_map.json`; đúng 19 câu hỏi |
| 1. Phân tích thành phần tri thức | Chương II, trang 4–6 | `concepts.json`, `regulations.json`, `cases.json`; Bảng 2–4 |
| Khái niệm, vai trò, đối tượng, slot/facet | Mục 2.1–2.2, trang 4–5 | 16 frame; kiểu, enum, nullable, reference, đơn vị và giới hạn |
| Phạm vi nguồn và mức bao phủ | Mục 1.1 và 2.3, trang 3, 6 | Đúng 3 nguồn; 25 điều trong `coverage.json` |
| 2. Xác định mối liên hệ | Chương III, trang 7–8 | `hierarchy.json`, `relations.json`; Bảng 5–6, Hình 1 |
| Hướng, số đối số, miền và đích | Mục 3.2, trang 8 | 16 quan hệ có arity=2; không gán tính chất thiếu căn cứ |
| 3. Mô hình biểu diễn tri thức | Chương IV, trang 9–10 | KB=(C,H,Rel,Rules); ánh xạ file và 20 luật |
| Suy diễn ba trạng thái, ngoại lệ, cùng hồ sơ | Chương IV và mục 5.2 | `engine.py`, C20/C21/C28; không sinh kết luận đủ điều kiện cấp toàn diện |
| Bao đóng, luật trùng, xung đột và chu trình | Mục 4.2 và Chương VI | `main.py audit`; `design_audit.json`; kiểm thử đột biến kỹ thuật |
| 4. Tổ chức CSTT cụ thể trên máy | Chương V, trang 11–13 | JSON UTF-8; Python thư viện chuẩn; README và ZIP thực tế |
| JSON đủ và thống nhất với báo cáo | Mục 5.2, trang 12 | Ví dụ đối tượng C03 và bản ghi R07 khớp file dữ liệu |
| Quy trình kỹ thuật, không gán thành thủ tục hành chính | Mục 5.3, trang 13 | P01 trong `procedures.json`; Hình 3 |
| Đối chiếu 2013/2024, không trộn luật cũ | Mục 5.3, trang 13 | `comparisons.json`; bộ kiểm tra chặn L13 trong luật thực thi |
| Kiểm tra có kết quả thực chạy | Chương VI, trang 14 | 19/19 kiểm tra kỹ thuật, 28/28 ca, kích hoạt 20/20 luật |
| Phong cách của báo cáo TH1 | Toàn báo cáo | Letter 612×792 pt; Times New Roman; bảng xám; header; trang tự động, bìa không số |
| Độ dài và mục lục | Trang 1–14 | 14 trang gồm bìa, mục lục và tài liệu tham khảo; liên kết và số trang mục lục |
| Tài liệu tham khảo | Trang 14 | Đúng ba mục pháp luật [1]–[3]; không thêm slide, ảnh đề hoặc TH1 |
| Sản phẩm nộp | Ba file riêng | `Nhom2_BT2.docx`, `Nhom2_BT2.pdf`, `Nhom2_CSTT_BT2.zip` |

Các kết quả phần mềm phản ánh dữ liệu giả định và nhánh đã đặc tả; không phải chứng nhận đúng pháp lý trên toàn miền hoặc pháp luật hiện hành.
