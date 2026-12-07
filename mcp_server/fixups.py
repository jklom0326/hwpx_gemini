"""묻지 않고 고쳐도 되는 것만 고친다: 날짜 옆 요일, 그리고 빈칸 찾기.

  - fix_weekdays: '2028. 3. 25.(목)'처럼 요일이 붙은 날짜의 요일이 틀리면 실제 요일로 바꾼다.
    AI는 요일 계산을 자주 틀린다. 날짜 자체는 바꾸지 않는다(어느 쪽이 맞는지 모르므로 요일만).
    연도: 날짜에 있으면 그것, 없으면 같은 글에서 앞에 나온 연도, 그것도 없으면 학년도(3월 시작)로 정한다.
    학년도도 모르면 고치지 않는다(검사 notes에만 남는다).
  - find_blanks: 모르는 값을 [실시 일자]·○○처럼 비워 둔 곳을 찾아 '확인 필요' 목록으로 준다.
"""

from __future__ import annotations

import datetime
import re
from bisect import bisect_right
from typing import Any

WEEKDAYS = "월화수목금토일"
DATE_WD_RX = re.compile(r"(?:(\d{4})\.\s*)?(\d{1,2})\.\s*(\d{1,2})\.?\s*\(\s*([월화수목금토일])(?:요일)?\s*\)")
YEAR_MARK_RX = re.compile(r"(?<!\d)(\d{4})\.\s*(\d{1,2})\.\s*\d{1,2}")
ACADEMIC_YEAR_RX = re.compile(r"(?<!\d)(20\d{2})\s*학년도")
BLANK_RX = re.compile(r"\[[^\[\]\n]{1,30}\]")
CIRCLE_RX = re.compile(r"○{2,}")
FORM_LABEL_RX = re.compile(r"^\[\s*(?:별지|붙임|참고|예시|양식|서식)(?:\s*제?\s*\d+\s*(?:호|번)?)?(?:\s*서식)?\s*\]$")


TRUE_WORDS = ("true", "1", "yes", "y", "on", "예", "네")
FALSE_WORDS = ("false", "0", "no", "n", "off", "아니오", "아니요")


def read_bool(value: Any, default: bool = False) -> bool | None:
    """참/거짓 값. Gemini가 "false" 같은 글로 보내도 읽는다(글 "false"를 참으로 읽지 않는다). 못 읽으면 None."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        word = value.strip().lower()
        if word in TRUE_WORDS:
            return True
        if word in FALSE_WORDS:
            return False
    return None


def context_year(texts: list[str]) -> int | None:
    """본문의 'NNNN학년도'가 한 가지면 그 해. 여럿이거나 없으면 None(추정하지 않음)."""
    found = {int(y) for t in texts for y in ACADEMIC_YEAR_RX.findall(t)}
    return found.pop() if len(found) == 1 else None


def _school_year(month: int, academic_year: int | None) -> int | None:
    return (academic_year if month >= 3 else academic_year + 1) if academic_year else None


def _years(month: int, pos: int, markers: list[tuple[int, int, int]], academic_year: int | None,
           written: str | None) -> list[int]:
    """그 날짜가 몇 년인지 후보. 하나면 그 해, 둘이면 어느 쪽인지 모름, 없으면 알 수 없음.
    연도가 적혀 있으면 그것, 없으면 같은 글에서 앞에 나온 연도, 그것도 없으면 학년도(3월 시작).
    markers는 글 순서다. 앞에 나온 마지막 연도를 이분 탐색으로 찾는다(예전에는 날짜마다 연도 표시를 모두 훑어
    날짜 3만 개 × 연도 3만 개를 셌다, 6차 보안 검수 3-B)."""
    if written:
        return [int(written)]
    k = bisect_right(markers, pos, key=lambda mark: mark[0])      # 이 날짜 자리까지 나온 연도 표시 수
    if k:
        _, y, mon = markers[k - 1]
        if month >= mon:
            return [y]
        if month < 3 <= mon:
            return [y + 1]                 # '2027. 12. 20.~1. 5.', '2027. 3. 2.~2. 12.': 해를 넘김
        return [y, y + 1]
    year = _school_year(month, academic_year)
    return [year] if year else []


def _markers(text: str) -> list[tuple[int, int, int]]:
    return [(m.start(), int(m.group(1)), int(m.group(2))) for m in YEAR_MARK_RX.finditer(text)]


def _dated(text: str, academic_year: int | None):
    """요일이 붙은 날짜마다 (매치, 실제 날짜). 연도를 모르거나 없는 날짜는 건너뛴다."""
    markers = _markers(text)
    for m in DATE_WD_RX.finditer(text):
        month, day_no = int(m.group(2)), int(m.group(3))
        dates = []
        for y in _years(month, m.start(), markers, academic_year, m.group(1)):
            try:
                dates.append(datetime.date(y, month, day_no))
            except ValueError:
                pass                       # 없는 날짜는 검사(notes)에 맡긴다
        if len(dates) > 1:
            # 어느 해인지 모르면 적힌 요일이 맞는 해로 보고, 둘 다 아니면 학년도로, 학년도도 모르면 고치지 않는다.
            same = [d for d in dates if WEEKDAYS[d.weekday()] == m.group(4)]
            dates = same[:1] or [d for d in dates if d.year == _school_year(month, academic_year)][:1]
        if dates:
            yield m, dates[0]


BARE_DATE_RX = re.compile(r"(?<![\d.])(?:(\d{4})\.\s*)?(\d{1,2})\.\s*(\d{1,2})\.(?!\s*[(월화수목금토일]|\d|\s*\d{1,2}\s*\.)")


def add_missing_weekdays(old: str, new: str, academic_year: int | None) -> tuple[str, list[str]]:
    """원래 줄의 날짜에 요일이 붙어 있었는데 AI가 새 날짜를 쓰며 요일을 빼먹었으면 다시 붙인다
    ('2028. 3. 23.' → '2028. 3. 23.(목)'). 원래 있던 날짜에서 요일만 뺀 것은 일부러 뺀 것으로 보고 두어 둔다."""
    had = len(DATE_WD_RX.findall(old))
    if not had or len(DATE_WD_RX.findall(new)) >= had:
        return new, []
    kept = {day for _, day in _dated(old, academic_year)}
    markers = _markers(new)
    edits: list[tuple[int, str]] = []
    notes: list[str] = []
    for m in BARE_DATE_RX.finditer(new):
        month, day_no = int(m.group(2)), int(m.group(3))
        years = _years(month, m.start(), markers, academic_year, m.group(1))
        if len(years) > 1:
            years = [y for y in years if y == _school_year(month, academic_year)]
        try:
            day = datetime.date(years[0], month, day_no) if len(years) == 1 else None
        except ValueError:
            day = None
        if not day or day in kept:
            continue
        wd = WEEKDAYS[day.weekday()]
        edits.append((m.end(), f"({wd})"))
        notes.append(f"빠진 요일을 넣음: {month}. {day_no}.({wd})")
    return _spliced(new, [(pos, pos, wd) for pos, wd in edits]), notes


def _spliced(text: str, edits: list[tuple[int, int, str]]) -> str:
    """글 순서로 겹치지 않는 (시작, 끝, 새 글)을 한 번에 바꾼다(고칠 곳마다 글 전체를 새로 만들지 않게)."""
    if not edits:
        return text
    parts, last = [], 0
    for start, end, piece in edits:
        parts += [text[last:start], piece]
        last = end
    parts.append(text[last:])
    return "".join(parts)


def fix_weekdays(text: str, academic_year: int | None = None) -> tuple[str, list[str]]:
    """(고친 글, 고친 내용 설명 목록)."""
    if "(" not in text:
        return text, []
    edits: list[tuple[int, int, str]] = []
    notes: list[str] = []
    for m, day in _dated(text, academic_year):
        actual = WEEKDAYS[day.weekday()]
        if actual != m.group(4):
            edits.append((m.start(4), m.end(4), actual))
            notes.append(f"요일을 고침: {m.group(0).strip()} → ({actual})")
    return _spliced(text, edits), notes


# 날짜가 해마다 같은 공휴일만 둔다(설날·추석·부처님오신날·대체공휴일은 해마다 달라 틀리게 알릴 수 있어 넣지 않음).
FIXED_HOLIDAYS = {(1, 1): "신정", (3, 1): "삼일절", (5, 5): "어린이날", (6, 6): "현충일", (8, 15): "광복절",
                  (10, 3): "개천절", (10, 9): "한글날", (12, 25): "성탄절"}


def off_days(texts: list[str], academic_year: int | None) -> list[str]:
    """요일을 맞춘 뒤의 글에서 주말·공휴일에 걸린 날짜. 예) '3. 1.(수) 삼일절', '3. 4.(토)'. 같은 날은 한 번만."""
    found: list[str] = []
    for text in texts:
        for m, day in _dated(text, academic_year):
            name = FIXED_HOLIDAYS.get((day.month, day.day))
            if not name and day.weekday() < 5:
                continue
            label = f"{day.month}. {day.day}.({WEEKDAYS[day.weekday()]})" + (f" {name}" if name else "")
            if label not in found:
                found.append(label)
    return found[:10]


_YMD_RX = re.compile(r"(?<![\d.])(\d{4})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})(?![\d:])(\s*\.)?")
# 5차 보안 검수(2026-12-07): 숫자나 띄어쓰기가 길게 이어진 글에서 찾기 시작하는 곳마다 그 줄을 끝까지 다시 훑던
# 정규식(시간이 글 길이의 제곱)을, 같은 곳을 찾되 이어진 숫자·띄어쓰기의 첫 글자에서만 시작하거나(?<!\d)·(?<!\s) 되짚지 않게(*+) 고쳤다.
# _MD_RX: 물결표 뒤(~)도 숫자·점 아닌 글자 뒤이므로 따로 적지 않는다. 이어진 띄어쓰기에서는 첫 칸 앞뒤에서만 시작한다.
_MD_RX = re.compile(r"(?:(?<![\d.\s])|(?<=(?<!\s)\s))\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.(?=\s*\(\s*[월화수목금토일])")
_MD_AFTER_TILDE_RX = re.compile(r"(?<=[~∼～])(\s*)(\d{1,2})\s*\.\s*(\d{1,2})\s*\.")
_TILDE_SPACE_RX = re.compile(r"(?<=[\d.)])(?:\s+([~∼～])\s*|([~∼～])\s+)(?=\d)")
_GEUM_RX = re.compile(r"(?<![가-힣])금\s+(?=\d[\d,]*\s*원)")


def fix_formats(text: str) -> tuple[str, list[str]]:
    """문서 표기로 고친다: 날짜 '2028.2.28' → '2028. 2. 28.', 앞 0 빼기, 물결표 앞뒤 빈칸 없애기, '금 1,000원' → '금1,000원'."""
    seen: list[str] = []

    def keep(old: str, new: str, what: str = "") -> str:
        """바뀌었으면 알림 하나(빈칸만 바뀌면 what으로 설명)."""
        if old != new:
            note = f"'{old.strip()}' → '{new.strip()}'" if old.strip() != new.strip() else what
            if note and note not in seen and len(seen) < 3:
                seen.append(note)
        return new

    def ymd(m: re.Match) -> str:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return keep(m.group(0), f"{y}. {mo}. {d}.") if 1 <= mo <= 12 and 1 <= d <= 31 else m.group(0)

    def md(m: re.Match) -> str:
        mo, d = int(m.group(m.re.groups - 1)), int(m.group(m.re.groups))
        lead = m.group(0)[: len(m.group(0)) - len(m.group(0).lstrip())]
        return keep(m.group(0), f"{lead}{mo}. {d}.") if 1 <= mo <= 12 and 1 <= d <= 31 else m.group(0)

    text = _YMD_RX.sub(ymd, text)
    text = _MD_AFTER_TILDE_RX.sub(lambda m: keep(m.group(0), f"{int(m.group(2))}. {int(m.group(3))}.", "물결표(~) 앞뒤 빈칸을 없앰")
                                  if 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(3)) <= 31 else m.group(0), text)
    text = _MD_RX.sub(md, text)
    text = _TILDE_SPACE_RX.sub(lambda m: keep(m.group(0), m.group(1) or m.group(2), "물결표(~) 앞뒤 빈칸을 없앰"), text)
    text = _GEUM_RX.sub(lambda m: keep(m.group(0), "금", "'금' 뒤 빈칸을 없앰"), text)
    return text, [f"표기를 고침: {n}" for n in seen]


def fix_tree(value: Any, academic_year: int | None, notes: list[str]) -> Any:
    """JSON 같은 값(dict·list·str) 안의 모든 글에 fix_formats·fix_weekdays를 적용한다."""
    if isinstance(value, str):
        fixed, found = fix_formats(value)
        notes.extend(found)
        fixed, found = fix_weekdays(fixed, academic_year)
        notes.extend(found)
        return fixed
    if isinstance(value, list):
        return [fix_tree(v, academic_year, notes) for v in value]
    if isinstance(value, dict):
        return {k: fix_tree(v, academic_year, notes) for k, v in value.items()}
    return value


def all_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for v in value for s in all_strings(v)]
    if isinstance(value, dict):
        return [s for v in value.values() for s in all_strings(v)]
    return []


def find_blanks(text: str) -> list[str]:
    """['[실시 일자]', '[장소]', '○○ 2곳'] 처럼 비워 둔 곳. 같은 것은 한 번만."""
    seen: list[str] = []
    for m in BLANK_RX.finditer(text):
        if FORM_LABEL_RX.match(m.group(0)):
            continue                       # [별지 제1호 서식] 같은 서식 이름은 빈칸이 아니다
        if m.group(0) not in seen:
            seen.append(m.group(0))
    circles = len(CIRCLE_RX.findall(text))
    if circles:
        seen.append(f"○○ {circles}곳")
    return seen[:30]


# ---------------------------------------------------------------- 띄어쓰기·번호 지키기
TOKEN_RX = re.compile(r"(\S+)(\s*)")


def _tokens(text: str) -> tuple[str, list[str], list[str]]:
    lead = text[: len(text) - len(text.lstrip())]
    words, gaps = [], []
    for m in TOKEN_RX.finditer(text.lstrip()):
        words.append(m.group(1))
        gaps.append(m.group(2))
    return lead, words, gaps


DIFF_WORK_LIMIT = 1_000_000
KEEP_SPACING_MAX_CHARS = 100_000    # 이보다 긴 글은 띄어쓰기를 되돌리지 않는다(4차 보안 검수 R4: 낱말 목록이 수백만 개가 됐다)


def _word_opcodes(a: list[str], b: list[str]) -> list[tuple[str, int, int, int, int]]:
    """낱말 목록의 difflib opcodes. 앞뒤 같은 낱말을 먼저 떼고, 가운데 길이의 곱이 크면(같은 낱말이 수만 번 되풀이되면
    SequenceMatcher가 몇 분을 쓴다, 보안 검수 2026-12-07) 가운데를 통째로 바뀐 것으로 본다."""
    import difflib
    n, m = len(a), len(b)
    p = 0
    while p < n and p < m and a[p] == b[p]:
        p += 1
    s = 0
    while s < n - p and s < m - p and a[n - 1 - s] == b[m - 1 - s]:
        s += 1
    ops = [("equal", 0, p, 0, p)] if p else []
    if (n - p - s) * (m - p - s) <= DIFF_WORK_LIMIT:
        ops += [(tag, i1 + p, i2 + p, j1 + p, j2 + p) for tag, i1, i2, j1, j2
                in difflib.SequenceMatcher(None, a[p:n - s], b[p:m - s], autojunk=False).get_opcodes()]
    else:
        ops.append(("replace", p, n - s, p, m - s))
    if s:
        ops.append(("equal", n - s, n, m - s, m))
    return ops


def keep_spacing(old: str, new: str) -> str:
    """AI가 칸 글 전체를 다시 쓰면 앞 들여쓰기와 줄 맞춤용 여러 칸 띄어쓰기를 지운다.
    바뀌지 않은 낱말 사이(그리고 1:1로 바뀐 낱말 사이)의 띄어쓰기는 원래대로 되돌린다."""
    if len(old) > KEEP_SPACING_MAX_CHARS or len(new) > KEEP_SPACING_MAX_CHARS:
        return new
    o_lead, o_words, o_gaps = _tokens(old)
    n_lead, n_words, n_gaps = _tokens(new)
    if not o_words or not n_words:
        return new
    out_gaps = list(n_gaps)
    ops = _word_opcodes(o_words, n_words)
    pair: dict[int, int] = {}              # 옛 낱말 번호 → 새 낱말 번호 (같거나 1:1로 바뀐 것)
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            pair.update({i1 + k: j1 + k for k in range(i2 - i1)})
    o_last, n_last = len(o_words) - 1, len(n_words) - 1
    for i, j in pair.items():
        if "\n" in n_gaps[j]:
            continue                        # AI가 넣은 줄바꿈(새 줄)은 그대로
        if i == o_last or j == n_last:
            if (i == o_last) == (j == n_last):
                out_gaps[j] = o_gaps[i]
            continue
        nj = pair.get(i + 1)
        if nj == j + 1:
            out_gaps[j] = o_gaps[i]
        elif nj is not None and nj > j + 1 and len(o_gaps[i]) >= 3 and len(o_gaps[i]) > len(n_gaps[j]) \
                and "\n" not in out_gaps[nj - 1]:
            # '담당      협조 :' → '담당 김담당      협조 : 박부장' (줄 맞춤 칸은 다음 낱말 앞에 둔다)
            out_gaps[nj - 1] = o_gaps[i]
    first = ops[0]
    lead = n_lead or (o_lead if first[1] == 0 and first[3] == 0 and first[0] in ("equal", "replace") else "")
    return lead + "".join(w + g for w, g in zip(n_words, out_gaps))


HANGUL_MARKS = "가나다라마바사아자차카타파하"
_ITEM_HEAD = re.compile(r"^(\s*)(\d{1,2}|[가-하])([.)])(\s)")
_ONE_DATE_GROUP = re.compile(r"\s*\d{1,2}\s*\.(?!\s*\d{1,2}\s*\.)")
_TWO_DATE_GROUPS = re.compile(r"\s*\d{1,2}\s*\.\s*\d{1,2}\s*\.")


def _is_date_head(number: str, punct: str, rest: str) -> bool:
    """번호처럼 보이는 날짜인가: '3. 28.(일)'(달·날), '27. 3. 2.'(두 자리 연도). '2. 3. 28.'은 번호 2. 뒤의 날짜."""
    if punct != "." or not number.isdigit():
        return False
    return bool(_ONE_DATE_GROUP.match(rest)) or (int(number) > 20 and bool(_TWO_DATE_GROUPS.match(rest)))


def item_head(text: str):
    """번호 항목 머리(1. / 가. / 1) / 가)). 날짜('3. 28.')는 아님. group(1)=들여쓰기, group(2)=번호, group(3)=점이나 괄호."""
    m = _ITEM_HEAD.match(text)
    return None if m and _is_date_head(m.group(2), m.group(3), text[m.end():]) else m


_BULLETS = r"\(\s*(?:\d{1,2}|[가-하])\s*\)|[①-⑳]|[㉮-㉻]|[○◦❍□■●•∙·※\-–]"
BULLET_RX = re.compile(r"^(\s*)(?:" + _BULLETS + r")\s+")
ATTACH_OR_END_RX = re.compile(r"\s*(?:붙\s*임|끝\s*\.)")
_LOOSE_MARK = re.compile(r"(\d{1,2}|[가-하])\s*([.)])")
_OTHER_MARK = re.compile(r"붙\s*임|끝\s*\.|" + _BULLETS)


ESCAPED_NL_RE = re.compile(r"\\r\\n|\\[nr]")   # Gemini가 줄바꿈을 글자 '\n'(역슬래시+n)으로 보내기도 한다


def lead(text: str) -> str:
    """줄 앞 빈칸(들여쓰기)."""
    return text[: len(text) - len(text.lstrip())]


def marker_only(text: str) -> bool:
    """번호·글머리표만 있는 조각('바.', '1)', '※')."""
    s = text.strip()
    m = _OTHER_MARK.match(s) or _LOOSE_MARK.match(s)
    return bool(m) and m.end() == len(s)


def _has_marker(text: str) -> bool:
    s = text.lstrip()
    if _OTHER_MARK.match(s):
        return True
    m = _LOOSE_MARK.match(s)
    return bool(m) and not _is_date_head(m.group(1), m.group(2), s[m.end():])


def _level(m) -> int:
    """번호 단계: 1. → 1, 가. → 2, 1) → 3, 가) → 4."""
    digit = m.group(2).isdigit()
    return (1 if digit else 2) if m.group(3) == "." else (3 if digit else 4)


LABEL_RX = re.compile(r"(?:[가-힣A-Za-z][가-힣A-Za-z0-9·() ]{0,12}?[가-힣A-Za-z)]\s*[:：](?!\d)|(?:제\s*목|수\s*신|발\s*신)(?=\s))\s*")


def _body_start(text: str) -> int:
    """번호·기호와 그 뒤 빈칸을 지난 자리."""
    m = item_head(text) or BULLET_RX.match(text)
    i = m.end() if m else 0
    return i + len(text[i:]) - len(text[i:].lstrip())


def keep_marker(old: str, new: str) -> str:
    """본문 줄 전체를 새로 쓸 때 AI가 앞 번호·들여쓰기('  나. ')나 이름표('일시:', '수 신 :', '제 목')를
    빼먹으면 원래 것을 붙인다."""
    if not new.strip():
        return new
    if not _has_marker(new):
        m = item_head(old) or BULLET_RX.match(old)
        if m:
            rest = old[m.end():]
            new = old[: m.end() + len(rest) - len(rest.lstrip())] + new.lstrip()    # '  1.  관련'의 두 칸도 그대로
    o, n = _body_start(old), _body_start(new)
    label = LABEL_RX.match(old[o:])
    if label and not LABEL_RX.match(new[n:]):
        name = re.sub(r"[\s:：]", "", label.group(0))
        same = r"\s*".join(map(re.escape, name)) + r"(?:\s*[:：]|\s|$)"     # '담당자 참조'는 '담 당 :'이 아님
        if not re.match(same, new[n:]):
            new = new[:n] + label.group(0) + new[n:]
    return new


ATTACH_HEAD_RX = re.compile(r"^(\s*)붙\s*임(?:\s*[:：]\s*|\s+)(?=\S)")
ATTACH_NO_RX = re.compile(r"^\s*(\d{1,2})\.\s+")
END_RX = re.compile(r"(?<!\s)\s*+끝\s*+\.\s*+$")          # 이어진 띄어쓰기의 첫 칸에서만 시작(5차 검수)
COPY_UNITS = "부씩|부|매|건|장|권|개|종|식"
COPIES_RX = re.compile(r"(?<!\d)\d+\s*(?:" + COPY_UNITS + r")|끝\s*\.\s*$")


def fix_attach_head(text: str) -> str:
    """'붙임: 계획서 1부.' / '붙임 계획서 1부.' → '붙임  계획서 1부.' (붙임 뒤 두 칸, 쌍점 없음)."""
    m = ATTACH_HEAD_RX.match(text)
    if not m or not COPIES_RX.search(text):
        return text
    return m.group(1) + "붙임  " + text[m.end():]


def _attach_name(text: str) -> str:
    text = re.sub(r"^\s*붙\s*임\s*[:：]?\s*", "", text)
    return END_RX.sub("", ATTACH_NO_RX.sub("", text, count=1)).strip()


def _is_attach_row(text: str) -> bool:
    """붙임 줄처럼 보이는가: '붙임  …', '3. 계획서 1부.', '계획서 1부.'. '※ 문의…'나 '끝.'만 있는 줄은 아니다."""
    s = text.strip()
    if not _attach_name(s):
        return False
    return bool(ATTACH_HEAD_RX.match(s) or ATTACH_NO_RX.match(s)
                or (COPIES_RX.search(s) and not _OTHER_MARK.match(s)))


def fix_after_removal(order: list[str], before: dict[str, str], after: dict[str, str], body: set[str],
                      added: dict[str, list[str]] | None = None
                      ) -> tuple[dict[str, str], dict[str, list[str]], list[str]]:
    """줄을 비우거나 더한 뒤 붙임 줄과 '끝.'을 바로잡는다. added: 칸 아래에 새로 더할 줄들.
    - 붙임 줄을 비우거나 붙임 줄 사이에 줄을 더하면 붙임을 다시 짠다('붙임  1. …' 번호, 하나면 번호 없이,
      마지막에 '끝.'). 글은 앞 줄부터 채우고 남는 줄은 비운다(첫 줄의 '붙임' 모양을 지키려고).
      붙임 같지 않은 더한 줄('※ 문의…')은 그대로 두고, '끝.'만 있는 더한 줄은 끝 표시로 본다.
    - '끝.'은 본문에 하나: 칸 아래에 줄을 더했으면 그 마지막 줄 끝으로, 여러 번이면 마지막 것만,
      없어졌으면 그 줄 끝(줄을 비웠으면 바로 앞 본문 줄 끝)에 다시 붙인다.
    돌려주는 것: (칸 글 바꿈, 고친 added, 알림)."""
    added = {k: list(v) for k, v in (added or {}).items()}
    changes: dict[str, str] = {}
    notes: list[str] = []

    def get(k: str, j: int = 0) -> str:
        return changes.get(k, after.get(k, before.get(k, ""))) if j == 0 else added[k][j - 1]

    def put(k: str, j: int, text: str) -> None:
        if j == 0:
            if text != get(k):
                changes[k] = text
        else:
            added[k][j - 1] = text

    def rows(k: str) -> list[tuple[str, int]]:
        return [(k, j) for j in range(1 + len(added.get(k, [])))]

    lines = [k for k in order if k in body]
    ends_before = sum(1 for k in lines if END_RX.search(before.get(k, "")))
    head = next((i for i, k in enumerate(lines) if ATTACH_HEAD_RX.match(before.get(k, ""))), None)
    if head is not None:
        block = [lines[head]]
        first = ATTACH_NO_RX.match(ATTACH_HEAD_RX.sub("", before[lines[head]]))
        if first and first.group(1) == "1":
            want = 2                        # 뒤 붙임 줄: 2. 3. … (들여쓰기는 빈칸일 수도, 문단 모양일 수도)
            for k in lines[head + 1:]:
                m = ATTACH_NO_RX.match(before.get(k, ""))
                if not m or int(m.group(1)) != want:
                    break
                block.append(k)
                want += 1
        emptied = [k for k in block if before.get(k, "").strip() and not get(k).strip()]
        if emptied or any(added.get(k) for k in block):
            end_marks = [r for k in block for r in rows(k)[1:] if END_RX.search(get(*r)) and not _attach_name(get(*r))]
            for r in end_marks:
                put(*r, "")
            region_rows = [r for k in block for r in rows(k) if r[1] == 0 or _is_attach_row(get(*r))]
            texts = [get(*r) for r in region_rows]
            names = [_attach_name(t) for t in texts if t.strip() and _attach_name(t)]
            unique = list(dict.fromkeys(names))
            if len(unique) < len(names):
                notes.append("같은 붙임이 두 번 있어 하나로 합침")
            names = unique
            end_elsewhere = any(END_RX.search(get(*r)) for k in lines if k not in block for r in rows(k))
            had_end = not end_elsewhere and (bool(end_marks) or any(END_RX.search(before.get(k, "")) for k in block)
                                             or any(END_RX.search(t) for t in texts))
            cont = next((lead(before[k]) for k in block[1:]), "")
            for n, (k, j) in enumerate(region_rows):
                if n >= len(names):
                    text = ""
                elif len(names) == 1:
                    text = f"{lead(before[block[0]])}붙임  {names[0]}"
                elif n == 0:
                    text = f"{lead(before[block[0]])}붙임  1. {names[0]}"
                else:
                    # 원래 붙임 줄과 그 아래 더한 줄은 그 줄 들여쓰기(빈칸이나 문단 모양) 그대로.
                    # '붙임' 머리 줄 아래 더한 줄은 문단 들여쓰기가 없으니 빈칸으로 맞춘다.
                    pad = (cont or "      ") if (k == block[0] and j > 0) else lead(before[k])
                    text = f"{pad}{n + 1}. {names[n]}"
                if names and n == len(names) - 1 and had_end:
                    text += "  끝."
                put(k, j, text)
            if names:
                notes.append(f"붙임 줄을 다시 정리함(붙임 {len(names)}개)")
    # 칸 아래에 줄을 더했는데 '끝.'이 그 칸 첫 줄에 남았으면 마지막 줄 끝으로
    for k in lines:
        filled = [r for r in rows(k) if get(*r).strip()]
        stuck = [r for r in filled[:-1] if END_RX.search(get(*r))]
        if stuck and not END_RX.search(get(*filled[-1])):
            for r in stuck:
                put(*r, END_RX.sub("", get(*r)))
            put(*filled[-1], get(*filled[-1]).rstrip() + "  끝.")
            notes.append("'끝.'을 더한 줄 끝으로 옮김")
    # '끝.'이 여러 번이면 마지막 것만
    ends = [r for k in lines for r in rows(k) if END_RX.search(get(*r))]
    if len(ends) > 1 and ends_before <= 1:
        for r in ends[:-1]:
            put(*r, END_RX.sub("", get(*r)))
        notes.append("'끝.'이 여러 번 있어 마지막 하나만 남김")
    # '끝.'이 없어졌으면 다시 붙인다
    lost = [k for k in lines if END_RX.search(before.get(k, "")) and not any(END_RX.search(get(*r)) for r in rows(k))]
    if lost and not any(END_RX.search(get(*r)) for k in lines for r in rows(k)):
        k = lost[-1]
        own = [r for r in rows(k) if get(*r).strip()]
        if own:
            put(*own[-1], get(*own[-1]).rstrip() + "  끝.")
            notes.append("빠진 '끝.'을 다시 붙임")
        else:
            for kk in reversed(order[:order.index(k)]):
                if kk not in body:
                    notes.append("'끝.'이 든 줄을 지웠다. 표 뒤라서 '끝.'을 옮기지 못했으니 확인한다.")
                    break
                own = [r for r in rows(kk) if get(*r).strip()]
                if own:
                    put(*own[-1], get(*own[-1]).rstrip() + "  끝.")
                    notes.append("'끝.'을 앞 줄 끝으로 옮김")
                    break
    return changes, {k: [x for x in v if x.strip()] for k, v in added.items() if any(x.strip() for x in v)}, notes


def _marker_index(mark: str) -> int | None:
    if mark.isdigit():
        return int(mark)
    i = HANGUL_MARKS.find(mark)
    return i + 1 if i >= 0 else None


def _marker(kind_digit: bool, n: int) -> str:
    return str(n) if kind_digit else HANGUL_MARKS[n - 1]


def renumber(order: list[str], before: dict[str, str], after: dict[str, str], body: set[str],
             added: dict[str, list[str]] | None = None
             ) -> tuple[dict[str, str], dict[str, list[str]], list[str]]:
    """번호 항목(1. / 가. / 1) / 가))을 지우거나 더한 뒤 번호를 한 번에 다시 매긴다.
    지우거나 더한 항목이 든 묶음(같은 들여쓰기·같은 단계. 더 바깥 번호, 붙임·끝., 번호가 처음부터 다시
    시작하는 다른 목록에서 끊김)만, 묶음 첫 번호부터 차례로 맞춘다. 돌려주는 것: (칸 글 바꿈, 고친 added, 알림)."""
    added = {k: list(v) for k, v in (added or {}).items()}
    rows: list[tuple[str, int, str, bool]] = []          # (key, 0=그 칸 | n=그 아래 더한 n번째 줄, 글, 지운 항목)
    for k in order:
        if k not in body:
            continue
        old, new = before.get(k, ""), after.get(k, before.get(k, ""))
        if new.strip():
            rows.append((k, 0, new, False))
        elif item_head(old):
            rows.append((k, 0, old, True))               # 지운 항목은 번호 자리만 차지하지 않는다
        rows += [(k, j, t, False) for j, t in enumerate(added.get(k, []), start=1)]
    stops = [bool(ATTACH_OR_END_RX.match(t)) for _, _, t, _ in rows]
    heads = [None if stop else item_head(t) for (_, _, t, _), stop in zip(rows, stops)]

    def was(b: int, indent: str, lvl: int) -> int | None:
        """원래 문서에서 그 줄의 번호(같은 단계일 때). 더한 줄은 None."""
        m = item_head(before.get(rows[b][0], "")) if rows[b][1] == 0 else None
        return _marker_index(m.group(2)) if m and m.group(1) == indent and _level(m) == lvl else None

    changes: dict[str, str] = {}
    notes: list[str] = []
    plain: list[str] = []
    done: set[int] = set()

    def name(b: int) -> str:
        """그 줄의 항목 이름(번호 뒤 ':' 앞까지, 짧게)."""
        t = rows[b][2]                                   # 번호만 바뀌므로 처음 글로 충분
        h = item_head(t)
        return (t[h.end():] if h else t).split(":")[0].split("：")[0].strip()[:15]

    for i, (_, j, _, ghost) in enumerate(rows):
        m = heads[i]
        if not m or i in done:
            continue
        indent, lvl, digit = m.group(1), _level(m), m.group(2).isdigit()
        w0 = was(i, indent, lvl)
        if not (ghost or j or (w0 is not None and w0 != _marker_index(m.group(2)))):
            continue                                     # 지우거나 더하거나, 같은 모양 번호를 다른 번호로 쓴 줄이 든 묶음만

        def same(b: int) -> bool:
            n = heads[b]
            return bool(n) and n.group(1) == indent and _level(n) == lvl

        def outer(b: int) -> bool:
            n = heads[b]
            return stops[b] or (bool(n) and (len(n.group(1)) < len(indent) or (n.group(1) == indent and _level(n) < lvl)))

        start, nxt = i, w0
        for b in range(i - 1, -1, -1):
            if outer(b):
                break
            if same(b):
                w = was(b, indent, lvl)
                if w is not None and nxt is not None and w >= nxt:
                    break                                # 앞에 있는 다른 목록
                start, nxt = b, (w if w is not None else nxt)
        run: list[int] = []
        prev = None
        for b in range(start, len(rows)):
            if b > start and outer(b):
                break
            if same(b):
                w = was(b, indent, lvl)
                if w is not None and prev is not None and w <= prev:
                    break                                # 뒤에 있는 다른 목록
                run.append(b)
                prev = w if w is not None else prev
        done.update(run)
        expect = was(run[0], indent, lvl) or _marker_index(heads[run[0]].group(2)) or 1   # 원래 첫 번호부터
        for b in run:
            k2, j2, t2, ghost2 = rows[b]
            if ghost2:
                continue
            if not digit and expect > len(HANGUL_MARKS):
                break
            n, mark = heads[b], _marker(digit, expect)
            if n.group(2) != mark:
                new = t2[: n.start(2)] + mark + t2[n.end(2):]
                if j2:
                    added[k2][j2 - 1] = new
                else:
                    changes[k2] = new
                above = next((x for x in range(b - 1, -1, -1) if not rows[x][3]), None)
                if j2 and above is not None:
                    notes.append(f"새로 넣은 '{name(b)}' 항목: '{name(above)}' 바로 아래, "
                                 f"번호 {n.group(2)}{n.group(3)} → {mark}{n.group(3)}")
                else:
                    plain.append(f"번호를 다시 매김: {n.group(2)}{n.group(3)} → {mark}{n.group(3)}")
            expect += 1
    notes += plain if len(plain) <= 3 else plain[:2] + [f"그 밖에 {len(plain) - 2}줄도 번호를 다시 매김"]
    return changes, added, notes
