"""Serve the V04 demo locally or check its three scenarios from the terminal."""

import argparse
import errno
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

from rag.corpus import DEFAULT_CONFIG_PATH
from rag.pipeline import LegalRAGPipeline

from evaluation.case_data import PILOT_FILE, PROJECT_ROOT, case_input, read_cases
from evaluation.run_pilots import baseline_answer, checked_retriever


ASSETS = Path(__file__).parent / "assets"
TRANSITION = {
    "case_id": "DEMO-CHUYEN-TIEP",
    "situation": (
        "Cơ quan có thẩm quyền đã tiếp nhận hồ sơ cấp Giấy chứng nhận ngày 01/07/2024. "
        "Đến ngày 01/08/2024 vẫn chưa được cấp Giấy chứng nhận. "
        "Tôi không đề nghị giải quyết theo Luật Đất đai 2024."
    ),
    "question": "Theo quy định chuyển tiếp, áp dụng luật nào về thủ tục và luật nào về thẩm quyền cấp Giấy chứng nhận?",
}


def scenarios():
    pilots = {row["case_id"]: case_input(row) for row in read_cases(PILOT_FILE)}
    return [
        {**TRANSITION, "label": "Chuyển tiếp"},
        {**pilots["PILOT-04"], "label": "Hỏi thêm dữ kiện"},
        {**pilots["PILOT-12"], "label": "Thiếu căn cứ"},
    ]


def scenario_checks(pipeline):
    incompatible_ids = {"L24-D121-K1-b", "ND123_2024-D8-K2-a"}
    present = incompatible_ids.intersection(pipeline.retriever.index.clause_ids)
    reports = []
    for example in scenarios():
        case = case_input(example)
        result = pipeline.run(**case)
        checks = {}
        if case["case_id"] == TRANSITION["case_id"]:
            checks["state"] = result["state"] == "answer"
            checks["both_versions"] = result["applicable_versions"] == {
                "procedure": "V-L13-2014-07-01", "authority": "V-L24-2024-08-01",
            }
            checks["transition_evidence"] = {"L43_2024-D1-K2", "L24-D256-K2"}.issubset(result["evidence_ids"])
        elif case["case_id"] == "PILOT-04":
            checks["state"] = result["state"] == "need_clarification"
            checks["missing_fact"] = "stable_use_start_on" in result["missing_facts"]
            asked = result["clarifying_question"] or ""
            checks["question"] = "18/12/1980" in asked or "18 tháng 12 năm 1980" in asked
        else:
            checks["state"] = result["state"] == "no_evidence"
            checks["index_excludes_required_clauses"] = not present
            checks["empty_citations"] = not result["citations"] and not result["evidence_ids"]
        trace = result.get("rag_trace") or {}
        if pipeline.use_llm_router:
            checks["live_router"] = (trace.get("router") or {}).get("source") == "llm"
        if pipeline.use_llm_synthesizer and case["case_id"] != "PILOT-12":
            checks["live_synthesis"] = (trace.get("synthesis") or {}).get("source") in ("llm", "llm_judge", "llm_judge_repaired")
        reports.append({
            "case_id": case["case_id"], "state": result["state"], "checks": checks,
            "passed": all(checks.values()), "output": result,
        })
    return reports


def chat_answer(pipeline, case, mode):
    """H is the full pipeline; R is the evaluated basic RAG (top 5, no rules, no judge)."""
    if mode == "H":
        return pipeline.run(**case)
    result = baseline_answer(pipeline.llm_client, case, retriever=pipeline.retriever)
    result["citations"] = [
        pipeline.retriever.corpus.format_citation(hit["clause_id"]) for hit in result.get("retrieved_clauses", [])
    ]
    return result


def serve(pipeline, port, live_requested):
    pipeline_lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def send_body(self, status, media_type, body):
            self.send_response(status)
            self.send_header("Content-Type", media_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_body(status, "application/json; charset=utf-8", body)

        def do_GET(self):
            if self.path == "/":
                self.send_body(HTTPStatus.OK, "text/html; charset=utf-8", (ASSETS / "index.html").read_bytes())
            elif self.path == "/api/scenarios":
                self.send_json(HTTPStatus.OK, {
                    "live_requested": live_requested,
                    "backend": pipeline.retriever.index.manifest["backend"],
                })
            else:
                self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self):
            if self.path != "/api/answer":
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            if self.headers.get_content_type() != "application/json":
                self.send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Cần gửi JSON."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:
                    raise ValueError("Nội dung yêu cầu không hợp lệ hoặc quá dài.")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("Cần một đối tượng JSON.")
                case = case_input({**payload, "case_id": "DEMO-CHAT"})
                mode = payload.get("mode", "H")
                if mode not in ("H", "R"):
                    raise ValueError("Chế độ phải là H hoặc R.")
                if mode == "R" and not live_requested:
                    raise ValueError("Chế độ R cần chạy demo với --live.")
            except (UnicodeError, ValueError) as error:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return

            try:
                with pipeline_lock:
                    result = chat_answer(pipeline, case, mode)
            except Exception as error:
                self.log_error("%s: %s", type(error).__name__, error)
                self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {
                    "error": "Hệ thống gặp lỗi khi xử lý. Xem log ở terminal chạy demo.",
                })
                return
            self.send_json(HTTPStatus.OK, result)

    preferred_port = 8000 if port is None else port
    try:
        server = ThreadingHTTPServer(("127.0.0.1", preferred_port), Handler)
    except OSError as error:
        unavailable = (
            error.errno in {errno.EACCES, errno.EADDRINUSE}
            or getattr(error, "winerror", None) in {10013, 10048}
        )
        if port is not None or not unavailable:
            raise
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        print(f"Cổng {preferred_port} không dùng được. Chuyển sang cổng {server.server_port}.", flush=True)

    with server:
        print(f"Demo đang chạy tại http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-dir", type=Path, default=PROJECT_ROOT / "rag/index_store")
    parser.add_argument("--retrieval-backend", choices=("hybrid", "lexical"), help="Backend của chỉ mục thực nạp.")
    parser.add_argument(
        "--port", type=int,
        help="Ưu tiên cổng 8000 khi bỏ qua tùy chọn này. Dùng 0 để hệ điều hành chọn cổng trống.",
    )
    parser.add_argument("--live", action="store_true", help="Sử dụng Gemini theo cấu hình RAG.")
    parser.add_argument("--check", action="store_true", help="Kiểm ba luồng và thoát.")
    parser.add_argument("--output", type=Path, help="Lưu báo cáo JSON từ --check.")
    args = parser.parse_args(argv)
    if args.output is not None and not args.check:
        parser.error("--output yêu cầu --check.")
    try:
        retriever = checked_retriever(
            DEFAULT_CONFIG_PATH, args.index_dir, retrieval_backend=args.retrieval_backend,
        )
        pipeline = LegalRAGPipeline(retriever=retriever, use_llm=args.live)
        if args.live and not pipeline.llm_client.is_configured:
            parser.error("--live cần GEMINI_API_KEY.")
        if args.check:
            checks = scenario_checks(pipeline)
            report = {
                "live_requested": args.live, "backend": retriever.index.manifest["backend"],
                "checks": checks,
            }
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                with args.output.open("x", encoding="utf-8", newline="\n") as target:
                    json.dump(report, target, ensure_ascii=False, indent=2)
                    target.write("\n")
            for row in checks:
                failures = ", ".join(name for name, passed in row["checks"].items() if not passed)
                print(f"{row['case_id']}: {row['state']} — {'PASS' if row['passed'] else failures}")
            return int(not all(row["passed"] for row in checks))
        serve(pipeline, args.port, args.live)
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
