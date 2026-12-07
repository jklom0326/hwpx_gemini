"""검사 보고: validate·줄 배치, page_guard(원본과 비교), content_guard(낱말·자리표시·같은 줄 비율), 문서 문체 검사.

글을 자르지 않는다(검수 R1: 줄을 2,000자에서 자르면 뒤쪽 금지 낱말·TODO를 못 봐 FAIL이 PASS가 됐다).
  - 긴 줄은 WINDOW_CHARS 창으로 나눠 보되 창끼리 WINDOW_OVERLAP만큼 겹친다. 낱말은 MAX_WORD_CHARS(=겹침) 이하라
    어떤 낱말도 한 창 안에 통째로 들어간다. 정규식이 아주 긴 줄 하나에서 오래 도는 것도 막는다.
  - 찾은 곳의 줄 번호는 원래 글의 줄 번호다. 겹친 곳에서 두 번 찾은 것은 한 번만 센다.
  - 글 전체가 MAX_CHECK_TEXT_CHARS를 넘으면 낱말·문체 검사는 NOT_RUN(이유와 함께)으로 보고한다. PASS라고 하지 않는다.

검증: tests/test_file_tools.py(흐름), tests/test_inputs.py(긴 문단 회귀)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, NamedTuple

from mcp_server.tools import ToolError, _call_script

import content_guard  # noqa: E402  (tools가 scripts/를 sys.path에 넣는다)
import finalize_hwpx  # noqa: E402
import gonmun_lint  # noqa: E402  원작의 문서 문체 검사. check_hwpx의 골라 쓰는 항목으로만 부른다.
import page_guard  # noqa: E402
import text_extract  # noqa: E402
import validate as validate_mod  # noqa: E402

MAX_CHECK_TEXT_CHARS = 500_000        # 낱말·문체 검사에 넣는 글 전체 상한(넘으면 NOT_RUN)
MAX_WORDS = 50                        # forbid·require 낱말 수
MAX_WORD_CHARS = 200
WINDOW_CHARS = 2000                   # 긴 줄을 나눠 보는 창 크기
WINDOW_OVERLAP = MAX_WORD_CHARS       # 창 겹침 = 낱말 최대 길이
MAX_FINDINGS = 100


class CheckText(NamedTuple):
    full: str                         # 뽑은 글 그대로(표 안 글 포함)
    windows: list[tuple[int, int, str]]   # (원래 줄 번호, 그 줄 안 시작 위치, 창 글)
    too_long: bool


def check_text(path: Path) -> CheckText:
    return split_windows(_call_script(text_extract.extract_plain, path, include_tables=True))


def split_windows(full: str) -> CheckText:
    if len(full) > MAX_CHECK_TEXT_CHARS:
        return CheckText(full, [], True)
    step = WINDOW_CHARS - WINDOW_OVERLAP
    windows: list[tuple[int, int, str]] = []
    for no, line in enumerate(full.splitlines(), start=1):
        start = 0
        while True:
            windows.append((no, start, line[start:start + WINDOW_CHARS]))
            if start + WINDOW_CHARS >= len(line):
                break
            start += step
    return CheckText(full, windows, False)


def _owns(window: tuple[int, int, str], offset: int) -> bool:
    """창 안 offset에서 시작한 것을 이 창이 셀까(겹친 앞부분에서 시작한 것은 앞 창이 이미 셌다)."""
    _, start, _ = window
    return start == 0 or offset >= WINDOW_OVERLAP


def _not_run() -> dict[str, Any]:
    return {"status": "NOT_RUN", "reason": f"글이 {MAX_CHECK_TEXT_CHARS:,}자를 넘어 검사하지 않았습니다(통과가 아님)."}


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
    errors.extend(_call_script(
        page_guard.compare_text_budget_profile,
        _call_script(page_guard.collect_text_budget_profile, reference),
        _call_script(page_guard.collect_text_budget_profile, output),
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


def _scan_windows(ct: CheckText, forbid: list[str], placeholders: bool) -> list[dict[str, Any]]:
    """원작 content_guard.scan_text를 창마다 불러 원래 줄 번호로 바꾼다. 같은 줄·같은 낱말은 한 번(원작도 줄마다 한 번)."""
    seen: set[tuple[str, str, int]] = set()
    found: list[dict[str, Any]] = []
    for no, _, chunk in ct.windows:
        hits = _call_script(content_guard.scan_text, chunk, forbid=forbid, forbid_regex=[], require=[],
                            require_regex=[],
                            placeholder_regex=content_guard.DEFAULT_PLACEHOLDER_PATTERNS if placeholders else [])
        for f in hits:
            key = (f.kind, f.pattern, no)
            if key not in seen:
                seen.add(key)
                found.append({"kind": f.kind, "pattern": f.pattern, "line": no, "text": f.text})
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
    findings = _scan_windows(ct, forbid, placeholders)
    findings += [{"kind": "missing-required", "pattern": w, "line": 0, "text": ""}
                 for w in require if not any(w in chunk for _, _, chunk in ct.windows)]
    report: dict[str, Any] = {"findings": findings[:MAX_FINDINGS], "finding_count": len(findings)}
    failed = bool(findings)
    if ratio_max is not None:
        ratio, same, total = content_guard.unchanged_line_ratio(ref.full, ct.full)
        report["unchanged_ratio"] = {"ratio": round(ratio, 4), "unchanged_lines": same, "lines": total,
                                     "max": ratio_max}
        failed = failed or ratio > ratio_max
    report["status"] = "FAIL" if failed else "PASS"
    return report


# ---------------------------------------------------------------- 문서 문체

def lint_report(ct: CheckText) -> dict[str, Any]:
    """원작 gonmun_lint.lint_text와 같은 규칙·같은 결과 꼴. 줄 대신 창을 돌고, 겹친 곳에서 시작한 것은 앞 창만 센다."""
    if ct.too_long:
        return _not_run()
    findings: list[dict[str, Any]] = []
    for window in ct.windows:
        no, _, chunk = window
        for code, severity, rx, message, suggest in gonmun_lint._RULES:
            for match in rx.finditer(chunk):
                if _owns(window, match.start()):
                    findings.append({"line": no, "match": match.group(0).strip(), "rule": code,
                                     "severity": severity, "message": message, "suggest": suggest})
    counts: dict[str, int] = {}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    summary = {"total": len(findings), **counts, "ok": counts.get("error", 0) == 0}
    return {"summary": summary, "findings": findings[:MAX_FINDINGS]}
