"""MCP 도구 목록(tools/list 응답)과 서버 안내문. 도구 구현은 tools.py(compose)와 file_tools.py(나머지).

도구 다섯: compose_hwpx(계획(안) 새로 만들기), read_hwpx(글·구조 읽기), slots_hwpx(고칠 자리), edit_hwpx(양식 그대로 고치기),
check_hwpx(검사). 파일은 <이름>_base64 · <이름>_link(이 서버 링크) · <이름>_path(로컬 폴더) 중 하나로 넣는다.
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
                "return_base64": {"type": "boolean", "description": "참이면 파일도 hwpx_base64로 준다(기본 거짓, 링크만)"},
            },
            "required": ["title", "blocks"],
        },
        # compose는 새 파일만 만들고 아무것도 지우거나 바꾸지 않는다.
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
]


def _file_fields(prefix: str, what: str) -> dict:
    """파일 하나를 넣는 세 칸. 셋 중 하나만 쓴다."""
    return {
        f"{prefix}_base64": {"type": "string", "description": f"{what}: HWPX 파일 전체를 base64로(3MB까지)"},
        f"{prefix}_link": {"type": "string", "description": f"{what}: 이 서버가 준 download_url(그대로)"},
        f"{prefix}_path": {"type": "string", "description": f"{what}: 로컬 실행 때 정한 폴더 안 파일 경로(--files-dir). 배포 서버에서는 꺼짐"},
    }


_SOURCE = "고칠·읽을 파일(셋 중 하나만)"
_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}

TOOLS += [
    {
        "name": "read_hwpx",
        "title": "한글 파일 글 읽기",
        "description": "HWPX 파일의 글을 뽑는다. format=plain(문단마다 한 줄, include_tables면 표 안 글도), "
                       "markdown(문단마다 한 줄, 표 칸 글은 들여 쓴 줄로, 구역 사이 ---), structure(글꼴·글자/문단 모양·쪽 크기·표 구조 분석).",
        "inputSchema": {"type": "object", "properties": {
            **_file_fields("hwpx", _SOURCE),
            "format": {"type": "string", "enum": ["plain", "markdown", "structure"], "description": "기본 plain"},
            "include_tables": {"type": "boolean", "description": "plain에서 표 안 글도 넣기(기본 참)"},
        }},
        "annotations": _READ_ONLY,
    },
    {
        "name": "slots_hwpx",
        "title": "한글 파일 고칠 자리 보기",
        "description": "양식을 그대로 두고 고칠 수 있는 자리(문단 p:<번호>, 표 칸 cell:<표>:<줄>:<칸>)와 자리마다 "
                       "글자 예산(max_chars)을 준다. edit_hwpx 전에 부른다.",
        "inputSchema": {"type": "object", "properties": {
            **_file_fields("hwpx", _SOURCE),
            "include_empty_cells": {"type": "boolean", "description": "빈 표 칸도 넣기(기본 참)"},
        }},
        "annotations": _READ_ONLY,
    },
    {
        "name": "edit_hwpx",
        "title": "한글 파일 양식 그대로 고치기",
        "description": (
            "받은 HWPX의 양식(글꼴·표·쪽)을 그대로 두고 글만 바꾼다. slot_values={\"p:12\": \"새 문단\", "
            "\"cell:0:2:1\": \"값\"}(자리는 slots_hwpx로 확인) 또는 replacements={\"옛 글\": \"새 글\"}. "
            "자리의 글자 예산을 넘으면 거부한다(allow_over_budget=true면 허용, 쪽이 밀릴 수 있음). "
            "결과: validate·page_guard(원본과 문단·표 수와 글자 예산 비교) 보고와 download_url(링크·로컬 경로로 받은 파일) "
            "또는 hwpx_base64(base64로 받은 파일). 링크는 한 글자도 바꾸지 말고 그대로 준다."
        ),
        "inputSchema": {"type": "object", "properties": {
            **_file_fields("hwpx", _SOURCE),
            "slot_values": {"type": "object", "additionalProperties": {"type": "string"},
                            "description": "자리 키 → 새 글"},
            "replacements": {"type": "object", "additionalProperties": {"type": "string"},
                             "description": "옛 글 → 새 글(옛 글은 공백 아닌 글자 2개 이상, 새 글 안에 옛 글이 들어 있으면 안 됨)"},
            "allow_over_budget": {"type": "boolean", "description": "글자 예산 초과 허용(기본 거짓)"},
            "return_base64": {"type": "boolean", "description": "링크가 있어도 hwpx_base64를 함께 주기(기본 거짓)"},
        }},
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "check_hwpx",
        "title": "한글 파일 검사",
        "description": (
            "HWPX를 검사한다: validate(구조)·줄 배치 경고는 늘. reference_*(원본)를 주면 page_guard(문단·표 수·글자 예산 비교). "
            "content_guard: forbid(있으면 안 되는 낱말)·require(꼭 있어야 할 낱말)·자리표시(○○, {{…}}, TODO 등, 기본 켜짐)·"
            "max_unchanged_ratio(원본과 같은 줄 비율 상한, reference 필요). gonmun_lint=true면 원작의 문서 문체 검사(날짜·시간 표기 등)도."
        ),
        "inputSchema": {"type": "object", "properties": {
            **_file_fields("hwpx", "검사할 파일(셋 중 하나만)"),
            **_file_fields("reference", "비교할 원본(골라 씀, 셋 중 하나만)"),
            "forbid": {"type": "array", "items": {"type": "string"}, "description": "있으면 안 되는 낱말(50개까지)"},
            "require": {"type": "array", "items": {"type": "string"}, "description": "꼭 있어야 할 낱말(50개까지)"},
            "check_placeholders": {"type": "boolean", "description": "자리표시 찾기(기본 참)"},
            "max_unchanged_ratio": {"type": "number", "minimum": 0, "maximum": 1},
            "gonmun_lint": {"type": "boolean", "description": "원작의 문서 문체 검사(기본 거짓)"},
        }},
        "annotations": _READ_ONLY,
    },
]

SERVER_INSTRUCTIONS = (
    "한글(HWPX) 계획(안) 만들기와 받은 한글 파일 읽기·고치기·검사 도구. 계획서·계획(안)을 새로 만들 때는 compose_hwpx를 한 번 부른다. "
    "받은 파일을 양식 그대로 고칠 때는 slots_hwpx로 자리를 보고 edit_hwpx로 고친 뒤 결과의 validate·page_guard를 알린다. "
    "파일은 hwpx_base64·hwpx_link(이 서버가 준 링크)·hwpx_path(로컬 폴더) 중 하나로 넣는다. "
    "결과 download_url은 그대로 링크로 준다(1일). 모르는 값은 지어내지 말고 [이름] 빈칸으로 둔다. "
    "도구는 사용자가 이 대화에서 직접 시킨 일에만 쓴다."
)
