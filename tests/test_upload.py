"""올리기 링크·암호화 보관·파일 번호 편집 시험(가짜 보관소·시계, 외부 통신 없음).

실행·검증: py -3 tests/test_upload.py (tests/run_all.py에서도 실행).
표본 문서는 이 시험에서 만들고, HTTP 통신은 로컬 시험 서버만 사용한다.
"""

from helpers import SECRET, call, check, compose, finish, local_path, request, section_xml, start_server

import base64  # noqa: E402
import contextlib  # noqa: E402
import http.client  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
import urllib.parse  # noqa: E402
import zipfile  # noqa: E402

from mcp_server import auth, blob_store, download_link, inputs, tools, upload_store  # noqa: E402
import validate as validate_mod  # noqa: E402

STORE: dict[str, bytes] = {}
DELETED: list[str] = []
PUTS: list[tuple[str, int, str]] = []
STATE = {"on": False, "fail_put": False, "fail_delete": False, "fail_get": False}
BODY_TEXT = "서로 배려하며 안전하게 활동하는 올리기 시험 문서입니다."
RAW_NAME = "비밀없는_올리기_표본.hwpx"
TOKENS: list[str] = []
PORT = start_server()


class Clock:
    now = time.time()

    @classmethod
    def time(cls) -> float:
        return cls.now


def fake_put(name, data, days=1, *, prefix=blob_store.PREFIX, content_type="text/plain"):
    key = prefix + name
    if STATE["fail_put"]:
        raise blob_store.BlobError("가짜 저장 실패", status=502)
    if key in STORE:
        raise blob_store.BlobError("이미 있음", status=409)
    STORE[key] = data
    PUTS.append((key, days, content_type))


def fake_get(name, limit, *, prefix=blob_store.PREFIX):
    if STATE["fail_get"]:                 # 진짜 blob_store.get은 통신 실패도 None으로 준다
        return None
    value = STORE.get(prefix + name)
    return value if value is not None and len(value) <= limit else None


def fake_delete(name, *, prefix=blob_store.PREFIX):
    DELETED.append(prefix + name)
    if STATE["fail_delete"]:
        raise blob_store.BlobError("가짜 삭제 실패")
    STORE.pop(prefix + name, None)


blob_store.enabled = lambda: STATE["on"]
blob_store.put, blob_store.get, blob_store.delete = fake_put, fake_get, fake_delete
download_link.time = Clock
os.environ[download_link.TTL_ENV] = "60"


def new_link():
    err, result = call(PORT, "upload_link", {})
    check("upload_link succeeds", not err, str(result)[:200])
    if err:
        raise RuntimeError("upload_link unavailable")
    token = urllib.parse.parse_qs(urllib.parse.urlsplit(result["upload_url"]).query)["u"][0]
    TOKENS.append(token)
    return result, token


def post(path, data, raw_name=RAW_NAME):
    return request(PORT, "POST", path, data, {"X-File-Name": urllib.parse.quote(raw_name, safe="")})


def header_only(path, length=None, transfer=None):
    """본문을 보내지 않아도 길이 오류를 즉시 응답해야 한다."""
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    conn.putrequest("POST", path)
    if length is not None:
        conn.putheader("Content-Length", str(length))
    if transfer:
        conn.putheader("Transfer-Encoding", transfer)
    conn.endheaders()
    response = conn.getresponse()
    status, headers, body = response.status, dict(response.getheaders()), response.read()
    conn.close()
    return status, headers, body


def validate_bytes(data):
    with tools.Workdir() as wd:
        path = wd.path / "test.hwpx"
        path.write_bytes(data)
        return validate_mod.validate(str(path))


def unsafe_zip(section, extra=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/hwp+zip")
        zf.writestr("Contents/section0.xml", section)
        if extra is not None:
            zf.writestr("padding", extra)
    return out.getvalue()


def refused_file(file_id):
    err, result = call(PORT, "read_hwpx", {"hwpx_file_id": file_id})
    return err, str(result)


def test_off_and_sample():
    err, result = call(PORT, "upload_link", {})
    check("off: upload_link explains unavailable storage", err and "꺼져" in str(result))
    check("off: upload page 404", request(PORT, "GET", "/upload?u=bad")[0] == 404)
    check("off: upload POST 404", post("/upload?u=bad", b"unused")[0] == 404)
    err, result = refused_file("A" * 22)
    check("off: file_id explains unavailable storage", err and "꺼져" in result)
    err, made = compose(PORT, {"title": "올리기 표본 안내", "blocks": [
        {"type": "text", "text": BODY_TEXT},
        {"type": "item", "text": "[실시 일자]"},
        {"type": "table", "head": ["항목", "내용"], "rows": [["장소", "과학실"]]},
    ], "return_base64": True})
    check("sample created in test", not err)
    sample = base64.b64decode(made["hwpx_base64"])
    check("sample validate PASS", validate_bytes(sample) == [])
    return sample


def test_link_screen():
    STATE["on"] = True
    link, token = new_link()
    file_id, path = link["file_id"], local_path(link["upload_url"])
    check("on: /upload?u= URL and 22-character file_id", "/upload?u=" in path
          and re.fullmatch(r"[A-Za-z0-9_-]{22}", file_id) is not None)
    check("on: lifespan and next-step guidance", link["link_open_for"] == "1시간"
          and "read_hwpx" in link["next"] and "edit_hwpx" in link["next"] and "올렸어" in link["say"])
    status, headers, html = request(PORT, "GET", path)
    csp = headers.get("content-security-policy", "")
    check("GET screen: 200, nonce script, self-only connection", status == 200
          and "script-src 'nonce-" in csp and "connect-src 'self'" in csp)
    check("GET screen: no framing, forms, referrer or cache", "form-action 'none'" in csp
          and "frame-ancestors 'none'" in csp and "base-uri 'none'" in csp
          and headers.get("x-frame-options") == "DENY" and headers.get("referrer-policy") == "no-referrer"
          and headers.get("cache-control") == "no-store")
    screen = html.decode("utf-8")
    check("GET screen: Korean picker and server result text", ".hwpx" in screen and "fetch" in screen
          and "X-File-Name" in screen and "result.message" in screen and "result.error" in screen)
    check("HEAD screen: same headers without body", request(PORT, "HEAD", path)[0::2] == (200, b""))
    check("rewrite upload page works", request(PORT, "GET", f"/api/mcp?r=upload&u={token}")[0] == 200)
    for method in ("PUT", "DELETE", "OPTIONS", "PATCH", "TRACE", "CONNECT", "CUSTOM"):
        check(f"upload {method}: 405", request(PORT, method, path)[0] == 405)
    check("forged upload token: 404", request(PORT, "GET", "/upload?u=" + token[:-8] + "AAAAAAAA")[0] == 404)
    check("forged upload token POST: 404", post("/upload?u=bad", b"unused")[0] == 404)
    check("download token cannot open upload page", request(PORT, "GET", "/upload?u="
          + download_link.make_token({"u": file_id}))[0] == 404)
    check("upload token cannot download", request(PORT, "GET", "/download?d=" + token)[0] == 404)
    err, _ = call(PORT, "read_hwpx", {"hwpx_link": link["upload_url"]})
    check("upload URL cannot act as a document link", err)
    err, _ = call(PORT, "read_hwpx", {"hwpx_link": token})
    check("raw upload token cannot act as a download token", err)
    return link, token, path


def test_upload_read(sample, link, path):
    file_id = link["file_id"]
    status, _, response = post(path, sample)
    check("POST successful upload: 200 and ok", status == 200 and json.loads(response).get("ok") is True)
    check("POST successful upload: return-to-chat message", "올렸습니다" in response.decode()
          and "올렸어" in response.decode())
    key = "uploads/" + file_id
    check("one encrypted object at uploads/<file_id>", list(STORE) == [key])
    stored = STORE[key]
    pieces = [RAW_NAME.encode(), b"mimetype", b"Contents/section0.xml", BODY_TEXT.encode(), b"PK\x03\x04"]
    check("stored ciphertext contains no filename, ZIP names, prose or ZIP header", not any(x in stored for x in pieces))
    check("private binary object has shortest covering auto-delete TTL", PUTS[-1] == (key, 1, "application/octet-stream"))
    status, _, response = post(path, sample)
    check("same link second upload: 409 with guidance", status == 409 and STORE[key] == stored
          and "이미 올린 링크입니다. 새 링크를 받아 주세요" in response.decode())
    err, read = call(PORT, "read_hwpx", {"hwpx_file_id": file_id})
    check("read file_id returns prose, sealed filename and same ID", not err and BODY_TEXT in read["text"]
          and read["filename"] == RAW_NAME and read["file_id"] == file_id)
    err, slots = call(PORT, "slots_hwpx", {"hwpx_file_id": file_id})
    check("slots accepts file_id", not err and bool(slots["slots"]))
    err, report = call(PORT, "check_hwpx", {"hwpx_file_id": file_id, "reference_file_id": file_id})
    check("checks accept file_id for both files", not err and report["validate"]["status"] == "PASS"
          and report["page_guard"]["status"] == "PASS")
    for invalid in ("short", "A" * 23, "A" * 21 + "!", file_id + "\n", "../" + file_id, "Z" * 22):
        check("invalid or missing file_id rejected", refused_file(invalid)[0])


def test_edit(sample, file_id):
    err, edited = call(PORT, "edit_hwpx", {"hwpx_file_id": file_id, "replacements": {"[실시 일자]": "3월 25일"}})
    check("edit seals a fresh file_id and gives a download URL", not err and edited.get("file_id") not in (None, file_id)
          and bool(edited.get("download_url")) and edited.get("link_open_for") == "1시간")
    check("file_id edit: validate PASS and page_guard PASS", not err and edited["validate"]["status"] == "PASS"
          and edited["page_guard"]["status"] == "PASS")
    status, _, data = request(PORT, "GET", local_path(edited["download_url"]))
    check("edited download: 200 validate PASS and changed prose", status == 200 and validate_bytes(data) == []
          and "3월 25일" in section_xml(data) and "[실시 일자]" not in section_xml(data))
    err, again = call(PORT, "edit_hwpx", {"hwpx_file_id": edited["file_id"], "replacements": {"3월 25일": "3월 26일"}})
    check("new file_id can be edited again", not err and again.get("file_id") not in (None, edited["file_id"]))
    STATE["fail_put"] = True
    err, fallback = call(PORT, "edit_hwpx", {"hwpx_file_id": file_id, "replacements": {"[실시 일자]": "3월 25일"}})
    check("failed result storage falls back to base64", not err and bool(fallback.get("hwpx_base64"))
          and validate_bytes(base64.b64decode(fallback["hwpx_base64"])) == [])
    fresh, _ = new_link()
    check("storage errors: POST 502", post(local_path(fresh["upload_url"]), sample)[0] == 502)
    STATE["fail_put"] = False


def test_upload_refusals(sample):
    fresh, _ = new_link()
    fresh_path = local_path(fresh["upload_url"])
    status, _, _ = header_only(fresh_path, inputs.MAX_HWPX_BYTES + 1)
    check("oversized upload: 413 without reading body", status == 413)
    check("missing Content-Length: 411", header_only(fresh_path)[0] == 411)
    check("chunked upload without Content-Length: 411", header_only(fresh_path, transfer="chunked")[0] == 411)
    check("empty upload: 400", post(fresh_path, b"")[0] == 400)
    status, _, response = post(fresh_path, bytes.fromhex("D0 CF 11 E0") + b"old-file")
    check("legacy binary format: 415 and conversion advice", status == 415 and "HWPX로 저장" in response.decode())
    check("not a ZIP: 400", post(fresh_path, b"not a document")[0] == 400)
    check("ZIP bomb: 400", post(fresh_path, unsafe_zip(b"<section/>", b"x" * (2 * 1024 * 1024)))[0] == 400)
    check("DTD in XML: 400", post(fresh_path, unsafe_zip(b'<!DOCTYPE section [<!ENTITY x "hello">]><section>&x;</section>'))[0] == 400)
    check("failed uploads consume no object", "uploads/" + fresh["file_id"] not in STORE)


def test_names_and_integrity(sample):
    for name, expected in (("C:\\private\\folder/안내?:*.hwpx", "안내.hwpx"), ("notes.txt", "문서.hwpx"), ("", "문서.hwpx")):
        fresh, _ = new_link()
        status, _, _ = post(local_path(fresh["upload_url"]), sample, name)
        opened = upload_store.load(fresh["file_id"])
        check("filename decoded, cleaned and limited to document extension", status == 200 and opened[0] == expected)
    corrupt = upload_store.store(sample, RAW_NAME)
    flipped = bytearray(STORE["uploads/" + corrupt])
    flipped[-1] ^= 1
    STORE["uploads/" + corrupt] = bytes(flipped)
    check("one ciphertext byte changed: rejected and deletion attempted", refused_file(corrupt)[0]
          and "uploads/" + corrupt in DELETED)
    a, b = upload_store.store(sample, RAW_NAME), upload_store.store(sample, RAW_NAME)
    STORE["uploads/" + a], STORE["uploads/" + b] = STORE["uploads/" + b], STORE["uploads/" + a]
    check("ciphertext bound to file_id: swapped objects both refused", refused_file(a)[0] and refused_file(b)[0])


def test_expiry_and_secret(sample, file_id, path):
    expiring = upload_store.store(sample, RAW_NAME)
    expires_link, _ = new_link()
    Clock.now += 3601
    check("elapsed lifespan: file_id refused and deletion attempted", refused_file(expiring)[0]
          and "uploads/" + expiring in DELETED)
    check("elapsed lifespan: upload link 404", request(PORT, "GET", local_path(expires_link["upload_url"]))[0] == 404)
    check("elapsed lifespan: upload POST 404", post(local_path(expires_link["upload_url"]), sample)[0] == 404)
    Clock.now -= 3601
    shortened = upload_store.store(sample, RAW_NAME)
    Clock.now += 301
    os.environ[download_link.TTL_ENV] = "5"
    check("shorter current setting closes previously stored file", upload_store.load(shortened) is None)
    Clock.now -= 301
    os.environ[download_link.TTL_ENV] = "60"
    other_key = upload_store.store(sample, RAW_NAME)
    os.environ[auth.ENV_NAME] = "changed-test-secret-" + "y" * 30
    check("changed secret cannot open previous encrypted file", upload_store.load(other_key) is None)
    os.environ[auth.ENV_NAME] = SECRET
    undeletable = upload_store.store(sample, RAW_NAME)
    STORE["uploads/" + undeletable] = b"broken"
    STATE["fail_delete"] = True
    check("failed purge cannot reopen corrupted object", upload_store.load(undeletable) is None
          and "uploads/" + undeletable in DELETED)
    STATE["fail_delete"] = False
    kept = upload_store.store(sample, RAW_NAME)
    STATE["fail_get"] = True
    check("store read failure: file refused but not deleted", upload_store.load(kept) is None
          and "uploads/" + kept not in DELETED)
    STATE["fail_get"] = False
    check("store read failure: same file opens after recovery", upload_store.load(kept) is not None)
    os.environ[download_link.TTL_ENV] = "bad"
    check("invalid lifespan setting: upload page 503", request(PORT, "GET", path)[0] == 503)
    check("invalid lifespan setting: sealed files stay closed", upload_store.load(file_id) is None)
    os.environ[download_link.TTL_ENV] = "60"
    os.environ.pop(auth.ENV_NAME)
    check("missing server secret: /upload 503", request(PORT, "GET", path)[0] == 503)
    check("missing server secret: cannot open sealed files", upload_store.load(file_id) is None)
    os.environ[auth.ENV_NAME] = SECRET


logs = io.StringIO()
with contextlib.redirect_stderr(logs):
    sample = test_off_and_sample()
    link, token, path = test_link_screen()
    test_upload_read(sample, link, path)
    test_edit(sample, link["file_id"])
    test_upload_refusals(sample)
    test_names_and_integrity(sample)
    test_expiry_and_secret(sample, link["file_id"], path)
logged = logs.getvalue()
check("stderr: upload and tool entries present", "[upload]" in logged and "[tool]" in logged)
check("stderr: only timing/result lines", all(re.fullmatch(r"\[upload\] \d+ms (?:ok|error \d{3})|"
      r"\[tool\] [a-z_]+ \d+ms (?:ok|error)", line) for line in logged.splitlines()))
check("stderr: no filename, document text or link token", RAW_NAME not in logged and BODY_TEXT not in logged
      and SECRET not in logged and all(token not in logged for token in TOKENS))
finish()
