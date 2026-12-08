"""내려받기 링크: 문서를 다시 만드는 데 필요한 입력을 암호화해 토큰으로 만든다. 만든 문서는 저장하지 않는다
(올린 파일을 고친 결과만 예외: 보관 칸에 암호문으로 두고 링크에는 그 번호 {"fid"}를 담는다, upload_store.py).

무엇을 하나
  - compose_hwpx의 입력(제목·블록 등)을 JSON → zlib 압축 → 암호화 → 서명해 한 줄 토큰으로 만든다.
    링크(/download?d=<토큰>)를 열면 서버가 토큰을 풀어 같은 문서를 다시 만들어 준다.
    그래서 보관소(외부 서비스)가 필요 없고, 로컬과 Vercel에서 같은 코드로 돈다.
  - 암호화: HMAC-SHA256 카운터 모드 키 흐름(표준 라이브러리만). 서명: HMAC-SHA256(16바이트).
    키는 HWPX_MCP_SECRET에서 용도별로 나눠 만든다(auth.derived_key). 비밀 값이 없으면 링크를 만들지도 열지도 않는다.
    비밀 값을 모르면 링크를 만들거나 고칠 수 없고(서명), 링크 주소가 로그에 남아도 문서 내용은 읽히지 않는다(암호화).
  - 수명(보관 시간): 기본 1일(24시간). 배포한 사람이 환경 변수 HWPX_LINK_TTL_MINUTES(분, 정수 5~1440)로 바꾼다.
    틀린 값(글자·소수·부호·0·5 미만·1440 초과)이면 ttl_problem()이 이유를 말하고, 서버는 비밀 값이 없을 때처럼
    / 를 빼고 모든 요청을 거부한다(링크를 만들지도 열지도 않는다). 그래서 틀린 값으로 링크가 더 오래 열리는 길이 없다.
    링크는 exp와 '만든 시각(iat) + 지금 설정' 중 이른 때까지만 열린다. 설정을 줄이면 이미 나간 링크도 그만큼 줄어든다
    (iat가 없는 옛 링크는 모두 1일짜리였으므로 exp - 1일을 만든 시각으로 본다). 비밀 값을 바꾸면 그 전 링크는 모두 무효.
  - 짧은 링크(선택): 보관소(blob_store, BLOB_READ_WRITE_TOKEN)가 켜져 있으면 토큰을 128비트 무작위 이름으로 맡기고
    /d/<이름>(전체 60자 안팎)을 준다. AI 앱(Gemini 웹 앱)은 2천 자 넘는 링크를 답에 옮겨 쓰다 글자를 바꾼다.
    맡긴 것은 토큰(암호문)뿐이고, 받을 때 꺼낸 토큰도 read_token의 서명·만료 검사를 그대로 거친다.
    보관소가 꺼져 있거나 맡기기에 실패하면 긴 링크(/download?d=<토큰>)를 준다.
    보관소는 일 단위로만 지우므로(blob_store.ttl_days) 수명이 지난 짧은 링크를 누가 열면 그 자리에서 지우기를 시도한다.

검증: py -3 tests/test_security.py, py -3 tests/test_short_link.py, py -3 tests/test_upload.py
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import zlib
from typing import Any

from mcp_server import auth, blob_store

VERSION = b"\x01"
TTL_ENV = "HWPX_LINK_TTL_MINUTES"
DEFAULT_TTL_MINUTES = 24 * 60       # 환경 변수가 없거나 비었을 때
MIN_TTL_MINUTES = 5                 # AI가 답을 쓰고 사람이 누를 시간
MAX_TTL_MINUTES = 24 * 60           # 하루보다 오래 열리는 링크는 만들지 않는다
TTL_RE = re.compile(r"[0-9]{1,7}")  # 아스키 숫자만(부호·소수점·단위 글자 없음)
PURPOSE = "download-link"
MAX_TOKEN_CHARS = 9000            # Vercel URL 한도(14KB) 안쪽
MAX_PLAIN_BYTES = 512 * 1024      # 풀었을 때 상한(압축 폭탄 방지)
NONCE_BYTES = 12
TAG_BYTES = 16
SHORT_NAME_BYTES = 16             # 128비트 → 22자
SHORT_NAME_RE = re.compile(r"[A-Za-z0-9_-]{22}")


def ttl_minutes() -> int | None:
    """링크 수명(분). 환경 변수가 없거나 비면 기본 1440. 틀린 값이면 None(서버는 모든 요청을 거부한다)."""
    raw = os.environ.get(TTL_ENV, "").strip()
    if not raw:
        return DEFAULT_TTL_MINUTES
    if not TTL_RE.fullmatch(raw):
        return None
    minutes = int(raw)
    return minutes if MIN_TTL_MINUTES <= minutes <= MAX_TTL_MINUTES else None


def ttl_problem() -> str | None:
    """링크 수명 설정이 왜 쓸 수 없는지(사람이 읽는 말). 쓸 수 있으면 None."""
    if ttl_minutes() is not None:
        return None
    return (f"{TTL_ENV}는 분 단위 정수 {MIN_TTL_MINUTES}~{MAX_TTL_MINUTES}여야 합니다"
            f"(예: 1시간 = 60, 비우면 기본 {DEFAULT_TTL_MINUTES}).")


def ttl_label() -> str:
    """링크가 열리는 시간(사람이 읽는 말, 도구 결과에 싣는다). 예: '1시간', '24시간', '90분'."""
    minutes = ttl_minutes() or 0
    return f"{minutes // 60}시간" if minutes % 60 == 0 else f"{minutes}분"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _keys(purpose: str = PURPOSE) -> tuple[bytes, bytes] | None:
    root = auth.derived_key(purpose)
    if root is None:
        return None
    enc = hmac.new(root, b"enc", hashlib.sha256).digest()
    mac = hmac.new(root, b"mac", hashlib.sha256).digest()
    return enc, mac


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        counter += 1
    return bytes(out[:length])


def _xor(data: bytes, stream: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(data, stream))


def make_token(claims: dict[str, Any], ttl: int | None = None, purpose: str = PURPOSE) -> str | None:
    """토큰. ttl(초, 시험용)을 안 주면 지금 설정(ttl_minutes). 비밀 값이 없거나, 수명 설정이 틀리거나, 너무 길면 None."""
    keys = _keys(purpose)
    minutes = ttl_minutes()
    if keys is None or minutes is None:
        return None
    enc, mac = keys
    now = int(time.time())
    body = dict(claims, iat=now, exp=now + (minutes * 60 if ttl is None else ttl))
    plain = zlib.compress(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    nonce = os.urandom(NONCE_BYTES)
    cipher = _xor(plain, _keystream(enc, nonce, len(plain)))
    tag = hmac.new(mac, VERSION + nonce + cipher, hashlib.sha256).digest()[:TAG_BYTES]
    token = _b64(VERSION + nonce + tag + cipher)
    return token if len(token) <= MAX_TOKEN_CHARS else None


def read_token(token: Any, purpose: str = PURPOSE) -> dict[str, Any] | None:
    """서명·만료가 맞으면 내용, 아니면 None."""
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_CHARS:
        return None
    keys = _keys(purpose)
    if keys is None:
        return None
    enc, mac = keys
    try:
        raw = _unb64(token)
    except ValueError:
        return None
    head = 1 + NONCE_BYTES + TAG_BYTES
    if len(raw) <= head or raw[:1] != VERSION:
        return None
    nonce, tag, cipher = raw[1:1 + NONCE_BYTES], raw[1 + NONCE_BYTES:head], raw[head:]
    want = hmac.new(mac, VERSION + nonce + cipher, hashlib.sha256).digest()[:TAG_BYTES]
    if not hmac.compare_digest(tag, want):
        return None
    plain = _xor(cipher, _keystream(enc, nonce, len(cipher)))
    try:
        d = zlib.decompressobj()
        data = d.decompress(plain, MAX_PLAIN_BYTES)
        if d.unconsumed_tail:
            return None
        claims = json.loads(data.decode("utf-8"))
    except (zlib.error, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(claims, dict) or not _open_now(claims):
        return None
    return claims


def _open_now(claims: dict[str, Any]) -> bool:
    """지금 열려 있는가: exp 전이고, 만든 시각 + 지금 설정 수명 전. 수명 설정이 틀리면 열지 않는다."""
    minutes = ttl_minutes()
    exp = claims.get("exp")
    if minutes is None or not _is_int(exp):
        return False
    iat = claims.get("iat")
    made = iat if _is_int(iat) else exp - DEFAULT_TTL_MINUTES * 60    # iat 없는 옛 링크는 모두 1일짜리였다
    now = time.time()
    return now < exp and now < made + minutes * 60


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def make_url(base: str, claims: dict[str, Any]) -> str | None:
    """내려받기 링크. 보관소가 켜져 있으면 짧은 /d/<이름>, 아니면(또는 맡기기 실패) 긴 /download?d=<토큰>.
    토큰을 못 만들면(비밀 값 없음·너무 김) None."""
    token = make_token(claims)
    if token is None:
        return None
    if blob_store.enabled():
        name = secrets.token_urlsafe(SHORT_NAME_BYTES)
        try:
            blob_store.put(name, token.encode("ascii"), blob_store.ttl_days(ttl_minutes() or DEFAULT_TTL_MINUTES))
            return f"{base}/d/{name}"
        except blob_store.BlobError:
            pass
    return f"{base}/download?d={token}"


def read_short(name: Any) -> dict[str, Any] | None:
    """짧은 링크 이름 → 링크 속 내용. 이름 꼴이 틀리거나, 보관소에 없거나, 토큰 검사(서명·만료)가 틀리면 None."""
    if not isinstance(name, str) or not SHORT_NAME_RE.fullmatch(name):
        return None
    data = blob_store.get(name, MAX_TOKEN_CHARS)
    if data is None:
        return None
    try:
        claims = read_token(data.decode("ascii"))
    except UnicodeDecodeError:
        claims = None
    if claims is None and ttl_minutes() is not None:
        _forget(name)                              # 지났거나 못 쓰는 것: 보관소의 일 단위 삭제를 기다리지 않는다
    return claims


def _forget(name: str) -> None:
    try:
        blob_store.delete(name)
    except blob_store.BlobError:
        pass                                       # 못 지워도 보관소가 일 단위로 지운다
