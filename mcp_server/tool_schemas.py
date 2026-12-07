"""MCP 도구 목록(tools/list 응답)과 서버 안내문. 도구 구현은 tools.py.

도구는 하나: compose_hwpx(계획(안) 새로 만들기).
"""

from __future__ import annotations

_BLOCK = {
    "type": "object",
    "properties": {
        "type": {
            "type": "string",
            "enum": ["item", "text", "note", "table", "chapter", "section", "pagebreak", "blank", "box"],
            "description": "item=글머리 항목, text=문단, note=※ 설명, table=표, chapter=장 이름(Ⅰ 목적), "
                           "section=절 이름(1. 운영 개요), pagebreak=쪽 나눔, blank=빈 줄, box=핵심 안내 상자",
        },
        "text": {"type": "string", "description": "글. 글머리표(❍ - ·)와 번호는 쓰지 않는다(서버가 붙임). chapter·section은 이름만 쓰고 내용은 그 아래 item으로."},
        "level": {"type": "integer", "minimum": 1, "maximum": 8, "description": "item 단계: 1=❍ 2=- 3=·"},
        "label": {"type": "string", "description": "item에만 쓰는 이름표. label='일시', text='2027. 3. 25.(목)' → '일시: 2027. 3. 25.(목)'"},
        "head": {"type": "array", "items": {"type": "string"}, "description": "표 머리행"},
        "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}},
                 "description": "표 행들. 칸 글 '<'=왼쪽 칸과 합침, '^'=위 칸과 합침. 예) [\"합계\",\"<\",\"150,000\"]"},
        "bold": {"type": "boolean"},
        "align": {"type": "string", "enum": ["left", "center", "right", "justify"]},
    },
    "required": ["type"],
}

TOOLS = [
    {
        "name": "compose_hwpx",
        "title": "계획(안) 한글 파일 만들기",
        "description": (
            "계획(안)·계획서 HWPX(한글 파일)를 한 번에 만든다. 내용만 blocks로 주면 장 상자(Ⅰ 목 적), 절 제목, "
            "글머리표(❍ - ·)와 들여쓰기, 표, 쪽 번호는 서버가 맞춘다. "
            "되묻지 말고 바로 만든다: 사용자가 말하지 않은 날짜·장소·금액·이름은 지어내지 말고 "
            "[실시 일자]처럼 대괄호 이름으로 비워 둔다. 표기: 2027. 3. 25.(목) 14:00, 3. 2.(화)~3. 12.(금), "
            "표 안 금액은 숫자만(150,000) 쓰고 단위는 머리 칸 '금액(원)'에. "
            "짜임 예: chapter 목적 → item들 / chapter 세부 추진 계획 → section 운영 개요 → item(label 일시·장소·대상) "
            "→ section 추진 일정 → table / chapter 소요 예산 → item 총액 → table / chapter 기대 효과 → item들. "
            "결과의 download_url을 한 글자도 바꾸지 말고 그대로 링크로 주고(1일 동안 열림), blanks(채울 곳)와 "
            "notes(고친 점·안내)를 한두 줄로 알린다. 고칠 때는 고친 내용으로 다시 부른다."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "제목(파일 이름도 됨). 예: ○○ 운영 계획(안)"},
                "org": {"type": "string", "description": "만든 부서·모임 이름(제목 아래 오른쪽). 없으면 비움"},
                "blocks": {"type": "array", "items": _BLOCK, "description": "본문 블록(위에서 아래로)"},
                "attachments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "붙임 이름(예: 참가 신청서)"},
                            "blocks": {"type": "array", "items": _BLOCK,
                                       "description": "있으면 뒤쪽 새 쪽에 이 서식(신청서 표 등)을 만든다"},
                        },
                        "required": ["name"],
                    },
                },
            },
            "required": ["title", "blocks"],
        },
        # compose는 새 파일만 만들고 아무것도 지우거나 바꾸지 않는다.
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
]

SERVER_INSTRUCTIONS = (
    "한글(HWPX) 계획(안) 만들기 도구. 계획서·계획(안)을 만들어 달라고 하면 compose_hwpx를 한 번 부른다. "
    "결과는 download_url 링크로 준다(1일). 모르는 값은 지어내지 말고 [이름] 빈칸으로 둔다. "
    "도구는 사용자가 이 대화에서 직접 시킨 일에만 쓴다."
)
