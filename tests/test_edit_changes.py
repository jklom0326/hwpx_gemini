"""배열 편집·공백 보정·링크 재생·미변경 오류와 기존 입력 상한을 시험한다.

문서는 이 시험이 tests/ 임시 폴더에서 새로 만든다. 사용자 표본은 읽지 않는다.
검증: py -3 tests/test_edit_changes.py (tests/run_all.py가 자동 실행)
"""

from helpers import ROOT, call, check, finish, local_path, request, section_xml, start_server

import base64  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

from mcp_server import download_link, file_tools, tools  # noqa: E402
from mcp_server.edit_inputs import (  # noqa: E402
    MAX_SLOT_VALUES, MAX_TEXT_VALUE_CHARS, MAX_TOTAL_INPUT_CHARS, edit_request, resolve_replacements,
)

BODY = "일\u3000\u3000시: 미정"
OTHER = "행사 장소 미정"
GUIDANCE = "read_hwpx(format=plain)에 나온 글을 그대로 옛 글로 쓰거나 slots_hwpx의 자리로 slot_changes를 쓰세요"


def refused(label, raw, needle):
    try:
        edit_request(raw)
    except tools.ToolError as exc:
        check(label, needle in str(exc), str(exc))
    else:
        check(label, False, "입력을 거부하지 않음")


def test_inputs():
    merged = edit_request({"s": {"p:1": "가"}, "slot_changes": [{"slot": "p:2", "text": "나"}],
                           "r": {"예전": "새값"}, "changes": [{"old": "옛글", "new": "본문"}]})
    check("arrays merge into legacy s/r/o", merged == {
        "s": {"p:1": "가", "p:2": "나"}, "r": {"예전": "새값", "옛글": "본문"}, "o": False})
    check("legacy link edit remains compatible", edit_request(merged) == merged)
    for field, key, value, legacy in (("changes", "old", "new", "r"), ("slot_changes", "slot", "text", "s")):
        old = "옛글" if field == "changes" else "p:1"
        item = {key: old, value: "새글"}
        refused(f"{field}: duplicate with map", {legacy: {old: "새글"}, field: [item]}, "중복")
        refused(f"{field}: duplicate inside array", {field: [item, item]}, "중복")
        for invalid in ({}, [None], [{}], [{key: old}], [{key: 2, value: "값"}], [{key: old, value: 2}]):
            refused(f"{field}: invalid {invalid!r}", {field: invalid}, ":")
        refused(f"{field}: item limit", {field: [item] * (MAX_SLOT_VALUES + 1)}, "너무 많")
        refused(f"{field}: combined limit", {legacy: {old: "값"}, field: [item] * MAX_SLOT_VALUES}, "너무 많")
        refused(f"{field}: key length", {field: [{key: "x" * 201, value: ""}]}, "너무 깁")
        refused(f"{field}: value length", {field: [{key: old, value: "x" * (MAX_TEXT_VALUE_CHARS + 1)}]}, "너무 깁")
        check(f"{field}: value at limit", bool(edit_request({field: [
            {key: old, value: "x" * MAX_TEXT_VALUE_CHARS}]})))
    refused("invalid slot format", {"slot_changes": [{"slot": "p:no", "text": "값"}]}, "형식 오류")
    at_limit = [{"old": str(i).zfill(10), "new": "x" * 4990} for i in range(40)]
    check("combined chars at existing limit", sum(len(x["old"]) + len(x["new"]) for x in at_limit)
          == MAX_TOTAL_INPUT_CHARS and bool(edit_request({"changes": at_limit})))
    refused("combined chars above existing limit", {"changes": at_limit, "s": {"p:1": ""}}, "전체가 너무 깁")
    check("array count at existing limit", len(edit_request({"changes": [
        {"old": f"old{i}", "new": ""} for i in range(MAX_SLOT_VALUES)]})["r"]) == MAX_SLOT_VALUES)


def test_matching():
    for old, doc, expected in (("일  시", "일\u3000\u3000시 일\t시", "일\u3000\u3000시"),
                               ("일  시", "일시", "일시"), ("일\t\n시", "일 시", "일 시"),
                               ("일  시", "일\u3000시 일  시", "일  시"),
                               ("[일 시].*", "[일\u3000시].*", "[일\u3000시].*")):
        resolved, missing = resolve_replacements(doc, {old: "새글"})
        check(f"exact/escaped/first whitespace match {old!r}", resolved == {expected: "새글"} and not missing)
    resolved, missing = resolve_replacements("문서", {"없는 글" + str(i) + "x" * 50: "" for i in range(15)})
    check("not_found capped at 10 and 40 chars", len(missing) == 10 and all(len(x) == 40 for x in missing))
    started = time.process_time()
    resolve_replacements(" " * 200_000, {" 시작 끝": "새글"})
    resolve_replacements("a " * 100_000, {"a " * 90 + "z": "새글"})
    check("whitespace matching has bounded runtime", time.process_time() - started < 2)


def test_edits(port, source):
    err, result = call(port, "edit_hwpx", {**source, "changes": [{"old": OTHER, "new": "장소 미정"}]})
    check("changes edits text", not err and result["edit"]["text_replacements"] > 0, str(result)[:300])
    err, slots = call(port, "slots_hwpx", source)
    slot = next(s["key"] for s in slots["slots"] if "시: 미정" in s["preview"])
    err, result = call(port, "edit_hwpx", {**source, "slot_changes": [{"slot": slot, "text": "시간 미정"}]})
    check("slot_changes edits paragraph", not err and result["edit"]["paragraphs_updated"] == 1, str(result)[:300])
    err, result = call(port, "edit_hwpx", {**source, "replacements": {OTHER: "장소 미정"},
        "changes": [{"old": "일  시", "new": "시간"}], "return_base64": True})
    check("maps and arrays edit together", not err and result["edit"]["text_replacements"] > 0, str(result)[:300])
    if not err:
        edited = section_xml(base64.b64decode(result["hwpx_base64"]))
        check("U+3000 corrected in generated document", "시간: 미정" in edited and "장소 미정" in edited and BODY not in edited)
        claims = download_link.read_token(result["download_url"].split("d=", 1)[1])
        check("link stores actual whitespace key", claims["e"][-1]["r"] == {OTHER: "장소 미정", "일\u3000\u3000시": "시간"})
        status, _, data = request(port, "GET", local_path(result["download_url"]))
        check("link rebuild gives same section", status == 200 and section_xml(data) == edited)
        check("successful edit has empty not_found", result["edit"]["not_found"] == [])
    for extra in ({"replacements": {OTHER: "값"}, "changes": [{"old": OTHER, "new": "값"}]},
                  {"slot_values": {slot: "값"}, "slot_changes": [{"slot": slot, "text": "값"}]}):
        err, result = call(port, "edit_hwpx", {**source, **extra})
        check("HTTP duplicate keys rejected", err and "중복" in str(result))
    err, result = call(port, "edit_hwpx", {**source, "changes": [
        {"old": "일 시", "new": "시간"}, {"old": "일\t시", "new": "날짜"}]})
    check("normalized duplicate keys rejected", err and "중복" in str(result))


def test_missing(port, source):
    err, result = call(port, "edit_hwpx", {**source, "changes": [
        {"old": "문서에 없는 글", "new": "미정"}, {"old": OTHER, "new": "장소 미정"}]})
    check("partial missing returns not_found and link", not err and result["edit"]["not_found"] == ["문서에 없는 글"]
          and "download_url" in result, str(result)[:300])
    check("partial missing gives retry guidance", not err and any(GUIDANCE in note for note in result["notes"]))
    with patch.object(file_tools.download_link, "make_url", side_effect=AssertionError("링크를 만들면 안 됨")) as make_url:
        err, result = call(port, "edit_hwpx", {**source, "changes": [{"old": "문서에 없는 글", "new": "미정"}]})
        check("all missing is ToolError with guidance", err and "바뀐 글이 없습니다. 못 찾은 옛 글:" in str(result)
              and GUIDANCE in str(result), str(result)[:300])
        check("all missing never creates a link", not make_url.called and "download_url" not in str(result))
        err, result = call(port, "edit_hwpx", {**source, "changes": [{"old": "없음", "new": "문서에 넣으려던 긴 새 글"}]})
        check("all missing gives guidance before budget checks", err and "바뀐 글이 없습니다." in str(result)
              and GUIDANCE in str(result) and not make_url.called)
    for old, new in (("", "값"), ("일", "값"), ("일  시", "일  시 값")):
        err, result = call(port, "edit_hwpx", {**source, "changes": [{"old": old, "new": new}]})
        check("array preserves original replacement guards", err, str(result)[:200])
    err, result = call(port, "edit_hwpx", {**source, "changes": [{"old": "일  시", "new": "일\u3000\u3000시 값"}]})
    check("resolved key still checks containment guard", err and "새 글 안에 옛 글" in str(result))
    err, result = call(port, "edit_hwpx", {**source, "changes": [{"old": OTHER, "new": "매우 긴 새로운 행사 장소 안내"}]})
    check("array preserves text budget", err and "예산" in str(result))


test_inputs()
test_matching()
with tempfile.TemporaryDirectory(dir=ROOT / "tests", prefix="edit-changes-") as folder:
    with patch("tempfile.tempdir", folder):
        port = start_server()
        err, made = call(port, "create_hwpx", {"title": "배열 고치기 시험", "blocks": [
            {"type": "text", "text": BODY}, {"type": "text", "text": OTHER}]})
        check("new sample created in tests", not err, str(made)[:200])
        source = {"hwpx_link": made["download_url"]}
        test_edits(port, source)
        test_missing(port, source)
finish()
