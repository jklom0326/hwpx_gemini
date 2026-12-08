"""검사 보고: validate·줄 배치, page_guard(원본과 비교), content_guard(낱말·자리표시·같은 줄 비율), 문서 문체 검사.

낱말·자리표시·문체 검사는 원작처럼 줄 전체를 훑고, 원작 함수와 같은 결과를 낸다(tests/test_checks.py가 원작과 대조).
글을 자르지도 나누지도 않는다(검수 R1: 자르면 거짓 PASS, R2: 창 경계에서 놓침).
  - 원작 정규식 가운데 줄 길이의 제곱으로 느려지는 셋만 같은 답을 내는 선형 방법으로 바꿔 돌린다(2026-12-07 잼,
    50만 자 한 줄 최악 입력: 자리표시 `{{…}}` 약 72초·`<<…>>` 약 104초, 문체 규칙 MONEY_CHEONWON 약 1,062초 → 바꾼 뒤 아래 시험 참고).
    나머지 규칙은 같은 잼에서 0.06초 이하라 원작 정규식 그대로 쓴다.
  - 글 전체가 MAX_CHECK_TEXT_CHARS를 넘으면 낱말·문체 검사는 NOT_RUN(이유와 함께)으로 보고한다. PASS라고 하지 않는다.

검증: tests/test_checks.py(원작 대조·시간·page_guard 문단 예산), tests/test_file_tools.py(흐름)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, NamedTuple

from mcp_server.tools import ToolError, _call_script
from mcp_server.edit_safety import date_budget_profile

import content_guard  # noqa: E402  (tools가 scripts/를 sys.path에 넣는다)
import finalize_hwpx  # noqa: E402
import gonmun_lint  # noqa: E402  원작의 문서 문체 검사. check_hwpx의 골라 쓰는 항목으로만 부른다.
import page_guard  # noqa: E402
import text_extract  # noqa: E402
import validate as validate_mod  # noqa: E402

MAX_CHECK_TEXT_CHARS = 500_000        # 낱말·문체 검사에 넣는 글 전체 상한(넘으면 NOT_RUN)
MAX_WORDS = 50                        # forbid·require 낱말 수
MAX_WORD_CHARS = 200
MAX_FINDINGS = 100

# 원작 자리표시 정규식 → (여는 글, 닫는 글자). re.search와 같은 답을 _wrapped가 줄 길이에 비례해 낸다.
SLOW_PLACEHOLDERS = {r"\{\{[^}]+\}\}": ("{{", "}"), r"<<[^>]+>>": ("<<", ">")}
# 원작 문체 규칙 → 같은 일치를 내는 선형 정규식. 숫자 줄의 가운데에서 시작하는 일치는 줄 처음에서 시작해도 되므로
# (?<!\d)로 시작 자리를 줄이고, 되돌아갈 일이 없는 곳은 소유 수량자(++, *+)로 막는다.
LINEAR_RULES = {"MONEY_CHEONWON": (r"\d+\s*천\s*원", re.compile(r"(?<!\d)\d++\s*+천\s*+원"))}


class CheckText(NamedTuple):
    full: str                         # 뽑은 글 그대로(표 안 글 포함)
    too_long: bool


def check_text(path: Path) -> CheckText:
    return text_for_check(_call_script(text_extract.extract_plain, path, include_tables=True))


def text_for_check(full: str) -> CheckText:
    return CheckText(full, len(full) > MAX_CHECK_TEXT_CHARS)


def _not_run() -> dict[str, Any]:
    return {"status": "NOT_RUN", "reason": f"글이 {MAX_CHECK_TEXT_CHARS:,}자를 넘어 검사하지 않았습니다(통과가 아님)."}


def _wrapped(line: str, opener: str, closer: str) -> bool:
    """re.search(opener + '[^c]+' + c + c, line)이 찾는가(c = closer). 닫는 글자로 나눈 조각 k 안에 opener가 있고
    그 뒤에 한 글자 이상 남으며, 바로 다음 조각이 비어(닫는 글자 두 개 연속) 있으면 일치가 있다."""
    pieces = line.split(closer)
    for k in range(len(pieces) - 2):
        if pieces[k + 1] == "":
            at = pieces[k].find(opener)
            if at != -1 and at + len(opener) < len(pieces[k]):
                return True
    return False


# ---------------------------------------------------------------- 구조·쪽

def validate_report(path: Path) -> dict[str, Any]:
    errors = _call_script(validate_mod.validate, str(path))
    warnings = _call_script(finalize_hwpx.find_layout_warnings, path) if not errors else []
    return {"status": "PASS" if not errors else "FAIL", "errors": errors[:50],
            "layout_warnings": warnings[:30], "layout_warning_count": len(warnings)}


def page_guard_report(reference: Path, output: Path) -> dict[str, Any]:
    """원작 README의 양식 편집 조합(--skip-text-drift --no-strict-paragraph-budget)과 같은 비교."""
    ref = _call_script(page_guard.collect_metrics, reference)
    out = _call_script(page_guard.collect_metrics, output)
    errors: list[str] = []
    for label, attr in (("문단 수", "paragraph_count"), ("pageBreak 수", "page_break_count"),
                        ("columnBreak 수", "column_break_count"), ("표 수", "table_count")):
        if getattr(ref, attr) != getattr(out, attr):
            errors.append(f"{label} 불일치: ref={getattr(ref, attr)}, out={getattr(out, attr)}")
    if ref.table_shapes != out.table_shapes:
        errors.append("표 구조(rowCnt/colCnt/width/height/pageBreak) 불일치")
    ref_budget = _call_script(page_guard.collect_text_budget_profile, reference)
    out_budget = _call_script(page_guard.collect_text_budget_profile, output)
    errors.extend(_call_script(
        page_guard.compare_text_budget_profile,
        date_budget_profile(ref_budget, out_budget), out_budget,
        strict_paragraphs=False,
    ))
    return {"status": "PASS" if not errors else "FAIL", "errors": errors[:50]}


# ---------------------------------------------------------------- 낱말·자리표시

def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or len(value) > MAX_WORD_CHARS or not value.strip():
        raise ToolError(f"{label}: 낱말은 1~{MAX_WORD_CHARS}자 문자열이어야 합니다.")
    return value


def words(values: Any, label: str) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list) or len(values) > MAX_WORDS:
        raise ToolError(f"{label}: 낱말 {MAX_WORDS}개 이하의 목록이어야 합니다.")
    return [_text(v, label) for v in values]


def scan_text(text: str, forbid: list[str], require: list[str], placeholders: bool) -> list[Any]:
    """원작 content_guard.scan_text(정규식 칸 없이)와 같은 결과·같은 순서. 느린 자리표시 둘만 _wrapped로."""
    lines = text.splitlines()
    found: list[Any] = []
    for needle in forbid:
        found += content_guard._scan_literal(lines, needle, "forbidden")
    for pattern in content_guard.DEFAULT_PLACEHOLDER_PATTERNS if placeholders else []:
        slow = SLOW_PLACEHOLDERS.get(pattern)
        if slow is None:
            found += content_guard._scan_regex(lines, pattern, "placeholder")
        else:
            found += [content_guard.Finding("placeholder", pattern, no, content_guard._line_preview(line))
                      for no, line in enumerate(lines, start=1) if _wrapped(line, *slow)]
    for needle in require:
        if needle not in text:
            found.append(content_guard.Finding("missing-required", needle, 0, ""))
    return found


def content_report(args: dict[str, Any], ct: CheckText, ref: CheckText | None) -> dict[str, Any] | None:
    forbid = words(args.get("forbid"), "forbid")
    require = words(args.get("require"), "require")
    placeholders = bool(args.get("check_placeholders", True))
    ratio_max = args.get("max_unchanged_ratio")
    if ratio_max is not None and (isinstance(ratio_max, bool) or not isinstance(ratio_max, (int, float))
                                  or not 0 <= ratio_max <= 1):
        raise ToolError("max_unchanged_ratio: 0~1 사이 숫자여야 합니다.")
    if ratio_max is not None and ref is None:
        raise ToolError("max_unchanged_ratio는 기준 파일(reference_*)과 함께 써야 합니다.")
    if not (forbid or require or placeholders or ratio_max is not None):
        return None
    if ct.too_long or (ref is not None and ref.too_long):
        return _not_run()
    findings = scan_text(ct.full, forbid, require, placeholders)
    report: dict[str, Any] = {"findings": [f.__dict__ for f in findings[:MAX_FINDINGS]], "finding_count": len(findings)}
    failed = bool(findings)
    if ratio_max is not None:
        ratio, same, total = content_guard.unchanged_line_ratio(ref.full, ct.full)
        report["unchanged_ratio"] = {"ratio": round(ratio, 4), "unchanged_lines": same, "lines": total,
                                     "max": ratio_max}
        failed = failed or ratio > ratio_max
    report["status"] = "FAIL" if failed else "PASS"
    return report


# ---------------------------------------------------------------- 문서 문체

def lint_text(text: str) -> dict[str, Any]:
    """원작 gonmun_lint.lint_text와 같은 결과(같은 규칙·순서·꼴). LINEAR_RULES의 규칙만 선형 정규식으로 바꿔 돌린다."""
    findings: list[dict[str, Any]] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for code, severity, rx, message, suggest in gonmun_lint._RULES:
            linear = LINEAR_RULES.get(code)
            if linear is not None and linear[0] == rx.pattern:
                rx = linear[1]
            for match in rx.finditer(line):
                findings.append({"line": line_no, "match": match.group(0).strip(), "rule": code,
                                 "severity": severity, "message": message, "suggest": suggest})
    counts: dict[str, int] = {}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    return {"findings": findings, "summary": {"total": len(findings), **counts, "ok": counts.get("error", 0) == 0}}


def lint_report(ct: CheckText) -> dict[str, Any]:
    if ct.too_long:
        return _not_run()
    lint = lint_text(ct.full)
    return {"summary": lint["summary"], "findings": lint["findings"][:MAX_FINDINGS]}
