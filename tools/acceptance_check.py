"""받은 HWPX의 구조·페이지 변화 위험·필수/금지 글·도구 호출을 검사한다.

사용: py -3 tools/acceptance_check.py <받은 파일> <기대값 json>
      [--original <원본>] [--log <서버 기록 줄 파일>]
상대 파일 경로는 기대값 JSON의 폴더 기준. --original이 JSON original보다 우선한다.
종료: 0 PASS, 1 FAIL, 2 사용법·읽기 오류. 지정했지만 없거나 빈 로그는 FAIL.
page_guard는 실제 쪽수가 아닌 문단·표·나눔 구조와 칸 글자 예산을 비교한다.
검증: py -3 tests/test_acceptance_check.py → 종료 0.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
from mcp_server.edit_safety import date_budget_profile  # noqa: E402
import page_guard  # noqa: E402
from text_extract import extract_plain  # noqa: E402
from validate import validate  # noqa: E402

NUMBER_RE = re.compile(r"\d+")
BRACKETS_RE = re.compile(r"\[[^\[\]]*\]")
DOUBLED_UNIT_RE = re.compile(r"\d+(일|월|년|시|분)\1")
MAX_EVIDENCE = 5
CONTEXT_CHARS = 20


def load_expectations(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("기대값은 JSON 객체여야 합니다")
    for key in ("required", "forbidden", "forbidden_tools", "required_tools"):
        value = data.get(key, [] if key == "required_tools" else None)
        if not isinstance(value, list) or any(not isinstance(w, str) or not w.strip() for w in value):
            raise ValueError(f"{key}: 비어 있지 않은 문자열 목록이 필요합니다")
    if "original" in data and (not isinstance(data["original"], str) or not data["original"].strip()):
        raise ValueError("original: 원본 경로 문자열이 필요합니다")
    if "page_guard" in data and not isinstance(data["page_guard"], bool):
        raise ValueError("page_guard: true 또는 false여야 합니다")
    if "allowed_new_numbers" in data:
        numbers = data["allowed_new_numbers"]
        if not isinstance(numbers, list) or any(
                not isinstance(n, str) or NUMBER_RE.fullmatch(n) is None for n in numbers):
            raise ValueError("allowed_new_numbers: 숫자 문자열 목록이 필요합니다")
    if "forbidden_patterns" in data:
        patterns = data["forbidden_patterns"]
        if not isinstance(patterns, list) or any(not isinstance(p, str) or not p for p in patterns):
            raise ValueError("forbidden_patterns: 비어 있지 않은 정규식 문자열 목록이 필요합니다")
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"forbidden_patterns: 잘못된 정규식: {exc}") from exc
    return data


def relative_path(value: str, base: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def readable(path: Path) -> None:
    with path.open("rb") as stream:
        stream.read(1)


def guard_errors(original: Path, output: Path) -> list[str]:
    """mcp_server.checks.page_guard_report와 같은 공개 함수·비교 정책."""
    ref = asdict(page_guard.collect_metrics(original))
    out = asdict(page_guard.collect_metrics(output))
    errors = [f"{key} 불일치" for key in ref if ref[key] != out[key]]
    ref_budget = page_guard.collect_text_budget_profile(original)
    out_budget = page_guard.collect_text_budget_profile(output)
    errors += page_guard.compare_text_budget_profile(
        date_budget_profile(ref_budget, out_budget), out_budget, strict_paragraphs=False)
    return errors


def checked_errors(function, *args) -> list[str]:
    try:
        return function(*args)
    except OSError:
        raise
    except (Exception, SystemExit) as exc:
        return [f"{type(exc).__name__}: {exc}"]


def compact(text: str) -> str:
    return "".join(text.split())


def number_checks(text: str, original: str, allowed: list[str]) -> tuple[str, bool, str]:
    """표를 포함한 글의 새 숫자는 허용 목록 또는 대괄호 안에서만 허용한다."""
    known = set(NUMBER_RE.findall(original)) | set(allowed)
    unbracketed = BRACKETS_RE.sub(lambda match: " " * len(match[0]), text)
    invented, evidence = [], []
    for match in NUMBER_RE.finditer(unbracketed):
        if match[0] not in known and match[0] not in invented:
            invented.append(match[0])
            if len(evidence) < MAX_EVIDENCE:
                evidence.append(text[max(0, match.start() - CONTEXT_CHARS):match.end() + CONTEXT_CHARS])
    return "new_numbers", not invented, f"지어낸 숫자: {invented}; 근거: {evidence}"


def pattern_checks(text: str, original: str, patterns: list[str]) -> list[tuple[str, bool, str]]:
    """공백을 보존한 정규식 검사와 원본보다 늘어난 단위 겹침 검사."""
    before = Counter(match[0] for match in DOUBLED_UNIT_RE.finditer(original))
    after = Counter(match[0] for match in DOUBLED_UNIT_RE.finditer(text))
    added = list((after - before).elements())
    results = [("doubled_units", not added, f"겹친 단위: {added[:MAX_EVIDENCE]}")]
    if patterns:
        found = []
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                found.append((pattern, match[0][:CONTEXT_CHARS * 2]))
        results.append(("forbidden_patterns", not found, f"찾은 패턴: {found[:MAX_EVIDENCE]}"))
    return results


def text_checks(output: Path, expected: dict, original: Path | None = None) -> list[tuple[str, bool, str]]:
    try:
        raw = extract_plain(output, include_tables=True)
        original_text = extract_plain(original, include_tables=True) if original else ""
    except OSError:
        raise
    except (Exception, SystemExit) as exc:
        return [("required", False, f"글 추출 실패: {exc}"),
                ("forbidden", False, "글 추출 실패로 확인 불가")]
    text = compact(raw)
    missing = [w for w in expected["required"] if compact(w) not in text]
    found = [w for w in expected["forbidden"] if compact(w) in text]
    results = [("required", not missing, f"못 찾은 낱말: {missing}"),
               ("forbidden", not found, f"찾은 낱말: {found}")]
    results += pattern_checks(raw, original_text, expected.get("forbidden_patterns", []))
    if original is not None and "allowed_new_numbers" in expected:
        results.append(number_checks(raw, original_text, expected["allowed_new_numbers"]))
    return results


def log_checks(path: Path, expected: dict) -> list[tuple[str, bool, str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [("log", False, "로그 파일 없음")]
    if not text.strip():
        return [("log", False, "로그 파일 비어 있음")]
    called = sorted(set(re.findall(r"^\[tool\]\s+(\S+)", text, re.MULTILINE)))
    forbidden = [w for w in expected["forbidden_tools"] if w in called]
    missing = [w for w in expected.get("required_tools", []) if w not in called]
    evidence = f"불린 도구: {called}"
    return [("forbidden_tools", not forbidden, f"{evidence}; 금지 호출: {forbidden}"),
            ("required_tools", not missing, f"{evidence}; 누락: {missing}")]


def report(results: list[tuple[str, bool, str]]) -> int:
    for name, passed, evidence in results:
        print(f"{'PASS' if passed else 'FAIL'} {name} {' '.join(evidence.splitlines())}")
    passed = sum(ok for _, ok, _ in results)
    success = passed == len(results)
    print(f"RESULT {'PASS' if success else 'FAIL'} ({passed}/{len(results)})")
    return 0 if success else 1


def run(opts) -> int:
    expected = load_expectations(opts.expected)
    base = opts.expected.resolve().parent
    output = relative_path(opts.received, base)
    original_value = opts.original if opts.original is not None else expected.get("original")
    original = relative_path(original_value, base) if original_value else None
    readable(output)
    guard = expected.get("page_guard", original is not None)
    if guard and original is None:
        raise ValueError("page_guard에는 original 원본이 필요합니다")
    if guard:
        readable(original)
    errors = checked_errors(validate, str(output))
    results = [("validate", not errors, "; ".join(errors) if errors else "구조 오류 0건")]
    if guard:
        errors = checked_errors(guard_errors, original, output)
        results.append(("page_guard", not errors, "; ".join(errors) if errors else "구조·글자 예산 동일 범위"))
    compare = original if original is not None and (
        guard or "allowed_new_numbers" in expected or original.is_file()) else None
    results += text_checks(output, expected, compare)
    if opts.log is not None:
        results += log_checks(relative_path(opts.log, base), expected)
    return report(results)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("received", help="받은 HWPX 파일")
    parser.add_argument("expected", type=Path, help="기대값 JSON")
    parser.add_argument("--original", help="비교 원본(JSON original보다 우선)")
    parser.add_argument("--log", help="서버 기록 줄 파일")
    opts = parser.parse_args()
    try:
        return run(opts)
    except (OSError, ValueError) as exc:
        print(f"ERROR 읽기·사용법 오류: {' '.join(str(exc).splitlines())}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
