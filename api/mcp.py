"""Vercel 파이썬 함수 입구. vercel.json이 /mcp·/mcp/<비밀 값>·/download·/ 를 /api/mcp?r=<이름> 으로 넘긴다.

처리는 mcp_server/protocol.py의 McpHandler가 한다(로컬 run_local.py·tests/와 같은 코드). 검증: tests/run_all.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp_server.protocol import McpHandler  # noqa: E402


class handler(McpHandler):  # noqa: N801  Vercel이 찾는 이름
    pass
