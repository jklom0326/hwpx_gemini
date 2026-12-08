"""일반 문서 세 종류의 구조·모양·링크 재생성과 양식 보존 고치기를 확인한다.

검증: py -3 tests/test_create.py (네트워크 없음, 로컬 시험 서버만 사용)
"""

from helpers import ROOT, call, check, finish, local_path, request, section_xml, start_server

import base64  # noqa: E402
import io  # noqa: E402
import zipfile  # noqa: E402

from lxml import etree  # noqa: E402
from mcp_server import tools  # noqa: E402

import validate as validate_mod  # noqa: E402

port = start_server()
TEMP = ROOT / ".tmp" / "test_create"
TEMP.mkdir(parents=True, exist_ok=True)
SAMPLES = [
    ("현장체험학습 안내 가정통신문", "체험학습 안내", "현장체험학습을 다음과 같이 안내합니다.",
     "편한 신발과 물을 준비해 주세요.", "체험 장소"),
    ("학부모 상담 주간 안내문", "상담 신청 안내", "가정과 학교가 함께 학생의 성장을 살피는 상담 주간입니다.",
     "희망하는 상담 시간을 적어 주세요.", "상담 장소"),
    ("과학실 안전 수칙 한 장", "실험 전 확인", "모두의 안전을 위해 다음 수칙을 지켜 주세요.",
     "실험 전에 보안경을 착용합니다.", "실험 장소"),
]


def validate_bytes(data: bytes, name: str) -> bool:
    path = TEMP / name
    path.write_bytes(data)
    return validate_mod.validate(str(path)) == []


def blocks(heading: str, text: str, item: str, place: str) -> list[dict]:
    return [{"type": "heading", "level": 1, "text": heading},
            {"type": "text", "text": text},
            {"type": "item", "level": 1, "label": "일자", "text": "[실시 일자]"},
            {"type": "item", "level": 2, "text": item},
            {"type": "item", "level": 3, "text": "[준비물]"},
            {"type": "note", "text": "변경 사항은 별도로 안내합니다."},
            {"type": "table", "head": ["항목", "안내"], "rows": [[place, "[장소]"], ["문의", "[연락처]"]]}]


for number, (title, heading, text, item, place) in enumerate(SAMPLES):
    err, made = call(port, "create_hwpx", {"title": title, "org": "[학교 이름]",
                                         "blocks": blocks(heading, text, item, place), "return_base64": True})
    check(f"document {number}: create succeeds", not err, str(made)[:300])
    if err:
        continue
    data = base64.b64decode(made["hwpx_base64"])
    xml = section_xml(data)
    root = etree.fromstring(xml.encode())
    ns = {"hp": "http://www.hancom.co.kr/hwpml/2011/paragraph"}
    written = "".join(root.xpath(".//hp:t/text()", namespaces=ns))
    check(f"document {number}: validate PASS", validate_bytes(data, f"created_{number}.hwpx"))
    check(f"document {number}: title and body", title in written and text in written)
    check(f"document {number}: no automatic plan headings", "Ⅰ" not in xml and "목 적" not in xml)
    check(f"document {number}: plain title, no page number band",
          len(root.xpath(".//hp:tbl", namespaces=ns)) == 1 and not root.xpath(".//hp:pageNum", namespaces=ns))
    check(f"document {number}: ordinary bullets", all(marker in written for marker in ("○", "-", "·")))
    check(f"document {number}: blanks and lifetime", "[실시 일자]" in made.get("blanks", []) and made.get("link_open_for"))
    err, read = call(port, "read_hwpx", {"hwpx_link": made["download_url"]})
    check(f"document {number}: extracted text has no plan headings",
          not err and title in read["text"] and "Ⅰ" not in read["text"] and "목 적" not in read["text"], str(read)[:250])
    status, _, downloaded = request(port, "GET", local_path(made["download_url"]))
    check(f"document {number}: download 200 validates", status == 200 and validate_bytes(downloaded, f"download_{number}.hwpx"))
    err, edited = call(port, "edit_hwpx", {"hwpx_link": made["download_url"],
                                         "replacements": {"[실시 일자]": "3월 25일"}})
    check(f"document {number}: edit succeeds and keeps structure",
          not err and edited["validate"]["status"] == "PASS" and edited["page_guard"]["status"] == "PASS", str(edited)[:250])
    if not err:
        status, _, changed = request(port, "GET", local_path(edited["download_url"]))
        xml = section_xml(changed) if status == 200 else ""
        check(f"document {number}: edited link has new date", "3월 25일" in xml and "[실시 일자]" not in xml)

err, made = call(port, "create_hwpx", {"title": "안내", "blocks": [
    {"type": "chapter", "text": "목적"}, {"type": "section", "text": "안내 사항"},
    {"type": "box", "text": "핵심 안내"}, {"type": "text", "text": "내용"}], "return_base64": True})
check("old heading kinds: reported as ordinary headings", not err and any(
    "heading 소제목" in note for note in made.get("notes", [])), str(made)[:250])
if not err:
    xml = section_xml(base64.b64decode(made["hwpx_base64"]))
    check("old heading kinds: no Roman labels or boxes", "Ⅰ" not in xml and "<hp:tbl" not in xml and "목적" in xml)

err, merged = call(port, "create_hwpx", {"title": "붙임 포함 안내", "blocks": [
    {"type": "table", "head": ["항목", "내용", "비고"],
     "rows": [["안내", "<", "[실시 일자]"], ["^", "^", "확인"]]}],
    "attachments": [{"name": "신청서", "blocks": [{"type": "heading", "level": 2, "text": "신청 내용"},
                    {"type": "text", "text": "[학생 이름]"}]}], "return_base64": True})
check("merges and attachment: ordinary document validates",
      not err and validate_bytes(base64.b64decode(merged["hwpx_base64"]), "merged.hwpx"), str(merged)[:250])
check("default document filename", tools.download_filename({"kind": "document", "title": ""}) == "문서.hwpx")
err, result = call(port, "create_hwpx", {"blocks": [{"type": "text", "text": "내용"}]})
check("title required", err and "title" in str(result), str(result)[:150])
finish()
