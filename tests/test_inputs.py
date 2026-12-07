"""새 입력 길 남용 거부: 큰 base64, 압축 폭탄, XML 폭탄, zip 경로 탈출, 로컬 경로 탈출, 다른 서버·위조 링크, 입력 칸 섞기.

사용: python tests/test_inputs.py
"""

from helpers import ROOT, SECRET, call, check, finish, request, start_server

import base64  # noqa: E402
import io  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import zipfile  # noqa: E402

from mcp_server import download_link, inputs  # noqa: E402
from plan_samples import SCIENCE_FAIR, SMALL  # noqa: E402

port = start_server()
FILES = ROOT / ".tmp" / "test_inputs_files"
OUTSIDE = ROOT / ".tmp" / "test_inputs_outside.hwpx"

err, made = call(port, "compose_hwpx", {**SCIENCE_FAIR, "return_base64": True})
GOOD = base64.b64decode(made["hwpx_base64"])
LINK = made["download_url"]


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def rebuilt(replace: dict[str, bytes] | None = None, add: dict[str, bytes] | None = None,
            compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    """좋은 파일을 바탕으로 항목을 바꾸거나 더한 zip."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(GOOD)) as src, zipfile.ZipFile(out, "w", compression) as dst:
        for info in src.infolist():
            dst.writestr(info.filename, (replace or {}).get(info.filename, src.read(info)))
        for name, data in (add or {}).items():
            dst.writestr(name, data)
    return out.getvalue()


def refused(label: str, args: dict, needle: str = "", tool: str = "read_hwpx") -> None:
    err, res = call(port, tool, args)
    check(label, err and needle in str(res), str(res)[:200])


# ---------------------------------------------------------------- base64
refused("base64: over 3MB refused", {"hwpx_base64": "A" * (inputs.MAX_B64_CHARS + 4)}, "너무 큽니다")
refused("base64: not base64 refused", {"hwpx_base64": "@@@not-base64@@@"}, "base64")
refused("base64: not a zip refused", {"hwpx_base64": b64(b"hello")}, "zip")
refused("base64: empty string refused", {"hwpx_base64": ""}, "하나만")
refused("two inputs at once refused", {"hwpx_base64": b64(GOOD), "hwpx_link": LINK}, "하나만")
refused("no input refused", {}, "하나만")
# 요청 본문 상한(protocol.MAX_BODY_BYTES) 초과 → 413은 test_security.py가 본다.

# ---------------------------------------------------------------- 압축 폭탄·zip
bomb = rebuilt(add={"Contents/bomb.bin": b"\0" * (21 * 1024 * 1024)})
refused("zip bomb (21MB zeros entry) refused", {"hwpx_base64": b64(bomb)}, "너무 큽니다")
ratio = rebuilt(add={"Contents/ratio.bin": b"\0" * (5 * 1024 * 1024)})
refused("zip ratio bomb (5MB zeros) refused", {"hwpx_base64": b64(ratio)}, "압축")
many = rebuilt(add={f"Contents/x{i}.bin": b"x" for i in range(inputs.MAX_ZIP_ENTRIES)})
refused("zip with too many entries refused", {"hwpx_base64": b64(many)}, "많습니다")
refused("zip path escape entry refused", {"hwpx_base64": b64(rebuilt(add={"../evil.xml": b"<a/>"}))}, "경로")
refused("zip absolute entry refused", {"hwpx_base64": b64(rebuilt(add={"/abs.xml": b"<a/>"}))}, "경로")
no_section = io.BytesIO()
with zipfile.ZipFile(no_section, "w") as zf:
    zf.writestr("mimetype", "application/hwp+zip")
refused("zip without section0 refused", {"hwpx_base64": b64(no_section.getvalue())}, "필수")
lied = bytearray(rebuilt(compression=zipfile.ZIP_STORED))
at = lied.find(b"Contents/section0.xml", lied.find(b"PK\x01\x02"))          # 중앙 목록의 이 항목
cd = lied.rfind(b"PK\x01\x02", 0, at)
lied[cd + 24:cd + 28] = (1).to_bytes(4, "little")                          # 선언 크기를 1바이트로 속임
refused("zip header lying about size refused", {"hwpx_base64": b64(bytes(lied))}, "")

# ---------------------------------------------------------------- XML 폭탄
with zipfile.ZipFile(io.BytesIO(GOOD)) as zf:
    section = zf.read("Contents/section0.xml").decode("utf-8")
lol = ('<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa">'
       '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;"><!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>')
bomb_xml = lol + section.split("?>", 1)[1]
refused("XML entity bomb (DTD) refused", {"hwpx_base64": b64(rebuilt({"Contents/section0.xml": bomb_xml.encode()}))},
        "DTD")
xxe = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/hosts">]>'
       + section.split("?>", 1)[1])
refused("XML external entity refused", {"hwpx_base64": b64(rebuilt({"Contents/section0.xml": xxe.encode()}))}, "DTD")
euc = ('<?xml version="1.0" encoding="EUC-KR"?>' + section.split("?>", 1)[1]).encode("utf-8")
refused("non-UTF-8 XML declaration refused", {"hwpx_base64": b64(rebuilt({"Contents/section0.xml": euc}))}, "")

# ---------------------------------------------------------------- 링크
refused("link: random token refused", {"hwpx_link": "abc" * 30}, "링크")
refused("link: tampered token refused", {"hwpx_link": LINK[:-3] + ("AAA" if not LINK.endswith("AAA") else "BBB")},
        "링크")
os.environ["HWPX_MCP_SECRET"] = "another-deployment-" + "y" * 30
foreign = download_link.make_token({"p": dict(SMALL, kind="compose")})
foreign_path = download_link.make_token({"f": "plan.hwpx", "h": "0" * 64})
os.environ["HWPX_MCP_SECRET"] = SECRET
refused("link: another deployment's token refused", {"hwpx_link": f"https://elsewhere.example/download?d={foreign}"},
        "링크")
refused("link: another deployment's path token refused", {"hwpx_link": foreign_path}, "링크")
status, _, _ = request(port, "GET", f"/download?d={foreign}")
check("download: another deployment's token → 404", status == 404, str(status))
forged = download_link.make_token({"f": "../../README.md", "h": "0" * 64})       # 서명은 맞아도 경로 검사를 다시 한다
os.environ[inputs.FILES_DIR_ENV] = str(ROOT / ".tmp")
refused("link: signed path claim with '..' still refused", {"hwpx_link": forged}, "..")
del os.environ[inputs.FILES_DIR_ENV]
refused("link: path claim refused when folder input is off", {"hwpx_link": forged}, "꺼져")

# ---------------------------------------------------------------- 로컬 경로
if (FILES / "jx").exists():
    os.rmdir(FILES / "jx")              # 연결만 지운다(가리키는 폴더는 그대로)
shutil.rmtree(FILES, ignore_errors=True)
(FILES / "in").mkdir(parents=True)
(FILES / "in" / "plan.hwpx").write_bytes(GOOD)
(FILES / "big.hwpx").write_bytes(b"\0" * (inputs.MAX_HWPX_BYTES + 1))
OUTSIDE.write_bytes(GOOD)
os.environ[inputs.FILES_DIR_ENV] = str(FILES)
err, res = call(port, "read_hwpx", {"hwpx_path": "in/plan.hwpx"})
check("path: file inside folder reads", not err, str(res)[:200])
refused("path: '..' refused", {"hwpx_path": "../test_inputs_outside.hwpx"}, "..")
refused("path: '..' in the middle refused", {"hwpx_path": "in/../in/plan.hwpx"}, "..")
refused("path: absolute path outside refused", {"hwpx_path": str(OUTSIDE)}, "밖")
refused("path: server source file refused", {"hwpx_path": str(ROOT / "mcp_server" / "auth.py")}, "밖")
refused("path: folder itself refused", {"hwpx_path": str(FILES)}, "밖")
refused("path: subfolder (not a file) refused", {"hwpx_path": "in"}, "파일이 없습니다")
refused("path: missing file refused", {"hwpx_path": "in/none.hwpx"}, "파일이 없습니다")
refused("path: alternate data stream ':' refused", {"hwpx_path": "in/plan.hwpx:secret"}, ":")
refused("path: NUL refused", {"hwpx_path": "in/plan.hwpx\x00.txt"}, "올바르지")
refused("path: over 3MB refused", {"hwpx_path": "big.hwpx"}, "너무 큽니다")
link_target = FILES / "in" / "link.hwpx"
try:
    os.symlink(OUTSIDE, link_target)
    made_link = True
except (OSError, NotImplementedError):
    made_link = False
if made_link:
    refused("path: symlink to outside refused", {"hwpx_path": "in/link.hwpx"}, "링크")
else:
    print("SKIP path: symlink test (this OS user cannot make symlinks)")
try:                                    # Windows 디렉터리 연결(junction)은 관리자 권한 없이 만들 수 있다
    import _winapi
    _winapi.CreateJunction(str(ROOT / "mcp_server"), str(FILES / "jx"))
    refused("path: junction to outside folder refused", {"hwpx_path": "jx/auth.py"}, "링크")
    os.rmdir(FILES / "jx")              # 연결만 바로 지운다(나중에 폴더째 지울 때 따라가지 않게)
except (ImportError, AttributeError, OSError):
    print("SKIP path: junction test (not Windows)")
os.environ["VERCEL"] = "1"
refused("path: always off on Vercel", {"hwpx_path": "in/plan.hwpx"}, "꺼져")
del os.environ["VERCEL"]
del os.environ[inputs.FILES_DIR_ENV]

# ---------------------------------------------------------------- 고치기 입력
src = {"hwpx_base64": b64(GOOD)}
refused("edit: bad slot key refused", {**src, "slot_values": {"x:1": "a"}}, "슬롯 키", "edit_hwpx")
refused("edit: nothing to change refused", src, "비어 있지", "edit_hwpx")
refused("edit: replacement containing old text refused", {**src, "replacements": {"탐구": "탐구탐구"}}, "옛 글",
        "edit_hwpx")
refused("edit: 1-char replacement refused", {**src, "replacements": {"탐": "x"}}, "2개 이상", "edit_hwpx")
refused("edit: over budget refused by default", {**src, "slot_values": {"p:11": "❍ " + "가나다 " * 20}}, "예산",
        "edit_hwpx")
err, res = call(port, "edit_hwpx", {**src, "slot_values": {"p:11": "❍ " + "가나다 " * 20}, "allow_over_budget": True})
check("edit: over budget allowed with flag (noted)", not err and any("예산" in n for n in res.get("notes", [])),
      str(res)[:200])
refused("edit: too many slot values refused", {**src, "slot_values": {f"p:{i}": "a" for i in range(501)}}, "많습니다",
        "edit_hwpx")
refused("check: max_unchanged_ratio without reference refused", {**src, "max_unchanged_ratio": 0.5}, "reference",
        "check_hwpx")
refused("check: too many forbid words refused", {**src, "forbid": ["가나"] * 51}, "50", "check_hwpx")

# 치환 늘어남 계산은 표 칸 글을 한 번만 센다(앞 임무 재검수 지적). 600곳 × (102-2)자 × 2 = 120,000 ≤ 200,000 → 받음.
err, two = call(port, "compose_hwpx", {"title": "치환 시험", "return_base64": True,
                                       "blocks": [{"type": "table", "rows": [["QZ" * 300, "QZ" * 300]]}]})
check("compose 2-cell table for growth test", not err, str(two)[:200])
table_src = {"hwpx_base64": two.get("hwpx_base64", "")}
err, res = call(port, "edit_hwpx", {**table_src, "replacements": {"QZ": "VX" * 51}, "allow_over_budget": True})
check("edit: table text counted once, 120,000-char growth accepted",
      not err and res["edit"]["text_replacements"] > 0 and res["validate"]["status"] == "PASS", str(res)[:300])
refused("edit: growth over limit still refused (600 × 178 × 2 = 213,600)",
        {**table_src, "replacements": {"QZ": "VX" * 90}, "allow_over_budget": True}, "너무 커집니다", "edit_hwpx")

finish()
