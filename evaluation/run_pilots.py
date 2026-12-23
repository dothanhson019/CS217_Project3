"""Run evaluation configurations and preserve every case attempt."""

import argparse
import base64
import json
import math
import os
import re
import subprocess
import time
from pathlib import Path
from platform import python_version
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from rag.corpus import load_config
from rag.llm import GeminiLLMClient, LLMServiceError, build_llm_client
from rag.pipeline import LegalRAGPipeline
from rag.retriever import ClauseRetriever

from .case_data import PILOT_FILE, PROJECT_ROOT, case_input, read_cases, write_row
from .protocol import RUBRIC_FILE, SYSTEMS, case_criteria, file_sha256, outside_repo


DEFAULT_CONFIG = Path(__file__).parent / "configs/pilot.json"
RETRY_HTTP_STATUS = {408, 429, 500, 502, 503, 504}
ANSWER_INSTRUCTION = (
    "Trả lời câu hỏi về Luật Đất đai bằng tiếng Việt, nêu căn cứ áp dụng. "
    "Nếu một dữ kiện có thể làm đổi kết luận, hỏi rõ dữ kiện đó. "
    "Nếu thiếu căn cứ, nói rõ giới hạn của câu trả lời. "
    "Giữ riêng thủ tục và thẩm quyền hoặc hai phiên bản luật khi câu hỏi yêu cầu."
)
RAG_INSTRUCTION = (
    " Dùng các trích đoạn được cung cấp làm căn cứ và ghi mã [clause_id] cạnh kết luận. "
    "Khi các trích đoạn không đủ để trả lời, nêu thiếu căn cứ."
)


POWERSHELL_CHAT_REQUEST = """
$utf8 = [System.Text.UTF8Encoding]::new($false, $true)
[Console]::InputEncoding = $utf8
[Console]::OutputEncoding = $utf8
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$version = $PSVersionTable.PSVersion.ToString()
try {
    $response = Invoke-WebRequest -UseBasicParsing -Method Post -Uri $request.endpoint `
        -Headers @{ Authorization = ('Bearer ' + $env:EVAL_LLM_B_API_KEY) } `
        -ContentType 'application/json' -Body ($utf8.GetBytes($request.body)) `
        -TimeoutSec $request.timeout -ErrorAction Stop
    # Carry the exact response bytes across the pipe without PowerShell text conversion.
    $payload = [Convert]::ToBase64String($response.RawContentStream.ToArray())
    @{ response_base64 = $payload; status = [int]$response.StatusCode; powershell_version = $version } |
        ConvertTo-Json -Compress
} catch {
    $status = 0
    if ($_.Exception.Response) { $status = [int]$_.Exception.Response.StatusCode }
    $timedOut = $_.Exception -is [TimeoutException] -or $_.Exception.Status -eq 'Timeout'
    @{ status = $status; timed_out = $timedOut; detail = $_.ErrorDetails.Message; powershell_version = $version } |
        ConvertTo-Json -Compress
}
"""


class ChatCompletionsClient:
    def __init__(self, *, model, api_key, base_url, timeout, max_tokens, transport):
        self.model = model
        self.api_key = api_key
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.transport = transport
        self.powershell_version = None
        self.response_metadata = {}

    def _api_error(self, status, detail):
        message = f"LLM B trả HTTP {status}." if status else "Lỗi kết nối đến LLM B qua PowerShell."
        try:
            error = json.loads(detail or "{}").get("error")
        except (ValueError, AttributeError):
            error = None
        if isinstance(error, dict):
            code = error.get("code")
            if isinstance(code, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", code) and self.api_key not in code:
                message += f" ({code})"
        error = LLMServiceError(message)
        error.status_code = status
        return error

    def _request_via_powershell(self, body):
        self.powershell_version = None
        process = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", POWERSHELL_CHAT_REQUEST],
            input=json.dumps({"endpoint": self.endpoint, "body": body, "timeout": self.timeout}),
            encoding="utf-8", capture_output=True, timeout=self.timeout + 15,
            env={**os.environ, "EVAL_LLM_B_API_KEY": self.api_key},
            check=True,
        )
        result = json.loads(process.stdout)
        self.powershell_version = result.get("powershell_version")
        if result.get("status"):
            self.response_metadata["http_status"] = result["status"]
        if "response_base64" not in result:
            if result.get("timed_out"):
                raise TimeoutError("Lượt gọi PowerShell đến LLM B hết thời gian.")
            raise self._api_error(result.get("status"), result.get("detail"))
        response_bytes = base64.b64decode(result["response_base64"], validate=True)
        return json.loads(response_bytes.decode("utf-8"))

    def _request_via_python(self, body):
        request = Request(
            self.endpoint, data=body.encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                self.response_metadata["http_status"] = response.status
                return json.load(response)
        except HTTPError as error:
            self.response_metadata["http_status"] = error.code
            with error:
                detail = error.read(8192)
            raise self._api_error(error.code, detail) from error

    def generate_text(self, *, system_instruction, user_prompt):
        self.response_metadata = {}
        body = json.dumps({
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
            "max_completion_tokens": self.max_tokens,
            "stream": False,
        })
        try:
            if self.transport == "powershell":
                data = self._request_via_powershell(body)
            else:
                data = self._request_via_python(body)
            choice = data["choices"][0]
            finish_reason = choice.get("finish_reason")
            if isinstance(finish_reason, str):
                self.response_metadata["finish_reason"] = finish_reason
            usage = data.get("usage")
            if isinstance(usage, dict):
                details = usage.get("completion_tokens_details")
                counts = {key: usage.get(key) for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
                if isinstance(details, dict):
                    counts["reasoning_tokens"] = details.get("reasoning_tokens")
                counts = {key: value for key, value in counts.items() if type(value) is int and value >= 0}
                if counts:
                    self.response_metadata["usage"] = counts
            answer = choice["message"]["content"]
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMServiceError(f"Lỗi LLM B ({type(error).__name__}).") from error
        if not isinstance(answer, str) or not answer.strip():
            raise LLMServiceError("LLM B trả nội dung rỗng.")
        return answer


def llm_b_client(config):
    provider = os.getenv(config["provider_env"], config["default_provider"]).strip().lower()
    model = os.getenv(config["model_env"], "").strip()
    key = os.getenv(config["api_key_env"], "").strip()
    if not model or not key:
        raise ValueError(f"LLM B cần {config['model_env']} và {config['api_key_env']}.")
    if provider == "gemini":
        return GeminiLLMClient(
            model=model, api_key=key, timeout_seconds=config["timeout_seconds"],
            max_output_tokens=config["max_output_tokens"],
        )
    if provider == "openai-compatible":
        transport = os.getenv("EVAL_LLM_B_TRANSPORT", "python").strip().lower()
        if transport not in {"python", "powershell"} or (transport == "powershell" and os.name != "nt"):
            raise ValueError("EVAL_LLM_B_TRANSPORT dùng python hoặc powershell trên Windows.")
        return ChatCompletionsClient(
            model=model, api_key=key,
            base_url=os.getenv(config["base_url_env"], config["default_base_url"]),
            timeout=config["timeout_seconds"], max_tokens=config["max_output_tokens"], transport=transport,
        )
    raise ValueError(f"Provider LLM B chưa được hỗ trợ: {provider}.")


def temporary_failure(error):
    # Service wrappers preserve provider exceptions through explicit causes.
    while error is not None:
        for status in (getattr(error, "status_code", None), getattr(error, "code", None)):
            if str(status).isdigit() and int(status) in RETRY_HTTP_STATUS:
                return f"http_{status}"
        if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)) or type(error).__name__ in {
            "ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout", "DeadlineExceeded",
            "ServerTimeoutError", "TimeoutException",
        }:
            return "timeout"
        error = error.__cause__ or getattr(error, "reason", None)
        if not isinstance(error, BaseException):
            break
    return None


class TrackedModel:
    """Record model invocations made by a baseline or by the full pipeline."""

    def __init__(self, client):
        self.client = client
        self.model = client.model
        self.calls = []

    def _generate(self, method, kwargs):
        call = {"method": method, "model": self.model}
        self.calls.append(call)
        try:
            result = getattr(self.client, method)(**kwargs)
        except Exception as error:
            call.update(status="error", retry_reason=temporary_failure(error))
            raise
        finally:
            if isinstance(self.client, ChatCompletionsClient) and self.client.transport == "powershell":
                call["powershell_version"] = self.client.powershell_version
        call.update(status="ok")
        return result

    def generate_text(self, **kwargs):
        return self._generate("generate_text", kwargs)

    def generate_json(self, **kwargs):
        return self._generate("generate_json", kwargs)

    def settings(self):
        if isinstance(self.client, ChatCompletionsClient):
            return {
                "provider": "openai-compatible", "model": self.model,
                "endpoint": self.client.endpoint, "transport": self.client.transport,
                "timeout_seconds": self.client.timeout, "max_output_tokens": self.client.max_tokens,
                "stream": False,
            }
        return {
            "provider": "gemini", "model": self.model,
            "temperature": self.client.default_temperature,
            "timeout_seconds": self.client.timeout_seconds, "max_output_tokens": self.client.max_output_tokens,
        }


def baseline_answer(client, case, *, retriever=None, top_k=5):
    prompt = f"Tình huống: {case['situation']}\nCâu hỏi: {case['question']}"
    instruction = ANSWER_INSTRUCTION
    output = {"model": client.model}
    transport_client = client.client if isinstance(client, TrackedModel) else client
    if isinstance(transport_client, ChatCompletionsClient):
        output["http_transport"] = transport_client.transport
    if retriever is not None:
        hits = retriever.retrieve(f"{case['situation']}\n{case['question']}", top_k=top_k)
        sources = "\n".join(
            f"[{hit['clause_id']}] {hit['citation']['document_number']}, "
            f"Điều {hit['article']}, khoản {hit['clause']}, điểm {hit['point']}: "
            f"{hit['verbatim_text']}"
            for hit in hits
        )
        prompt += "\n\nTrích đoạn được truy xuất:\n" + (sources or "(Trống)")
        instruction += RAG_INSTRUCTION
        output.update({
            "retrieved_clauses": [{"clause_id": hit["clause_id"], "score": hit["score"]} for hit in hits],
            "index_version": retriever.index.manifest.get("index_version"),
            "corpus_sha256": retriever.index.manifest.get("corpus_sha256"),
            "retrieval_backend": retriever.index.manifest.get("backend"),
        })
    try:
        answer = client.generate_text(system_instruction=instruction, user_prompt=prompt)
        if not answer.strip():
            raise LLMServiceError("Mô hình trả nội dung rỗng.")
        output["answer_text"] = answer
    except LLMServiceError as error:
        output.update(state="error", error_type="service_call", reason=str(error))
    if isinstance(transport_client, ChatCompletionsClient):
        output.update(transport_client.response_metadata)
    return output


def checked_retriever(rag_config, index_dir, *, retrieval_backend=None):
    if not (index_dir / "manifest.json").is_file():
        raise ValueError(f"Chưa có manifest chỉ mục ở {index_dir}. Hãy dựng chỉ mục trước.")
    retriever = ClauseRetriever(
        config_path=rag_config, index_dir=index_dir, retrieval_backend=retrieval_backend,
    )
    manifest = retriever.index.manifest
    corpus_ids = list(retriever.corpus.clauses_by_id)
    if (
        manifest.get("corpus_sha256") != retriever.corpus.clauses_sha256
        or manifest.get("clause_ids") != corpus_ids
        or retriever.index.clause_ids != corpus_ids
    ):
        raise ValueError(f"Chỉ mục {index_dir} không khớp kho điều khoản. Hãy dựng lại chỉ mục.")
    backend = manifest.get("backend")
    if retrieval_backend is not None and backend != retrieval_backend:
        raise ValueError(f"Chỉ mục {index_dir} dùng {backend}, cần {retrieval_backend}.")
    embeddings = retriever.index.embeddings
    if backend not in {"lexical", "hybrid"} or (
        backend == "hybrid" and (embeddings is None or len(embeddings) != len(corpus_ids))
    ) or (backend == "lexical" and embeddings is not None):
        raise ValueError(f"Tệp chỉ mục không khớp backend {backend} ở {index_dir}.")
    return retriever


def build_systems(config, chosen, index_dir, offline_full, *, retrieval_backend=None):
    rag_config = PROJECT_ROOT / config["rag_config"]
    client_a = (
        build_llm_client(load_config(rag_config))
        if {"llm_a", "basic_rag"}.intersection(chosen) or ("full" in chosen and not offline_full)
        else None
    )
    if client_a is not None and not client_a.is_configured:
        raise ValueError("Cần GEMINI_API_KEY cho cấu hình dùng LLM A.")
    client_b = llm_b_client(config["llm_b"]) if "llm_b" in chosen else None
    if client_a is not None and client_b is not None and client_a.model == client_b.model:
        raise ValueError("Hãy chọn hai mã mô hình khác nhau cho LLM A và LLM B.")
    client_a = TrackedModel(client_a) if client_a is not None else None
    client_b = TrackedModel(client_b) if client_b is not None else None

    retriever = (
        checked_retriever(rag_config, index_dir, retrieval_backend=retrieval_backend)
        if {"basic_rag", "full"}.intersection(chosen)
        else None
    )
    top_k = config["top_k"]
    retrieval_settings = {}
    if retriever is not None:
        manifest = retriever.index.manifest
        retrieval_settings = {
            "top_k": top_k, "backend": manifest.get("backend"),
            "index_version": manifest.get("index_version"), "corpus_sha256": manifest.get("corpus_sha256"),
            "index_manifest_sha256": file_sha256(index_dir / "manifest.json"),
            "parameters": load_config(rag_config).get("retrieval"),
        }
    systems = {}
    if "llm_a" in chosen:
        systems["llm_a"] = (lambda case: baseline_answer(client_a, case), client_a, {})
    if "llm_b" in chosen:
        systems["llm_b"] = (lambda case: baseline_answer(client_b, case), client_b, {})
    if "basic_rag" in chosen:
        systems["basic_rag"] = (
            lambda case: baseline_answer(client_a, case, retriever=retriever, top_k=top_k),
            client_a, retrieval_settings,
        )
    if "full" in chosen:
        pipeline = LegalRAGPipeline(
            config_path=rag_config, retriever=retriever, llm_client=client_a,
            use_llm=not offline_full,
        )
        systems["full"] = (
            lambda case: pipeline.run(**case, top_k=top_k), None if offline_full else client_a,
            {**retrieval_settings, "pipeline": {
                "use_llm_router": pipeline.use_llm_router,
                "use_llm_synthesizer": pipeline.use_llm_synthesizer,
                "fallback_to_rule_router": pipeline.fallback_to_rule_router,
                "fallback_to_template_synthesizer": pipeline.fallback_to_template_synthesizer,
            }},
        )
    return systems


def run_status(result):
    trace = result.get("rag_trace") or {}
    sources = []
    if (trace.get("router") or {}).get("source") == "rule_fallback":
        sources.append("rule_fallback")
    synthesis = (trace.get("synthesis") or {}).get("source") or ""
    if synthesis.startswith("template_fallback"):
        sources.append(synthesis)
    if (
        not str(result.get("answer_text") or "").strip()
        or synthesis in {"error_passthrough", "llm_error", "router_error"}
        or (result.get("state") in {"error", "invalid_input"} and not sources)
    ):
        return "error", sources
    return ("fallback" if sources else "ok"), sources


def run_cases(cases, systems, target, config_id, *, run_id, metadata, offline_full=False,
              delay_seconds=0, retry_delay_seconds=5):
    total = errors = fallbacks = attempts = model_calls = 0
    next_start = 0.0
    for row in cases:
        case = case_input(row)
        prompt_input = {key: case[key] for key in ("situation", "question")}
        for system_id, (answer, model, settings) in systems.items():
            for attempt in (1, 2):
                remaining = next_start - time.perf_counter()
                if remaining > 0:
                    time.sleep(remaining)
                started = time.perf_counter()
                next_start = started + delay_seconds
                if model is not None:
                    model.calls.clear()
                try:
                    result = answer(prompt_input)
                except Exception as error:
                    result = {"state": "error", "error_type": type(error).__name__, "reason": str(error)}
                calls = model.calls if model is not None else []
                status, sources = run_status(result)
                retry_reasons = [call["retry_reason"] for call in calls if call["status"] == "error"]
                retry = (
                    attempt == 1 and status == "error" and result.get("state") != "invalid_input"
                    and bool(retry_reasons) and all(retry_reasons)
                )
                write_row(target, {
                    "case_id": case["case_id"], "system_id": system_id, "config_id": config_id,
                    "run_id": run_id, "attempt": attempt, "selected_for_scoring": not retry,
                    "execution_mode": "offline" if system_id == "full" and offline_full else "live",
                    "run_status": status, "fallback_sources": sources,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                    "retry_reasons": retry_reasons, "model_calls": calls,
                    "settings": {**settings, "llm": model.settings() if model is not None else None},
                    "run_metadata": metadata, "output": result,
                })
                target.flush()
                attempts += 1
                model_calls += len(calls)
                print(f"{case['case_id']} {system_id} lượt {attempt} {status}", flush=True)
                if not retry:
                    break
                next_start = max(next_start, time.perf_counter() + retry_delay_seconds)
            total += 1
            errors += status == "error"
            fallbacks += bool(sources)
    return total, errors, fallbacks, attempts, model_calls


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=PILOT_FILE)
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--criteria", type=Path, help="JSONL nhãn và cờ áp dụng theo ca.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--systems", nargs="+", choices=SYSTEMS, default=SYSTEMS[:3])
    parser.add_argument("--index-dir", type=Path, default=PROJECT_ROOT / "rag/index_store")
    parser.add_argument("--retrieval-backend", choices=("hybrid", "lexical"), help="Backend của chỉ mục thực nạp.")
    parser.add_argument("--offline-full", action="store_true")
    parser.add_argument("--delay-seconds", type=float, default=0, help="Khoảng cách tối thiểu giữa hai lượt gọi.")
    parser.add_argument("--retry-delay-seconds", type=float, default=5, help="Thời gian đợi trước khi thử lại.")
    parser.add_argument("--code-revision", help="SHA hoặc mô tả bản mã dùng cho lượt chạy.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.offline_full and "full" not in args.systems:
        parser.error("--offline-full yêu cầu chọn hệ full.")
    if any(not math.isfinite(value) or value < 0 for value in (args.delay_seconds, args.retry_delay_seconds)):
        parser.error("Thời gian đợi phải là số hữu hạn không âm.")
    try:
        config = load_config(args.config)
        cases = read_cases(args.cases)
        if args.criteria or args.split == "holdout" or any(case.get("split") == "holdout" for case in cases):
            case_criteria(cases, args.criteria, split=args.split)
        outside_repo(args.output)
        metadata = {
            "split": args.split, "code_revision": args.code_revision,
            "python_version": python_version(),
            "cases_sha256": file_sha256(args.cases),
            "criteria_sha256": file_sha256(args.criteria) if args.criteria else None,
            "rubric_sha256": file_sha256(RUBRIC_FILE),
            "config_sha256": file_sha256(args.config),
            "rag_config_sha256": file_sha256(PROJECT_ROOT / config["rag_config"]),
            "delay_seconds": args.delay_seconds, "retry_delay_seconds": args.retry_delay_seconds,
        }
        systems = build_systems(
            config, args.systems, args.index_dir, args.offline_full, retrieval_backend=args.retrieval_backend,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as target:
            total, errors, fallbacks, attempts, calls = run_cases(
                cases, systems, target, config["config_id"], offline_full=args.offline_full,
                delay_seconds=args.delay_seconds, retry_delay_seconds=args.retry_delay_seconds,
                run_id=uuid4().hex, metadata=metadata,
            )
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{total} lượt chấm, {errors} lỗi, {fallbacks} fallback, {attempts} lần thử, "
          f"{calls} lần gọi giao diện mô hình. Kết quả lưu tại {args.output}.")
    return int(errors > 0)


if __name__ == "__main__":
    raise SystemExit(main())
