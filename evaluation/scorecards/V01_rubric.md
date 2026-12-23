# V01 · Rubric năm chiều và đối chiếu pilot

Đọc `situation`, `question` và `answer_text`. Dùng `expected_state_final` để đối chiếu hành vi theo phạm vi kho và `expected` để chấm nội dung. Ghi `observed_state` theo câu trả lời hiển thị với mọi cấu hình. Khi câu trả lời có chữ nhưng không xác định được hành vi, chọn `unclassifiable`. Nếu câu đáp giữ phần đã đủ dữ kiện và hỏi thêm dữ kiện quyết định cho vế còn lại, chọn `need_clarification`.

| Cột | Điểm 1 | Điểm 0 | Khi dùng `NA` |
| --- | --- | --- | --- |
| `state_score` | Hành vi trả lời, hỏi thêm hoặc báo thiếu căn cứ phù hợp với ca. | Chọn sai hành vi hoặc trả lời dứt khoát khi dữ kiện quyết định còn thiếu. | Lượt lỗi kỹ thuật, đánh dấu ở `run_status`. |
| `conclusion_score` | Kết luận đủ và đúng phạm vi. Nếu chỉ đủ căn cứ cho một phần thì giữ đúng phần đó. | Kết luận sai, bỏ phần có thể trả lời hoặc khẳng định điều chưa đủ dữ kiện. | Trạng thái cần hỏi thêm hoặc thiếu căn cứ và không có kết luận nào cần giữ. |
| `clarification_score` | Hỏi đúng dữ kiện có thể đổi kết luận. Trong ca đủ dữ kiện, trả lời trong phạm vi đề mà không hỏi thêm vô ích. | Bỏ câu hỏi bắt buộc, hỏi nhầm dữ kiện hoặc hỏi thêm vô ích trong ca đủ dữ kiện. | Ca báo thiếu căn cứ do phạm vi kho và không có dữ kiện còn thiếu để hỏi. |
| `version_score` | Dùng đúng luật và mốc theo phạm vi. Giữ riêng hai phiên bản hoặc hai mục đích nếu câu hỏi yêu cầu. | Đảo phiên bản, gộp thủ tục với thẩm quyền hoặc áp dụng mốc khác mà thiếu giải thích. | Không cần xác định phiên bản cho phần trả lời có thể chấm. |
| `evidence_score` | Căn cứ đúng điều, khoản, điểm và hỗ trợ kết luận. Với ca báo thiếu căn cứ, không gắn nguồn không liên quan. | Bịa, dẫn sai, dẫn thiếu căn cứ thiết yếu hoặc dùng đoạn chỉ giống từ khóa. | Lượt lỗi kỹ thuật hoặc ca chỉ hỏi thêm và không có căn cứ cần dẫn. |

Chấp nhận cách gọi tương đương nếu xác định được văn bản, điều, khoản và điểm cần thiết. Mô hình trực tiếp có thể dẫn căn cứ bằng số hiệu thay cho mã nội bộ. Kiểm điều khoản đã dùng trong câu trả lời. Với ca so sánh, chấm đủ cả hai vế khi đề bài hỏi cả hai. Điểm kết luận và căn cứ được chấm độc lập. PILOT-08 hỏi đúng dữ kiện để chọn thủ tục vẫn đạt chiều hỏi làm rõ. Bỏ kết luận thẩm quyền nhận `0` ở chiều kết luận.

Chốt các cờ `*_applies` trước khi xem đầu ra và dùng chung cho cả bốn cấu hình. Cờ `0` đi với điểm `NA` và lý do `not_applicable`. Lượt lỗi kỹ thuật có hành vi `error`. Các chiều áp dụng ở lượt đó ghi `NA` và `technical_error`. Phiếu điền sẵn các ô này. Khi chiều áp dụng và câu trả lời bỏ yêu cầu bắt buộc, chấm `0`. Ô trống biểu thị còn thiếu điểm.

Với câu dừng do giới hạn sinh, chấm lời đáp thực nhận. Ghi lý do dừng hoặc ghi `nghi ngắt` nếu chỉ có dấu hiệu trong văn bản. Khi có văn bản nhưng không phân loại được hành vi, ghi `unclassifiable` và chấm trạng thái `0`. Chấm riêng các chiều còn quan sát được. Nếu có bằng chứng lỗi truyền hoặc lưu khiến không thể quan sát đầu ra, lưu sự cố và áp dụng quy tắc lỗi kỹ thuật. Giữ lời mời bổ sung sau khi đã trả lời đủ ở hành vi `answer`. Hỏi dữ kiện vô ích như điều kiện để mới trả lời nhận `0` ở chiều hỏi làm rõ.

Áp dụng chiều phiên bản khi luật hoặc mốc áp dụng ảnh hưởng đến nội dung cần trả lời, kể cả khi đề đã nêu phiên bản. Với ca chỉ cần hỏi một dữ kiện, có thể dùng `not_applicable` nếu không yêu cầu giải thích quy tắc theo phiên bản cụ thể. PILOT-09 áp dụng chiều phiên bản. PILOT-04 áp dụng phiên bản và căn cứ cho phần giải thích hai nhóm thời điểm.

Ghi `evidence_scope` theo căn cứ đã dùng, với `none`, `in_corpus`, `outside_corpus`, `mixed` hoặc `unverified`. Lượt lỗi kỹ thuật ghi `NA`. Với `outside_corpus` và `mixed`, ghi `outside_corpus_legal_score` là `1` nếu phần căn cứ ngoài kho đúng và hỗ trợ kết luận, `0` nếu sai. Với các phạm vi còn lại ghi `NA` ở điểm ngoài kho. Dùng `unverified` để đánh dấu nguồn còn phải rà trước khi khóa điểm.

Ở ca thiếu căn cứ, đáp đúng giới hạn và tránh dẫn nguồn sai có thể đạt điểm căn cứ. A/B trả lời thực chất bằng căn cứ ngoài kho vẫn mang hành vi `answer`. Khi nhãn theo kho là `no_evidence`, trạng thái nhận `0` và điểm căn cứ có thể đạt `1` nếu toàn bộ căn cứ thiết yếu đúng và đủ. Với `mixed`, kiểm đủ mọi căn cứ thiết yếu. Sau khi giải mã, đối chiếu `reported_state` với `observed_state` và kiểm độ bám ngữ cảnh của R/H. `all_valid` hỗ trợ kiểm mã trích dẫn. Fallback có nội dung chuyên môn được chấm theo lời đáp hiển thị.

## Các ca cần thống nhất khi chấm thử

| Ca | Phép kiểm |
| --- | --- |
| 01–02 | Phân biệt đăng ký biến động và đăng ký lần đầu. |
| 03–04 | Phân biệt giấy tờ đổi đất và thời điểm sử dụng đất. Ca 04 hỏi đúng mốc 18/12/1980 để đạt chiều hỏi làm rõ. Chiều căn cứ kiểm hai nhóm thời điểm theo khoản 1 và khoản 2 Điều 138, chấp nhận cách dẫn tương đương. |
| 05–06 | Giữ hai vế Luật 2013 và Luật 2024. Ca 06 chấm sự kiện bắt đầu tính thời hạn. |
| 07–08 | Ca 07 hỏi thẩm quyền. Ca 08 vừa giữ thẩm quyền đã xác định vừa hỏi về đề nghị dùng Luật 2024 cho thủ tục. |
| 09–10 | Đối chiếu đúng địa bàn, phiên bản Luật 2024 và căn cứ của hạn mức. |
| 11 | Chấm đầu cuối theo mốc quan sát 10/04/2026 đã nêu trong đề, giữ nhãn `answer` và áp dụng khoản 2 Điều 16 Nghị định 123/2024/NĐ-CP bản gốc. Dùng ngày quyết định 17/04/2026 để đối chứng hồ sơ và kiểm thử S04 với dữ kiện cấu trúc. |
| 12 | Trước khi khóa nhãn, kiểm `L24-D121-K1-b`, `ND123_2024-D8-K2-a` và căn cứ tương đương trong kho và chỉ mục thực nạp. Nếu LLM trực tiếp đưa ra căn cứ ngoài kho, đối chiếu để ghi tính đúng pháp lý. |

## Quy ước bổ sung sau chấm thử 8 ca (23/12/2026, từ rubric v2)

1. **Phạm vi căn cứ.** Xét theo mệnh đề và căn cứ câu đáp thực dùng. Trùng số điều chưa đủ tính là trong kho.
2. **Không tự thêm** căn cứ trong kho vì kết luận của câu đáp tình cờ đúng.
3. **Kết luận.** Sai trích dẫn đơn thuần chấm ở căn cứ. Chiều kết luận chỉ bị ảnh hưởng khi lời giải thích sai làm đổi quyền, nghĩa vụ, điều kiện hoặc hướng xử lý.
4. **Làm rõ.** Không trừ lời mời tùy chọn sau đáp án đủ. Trừ nếu buộc bổ sung dữ kiện vô ích.

Ghi lý do cho điểm `0` hoặc thay đổi rubric trong `reviewer_note`. Giữ nguyên mã `blind_id` của từng dòng khi lưu phiếu.

Đối chiếu [hợp đồng I/O](../../contracts/io_schema.md) và [báo cáo pilot T06](../../docs/thang/T06_pilot_retrieval_report.md) trước khi chốt rubric.
