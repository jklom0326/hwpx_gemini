"""내려받기 링크: 문서를 다시 만드는 데 필요한 입력을 암호화해 링크 안에 넣는다. 파일은 어디에도 저장하지 않는다.

무엇을 하나
  - compose_hwpx의 입력(제목·블록 등)을 JSON → zlib 압축 → 암호화 → 서명해 한 줄 토큰으로 만든다.
    링크(/download?d=<토큰>)를 열면 서버가 토큰을 풀어 같은 문서를 다시 만들어 준다.
    그래서 보관소(외부 서비스)가 필요 없고, 로컬과 Vercel에서 같은 코드로 돈다.
  - 암호화: HMAC-SHA256 카운터 모드 키 흐름(표준 라이브러리만). 서명: HMAC-SHA256(16바이트).
    키는 HWPX_MCP_SECRET에서 용도별로 나눠 만든다(auth.derived_key). 비밀 값이 없으면 링크를 만들지도 열지도 않는다.
    비밀 값을 모르면 링크를 만들거나 고칠 수 없고(서명), 링크 주소가 로그에 남아도 문서 내용은 읽히지 않는다(암호화).
  - 수명 1일(exp). 비밀 값을 바꾸면 그 전 링크는 모두 무효.

검증: tests/test_security.py
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import zlib
from typing import Any

from mcp_server import auth

VERSION = b"\x01"
TTL = 24 * 3600
PURPOSE = "download-link"
MAX_TOKEN_CHARS = 9000            # Vercel URL 한도(14KB) 안쪽
MAX_PLAIN_BYTES = 512 * 1024      # 풀었을 때 상한(압축 폭탄 방지)
NONCE_BYTES = 12
TAG_BYTES = 16


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _keys() -> tuple[bytes, bytes] | None:
    root = auth.derived_key(PURPOSE)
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


def make_token(claims: dict[str, Any], ttl: int = TTL) -> str | None:
    """토큰. 비밀 값이 없거나 너무 길면 None."""
    keys = _keys()
    if keys is None:
        return None
    enc, mac = keys
    body = dict(claims, exp=int(time.time()) + ttl)
    plain = zlib.compress(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    nonce = os.urandom(NONCE_BYTES)
    cipher = _xor(plain, _keystream(enc, nonce, len(plain)))
    tag = hmac.new(mac, VERSION + nonce + cipher, hashlib.sha256).digest()[:TAG_BYTES]
    token = _b64(VERSION + nonce + tag + cipher)
    return token if len(token) <= MAX_TOKEN_CHARS else None


def read_token(token: Any) -> dict[str, Any] | None:
    """서명·만료가 맞으면 내용, 아니면 None."""
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_CHARS:
        return None
    keys = _keys()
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
    if not isinstance(claims, dict) or not isinstance(claims.get("exp"), int) or claims["exp"] <= time.time():
        return None
    return claims
