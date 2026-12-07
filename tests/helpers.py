"""시험 공용 도구: 서버 띄우기, MCP 요청, 결과 판정 기록. 시험 파일은 `python tests/<파일>.py`로 따로 돌릴 수 있다."""

from __future__ import annotations

import http.client
import io
import json
import os
import sys
import threading
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SECRET = "test-secret-" + "x" * 30          # 시험용 값(42자). 실제 비밀 값이 아니다.
os.environ["HWPX_MCP_SECRET"] = SECRET

from mcp_server.protocol import McpHandler  # noqa: E402

RESULTS: list[bool] = []


def check(name: str, ok: object, detail: str = "") -> None:
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail and not ok else ""))


def finish() -> None:
    failed = RESULTS.count(False)
    print(f"{len(RESULTS) - failed}/{len(RESULTS)} passed")
    sys.exit(1 if failed or not RESULTS else 0)


def start_server() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), McpHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


def request(port: int, method: str, path: str, body: bytes | None = None,
            headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    hdrs = dict(headers or {})
    if body is not None and "Transfer-Encoding" not in hdrs:
        hdrs.setdefault("Content-Length", str(len(body)))
    conn.request(method, path, body=body, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read()
    return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data


def rpc(port: int, method: str, params: dict | None = None, key: str | None = None,
        path: str | None = None) -> tuple[int, dict | None]:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode()
    status, _, data = request(port, "POST", path or f"/mcp/{SECRET if key is None else key}", body,
                              {"Content-Type": "application/json"})
    try:
        return status, json.loads(data)
    except ValueError:
        return status, None


def compose(port: int, args: dict) -> tuple[bool, object]:
    """(오류인가, 결과 dict 또는 오류 글)."""
    status, reply = rpc(port, "tools/call", {"name": "compose_hwpx", "arguments": args})
    res = (reply or {}).get("result") or {}
    text = (res.get("content") or [{}])[0].get("text", "")
    return bool(res.get("isError")) or status != 200, (text if res.get("isError") else json.loads(text or "null"))


def call(port: int, name: str, args: dict) -> tuple[bool, object]:
    """아무 도구나 부른다. (오류인가, 결과 dict 또는 오류 글)."""
    status, reply = rpc(port, "tools/call", {"name": name, "arguments": args})
    res = (reply or {}).get("result") or {}
    text = (res.get("content") or [{}])[0].get("text", "")
    if status != 200 or not res:
        return True, f"HTTP {status} {reply}"
    return bool(res.get("isError")), (text if res.get("isError") else json.loads(text or "null"))


def local_path(url: str) -> str:
    """http://127.0.0.1:<port>/download?d=… → /download?d=…"""
    return "/" + url.split("://", 1)[1].split("/", 1)[1]


def section_xml(hwpx: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(hwpx)) as zf:
        return zf.read("Contents/section0.xml").decode("utf-8")
