"""날짜·학교장 꼬리말, 예산 거부, 겹친 단위와 링크 재생성을 실제 도구로 재현한다.

검증: .venv/Scripts/python.exe tests/test_round2.py
임시 파일은 저장소 안에만 만든다. 외부 통신과 실제 보관소는 쓰지 않는다.
"""

from helpers import ROOT, call, check, finish, local_path, request, start_server

import base64  # noqa: E402
from copy import deepcopy  # noqa: E402
from pathlib import Path  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402
import zipfile  # noqa: E402

from lxml import etree  # noqa: E402

from mcp_server import file_tools, tools  # noqa: E402
from mcp_server.document_style import add_footer  # noqa: E402
from tools.acceptance_check import guard_errors  # noqa: E402

SAFETY_TEXT = "실험 전에 보안경을 착용합니다."
DATE = "2027. 3. 25."


def create(port, title, text=SAFETY_TEXT, **extra):
    args = {"title": title, "blocks": [{"type": "text", "text": text}], "return_base64": True, **extra}
    error, made = call(port, "create_hwpx", args)
    check(f"create: {title}", not error, str(made)[:200])
    if error:
        finish()
    return made


def read(port, source):
    error, result = call(port, "read_hwpx", source)
    check("read succeeds", not error, str(result)[:100])
    return result["text"] if not error else ""


def edit(port, source, changes):
    error, result = call(port, "edit_hwpx", {**source, "changes": changes})
    check("changes edit succeeds", not error, str(result)[:250])
    return result if not error else {}


def split_unit(data):
    """날짜 칸 뒤의 단위를 별도 run으로 나눠 실제 HWPX 치환 경계를 시험한다."""
    import io
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as original, zipfile.ZipFile(output, "w") as target:
        for info in original.infolist():
            body = original.read(info)
            if info.filename == "Contents/section0.xml":
                root = etree.fromstring(body)
                ns = {"hp": "http://www.hancom.co.kr/hwpml/2011/paragraph"}
                node = next(t for t in root.xpath(".//hp:t", namespaces=ns) if "[일]일" in (t.text or ""))
                node.text = node.text.removesuffix("일")
                run = node.getparent()
                extra = etree.Element(run.tag, run.attrib)
                etree.SubElement(extra, node.tag).text = "일"
                run.addnext(extra)
                body = etree.tostring(root, encoding="utf-8")
            target.writestr(info, body)
    return output.getvalue()


with tempfile.TemporaryDirectory(prefix=".tmp-round2-", dir=ROOT) as folder, patch.object(tempfile, "tempdir", folder):
    port = start_server()
    safety = create(port, "과학실 안전 수칙")
    source = {"hwpx_link": safety["download_url"]}
    text = read(port, source)
    check("safety: date footer without principal", text.endswith("[작성 일자]") and "학교명" not in text)
    check("safety: footer note", any("날짜 줄([작성 일자])" in n and "edit_hwpx" in n for n in safety["notes"]))
    before = read(port, {"hwpx_base64": safety["hwpx_base64"]})
    status, _, data = request(port, "GET", local_path(safety["download_url"]))
    check("download link regenerates identical text", status == 200
          and read(port, {"hwpx_base64": base64.b64encode(data).decode()}) == before)
    for title, body, principal in (
            ("가정통신문", SAFETY_TEXT, "[학교명]장"),
            ("한빛중학교 안내", SAFETY_TEXT, "한빛중학교장"),
            ("알림", "한빛초등학교 소식입니다.", "한빛초등학교장"),
            ("신청", "한빛고등학교 소식입니다.", "한빛고등학교장")):
        made = create(port, title, body)
        text = read(port, {"hwpx_link": made["download_url"]})
        check(f"principal: {principal}", text.endswith("[작성 일자]\n" + principal))
    params, _ = tools.compose_params({"kind": "document", "title": "가정통신문", "blocks": [
        {"type": "text", "text": SAFETY_TEXT}]})
    snapshot, notes = deepcopy(params), []
    once = add_footer(params, notes)
    again_notes = []
    check("footer idempotent; input unmodified", add_footer(once, again_notes) == once
          and not again_notes and params == snapshot)
    check("footer blocks centered", all(b["align"] == "center" for b in once["blocks"][-2:]))
    for date in (DATE, "3월 25일", "[월]월 [일]일", "[실시 일자]"):
        made = create(port, "가정통신문", date + "\n학교장")
        text = read(port, {"hwpx_link": made["download_url"]})
        check(f"existing date/principal preserved: {date}", text.endswith(date + "\n학교장")
              and "[작성 일자]" not in text and "[학교명]장" not in text)
    for principal in ("교장", "한빛중학교장", "[학교명]장"):
        made = create(port, "가정통신문", principal)
        text = read(port, {"hwpx_link": made["download_url"]})
        check("existing principal preserved", text.count(principal) == 1 and "[학교명]장" not in text.replace(principal, ""))
    error, plan = call(port, "compose_hwpx", {"title": "안전 교육 계획(안)", "blocks": [
        {"type": "text", "text": SAFETY_TEXT}]})
    check("plan footer unchanged", not error and "[작성 일자]" not in read(port, {"hwpx_link": plan["download_url"]}))
    edited = edit(port, source, [{"old": "[작성 일자]", "new": DATE}])
    if edited:
        check("date filled without over-budget opt-in", DATE in read(port, {"hwpx_link": edited["download_url"]}))
        check("full date passes page guard", edited["page_guard"]["status"] == "PASS", str(edited["page_guard"]))
        original_path, dated_path = Path(folder) / "original.hwpx", Path(folder) / "dated.hwpx"
        original_path.write_bytes(base64.b64decode(safety["hwpx_base64"]))
        status, _, dated = request(port, "GET", local_path(edited["download_url"]))
        dated_path.write_bytes(dated)
        check("acceptance guard shares full date budget", status == 200 and not guard_errors(original_path, dated_path))
    oversized = [{"old": SAFETY_TEXT, "new": "안전한 실험을 위해 보안경과 보호 장갑을 반드시 착용하고 주의합니다."}]
    error, message = call(port, "edit_hwpx", {**source, "changes": oversized})
    check("budget guidance rejects longer changes", error and "더 짧은" in message
          and "사용자가 길어도 된다고 할 때만" in message)
    check("rejected changes leave source intact", read(port, source) == before)
    error, message = call(port, "edit_hwpx", {**source, "changes": oversized + [{"old": "[작성 일자]", "new": DATE}]})
    check("date filling never bypasses other text budgets", error and "더 짧은" in message)
    error, message = call(port, "edit_hwpx", {**source, "changes": [{"old": "[작성 일자]", "new": "아주 길고 임의적인 내용입니다."}]})
    check("date exception rejects arbitrary text", error and "더 짧은" in message)
    path, output = Path(folder) / "source.hwpx", Path(folder) / "rejected.hwpx"
    path.write_bytes(base64.b64decode(safety["hwpx_base64"]))
    try:
        file_tools.apply_edit(path, output, {"r": {SAFETY_TEXT: oversized[0]["new"]}, "s": {}, "o": False})
        check("budget raises ToolError", False)
    except tools.ToolError as exc:
        check("budget raises ToolError without writing output", "더 짧은" in str(exc) and not output.exists())
    check("budget rejection leaves original bytes intact", path.read_bytes() == base64.b64decode(safety["hwpx_base64"]))
    made = create(port, "날짜 칸", "[년]년 [월]월 [일]일 / [일] / 원래 25일일")
    changed = edit(port, {"hwpx_link": made["download_url"]}, [{"old": "[일]", "new": "25일"}])
    if changed:
        text = read(port, {"hwpx_link": changed["download_url"]})
        check("unit consumed; existing duplicate preserved", "[월]월 25일 / 25일 / 원래 25일일" in text
              and text.count("25일일") == 1 and not changed["edit"]["warnings"])
    made = create(port, "날짜 칸", "[년]년 [월]월 [일]일")
    changed = edit(port, {"hwpx_link": made["download_url"]}, [{"old": "[일]", "new": "25일"}])
    if changed:
        text = read(port, {"hwpx_link": changed["download_url"]})
        check("requested duplicate-day reproduction", "25일" in text and "25일일" not in text)
    split = base64.b64encode(split_unit(base64.b64decode(made["hwpx_base64"]))).decode()
    changed = edit(port, {"hwpx_base64": split}, [{"old": "[일]", "new": "25일"}])
    if changed:
        text = read(port, {"hwpx_base64": changed["hwpx_base64"]})
        check("unit split across runs is consumed", "25일" in text and "25일일" not in text)
    made = create(port, "경고 시험", "길이가 충분한 날짜 칸입니다.")
    error, slots = call(port, "slots_hwpx", {"hwpx_link": made["download_url"]})
    key = next(s["key"] for s in slots["slots"] if s["preview"] == "길이가 충분한 날짜 칸입니다.")
    error, changed = call(port, "edit_hwpx", {"hwpx_link": made["download_url"],
                                           "slot_changes": [{"slot": key, "text": "25일일"}]})
    check("unresolved newly doubled unit appears in notes", not error and "겹친 단위: 25일일" in changed.get("notes", []))

finish()
