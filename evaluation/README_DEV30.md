# Kiểm demo và R/H trên 30 ca dev

Nhánh `viet/b4b-dev30` dùng bản tích hợp `6183794` của Thắng, với mã RAG `db578d9` và S04 `bb8721b`. `evaluation/dev30-input.jsonl` gồm 30 đề dev, mỗi dòng có `case_id`, `situation` và `question`. Runner ghép kết quả bằng `case_id` ở lớp đánh giá. Dữ liệu đối chứng được giữ ở phía chấm.

Chạy từ gốc checkout, dùng Python 3.12. Nếu thiếu thư viện, cài `numpy`, `python-dotenv`, `google-genai`, `transformers` và `torch` trong môi trường Python dùng cho repo. Ở lần dựng hybrid đầu tiên, môi trường cần tải được mô hình `intfloat/multilingual-e5-small` hoặc đã có mô hình trong bộ nhớ đệm.

## Kiểm nhanh offline

```powershell
$devWork = Join-Path (Split-Path -Parent $PWD.Path) ('cs217-dev30-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$lexicalIndex = Join-Path $devWork 'index-lexical'
py -3.12 -B -m unittest discover -s evaluation/tests -p 'test_*.py'
py -3.12 -B -m rag.index --config rag/configs/default.json --output-dir $lexicalIndex --lexical-only
py -3.12 -B -m demo.app --index-dir $lexicalIndex --retrieval-backend lexical --check `
  --output (Join-Path $devWork 'demo-offline.json')
```

Mở demo bằng `py -3.12 -B -m demo.app --index-dir $lexicalIndex --retrieval-backend lexical` rồi truy cập địa chỉ in trên terminal. Dùng chế độ này để kiểm cài đặt và ba kịch bản demo.

## Kiểm hybrid và chạy R/H

Đặt `GEMINI_API_KEY` trong môi trường của phiên PowerShell. Hai cấu hình R/H dùng chung kho, chỉ mục và Gemini `gemini-3.5-flash-lite`. R lấy top 5 theo truy xuất cơ bản. H chạy pipeline đầy đủ.

```powershell
$env:GEMINI_MODEL = 'gemini-3.5-flash-lite'
$hybridIndex = Join-Path $devWork 'index-hybrid'
$repoSha = git rev-parse HEAD
Get-FileHash -Algorithm SHA256 -LiteralPath 'data/legal/clauses.jsonl'
py -3.12 -B -m rag.index --config rag/configs/default.json --output-dir $hybridIndex
```

Đối chiếu SHA‑256 kho `dd59a702dbff8548c07a39ff480e33f7a112857d839121a8b668d0d050877a6d`. Manifest mới phải có 55 đoạn, backend `hybrid`, embedding `intfloat/multilingual-e5-small` 384 chiều và `idx-s05-v1.0`. Cấu hình truy xuất đặt `top_k=5`, trọng số dense `0.65` và lexical `0.35`.

```powershell
py -3.12 -B -m demo.app --index-dir $hybridIndex --live --check `
  --output (Join-Path $devWork 'demo-hybrid.json')
py -3.12 -B -m evaluation.run_pilots --cases evaluation/dev30-input.jsonl `
  --systems basic_rag full --index-dir $hybridIndex --code-revision $repoSha `
  --output (Join-Path $devWork 'dev-r-h.jsonl')
```

Log dự kiến có 60 cặp ca và cấu hình được chọn để chấm. Retry có thể làm tăng số dòng. Runner trả mã thoát `1` nếu có lượt cuối bị lỗi. Đối chiếu máy thứ hai bằng `index-hybrid/manifest.json`, `demo-hybrid.json` và `dev-r-h.jsonl` trong `$devWork`. Log chạy để ngoài repo. Lượt này phục vụ kiểm thử dev trước khi khóa đánh giá V05.
