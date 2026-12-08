"""열린 /mcp 주소의 도구·링크·사용 상한과 기본 열쇠 주소의 호환성을 확인한다.

실행·검증: py -3 tests/test_open_address.py (tests/run_all.py에서도 실행).
환경 변수는 종료 시 복원하고, 보관소는 끈다. 통신은 로컬 시험 서버만 사용한다.
"""

import os

ENV_NAMES = ("HWPX_MCP_OPEN", "HWPX_MCP_SECRET", "HWPX_LINK_TTL_MINUTES", "BLOB_READ_WRITE_TOKEN")
ORIGINAL_ENV = {name: os.environ.get(name) for name in ENV_NAMES}

from helpers import ROOT, SECRET, check, finish, local_path, request, rpc, start_server  # noqa: E402

import http.client  # noqa: E402
import json  # noqa: E402
import secrets  # noqa: E402
import tempfile  # noqa: E402
from urllib.parse import parse_qs, urlsplit  # noqa: E402

from mcp_server import auth, download_link, inputs, protocol  # noqa: E402
from plan_samples import SMALL  # noqa: E402

DOCUMENT = {"title": "안내문", "blocks": [{"type": "text", "text": "활동을 안내합니다."}]}


def test_settings() -> None:
    """매번 환경 변수를 읽고, 빈 값·0·1만 허용하며 서명 키는 모드와 무관하다."""
    for value, expected in ((None, False), ("", False), ("   ", False), ("0", False),
                            ("1", True), (" 1 ", True), (" 0 ", False), ("yes", None),
                            ("01", None), (" 2 ", None)):
        if value is None:
            os.environ.pop(auth.OPEN_ENV, None)
        else:
            os.environ[auth.OPEN_ENV] = value
        problem = auth.open_problem()
        check(f"setting {value!r}: open_address", auth.open_address() is expected)
        check(f"setting {value!r}: explanation", problem is None if expected is not None else
              bool(problem and auth.OPEN_ENV in problem and "1 또는 0" in problem))
    os.environ[auth.OPEN_ENV] = "0"
    closed_key = auth.derived_key(download_link.PURPOSE)
    os.environ[auth.OPEN_ENV] = "1"
    check("open mode preserves signing key", closed_key is not None
          and auth.derived_key(download_link.PURPOSE) == closed_key)


def make_document(port: int, name: str, args: dict) -> dict:
    status, reply = rpc(port, "tools/call", {"name": name, "arguments": args}, path="/mcp")
    result = (reply or {}).get("result") or {}
    check(f"open {name}: HTTP 200 and no tool error", status == 200 and bool(result)
          and not result.get("isError"), str(status))
    text = (result.get("content") or [{}])[0].get("text", "")
    try:
        made = json.loads(text)
    except (TypeError, ValueError):
        made = None
    made = made if isinstance(made, dict) else {}
    check(f"open {name}: download_url returned", bool(made.get("download_url")))
    return made


def check_download(port: int, label: str, made: dict) -> None:
    url = made.get("download_url")
    status, data = None, b""
    if url:
        status, _, data = request(port, "GET", local_path(url))
    check(f"open {label}: download is HTTP 200 ZIP", status == 200 and data.startswith(b"PK"), str(status))


def test_open_routes(port: int) -> None:
    status, reply = rpc(port, "initialize", path="/mcp")
    check("open /mcp: initialize returns serverInfo", status == 200
          and bool((reply or {}).get("result", {}).get("serverInfo")), str(status))
    status, reply = rpc(port, "tools/list", path="/mcp")
    names = [tool.get("name") for tool in (reply or {}).get("result", {}).get("tools", [])]
    check("open /mcp: tools/list returns tools", status == 200 and "create_hwpx" in names
          and "compose_hwpx" in names, str(status))
    for path in ("/mcp/", "/api/mcp?r=mcp", "/api/mcp?r=mcp&k="):
        status, reply = rpc(port, "initialize", path=path)
        check(f"open {path}: initialize 200", status == 200
              and bool((reply or {}).get("result", {}).get("serverInfo")), str(status))
    old_paths = (f"/mcp/{SECRET}", f"/mcp/{secrets.token_hex(16)}", f"/api/mcp?r=mcp&k={SECRET}")
    for number, path in enumerate(old_paths, 1):
        status, _ = rpc(port, "initialize", path=path)
        check(f"open: old keyed route {number} refused", status == 404, str(status))
    made = make_document(port, "create_hwpx", DOCUMENT)
    check_download(port, "create_hwpx", made)
    made = make_document(port, "compose_hwpx", SMALL)
    check_download(port, "compose_hwpx", made)
    status, _, body = request(port, "GET", "/")
    text = body.decode("utf-8")
    check("open home: 200, /mcp guidance, no secret", status == 200 and "/mcp" in text
          and "HWPX 문서 MCP 서버가 켜져 있습니다." in text and SECRET not in text, str(status))


def test_limits(port: int) -> None:
    # test_security.py처럼 본문 없이 머리만 보내도 상한을 즉시 검사해야 한다.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest("POST", "/mcp")
        conn.putheader("Content-Length", str(protocol.MAX_BODY_BYTES + 1))
        conn.endheaders()
        response = conn.getresponse()
        check("open: oversized Content-Length refused with 413", response.status == 413, str(response.status))
        response.read()
    finally:
        conn.close()
    # test_inputs.py의 3MB 초과 base64 도구 호출을 열린 주소로 그대로 보낸다.
    status, reply = rpc(port, "tools/call", {"name": "read_hwpx", "arguments": {
        "hwpx_base64": "A" * (inputs.MAX_B64_CHARS + 4)}}, path="/mcp")
    result = (reply or {}).get("result") or {}
    check("open: hwpx input over 3MB refused", 400 <= status < 500 or
          (status == 200 and result.get("isError") is True), str(status))
    os.environ[download_link.TTL_ENV] = "60"
    made = make_document(port, "create_hwpx", DOCUMENT)
    check("open: 60-minute link label", "link_open_for" not in made or made["link_open_for"] == "1시간")
    parts = urlsplit(made.get("download_url", ""))
    token = parse_qs(parts.query).get("d", [""])[0]
    claims = download_link.read_token(token)
    check("open: storage disabled gives long link", parts.path == "/download" and bool(token))
    check("open: token lifetime is 3600 seconds", bool(claims)
          and claims.get("exp", 0) - claims.get("iat", 0) == 3600)
    os.environ[download_link.TTL_ENV] = "abc"
    check("open: invalid TTL refuses /mcp with 503", rpc(port, "initialize", path="/mcp")[0] == 503)
    check("open: invalid TTL closes download link", request(port, "GET", "/download?d=" + token)[0] == 503)
    os.environ.pop(download_link.TTL_ENV, None)


def test_invalid_config(port: int) -> None:
    os.environ.pop(auth.ENV_NAME, None)
    check("open: missing secret refuses /mcp with 503", rpc(port, "initialize", path="/mcp")[0] == 503)
    check("open: missing secret refuses download with 503", request(port, "GET", "/download?d=x")[0] == 503)
    os.environ[auth.ENV_NAME] = SECRET
    os.environ[auth.OPEN_ENV] = "yes"
    check("invalid open setting: /mcp 503", rpc(port, "initialize", path="/mcp")[0] == 503)
    status, _, body = request(port, "GET", "/")
    check("invalid open setting: home 503 explains variable", status == 503
          and auth.OPEN_ENV in body.decode("utf-8") and SECRET.encode() not in body, str(status))
    for path in ("/download?d=x", "/upload?u=x", "/d/" + "a" * 22, "/missing"):
        check(f"invalid open setting: {path} 503", request(port, "GET", path)[0] == 503)


def test_closed_routes(port: int) -> None:
    for value in (None, "", "0"):
        if value is None:
            os.environ.pop(auth.OPEN_ENV, None)
        else:
            os.environ[auth.OPEN_ENV] = value
        for path in ("/mcp", "/mcp/", "/api/mcp?r=mcp", "/api/mcp?r=mcp&k="):
            check(f"closed {value!r}: {path} 404", rpc(port, "initialize", path=path)[0] == 404)
        status, reply = rpc(port, "initialize", path=f"/mcp/{SECRET}")
        check(f"closed {value!r}: keyed address still works", status == 200
              and bool((reply or {}).get("result", {}).get("serverInfo")), str(status))
    config = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    check("Vercel rewrites /mcp to unkeyed MCP route", any(
        item.get("source") == "/mcp" and item.get("destination") == "/api/mcp?r=mcp"
        for item in config.get("rewrites", [])))


def main() -> None:
    old_tempdir = tempfile.tempdir
    try:
        os.environ[auth.ENV_NAME] = SECRET
        os.environ.pop(download_link.TTL_ENV, None)
        os.environ.pop("BLOB_READ_WRITE_TOKEN", None)
        # 서버가 만드는 임시 문서도 이 저장소 안에서만 생성하고 지운다.
        with tempfile.TemporaryDirectory(prefix="open-address-test-", dir=ROOT) as workdir:
            tempfile.tempdir = workdir
            test_settings()
            port = start_server()
            test_open_routes(port)
            test_limits(port)
            test_invalid_config(port)
            test_closed_routes(port)
    finally:
        tempfile.tempdir = old_tempdir
        for name, value in ORIGINAL_ENV.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    check("changed environment variables restored", all(os.environ.get(name) == value
          for name, value in ORIGINAL_ENV.items()))
    finish()


if __name__ == "__main__":
    main()
