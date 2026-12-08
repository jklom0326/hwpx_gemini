"""보안: 비밀 값·링크·큰 입력·로그와 거부 응답의 연결 안정성을 검사한다.

검증: py -3 tests/test_security.py
"""

from helpers import ROOT, SECRET, check, compose, finish, local_path, request, rpc, start_server

import contextlib  # noqa: E402
import http.client  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import secrets  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
import zlib  # noqa: E402

from mcp_server import download_link, protocol  # noqa: E402
from plan_samples import SMALL  # noqa: E402

port = start_server()
ENV = "HWPX_MCP_SECRET"


def all_refused(label: str) -> None:
    """도구·내려받기·홈 모두 거부되는가."""
    s1, _ = rpc(port, "tools/list", key="anything")
    s2, _ = rpc(port, "tools/call", {"name": "compose_hwpx", "arguments": SMALL}, key="")
    s3, _, _ = request(port, "GET", "/download?d=abc")
    s4, _, body = request(port, "GET", "/")
    s5, _ = rpc(port, "tools/list", path="/api/mcp?r=mcp&k=")
    check(f"{label}: every request refused", s1 == 503 and s2 in (404, 503) and s3 == 503 and s4 == 503 and s5 == 503,
          str((s1, s2, s3, s4, s5)))
    check(f"{label}: home says why", ENV in body.decode("utf-8"))


# 1. 비밀 값 없음 → 로컬 서버는 뜨지 않고, 처리기는 모든 요청을 거부한다
env = {k: v for k, v in os.environ.items() if k != ENV}
proc = subprocess.run([sys.executable, str(ROOT / "run_local.py"), "--port", "0"], env=env, capture_output=True,
                      timeout=60)
check("no secret: run_local.py refuses to start (exit 2)", proc.returncode == 2, str(proc.returncode))
proc = subprocess.run([sys.executable, str(ROOT / "run_local.py"), "--port", "0"], env={**env, ENV: "short"},
                      capture_output=True, timeout=60)
check("short secret: run_local.py refuses to start (exit 2)", proc.returncode == 2, str(proc.returncode))

os.environ.pop(ENV)
all_refused("no secret")
os.environ[ENV] = "a" * 20
all_refused("short secret")
os.environ[ENV] = "bad secret with spaces and more than thirty two chars"
all_refused("secret with bad characters")
os.environ[ENV] = SECRET

# 2. 틀린 값 → 404(있다는 것도 숨김), 맞는 값 → 동작
for wrong in ("x", SECRET[:-1], SECRET + "x", SECRET.upper(), "%2e%2e", secrets.token_urlsafe(32)):
    status, reply = rpc(port, "tools/list", key=wrong)
    check(f"wrong secret refused: {wrong[:8]}…", status == 404 and "result" not in (reply or {}), str(status))
status, reply = rpc(port, "tools/list", path="/mcp")
check("no secret in path → 404", status == 404)
status, reply = rpc(port, "tools/list", path="/mcp/")
check("empty secret in path → 404", status == 404)
status, reply = rpc(port, "tools/list", path="/api/mcp?r=mcp&k=wrong")
check("wrong secret via rewrite path → 404", status == 404)
status, reply = rpc(port, "tools/list", path=f"/api/mcp?r=mcp")
check("no secret via rewrite path → 404", status == 404)
status, _, _ = request(port, "OPTIONS", "/mcp/wrong")
check("OPTIONS with wrong secret → 404", status == 404)
# 거부 응답 전에 본문을 읽어 버리는가: 본문을 남긴 채 닫으면 Windows가 연결을 끊어(RST) 응답을 잃는다
padded = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "pad": "x" * 60000}).encode()
lost = []
for i in range(40):
    try:
        st, _, _ = request(port, "POST", "/mcp/wrong" if i % 2 else "/api/mcp?r=mcp&k=wrong", padded)
        if st != 404:
            lost.append(st)
    except (ConnectionError, http.client.HTTPException) as exc:
        lost.append(type(exc).__name__)
check("wrong secret with a body: 40/40 answered 404 (no reset)", not lost, str(lost[:5]))
conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)   # 같은 연결로 거부 두 번 → 둘 다 404
for _ in range(2):
    conn.request("POST", "/mcp/wrong", body=padded, headers={"Content-Length": str(len(padded))})
    resp = conn.getresponse()
    resp.read()
    check("keep-alive: refused request does not spill into the next", resp.status == 404, str(resp.status))
status, reply = rpc(port, "tools/list")
check("right secret works", status == 200 and reply["result"]["tools"][0]["name"] == "upload_link")

# 3. 내려받기 링크: 추측·위조·남의 서버·만료는 실패
err, res = compose(port, SMALL)
path = local_path(res["download_url"])
token = path.split("d=", 1)[1]
status, _, _ = request(port, "GET", path)
check("real link works", status == 200)
for label, guess in (("random token", secrets.token_urlsafe(len(token) * 3 // 4)),
                     ("empty token", ""), ("one char changed", token[:-5] + ("A" if token[-5] != "A" else "B") + token[-4:]),
                     ("truncated", token[:-10]), ("too long", "A" * 10000)):
    status, _, body = request(port, "GET", f"/download?d={guess}")
    check(f"guessed link fails: {label}", status == 404 and not body.startswith(b"PK"), str(status))
os.environ[ENV] = "another-deployers-secret-" + "y" * 20
other = download_link.make_token({"p": {"kind": "compose", "title": "t", "blocks": []}})
os.environ[ENV] = SECRET
status, _, _ = request(port, "GET", f"/download?d={other}")
check("link made with another secret fails", status == 404)
os.environ[ENV] = "another-deployers-secret-" + "y" * 20
status, _, _ = request(port, "GET", path)
check("old links stop working when the secret changes", status == 404)
os.environ[ENV] = SECRET
expired = download_link.make_token({"p": {"kind": "compose"}}, ttl=-1)
status, _, _ = request(port, "GET", f"/download?d={expired}")
check("expired link fails", status == 404)
# 서명은 맞지만 풀면 큰 내용(압축 폭탄) → 열지 않는다
bomb = {"p": {"kind": "compose", "title": "a" * (600 * 1024)}}
plain_size = len(zlib.compress(json.dumps(bomb).encode(), 9))
bomb_token = download_link.make_token(bomb)
check("compression bomb: token small but refused", bomb_token is not None and plain_size < 5000
      and download_link.read_token(bomb_token) is None, str(plain_size))
# 링크 속 입력은 다시 검사한다(서명이 맞아도 상한을 넘으면 만들지 않음)
fat = download_link.make_token({"p": {"kind": "compose", "title": "t",
                                      "blocks": [{"type": "text", "text": "가"}] * 401}})
status, _, body = request(port, "GET", f"/download?d={fat}")
check("signed but over-limit input re-checked", status == 400 and not body.startswith(b"PK"), str(status))

# 4. 남용: 큰 본문, 깊은 JSON, 배치, 이상한 Host
conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)   # 머리만 보낸다: 서버는 본문을 읽기 전에 거절한다
conn.putrequest("POST", f"/mcp/{SECRET}")
conn.putheader("Content-Length", str(protocol.MAX_BODY_BYTES + 10))
conn.endheaders()
status = conn.getresponse().status
check("body over limit → 413", status == 413)
status, _, _ = request(port, "POST", f"/mcp/{SECRET}", b"[" * 100000 + b"]" * 100000)
check("deeply nested JSON → 413 or 400 (no crash)", status in (400, 413), str(status))
status, _, _ = request(port, "POST", f"/mcp/{SECRET}", b"[" * 50000 + b"]" * 50000)
check("deeply nested JSON under limit → 400", status == 400, str(status))
status, _, _ = request(port, "POST", f"/mcp/{SECRET}", json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "ping"}]).encode())
check("batch refused", status == 400)
BROKEN_CHUNKED = b"zz" + bytes([13, 10]) + b"{}" + bytes([13, 10]) + b"0" + bytes([13, 10]) * 2   # 크기 줄이 16진수가 아님
status, _, _ = request(port, "POST", f"/mcp/{SECRET}", BROKEN_CHUNKED, {"Transfer-Encoding": "chunked"})
check("broken chunked body → 400", status == 400)
status, _, _ = request(port, "POST", f"/mcp/{SECRET}", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "compose_hwpx", "arguments": SMALL}}).encode(), {"Host": "evil host/"})
check("bad Host header → 400 (no link to another site)", status == 400)
too_long = {"title": "t", "blocks": [{"type": "text", "text": "가" * 5001}]}
err, msg = compose(port, too_long)
check("text over limit is refused", err and "5000" in str(msg), str(msg)[:200])

# 5. 로그: 도구 이름·시간·결과만. 비밀 값·문서 글·오류 글은 남기지 않는다
buf = io.StringIO()
with contextlib.redirect_stderr(buf):
    compose(port, {**SMALL, "title": "로그에 남으면 안 되는 제목"})
    compose(port, {"title": "오류 글에 든 이름", "blocks": [{"type": "nope", "text": "비밀 내용"}]})
    time.sleep(0.2)
log = buf.getvalue()
check("log has tool lines", log.count("[tool] compose_hwpx") == 2, log)
check("log has no secret, titles or error text", SECRET not in log and "로그에" not in log and "이름" not in log
      and "비밀" not in log and "nope" not in log, log)

finish()
