"""비밀 값 하나로 서버를 막는다. 로그인·계정 없음.

무엇을 하나
  - 배포한 사람이 환경 변수 HWPX_MCP_SECRET에 비밀 값을 넣는다(영문·숫자·-·_ 로 32자 이상).
  - AI 앱에는 주소 https://<내 서버>/mcp/<비밀 값> 을 붙인다. 이 경로만 도구를 부를 수 있다.
    비밀 경로를 고른 이유: Claude·Gemini 같은 채팅 앱의 '커스텀 커넥터'는 주소 칸 하나만 받는 경우가 많아
    Authorization 머리글(Bearer)을 넣을 수 없다. 주소 안의 값은 어느 앱에나 붙는다.
  - 값이 없거나 짧으면 secret()이 None이고, 서버는 모든 요청을 503으로 거부한다(serve.py는 아예 뜨지 않는다).
  - 내려받기 링크의 암호화·서명 키도 이 값에서 용도별로 나눠 만든다(download_link.py). 값을 바꾸면 옛 링크는 모두 무효.

검증: tests/test_security.py
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re

ENV_NAME = "HWPX_MCP_SECRET"
MIN_CHARS = 32
SECRET_RE = re.compile(r"^[A-Za-z0-9_-]+$")   # 주소에 그대로 넣을 수 있는 글자만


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
