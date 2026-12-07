"""받은 HWPX 파일을 다루는 MCP 도구 4개와, 내려받기 링크로 문서를 다시 만드는 일.

도구(원작 hwpxskill 스크립트를 그대로 부른다)
  read_hwpx   글 뽑기(text_extract: plain·markdown) 또는 구조 보기(analyze_template: structure)
  slots_hwpx  고칠 자리 목록(hwpx_slots: p:<문단>, cell:<표>:<줄>:<칸>, 자리마다 글자 예산)
  edit_hwpx   양식 그대로 고치기(edit_hwpx 슬롯·치환 → fix_namespaces → finalize 줄 배치 캐시 제거)
              → validate·줄 배치 경고·page_guard(원본과 문단·표·글자 예산 비교)
  check_hwpx  검사(validate·줄 배치, 기준 파일이 있으면 page_guard, content_guard 금지·필수 낱말·자리표시,
              골라 쓰는 문서 문체 검사 gonmun_lint)
파일 넣는 길은 inputs.py(base64·이 서버 링크·로컬 폴더 경로). 저장은 하지 않는다.

링크 속 '만드는 법'(claims)
  {"p": 계획(안) 입력} 또는 {"f": 로컬 폴더 기준 경로, "h": sha256} 에 고치기 목록 "e": [{"s": 슬롯, "r": 치환, "o": 예산 초과 허용}]
  링크를 열면(render_download) 처음부터 다시 만들고 고치기를 차례로 다시 한다. base64로 받은 파일은
  서버에 남지 않아 다시 만들 수 없으므로 그 고친 결과는 링크 없이 hwpx_base64로만 준다.

검증: tests/test_file_tools.py
"""

from __future__ import annotations

import base64
import hashlib
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any, NamedTuple

from lxml import etree

from mcp_server import download_link, inputs, tools
from mcp_server.tools import ToolError, Workdir, _call_script

import analyze_template  # noqa: E402  (tools가 scripts/를 sys.path에 넣는다)
import content_guard  # noqa: E402
import edit_hwpx  # noqa: E402
import finalize_hwpx  # noqa: E402
import fix_namespaces  # noqa: E402
import gonmun_lint  # noqa: E402  원작의 문서 문체 검사. check_hwpx의 골라 쓰는 항목으로만 부른다.
import hwpx_slots  # noqa: E402
import page_guard  # noqa: E402
import text_extract  # noqa: E402
import validate as validate_mod  # noqa: E402

MAX_SLOT_VALUES = 500
MAX_TEXT_VALUE_CHARS = 5000
MAX_TOTAL_INPUT_CHARS = 200_000       # 한 번 고치기의 slot_values + replacements 키·값 글자 합
MAX_REPLACEMENT_GROWTH = 200_000      # 치환으로 늘어날 글자 수 추정 상한
MAX_EDIT_CHAIN = 20                   # 링크 하나에 담는 고치기 횟수
MAX_TEXT_OUT_CHARS = 300_000          # read_hwpx가 돌려줄 글 상한
MAX_SLOTS_OUT = 3000
MAX_CHECK_TEXT_CHARS = 200_000        # 낱말·문체 검사에 넣는 글 상한
MAX_CHECK_LINE_CHARS = 2000
MAX_FINDINGS = 100
MAX_WORDS = 50                        # forbid·require 낱말 수
MAX_WORD_CHARS = 200
HANGUL_RUN_LIMIT = 24                 # 원작 edit_hwpx 기본값: 띄어쓰기 없이 붙은 한글 글자 수 상한
SLOT_KEY_RE = re.compile(r"^(p:\d{1,6}|cell:\d{1,4}:\d{1,4}:\d{1,4}(:0)?)$")
FORMATS = ("plain", "markdown", "structure")


class Source(NamedTuple):
    path: Path
    claims: dict[str, Any] | None     # 이 파일을 다시 만드는 법(base64로 받은 파일은 None)
    filename: str


# ---------------------------------------------------------------- 입력

def _text(value: Any, label: str, limit: int = MAX_TEXT_VALUE_CHARS) -> str:
    if not isinstance(value, str):
        raise ToolError(f"{label}: 문자열이어야 합니다.")
    if len(value) > limit:
        raise ToolError(f"{label}: 너무 깁니다({len(value)} > {limit}).")
    return value


def _str_map(values: Any, label: str) -> dict[str, str]:
    if values is None:
        return {}
    if not isinstance(values, dict):
        raise ToolError(f"{label}: 객체(JSON object)여야 합니다.")
    if len(values) > MAX_SLOT_VALUES:
        raise ToolError(f"{label}: 항목이 너무 많습니다({len(values)} > {MAX_SLOT_VALUES}).")
    return {_text(k, f"{label} 키", 200): _text(v, f"{label}[{k}]") for k, v in values.items()}


def _words(values: Any, label: str) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list) or len(values) > MAX_WORDS:
        raise ToolError(f"{label}: 낱말 {MAX_WORDS}개 이하의 목록이어야 합니다.")
    words = [_text(v, label, MAX_WORD_CHARS) for v in values]
    if any(not w.strip() for w in words):
        raise ToolError(f"{label}: 빈 낱말은 넣을 수 없습니다.")
    return words


def edit_request(raw: dict[str, Any]) -> dict[str, Any]:
    """고치기 한 번의 입력(도구 입력 또는 링크 속 {"s","r","o"}) → {"s","r","o"}로 검사·정리."""
    slots = _str_map(raw.get("s"), "slot_values")
    repl = _str_map(raw.get("r"), "replacements")
    for key in slots:
        if not SLOT_KEY_RE.match(key):
            raise ToolError(f"슬롯 키 형식 오류: {key[:40]!r} (예: p:12, cell:0:2:1)")
    if not slots and not repl:
        raise ToolError("slot_values 또는 replacements 중 하나는 비어 있지 않아야 합니다.")
    total = sum(len(k) + len(v) for k, v in slots.items()) + sum(len(k) + len(v) for k, v in repl.items())
    if total > MAX_TOTAL_INPUT_CHARS:
        raise ToolError(f"넣을 글 전체가 너무 깁니다({total} > {MAX_TOTAL_INPUT_CHARS}자).")
    return {"s": slots, "r": repl, "o": bool(raw.get("o", False))}


def load_source(wd: Workdir, args: dict[str, Any], prefix: str) -> Source:
    """<prefix>_base64 · _link · _path 중 하나로 받은 파일을 임시 폴더에 두고 안전 검사한다."""
    ways = inputs.given_ways(args, prefix)
    if len(ways) != 1:
        raise ToolError(f"{prefix}_base64 · {prefix}_link · {prefix}_path 중 하나만 넣으세요.")
    field = f"{prefix}_{ways[0]}"
    value = args[field]
    target = wd.path / f"{prefix}.hwpx"
    try:
        if ways[0] == "base64":
            target.write_bytes(inputs.decode_base64(value, field))
            claims, name = None, "문서.hwpx"
        elif ways[0] == "path":
            _, rel = inputs.resolve_local(value, field)
            data = inputs.read_local(rel, None, field)
            target.write_bytes(data)
            claims, name = {"f": rel, "h": hashlib.sha256(data).hexdigest()}, Path(rel).name
        else:
            claims = inputs.read_link(value, field)
            claims.pop("exp", None)
            name = materialize(claims, target)
        inputs.check_zip_safety(target)
    except inputs.InputError as exc:
        raise ToolError(str(exc))
    return Source(target, claims, name)


# ---------------------------------------------------------------- 고치기·다시 만들기

def _check_replacement_growth(source: Path, replacements: dict[str, str]) -> None:
    """치환이 문서를 불리지 못하게 한다(원작 replace_text는 같은 치환을 두 번 적용한다)."""
    if not replacements:
        return
    doc_text = "".join(_call_script(text_extract.extract_plain, source, include_tables=True).split("\n"))
    growth = 0
    for old, new in replacements.items():
        if len("".join(old.split())) < 2:
            raise ToolError(f"치환할 옛 글은 공백 아닌 글자 2개 이상이어야 합니다: {old[:20]!r}")
        if old in new:
            raise ToolError(f"새 글 안에 옛 글이 들어 있으면 치환할 수 없습니다: {old[:20]!r}")
        growth += doc_text.count(old) * max(len(new) - len(old), 0) * 2
    if growth > MAX_REPLACEMENT_GROWTH:
        raise ToolError(f"치환 결과가 너무 커집니다(약 {growth}자 늘어남 > {MAX_REPLACEMENT_GROWTH}).")


def apply_edit(source: Path, output: Path, edit: dict[str, Any]) -> tuple[dict[str, int], list[str]]:
    """원작 순서: edit_hwpx(슬롯·치환) → fix_namespaces → finalize(줄 배치 캐시 제거). (고친 수, 예산 초과 목록)."""
    try:
        paragraphs, cells = edit_hwpx._targets_from_slots(edit["s"])
    except SystemExit as exc:
        raise ToolError(str(exc.code))
    except (ValueError, IndexError) as exc:
        raise ToolError(f"슬롯 키 형식 오류: {exc}")
    _check_replacement_growth(source, edit["r"])
    over = _call_script(edit_hwpx.preflight_text_budget, source, edit["r"], cells, paragraphs, HANGUL_RUN_LIMIT)
    if over and not edit["o"]:
        raise ToolError("글자 예산(칸 크기)을 넘는 글이 있어 고치지 않았습니다. 글을 줄이거나 allow_over_budget을 "
                        "true로 하세요(쪽이 밀릴 수 있음): " + "; ".join(over[:5])[:600])
    packed = output.with_name(output.stem + "-packed.hwpx")
    text_n, cell_n, para_n = _call_script(edit_hwpx._pack_from_original, source, packed, edit["r"], cells, paragraphs)
    _call_script(fix_namespaces.fix_hwpx_namespaces, packed)
    removed = _call_script(finalize_hwpx.strip_linesegarray, packed, output)
    info = {"text_replacements": text_n, "cells_updated": cell_n, "paragraphs_updated": para_n,
            "linesegarray_removed": removed}
    return info, over


def edited_name(name: str) -> str:
    stem = name[:-5] if name.lower().endswith(".hwpx") else name
    return f"{stem}.hwpx" if stem.endswith("(고침)") else f"{stem} (고침).hwpx"


def materialize(claims: dict[str, Any], out: Path) -> str:
    """링크 속 만드는 법 → out에 HWPX를 다시 만든다. 파일 이름을 돌려준다. 잘못된 내용은 ToolError."""
    edits = claims.get("e", [])
    if not isinstance(edits, list) or len(edits) > MAX_EDIT_CHAIN or not all(isinstance(e, dict) for e in edits):
        raise ToolError("링크 내용이 올바르지 않습니다.")
    with Workdir() as wd:
        if isinstance(claims.get("p"), dict) and claims["p"].get("kind") == "compose":
            params, _ = tools.compose_params(claims["p"])
            current, _ = tools.compose_document(wd, params)
            name = tools.download_filename(params)
        elif isinstance(claims.get("f"), str) and isinstance(claims.get("h"), str):
            try:
                data = inputs.read_local(claims["f"], claims["h"], "링크")
                current = wd.path / "local.hwpx"
                current.write_bytes(data)
                inputs.check_zip_safety(current)
            except inputs.InputError as exc:
                raise ToolError(str(exc))
            name = Path(claims["f"]).name
        else:
            raise ToolError("링크 내용이 올바르지 않습니다.")
        for i, raw in enumerate(edits):
            nxt = wd.path / f"edit{i}.hwpx"
            apply_edit(current, nxt, edit_request(raw))
            current = nxt
        shutil.copyfile(current, out)
    return edited_name(name) if edits else name


def render_download(claims: dict[str, Any]) -> tuple[str, bytes]:
    """내려받기 링크 → (파일 이름, HWPX 바이트). 입력은 처음처럼 다시 검사한다."""
    claims = {k: v for k, v in claims.items() if k != "exp"}
    with Workdir() as wd:
        out = wd.path / "download.hwpx"
        name = materialize(claims, out)
        return name, out.read_bytes()


# ---------------------------------------------------------------- 검사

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


def check_text(path: Path) -> str:
    """검사용 글(표 안 글 포함). 긴 글·긴 줄은 잘라 검사 시간을 묶는다."""
    text = _call_script(text_extract.extract_plain, path, include_tables=True)[:MAX_CHECK_TEXT_CHARS]
    return "\n".join(line[:MAX_CHECK_LINE_CHARS] for line in text.splitlines())


def content_report(args: dict[str, Any], text: str, ref_text: str | None) -> dict[str, Any] | None:
    forbid = _words(args.get("forbid"), "forbid")
    require = _words(args.get("require"), "require")
    placeholders = bool(args.get("check_placeholders", True))
    ratio_max = args.get("max_unchanged_ratio")
    if ratio_max is not None and (isinstance(ratio_max, bool) or not isinstance(ratio_max, (int, float))
                                  or not 0 <= ratio_max <= 1):
        raise ToolError("max_unchanged_ratio: 0~1 사이 숫자여야 합니다.")
    if ratio_max is not None and ref_text is None:
        raise ToolError("max_unchanged_ratio는 기준 파일(reference_*)과 함께 써야 합니다.")
    if not (forbid or require or placeholders or ratio_max is not None):
        return None
    findings = _call_script(content_guard.scan_text, text, forbid=forbid, forbid_regex=[], require=require,
                            require_regex=[],
                            placeholder_regex=content_guard.DEFAULT_PLACEHOLDER_PATTERNS if placeholders else [])
    report: dict[str, Any] = {"findings": [f.__dict__ for f in findings[:MAX_FINDINGS]],
                              "finding_count": len(findings)}
    failed = bool(findings)
    if ratio_max is not None:
        ratio, same, total = content_guard.unchanged_line_ratio(ref_text or "", text)
        report["unchanged_ratio"] = {"ratio": round(ratio, 4), "unchanged_lines": same, "lines": total,
                                     "max": ratio_max}
        failed = failed or ratio > ratio_max
    report["status"] = "FAIL" if failed else "PASS"
    return report


def _encode(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


# ---------------------------------------------------------------- 도구

def tool_read_hwpx(args: dict[str, Any], ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    fmt = args.get("format", "plain")
    if fmt not in FORMATS:
        raise ToolError(f"format은 {', '.join(FORMATS)} 중 하나여야 합니다.")
    with Workdir() as wd:
        src = load_source(wd, args, "hwpx")
        if fmt == "markdown":
            text = _call_script(text_extract.extract_markdown, src.path)
        elif fmt == "plain":
            text = _call_script(text_extract.extract_plain, src.path, include_tables=bool(args.get("include_tables", True)))
        else:
            text = _call_script(_structure, src.path)
    result: dict[str, Any] = {"format": fmt, "filename": src.filename, "text": text[:MAX_TEXT_OUT_CHARS]}
    if len(text) > MAX_TEXT_OUT_CHARS:
        result["truncated"] = f"글이 길어 앞 {MAX_TEXT_OUT_CHARS:,}자만 줍니다(전체 {len(text):,}자)."
    return result


def _structure(path: Path) -> str:
    """원작 analyze_template의 출력(글꼴·테두리·글자/문단 모양·쪽·본문 구조)."""
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        header = etree.fromstring(zf.read("Contents/header.xml")) if "Contents/header.xml" in names else None
        section = etree.fromstring(zf.read("Contents/section0.xml"))
    lines: list[str] = []
    if header is not None:
        analyze_template.FONT_MAP.clear()
        for fn in (analyze_template.analyze_fonts, analyze_template.analyze_borderfills,
                   analyze_template.analyze_charprops, analyze_template.analyze_paraprops):
            lines.extend(fn(header))
    lines.append(analyze_template.analyze_section(section))
    return "\n".join(lines)


def tool_slots_hwpx(args: dict[str, Any], ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    with Workdir() as wd:
        src = load_source(wd, args, "hwpx")
        profile = _call_script(hwpx_slots.collect_slots, src.path, 80,
                               include_empty_cells=bool(args.get("include_empty_cells", True)))
    slots = profile["slots"]
    result: dict[str, Any] = {
        "usage": "edit_hwpx의 slot_values에 {\"p:12\": \"본문\", \"cell:0:2:1\": \"값\"} 모양으로 넣는다. "
                 "max_chars(띄어쓰기 뺀 글자 수)를 넘으면 거부된다.",
        "filename": src.filename,
        "slots": slots[:MAX_SLOTS_OUT],
        "blocked_slots": profile["blocked_slots"][:MAX_SLOTS_OUT],
        "warnings": profile["warnings"],
    }
    if len(slots) > MAX_SLOTS_OUT:
        result["truncated"] = f"자리가 많아 앞 {MAX_SLOTS_OUT}개만 줍니다(전체 {len(slots)}개)."
    return result


def tool_edit_hwpx(args: dict[str, Any], ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    edit = edit_request({"s": args.get("slot_values"), "r": args.get("replacements"),
                         "o": args.get("allow_over_budget", False)})
    base = (ctx or {}).get("base_url")
    with Workdir() as wd:
        src = load_source(wd, args, "hwpx")
        out = wd.path / "result.hwpx"
        info, over = apply_edit(src.path, out, edit)
        result: dict[str, Any] = {"edit": info, "validate": validate_report(out),
                                  "page_guard": page_guard_report(src.path, out), "filename": edited_name(src.filename)}
        notes = [f"예산 초과(허용함): {x}" for x in over[:10]]
        token = None
        if src.claims is not None and base:
            chain = list(src.claims.get("e", [])) + [edit]
            if len(chain) <= MAX_EDIT_CHAIN:
                token = download_link.make_token({**src.claims, "e": chain})
        want_b64 = bool(args.get("return_base64", False))
        if token:
            result["download_url"] = f"{base}/download?d={token}"
        else:
            want_b64 = True
            notes.append("base64로 받은 파일(또는 링크에 담기에 너무 긴 고치기)은 서버에 남지 않아 링크로 다시 만들 수 "
                         "없습니다. 결과를 hwpx_base64로 줍니다." if src.claims is None else
                         f"고치기가 너무 많거나 길어 링크에 담지 못했습니다(한 링크에 {MAX_EDIT_CHAIN}번까지). "
                         "결과를 hwpx_base64로 줍니다.")
        if want_b64:
            result["hwpx_base64"] = _encode(out)
        if notes:
            result["notes"] = notes
        return result


def tool_check_hwpx(args: dict[str, Any], ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    with Workdir() as wd:
        src = load_source(wd, args, "hwpx")
        ref = load_source(wd, args, "reference") if inputs.given_ways(args, "reference") else None
        result: dict[str, Any] = {"filename": src.filename, "validate": validate_report(src.path)}
        text = check_text(src.path)
        if ref is not None:
            result["page_guard"] = page_guard_report(ref.path, src.path)
        content = content_report(args, text, check_text(ref.path) if ref is not None else None)
        if content is not None:
            result["content_guard"] = content
        if bool(args.get("gonmun_lint", False)):
            lint = _call_script(gonmun_lint.lint_text, text)
            result["gonmun_lint"] = {"summary": lint["summary"], "findings": lint["findings"][:MAX_FINDINGS]}
        return result


TOOL_FUNCS = {
    **tools.TOOL_FUNCS,
    "read_hwpx": tool_read_hwpx,
    "slots_hwpx": tool_slots_hwpx,
    "edit_hwpx": tool_edit_hwpx,
    "check_hwpx": tool_check_hwpx,
}
