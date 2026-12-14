# CS217 Project 3 · Gói S05 để Sơn duyệt

Gói ngày 14/12/2026 gồm 12 pilot phát triển đã có trong cây dự án và 40 ứng viên giữ riêng của Sơn. Hồ sơ đọc dùng bản tổng hợp 52 ca cập nhật sau khi đối chiếu 17 ca gốc và chốt Lô 3 Vòng 2.

| Vị trí từ gốc dự án | Nội dung |
| --- | --- |
| `data/cases/batches/son/pilot12.jsonl` | 12 pilot phát triển, dùng nguyên bản trong ZIP gốc. |
| `data/cases/holdout_private/son/holdout40_draft.jsonl` | 40 ứng viên giữ riêng, mỗi lô 10 ca. `review.selection_status` là `candidate`. |
| `data/cases/holdout_private/son/review/` | Bản tổng hợp 52 ca theo bảy phần, Word 17 ca gốc và bản đối chiếu hai phương án Lô 3 Vòng 2. |
| `contracts/io_schema.md` và `legal/tests/` | Hợp đồng I/O và bộ hồi quy pháp lý S04. |
| `data/legal/` | Danh mục nguồn, phiên bản và 15 đoạn tham chiếu trong ZIP gốc, dùng kiểm ánh xạ căn cứ. |

Giữ `data/cases/holdout_private/` ngoài Git. Khi đánh giá đầu cuối, lấy `situation` và `question` làm đầu vào, ghép kết quả bằng `case_id`. Giữ `expected`, `review` và đối chứng ở phía chấm. Với phép kiểm trực tiếp S04, ánh xạ dữ kiện theo hợp đồng I/O.

## Kiểm hồi quy S04

Từ thư mục gốc, dùng lệnh tương ứng với môi trường.

```bash
python3 -B -m unittest discover -s legal/tests -p "test_*.py" -v
```

```powershell
py -3 -B -m unittest discover -s legal/tests -p "test_*.py" -v
```

Lượt chạy trên bản đóng gói đạt 44/44, bằng mốc Phiên 07. Bộ kiểm có bài chạy các nhánh của 11 pilot qua `resolve_case`. Ca pilot còn lại có kiểm đề và đối chứng, còn nhãn theo kho cần xác minh trên chỉ mục thực nạp. Kết quả hồi quy phục vụ nghiệm thu mô-đun pháp lý. Kiểm tích hợp RAG, chỉ mục và cấu hình chấm là các bước tiếp theo.

## Sau khi Sơn duyệt

1. Thắng nhận bộ kỹ thuật và 12 pilot để ghép T05. Thông tin bàn giao gồm phiên bản mã, cấu hình, đường dẫn hoặc ID chỉ mục và manifest hoặc log dựng kho.
2. Việt nhận hồ sơ giữ riêng để cùng Sơn rà S05/V03. Chọn 35 trong 40 ca của Sơn, giữ 5 ca dự phòng, rồi gộp với 35 ca của Việt. Bổ sung ca phát triển theo plan để đủ 30. `dev.jsonl`, `split_manifest.json` và 70 ca giữ riêng là các đầu ra sau V03.
3. Việt kiểm đầu cuối V04, gồm trường làm rõ, ánh xạ căn cứ, điều kiện của nhãn theo kho và tiêu chí cho câu hỏi hai nhánh thủ tục. Sau khi khóa mã, kho, cấu hình và phân tập, thực hiện V05/S06 theo plan.
