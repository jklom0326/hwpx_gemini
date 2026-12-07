"""시험에 쓰는 계획(안) 입력 예시(가상 학교 '한빛중', 개인정보 없음). compose_hwpx의 arguments 그대로다.

쓰는 곳: tests/test_compose.py(만들기·검사), tests/test_server.py(HTTP로 만들기).
"""

SCIENCE_FAIR = {
    "title": "한빛중 과학 탐구 발표대회 운영 계획(안)",
    "org": "과학교육부",
    "blocks": [
        {"type": "chapter", "text": "목적"},
        {"type": "item", "level": 1, "text": "학생의 과학적 사고력과 문제 해결력 신장"},
        {"type": "item", "level": 1, "text": "탐구 결과를 나누는 발표 문화 조성"},
        {"type": "chapter", "text": "세부 추진 계획"},
        {"type": "section", "text": "운영 개요"},
        {"type": "item", "level": 1, "label": "일시", "text": "2027. 3. 25.(목) 14:00~16:30"},
        {"type": "item", "level": 1, "label": "장소", "text": "[장소]"},
        {"type": "item", "level": 1, "label": "대상", "text": "1~2학년 희망자(팀당 3명, 최대 20팀)"},
        {"type": "section", "text": "추진 일정"},
        {"type": "table", "head": ["구분", "일정", "내용"], "rows": [
            ["사전 홍보", "3. 2.(화)~3. 12.(금)", "안내문 게시, 참가 신청 받기"],
            ["대회 운영", "3. 25.(목)", "발표 및 질의응답"],
            ["사후 정리", "3. 26.(금)~3. 31.(수)", "시상, 결과 공유"]]},
        {"type": "chapter", "text": "소요 예산"},
        {"type": "item", "level": 1, "text": "총액: 금420,000원"},
        {"type": "table", "head": ["품목", "수량", "금액(원)", "비고"], "rows": [
            ["부상", "1", "100,000", ""], ["다과", "40", "320,000", ""], ["합계", "<", "420,000", ""]]},
        {"type": "chapter", "text": "기대 효과"},
        {"type": "item", "level": 1, "text": "탐구 과정을 스스로 설명하는 경험"},
        {"type": "note", "text": "세부 일정은 사정에 따라 바뀔 수 있음"},
    ],
    "attachments": [{"name": "참가 신청서", "blocks": [
        {"type": "table", "rows": [["팀 이름", ""], ["대표 학생", ""], ["탐구 주제", ""]]}]}],
}

LABEL_CHAPTERS = {   # AI가 장 이름을 'label: 글'로 보낸 경우(서버가 장·항목으로 풀어 준다)
    "title": "과학 탐구 발표대회 운영 계획(안)",
    "blocks": [
        {"type": "chapter", "label": "목적", "text": "과학적 사고력 신장"},
        {"type": "chapter", "label": "일시", "text": "2027. 3. 25.(목) 14:00~16:30"},
        {"type": "chapter", "label": "장소", "text": "시청각실"},
        {"type": "chapter", "text": "소요 예산"},
        {"type": "table", "head": ["항목", "산출 내역", "금액(원)"], "rows": [
            ["부상", "문화상품권 금100,000원 × 1팀", "금100,000원(금일십만원)"],
            ["합계", "", "금100,000원(금일십만원)"]]},
        {"type": "chapter", "label": "붙임 1", "text": "참가 신청서 1부."}],
    "attachments": [{"name": "참가 신청서"}],
}

SMALL = {"title": "운영 계획(안)", "blocks": [
    {"type": "chapter", "text": "목적"},
    {"type": "item", "level": 1, "text": "탐구 역량 신장"},
    {"type": "item", "level": 2, "text": "세부 항목"},
    {"type": "item", "level": 3, "text": "더 세부 항목"}]}

BOXES = {"title": "연수 계획(안)", "blocks": [
    {"type": "box", "text": "오늘의 목표\n학급을 만듭니다."},
    {"type": "table", "rows": [["1단계\n학급 만들기", "▶", "2단계\n학생 초대"]]},
    {"type": "table", "rows": [["[사진 1]", "[사진 2]"], ["팀별 발표 모습", "질의응답 모습"]]},
    {"type": "pagebreak"},
    {"type": "text", "text": "**굵은 글**과 보통 글", "align": "center"},
    {"type": "blank"}]}

SENTENCE_CHAPTER = {"title": "독서 캠프 운영 계획(안)", "blocks": [
    {"type": "chapter", "text": "겨울방학 동안 희망 학생을 대상으로 독서 캠프를 운영하여 스스로 읽는 습관을 기른다"},
    {"type": "chapter", "text": "목적"},
    {"type": "item", "level": 1, "text": "독서 흥미 높이기"}]}

SAMPLES = {
    "science_fair": SCIENCE_FAIR,
    "label_chapters": LABEL_CHAPTERS,
    "small": SMALL,
    "boxes": BOXES,
    "sentence_chapter": SENTENCE_CHAPTER,
}
