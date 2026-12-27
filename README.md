# Trợ lý pháp lý về Luật Đất đai 2013 và 2024

**CS217.R11 · Các hệ cơ sở tri thức · Project 3 · Nhóm 02**

Hồ sơ đã được tiếp nhận trước khi luật mới có hiệu lực nhưng vẫn chưa được giải quyết. Thủ tục và thẩm quyền cấp giấy có cùng theo một phiên bản luật không?

Trợ lý nhận tình huống bằng tiếng Việt, phân tích các mốc thời gian và tìm căn cứ cho từng phần của câu hỏi. **Hệ lai (H)** kết hợp quy tắc nghiệp vụ với truy xuất văn bản và, khi bật kết nối, mô hình ngôn ngữ lớn. Người dùng có thể xem điều khoản, bổ sung dữ kiện hoặc nhận thông báo khi kho chưa đủ căn cứ.

**[Tải ZIP từ main](https://github.com/dothanhson019/CS217_Project3/archive/refs/heads/main.zip)** · [Chạy nhanh](#chạy-nhanh-trên-windows) · [Thử ngay](#bốn-tình-huống-dùng-thử) · [Chức năng](#chức-năng-chính) · [Kiến trúc](#kiến-trúc-hệ-thống) · [Cấu hình đầy đủ](#cấu-hình-đầy-đủ) · [Kết quả](#kết-quả-thực-nghiệm) · [Kiểm thử](#kiểm-thử-và-xử-lý-sự-cố) · [Nhóm](#thành-viên-và-tài-liệu)

## Giao diện sản phẩm

Trong ví dụ chuyển tiếp, mở **Phiên bản áp dụng** để xem riêng thủ tục và thẩm quyền. Mở **Căn cứ pháp lý → Xem nguyên văn** để đọc đoạn luật mà hệ thống sử dụng.

![Demo ngoại tuyến tách hai phiên bản luật cho thủ tục và thẩm quyền, với hai căn cứ có thể mở](docs/images/demo-overview.png)

## Chạy nhanh trên Windows

**Cần [Python 3.12 bản 64-bit](https://www.python.org/downloads/windows/).** Demo cơ bản dùng quy tắc, tìm kiếm từ khóa BM25 và mẫu trả lời. Không cần khóa API, tài khoản GitHub hoặc tải mô hình E5. Lần đầu cần mạng để cài NumPy nếu máy chưa có gói trong bộ nhớ đệm.

1. Chọn **Code → Download ZIP**, giải nén toàn bộ. Nếu đã nhận ZIP của nhóm, dùng trực tiếp bản đó. Mở thư mục chứa `run_demo.bat`, `demo`, `rag` và `data`.
2. Nhấp đúp **`run_demo.bat`**. Lần đầu, chương trình tạo môi trường riêng, cài NumPy, dựng chỉ mục và kiểm tra ba tình huống.
3. Giữ cửa sổ lệnh mở. Khi trình duyệt hiện ra, chọn **Đặt câu hỏi**. Nếu trình duyệt không tự mở, sao chép URL in trên màn hình, thường là `http://127.0.0.1:8000/`. Cổng có thể thay đổi nếu 8000 đang bận.
4. Xác nhận dòng **Offline · truy xuất lexical**. Dùng **H** để thử các câu bên dưới. Nút **R** chỉ bật khi dùng `--live`.
5. Nhấn **Ctrl + C** trong cửa sổ lệnh để dừng. Lần sau, mở lại cùng tệp BAT.

> Muốn kiểm tra mà không mở máy chủ? Chạy `.\run_demo.bat --check` trong PowerShell. Dùng `.\run_demo.bat --no-browser` để tự mở URL. Công cụ lưu môi trường theo vị trí dự án trong `%LOCALAPPDATA%\CS217-LandQA` và chỉ mục tại `rag/index_store/lexical`.

<details>
<summary><strong>Cài và chạy thủ công bằng PowerShell</strong></summary>

Mở PowerShell tại thư mục gốc vừa giải nén. Nếu có Git, có thể lấy mã bằng hai lệnh sau thay cho tải ZIP.

```powershell
git clone https://github.com/dothanhson019/CS217_Project3.git
cd CS217_Project3
```

Chọn một thư mục môi trường mới. Các lệnh dưới đây gọi trực tiếp Python của môi trường nên không cần chạy `Activate.ps1`. Nếu máy chỉ có `python`, kiểm tra `python --version` và dùng `python` thay cho `py -3.12` khi đúng phiên bản.

```powershell
py -3.12 --version
py -3.12 -m venv .env.cs217
$py = ".\.env.cs217\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m rag.index --lexical-only --output-dir rag/index_store/lexical
& $py -m demo.app --index-dir rag/index_store/lexical --retrieval-backend lexical --check
```

Kết quả kiểm tra mẫu trên Windows

```text
DEMO-CHUYEN-TIEP: answer — PASS
PILOT-04: need_clarification — PASS
PILOT-12: no_evidence — PASS
```

Mở máy chủ sau khi cả ba dòng đạt. Những lần sau chỉ cần chạy lệnh này từ thư mục gốc.

```powershell
.\.env.cs217\Scripts\python.exe -m demo.app --index-dir rag/index_store/lexical --retrieval-backend lexical
```

</details>

<details>
<summary>Linux và macOS · lệnh tham khảo, chưa thử trên hai hệ điều hành này</summary>

```bash
python3.12 -m venv .env.cs217
PY=.env.cs217/bin/python
"$PY" -m pip install -r requirements.txt
"$PY" -m rag.index --lexical-only --output-dir rag/index_store/lexical
"$PY" -m demo.app --index-dir rag/index_store/lexical --retrieval-backend lexical --check
"$PY" -m demo.app --index-dir rag/index_store/lexical --retrieval-backend lexical
```

</details>

## Bốn tình huống dùng thử

Dán từng câu vào ô trò chuyện và nhấn **Enter**. Chọn **Cuộc trò chuyện mới** khi đổi vụ việc. Các kết quả dưới đây mô tả phản hồi của demo ngoại tuyến trên kho đi kèm.

### 1. Đăng ký sau chuyển nhượng

> Tôi nhận chuyển nhượng toàn bộ quyền sử dụng một thửa đất đã có Giấy chứng nhận. Theo Luật Đất đai 2024, tôi cần đăng ký lần đầu hay đăng ký biến động?

**Đã trả lời** · Trợ lý chọn đăng ký biến động. Mở căn cứ để đối chiếu điểm a khoản 1 Điều 133.

### 2. Hồ sơ chuyển tiếp

> Cơ quan có thẩm quyền đã tiếp nhận hồ sơ cấp Giấy chứng nhận ngày 01/07/2024. Đến ngày 01/08/2024 vẫn chưa được cấp Giấy chứng nhận. Tôi không đề nghị giải quyết theo Luật Đất đai 2024. Theo quy định chuyển tiếp, áp dụng luật nào về thủ tục và luật nào về thẩm quyền cấp Giấy chứng nhận?

**Đã trả lời** · Với các dữ kiện trên, demo hiển thị Luật 2013 cho thủ tục và Luật 2024 cho thẩm quyền. Kiểm tra khoản 2 Điều 256 và căn cứ về ngày hiệu lực trong phần trích dẫn.

### 3. Bổ sung thời điểm sử dụng đất

> Gia đình tôi sử dụng đất ổn định từ trước năm 1982, không có giấy tờ. Theo Luật Đất đai 2024, gia đình tôi thuộc nhóm thời điểm sử dụng đất nào?

**Cần làm rõ** · “Trước năm 1982” chưa xác định được gia đình sử dụng đất trước hay sau mốc 18/12/1980. Gửi tiếp trong **cùng cuộc trò chuyện**.

> Gia đình tôi bắt đầu sử dụng đất ổn định ngày 01/01/1981.

**Đã trả lời** · Trợ lý xác định nhóm thời gian tại khoản 2 Điều 138. Riêng mốc này chưa đủ để kết luận có được cấp giấy hay không.

<details>
<summary>Xem ảnh hội thoại với cách hỏi ngắn hơn</summary>

![Trợ lý yêu cầu làm rõ mốc 18/12/1980 và xử lý ngày bổ sung 01/01/1981 trong cùng cuộc trò chuyện](docs/images/demo-conversation.png)

</details>

### 4. Thiếu căn cứ trong kho

> Tháng 5/2025, tôi tự ý chuyển 104,5 m² đất trồng lúa sang đất phi nông nghiệp ngoài đất ở. Ngày 21/08/2025, cơ quan lập biên bản. Hành vi này bị xử phạt theo điều khoản nào?

**Thiếu căn cứ** · Demo trả “Không biết / Không có dữ liệu” và không trích điều khoản. Kho hiện tại thiếu căn cứ cần thiết cho tình huống này. Vẫn cần tra cứu văn bản gốc.

## Chức năng chính

| Nhu cầu | Cách kiểm tra trên giao diện |
|---|---|
| Xác định điều kiện quyết định | Quan sát câu hỏi bổ sung khi thiếu mốc thời gian hoặc trạng thái hồ sơ. |
| So sánh phiên bản luật | Xem thủ tục và thẩm quyền riêng trong ca chuyển tiếp. |
| Kiểm tra nguồn | Mở **Căn cứ pháp lý**, chọn **Xem nguyên văn** hoặc bấm tên điều khoản để tới nguồn công bố khi có liên kết. |
| Theo dõi lập luận | Mở **Các bước suy diễn** nếu phản hồi có vết xử lý. |
| Thử hai cách trả lời | Khi có kết nối mô hình, chuyển giữa hệ lai H và R, cấu hình sinh câu trả lời dựa trên văn bản truy xuất (RAG cơ bản). |

## Kiến trúc hệ thống

```mermaid
flowchart TD
    Q["Tình huống và câu hỏi"] --> P["Ý định và dữ kiện"]
    P --> L["Xét quy tắc nghiệp vụ"]
    K["Văn bản và phiên bản"] --> I["BM25 hoặc BM25 + E5"]
    I --> T["Truy xuất và giữ căn cứ"]
    Q --> T
    L --> T
    T -->|"Có thẩm định"| E["Mở rộng căn cứ"]
    Q --> E
    E --> J["LLM thẩm định"]
    J --> V["Kiểm tra phản hồi"]
    V -->|"Sửa một lần"| J
    T -->|"Bỏ qua thẩm định"| S["Tổng hợp nghiệp vụ hoặc mẫu"]
    V -->|"Dự phòng nếu được phép"| S
    S -->|"Kiểm tra trích dẫn"| O["Trả lời · Hỏi thêm · Thiếu căn cứ"]
    V -->|"Đạt"| O
```

**Biểu diễn tri thức.** [Mô hình minh họa](legal/cstt/README.md) dùng khung và ô thuộc tính để gắn dữ kiện với đúng hồ sơ, chủ thể và thửa đất. Quan hệ giữa các khái niệm tạo thành mạng ngữ nghĩa. Suy diễn tiến kích hoạt luật khi các tiền đề đã thỏa. Bộ 20 luật này minh họa cách biểu diễn và kiểm tra tính nhất quán.

**Xử lý nghiệp vụ.** [Bộ suy diễn tích hợp](legal/service.py) dùng các quy tắc Python riêng để xét dữ kiện, phiên bản và điều kiện. Chẳng hạn, đã nộp hồ sơ và đã được tiếp nhận là hai sự kiện khác nhau. H không trực tiếp chạy bộ 20 luật minh họa trên mọi câu hỏi.

**Truy xuất.** Với [cấu hình lai](rag/configs/default.json), hệ thống chuẩn hóa riêng hai dãy điểm theo min–max rồi kết hợp **65% ngữ nghĩa E5 và 35% từ khóa BM25**. Dữ liệu phiên bản và căn cứ nghiệp vụ giúp chọn đoạn cho từng yêu cầu. Chế độ `lexical` chỉ dùng nhánh từ khóa.

**Thẩm định.** Khi đủ điều kiện, [bộ thẩm định](rag/judge.py) xét căn cứ nghiệp vụ, điều được nhắc đến, tối đa 10 kết quả cho mỗi truy vấn (tình huống kèm câu hỏi và câu hỏi riêng), rồi bổ sung các đoạn cùng điều, cùng nguồn từ 5 kết quả đầu và loại trùng. Mô hình có thể đổi cách phản hồi. Một số câu hỏi cần người dùng xác nhận dữ kiện được giữ lại.

**Kiểm tra đầu ra.** [Bộ điều phối](rag/pipeline.py) kiểm trạng thái, mã trích dẫn và số điều, cho phép viết lại một lần. Khi trạng thái được giữ và có căn cứ, hệ thống giữ thêm căn cứ nghiệp vụ. Khi trạng thái đổi, vết suy diễn cũ không được dùng để giải thích quyết định mới. Nếu thẩm định thất bại, hệ thống có thể quay về nhánh tổng hợp nghiệp vụ. Các phép kiểm này chưa chứng minh mọi kết luận đều đúng về pháp lý.

## Dữ liệu và cơ sở tri thức

- **20 PDF** trong [kho văn bản](data/legal/raw), **17 nguồn chính** có trong [danh mục](data/legal/sources.json). [Chỉ mục](data/legal/clauses.jsonl) được dựng từ **55 đoạn thuộc 9 nguồn**, có vị trí điều khoản và phiên bản.
- Phạm vi gồm một số vấn đề về quyền sử dụng đất, đăng ký, cấp giấy, hạn mức, loại vi phạm, mức xử phạt và chuyển tiếp. [Các cặp đối chiếu](data/legal/comparison.jsonl) liên kết những quy định được chọn giữa hai luật.
- Nhóm xây dựng **100 tình huống**, gồm [30 câu phát triển](evaluation/dev30-input.jsonl) và 70 câu đánh giá. [12 ca mẫu](data/cases/batches/son/pilot12.jsonl) nằm trong tập phát triển. Tập đánh giá đầy đủ và phiếu chấm chi tiết không nằm trong gói công khai. Demo dùng tài nguyên có sẵn trong gói.

## Cấu hình đầy đủ

| Cách chạy | Truy xuất | Xử lý ngôn ngữ | Tài nguyên cần có |
|---|---|---|---|
| H ngoại tuyến cơ bản | BM25 | Quy tắc và mẫu | NumPy |
| H ngoại tuyến với chỉ mục lai | BM25 + E5 | Quy tắc và mẫu | Thư viện nâng cao và mô hình E5 |
| H và R với `--live` | BM25 + E5 | Gemini, có thẩm định ở H khi phù hợp | E5, kết nối mạng và khóa Gemini riêng |

<details>
<summary><strong>Thiết lập nâng cao trên Windows</strong></summary>

Tạo môi trường khác để giữ nguyên bản demo cơ bản. Bộ cài lớn hơn do có PyTorch. Lần dựng đầu cần tải [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) nếu máy chưa lưu mô hình.

```powershell
py -3.12 -m venv .env.cs217-live
$live = ".\.env.cs217-live\Scripts\python.exe"
& $live -m pip install -r requirements-live.txt
& $live -m rag.index --output-dir rag/index_store/hybrid
& $live -m demo.app --index-dir rag/index_store/hybrid --retrieval-backend hybrid
```

Lệnh cuối khởi động H với E5, chưa gọi Gemini. Dừng bằng Ctrl + C trước khi đổi cấu hình. Khi đã lưu đủ tài nguyên mô hình, có thể đặt `$env:HF_HUB_OFFLINE = "1"` trong phiên PowerShell để chỉ dùng bộ nhớ đệm.

**Bật Gemini khi chủ động dùng dịch vụ.** Tạo tệp `.env` ở gốc dự án dựa trên [mẫu](.env.example), điền `GEMINI_API_KEY` của riêng bạn trên máy cá nhân. Có thể đặt biến môi trường thay cho tệp. Không chia sẻ khóa, không đưa `.env` vào Git, không đưa hồ sơ cá nhân thật vào demo. Mô hình mặc định trong cấu hình là `gemini-3.5-flash-lite`, có thể đặt `GEMINI_MODEL` theo quyền truy cập của tài khoản.

```powershell
.\.env.cs217-live\Scripts\python.exe -m demo.app --index-dir rag/index_store/hybrid --retrieval-backend hybrid --live
```

H và R gửi dữ liệu cần xử lý tới dịch vụ khi bật `--live`. Chi phí, hạn mức và tính khả dụng tùy tài khoản. R cung cấp 5 đoạn truy xuất cho mô hình, không dùng bộ quy tắc và bước thẩm định của H. Nên tạo cuộc trò chuyện mới khi so sánh hai chế độ.

Bản đóng gói đã được thử với demo BM25. Hướng dẫn nâng cao mô tả cấu hình của mã nguồn. Lần kiểm tra gói này chưa chạy suy luận E5 hoặc gọi Gemini thật.

</details>

## Kết quả thực nghiệm

Nhóm đánh giá 280 phản hồi của bốn cấu hình trên cùng 70 tình huống, gồm 44 ca cần trả lời, 12 ca cần hỏi thêm và 14 ca thiếu căn cứ.

| Cấu hình | J · trên 44 ca | FCA · trên 70 ca |
|---|---:|---:|
| A · Gemini 3.5 Flash Lite trực tiếp | 14/44 (31,8%) | 16/70 (22,9%) |
| B · GPT-OSS 120B trực tiếp qua Groq | 0/44 (0%) | 0/70 (0%) |
| R · RAG cơ bản với Gemini | 35/44 (79,5%) | 54/70 (77,1%) |
| **H · Hệ lai với Gemini** | **42/44 (95,5%)** | **59/70 (84,3%)** |

**J** yêu cầu đúng đồng thời kết luận, phiên bản và căn cứ. **FCA** yêu cầu đạt mọi tiêu chí áp dụng cho từng tình huống, kể cả ca cần hỏi thêm hoặc báo thiếu căn cứ. Một câu trả lời đúng một phần vẫn có thể không đạt cả hai chỉ số.

H hơn R **5 tình huống theo FCA** (7,1 điểm phần trăm tính từ số đếm). H hơn 7 ca cần trả lời, kém 2 ca cần hỏi thêm và bằng R ở nhóm thiếu căn cứ. Có 11 ca chỉ H đạt và 6 ca chỉ R đạt. Kiểm định McNemar chính xác hai phía cho FCA cho p = 0,3323, chưa đủ bằng chứng kết luận khác biệt ở mức 5%.

**Phạm vi diễn giải.** Nhóm dùng chấm tự động và đã phân tích lỗi trên tập này. R và H khác cả lượng căn cứ và cách xử lý. Kết quả mang tính thăm dò, chưa tách riêng tác động của bộ quy tắc. Phản hồi được thu trước bản cập nhật hội thoại nhiều lượt. Các tỷ lệ trên không đo độ chính xác pháp lý chung hay hiệu quả riêng của demo ngoại tuyến.

## Cấu trúc repository

| Thư mục | Điểm bắt đầu |
|---|---|
| [demo](demo/) | [Máy chủ](demo/app.py) và [giao diện](demo/assets/index.html) |
| [contracts](contracts/) | [Hợp đồng đầu vào, đầu ra](contracts/io_schema.md) |
| [data](data/) | Tình huống mẫu, trích đoạn, văn bản gốc và [phiên bản](data/legal/versions.json) |
| [legal](legal/) | Quy tắc, chuyển tiếp, so sánh và [mô hình minh họa](legal/cstt/) |
| [rag](rag/) | [Phân tích](rag/router.py), [lập chỉ mục](rag/index.py), [truy xuất](rag/retriever.py), [thẩm định](rag/judge.py) và [tổng hợp](rag/answer.py) |
| [evaluation](evaluation/) | [Tiêu chí đánh giá](evaluation/scorecards/V01_rubric.md) và kiểm thử |
| [docs](docs/) | Tài liệu kỹ thuật theo giai đoạn và ảnh giao diện |

## Kiểm thử và xử lý sự cố

<details>
<summary><strong>Chạy kiểm thử trên Windows</strong></summary>

Từ thư mục gốc, dùng môi trường đã cài theo hướng dẫn thủ công. Không cần chạy lại thực nghiệm hay cung cấp khóa API.

```powershell
$py = ".\.env.cs217\Scripts\python.exe"
& $py -B -m unittest discover -s legal/tests -p "test_*.py"
& $py -B -m unittest discover -s rag/tests -p "test_*.py"
& $py -B -m unittest discover -s evaluation/tests -p "test_*.py"
```

Mốc [b0fe8c1](https://github.com/dothanhson019/CS217_Project3/commit/b0fe8c183596fb1797e2257f529791148598f07b) đạt **246/246** kiểm thử kỹ thuật trên Windows với Python 3.12.10 và NumPy 2.2.6, gồm 176 kiểm thử nghiệp vụ, 64 kiểm thử RAG và 6 kiểm thử đánh giá. Các dòng mô phỏng lỗi và dự phòng trong nhóm cuối cần đọc cùng kết luận `OK` của unittest.

Để xem riêng mô hình 20 luật, chạy hai lệnh sau. [Hướng dẫn CSTT](legal/cstt/README.md) mô tả thêm các phép kiểm riêng có ghi lại kết quả JSON.

```powershell
.\.env.cs217\Scripts\python.exe -B legal/cstt/main.py validate
.\.env.cs217\Scripts\python.exe -B legal/cstt/main.py demo C03
```

</details>

<details>
<summary><strong>Chẩn đoán nhanh theo thông báo trên máy</strong></summary>

| Dấu hiệu | Cách xử lý |
|---|---|
| Không nhận `py` hoặc `python` | Kiểm tra cài đặt Python 3.12 x64, mở lại terminal. Nếu thiếu Launcher, thử `python --version`. |
| Không tạo được môi trường | Giải nén vào thư mục có quyền ghi, thử đường dẫn ngắn. Kiểm tra dung lượng ổ đĩa và thành phần venv. |
| PowerShell chặn kích hoạt | Dùng trực tiếp `.\.env.cs217\Scripts\python.exe`, không cần đổi chính sách. |
| Thiếu NumPy hoặc pip báo lỗi mạng | Kiểm tra kết nối và chạy lại bước cài trong đúng môi trường. |
| Không tìm thấy module demo | Mở PowerShell tại thư mục chứa `run_demo.bat`. Không mở riêng tệp HTML. |
| Chưa có manifest | Dựng chỉ mục trước khi chạy demo. Kiểm tra lại `--index-dir`. |
| Yêu cầu hybrid nhưng đang có lexical | Thêm `--retrieval-backend lexical` vào cả lệnh kiểm tra và lệnh chạy. |
| Chỉ mục sai hoặc dựng dở | Chọn thư mục trống mới, chẳng hạn `rag/index_store/lexical2`, thay đồng thời `--output-dir` và `--index-dir` trong hướng dẫn thủ công. |
| Cảnh báo `rag.index` đã có trong `sys.modules` | Kiểm tra mã thoát, số đoạn và chạy `--check`. Bản đã thử vẫn dựng đủ 55 đoạn. |
| Cổng bận hoặc không mở được trang | Dùng URL đúng trong terminal. Có thể thêm `--port 0` vào lệnh chạy thủ công để chọn cổng trống. |
| Không tải được E5 | Kiểm tra mạng và bộ nhớ đệm mô hình hoặc dùng demo cơ bản. |
| Chưa có khóa hoặc nút R bị mờ | R cần `--live` và khóa hợp lệ. Kiểm tra biến môi trường, không gửi khóa cho người khác. |
| Hệ thống hiểu nhầm vụ trước | Bấm **Cuộc trò chuyện mới** rồi nhập đủ dữ kiện của tình huống mới. |
| Cài đặt bị ngắt | Thử lại. Nếu môi trường dở dang, giải nén vào vị trí mới hoặc chọn cách thủ công. |

</details>

## Phạm vi và giới hạn

Kho chỉ bao phủ các trích đoạn đã chọn. Câu trả lời phụ thuộc dữ kiện, thời điểm, ngoại lệ và văn bản địa phương. Hãy kiểm tra lại quy định có hiệu lực tại thời điểm cần tra cứu. Đây là sản phẩm học tập, không thay thế tư vấn pháp lý.

Máy chủ chỉ lắng nghe trên `127.0.0.1`. Ở chế độ cơ bản, xử lý câu hỏi diễn ra trên máy. Trình duyệt có thể tải phông chữ Google và cần mạng khi người dùng mở văn bản nguồn bên ngoài.

## Thành viên và tài liệu

**Trường Đại học Công nghệ Thông tin, ĐHQG-HCM** · Khoa Khoa học Máy tính  
**Giảng viên hướng dẫn** · PGS.TS. Nguyễn Đình Hiển

| Thành viên | Phần việc chính |
|---|---|
| Đỗ Thành Sơn | Kho pháp luật, cơ sở tri thức, quy tắc nghiệp vụ, phiên bản và báo cáo |
| Phan Vũ Quốc Thắng | Chỉ mục, truy xuất lai, tích hợp RAG và kiểm thử truy xuất |
| Nguyễn Quốc Việt | Tích hợp hệ lai, mở rộng căn cứ, giao diện demo và thực nghiệm |

[Tài liệu CSTT](legal/cstt/README.md) · [Cấu hình RAG](rag/configs/default.json) · [Dữ liệu phát triển](evaluation/README_DEV30.md) · [Luật Đất đai 2024 trên Cổng Chính phủ](https://vanban.chinhphu.vn/?docid=211189&pageid=27160)

Các tài liệu bàn giao theo giai đoạn có thể nhắc đến cấu hình cũ. Khi chạy phiên bản này, ưu tiên các lệnh ở đầu trang.

