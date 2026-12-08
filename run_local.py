"""내 컴퓨터에서 MCP 서버를 띄운다(표준 라이브러리 + lxml).

사용
  비밀 값 만들기:  python run_local.py --new-secret
  서버 띄우기:     (환경 변수 HWPX_MCP_SECRET에 비밀 값을 넣고) python run_local.py [--port 8000] [--files-dir <폴더>]
  --files-dir를 주면 그 폴더 안 HWPX만 도구가 hwpx_path로 읽을 수 있다(읽기만, 폴더 밖·'..'·링크는 거절).
  기본 주소는 /mcp/<비밀 값>, HWPX_MCP_OPEN=1이면 /mcp만 쓴다(주소를 알면 누구나 쓸 수 있음).
  두 모드 모두 비밀 값이 없거나 짧으면, 또는 HWPX_MCP_OPEN 값이 틀리면 뜨지 않고 끝난다(종료 코드 2).
  열린 주소(HWPX_MCP_OPEN=1)와 로컬 파일 폴더(--files-dir 또는 HWPX_FILES_DIR)는 함께 켤 수 없다.
  기본으로 이 컴퓨터(127.0.0.1)에서만 받는다.

검증: py -3 tests/test_security.py; py -3 tests/test_open_address.py; py -3 tests/test_open_files_dir.py
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys

if sys.version_info < (3, 11):      # 정규식 문법(소유 수량자)이 3.11부터 된다
    sys.exit(f"Python 3.11 이상이 필요합니다(지금 {sys.version.split()[0]}). python.org에서 새로 설치하세요.")

from http.server import ThreadingHTTPServer  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from mcp_server import auth, inputs  # noqa: E402
from mcp_server.protocol import McpHandler  # noqa: E402

DEFAULT_PORT = 8000


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="HWPX 계획(안) MCP 서버(로컬)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--host", default="127.0.0.1", help="받을 주소(기본: 이 컴퓨터만)")
    parser.add_argument("--files-dir", help="도구가 hwpx_path로 읽을 수 있는 폴더(읽기만). 없으면 이 길은 꺼짐")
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
    why = auth.open_problem()
    if why:
        print(f"시작하지 않습니다: {why}", file=sys.stderr)
        print("HWPX_MCP_OPEN을 1 또는 0으로 고친 뒤 다시 실행하세요.", file=sys.stderr)
        return 2
    if auth.open_address() and (opts.files_dir or os.environ.get(inputs.FILES_DIR_ENV, "").strip()):
        print("시작하지 않습니다: 열린 주소(HWPX_MCP_OPEN=1)와 로컬 파일 폴더(--files-dir)는 함께 켤 수 없습니다(다른 웹 페이지가 그 폴더 파일을 읽을 수 있음).",
              file=sys.stderr)
        print("둘 중 하나를 끄고 다시 실행하세요. 폴더를 쓰려면 HWPX_MCP_OPEN을 지우거나 0으로 두세요.", file=sys.stderr)
        return 2
    if opts.files_dir:
        if not Path(opts.files_dir).is_dir():
            print(f"시작하지 않습니다: --files-dir 폴더가 없습니다: {opts.files_dir}", file=sys.stderr)
            return 2
        os.environ[inputs.FILES_DIR_ENV] = str(Path(opts.files_dir).resolve())
        print(f"읽을 수 있는 폴더: {os.environ[inputs.FILES_DIR_ENV]}", flush=True)
    server = ThreadingHTTPServer((opts.host, opts.port), McpHandler)
    shown = "127.0.0.1" if opts.host in ("0.0.0.0", "") else opts.host
    path = "/mcp" if auth.open_address() else f"/mcp/{auth.secret()}"
    print(f"켜졌습니다. AI 앱에 붙일 주소: http://{shown}:{server.server_address[1]}{path}", flush=True)
    print("끄려면 Ctrl+C", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
