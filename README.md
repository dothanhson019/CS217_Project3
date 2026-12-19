# CS217 Project 3 · Hồ sơ S05 của Sơn

Bản làm việc ngày 15/12/2026 cập nhật hồ sơ ngày 14/12/2026. Sơn chuẩn bị 12 pilot phát triển và 40 ứng viên giữ riêng để cùng Việt rà chéo theo S05/V03. Bản tổng hợp 52 ca đã đối chiếu 17 ca gốc và cập nhật Lô 3 Vòng 2.

| Vị trí từ gốc dự án | Nội dung |
| --- | --- |
| `data/cases/batches/son/pilot12.jsonl` | 12 pilot phát triển, dùng nguyên bản trong ZIP gốc. |
| `data/cases/holdout_private/son/holdout40_draft.jsonl` | 40 ứng viên giữ riêng, mỗi lô 10 ca. `review.selection_status` là `candidate`. |
| `data/cases/holdout_private/son/review/` | Bản tổng hợp 52 ca theo bảy phần, Word 17 ca gốc và bản đối chiếu hai phương án Lô 3 Vòng 2. |
| `contracts/io_schema.md` và `legal/tests/` | Hợp đồng I/O và bộ hồi quy pháp lý S04. |
| `data/legal/` | Kho S02 sau 03A có 55 đoạn trong `clauses.jsonl`. ZIP gốc có 15 đoạn. Bước 03B đã đối chiếu ID của 40 ca với kho 55 đoạn. |

Giữ `data/cases/holdout_private/` ngoài Git. Khi đánh giá đầu cuối, lấy `situation` và `question` làm đầu vào, ghép kết quả bằng `case_id`. Giữ `expected`, `review` và đối chứng ở phía chấm. Với phép kiểm trực tiếp S04, ánh xạ dữ kiện theo hợp đồng I/O.

## Kiểm hồi quy S04

Từ thư mục gốc, dùng lệnh tương ứng với môi trường.

```bash
python3 -B -m unittest discover -s legal/tests -p "test_*.py" -v
```

```powershell
py -3 -B -m unittest discover -s legal/tests -p "test_*.py" -v
```

Bản đóng gói ban đầu đạt 44/44 kiểm thử ở Phiên 07. Mốc bàn giao S04 sau các bước 04A–04D đạt **144/144**. Bộ kiểm có bài chạy các nhánh của 11 pilot qua `resolve_case`. Nhãn của PILOT-12 còn phụ thuộc chỉ mục thực nạp.

Kiểm trực tiếp S04 dùng dữ kiện có cấu trúc. Đánh giá đầu cuối còn phải kiểm bước trích xuất dữ kiện, truy xuất và cấu hình chấm. Bốn ca giữ riêng có nhãn phụ thuộc kho cùng PILOT-12 vẫn chờ xác minh chỉ mục thực nạp (`pending_actual_index`).

## Sau khi Sơn duyệt

1. Thắng nhận bộ kỹ thuật và 12 pilot để ghép T05. Thông tin bàn giao gồm phiên bản mã, cấu hình, đường dẫn hoặc ID chỉ mục và manifest hoặc log dựng kho.
2. Theo [Sheet 2, S05 và V03](https://docs.google.com/spreadsheets/d/1ZhWnc6X6q-kigzi61NsM3SD9bdCaI3tozm9gUYUuM50/edit#gid=917060691), Việt nhận riêng đủ 40 ca của Sơn để rà chéo. Tập phát triển gồm 12 pilot của Sơn và 18 ca của Việt. Tập giữ riêng gồm 40 ca của Sơn và 30 ca của Việt. Việt quản lý 100 ca, đối chiếu nhóm vụ việc trước khi khóa 30 ca phát triển và 70 ca giữ riêng. Mỗi nhóm vụ việc chỉ thuộc một tập. Đầu ra V03 gồm `dev.jsonl`, `split_manifest.json`, bộ giữ riêng và biên bản rà soát.
3. Việt kiểm đầu cuối V04, gồm trường làm rõ, ánh xạ căn cứ, điều kiện của nhãn theo kho và tiêu chí cho câu hỏi hai nhánh thủ tục. Sau khi khóa mã, kho, cấu hình và phân tập, thực hiện V05/S06 theo plan.

Khi lập biên bản V03, ghi rõ 40 ca của Sơn đã được dùng để rà và cải thiện S04. Sơn và Việt cần thống nhất cách phản ánh việc này trong kết quả đánh giá trước khi khóa bộ chấm.
