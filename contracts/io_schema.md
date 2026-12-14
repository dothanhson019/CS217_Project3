# Hợp đồng I/O pháp lý · CS217 Project 3

## Phạm vi S01

Đề Project 3 ở trang PDF 2–3 yêu cầu dùng Luật Đất đai 2013 và 2024, bộ 100 câu hỏi tình huống thực tế và các thuật ngữ pháp lý chính. CSTT cần biểu diễn đất, quyền, hạn mức, loại vi phạm, mức xử phạt và liên kết luật cũ với luật mới. Thiết kế hệ thống cần nêu bài toán và thuật giải, dùng LLM phân loại truy vấn so sánh, điều kiện và hạn mức, dùng RAG tìm điều khoản theo ngữ nghĩa và tổng hợp câu trả lời có trích dẫn. Sản phẩm gồm demo hỏi đáp và báo cáo so sánh hiệu quả giữa các LLM và hệ thống của nhóm.

| Nghiệp vụ | Phạm vi đã chốt | Bao phủ của lô S02 phiên 01 |
|---|---|---|
| Đăng ký đất đai | Đăng ký lần đầu và đăng ký biến động | Chờ lô theo nghiệp vụ |
| Cấp Giấy chứng nhận (GCN) | Điều kiện và quy định liên quan trong các ca nhóm chọn | Xác định luật điều chỉnh thẩm quyền cấp GCN trong ca chuyển tiếp |
| So sánh luật | Đối chiếu Luật 2013 và Luật 2024 theo từng vấn đề | Chờ lô đối chiếu theo vấn đề |
| Chuyển tiếp | Dùng dữ kiện hồ sơ và mốc pháp lý để chọn riêng luật về thủ tục và thẩm quyền | Hai căn cứ cho `SIM-CHUYEN-TIEP-01` |
| Hạn mức | Hạn mức giao đất trồng cây hằng năm | Chờ lô hạn mức |
| Xử phạt | Hành vi không đăng ký biến động | Chờ lô xử phạt |

Ca mô phỏng dùng quy định trung ương và xác định luật điều chỉnh tại mốc chuyển tiếp. Nơi nộp, cơ quan ký cụ thể và thành phần hồ sơ theo thủ tục 2025–2026 cần ca và nguồn tương ứng khi nhóm mở rộng. Ca có `origin = "mo_phong_ky_thuat"` và được đếm riêng khỏi bộ 100 tình huống thực tế.

## Đầu vào nghiệp vụ

| Trường | Kiểu | Bắt buộc | Ý nghĩa |
|---|---|---|---|
| `case_id` | Chuỗi | Có | ID ca ổn định giữa các biến thể. |
| `question` | Chuỗi | Có | Câu hỏi của người dùng. |
| `intent` | Chuỗi | Có | Nhãn truy vấn. Mẫu chuyển tiếp ghi `transition`. |
| `facts` | Đối tượng | Có | Dữ kiện có cấu trúc theo nghiệp vụ. |
| `requested_purposes` | Mảng chuỗi | Không | Với `transition`, chọn `procedure`, `authority` hoặc cả hai. Khi bỏ trường này, mô-đun xác định cả hai theo hợp đồng ban đầu. Giá trị trong mảng là duy nhất. |
| `legal_version_id` | Chuỗi ID phiên bản hoặc `null` | Có ít nhất một trong hai trường phạm vi cho `registration`, `certificate`, `limit` | Chọn trực tiếp phiên bản theo câu hỏi, ví dụ `V-L24-2024-08-01`. |
| `legal_as_of` | Chuỗi ngày ISO `YYYY-MM-DD` hoặc `null` | Có ít nhất một trong hai trường phạm vi cho ba nhánh trên | Ngày pháp luật cần áp dụng. Mô-đun đối chiếu ngày này với mốc hiệu lực chung của hai Luật Đất đai trong kho. |

Các khóa sau đều bắt buộc trong `facts` của mẫu chuyển tiếp.

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `accepted_by_competent_authority_on` | Chuỗi ngày ISO `YYYY-MM-DD` hoặc `null` | Ngày cơ quan có thẩm quyền đã tiếp nhận. Dùng `null` khi ngày cụ thể chưa xác định. |
| `transition_date` | Chuỗi ngày ISO `YYYY-MM-DD` | Mốc pháp lý phải khớp với căn cứ hiệu lực của quy định đang xét. |
| `issued_at_transition` | Boolean | GCN đã được cấp tính đến mốc chuyển tiếp. |
| `requests_law_2024` | Boolean hoặc `null` | Người sử dụng đất có đề nghị giải quyết theo Luật 2024 hay không. `null` biểu thị chưa biết. |

Mốc chuyển tiếp là ngày ISO và `issued_at_transition` là Boolean bắt buộc.

Các trường bổ sung và cách xác định điều kiện tiếp nhận.

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `accepted_before_transition` | Boolean hoặc `null`, tùy chọn | Bên gọi cung cấp khi có căn cứ về việc cơ quan có thẩm quyền đã tiếp nhận trước mốc. `false` nghĩa là điều kiện trước mốc không đạt. |
| `promised_result_on` | Chuỗi ngày ISO hoặc `null`, tùy chọn | Ngày hẹn trả kết quả, dùng trong vết khi giải thích nguồn của mốc. |
| `application_type` | Chuỗi hoặc `null`, tùy chọn | `land_registration`, `asset_registration` hoặc `certificate_issuance`. Khi trường này vắng, nhãn `transition` do bên gọi đã định tuyến theo phạm vi này. |

Khi có ngày tiếp nhận, so ngày thật với mốc trong kho. Nếu cờ và ngày cùng có giá trị thì chúng phải nhất quán. Ngày tiếp nhận `null` và cờ `true` đủ cho điều kiện tiếp nhận trước mốc. Ngày hẹn giữ vai trò thông tin hồ sơ. Nếu cả ngày tiếp nhận và quan hệ trước mốc chưa biết, hỏi làm rõ trước khi chọn luật, miễn là các điều kiện đã biết còn cho phép áp dụng quy tắc.

Khi bên gọi chọn riêng `authority`, mô-đun dùng kết quả thẩm quyền chung của hai nhánh. Vết đánh dấu bước thủ tục là ngoài mục đích hỏi. Với PILOT-08, đoạn về hồ sơ Tân Bình và chú thích ảnh của cùng vụ việc ghi hồ sơ đã nộp, được hẹn trả ngày 03/07/2024 và vẫn chưa được cấp GCN vào đầu tháng 10. Bên gọi cung cấp quan hệ tiếp nhận trước mốc và tình trạng chưa cấp tại mốc dựa trên diễn biến của cùng hồ sơ. Ngày tiếp nhận cụ thể vẫn là `null`. Chỉ ngày hẹn hoặc giá trị `null` của ngày tiếp nhận chưa xác lập được quan hệ trước mốc. [Nguồn Tuổi Trẻ](https://tuoitre.vn/tp-hcm-nguoi-dan-sot-ruot-cho-cap-giay-chung-nhan-lan-dau-20241003154952612.htm)

## Định tuyến các nhánh S04

Bên tích hợp cấp `intent` theo nghiệp vụ và chuyển dữ kiện đã chuẩn hóa.

| `intent` | Dữ kiện dùng trong lô |
|---|---|
| `registration` | `has_certificate` và `transaction` cho đăng ký biến động. `land_in_use` và `land_registered` cho đăng ký lần đầu. |
| `certificate` | Dùng năm lập giấy `exchange_document_year` nếu biết hoặc `certificate_topic = "exchange_document_conditions"` khi đã xác định câu hỏi về điều kiện giấy đổi đất. Năm `null` đứng riêng chưa xác định được nhánh. Với ca không giấy tờ thuộc phạm vi Điều 138, dùng `has_land_rights_documents = false`, `stable_use_start_on` và `stable_use_started_before_year` nếu có. |
| `compare` | `transaction = "gift"` cùng `has_certificate` cho so sánh loại đăng ký. Với thừa kế dùng `transaction = "inheritance"` hoặc ngày `inheritance_procedure_on` đã biết để so sánh sự kiện bắt đầu tính thời hạn. |
| `limit` | `province` hoặc `region` (`southeast`, `mekong_delta`, `other`), `land_type` và `directly_produces_agriculture` hoặc `directly_farmed`. Trong lô này, bản ánh xạ địa bàn trong mô-đun có Cà Mau và Nghệ An. |
| `sanction` | `transaction`, `has_certificate`, `gift_on` hoặc `transfer_on`, `unregistered_through_on` và `sanction_decision_on` cho hành vi không đăng ký biến động trong giai đoạn đã có căn cứ. |

Ba nhánh `registration`, `certificate` và `limit` yêu cầu ít nhất một trường phạm vi có giá trị ở cấp ngoài của `payload`. Với câu chỉ đích danh Luật 2024, truyền `legal_version_id = "V-L24-2024-08-01"`. Ngày giao dịch, năm lập giấy và ngày bắt đầu sử dụng vẫn nằm trong `facts` với ý nghĩa riêng. Ví dụ, PILOT-03 giữ năm 1990 và hỏi theo phiên bản Luật 2024.

Khi thiếu cả hai trường phạm vi, mô-đun trả `need_clarification` với `missing_facts = ["legal_version_id"]` và chấp nhận câu trả lời theo phiên bản hoặc ngày áp dụng. Nếu cung cấp cả hai, phiên bản phải khớp ngày theo kho. Sai kiểu, ngày không hợp lệ, ID lạ hoặc hai trường mâu thuẫn trả `invalid_input`. Ba nhánh hiện có căn cứ Luật 2024. Yêu cầu đã xác định theo Luật 2013 trả `no_evidence`. `transition` vẫn chọn theo quy tắc chuyển tiếp, `compare` trả từng vế, và `sanction` dùng các mốc vụ việc.

Dùng `case_id`, `question`, `intent`, `facts` và các trường cấp ngoài tương ứng khi gọi `resolve_case`. Giữ `expected`, `review` và căn cứ đối chứng ở phía chấm.

## Đầu ra nghiệp vụ

| Trường | Kiểu | Bắt buộc | Ý nghĩa |
|---|---|---|---|
| `state` | Chuỗi | Có | Một trong bốn trạng thái bên dưới. |
| `conclusion` | Chuỗi hoặc `null` | Có | Kết luận đã xác định. Trong trạng thái hỏi thêm có thể nêu phần đủ căn cứ hoặc dùng `null` khi chưa kết luận được phần nào. |
| `reason` | Chuỗi | Không | Giải thích trạng thái và giới hạn của kết luận, khi cần. |
| `applicable_versions` | Đối tượng | Có | Gồm hai khóa bắt buộc `procedure` và `authority`. Mỗi giá trị là `version_id` trong `versions.json` hoặc `null` nếu chưa xác định. |
| `evidence_ids` | Mảng chuỗi | Có | ID trong `clauses.jsonl` hỗ trợ kết luận và vết áp dụng. Mảng có thể rỗng. |
| `missing_facts` | Mảng chuỗi | Có | Tên dữ kiện cần bổ sung hoặc xác nhận. `legal_version_id` là trường cấp ngoài khi thiếu phạm vi phiên bản. Dùng `[]` khi đã đủ. |
| `clarifying_question` | Chuỗi hoặc `null` | Có | Câu hỏi để làm rõ dữ kiện quyết định. Dùng `null` khi không cần hỏi. |
| `trace` | Mảng đối tượng | Có | Các bước áp dụng theo thứ tự. Dùng `[]` khi chưa tạo được bước nào. |
| `comparison_by_version` | Mảng đối tượng | Không | Kết quả riêng từng luật cho nhánh so sánh, mỗi đối tượng có `version_id`, `conclusion` và `evidence_ids`. |
| `error_type` | Chuỗi | Khi `state = error` | Loại lỗi, ví dụ `data_read`, `service_call` hoặc `runtime`. |

Trong mỗi bước của `trace`, `step_id` là mã bước duy nhất trong vết, `fact_fields` là mảng tên khóa đã xét trong `facts`, `evidence_ids` là mảng ID căn cứ của bước, `applicable_versions` ghi kết quả của riêng bước theo hai mục đích và `result` là chuỗi mô tả phép kiểm hoặc kết quả. Tất cả năm khóa đều bắt buộc. Mục đích chưa được xác định ở bước đó nhận `null`. Các căn cứ xuất hiện trong vết phải có trong `evidence_ids` của đầu ra.

| Trạng thái | Điều kiện | Cách trả |
|---|---|---|
| `answer` | Dữ kiện và căn cứ đủ trong phạm vi. | Trả kết luận và căn cứ. |
| `need_clarification` | Một dữ kiện chưa biết có thể đổi kết luận. | Nêu trường thiếu, hỏi đúng dữ kiện và giữ phần kết luận đã xác định kèm căn cứ. |
| `no_evidence` | Hiểu yêu cầu và kho thiếu căn cứ cần thiết. | `conclusion = "Không biết / Không có dữ liệu"`. |
| `error` | Lỗi đọc dữ liệu, gọi dịch vụ hoặc chạy kỹ thuật. | Ghi `error_type` và lý do có thể chẩn đoán. Dùng `conclusion = null` nếu chưa có kết luận. |

## Cách đọc ca và kho nguồn

[Ca mẫu](examples/SIM-CHUYEN-TIEP-01.json) có ba khóa `case_id`, `origin`, `variants`. Mỗi biến thể có `variant_id`, `input` và `expected`. Chỉ `input.facts.requests_law_2024` thay đổi giữa A, B, C. `expected.trace` là vết kỳ vọng dùng cho kiểm thử.

- **Thắng** đọc ca mẫu, [phiên bản](../data/legal/versions.json), [điều khoản](../data/legal/clauses.jsonl) và [nguồn](../data/legal/sources.json). Dùng `procedure` để lọc ứng viên hướng dẫn thủ tục và `authority` để lọc ứng viên cho thẩm quyền. Luôn giữ căn cứ chuyển tiếp và hiệu lực đã được xác định qua `evidence_ids` và quan hệ phiên bản, kể cả khi chúng nằm ngoài tập lọc cho một mục đích. Khi `procedure = null` ở C, giữ câu hỏi làm rõ và căn cứ cho phần thẩm quyền. Lập chỉ mục từ `retrieval_text`. Khi trích dẫn, đọc `verbatim_text` và nối `source_id` với `sources.json` để lấy số hiệu, URL và PDF.
- **Việt** dùng cùng ca mẫu để gán nhãn và kiểm `state`, hai phiên bản, `missing_facts`, câu hỏi, căn cứ và vết ở cả ba biến thể.
- **Sơn** phụ trách nguồn, CSTT, phiên bản và vết suy diễn. Các đường dẫn của năm tệp khớp với Sheet 2 và 3 của [plan nhóm](https://docs.google.com/spreadsheets/d/1ZhWnc6X6q-kigzi61NsM3SD9bdCaI3tozm9gUYUuM50/edit). Sơn hợp nhất sau khi các thành viên xác nhận.

Để mở một PDF, lấy `pdf_path` của bản ghi nguồn và thử ghép lần lượt vào các `pdf_lookup_roots` tính từ gốc bản đang đọc. Dùng tệp đầu tiên tồn tại và kiểm SHA-256 cùng số trang trước khi sử dụng. Tệp đã tìm thấy bị sai mã băm là lỗi dữ liệu. Gốc `.` phục vụ cây chuẩn của Sheet 3. Gốc thứ hai phục vụ bản làm việc đang đọc PDF tại cây chung. Giá trị `location.pdf_page` đếm từ 1 trong PDF đó. `location.official_gazette.pdf_page` đếm từ 1 trong PDF Công báo, còn `printed_page` là số trang in.

Mục tiêu bàn giao mẫu và lô nguồn để Thắng và Việt đọc ngày 02–03/12/2026. Mốc chạy đầu cuối là 06/12/2026 theo plan. S03 kế thừa và chạy lại TH2, S04 viết mô-đun chọn phiên bản, suy diễn và ghép hệ. S05–S08 tiếp tục theo đầu ra phụ thuộc.
