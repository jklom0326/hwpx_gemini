"""합격 검사기의 실제 서버 생성 파일·CLI 종료 코드 시험.

검증: py -3 tests/test_acceptance_check.py → 종료 0.
임시 문서·서버 작업 폴더는 프로젝트 안에 만들고 끝나면 지운다.
"""

from helpers import ROOT, check, compose, finish, start_server

import base64  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402
import zipfile  # noqa: E402


def cli(base, expected, code, label, *args, received="received.hwpx", evidence=None):
    path = base / "expected.json"
    path.write_text(json.dumps(expected, ensure_ascii=False), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "tools/acceptance_check.py"), received, str(path), *args],
        capture_output=True, text=True, encoding="utf-8",
        env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1"),
    )
    check(label, result.returncode == code and (evidence is None or evidence in result.stdout),
          f"exit={result.returncode}\n{result.stdout}{result.stderr}")
    if code != 2:
        lines = result.stdout.splitlines()
        check(label + ": output protocol", bool(lines) and all(
            line.startswith(("PASS ", "FAIL ")) for line in lines[:-1])
              and lines[-1].startswith("RESULT PASS" if code == 0 else "RESULT FAIL"), result.stdout)


def changed_table(source, target, text):
    """실제 표의 장소 글만 바꾼다. 구조와 나머지 원문은 유지한다."""
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(target, "w") as output:
        for info in original.infolist():
            data = original.read(info)
            if info.filename == "Contents/section0.xml":
                data = data.replace("과학실".encode("utf-8"), text.encode("utf-8"))
            output.writestr(info, data)


with tempfile.TemporaryDirectory(prefix=".tmp-acceptance-", dir=ROOT) as folder:
    base = Path(folder)
    # Workdir가 쓰는 tempfile 기본 위치도 시험 폴더로 한정한다.
    with patch.object(tempfile, "tempdir", folder):
        port = start_server()
        error, result = compose(port, {
            "title": "과 학 탐 구 운영 계획(안)", "return_base64": True,
            "blocks": [{"type": "chapter", "text": "목 적"},
                       {"type": "text", "text": "탐구 활동을 운영한다."},
                       {"type": "table", "head": ["과 정 명", "장소"],
                        "rows": [["실 험 반", "과학실"]]}],
        })
    check("server composes acceptance fixture", not error, str(result)[:300] if error else "")
    if error:
        finish()
    received = base / "received.hwpx"
    received.write_bytes(base64.b64decode(result["hwpx_base64"]))
    expected = {"required": ["과학탐구", "과정명", "실험반"], "forbidden": ["없는표현"],
                "forbidden_tools": ["blocked_tool"]}
    cli(base, expected, 0, "required words and table text pass with whitespace removed")
    cli(base, {**expected, "required": ["찾을수없는낱말"]}, 1, "missing required word fails",
        evidence="찾을수없는낱말")
    cli(base, {**expected, "forbidden": ["탐 구\u3000활 동"]}, 1, "forbidden normalized word fails",
        evidence="FAIL forbidden")
    log = base / "server.log"
    log.write_text("[tool] compose_hwpx\n[tool] blocked_tool\n", encoding="utf-8")
    cli(base, expected, 1, "forbidden tool fails", "--log", log.name, evidence="blocked_tool")
    log.write_text("[tool] compose_hwpx\n", encoding="utf-8")
    cli(base, {**expected, "required_tools": ["compose_hwpx"]}, 0, "required tool passes",
        "--log", log.name, evidence="불린 도구: ['compose_hwpx']")
    cli(base, {**expected, "required_tools": ["absent_tool"]}, 1, "missing required tool fails",
        "--log", log.name)
    cli(base, expected, 1, "missing log fails", "--log", "missing.log", evidence="로그 파일 없음")
    log.write_text("", encoding="utf-8")
    cli(base, expected, 1, "empty log fails", "--log", log.name)
    cli(base, {**expected, "original": received.name}, 0, "identical original passes default page guard",
        evidence="PASS page_guard")
    cli(base, {**expected, "original": "missing.hwpx"}, 0, "CLI original overrides JSON",
        "--original", received.name)
    cli(base, {**expected, "original": "missing.hwpx", "page_guard": False}, 0, "disabled page guard")
    broken = base / "broken.hwpx"
    broken.write_bytes(b"not a zip")
    cli(base, expected, 1, "broken ZIP fails validation", received=broken.name, evidence="FAIL validate")
    # 구조는 유효하지만 원본과 문단 수가 다른 파일도 판정한다.
    changed = base / "changed.hwpx"
    with zipfile.ZipFile(received) as source, zipfile.ZipFile(changed, "w") as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == "Contents/section0.xml":
                from lxml import etree
                root = etree.fromstring(data)
                root.append(etree.fromstring(
                    b'<hp:p xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"/>'))
                data = etree.tostring(root, encoding="utf-8")
            target.writestr(info, data)
    cli(base, {**expected, "original": received.name}, 1, "page guard catches structural drift",
        received=changed.name, evidence="FAIL page_guard")
    cli(base, expected, 2, "unreadable document is usage/read error", received="missing.hwpx")
    cli(base, {**expected, "required": "wrong type"}, 2, "invalid expectation schema is usage error")
    numeric = {**expected, "original": received.name, "page_guard": False, "allowed_new_numbers": ["5", "16"]}
    numbered = base / "numbered.hwpx"
    changed_table(received, numbered, "18:00")
    cli(base, numeric, 1, "invented time in table fails", received=numbered.name,
        evidence="FAIL new_numbers 지어낸 숫자: ['18', '00']")
    cli(base, {k: v for k, v in numeric.items() if k != "allowed_new_numbers"}, 0,
        "absent numeric key disables number check", received=numbered.name)
    cli(base, {**expected, "allowed_new_numbers": []}, 0, "no original disables number check", received=numbered.name)
    changed_table(received, numbered, "16")
    cli(base, numeric, 0, "explicitly allowed number passes", received=numbered.name, evidence="PASS new_numbers")
    changed_table(received, numbered, "[18:00]")
    cli(base, numeric, 0, "bracketed new time passes", received=numbered.name)
    changed_table(received, numbered, "[18:00] 18:00")
    cli(base, numeric, 1, "unbracketed occurrence still fails", received=numbered.name, evidence="FAIL new_numbers")
    changed_table(received, numbered, "25일일")
    cli(base, expected, 1, "new doubled unit fails without optional keys", received=numbered.name,
        evidence="FAIL doubled_units")
    cli(base, {**numeric, "original": numbered.name}, 0, "existing doubled unit passes", received=numbered.name)
    twice = base / "twice.hwpx"
    changed_table(received, twice, "25일일 25일일")
    cli(base, {**numeric, "original": numbered.name}, 1, "increased duplicate count fails", received=twice.name,
        evidence="FAIL doubled_units")
    cli(base, {**expected, "forbidden_patterns": [r"탐구\s+활동"]}, 1,
        "custom regex preserves whitespace", evidence="FAIL forbidden_patterns")
    cli(base, {**expected, "forbidden_patterns": [r"탐구활동"]}, 0, "regex does not compact whitespace")
    for value in ("16", [16], [True], [""], [" 16"], ["16일"], None):
        cli(base, {**expected, "allowed_new_numbers": value}, 2, f"invalid numeric schema: {value!r}")
    for value in ("pattern", [16], [""], ["["]):
        cli(base, {**expected, "forbidden_patterns": value}, 2, f"invalid regex schema: {value!r}")
    (base / "invalid.json").write_text("{", encoding="utf-8")
    result = subprocess.run([sys.executable, "-B", str(ROOT / "tools/acceptance_check.py"),
                             str(received), str(base / "invalid.json")], capture_output=True)
    check("invalid JSON returns 2", result.returncode == 2)

finish()
