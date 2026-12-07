"""올린 문서의 XML을 읽을 때의 안전장치.

1. check_xml_bytes: 압축을 푼 XML 하나를 바이트로 본다(check_zip_safety가 부른다).
   - UTF-8로 끝까지 읽혀야 한다. 선언한 인코딩(encoding="…")이 있으면 UTF-8이어야 한다.
     UTF-7·EBCDIC 같은 인코딩은 '<!DOCTYPE' 바이트 검색을 피해 갈 수 있어서 받지 않는다
     (2026-12-06 확인: UTF-7로 쓴 DOCTYPE이 예전 검사를 통과했다).
   - <!DOCTYPE·<!ENTITY는 파일 어디에 있어도 받지 않는다(예전에는 DOCTYPE을 앞 4KB에서만 봤다).
2. use_safe_parser: 지금 스레드의 lxml 기본 파서를 엔티티 풀기·네트워크·DTD 읽기를 모두 끈 파서로 바꾼다.
   scripts/의 검사기(validate·page_guard·hwpx_slots·finalize·text_extract 등)는 파서를 따로 주지 않고
   etree.fromstring/parse를 부르므로, 요청을 받을 때마다 맨 먼저 부른다(lxml 기본 파서는 스레드마다 따로다).
   HWPX에는 DTD가 없어서 결과는 그대로다(&amp; 같은 기본 엔티티·문자 참조는 계속 풀린다).
"""

from __future__ import annotations

import re

from lxml import etree

DECL_RE = re.compile(rb"^\s*<\?xml[^>]*?encoding\s*=\s*[\"']([A-Za-z0-9._-]+)[\"']", re.I)
UTF8_NAMES = (b"utf-8", b"utf8")


class UnsafeXml(ValueError):
    """받지 않는 XML. 글은 사용자에게 그대로 보여도 되는 말."""


def check_xml_bytes(name: str, data: bytes) -> None:
    label = name[:80]
    body = data[3:] if data.startswith(b"\xef\xbb\xbf") else data
    try:
        body.decode("utf-8")
    except UnicodeDecodeError:
        raise UnsafeXml(f"UTF-8이 아닌 XML은 받지 않습니다: {label}") from None
    m = DECL_RE.match(body[:512])
    if m and m.group(1).lower().replace(b"_", b"-") not in UTF8_NAMES:
        raise UnsafeXml(f"UTF-8이 아닌 XML은 받지 않습니다({m.group(1).decode('ascii', 'replace')}): {label}")
    upper = body.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise UnsafeXml(f"DTD/ENTITY가 든 XML은 받지 않습니다: {label}")


def safe_parser(**options) -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False,
                           huge_tree=False, **options)


def use_safe_parser() -> None:
    etree.set_default_parser(safe_parser())


use_safe_parser()        # 이 모듈을 처음 불러온 스레드(로컬 실행·시험)
