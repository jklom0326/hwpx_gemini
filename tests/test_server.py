"""MCP HTTP 흐름: 도구 목록과 생성 → 내려받기 → validate PASS(로컬 포트).

검증: py -3 tests/test_server.py
"""

from helpers import SECRET, check, compose, finish, local_path, request, rpc, section_xml, start_server

import json  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

import validate as validate_mod  # noqa: E402

from plan_samples import SCIENCE_FAIR  # noqa: E402

port = start_server()

status, reply = rpc(port, "initialize", {"protocolVersion": "2025-06-18"})
check("initialize", status == 200 and reply["result"]["serverInfo"]["name"] == "hwpx_gemini", str(reply))
status, reply = rpc(port, "tools/list")
names = [t["name"] for t in reply["result"]["tools"]]
check("tools/list: the seven tools", names == ["upload_link", "read_hwpx", "edit_hwpx", "create_hwpx", "compose_hwpx", "slots_hwpx", "check_hwpx"],
      str(names))
status, reply = rpc(port, "ping")
check("ping", status == 200 and reply["result"] == {})
status, reply = rpc(port, "tools/call", {"name": "unknown_hwpx", "arguments": {}})
check("unknown tool → -32602", reply.get("error", {}).get("code") == -32602, str(reply))

err, res = compose(port, SCIENCE_FAIR)
check("compose: ok", not err and res["download_url"].startswith(f"http://127.0.0.1:{port}/download?d="), str(res)[:300])
check("compose: blanks reported", not err and "[장소]" in res.get("blanks", []), str(res)[:300])
check("compose: filename from title", not err and res["filename"] == "한빛중 과학 탐구 발표대회 운영 계획(안).hwpx", str(res)[:200])
status, headers, data = request(port, "GET", local_path(res["download_url"]))
check("download: 200 hwpx", status == 200 and headers.get("content-type") == "application/hwp+zip" and data[:2] == b"PK",
      str(status))
check("download: attachment filename", "attachment" in headers.get("content-disposition", ""))
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "plan.hwpx"
    path.write_bytes(data)
    errors = validate_mod.validate(str(path))
check("download: validate PASS", errors == [], str(errors[:3]))
check("download: title in document", SCIENCE_FAIR["title"] in section_xml(data))
status, headers, body = request(port, "HEAD", local_path(res["download_url"]))
check("download: HEAD has no body", status == 200 and body == b"")

err, msg = compose(port, {"title": "t", "blocks": []})
check("compose: bad input is a tool error (not a crash)", err and "블록" in msg, str(msg)[:200])

status, _, body = request(port, "GET", "/")
check("home: 200 when configured", status == 200 and SECRET not in body.decode("utf-8"))

# Vercel rewrite 경로도 같은 처리기로 간다
status, reply = rpc(port, "tools/list", path=f"/api/mcp?r=mcp&k={SECRET}")
check("vercel rewrite path works", status == 200 and "result" in reply)

# Content-Length 없이 chunked로 보내는 앱
body = json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}).encode()
chunked = f"{len(body):x}\r\n".encode() + body + b"\r\n0\r\n\r\n"
status, _, data = request(port, "POST", f"/mcp/{SECRET}", chunked,
                          {"Content-Type": "application/json", "Transfer-Encoding": "chunked"})
check("chunked body", status == 200 and json.loads(data)["id"] == 7)

status, _, _ = request(port, "POST", f"/mcp/{SECRET}", json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode())
check("notification → 202", status == 202)
status, _, _ = request(port, "GET", f"/mcp/{SECRET}")
check("GET on mcp → 405", status == 405)

finish()
