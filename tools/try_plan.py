"""AI 앱 없이 서버를 시험한다: MCP 요청으로 예시 계획(안)을 만들고 HWPX 파일로 내려받아 구조 검사(validate)까지 한다.

사용(저장소 폴더에서, 서버를 켜 둔 채 다른 창에서)
  python tools/try_plan.py <AI 앱에 붙일 주소>      예) python tools/try_plan.py http://127.0.0.1:8000/mcp/<비밀 값>
  열린 모드(HWPX_MCP_OPEN=1): python tools/try_plan.py http://127.0.0.1:8000/mcp
  결과: 현재 폴더에 '한빛중 과학 탐구 발표대회 운영 계획(안).hwpx'를 쓰고 'validate PASS'를 보이면 종료 코드 0.
표준 라이브러리 + lxml(검사)만 쓴다. 검증: docs/fresh_clone_check.md
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import validate as validate_mod  # noqa: E402

TIMEOUT = 60
EXAMPLE = {
    "title": "한빛중 과학 탐구 발표대회 운영 계획(안)",
    "org": "과학교육부",
    "blocks": [
        {"type": "chapter", "text": "목적"},
        {"type": "item", "level": 1, "text": "학생의 과학적 사고력과 문제 해결력 신장"},
        {"type": "chapter", "text": "세부 추진 계획"},
        {"type": "section", "text": "운영 개요"},
        {"type": "item", "level": 1, "label": "일시", "text": "2027. 3. 25.(목) 14:00~16:30"},
        {"type": "item", "level": 1, "label": "장소", "text": "[장소]"},
        {"type": "section", "text": "추진 일정"},
        {"type": "table", "head": ["구분", "일정", "내용"], "rows": [
            ["사전 홍보", "3. 2.(화)~3. 12.(금)", "안내문 게시, 참가 신청 받기"],
            ["대회 운영", "3. 25.(목)", "발표 및 질의응답"]]},
        {"type": "chapter", "text": "소요 예산"},
        {"type": "table", "head": ["품목", "수량", "금액(원)"], "rows": [
            ["부상", "1", "100,000"], ["다과", "40", "320,000"], ["합계", "<", "420,000"]]},
        {"type": "chapter", "text": "기대 효과"},
        {"type": "item", "level": 1, "text": "탐구 과정을 스스로 설명하는 경험"},
    ],
}


def post(url: str, method: str, params: dict) -> dict:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                                          "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    path = urllib.parse.urlsplit(sys.argv[1]).path if len(sys.argv) > 1 else ""
    if len(sys.argv) != 2 or not (path.endswith("/mcp") or "/mcp/" in path):
        print("사용: python tools/try_plan.py <서버 주소>/mcp/<비밀 값> 또는 <서버 주소>/mcp")
        return 2
    url = sys.argv[1]
    try:
        info = post(url, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "try_plan", "version": "1"}})
        print("1. 연결:", info["result"]["serverInfo"]["name"])
        reply = post(url, "tools/call", {"name": "compose_hwpx", "arguments": EXAMPLE})
    except urllib.error.HTTPError as exc:
        print(f"서버가 거절했습니다(HTTP {exc.code}). 서버 모드에 맞는 연결 주소인지 보세요.")
        return 1
    except urllib.error.URLError as exc:
        print(f"서버에 닿지 않습니다({exc.reason}). 서버를 켰는지, 주소가 맞는지 보세요.")
        return 1
    result = reply["result"]
    text = result["content"][0]["text"]
    if result.get("isError"):
        print("2. 만들기 실패:", text)
        return 1
    made = json.loads(text)
    print("2. 만들었습니다. 채울 곳:", ", ".join(made.get("blanks", [])) or "없음")
    with urllib.request.urlopen(made["download_url"], timeout=TIMEOUT) as resp:
        data = resp.read()
    out = Path.cwd() / made["filename"]
    out.write_bytes(data)
    print(f"3. 내려받음: {out} ({len(data):,}바이트)")
    errors = validate_mod.validate(str(out))
    print("4. validate PASS" if not errors else f"4. validate FAIL: {errors[:3]}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
