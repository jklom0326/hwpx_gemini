"""짧은 내려받기 링크(선택 보관소) 시험. 진짜 Vercel Blob 대신 가짜 보관소를 쓴다(네트워크 없음).

보는 것: 꺼짐 → 긴 링크 그대로 · 켜짐 → 100자 이하 /d/<이름> · 받기(로컬 경로·Vercel rewrite) validate PASS ·
틀린 이름·꼴이 틀린 이름·지난 것·바꾼 암호문·꺼진 서버 → 404 · 맡긴 값에 비밀 값·문서 글 없음 · 맡기기 실패 → 긴 링크 ·
짧은 링크로 읽기·고치기 · blob_store가 보내는 REST 요청(비공개·하루·덮어쓰기 금지)과 다른 주소 거절.
실행: py -3 tests/test_short_link.py (tests/run_all.py가 함께 돈다)
"""

from helpers import ROOT, SECRET, call, check, compose, finish, local_path, request, start_server

import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import urllib.request  # noqa: E402
import zipfile  # noqa: E402

from mcp_server import blob_store, download_link  # noqa: E402
from plan_samples import SCIENCE_FAIR  # noqa: E402

import validate as validate_mod  # noqa: E402

PROD_BASE = "https://example-project-for-length-check.vercel.app"   # 실제보다 긴 주소로 100자 상한을 본다
SHORT_RE = re.compile(r"^http://127\.0\.0\.1:\d+/d/([A-Za-z0-9_-]{22})$")
STORE: dict[str, bytes] = {}
STATE = {"on": False, "fail_put": False, "gets": 0}


def fake_put(name: str, data: bytes, days: int = 1) -> None:
    if STATE["fail_put"]:
        raise blob_store.BlobError("가짜 실패")
    if name in STORE:
        raise blob_store.BlobError("이미 있음")
    STORE[name] = data


def fake_get(name: str, limit: int) -> bytes | None:
    STATE["gets"] += 1
    data = STORE.get(name)
    return data if data is not None and len(data) <= limit else None


real = (blob_store.enabled, blob_store.put, blob_store.get)
blob_store.delete = lambda name: STORE.pop(name, None)      # 지난 것 바로 지우기(test_link_ttl.py가 자세히 본다)
blob_store.enabled = lambda: STATE["on"]
blob_store.put = fake_put
blob_store.get = fake_get
port = start_server()


def validate_bytes(hwpx: bytes, name: str) -> list[str]:
    path = ROOT / ".tmp" / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(hwpx)
    return validate_mod.validate(str(path))


def section(hwpx: bytes) -> bytes:
    """본문 XML(zip 안 시각은 받을 때마다 달라질 수 있어 바이트 전체는 비교하지 않는다)."""
    with zipfile.ZipFile(io.BytesIO(hwpx)) as zf:
        return zf.read("Contents/section0.xml")


def short_name(url: str) -> str:
    m = SHORT_RE.match(url)
    return m.group(1) if m else ""


# 1. 꺼짐: 지금과 같은 긴 링크
err, res = compose(port, SCIENCE_FAIR)
check("off: long link as before", not err and "/download?d=" in res["download_url"] and len(res["download_url"]) > 500,
      str(res)[:200])
check("off: nothing stored", STORE == {})

# 2. 켜짐: 짧은 링크
STATE["on"] = True
err, res = compose(port, SCIENCE_FAIR)
url = res["download_url"] if not err else ""
name = short_name(url)
check("on: short link /d/<22 chars>", bool(name), url[:120])
check("on: production-style link <= 100 chars", len(f"{PROD_BASE}/d/{name}") <= 100, str(len(f"{PROD_BASE}/d/{name}")))
err2, res2 = compose(port, SCIENCE_FAIR)
check("on: names differ each time", short_name(res2["download_url"]) not in ("", name))

status, headers, data = request(port, "GET", local_path(url))
check("on: GET /d/<name> 200 + file", status == 200 and "attachment" in headers.get("content-disposition", ""), str(status))
check("on: downloaded file validate PASS", validate_bytes(data, "test_short_download.hwpx") == [])
status, _, data2 = request(port, "GET", f"/api/mcp?r=short&n={name}&name={name}")
check("on: Vercel rewrite path 200 same document", status == 200 and section(data2) == section(data), str(status))

# 3. 맡긴 값: 토큰(암호문)뿐, 비밀 값·문서 글 없음
stored = STORE[name]
plain_bits = [SCIENCE_FAIR["title"], "과학적 사고력", "시청각실", "부상"]
check("stored: base64url token only", re.fullmatch(rb"[A-Za-z0-9_-]+", stored) is not None)
check("stored: no secret", SECRET.encode() not in stored)
check("stored: no document text", not any(b.encode("utf-8") in stored for b in plain_bits)
      and all(b not in stored.decode("ascii") for b in plain_bits))
check("stored: still passes token check", download_link.read_token(stored.decode()) is not None)

# 4. 거절: 틀린 이름·꼴이 틀린 이름·지난 것·바꾼 암호문
wrong = "A" * 22 if name != "A" * 22 else "B" * 22
status, _, _ = request(port, "GET", f"/d/{wrong}")
check("refuse: unknown name 404", status == 404, str(status))
before = STATE["gets"]
for bad in ("short", "A" * 23, "..%2F..%2Fx" + "A" * 11, "A" * 21 + "%21"):
    status, _, _ = request(port, "GET", f"/d/{bad}")
    check(f"refuse: malformed name {bad[:12]}… 404", status == 404, str(status))
check("refuse: name + newline refused", download_link.read_short(name + chr(10)) is None)
check("refuse: malformed names never reach the store", STATE["gets"] == before, str(STATE["gets"] - before))
expired = download_link.make_token({"p": {"kind": "compose"}}, ttl=-10)
STORE["E" * 22] = expired.encode()
status, _, _ = request(port, "GET", "/d/" + "E" * 22)
check("refuse: expired token 404", status == 404, str(status))
flipped = bytearray(stored)
flipped[40] = ord("A") if flipped[40] != ord("A") else ord("B")
STORE["F" * 22] = bytes(flipped)
status, _, _ = request(port, "GET", "/d/" + "F" * 22)
check("refuse: changed ciphertext 404", status == 404, str(status))
STORE["G" * 22] = b"\xff\xfe not ascii"
status, _, _ = request(port, "GET", "/d/" + "G" * 22)
check("refuse: junk value 404", status == 404, str(status))

# 5. 짧은 링크로 읽기·고치기(고친 결과도 짧은 링크)
err, res = call(port, "read_hwpx", {"hwpx_link": url, "format": "plain"})
check("link input: read_hwpx with short link", not err and SCIENCE_FAIR["title"] in json.dumps(res, ensure_ascii=False),
      str(res)[:200])
err, res = call(port, "edit_hwpx", {"hwpx_link": url, "replacements": {"[장소]": "시청각실"}})
edited_url = res.get("download_url", "") if not err else ""
check("link input: edit_hwpx gives a new short link", bool(short_name(edited_url)) and edited_url != url, str(res)[:300])
status, _, data = request(port, "GET", local_path(edited_url)) if edited_url else (0, {}, b"")
check("link input: edited file validate PASS", status == 200 and validate_bytes(data, "test_short_edit.hwpx") == [])
err, res = call(port, "read_hwpx", {"hwpx_link": f"http://127.0.0.1:{port}/d/{wrong}", "format": "plain"})
check("link input: unknown short name refused", err, str(res)[:200])

# 6. 맡기기 실패 → 긴 링크로 동작
STATE["fail_put"] = True
err, res = compose(port, SCIENCE_FAIR)
check("store failure: falls back to long link", not err and "/download?d=" in res["download_url"], str(res)[:200])
STATE["fail_put"] = False

# 7. 꺼진 서버는 짧은 이름을 받지 않는다
STATE["on"] = False
blob_store.get = real[2]
status, _, _ = request(port, "GET", f"/d/{name}")
check("off: /d/<name> 404 (store not configured)", status == 404, str(status))
blob_store.get = fake_get


# 8. blob_store의 REST 요청 모양(urlopen 가짜, 네트워크 없음)
class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


SENT: list[urllib.request.Request] = []
STORE_HOST = "https://abc123.private.blob.vercel-storage.com/"
REPLIES: list[bytes] = []


def fake_urlopen(req, timeout=None):
    SENT.append(req)
    return FakeResponse(REPLIES.pop(0))


import os  # noqa: E402

blob_store.enabled, blob_store.put, blob_store.get = real
os.environ[blob_store.TOKEN_ENV] = "vercel_blob_rw_abc123_" + "z" * 20      # 시험용 가짜 값
blob_store.urllib.request.urlopen = fake_urlopen
check("blob: enabled with env", blob_store.enabled())
REPLIES[:] = [json.dumps({"url": STORE_HOST + "links/" + "N" * 22}).encode()]
blob_store.put("N" * 22, b"token-bytes")
h = {k.lower(): v for k, v in SENT[-1].header_items()}
check("blob put: private, 1 day, no overwrite, no suffix",
      h.get("x-vercel-blob-access") == "private" and h.get("x-ttl-days") == "1"
      and h.get("x-allow-overwrite") == "0" and h.get("x-add-random-suffix") == "0", str({k: h[k] for k in h if k != "authorization"}))
check("blob put: body is exactly the token, path links/<name>",
      SENT[-1].data == b"token-bytes" and "pathname=links%2F" + "N" * 22 in SENT[-1].full_url)
REPLIES[:] = [json.dumps({"url": "https://evil.example.com/links/" + "N" * 22}).encode()]
try:
    blob_store.put("N" * 22, b"x")
    check("blob put: other host in reply refused", False)
except blob_store.BlobError:
    check("blob put: other host in reply refused", True)
REPLIES[:] = [json.dumps({"blobs": [{"url": STORE_HOST + "links/" + "N" * 22, "pathname": "links/" + "N" * 22}]}).encode(),
              b"token-bytes"]
check("blob get: list then fetch", blob_store.get("N" * 22, 100) == b"token-bytes")
REPLIES[:] = [json.dumps({"blobs": [{"url": "https://evil.example.com/links/" + "N" * 22,
                                     "pathname": "links/" + "N" * 22}]}).encode()]
n_before = len(SENT)
check("blob get: other host never fetched", blob_store.get("N" * 22, 100) is None and len(SENT) == n_before + 1)
REPLIES[:] = [json.dumps({"blobs": []}).encode()]
check("blob get: missing → None", blob_store.get("M" * 22, 100) is None)
del os.environ[blob_store.TOKEN_ENV]
check("blob: disabled without env", not blob_store.enabled())

finish()
