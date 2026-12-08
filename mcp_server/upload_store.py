"""올린 HWPX와 고친 결과를 파일 이름까지 봉해 선택 보관소에 맡긴다.

암호문은 128비트 파일 번호에 묶이고, 서명과 현재 링크 수명 검사를 통과해야 열린다.
실행·검증: py -3 tests/test_upload.py (가짜 보관소·시계, 네트워크 없음).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import unquote

from mcp_server import auth, blob_store, download_link

PREFIX = "uploads/"
PURPOSE = "upload-link"
VERSION = b"\x01"
NONCE_BYTES = 16
TAG_BYTES = 32
MAX_UPLOAD_BYTES = 3 * 1024 * 1024
MAX_STORED_BYTES = MAX_UPLOAD_BYTES + 4096
FILE_ID_RE = re.compile(r"[A-Za-z0-9_-]{22}")
INVALID_LINK = "링크가 만료되었거나 올바르지 않습니다. AI에게 올리기 링크를 다시 달라고 해 주세요"
SUCCESS = "올렸습니다. AI 대화로 돌아가 '올렸어'라고 말해 주세요"


class UploadError(Exception):
    """올리기 화면에 보여 줄 상태와 설명."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def enabled() -> bool:
    return blob_store.enabled()


def new_file_id() -> str:
    return secrets.token_urlsafe(16)


def _valid_id(file_id: object) -> bool:
    return isinstance(file_id, str) and FILE_ID_RE.fullmatch(file_id) is not None


def _keys() -> tuple[bytes, bytes] | None:
    root = auth.derived_key("upload-file")
    if root is None:
        return None
    return (hmac.new(root, b"enc", hashlib.sha256).digest(),
            hmac.new(root, b"mac", hashlib.sha256).digest())


def _xor(data: bytes, key: bytes, nonce: bytes) -> bytes:
    stream = download_link._keystream(key, nonce, len(data))
    return (int.from_bytes(data, "big") ^ int.from_bytes(stream, "big")).to_bytes(len(data), "big")


def _name(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if c not in '\\/:*?"<>|'
                   and not unicodedata.category(c).startswith("C"))[:120].strip()
    return name if name.lower().endswith(".hwpx") else "문서.hwpx"


def make_upload_url(base: str) -> tuple[str, str]:
    file_id = new_file_id()
    token = download_link.make_token({"u": file_id}, purpose=PURPOSE) if enabled() else None
    if token is None:
        raise UploadError(404, INVALID_LINK)
    return f"{base}/upload?u={token}", file_id


def upload_target(token: str) -> str | None:
    if not enabled():
        return None
    claims = download_link.read_token(token, purpose=PURPOSE)
    file_id = claims.get("u") if claims is not None else None
    return file_id if _valid_id(file_id) else None


def _seal(file_id: str, data: bytes, name: str) -> bytes:
    keys = _keys()
    minutes = download_link.ttl_minutes()
    if not enabled() or keys is None or minutes is None:
        raise blob_store.BlobError("올린 파일 보관 설정을 쓸 수 없습니다")
    enc, mac = keys
    now = int(download_link.time.time())
    header = json.dumps({"iat": now, "exp": now + minutes * 60, "n": name},
                        ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    plain = len(header).to_bytes(4, "big") + header + data
    nonce = secrets.token_bytes(NONCE_BYTES)
    cipher = _xor(plain, enc, nonce)
    tag = hmac.new(mac, VERSION + file_id.encode("ascii") + nonce + cipher, hashlib.sha256).digest()
    return VERSION + nonce + tag + cipher


def _put(file_id: str, data: bytes, name: str) -> None:
    sealed = _seal(file_id, data, name)
    minutes = download_link.ttl_minutes()
    if minutes is None:
        raise blob_store.BlobError("올린 파일 보관 설정을 쓸 수 없습니다")
    blob_store.put(file_id, sealed, blob_store.ttl_days(minutes), prefix=PREFIX,
                   content_type="application/octet-stream")


def _check_file(data: bytes) -> None:
    from mcp_server import inputs

    if not data:
        raise UploadError(400, "빈 파일은 올릴 수 없습니다")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(413, "파일은 3MB까지 올릴 수 있습니다")
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise UploadError(415, "한글에서 HWPX로 저장해 올려 주세요")
    try:
        with tempfile.TemporaryDirectory(prefix="hwpx-upload-") as tmp:
            path = Path(tmp) / "document.hwpx"
            path.write_bytes(data)
            inputs.check_zip_safety(path)
    except inputs.InputError as exc:
        raise UploadError(400, str(exc)) from None
    except OSError:
        raise UploadError(502, "파일을 검사할 수 없습니다. 잠시 뒤 다시 올려 주세요") from None


def accept_upload(token: str, data: bytes, raw_name: str) -> dict:
    file_id = upload_target(token)
    if file_id is None:
        raise UploadError(404, INVALID_LINK)
    _check_file(data)
    name = _name(unquote(raw_name))
    try:
        _put(file_id, data, name)
    except blob_store.BlobError as exc:
        duplicate = exc.status in (409, 412)
        if not duplicate:
            try:
                duplicate = blob_store.get(file_id, MAX_STORED_BYTES, prefix=PREFIX) is not None
            except blob_store.BlobError:
                pass
        if duplicate:
            raise UploadError(409, "이미 올린 링크입니다. 새 링크를 받아 주세요") from None
        raise UploadError(502, "보관 칸에 파일을 맡기지 못했습니다. 잠시 뒤 다시 올려 주세요") from None
    return {"ok": True, "message": SUCCESS}


def store(data: bytes, name: str) -> str:
    """고친 결과를 새 번호로 봉한다. 실패는 BlobError로 돌려 base64 대체를 허용한다."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise blob_store.BlobError("보관할 파일이 3MB를 넘습니다")
    file_id = new_file_id()
    _put(file_id, data, _name(name))
    return file_id


def _open(file_id: str, raw: bytes, keys: tuple[bytes, bytes]) -> tuple[str, bytes] | None:
    head = len(VERSION) + NONCE_BYTES + TAG_BYTES
    if len(raw) <= head + 4 or len(raw) > MAX_STORED_BYTES or raw[:1] != VERSION:
        return None
    enc, mac = keys
    nonce, tag, cipher = raw[1:1 + NONCE_BYTES], raw[1 + NONCE_BYTES:head], raw[head:]
    want = hmac.new(mac, VERSION + file_id.encode("ascii") + nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, want):
        return None
    plain = _xor(cipher, enc, nonce)
    size = int.from_bytes(plain[:4], "big")
    if not 0 < size <= 2048 or 4 + size >= len(plain):
        return None
    try:
        header = json.loads(plain[4:4 + size].decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(header, dict) or not download_link._is_int(header.get("iat")):
        return None
    name = header.get("n")
    if not isinstance(name, str) or name != _name(name) or not download_link._open_now(header):
        return None
    data = plain[4 + size:]
    return (name, data) if len(data) <= MAX_UPLOAD_BYTES else None


def load(file_id: str) -> tuple[str, bytes] | None:
    keys = _keys()
    if not _valid_id(file_id) or not enabled() or keys is None:
        return None
    try:
        raw = blob_store.get(file_id, MAX_STORED_BYTES, prefix=PREFIX)
    except blob_store.BlobError:
        raw = None
    if raw is None:
        # 없음이거나 보관소를 잠깐 못 읽음: 둘을 가릴 수 없으니 지우지 않는다(멀쩡한 파일을 잃지 않게).
        return None
    opened = _open(file_id, raw, keys)
    if opened is None:
        delete(file_id)                    # 읽었는데 못 엶 = 만료·변조·다른 비밀 값: 지우기를 시도한다
    return opened


def delete(file_id: str) -> None:
    """못 여는 파일을 지운다. 삭제 실패도 파일을 다시 열리게 만들지는 않는다."""
    if not _valid_id(file_id):
        return
    try:
        blob_store.delete(file_id, prefix=PREFIX)
    except blob_store.BlobError:
        pass
