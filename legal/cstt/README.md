# Nhóm 2 — CSTT đăng ký đất đai và cấp GCN (TH2, CS217)

## 1. Phạm vi

Bộ tri thức minh họa việc thiết kế CSTT từ Chương X, Điều 128–152 của **bản gốc Luật 31/2024/QH15** và nhánh phân loại đất trồng lúa tại Điều 4 khoản 1 điểm a **bản gốc Nghị định 102/2024/NĐ-CP**. Luật 45/2013/QH13 chỉ dùng đối chiếu lịch sử trong `comparisons.json`. Profile đang thực thi là `L24_ORIGINAL`; không phải bộ pháp luật đã cập nhật hiện hành. Không có nội dung hoặc nguồn Nghị định 101 trong bộ dữ liệu.

Các ca là **giả định kiểm thử**, không phải hồ sơ của người thật. Chương trình nhận diện một số nghĩa vụ, hình thức, nhánh xem xét, trường hợp loại trừ và điều kiện riêng lẻ; không quyết định đầy đủ việc cấp GCN. P01 là quy trình xử lý thông tin của chương trình, không phải thủ tục hành chính.

## 2. Chạy nhanh

Cần Python 3.10 trở lên. Chương trình chỉ dùng thư viện chuẩn, không cần `pip install`.

1. Giải nén ZIP và mở Terminal/PowerShell trong thư mục `cstt`.
2. Chạy lần lượt (trên Windows có thể thay `python` bằng `py`):

```bash
python main.py validate
python main.py audit
python main.py demo C03
python main.py query QA15
python main.py search "đăng ký đất đai"
python tests/run_checks.py
```

- `validate`: đọc JSON UTF-8, kiểm tra mã, nguồn, kiểu, miền giá trị, tham chiếu, thuộc tính luật, phân cấp và profile.
- `audit`: tìm luật trùng cấu trúc và đồ thị phụ thuộc luật. Cùng kết luận chưa đủ để gọi là luật thừa.
- `demo C03`: ca chủ thể phải đăng ký nhưng thửa đang có tranh chấp đã được xác minh. R01 và R07 cùng áp dụng; R20 giải thích hai kết luận cùng tồn tại.
- `query QA15`: câu trả lời về nghĩa vụ đăng ký và tranh chấp, có căn cứ và ca C03 suy diễn đi kèm.
- `search`: xếp hạng tối đa 5 câu hỏi theo số từ trùng sau chuẩn hóa dấu; không phải tìm kiếm ngữ nghĩa.
- `tests/run_checks.py`: 19 kiểm tra kỹ thuật, 28 ca và độ phủ kích hoạt 20/20 luật. Ghi lại `validation_results.json`, `design_audit.json`.

Các lệnh xuất JSON với mã `R`, dữ kiện, kết luận và nguồn. Tên thuộc tính dùng tiếng Anh để thống nhất dữ liệu; `title`, `description`, `interpretation` và `answer` giải thích bằng tiếng Việt. Đọc bảng luật trong báo cáo để hiểu ý nghĩa từng kết luận.

## 3. Cấu trúc thư mục và số lượng

| File | Vai trò | Số bản ghi |
|---|---|---:|
| `data/concepts.json` | Frame khái niệm, slot, facet, kiểu và ràng buộc | 16 |
| `data/hierarchy.json` | Phân cấp is-a và kế thừa slot | 4 |
| `data/relations.json` | Quan hệ có hướng và chữ ký kiểu | 16 |
| `data/regulations.json` | Quy định tóm lược có căn cứ | 18 |
| `data/rules.json` | Điều kiện AND/OR, biến h, kết luận và nguồn | 20 |
| `data/procedures.json` | P01, quy trình tư vấn kỹ thuật | 1 |
| `data/sources.json` | Đúng ba văn bản, ngày, số trang PDF, SHA-256 | 3 |
| `data/cases.json` | Dữ kiện giả định, kết quả mong đợi/cấm/chưa biết | 28 |
| `data/queries.json` | QA01–QA19, câu trả lời và truy nguồn | 19 |
| `data/coverage.json` | Phạm vi theo từng Điều 128–152 | 25 |
| `data/comparisons.json` | Đối chiếu 2013/2024, tách tập luật thực thi | 3 |
| `data/revision_map.json` | Những điều chỉnh khi kế thừa TH1 | 9 |
| `data/manifest.json` | Phiên bản, thống kê, quy ước và phạm vi | 1 đối tượng |
| `engine.py` | Đọc/kiểm tra, kế thừa, so khớp, bao đóng, giải thích | — |
| `main.py` | Giao diện dòng lệnh | — |
| `tests/run_checks.py` | Kiểm tra kỹ thuật và ca giả định | — |
| `validation_results.json` | Kết quả chạy đã tạo; có thể tái tạo | — |
| `design_audit.json` | Kết quả kiểm tra cấu trúc luật | — |
| `requirements_checklist.md` | Đối chiếu yêu cầu với báo cáo và file CSTT | — |

S04, S05 được chuyển từ quan hệ TH1 sang file phân cấp. K10 là hồ sơ tình huống kỹ thuật; K09 vẫn là hồ sơ địa chính. W01 được thay bằng P01. Các câu QA09–QA11 được thay để phù hợp phạm vi nguồn. Mã `QD` trong JSON tương ứng ký hiệu QĐ trong báo cáo.

## 4. Quy ước suy diễn

- Mọi luật đang dùng biến `h: K10`. `h.parcel_ref.disputed` đọc thuộc tính tranh chấp của đúng thửa mà hồ sơ h tham chiếu. Không so khớp dữ kiện bằng cách tìm bất kỳ đối tượng nào trong ca.
- Mã đối tượng chỉ có ý nghĩa trong một ca; tham chiếu ngoài ca bị chặn. C28 còn thử hai hồ sơ trong cùng ca để chặn việc ghép điều kiện của hai hồ sơ khác nhau.
- `null` hoặc không có trường = **chưa biết**; `false` là sai đã được xác định. Không có kết luận suy ra cũng không có nghĩa kết luận đó sai.
- `all` là AND, `any` là OR. AND có phần sai thì sai; OR có phần đúng thì đúng; các tổ hợp chưa quyết định được giữ chưa biết. Luật chỉ kích hoạt khi điều kiện đúng.
- `eq`: bằng cùng kiểu; `in`: thuộc danh sách; `lt`/`ge`: nhỏ hơn/lớn hơn hoặc bằng; `known`: trường đã biết; `length_ge`: độ dài danh sách tối thiểu. Ngày đúng ISO `YYYY-MM-DD` mới được so sánh.
- Bộ suy diễn tiến bổ sung kết luận đến khi không có kết luận mới. Mỗi cặp luật–gán biến kích hoạt tối đa một lần. Kết luận trùng gộp theo hồ sơ, vị từ và giá trị, giữ các lý do.
- Hai giá trị khác nhau của một kết luận đơn trị trên cùng hồ sơ được báo xung đột. `exclusion_ground` cho phép nhiều căn cứ loại trừ. Hai vị từ khác nhau như nghĩa vụ đăng ký và không cấp GCN không mặc nhiên xung đột.
- `registration_period_days=30` lưu thời lượng của nhánh đổi tên đã đặc tả; không tính ngày đến hạn, ngày nghỉ hoặc mở rộng cho mọi biến động. Ca thế chấp C05 kiểm tra không sinh kết luận 30 ngày.
- `focus_rules` chọn luật để báo trường cần bổ sung; chương trình không tự hỏi, không tự xác minh giấy tờ, tranh chấp hay hạn mức địa phương.

## 5. Thêm và cập nhật dữ liệu

1. Sao lưu thư mục, sửa JSON bằng trình soạn thảo hỗ trợ UTF-8. JSON dùng `true`, `false`, `null`, không dùng chú thích `//` hoặc dấu ba chấm.
2. Khai báo khái niệm/slot trước khi luật sử dụng; tạo nguồn và căn cứ chính xác. Thêm mã duy nhất và sửa `manifest.counts` khi tăng số bản ghi.
3. Giữ dữ kiện trong `cases.json`, tri thức chung trong các file khác. Mỗi K10 phải có `subject_ref`, `parcel_ref`; các tham chiếu phải trỏ tới đối tượng đúng kiểu trong cùng ca.
4. Muốn thêm ca: sao chép cấu trúc C03, đổi mã ca và mã tất cả đối tượng, cập nhật tham chiếu. `expected` chứa kết luận phải xuất hiện; `forbidden` chứa kết luận không được xuất hiện; `expected_unknown_rules` chứa mã luật phải giữ chưa biết.
5. Chạy lại `validate`, `audit`, kiểm thử và ca bị ảnh hưởng. Không đổi nguồn của nội dung chưa có căn cứ để làm cho kiểm tra qua.

## 6. Nguồn và giới hạn

`source_refs.pdf_page` là số trang của PDF, bắt đầu từ 1, không phải số điều hoặc số trang in. Ba PDF pháp luật không được chép vào ZIP; `sources.json` ghi đúng tên file gốc, số trang và SHA-256 để đối chiếu với bộ tài liệu đã dùng.

`coverage.json` phân biệt chỉ mục, tra cứu có cấu trúc và nhánh thực thi một phần; không tuyên bố mọi khoản của Điều 128–152 đã được tự động hóa. Chương trình chưa xử lý đầy đủ các nhánh đặc thù tại Điều 139–145, 150, các trường hợp loại trừ khác, thu hồi và hủy GCN. Tình trạng địa phương và điều kiện pháp lý đầu vào vẫn cần được người có chuyên môn xác minh.

Kiểm tra trùng luật hiện chỉ so sánh cấu trúc chuẩn hóa của điều kiện/kết luận; không phải chứng minh mọi luật thừa theo logic. Dữ kiện OR có thể hiện cả nhánh không đóng góp trong vết đầu vào; căn cứ và luật áp dụng vẫn giữ nguyên. Kết quả 19/19, 28/28 và 20/20 phản ánh phần mềm trên ca đã thiết kế, không phải tỷ lệ đúng pháp lý trên hồ sơ thực tế.

**Danh mục pháp lý:**

[1] Quốc hội (2024). Luật Đất đai số 31/2024/QH15, ngày 18/01/2024.

[2] Quốc hội (2013). Luật Đất đai số 45/2013/QH13, ngày 29/11/2013.

[3] Chính phủ (2024). Nghị định số 102/2024/NĐ-CP, ngày 30/07/2024, quy định chi tiết thi hành một số điều của Luật Đất đai.
