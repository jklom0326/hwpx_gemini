"""링크 수명(문서 보관 시간) 시험: 환경 변수 HWPX_LINK_TTL_MINUTES. 네트워크 없음(시계·보관소·urlopen은 가짜).

보는 것: 없음 → 만든 시각 + 24시간 · 60 → + 1시간 · 경계(5·1440·앞 0·빈 값) · 틀린 값(글자·소수·부호·0·4·1441·아주 큼·
아스키 아닌 숫자)이면 / 가 이유를 말하고 모든 요청 503·링크를 만들지도 열지도 않음 · 지난 링크(긴·짧은) 404와
짧은 링크 보관소 자리 바로 지움 · 설정을 줄이면 이미 나간 링크(iat 있는 것·없는 옛 것)도 줄어듦 ·
보관소에 넣는 요청의 x-ttl-days(1일 단위 최소 1) · 삭제 요청 모양 · 도구 결과 link_open_for.
실행: py -3 tests/test_link_ttl.py (tests/run_all.py가 함께 돈다)
"""

from helpers import SECRET, check, compose, finish, local_path, request, rpc, start_server

import hashlib  # noqa: E402
import hmac  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
import urllib.request  # noqa: E402
import zlib  # noqa: E402

from mcp_server import blob_store, download_link  # noqa: E402
from plan_samples import SMALL  # noqa: E402

ENV = download_link.TTL_ENV
HOUR, DAY = 3600, 24 * 3600


class Clock:
    """download_link가 보는 시계(time.time)만 바꾼다."""
    now = time.time()

    @classmethod
    def time(cls) -> float:
        return cls.now


download_link.time = Clock
STORE: dict[str, bytes] = {}
PUT_DAYS: list[int] = []
DELETED: list[str] = []


def fake_put(name: str, data: bytes, days: int = 1) -> None:
    STORE[name] = data
    PUT_DAYS.append(days)


def fake_get(name: str, limit: int) -> bytes | None:
    return STORE.get(name)


def fake_delete(name: str) -> None:
    DELETED.append(name)
    STORE.pop(name, None)


real_blob = (blob_store.enabled, blob_store.put, blob_store.get, blob_store.delete)
blob_store.enabled = lambda: True
blob_store.put, blob_store.get, blob_store.delete = fake_put, fake_get, fake_delete
port = start_server()


def set_env(value: str | None) -> None:
    if value is None:
        os.environ.pop(ENV, None)
    else:
        os.environ[ENV] = value


def life(token: str) -> int | None:
    """토큰 속 exp - iat(초). 못 읽으면 None."""
    claims = download_link.read_token(token)
    return None if claims is None else claims["exp"] - claims["iat"]


def legacy_token(exp: int) -> str:
    """iat 없는 옛 꼴 토큰(이번 고침 전 서버가 만들던 것)을 같은 방식으로 만든다."""
    enc, mac = download_link._keys()
    plain = zlib.compress(json.dumps({"p": {"kind": "compose"}, "exp": exp}).encode(), 9)
    nonce = os.urandom(download_link.NONCE_BYTES)
    cipher = download_link._xor(plain, download_link._keystream(enc, nonce, len(plain)))
    tag = hmac.new(mac, download_link.VERSION + nonce + cipher, hashlib.sha256).digest()[:download_link.TAG_BYTES]
    return download_link._b64(download_link.VERSION + nonce + tag + cipher)


# 1. 없음 → 24시간, 60 → 1시간, 경계 값
set_env(None)
Clock.now = time.time()
tok = download_link.make_token({"p": {"kind": "compose"}})
claims = download_link.read_token(tok)
check("unset: exp = made + 24h", claims is not None and claims["exp"] == int(Clock.now) + DAY and claims["iat"] == int(Clock.now))
for value, want in (("60", HOUR), ("5", 300), ("1440", DAY), ("060", HOUR), (" 60 ", HOUR), ("", DAY), ("   ", DAY)):
    set_env(value)
    check(f"value {value!r}: life {want}s", life(download_link.make_token({"p": {"kind": "compose"}})) == want)

# 2. 틀린 값: 링크를 만들지도 열지도 않고, 서버는 모든 요청 거부, / 가 이유를 말한다
set_env("60")
good = download_link.make_token({"p": {"kind": "compose"}})
err, made = compose(port, SMALL)
good_url = made["download_url"] if not err else ""
BAD = ("0", "-5", "-60", "4", "1441", "99999999", "99999999999999999999", "abc", "1.5", "60m", "1h", "+60", "6 0",
       "1e3", "0x3c", "٦٠", "６０", "inf", "nan")
for value in BAD:
    set_env(value)
    home, _, body = request(port, "GET", "/")
    s_rpc, _ = rpc(port, "tools/list")
    s_long, _, _ = request(port, "GET", local_path(good_url)) if good_url else (0, {}, b"")
    s_short, _, _ = request(port, "GET", "/d/" + "A" * 22)
    ok = (download_link.ttl_minutes() is None and download_link.make_token({"p": {}}) is None
          and download_link.read_token(good) is None and home == 503 and ENV.encode() in body
          and s_rpc == 503 and s_long == 503 and s_short == 503)
    check(f"bad {value!r}: no link made or opened, every request 503, / names the variable", ok,
          f"home {home} rpc {s_rpc} long {s_long} short {s_short}")
set_env("60")
home, _, body = request(port, "GET", "/")
check("fixed value: / back to 200", home == 200)
check("valid token still opens after bad value fixed", download_link.read_token(good) is not None)

# 3. 지난 링크 404(긴 링크), 그 전에는 200
set_env("60")
Clock.now = time.time()
err, made = compose(port, SMALL)
short_url = made["download_url"] if not err else ""
check("compose: link_open_for = 1시간", not err and made.get("link_open_for") == "1시간", str(made)[:200])
name = short_url.rsplit("/d/", 1)[-1]
check("store on: short link given", bool(re.fullmatch(r"[A-Za-z0-9_-]{22}", name)), short_url[:80])
blob_store.enabled = lambda: False
err, made2 = compose(port, SMALL)
long_link = made2["download_url"] if not err else ""
check("store off: long link given", "/download?d=" in long_link)
blob_store.enabled = lambda: True
Clock.now += HOUR - 60
s1, _, _ = request(port, "GET", local_path(long_link))
s2, _, _ = request(port, "GET", f"/d/{name}")
check("59 min: long link 200", s1 == 200, str(s1))
check("59 min: short link 200", s2 == 200, str(s2))
check("59 min: store entry kept", name in STORE and name not in DELETED)
Clock.now += 61
s1, _, _ = request(port, "GET", local_path(long_link))
s2, _, _ = request(port, "GET", f"/d/{name}")
check("60 min 1 s: long link 404", s1 == 404, str(s1))
check("60 min 1 s: short link 404", s2 == 404, str(s2))
check("expired short link: store entry deleted right away", name in DELETED and name not in STORE)
err, res = rpc(port, "tools/call", {"name": "read_hwpx", "arguments": {"hwpx_link": long_link, "format": "plain"}})
text = json.dumps(res, ensure_ascii=False)
check("expired link as tool input refused", "만료" in text, text[:200])


def failing_delete(name: str) -> None:
    raise blob_store.BlobError("가짜 삭제 실패")


Clock.now = time.time()
err, made = compose(port, SMALL)
kept = made["download_url"].rsplit("/d/", 1)[-1] if not err else ""
blob_store.delete = failing_delete
Clock.now += HOUR + 1
s3, _, _ = request(port, "GET", f"/d/{kept}")
check("delete fails: expired short link still 404, entry left for auto delete", s3 == 404 and kept in STORE, str(s3))
s3, _, _ = request(port, "GET", f"/d/{kept}")
check("delete fails: second open still 404", s3 == 404, str(s3))
blob_store.delete = fake_delete

# 4. 설정을 줄이면 이미 나간 링크도 줄어든다(iat 있는 것·없는 옛 것)
set_env(None)
Clock.now = time.time()
day_token = download_link.make_token({"p": {"kind": "compose"}})
old = legacy_token(int(Clock.now) + DAY)
Clock.now += 2 * HOUR
check("24h token at 2 h, setting 24h: opens", download_link.read_token(day_token) is not None)
check("legacy token (no iat) at 2 h, setting 24h: opens", download_link.read_token(old) is not None)
set_env("60")
check("24h token at 2 h, setting now 60: closed", download_link.read_token(day_token) is None)
check("legacy token (no iat) at 2 h, setting now 60: closed", download_link.read_token(old) is None)
Clock.now = time.time() + DAY - 30 * 60          # 옛 링크가 만든 지 23시간 30분(남은 30분)
old_late = legacy_token(int(time.time()) + DAY)
check("legacy token in its last 30 min, setting 60: closed (made 23.5 h ago)", download_link.read_token(old_late) is None)
set_env("1440")
Clock.now = time.time()
check("exp still binds when setting is longer", download_link.read_token(
    download_link.make_token({"p": {}}, ttl=-1)) is None)

# 5. 보관소에 넣는 요청의 TTL(일 단위, 링크 수명을 덮는 가장 짧은 일수, 최소 1)
check("ttl_days: 5 min → 1", blob_store.ttl_days(5) == 1)
check("ttl_days: 60 min → 1", blob_store.ttl_days(60) == 1)
check("ttl_days: 1440 min → 1", blob_store.ttl_days(1440) == 1)
check("ttl_days: 1441 min → 2 (rule only; setting max is 1440)", blob_store.ttl_days(1441) == 2)
PUT_DAYS.clear()
for value in ("60", None):
    set_env(value)
    download_link.make_url("http://127.0.0.1", {"p": {"kind": "compose"}})
check("make_url passes days = 1 for 60 min and unset", PUT_DAYS == [1, 1], str(PUT_DAYS))


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


SENT: list[urllib.request.Request] = []
REPLIES: list[bytes] = []
HOST = "https://abc123.private.blob.vercel-storage.com/"


def fake_urlopen(req, timeout=None):
    SENT.append(req)
    return FakeResponse(REPLIES.pop(0))


blob_store.enabled, blob_store.put, blob_store.get, blob_store.delete = real_blob
os.environ[blob_store.TOKEN_ENV] = "vercel_blob_rw_abc123_" + "z" * 20      # 시험용 가짜 값
blob_store.urllib.request.urlopen = fake_urlopen
for value in ("60", None):
    set_env(value)
    REPLIES[:] = [json.dumps({"url": HOST + "links/" + "N" * 22}).encode()]
    download_link.make_url("http://127.0.0.1", {"p": {"kind": "compose"}})
    h = {k.lower(): v for k, v in SENT[-1].header_items()}
    check(f"REST put header x-ttl-days = 1 ({value or 'unset'})", h.get("x-ttl-days") == "1", str(h.get("x-ttl-days")))
REPLIES[:] = [json.dumps({"blobs": [{"url": HOST + "links/" + "N" * 22, "pathname": "links/" + "N" * 22}]}).encode(),
              b"{}"]
blob_store.delete("N" * 22)
req = SENT[-1]
check("REST delete: POST …/api/blob/delete {urls:[that blob]}",
      req.get_method() == "POST" and req.full_url == blob_store.API_URL + "delete"
      and json.loads(req.data) == {"urls": [HOST + "links/" + "N" * 22]})
REPLIES[:] = [json.dumps({"blobs": [{"url": "https://evil.example.com/links/" + "N" * 22,
                                     "pathname": "links/" + "N" * 22}]}).encode()]
n = len(SENT)
blob_store.delete("N" * 22)
check("REST delete: other host never sent", len(SENT) == n + 1)
del os.environ[blob_store.TOKEN_ENV]

# 6. 기본 값 결과 문구
set_env(None)
check("link_open_for unset = 24시간", download_link.ttl_label() == "24시간")
set_env("90")
check("link_open_for 90 = 90분", download_link.ttl_label() == "90분")
set_env(None)
check("test secret is not the real one", SECRET.startswith("test-secret-"))

finish()
