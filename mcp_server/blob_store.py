"""선택 보관소(Vercel Blob, 비공개): 링크 토큰과 올린 파일의 암호문을 구분해 맡긴다.

무엇을 하나
  - 환경 변수 BLOB_READ_WRITE_TOKEN이 있을 때만 켜진다(Vercel에서 Blob 저장소를 프로젝트에 연결하면 들어온다).
    없으면 enabled()가 False이고 서버는 지금처럼 긴 링크(/download?d=<토큰>)를 준다.
  - 링크 토큰과 봉한 파일은 각각 links/·uploads/ 아래 맡긴다. 비밀 값·문서 글은 맡기지 않는다.
  - 저장소는 비공개(private)라 보관소 주소를 알아도 이 토큰 없이는 못 읽는다.
  - 자동 삭제(x-ttl-days)는 Vercel Blob이 일 단위(1~730일, UTC 자정에 처리, 적어도 그 일수는 남음)로만 한다.
    링크 수명이 1시간이어도 맡긴 토큰은 1일이 넘게 남을 수 있다. 그래서 download_link가 지난 짧은 링크를 열면
    delete()로 지우기를 시도한다(실패하면 자동 삭제를 기다린다. 링크는 어느 쪽이든 열리지 않는다).
  - 공식 SDK(@vercel/blob)와 같은 REST 호출을 표준 라이브러리(urllib)로 한다.
  - 실패는 BlobError. 부르는 쪽(download_link)은 맡기기에 실패하면 긴 링크로 돌아간다.

검증: py -3 tests/test_short_link.py, py -3 tests/test_upload.py(가짜 보관소, 네트워크 없음)
"""

from __future__ import annotations

import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request

API_URL = "https://vercel.com/api/blob/"
API_VERSION = "13"
TOKEN_ENV = "BLOB_READ_WRITE_TOKEN"
PREFIX = "links/"
MIN_TTL_DAYS = 1                 # Vercel Blob 자동 삭제의 가장 짧은 단위
TIMEOUT = 10
BLOB_HOST_SUFFIX = ".private.blob.vercel-storage.com"
_NET_ERRORS = (OSError, http.client.HTTPException, ValueError)


class BlobError(Exception):
    """보관소 오류(설정 없음·거절·통신 실패·이상한 응답)."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _token() -> str:
    return os.environ.get(TOKEN_ENV, "").strip()


def enabled() -> bool:
    return bool(_token())


def _headers(token: str) -> dict[str, str]:
    headers = {"authorization": f"Bearer {token}", "x-api-version": API_VERSION}
    parts = token.split("_")                       # vercel_blob_rw_<storeId>_<secret>
    if token.startswith("vercel_blob_rw_") and len(parts) > 4:
        headers["x-vercel-blob-store-id"] = parts[3]
    return headers


def _is_blob_url(url: object, pathname: str) -> bool:
    if not isinstance(url, str):
        return False
    parts = urllib.parse.urlsplit(url)
    return (parts.scheme == "https" and (parts.hostname or "").endswith(BLOB_HOST_SUFFIX)
            and parts.path == "/" + pathname)


def _json(req: urllib.request.Request, what: str) -> object:
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            return json.loads(res.read(200_000) or b"{}")
    except urllib.error.HTTPError as exc:
        raise BlobError(f"보관소 {what} 실패({exc.code})", status=exc.code) from None
    except _NET_ERRORS as exc:
        raise BlobError(f"보관소 {what} 실패({type(exc).__name__})") from None


def ttl_days(link_minutes: int) -> int:
    """링크 수명(분) → 보관소 자동 삭제 일수: 링크 수명을 덮는 가장 짧은 일수(1일 단위, 최소 1)."""
    return max(MIN_TTL_DAYS, -(-link_minutes // (24 * 60)))


def put(name: str, data: bytes, days: int = MIN_TTL_DAYS, *, prefix: str = PREFIX,
        content_type: str = "text/plain") -> None:
    """prefix/<name>에 비공개로 맡긴다(덮어쓰기 금지, days일 뒤 자동 삭제). 실패하면 BlobError."""
    token = _token()
    if not token:
        raise BlobError("보관소 설정 없음")
    pathname = prefix + name
    headers = {
        **_headers(token),
        "x-vercel-blob-access": "private",
        "x-content-type": content_type,
        "x-add-random-suffix": "0",
        "x-allow-overwrite": "0",
        "x-ttl-days": str(max(MIN_TTL_DAYS, int(days))),
        "x-content-length": str(len(data)),
        "content-type": "application/octet-stream",
    }
    req = urllib.request.Request(API_URL + "?" + urllib.parse.urlencode({"pathname": pathname}),
                                 data=data, method="PUT", headers=headers)
    body = _json(req, "저장")
    if not isinstance(body, dict) or not _is_blob_url(body.get("url"), pathname):
        raise BlobError("보관소 응답에 주소가 없습니다")


def _find_url(token: str, name: str, prefix: str = PREFIX) -> str | None:
    """목록 API로 prefix/<name>의 보관소 주소를 찾는다. 없거나 이 저장소 주소가 아니면 None."""
    pathname = prefix + name
    req = urllib.request.Request(API_URL + "?" + urllib.parse.urlencode({"prefix": pathname, "limit": "1"}),
                                 method="GET", headers=_headers(token))
    try:
        body = _json(req, "조회")
    except BlobError:
        return None
    blobs = body.get("blobs") if isinstance(body, dict) else None
    url = next((b.get("url") for b in blobs or [] if isinstance(b, dict) and b.get("pathname") == pathname), None)
    return url if _is_blob_url(url, pathname) else None


def get(name: str, limit: int, *, prefix: str = PREFIX) -> bytes | None:
    """prefix/<name>의 내용. 없거나(지워짐) 읽을 수 없거나 limit를 넘으면 None."""
    token = _token()
    url = _find_url(token, name, prefix) if token else None
    if url is None:
        return None
    req = urllib.request.Request(url, headers={"authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            data = res.read(limit + 1)
    except _NET_ERRORS:                            # HTTPError(404 등)도 OSError다
        return None
    return data if len(data) <= limit else None


def delete(name: str, *, prefix: str = PREFIX) -> None:
    """prefix/<name>을 지금 지운다(SDK del()과 같은 POST /delete). 없으면 아무 일 없음. 실패하면 BlobError."""
    token = _token()
    url = _find_url(token, name, prefix) if token else None
    if url is None:
        return
    req = urllib.request.Request(API_URL + "delete", data=json.dumps({"urls": [url]}).encode("utf-8"), method="POST",
                                 headers={**_headers(token), "content-type": "application/json"})
    _json(req, "삭제")
