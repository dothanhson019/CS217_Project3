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

Các khóa sau áp dụng cho mẫu chuyển tiếp hồ sơ đang giải quyết. Ngoại lệ khi giải thích đồng thời hai nhánh được ghi trong phần 04A.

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
| `limit` | `province` hoặc `region` (`southeast`, `mekong_delta`, `other`), `land_type` và `directly_produces_agriculture` hoặc `directly_farmed`. Trong lô này, bản ánh xạ địa bàn trong mô-đun có Cà Mau, Nghệ An và Hồ Chí Minh. |
| `sanction` | Chậm đăng ký biến động sau tặng cho hoặc chuyển nhượng. Xem mục “Mốc xét xử phạt chậm đăng ký” để chọn mốc quan sát hoặc đối chiếu quyết định lịch sử. |

Ba nhánh `registration`, `certificate` và `limit` yêu cầu ít nhất một trường phạm vi có giá trị ở cấp ngoài của `payload`. Với câu chỉ đích danh Luật 2024, truyền `legal_version_id = "V-L24-2024-08-01"`. Ngày giao dịch, năm lập giấy và ngày bắt đầu sử dụng vẫn nằm trong `facts` với ý nghĩa riêng. Ví dụ, PILOT-03 giữ năm 1990 và hỏi theo phiên bản Luật 2024.

Khi thiếu cả hai trường phạm vi, mô-đun trả `need_clarification` với `missing_facts = ["legal_version_id"]` và chấp nhận câu trả lời theo phiên bản hoặc ngày áp dụng. Nếu cung cấp cả hai, phiên bản phải khớp ngày theo kho. Sai kiểu, ngày không hợp lệ, ID lạ hoặc hai trường mâu thuẫn trả `invalid_input`. Ba nhánh hiện có căn cứ Luật 2024. Yêu cầu đã xác định theo Luật 2013 trả `no_evidence`. `transition` vẫn chọn theo quy tắc chuyển tiếp, `compare` trả từng vế, và `sanction` dùng các mốc vụ việc.

Dùng `case_id`, `question`, `intent`, `facts` và các trường cấp ngoài tương ứng khi gọi `resolve_case`. Giữ `expected`, `review` và căn cứ đối chứng ở phía chấm.

### Chuẩn hóa và chọn nhánh trong bước 04A

Thắng phân loại câu hỏi và trích dữ kiện trước khi gọi S04. Việt có thể kiểm nhánh bằng `prepare_case(payload)` trong `legal.service`. Hàm trả cặp `(đầu vào đã chuẩn hóa, tên nhánh)` và báo `ValueError` khi định tuyến sai cấu trúc. Hàm này chưa kiểm điều kiện áp dụng luật. Để nhận kết quả, chỉ cần gọi `resolve_case(payload)` một lần. Hàm tự chuẩn hóa rồi kiểm điều kiện và kho theo phạm vi nhánh. Trường hợp đầu vào sai được trả dưới dạng `error` với `error_type = "invalid_input"`.

```python
from legal.service import prepare_case, resolve_case

payload = {
    "case_id": "EXAMPLE-LIMIT",
    "intent": "limit",
    "question": "Hạn mức giao đất trồng cây hằng năm khác tại Đông Nam Bộ là bao nhiêu?",
    "legal_version_id": "V-L24-2024-08-01",
    "facts": {
        "region": "Đông Nam Bộ", "land_type": "other_annual_crop",
        "directly_produces_agriculture": True, "allocation_scope": "general_limit",
    },
}
clean, route = prepare_case(payload)  # limit.annual_crops
result = resolve_case(payload)
```

Định tuyến chỉ dùng `intent`, mục đích, phạm vi luật và dữ kiện có cấu trúc. Giữ `case_id` để nối kết quả. Đầu vào được sao chép, tách khỏi `expected`, `review` và hồ sơ đối chứng. Khi chấm đầu cuối, chỉ trích xuất dữ kiện từ tình huống và câu hỏi. Đối chiếu trực tiếp với dữ kiện đã chuẩn hóa là phép kiểm riêng của S04.

- Giữ `null` khi chưa biết, giữ `false` khi đã xác định là không. Các trường Boolean định tuyến từ chối số và chuỗi. Một khóa có giá trị `null` đứng riêng không xác lập chủ đề.
- Chuẩn hóa chữ hoa, chữ thường và khoảng trắng cho các mã phân loại. `region` nhận thêm “Đông Nam Bộ”, “Đồng bằng sông Cửu Long”, “khác”. `land_type` nhận “đất trồng lúa”, “đất trồng cây hằng năm”, “đất trồng cây hằng năm khác”, “đất trồng cây lâu năm”, “đất rừng phòng hộ”, “đất nuôi trồng thủy sản”. Giữ riêng `other_annual_crop` và `rice` khi đối chiếu nhóm đất. Hai khóa về trực tiếp sản xuất phải nhất quán nếu cùng có giá trị.
- Với `parcel_split_area` và `annual_land_use_plan`, truyền `legal_as_of` ở cấp ngoài hoặc `facts.as_of`. Nếu có cả hai thì phải trùng nhau. Thiếu mốc xét thì hỏi `legal_as_of`. Không lấy ngày giao dịch thay cho ngày áp dụng.

| Nghiệp vụ | Khóa trong `facts` và nhánh nhận diện thêm |
|---|---|
| `registration` | `allocation_purpose = "management"`, `transaction = "exchange_agricultural_land_use_rights"` hoặc `"sublease"`, quyền liền kề qua `established_adjacent_parcel_right`, `requested_change = "parcel_address"`, `certificate_lost = true`. Tách các sự kiện này trước khi xét đất đang sử dụng. |
| `certificate` | `certificate_topic` nhận `exchange_document_conditions`, `stable_use_period`, `document_in_previous_holder_name`, `court_settlement_decision`, `house_liquidation_document`, `spouse_names`, `financial_condition`, `existing_certificate_validity`. Dữ kiện tài sản chung, phạm vi thanh toán thông thường và việc chỉ đổi mẫu có thể xác định ba chủ đề sau cùng. |
| `compare` | `comparison_topic` nhận `gift_registration`, `inheritance_deadline`, `contribution_deadline`, `asset_registration`, `measured_area`, `rice_transfer`, `transfer_duration`. Có thể suy chủ đề từ các dữ kiện đặc trưng. So sánh đăng ký nhà và diện tích đo không yêu cầu giao dịch. Tránh gộp nhiều yêu cầu khác nhau trong một lượt. |
| `limit` | `allocation_scope = "general_limit"` để tìm mức trần, `"inclusion"` để xét cộng diện tích. Khi thiếu phạm vi và `tenure_type = "state_lease"`, chọn nhánh xét cộng diện tích. Tách `perennial_crop` và `protection_forest` khỏi cây hằng năm. |
| `transition` | `transition_topic = "pending_application"` cho hồ sơ đang giải quyết. `"signed_uncollected"` cho giấy đã ký chưa trao. Hai bộ dữ kiện được mô tả bên dưới. |
| `parcel_split_area` | Nhận địa bàn qua `land_location`. Giữ `null` nếu chưa xác định địa bàn. |
| `annual_land_use_plan` | Giữ `planned_building_area_subject_to_annual_recovery_or_conversion` theo ba giá trị Boolean hoặc `null`. |
| `sanction` | `conduct = "mechanical_grading"` chọn nhánh biến dạng địa hình, tách khỏi xử phạt chậm đăng ký. |

**Hồ sơ đang giải quyết.** Mặc định dùng quy tắc chuyển tiếp cũ. Nếu chỉ cần chọn luật cho một hồ sơ, `requests_law_2024 = null` vẫn dẫn đến hỏi thêm khi cần chọn thủ tục. Nếu câu hỏi yêu cầu giải thích cả hai phương án, truyền `question_covers_both_branches = true`. Khi đó có thể bỏ `requests_law_2024`, mặc định chỉ xét `procedure` nếu bỏ `requested_purposes`. Cần kiểm điều kiện tiếp nhận và chưa cấp trước khi trình bày hai nhánh. Trả `answer` và giữ `applicable_versions.procedure = null` vì đang giải thích hai giả thiết. Chỉ trả thẩm quyền nếu được yêu cầu kèm thủ tục.

**Giấy đã ký chưa trao.** Dùng `transition_date` và ba trường `certificate_signed_before_transition`, `original_received_before_transition`, `collection_notice_before_transition`. Chỉ cần một trong ba trường có giá trị Boolean để nhận diện nhánh nếu thiếu `transition_topic`. Khi chưa biết cả ba, truyền chủ đề rõ ràng. Không kèm `requested_purposes` hoặc các giá trị về tiếp nhận, đã cấp tại mốc và đề nghị áp dụng luật của nhánh hồ sơ đang giải quyết.

### Phạm vi suy diễn bổ sung ở bước 04C

Bên gọi gửi dữ kiện của cùng hồ sơ. Diện tích tính bằng m², là số dương hữu hạn, riêng diện tích cộng thêm có thể bằng 0. Mốc ngày dùng `YYYY-MM-DD`. Với `compare`, trả hai vế `comparison_by_version` theo thứ tự 2013, 2024. Ngày giao dịch không chọn thay một vế luật. Hai khóa `procedure` và `authority` đều là `null` ở các nhánh dưới đây.

| Chủ đề so sánh | Dữ kiện và giới hạn |
|---|---|
| `contribution_deadline` | `transaction = "capital_contribution"`, `has_certificate = true`. Chỉ xét `comparison_scope = "original_contribution"` (mặc định). So sánh thời hạn từ ngày có biến động, không tự tính ngày cuối từ công chứng, cập nhật hay hủy. |
| `asset_registration` | `asset_type = "house"`. CP01 của TH2 phân biệt nghĩa vụ đăng ký đất và nguyên tắc đăng ký nhà theo yêu cầu. Chỉ ghi bước R09 khi `role_for_parcel = "asset_owner"`, `asset_ref` là mã có nội dung và `request_asset_registration = true` cùng chỉ một tài sản. Thiếu yêu cầu cụ thể vẫn so sánh được nguyên tắc. |
| `measured_area` | Cấp đổi với `request_type = "certificate_exchange"`, `has_certificate`, `recorded_area_m2`, `measured_area_m2`, `boundaries_unchanged` và `adjacent_boundary_dispute`. Không suy diện tích theo số đo khi ranh giới thay đổi hoặc có tranh chấp. |
| `rice_transfer` | `transaction = "transfer"`, `land_type = "rice"` hoặc `"specialized_rice"`, `recipient_type = "individual"`, `recipient_directly_produces_agriculture`. Nếu không trực tiếp sản xuất, truyền `region`, `area_m2` và `other_rice_area_m2` đã xác định cần cộng tại địa bàn xét. Có thể thay diện tích cộng thêm bằng `no_other_rice_land_to_aggregate_assumed = true` khi bằng 0. Không ngầm coi dữ kiện thiếu là 0. Có thể nhận vùng từ `province` hoặc cuối `locality` sau dấu phẩy trong phạm vi ánh xạ. Đúng hạn mức chưa phải vượt hạn mức. Không kết luận hiệu lực của giao dịch cụ thể. |
| `transfer_duration` | `transaction = "transfer"`. Cần xác nhận `legal_stable_long_term_status_assumed`, `lawful_transfer_assumed` và `land_use_purpose_unchanged_assumed`. Không suy chế độ ổn định lâu dài chỉ từ loại đất. |

- `transition.signed_uncollected` kiểm mốc của Thông tư 10/2024. Nếu có `certificate_issued_on`, dùng ngày đó để nhận diện chính giấy đang hỏi. Không suy đã thông báo từ tuổi giấy hoặc việc người dân chưa đến nhận.
- `parcel_split_area` chỉ xét `scope = "minimum_area_of_remainder"` theo điều kiện thông thường. Cần `ordinary_minimum_area_rule_assumed`, `remaining_land_use_unchanged`, `land_type`, `remaining_area_m2` (hoặc `parcel_area_m2` trừ `planned_split_area_m2`) và `land_location`. Hỏi địa bàn nếu thiếu. Khi đã biết địa bàn vẫn cần căn cứ địa phương ngoài kho hiện tại. Không lấy ngưỡng do bên gọi tự nhập để quyết định.
- `annual_land_use_plan` dùng năm của mốc xét. Nếu có `plan_year`, năm phải trùng. `planned_building_area_m2` xác định phạm vi hỏi. Quy hoạch và khoảng cách tới đường không thay cho dữ kiện thu hồi hoặc chuyển mục đích theo kế hoạch. Chỉ xét hạn chế của nhánh này, chưa kết luận cấp phép.
- `sanction.terrain_deformation` dùng `detection_on`, `sanction_decision_on`, `terrain_deformed`, `surface_slope_changed`, `permitted_use_capacity_reduced` và `lawful_land_improvement_exception`. Chỉ phân loại nhánh thay đổi độ dốc, không tính tiền phạt. Nếu chỉ biết phương thức san gạt mà chưa có bất kỳ mốc hay điều kiện nào trên, giữ `routing.status = "pending_rule"` với `no_evidence`, căn cứ và vết rỗng để tương thích 04A.

Vết suy diễn và `evidence_ids` chỉ ghi căn cứ trực tiếp. Mô-đun kiểm liên kết nguồn, phiên bản, vị trí và sự hiện diện của nguyên văn cả với các đoạn hỗ trợ dùng cho nhánh. Sai kho trả `error_type = "data_read"`. Kết quả `no_evidence` hoặc dấu `pending_rule` của S04 không xác nhận nhãn thiếu nguồn trên chỉ mục chấm thực tế.

### Các nhánh Luật Đất đai 2024 đã triển khai ở bước 04B

Tiếp tục dùng `resolve_case(payload)`. Chọn phiên bản bằng `legal_version_id` hoặc `legal_as_of` ở cấp ngoài, theo phạm vi câu hỏi. Giữ nguyên các ngày lịch sử trong `facts`. Những khóa dưới đây nằm trong `facts`. Khi thiếu dữ kiện quyết định, mô-đun hỏi từng ý, giữ căn cứ trong `evidence_ids` và ghi bước kiểm vào `trace`. Khi điều kiện của nhánh không đạt, đọc `reason` trước khi diễn giải kết quả ngoài phạm vi.

#### Đăng ký

| Sự kiện | Đầu vào và giới hạn | Căn cứ trực tiếp |
|---|---|---|
| Chuyển đổi quyền sử dụng đất nông nghiệp | `transaction = "exchange_agricultural_land_use_rights"`, `has_certificate = true`. Giấy đổi đất lịch sử dùng để xét cấp giấy có chủ đề khác. | `L24-D133-K1-a` |
| Giao quản lý | `allocation_purpose = "management"`, `state_allocation = true`. Hỏi `land_registered` nếu chưa biết. Chỉ xét đăng ký lần đầu khi chưa đăng ký. | `L24-D132-K1-c` |
| Quyền liền kề | `established_adjacent_parcel_right = "passage"` khi quyền lối đi đã được xác lập và thửa có giấy. | `L24-D133-K1-l` |
| Cho thuê lại | `transaction = "sublease"`, thửa có giấy và `infrastructure_construction_and_business_project = true`. | `L24-D133-K1-a` |
| Đổi địa chỉ thửa | `requested_change = "parcel_address"`, thửa có giấy, `same_parcel` và `applicant_requests_update` đều đúng. | `L24-D133-K1-d` |
| Cấp lại do mất | `has_certificate` biểu thị từng được cấp giấy. Cần `certificate_lost`, `applicant_is_registered_holder`, `replacement_application_received`. Chỉ phân loại yêu cầu. | `L24-D133-K1-o` |

#### Giấy chứng nhận

| `certificate_topic` | Đầu vào và giới hạn | Căn cứ trực tiếp |
|---|---|---|
| `document_in_previous_holder_name` | Mặc định liệt kê điều kiện cần kiểm. Khi hỏi áp dụng cho hồ sơ, dùng `scope = "assess_eligibility"` để kiểm riêng `transferred_under_procedure_before_transition`. Ngày xác nhận sổ không thay thế ngày lập. | `L24-D137-K1-c`, `L24-D137-K5` |
| `spouse_names` | Xác định quyền chung qua `joint_land_rights_assumed`. Hỏi `spouses_agreed_on_representative` nếu chưa biết. Đúng thì ghi người đại diện theo thỏa thuận, sai thì ghi cả hai. | `L24-D135-K4` |
| `financial_condition` | `scope = "ordinary_payment_branch"` dùng `land_use_fee_paid_in_full`. Với `exempt`, `not_required`, `deferred`, kiểm `financial_verified`. Với `annual_rent`, kiểm `rental_decision` và `rental_contract`. Chỉ kết luận về điều kiện tài chính. | `L24-D135-K3` |
| `court_settlement_decision` | `applicant_and_parcel_match` xác nhận đúng người, đúng đất. Số, ngày hiệu lực, diện tích chỉ nêu nếu được cung cấp. Tách `actual_enforcement_verified` khỏi hiệu lực quyết định. | `L24-D137-K6` |
| `house_liquidation_document` | Kiểm `contract_transfers_house` và `contract_transfers_land_use_rights`. Có thể trả `answer` với kết luận riêng hợp đồng chưa đủ chứng minh. | `L24-D137-K3-b` |
| `existing_certificate_validity` | Kiểm `certificate_issued_on` trước mốc hiệu lực trong kho, `legally_issued_assumed` và phạm vi chỉ đổi mẫu. Loại trường hợp mất hoặc thu hồi giấy. | `L24-D256-K3` |

#### Hạn mức

- `land_type = "perennial_crop"` và `grantee_type = "individual"`. Nhóm địa bàn `locality_group` nhận `plain`, `midland`, `mountainous` hoặc tên tiếng Việt tương ứng. Nếu chưa rõ thì hỏi nhóm địa bàn theo `L24-D176-K2`.
- `land_type = "protection_forest"`. Kiểm chủ thể được giao hoặc giả thiết `individual_grantee_eligibility_assumed` theo `L24-D176-K3-a`. Tư cách người đứng tên trong nguồn lịch sử không thay thế chủ thể giả định.
- `allocation_scope = "inclusion"` xét có cộng diện tích vào hạn mức. Nhánh hiện hỗ trợ `tenure_type = "state_lease"`, `lessee_type = "individual"` và loại đất nông nghiệp đã nhận diện. Nếu `original_payment = "annual"` và `permitted_payment = "one_time"`, việc đổi cách trả tiền vẫn giữ quan hệ thuê. `area_m2` nếu có phải là số dương hữu hạn. Căn cứ là `L24-D176-K7`.

Đã chuyển điều kiện R19, R06 và R10 của TH2 sang dữ kiện S04. Giữ ID trực tiếp của S02 trong kết quả. Các ghi chú hỗ trợ và đối chứng riêng của người chấm không tham gia suy diễn.

### Dữ kiện và mốc đối chiếu bổ sung ở bước 04D

Thắng trích dữ kiện từ tình huống và câu hỏi. Việt đối chiếu kết quả của lượt gọi bằng dữ kiện đã chuẩn hóa riêng với lượt chạy đầu cuối. Không truyền đáp án, nhận xét chấm, ID căn cứ, ngày hoặc số văn bản chỉ có trong hồ sơ đối chứng. Khi dữ kiện chỉ có trong giả thiết của câu hỏi, giới hạn kết luận theo giả thiết đó.

- Với hồ sơ đang giải quyết, xác định `application_type` từ nội dung yêu cầu. Khi hỏi riêng thủ tục cấp Giấy chứng nhận, truyền `requested_purposes = ["procedure"]` ở cấp ngoài và `application_type = "certificate_issuance"` trong `facts`. Nếu chưa biết loại, câu hỏi về tiếp nhận dùng cụm “chính hồ sơ này”. Việc gửi đơn hoặc có ngày hẹn không xác lập việc tiếp nhận. Chỉ truyền `certificate_issued_on` nếu là ngày cấp của chính hồ sơ đang xét. Kiểm tính nhất quán với ngày tiếp nhận và `issued_at_transition`.
- Với nhóm thời điểm sử dụng ổn định, truyền `land_use = "residential"` khi biết mục đích ở. `use_before_1993_cutoff` chỉ quan hệ trước 15/10/1993. Không lấy năm bản đồ hoặc năm tặng cho làm mốc bắt đầu. Giữ giới hạn hẹp hơn nếu đã có `stable_use_started_before_year`.
- Khi đối chiếu giấy đổi đất, tách `document_dated_on`, `actual_signature_on` và `commune_and_cooperative_confirmed_on`. Việc xác nhận chữ ký không tự chứng minh sử dụng đất trước mốc luật định.
- Trong so sánh, `gift_sequence` là số thứ tự nguyên dương của lần tặng cho đang hỏi. Dùng `actual_inheritance_division_completed_on` hoặc `inheritance_divided_on` cho ngày phân chia xong di sản. Hai trường phải khớp khi cùng biết. Dùng `court_decision_effective_on` cho ngày có hiệu lực của bản án, quyết định về chính di sản đó. `court_level = "appeal"` chỉ cấp xét xử. Không suy ngày phân chia từ ngày có hiệu lực, làm thủ tục hoặc nhận giấy.
- Khi chỉ hỏi phân loại việc san gạt tại một mốc pháp luật, có thể truyền `legal_as_of` ở cấp ngoài hoặc `facts.as_of` cùng `violation_month` dạng `YYYY-MM` hoặc `conduct_on` dạng `YYYY-MM-DD`. Không tự đặt ngày phát hiện hay ngày quyết định. Nếu tháng hành vi chứa ngày bắt đầu hiệu lực giữa tháng, hỏi `conduct_on` để phân biệt. Các mốc xét đồng thời phải khớp nhau. Giữ cách gọi bằng `detection_on` và `sanction_decision_on` cho hồ sơ đã có hai mốc này.

Khi kiểm kết quả, đọc cả `conclusion`, `reason`, `comparison_by_version` nếu có và `trace`. Kiểm riêng ý nghĩa của từng kết luận, phạm vi câu hỏi, dữ kiện quyết định, căn cứ và phiên bản. Không dùng kết quả gọi S04 để xác nhận chỉ mục thực nạp.

### Mốc xét xử phạt chậm đăng ký

Chỉ áp dụng cho `intent = "sanction"` và hành vi không đăng ký biến động sau tặng cho hoặc chuyển nhượng. Nhánh san gạt `mechanical_grading` giữ hợp đồng riêng. Nội dung dưới đây xác định điều khoản trong phạm vi S04, chưa tính tiền phạt hay đánh giá toàn bộ tính hợp pháp của quyết định.

| Dữ kiện | Quy tắc |
|---|---|
| `facts.transaction` | `gift` hoặc `transfer`. Router chỉ gán khi có cơ sở về giao dịch. Hành vi khác và giao dịch ngoài phạm vi trả `no_evidence`. |
| `facts.conduct` | Có thể bỏ trống hoặc dùng `failure_to_register_variation` cho nhánh này. |
| `facts.has_certificate` | Cần Boolean `true`. Nếu chưa biết thì hỏi lại. Nếu `false` thì ngoài phạm vi nhánh. |
| `facts.gift_on` hoặc `facts.transfer_on` | Bắt buộc theo giao dịch. Chỉ ghi ngày phát sinh được xác lập từ đề. Không mặc nhiên lấy ngày công chứng. |
| `facts.unregistered_through_on` | Bắt buộc. Ngày xác nhận vẫn chưa đăng ký. Không lấy ngày lập biên bản thay thế. |
| `facts.sanction_scope` | `classification` để xác định điều khoản theo mốc quan sát hoặc `historical_enforcement` để đối chiếu quyết định thực tế. Mục đích khác như `fine` nằm ngoài phạm vi. |
| `legal_as_of` hoặc `facts.as_of` | Ngày xét tùy chọn. Nếu cùng có thì phải trùng nhau. |
| `facts.sanction_decision_on` | Ngày quyết định thực tế. Bắt buộc khi đối chiếu quyết định, tùy chọn khi phân loại. |

**Chọn mốc và hỏi lại**

1. Trường tùy chọn bị bỏ qua hoặc bằng `null` có nghĩa chưa có dữ kiện. Mỗi ngày dùng cho nhánh phải là chuỗi ISO `YYYY-MM-DD` hợp lệ. Kiểm tra ngày đã cung cấp trước khi hỏi trường còn thiếu. Ngày quan sát, ngày xét và ngày quyết định không được trước ngày phát sinh. Nếu có cả quan sát và quyết định trong chuỗi hồ sơ này, quyết định không được trước quan sát. Ngày sai, sai kiểu hoặc mâu thuẫn trả `error/invalid_input`.
2. Với `classification`, dùng ngày xét nếu có, nếu thiếu dùng mốc đã xác nhận chưa đăng ký. Khi ngày xét khác mốc đã biết, hỏi tình trạng tại ngày xét qua `missing_facts = ["unregistered_through_on"]` nếu các trường còn lại đã đủ. Không suy ra tình trạng ở ngày khác. Nếu có quyết định sau mốc quan sát, ngày đó không thay đổi phiên bản dùng để phân loại.
3. Với `historical_enforcement`, cần ngày quyết định, kể cả khi có ngày xét. Nếu khai cả hai thì phải trùng nhau. Payload cũ không có mục đích nhưng có ngày quyết định được xử lý theo chế độ này. Thiếu cả mục đích và ngày quyết định thì hỏi `sanction_scope`, kể cả khi đã có `legal_as_of`. Không tạo ngày quyết định từ ngày quan sát.
4. `need_clarification` chỉ hỏi những trường chưa đủ. Khi có nhiều trường, đọc toàn bộ `missing_facts`. Sai kho căn cứ trả `error/data_read`. Không dùng kết quả ngoài phạm vi của S04 để tự xác nhận nhãn thiếu nguồn trong tập đánh giá.

**Phiên bản và giới hạn.** F06–F07 giữ phép trừ ngày lịch giữa mốc phát sinh và mốc quan sát. Từ 30 ngày trở xuống trả `no_evidence` vì chưa xác lập quá hạn trong nhánh này. Chưa xử lý lịch nghỉ, lễ hoặc làm bù. Không suy rộng thành kết luận đầy đủ cho ca sát hạn. Kiểm tra mốc hiệu lực trong kho. Khi cần quy định sửa đổi khoản 2 Điều 16 hoặc chuyển tiếp từ 31/08/2026, giữ `no_evidence` cho đến khi đủ quy tắc và căn cứ, không tự dùng bản gốc.

**Tích hợp.** Router tách mục đích từ tình huống và câu hỏi, ví dụ “với các mốc trên, hành vi thuộc điều khoản nào?” kèm mốc xác nhận chưa đăng ký thì dùng `classification`. Hỏi về quyết định đã ban hành thì dùng `historical_enforcement`. Truyền mục đích trong `facts` ở cả luồng LLM và dự phòng. Ghép mã ca bên ngoài prompt. Không lấy ngày từ đối chứng, `legal_context`, nguồn hồ sơ ẩn hay đồng hồ hệ thống. S04 không suy ra mục đích từ mã ca hoặc dò câu chữ. Cần kiểm router thực tế trước khi kết luận đầu cuối.

**Đọc kết quả.** Hai bước đầu `check_registration_obligation` và `check_registration_deadline` xác định nghĩa vụ và số ngày. Bước cuối `select_sanction_at_observation` hoặc `select_sanction_at_decision` ghi mốc được chọn trong `result`. `fact_fields` chỉ liệt kê khóa trong `facts`. Khi có kết luận theo bản gốc, kiểm bốn ID theo thứ tự `L24-D133-K1-a`, `L24-D133-K3`, `ND123_2024-D16-K2`, `ND123_2024-D34-K1`. Hai mục đích chuyển tiếp `procedure` và `authority` đều là `null`. Chấm lời đáp theo mốc người dùng hỏi, tách phép thử lịch sử khỏi đầu vào tự nhiên.

#### Sáu ví dụ gọi trực tiếp resolve_case

**1.** Phân loại tại mốc quan sát. Mong đợi `answer` theo 10/04/2026, không có ngày quyết định.

```json
{
  "case_id": "TECH-SANCTION-01",
  "intent": "sanction",
  "question": "Với các mốc trên, hành vi thuộc điều khoản nào?",
  "legal_as_of": "2026-04-10",
  "facts": {
    "transaction": "gift",
    "has_certificate": true,
    "gift_on": "2025-09-16",
    "unregistered_through_on": "2026-04-10",
    "sanction_scope": "classification"
  }
}
```

**2.** Hồ sơ lịch sử. Mong đợi `answer` theo quyết định ngày 17/04/2026.

```json
{
  "case_id": "TECH-SANCTION-02",
  "intent": "sanction",
  "question": "Quyết định đã ban hành áp dụng điều khoản nào?",
  "facts": {
    "transaction": "gift",
    "has_certificate": true,
    "gift_on": "2025-09-16",
    "unregistered_through_on": "2026-04-10",
    "sanction_scope": "historical_enforcement",
    "sanction_decision_on": "2026-04-17"
  }
}
```

**3.** Thiếu ngày quyết định. Mong đợi `need_clarification` chỉ hỏi `sanction_decision_on`.

```json
{
  "case_id": "TECH-SANCTION-03",
  "intent": "sanction",
  "question": "Quyết định xử phạt của tôi áp dụng quy định nào?",
  "facts": {
    "transaction": "gift",
    "has_certificate": true,
    "gift_on": "2025-09-16",
    "unregistered_through_on": "2026-04-10",
    "sanction_scope": "historical_enforcement",
    "sanction_decision_on": null
  }
}
```

**4.** Mốc xét mâu thuẫn. Mong đợi `error/invalid_input`.

```json
{
  "case_id": "TECH-SANCTION-04",
  "intent": "sanction",
  "question": "Hành vi thuộc điều khoản nào?",
  "legal_as_of": "2026-04-10",
  "facts": {
    "transaction": "gift",
    "has_certificate": true,
    "gift_on": "2025-09-16",
    "unregistered_through_on": "2026-04-10",
    "sanction_scope": "classification",
    "as_of": "2026-08-31"
  }
}
```

**5.** Giai đoạn sửa đổi. Mong đợi `no_evidence` và lý do cần đối chiếu chuyển tiếp.

```json
{
  "case_id": "TECH-SANCTION-05",
  "intent": "sanction",
  "question": "Đến ngày này hành vi thuộc điều khoản nào?",
  "legal_as_of": "2026-09-10",
  "facts": {
    "transaction": "transfer",
    "has_certificate": true,
    "transfer_on": "2026-05-15",
    "unregistered_through_on": "2026-09-10",
    "sanction_scope": "classification"
  }
}
```

**6.** Hành vi khác. Mong đợi `no_evidence` theo phạm vi hỗ trợ.

```json
{
  "case_id": "TECH-SANCTION-06",
  "intent": "sanction",
  "question": "Tự chuyển mục đích sử dụng đất bị xử lý theo điều khoản nào?",
  "facts": {
    "conduct": "unauthorized_conversion",
    "sanction_scope": "classification"
  }
}
```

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
| `routing` | Đối tượng | Không | Tên nhánh và trạng thái `pending_rule` khi chưa có quy tắc xử lý. |
| `error_type` | Chuỗi | Khi `state = error` | Loại lỗi, ví dụ `data_read`, `service_call` hoặc `runtime`. |

Trong mỗi bước của `trace`, `step_id` là mã bước duy nhất trong vết, `fact_fields` là mảng tên khóa đã xét trong `facts`, `evidence_ids` là mảng ID căn cứ của bước, `applicable_versions` ghi kết quả của riêng bước theo hai mục đích và `result` là chuỗi mô tả phép kiểm hoặc kết quả. Tất cả năm khóa đều bắt buộc. Mục đích chưa được xác định ở bước đó nhận `null`. Các căn cứ xuất hiện trong vết phải có trong `evidence_ids` của đầu ra.

| Trạng thái | Điều kiện | Cách trả |
|---|---|---|
| `answer` | Dữ kiện và căn cứ đủ trong phạm vi. | Trả kết luận và căn cứ. |
| `need_clarification` | Một dữ kiện chưa biết có thể đổi kết luận. | Nêu trường thiếu, hỏi đúng dữ kiện và giữ phần kết luận đã xác định kèm căn cứ. |
| `no_evidence` | Hiểu yêu cầu và kho thiếu căn cứ cần thiết, hoặc S04 chưa hỗ trợ. Kiểm `routing` và `reason` trước khi chấm. | `conclusion = "Không biết / Không có dữ liệu"`. |
| `error` | Lỗi đọc dữ liệu, gọi dịch vụ hoặc chạy kỹ thuật. | Ghi `error_type` và lý do có thể chẩn đoán. Dùng `conclusion = null` nếu chưa có kết luận. |

## Cách đọc ca và kho nguồn

[Ca mẫu](examples/SIM-CHUYEN-TIEP-01.json) có ba khóa `case_id`, `origin`, `variants`. Mỗi biến thể có `variant_id`, `input` và `expected`. Chỉ `input.facts.requests_law_2024` thay đổi giữa A, B, C. `expected.trace` là vết kỳ vọng dùng cho kiểm thử.

- **Thắng** đọc ca mẫu, [phiên bản](../data/legal/versions.json), [điều khoản](../data/legal/clauses.jsonl) và [nguồn](../data/legal/sources.json). Dùng `procedure` để lọc ứng viên hướng dẫn thủ tục và `authority` để lọc ứng viên cho thẩm quyền. Luôn giữ căn cứ chuyển tiếp và hiệu lực đã được xác định qua `evidence_ids` và quan hệ phiên bản, kể cả khi chúng nằm ngoài tập lọc cho một mục đích. Khi `procedure = null` ở C, giữ câu hỏi làm rõ và căn cứ cho phần thẩm quyền. Lập chỉ mục từ `retrieval_text`. Khi trích dẫn, đọc `verbatim_text` và nối `source_id` với `sources.json` để lấy số hiệu, URL và PDF.
- **Việt** dùng cùng ca mẫu để gán nhãn và kiểm `state`, hai phiên bản, `missing_facts`, câu hỏi, căn cứ và vết ở cả ba biến thể.
- **Sơn** phụ trách nguồn, CSTT, phiên bản và vết suy diễn. Các đường dẫn của năm tệp khớp với Sheet 2 và 3 của [plan nhóm](https://docs.google.com/spreadsheets/d/1ZhWnc6X6q-kigzi61NsM3SD9bdCaI3tozm9gUYUuM50/edit). Sơn hợp nhất sau khi các thành viên xác nhận.

Để mở một PDF, lấy `pdf_path` của bản ghi nguồn và thử ghép lần lượt vào các `pdf_lookup_roots` tính từ gốc bản đang đọc. Dùng tệp đầu tiên tồn tại và kiểm SHA-256 cùng số trang trước khi sử dụng. Tệp đã tìm thấy bị sai mã băm là lỗi dữ liệu. Gốc `.` phục vụ cây chuẩn của Sheet 3. Gốc thứ hai phục vụ bản làm việc đang đọc PDF tại cây chung. Giá trị `location.pdf_page` đếm từ 1 trong PDF đó. `location.official_gazette.pdf_page` đếm từ 1 trong PDF Công báo, còn `printed_page` là số trang in.

Mục tiêu bàn giao mẫu và lô nguồn để Thắng và Việt đọc ngày 02–03/12/2026. Mốc chạy đầu cuối là 06/12/2026 theo plan. S03 kế thừa và chạy lại TH2, S04 viết mô-đun chọn phiên bản, suy diễn và ghép hệ. S05–S08 tiếp tục theo đầu ra phụ thuộc.
