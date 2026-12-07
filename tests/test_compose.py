"""계획(안) 만들기: 예시 입력마다 HWPX를 만들고 validate PASS·제목·모양을 본다(서버 없이 tools를 바로 부름)."""

from helpers import check, finish  # helpers가 경로·시험용 비밀 값을 맞춘다

import zipfile  # noqa: E402

import validate as validate_mod  # noqa: E402

from mcp_server import tools  # noqa: E402
from plan_samples import SAMPLES, SCIENCE_FAIR  # noqa: E402


def built(args):
    params, warnings = tools.compose_params(args)
    with tools.Workdir() as wd:
        path, report = tools.compose_document(wd, params)
        errors = validate_mod.validate(str(path))
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("Contents/section0.xml").decode("utf-8")
        text = tools.document_text(path)
        sums = tools.table_sum_notes(path)
    return errors, xml, text, warnings + report["warnings"], sums


for name, args in SAMPLES.items():
    errors, xml, text, _, _ = built(args)
    check(f"{name}: validate PASS", errors == [], str(errors[:3]))
    check(f"{name}: title on page 1", args["title"] in text.split("\n")[0] or args["title"] in text[:300], text[:120])

errors, xml, text, warnings, sums = built(SCIENCE_FAIR)
paras = text.split("\n")
check("plan: chapter box '목 적' and ❍ item", "목 적" in paras and "❍ 학생의 과학적 사고력과 문제 해결력 신장" in paras, str(paras[:12]))
check("plan: page number", "pageNum" in xml)
check("plan: no '끝.'", "끝." not in text)
check("plan: '<' merged 합계 over 2 columns", 'colSpan="2"' in xml and "&lt;" not in xml)
check("plan: attachment page break", 'pageBreak="1"' in xml)
check("plan: org on the right under the title", "과학교육부" in paras[:4], str(paras[:4]))
check("plan: blanks found", "[장소]" in tools.fixups.find_blanks(text))
check("plan: sums agree (no note)", sums == [], str(sums))

# 합계가 틀리면 알린다
bad_sum = {"title": "예산 계획(안)", "blocks": [{"type": "table", "head": ["품목", "금액(원)"],
           "rows": [["가", "100"], ["나", "200"], ["합계", "999"]]}]}
check("wrong total is noted", any("합계가 맞지 않음" in n for n in built(bad_sum)[4]))

# style 키는 무엇이 와도 계획(안)으로 만든다(다른 문서 꼴은 없다)
e1, x1, *_ = built({**SCIENCE_FAIR, "style": "plan"})
e2, x2, *_ = built({**SCIENCE_FAIR, "style": "something-else"})
check("style key ignored: same document", e1 == e2 == [] and x1 == x2 == xml)

# 틀린 요일은 바로잡고 알린다
fixed = tools.fixups.fix_tree({"t": "2027. 3. 25.(월)"}, None, [])
check("weekday fixed", fixed["t"] == "2027. 3. 25.(목)", str(fixed))

# 입력 상한
try:
    tools.compose_params({"title": "t", "blocks": [{"type": "text", "text": "가"}] * 401})
    check("too many blocks refused", False)
except tools.ToolError as exc:
    check("too many blocks refused", "블록이 너무 많습니다" in str(exc), str(exc))
try:
    tools.compose_params({"title": "t", "blocks": []})
    check("empty blocks refused", False)
except tools.ToolError:
    check("empty blocks refused", True)

finish()
