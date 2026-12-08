"""올리기 화면과 바이트 POST 처리. 토큰·파일 이름·문서 글은 기록하지 않는다.

검증: py -3 tests/test_upload.py (가짜 보관소, 로컬 HTTP)
"""

from __future__ import annotations

import secrets
import sys
import time
from urllib.parse import parse_qs, urlsplit

from mcp_server import inputs, upload_store

INVALID = "링크가 만료되었거나 올바르지 않습니다. AI에게 올리기 링크를 다시 달라고 해 주세요"
SUCCESS = "올렸습니다. AI 대화로 돌아가 '올렸어'라고 말해 주세요"

PAGE = """<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>한글 파일 올리기</title>
<style>body{font:17px/1.7 sans-serif;max-width:620px;margin:10vh auto;padding:24px;color:#182b40}
input,button{font:inherit;margin:12px 0;padding:10px;max-width:100%;box-sizing:border-box}
button{background:#163e69;color:white;border:0;border-radius:6px}#message{white-space:pre-wrap}</style>
<main><h1>한글 파일 올리기</h1><p>고칠 한글(HWPX) 파일을 골라 주세요. 최대 3MB입니다.</p>
<p>.hwp 파일은 한글에서 HWPX로 저장해 올려 주세요.</p>
<input id="file" type="file" accept=".hwpx" aria-label="한글 파일 고르기"><br>
<button id="send" type="button">올리기</button><p id="message" role="status"></p></main>
<script nonce="NONCE_VALUE">
const file = document.getElementById('file'), send = document.getElementById('send');
const message = document.getElementById('message');
send.addEventListener('click', async () => {
  const picked = file.files[0];
  if (!picked) { message.textContent = '파일을 골라 주세요'; return; }
  if (picked.size > 3 * 1024 * 1024) { message.textContent = '3MB 이하 파일만 올릴 수 있습니다'; return; }
  if (!picked.size) { message.textContent = '빈 파일은 올릴 수 없습니다'; return; }
  send.disabled = true;
  try {
    const response = await fetch(window.location.href, {method: 'POST', body: picked,
      headers: {'Content-Type': 'application/octet-stream', 'X-File-Name': encodeURIComponent(picked.name)}});
    const result = await response.json();
    message.textContent = response.ok ? (result.message || "올렸습니다. AI 대화로 돌아가 '올렸어'라고 말해 주세요") : result.error;
    if (!response.ok) send.disabled = false;
  } catch (_) { message.textContent = '올리지 못했습니다. 잠시 뒤 다시 해 주세요'; send.disabled = false; }
});
</script></html>"""


def _screen(handler, token: str) -> int:
    valid = upload_store.upload_target(token) is not None
    nonce = secrets.token_urlsafe(18)
    headers = {
        "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; "
                                   "style-src 'unsafe-inline'; connect-src 'self'; form-action 'none'; "
                                   "frame-ancestors 'none'; base-uri 'none'",
        "X-Frame-Options": "DENY",
    }
    status = 200 if valid else 404
    body = PAGE.replace("NONCE_VALUE", nonce) if valid else (
        '<!doctype html><html lang="ko"><meta charset="utf-8"><title>올리기 링크</title><p>' + INVALID + '</p></html>')
    handler._send(status, body.encode("utf-8"), "text/html; charset=utf-8", headers)
    return status


def _post(handler, token: str) -> int:
    # 직접 읽거나 거절한다. _send가 다시 읽으면 큰 요청에서 대기하거나 본문 경계가 뒤틀린다.
    handler._body_read = True
    lengths = handler.headers.get_all("Content-Length", [])
    raw_length = lengths[0] if lengths else None
    if len(lengths) != 1 or raw_length is None or not raw_length.isascii() or not raw_length.isdigit():
        handler.close_connection = True
        handler._send_json(411, {"error": "Content-Length가 필요합니다"})
        return 411
    if handler.headers.get("Transfer-Encoding"):
        handler.close_connection = True
        handler._send_json(400, {"error": "파일 바이트와 Content-Length로 올려 주세요"})
        return 400
    # 아주 긴 숫자도 정수 변환 없이 크기를 판정한다.
    digits = raw_length.lstrip("0") or "0"
    if len(digits) > 7 or int(digits) > inputs.MAX_HWPX_BYTES:
        handler.close_connection = True
        handler._send_json(413, {"error": "3MB 이하 파일만 올릴 수 있습니다"})
        return 413
    length = int(digits)
    data = handler.rfile.read(length)
    if len(data) != length:
        handler.close_connection = True
        handler._send_json(400, {"error": "파일을 끝까지 받지 못했습니다"})
        return 400
    try:
        upload_store.accept_upload(token, data, handler.headers.get("X-File-Name", ""))
    except upload_store.UploadError as exc:
        handler._send_json(exc.status, {"error": str(exc)})
        return exc.status
    handler._send_json(200, {"ok": True, "message": SUCCESS})
    return 200


def handle(handler, method: str) -> None:
    """설정을 검사한 /upload 요청만 받는다. method는 HEAD도 GET으로 들어온다."""
    started = time.monotonic()
    status = 500
    try:
        token = parse_qs(urlsplit(handler.path).query).get("u", [""])[0]
        if method == "GET":
            status = _screen(handler, token)
        elif method == "POST":
            status = _post(handler, token)
        else:
            status = 405
            handler._send(405, b'{"error":"use GET or POST"}', extra={"Allow": "GET, HEAD, POST"})
    finally:
        ms = int((time.monotonic() - started) * 1000)
        outcome = "ok" if status == 200 else f"error {status}"
        print(f"[upload] {ms}ms {outcome}", file=sys.stderr, flush=True)
