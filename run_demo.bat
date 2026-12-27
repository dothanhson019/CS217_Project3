@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "CS217_START=%~f0"
set "CS217_OPTS="
if /I "%~1"=="--check" set "CS217_OPTS=check"
if /I "%~1"=="--no-browser" set "CS217_OPTS=console"
if not "%~1"=="" if not defined CS217_OPTS goto usage
if not "%~2"=="" goto usage
set "CS217_PY=py -3.12"
py -3.12 -I -B -c "import sys;sys.exit(sys.version_info[:2]!=(3,12))" >nul 2>&1
if not errorlevel 1 goto launch
set "CS217_PY=python"
python -I -B -c "import sys;sys.exit(sys.version_info[:2]!=(3,12))" >nul 2>&1
if not errorlevel 1 goto launch
echo Can Python 3.12 x64. Cai tu https://www.python.org/downloads/ roi mo lai.
goto failed
:usage
echo run_demo.bat [--check ^| --no-browser]
goto failed
:launch
%CS217_PY% -I -B -X utf8 -c "import os,pathlib; p=pathlib.Path(os.environ['CS217_START']); exec(compile(p.read_text(encoding='utf8').split('# BEGIN '+ 'PYTHON',1)[1],str(p),'exec'))"
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo Khong the khoi dong. Xem muc xu ly su co trong README.md.
if not defined CS217_OPTS pause
popd
exit /b 1
# BEGIN PYTHON
# Python launcher kept in this file so double-click and console use the same checks.
import hashlib, json, os, re, subprocess, sys, threading, time, urllib.request, webbrowser
from pathlib import Path

root = Path.cwd()
opt = os.environ.get("CS217_OPTS")
env = dict(os.environ)
for name in list(env):
    if name.upper().startswith(("GEMINI_", "GROQ_", "GOOGLE_API_KEY", "PYTHONPATH", "PYTHONHOME")):
        env.pop(name)
env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", HF_HUB_OFFLINE="1",
           TRANSFORMERS_OFFLINE="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")

def run(*cmd, quiet=False):
    return subprocess.run(cmd, cwd=root, env=env,
        stdout=subprocess.DEVNULL if quiet else None, check=False).returncode

def ensure(condition, message):
    if not condition:
        raise RuntimeError(message)

def open_when_ready(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(25):
        try:
            with opener.open(url + "api/scenarios", timeout=1) as r:
                info = json.load(r)
            if info.get("backend") == "lexical" and info.get("live_requested") is False:
                if webbrowser.open(url):
                    return
                break
        except (OSError, ValueError):
            time.sleep(0.2)
    print("Hãy mở địa chỉ trên bằng trình duyệt.", flush=True)

def main():
    print("[1/4] Kiểm tra dự án và Python 3.12 ...", flush=True)
    ensure(sys.maxsize > 2**32, "Cần Python 64-bit.")
    for name in ("demo/app.py", "demo/assets/index.html", "rag/index.py", "rag/configs/default.json",
                 "requirements.txt", "data/cases/batches/son/pilot12.jsonl", "data/legal/clauses.jsonl",
                 "data/legal/versions.json", "data/legal/sources.json", "data/legal/comparison.jsonl"):
        ensure((root/name).is_file(), "Thiếu " + name + ". Hãy giải nén đầy đủ gói ZIP.")
    req = (root/"requirements.txt").read_text(encoding="utf-8-sig")
    ensure([s.strip() for s in req.splitlines() if s.strip() and not s.lstrip().startswith("#")] ==
           ["numpy==2.2.6"], "requirements.txt khác bản đã kiểm tra. Xem hướng dẫn thủ công.")
    ensure(os.environ.get("LOCALAPPDATA"), "Thiếu LOCALAPPDATA. Dùng cách cài thủ công.")
    tag = hashlib.sha256(str(root).casefold().encode()).hexdigest()[:16]
    base = Path(os.environ["LOCALAPPDATA"])/"CS217-LandQA"/tag
    marker = base/"owner.txt"
    py = base/"venv"/"Scripts"/"python.exe"
    if base.exists():
        ensure(marker.is_file() and marker.read_text(encoding="utf8") == tag,
               "Thư mục đã có dữ liệu khác. Hãy dùng cách cài thủ công.")
    else:
        base.mkdir(parents=True)
        marker.write_text(tag, encoding="utf8")
    print("[2/4] Chuẩn bị môi trường riêng ...", flush=True)
    if not (base/"venv").exists():
        ensure(run(sys.executable, "-I", "-B", "-m", "venv", base/"venv")==0, "Không tạo được môi trường ảo.")
    ensure(py.is_file() and run(py, "-I", "-c", "import sys;sys.exit(sys.prefix==sys.base_prefix or sys.version_info[:2]!=(3,12))")==0,
           "Môi trường cũ chưa hoàn chỉnh. Giải nén ở vị trí mới hoặc dùng cách thủ công.")
    probe = "import importlib.util as u,sys;sys.exit(1) if not u.find_spec('numpy') else None;import numpy;sys.exit(numpy.__version__!='2.2.6')"
    if run(py, "-I", "-B", "-c", probe):
        print("Đang cài NumPy. Lần đầu cần Internet hoặc bộ nhớ đệm pip.", flush=True)
        ensure(run(py, "-I", "-m", "pip", "--isolated", "install", "--only-binary=:all:", "--no-input",
                   "--disable-pip-version-check", "--timeout", "15", "--retries", "2", "-r", "requirements.txt")==0,
               "Cài NumPy thất bại. Kiểm tra mạng và quyền ghi.")
        ensure(run(py, "-I", "-B", "-c", probe)==0, "Không nạp được NumPy 2.2.6.")
    print("[3/4] Kiểm tra chỉ mục và ba tình huống ...", flush=True)
    idx = root/"rag"/"index_store"/"lexical"
    ensure(not idx.is_symlink() and not idx.is_junction(), "Hãy chọn thư mục chỉ mục cục bộ.")
    if not idx.exists() or (idx.is_dir() and not any(idx.iterdir())):
        ensure(run(py, "-m", "rag.index", "--lexical-only", "--output-dir", idx, quiet=True)==0,
               "Không dựng được chỉ mục. Kiểm tra dữ liệu và quyền ghi.")
    else:
        ensure((idx/"manifest.json").is_file(), "Chỉ mục chưa hoàn chỉnh. Dùng đường dẫn mới theo README.")
    cmd = [py, "-u", "-m", "demo.app", "--index-dir", idx, "--retrieval-backend", "lexical"]
    ensure(run(*cmd, "--check")==0, "Kiểm tra chưa đạt. Hãy xem hướng dẫn dựng lại chỉ mục trong README.")
    if opt == "check":
        print("[4/4] Kiểm tra xong. Chưa mở máy chủ.")
        return
    print("[4/4] Mở giao diện. Giữ cửa sổ này, nhấn Ctrl + C để dừng.", flush=True)
    proc = subprocess.Popen(cmd, env=env, cwd=root, stdout=subprocess.PIPE, text=True, encoding="utf8")
    try:
        for line in proc.stdout:
            print(line, end="", flush=True)
            found = re.search(r'http://127\.0\.0\.1:[0-9]+/', line)
            if found and opt != "console":
                threading.Thread(target=open_when_ready, args=(found[0],), daemon=True).start()
                break
            if found:
                break
        ensure(proc.wait()==0, "Máy chủ đã dừng bất thường.")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
        proc.stdout.close()

try:
    main()
except KeyboardInterrupt:
    print("\nĐã dừng.")
except (RuntimeError, OSError, ValueError) as error:
    print("Lỗi:", error, file=sys.stderr)
    sys.exit(1)
