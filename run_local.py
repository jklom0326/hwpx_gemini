"""내 컴퓨터에서 MCP 서버를 띄운다(표준 라이브러리 + lxml).

사용
  비밀 값 만들기:  python run_local.py --new-secret
  서버 띄우기:     (환경 변수 HWPX_MCP_SECRET에 비밀 값을 넣고) python run_local.py [--port 8000]
  비밀 값이 없거나 짧으면 뜨지 않고 끝난다(종료 코드 2). 기본으로 이 컴퓨터(127.0.0.1)에서만 받는다.

검증: tests/test_security.py(비밀 값 없이 시작 거부)
"""

from __future__ import annotations

import argparse
import secrets
import sys

if sys.version_info < (3, 11):      # 정규식 문법(소유 수량자)이 3.11부터 된다
    sys.exit(f"Python 3.11 이상이 필요합니다(지금 {sys.version.split()[0]}). python.org에서 새로 설치하세요.")

from http.server import ThreadingHTTPServer  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from mcp_server import auth  # noqa: E402
from mcp_server.protocol import McpHandler  # noqa: E402

DEFAULT_PORT = 8000


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="HWPX 계획(안) MCP 서버(로컬)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--host", default="127.0.0.1", help="받을 주소(기본: 이 컴퓨터만)")
    parser.add_argument("--new-secret", action="store_true", help="새 비밀 값을 하나 만들어 보여 주고 끝낸다")
    opts = parser.parse_args()
    if opts.new_secret:
        print(secrets.token_urlsafe(32))
        return 0
    why = auth.problem()
    if why:
        print(f"시작하지 않습니다: {why}", file=sys.stderr)
        print("README의 '비밀 값 만들기'를 따라 HWPX_MCP_SECRET을 넣은 뒤 다시 실행하세요.", file=sys.stderr)
        return 2
    server = ThreadingHTTPServer((opts.host, opts.port), McpHandler)
    shown = "127.0.0.1" if opts.host in ("0.0.0.0", "") else opts.host
    print(f"켜졌습니다. AI 앱에 붙일 주소: http://{shown}:{server.server_address[1]}/mcp/{auth.secret()}", flush=True)
    print("끄려면 Ctrl+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
