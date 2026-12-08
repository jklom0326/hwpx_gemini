"""열쇠 주소(기본)와 열린 주소(선택) 설정. 로그인·계정 없음.

무엇을 하나
  - 배포한 사람이 환경 변수 HWPX_MCP_SECRET에 비밀 값을 넣는다(영문·숫자·-·_ 로 32자 이상).
  - 기본은 AI 앱에 https://<내 서버>/mcp/<비밀 값> 을 붙인다. 이 경로만 도구를 부를 수 있다.
    비밀 경로를 고른 이유: Claude·Gemini 같은 채팅 앱의 '커스텀 커넥터'는 주소 칸 하나만 받는 경우가 많아
    Authorization 머리글(Bearer)을 넣을 수 없다. 주소 안의 값은 어느 앱에나 붙는다.
  - HWPX_MCP_OPEN=1이면 /mcp만 열리고 옛 열쇠 주소는 막힌다. 주소만 알면 누구나 서버를 쓸 수 있다.
  - 비밀 값이 없거나 짧으면 secret()이 None이고, 서버는 알려진 경로를 503으로 거부한다(run_local.py는 아예 뜨지 않는다).
  - 두 모드 모두 비밀 값은 필수다. 받기·올리기 링크의 암호화·서명 키를 이 값에서 용도별로 나눠 만든다.
    열린 모드에서는 링크 키 전용이며, 값을 바꾸면 옛 링크는 모두 무효다(download_link.py).

검증: py -3 tests/test_security.py; py -3 tests/test_open_address.py
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re

ENV_NAME = "HWPX_MCP_SECRET"
OPEN_ENV = "HWPX_MCP_OPEN"
MIN_CHARS = 32
SECRET_RE = re.compile(r"^[A-Za-z0-9_-]+$")   # 주소에 그대로 넣을 수 있는 글자만


def open_address() -> bool | None:
    """열린 주소 모드인가. 없거나 빈 값·0이면 False, 1이면 True, 그 밖은 잘못된 설정(None)."""
    value = os.environ.get(OPEN_ENV, "").strip()
    if value in ("", "0"):
        return False
    if value == "1":
        return True
    return None


def open_problem() -> str | None:
    """열린 주소 설정이 잘못된 이유(사람이 읽는 말). 올바르면 None."""
    if open_address() is None:
        return f"{OPEN_ENV}에는 1 또는 0을 넣어 주세요."
    return None


def secret() -> str | None:
    """설정된 비밀 값. 없거나 짧거나 쓸 수 없는 글자가 있으면 None(서버는 모든 요청을 거부한다)."""
    value = os.environ.get(ENV_NAME, "").strip()
    if len(value) < MIN_CHARS or not SECRET_RE.match(value):
        return None
    return value


def problem() -> str | None:
    """비밀 값이 왜 쓸 수 없는지(사람이 읽는 말). 쓸 수 있으면 None."""
    value = os.environ.get(ENV_NAME, "").strip()
    if not value:
        return f"환경 변수 {ENV_NAME}가 없습니다."
    if len(value) < MIN_CHARS:
        return f"{ENV_NAME}가 너무 짧습니다({len(value)}자, {MIN_CHARS}자 이상)."
    if not SECRET_RE.match(value):
        return f"{ENV_NAME}에는 영문·숫자·-·_ 만 쓸 수 있습니다."
    return None


def matches(given: str | None) -> bool:
    """주소에서 받은 값이 비밀 값과 같은가. 길이도 새지 않게 해시끼리 견준다."""
    want = secret()
    if want is None or not isinstance(given, str) or not given:
        return False
    return hmac.compare_digest(hashlib.sha256(given.encode("utf-8")).digest(),
                               hashlib.sha256(want.encode("utf-8")).digest())


def derived_key(purpose: str) -> bytes | None:
    """비밀 값에서 용도별 키를 만든다(용도가 다르면 다른 키). 비밀 값이 없으면 None."""
    value = secret()
    if value is None:
        return None
    return hmac.new(value.encode("utf-8"), f"hwpx-mcp:{purpose}".encode("ascii"), hashlib.sha256).digest()
