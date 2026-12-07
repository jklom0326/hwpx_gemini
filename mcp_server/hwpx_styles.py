"""HWPX 서식표(header.xml) 만들기: 글꼴·글자 모양·문단 모양·테두리를 필요한 만큼만 만들어 붙인다.

무엇을 하나
  - 기본 템플릿(templates/base)의 header.xml을 바탕으로, 문서에 쓰는 서식을 '요청할 때마다' 만들어 붙인다.
    같은 서식을 두 번 요청하면 같은 id를 돌려준다(중복 없음). 기존 항목은 건드리지 않는다.
  - itemCnt / fontCnt는 마지막에 실제 개수로 맞춘다.

단위
  - HWPUNIT: 1pt = 100, 1mm ≈ 283.465.
  - 문단 여백은 한글이 쓰는 방식대로 hp:switch 안에 두 번 쓴다: case(HwpUnitChar) = 값, default = 값 × 2.
    (한글이 저장한 파일에서 확인한 규칙)
  - 내어쓰기: intent가 음수면 첫 줄은 left에서, 둘째 줄부터는 left + |intent|에서 시작한다.
"""

from __future__ import annotations

from pathlib import Path

from lxml import etree

NS = {
    "hh": "http://www.hancom.co.kr/hwpml/2011/head",
    "hc": "http://www.hancom.co.kr/hwpml/2011/core",
    "hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
}
HH = "{%s}" % NS["hh"]
LANGS = ("HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER")
MM = 283.465

# 글꼴 종류(typeInfo familyType). 화면 표시에는 영향이 거의 없고, 대체 글꼴 고를 때 쓰인다.
FONT_FAMILY = {
    "함초롬바탕": "FCAT_MYUNGJO", "휴먼명조": "FCAT_MYUNGJO", "한컴바탕": "FCAT_MYUNGJO",
    "함초롬돋움": "FCAT_GOTHIC", "맑은 고딕": "FCAT_GOTHIC", "HY헤드라인M": "FCAT_GOTHIC",
}

# 글자 폭(1em = 1). 번호·글머리표 폭을 재서 내어쓰기를 정확히 맞추는 데만 쓴다.
# 한글이 공백을 0.5em으로 쓰는 것(useFontSpace=0)과 한컴 글꼴의 실제 폭을 쟀다.
_ASCII_WIDTH = {
    "함초롬바탕": {"digit": 0.583, ".": 0.291, ")": 0.5, "(": 0.5, "-": 0.833, "·": 0.333, "※": 0.762},
    "휴먼명조": {"digit": 0.5, ".": 0.27, ")": 0.312, "(": 0.312, "-": 0.5, "·": 1.0, "※": 1.0},
    "맑은 고딕": {"digit": 0.551, ".": 0.219, ")": 0.305, "(": 0.305, "-": 0.41, "·": 0.219, "※": 0.8},
    # 한글은 함초롬바탕, 숫자·영문·문장부호는 Times New Roman, 기호(「」※○)는 굴림(문서 본문)
    "함초롬바탕/Times New Roman/굴림": {"digit": 0.5, ".": 0.25, ")": 0.333, "(": 0.333, "-": 0.333, "·": 0.333,
                                "※": 1.0, ":": 0.278, ",": 0.25, "~": 0.541, "[": 0.333, "]": 0.333},
}


def text_width_em(text: str, font: str) -> float:
    """글자 폭 추정(em). 한글·한자·기호(전각)는 1, 공백 0.5, 숫자·문장부호는 글꼴 표."""
    table = _ASCII_WIDTH.get(font, _ASCII_WIDTH["함초롬바탕"])
    total = 0.0
    for ch in text:
        if ch == " ":
            total += 0.5
        elif ch.isdigit() and ord(ch) < 128:
            total += table["digit"]
        elif ch in table:
            total += table[ch]
        elif ord(ch) < 128:
            total += 0.55 if ch.isalpha() else 0.4
        else:
            total += 1.0
    return total


def _el(tag: str, attrib: dict | None = None, **kw) -> etree._Element:
    prefix, name = tag.split(":")
    e = etree.Element("{%s}%s" % (NS[prefix], name), {k: str(v) for k, v in (attrib or {}).items()})
    for k, v in kw.items():
        e.set(k, str(v))
    return e


def _sub(parent: etree._Element, tag: str, attrib: dict | None = None) -> etree._Element:
    e = _el(tag, attrib)
    parent.append(e)
    return e


class StyleSheet:
    """header.xml을 읽어 서식을 덧붙이는 등록부."""

    def __init__(self, base_header: Path):
        parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=True)
        self.tree = etree.parse(str(base_header), parser)
        self.root = self.tree.getroot()
        self._fontfaces = {ff.get("lang"): ff for ff in self.root.iter(HH + "fontface")}
        self._chars = self.root.find(f".//{HH}charProperties")
        self._paras = self.root.find(f".//{HH}paraProperties")
        self._borders = self.root.find(f".//{HH}borderFills")
        self._font_ids: dict[str, int] = {}
        for f in self._fontfaces["HANGUL"].findall(HH + "font"):
            self._font_ids[f.get("face")] = int(f.get("id"))
        self._cache: dict[tuple, int] = {}
        # 한글 줄 나눔: "BREAK_WORD"=어절 단위, "KEEP_WORD"=글자 단위(개조식 문서: 양쪽 정렬해도 줄이 덜 벌어진다).
        # 한글이 저장한 파일에서 확인한 뜻이다(이름과 반대로 보인다).
        self.nonlatin_break = "BREAK_WORD"

    # ---------- 글꼴 ----------
    def font(self, face: str) -> int:
        """face가 '한글 글꼴/라틴 글꼴/기호 글꼴' 꼴이면 숫자·영문(LATIN)과 기호(SYMBOL: 「」※○□)를
        그 글꼴로 쓴다. 함초롬바탕의 「는 앞 빈칸이 거의 안 보일 만큼 붙어서, 기호만 전각 글꼴(굴림)로 돌린다."""
        if face in self._font_ids:
            return self._font_ids[face]
        hangul, latin, symbol = (face.split("/") + ["", ""])[:3]
        new_id = len(self._fontfaces["HANGUL"].findall(HH + "font"))
        for lang in LANGS:
            ff = self._fontfaces[lang]
            name = (latin if lang == "LATIN" else symbol if lang == "SYMBOL" else "") or hangul
            f = _sub(ff, "hh:font", {"id": new_id, "face": name, "type": "TTF", "isEmbedded": 0})
            _sub(f, "hh:typeInfo", {
                "familyType": FONT_FAMILY.get(hangul, "FCAT_MYUNGJO"), "weight": 6, "proportion": 4,
                "contrast": 0, "strokeVariation": 1, "armStyle": 1, "letterform": 1, "midline": 1, "xHeight": 1,
            })
        self._font_ids[face] = new_id
        return new_id

    # ---------- 테두리·채우기 ----------
    def border(self, left=None, right=None, top=None, bottom=None, fill: str | None = None) -> int:
        """각 변: None(없음) 또는 (종류, 굵기mm, 색). 예: ("SOLID", 0.12, "#000000")."""
        key = ("bf", left, right, top, bottom, fill)
        if key in self._cache:
            return self._cache[key]
        new_id = len(self._borders.findall(HH + "borderFill")) + 1
        bf = _sub(self._borders, "hh:borderFill", {
            "id": new_id, "threeD": 0, "shadow": 0, "centerLine": "NONE", "breakCellSeparateLine": 0})
        _sub(bf, "hh:slash", {"type": "NONE", "Crooked": 0, "isCounter": 0})
        _sub(bf, "hh:backSlash", {"type": "NONE", "Crooked": 0, "isCounter": 0})
        for name, side in (("leftBorder", left), ("rightBorder", right), ("topBorder", top), ("bottomBorder", bottom)):
            kind, width, color = side if side else ("NONE", 0.1, "#000000")
            _sub(bf, f"hh:{name}", {"type": kind, "width": f"{width} mm", "color": color})
        _sub(bf, "hh:diagonal", {"type": "SOLID", "width": "0.1 mm", "color": "#000000"})
        if fill:
            brush = _sub(bf, "hc:fillBrush")
            _sub(brush, "hc:winBrush", {"faceColor": fill, "hatchColor": "#999999", "alpha": 0})
        self._cache[key] = new_id
        return new_id

    # ---------- 글자 모양 ----------
    def char(self, face: str, pt: float, bold: bool = False, color: str = "#000000",
             spacing: int = 0, ratio: int = 100, underline: bool = False, shadow: bool = False) -> int:
        key = ("cp", face, pt, bold, color, spacing, ratio, underline, shadow)
        if key in self._cache:
            return self._cache[key]
        fid = self.font(face)
        new_id = len(self._chars.findall(HH + "charPr"))
        cp = _sub(self._chars, "hh:charPr", {
            "id": new_id, "height": int(round(pt * 100)), "textColor": color, "shadeColor": "none",
            "useFontSpace": 0, "useKerning": 0, "symMark": "NONE", "borderFillIDRef": 2})
        _sub(cp, "hh:fontRef", {lang.lower(): fid for lang in LANGS})
        _sub(cp, "hh:ratio", {lang.lower(): ratio for lang in LANGS})
        _sub(cp, "hh:spacing", {lang.lower(): spacing for lang in LANGS})
        _sub(cp, "hh:relSz", {lang.lower(): 100 for lang in LANGS})
        _sub(cp, "hh:offset", {lang.lower(): 0 for lang in LANGS})
        if bold:
            _sub(cp, "hh:bold")
        _sub(cp, "hh:underline", {"type": "BOTTOM" if underline else "NONE", "shape": "SOLID", "color": color})
        _sub(cp, "hh:strikeout", {"shape": "NONE", "color": "#000000"})
        _sub(cp, "hh:outline", {"type": "NONE"})
        _sub(cp, "hh:shadow", {"type": "CONTINUOUS" if shadow else "NONE",
                               "color": "#000000" if shadow else "#C0C0C0", "offsetX": 10, "offsetY": 10})
        self._cache[key] = new_id
        return new_id

    # ---------- 문단 모양 ----------
    def para(self, align: str = "JUSTIFY", left: int = 0, intent: int = 0, prev: int = 0, next_: int = 0,
             line: int = 160, keep_next: bool = False, vertical: str = "BASELINE", word_break: bool = False) -> int:
        """word_break=True면 문서 설정과 관계없이 어절 단위(제목·표 칸)."""
        brk = "BREAK_WORD" if word_break else self.nonlatin_break
        key = ("pp", align, left, intent, prev, next_, line, keep_next, vertical, brk)
        if key in self._cache:
            return self._cache[key]
        new_id = len(self._paras.findall(HH + "paraPr"))
        pp = _sub(self._paras, "hh:paraPr", {
            "id": new_id, "tabPrIDRef": 0, "condense": 0, "fontLineHeight": 0, "snapToGrid": 1,
            "suppressLineNumbers": 0, "checked": 0, "textDir": "LTR"})
        _sub(pp, "hh:align", {"horizontal": align, "vertical": vertical})
        _sub(pp, "hh:heading", {"type": "NONE", "idRef": 0, "level": 0})
        _sub(pp, "hh:breakSetting", {
            "breakLatinWord": "KEEP_WORD", "breakNonLatinWord": brk, "widowOrphan": 0,
            "keepWithNext": 1 if keep_next else 0, "keepLines": 0, "pageBreakBefore": 0, "lineWrap": "BREAK"})
        _sub(pp, "hh:autoSpacing", {"eAsianEng": 0, "eAsianNum": 0})
        switch = _sub(pp, "hp:switch")
        case = _sub(switch, "hp:case")
        case.set("{%s}required-namespace" % NS["hp"], "http://www.hancom.co.kr/hwpml/2016/HwpUnitChar")
        default = _sub(switch, "hp:default")
        for holder, mult in ((case, 1), (default, 2)):
            margin = _sub(holder, "hh:margin")
            for name, value in (("intent", intent), ("left", left), ("right", 0), ("prev", prev), ("next", next_)):
                _sub(margin, f"hc:{name}", {"value": int(value) * mult, "unit": "HWPUNIT"})
            _sub(holder, "hh:lineSpacing", {"type": "PERCENT", "value": line, "unit": "HWPUNIT"})
        _sub(pp, "hh:border", {"borderFillIDRef": 2, "offsetLeft": 0, "offsetRight": 0, "offsetTop": 0,
                               "offsetBottom": 0, "connect": 0, "ignoreMargin": 0})
        self._cache[key] = new_id
        return new_id

    # ---------- 저장 ----------
    def to_bytes(self) -> bytes:
        for ff in self._fontfaces.values():
            ff.set("fontCnt", str(len(ff.findall(HH + "font"))))
        self._chars.set("itemCnt", str(len(self._chars)))
        self._paras.set("itemCnt", str(len(self._paras)))
        self._borders.set("itemCnt", str(len(self._borders)))
        return etree.tostring(self.root, xml_declaration=True, encoding="UTF-8")
