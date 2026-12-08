"""AI 앱 없이 '받은 한글 파일 고치기'를 시험한다: 내 HWPX 파일을 base64로 edit_hwpx에 보내 글 하나를 바꾸고,
돌려받은 파일을 저장해 구조 검사(validate)까지 한다.

사용(저장소 폴더에서, 서버를 켜 둔 채 다른 창에서)
  python tools/try_edit.py <AI 앱에 붙일 주소> <HWPX 파일> [옛 글] [새 글]
  예) python tools/try_edit.py http://127.0.0.1:8000/mcp/<비밀 값> "한빛중 과학 탐구 발표대회 운영 계획(안).hwpx"
  열린 모드(HWPX_MCP_OPEN=1) 주소: http://127.0.0.1:8000/mcp
  옛 글·새 글을 빼면 '[장소]'를 '시청각실'로 바꾼다(try_plan.py가 만든 파일에 있는 빈칸).
  결과: 같은 폴더에 '<이름> (고침).hwpx'를 쓰고 validate·page_guard가 PASS면 종료 코드 0.
표준 라이브러리 + lxml(검사)만 쓴다. 검증: docs/fresh_clone_check.md
"""

from __future__ import annotations

import base64
import json
import sys
import urllib.error
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))

import validate as validate_mod  # noqa: E402
from try_plan import post  # noqa: E402

DEFAULT_OLD = "[장소]"
DEFAULT_NEW = "시청각실"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    path = urllib.parse.urlsplit(sys.argv[1]).path if len(sys.argv) > 1 else ""
    if len(sys.argv) not in (3, 5) or not (path.endswith("/mcp") or "/mcp/" in path):
        print("사용: python tools/try_edit.py <AI 앱에 붙일 주소> <HWPX 파일> [옛 글] [새 글]")
        print("주소: <서버 주소>/mcp/<비밀 값> 또는 <서버 주소>/mcp")
        return 2
    url, src = sys.argv[1], Path(sys.argv[2])
    old, new = (sys.argv[3], sys.argv[4]) if len(sys.argv) == 5 else (DEFAULT_OLD, DEFAULT_NEW)
    if not src.is_file():
        print(f"파일이 없습니다: {src}")
        return 2
    args = {"hwpx_base64": base64.b64encode(src.read_bytes()).decode("ascii"), "replacements": {old: new}}
    try:
        reply = post(url, "tools/call", {"name": "edit_hwpx", "arguments": args})
    except urllib.error.HTTPError as exc:
        print(f"서버가 거절했습니다(HTTP {exc.code}). 서버 모드에 맞는 연결 주소인지 보세요.")
        return 1
    except urllib.error.URLError as exc:
        print(f"서버에 닿지 않습니다({exc.reason}). 서버를 켰는지, 주소가 맞는지 보세요.")
        return 1
    result = reply["result"]
    text = result["content"][0]["text"]
    if result.get("isError"):
        print("1. 고치기 실패:", text)
        return 1
    edited = json.loads(text)
    print(f"1. 고쳤습니다: '{old}' → '{new}' {edited['edit']['text_replacements']}곳")
    out = src.with_name(f"{src.stem} (고침).hwpx")
    out.write_bytes(base64.b64decode(edited["hwpx_base64"]))
    print(f"2. 저장: {out}")
    print(f"3. 서버 검사: validate {edited['validate']['status']}, page_guard {edited['page_guard']['status']}")
    errors = validate_mod.validate(str(out))
    print("4. validate PASS" if not errors else f"4. validate FAIL: {errors[:3]}")
    ok = not errors and edited["page_guard"]["status"] == "PASS" and edited["edit"]["text_replacements"] > 0
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
