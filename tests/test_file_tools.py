"""받은 파일 도구 흐름 시험(HTTP로 부름): 만들기 → 읽기·자리 → 한 자리 고치기 → validate·page_guard PASS → 검사.

같은 흐름을 세 입력 길로 돌린다: base64, 내려받기 링크(전체 주소·토큰만), 로컬 폴더 경로.
사용: python tests/test_file_tools.py
"""

from helpers import ROOT, call, check, finish, local_path, request, start_server

import base64  # noqa: E402
import io  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import zipfile  # noqa: E402

from mcp_server import inputs  # noqa: E402
from plan_samples import SCIENCE_FAIR  # noqa: E402

import validate as validate_mod  # noqa: E402

port = start_server()
TITLE = SCIENCE_FAIR["title"]
SLOT = "p:11"                                    # '❍ 학생의 과학적 사고력과 문제 해결력 신장'(예산 18자)
NEW_TEXT = "❍ 학생의 과학적 탐구 능력 신장"
SECOND_SLOT = "p:12"                             # '❍ 탐구 결과를 나누는 발표 문화 조성'
SECOND_TEXT = "❍ 탐구 결과를 함께 나누는 문화"
FILES = ROOT / ".tmp" / "test_files"


def text_of(hwpx: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(hwpx)) as zf:
        return zf.read("Contents/section0.xml").decode("utf-8")


def validate_bytes(hwpx: bytes, name: str) -> list[str]:
    path = ROOT / ".tmp" / name
    path.write_bytes(hwpx)
    return validate_mod.validate(str(path))


def download(url: str) -> tuple[int, bytes]:
    status, _, body = request(port, "GET", local_path(url))
    return status, body


def flow(label: str, source: dict, reference: dict) -> dict:
    """source/reference: {"hwpx_base64": …} 같은 입력 칸. 고친 결과(dict)를 돌려준다."""
    err, res = call(port, "read_hwpx", {**source, "format": "plain"})
    check(f"{label}: read plain has title", not err and TITLE in res["text"], str(res)[:200])
    err, res = call(port, "read_hwpx", {**source, "format": "markdown"})
    check(f"{label}: read markdown has table cell line", not err and "\n  사전 홍보\n" in res["text"], str(res)[:200])
    err, res = call(port, "read_hwpx", {**source, "format": "structure"})
    check(f"{label}: read structure", not err and "문서 구조" in res["text"] and "페이지" in res["text"], str(res)[:200])
    err, res = call(port, "slots_hwpx", source)
    slot = next((s for s in res["slots"] if s["key"] == SLOT), None) if not err else None
    check(f"{label}: slots has {SLOT} with budget", slot is not None and slot["max_chars"] >= 14, str(res)[:200])
    err, edited = call(port, "edit_hwpx", {**source, "slot_values": {SLOT: NEW_TEXT}})
    check(f"{label}: edit ok", not err and edited["edit"]["paragraphs_updated"] == 1, str(edited)[:300])
    if err:
        return {}
    check(f"{label}: edit validate PASS", edited["validate"]["status"] == "PASS", str(edited["validate"])[:300])
    check(f"{label}: edit page_guard PASS", edited["page_guard"]["status"] == "PASS", str(edited["page_guard"])[:300])
    out_way = {"hwpx_base64": edited["hwpx_base64"]} if "hwpx_base64" in edited else {"hwpx_link": edited.get("download_url")}
    err, res = call(port, "check_hwpx", {**out_way, **reference, "require": ["탐구 능력"], "forbid": ["사고력"],
                                          "check_placeholders": False, "gonmun_lint": True})
    ok = (not err and res["validate"]["status"] == "PASS" and res["page_guard"]["status"] == "PASS"
          and res["content_guard"]["status"] == "PASS" and "summary" in res["gonmun_lint"])
    check(f"{label}: check edited vs reference PASS", ok, str(res)[:400])
    err, res = call(port, "check_hwpx", {**out_way, "require": ["사고력"], "check_placeholders": False})
    check(f"{label}: check catches missing word", not err and res["content_guard"]["status"] == "FAIL", str(res)[:300])
    return edited


# ---------------------------------------------------------------- 만들기
err, made = call(port, "compose_hwpx", {**SCIENCE_FAIR, "return_base64": True})
check("compose return_base64 gives file and link", not err and made.get("hwpx_base64") and made.get("download_url"),
      str(made)[:200])
b64 = made["hwpx_base64"]
link = made["download_url"]
err, plain = call(port, "compose_hwpx", SCIENCE_FAIR)
check("compose without return_base64 gives link only", not err and "hwpx_base64" not in plain)

# ---------------------------------------------------------------- base64
edited = flow("base64", {"hwpx_base64": b64}, {"reference_base64": b64})
check("base64: edited result comes back as base64 (no link)",
      "hwpx_base64" in edited and "download_url" not in edited and edited.get("notes"), str(edited)[:300])
data = base64.b64decode(edited["hwpx_base64"])
check("base64: edited file has new text", "탐구 능력 신장" in text_of(data) and "사고력" not in text_of(data))
check("base64: edited file validate PASS (direct)", validate_bytes(data, "test_b64_edit.hwpx") == [])

# ---------------------------------------------------------------- 링크
edited = flow("link", {"hwpx_link": link}, {"reference_link": link})
check("link: edited result has download_url, no base64", "download_url" in edited and "hwpx_base64" not in edited,
      str(edited)[:300])
status, data = download(edited["download_url"])
check("link: edited link downloads", status == 200 and "탐구 능력 신장" in text_of(data), str(status))
check("link: downloaded edit validate PASS", validate_bytes(data, "test_link_edit.hwpx") == [])
token = edited["download_url"].split("d=", 1)[1]
err, second = call(port, "edit_hwpx", {"hwpx_link": token, "slot_values": {SECOND_SLOT: SECOND_TEXT}})
check("link: token-only input, second edit chained", not err and "download_url" in second, str(second)[:300])
status, data = download(second["download_url"])
both = text_of(data) if status == 200 else ""
check("link: chained link has both edits", "탐구 능력 신장" in both and "함께 나누는 문화" in both, str(status))
check("link: chained file name marked once", second["filename"].count("(고침)") == 1, second["filename"])
err, res = call(port, "edit_hwpx", {"hwpx_link": link, "slot_values": {SLOT: NEW_TEXT}, "return_base64": True})
check("link: return_base64 adds file", not err and "hwpx_base64" in res and "download_url" in res)

# ---------------------------------------------------------------- 로컬 폴더 경로
shutil.rmtree(FILES, ignore_errors=True)
(FILES / "sub").mkdir(parents=True)
(FILES / "sub" / "plan.hwpx").write_bytes(base64.b64decode(b64))
err, res = call(port, "read_hwpx", {"hwpx_path": "sub/plan.hwpx"})
check("path: off without --files-dir", err and "꺼져" in str(res), str(res)[:200])
os.environ[inputs.FILES_DIR_ENV] = str(FILES)
edited = flow("path", {"hwpx_path": "sub/plan.hwpx"}, {"reference_path": str(FILES / "sub" / "plan.hwpx")})
check("path: edited result has download_url", "download_url" in edited, str(edited)[:300])
status, data = download(edited["download_url"])
check("path: link re-reads folder file and edits", status == 200 and "탐구 능력 신장" in text_of(data), str(status))
check("path: original file untouched", (FILES / "sub" / "plan.hwpx").read_bytes() == base64.b64decode(b64))
(FILES / "sub" / "plan.hwpx").write_bytes(data)      # 원본을 다른 내용으로 바꿔 둔다
status, body = download(edited["download_url"])
check("path: link refuses after original changed", status == 400 and "바뀌어" in body.decode("utf-8"), str(status))
del os.environ[inputs.FILES_DIR_ENV]
status, body = download(edited["download_url"])
check("path: link refuses when folder input is off", status == 400, str(status))

finish()
