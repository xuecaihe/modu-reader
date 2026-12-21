"""Place cached translations in editable Word paragraphs while keeping the package structure."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from io import BytesIO
import re
from shutil import copyfileobj
import unicodedata
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from providers import ReaderError
from word_import import convert_word

PART = "word/document.xml"
WORD_NAMESPACES = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
)
XML = "http://www.w3.org/XML/1998/namespace"
PUNCTUATION = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"',
                            "‐": "-", "‑": "-", "\u200b": None, "\u00ad": None})
UNSAFE = {"object", "pict", "drawing", "fldChar", "fldSimple", "instrText",
          "hyperlink", "del", "ins", "sdt", "footnoteReference", "endnoteReference",
          "br", "cr", "tab", "txbxContent", "alternatecontent"}
NUMBERING = re.compile(r"^\s*(?:[0-9]+(?:\.[0-9]+)*[.)]?|[IVX]+[.)]|[•●])\s+")


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(PUNCTUATION)
    text = re.sub(r"(?<=[A-Za-z])-(?=[A-Za-z])", "", text)
    return "".join(text.casefold().split())


@dataclass
class Paragraph:
    element: minidom.Element
    nodes: list[minidom.Element]
    text: str
    numbered: bool


def scan_paragraph(element, namespace):
    for entry in element.getElementsByTagName("*"):
        name = entry.localName.lower()
        if entry.localName in UNSAFE or name in UNSAFE or name in {"omath", "omathpara", "p"}:
            return None
    nodes = list(element.getElementsByTagNameNS(namespace, "t"))
    if not nodes:
        return None
    # Preserve unusual structures rather than replacing their visible text.
    if any(node.parentNode.localName != "r" or node.parentNode.parentNode is not element for node in nodes):
        return None
    text = "".join(node.firstChild.data if node.firstChild else "" for node in nodes)
    return Paragraph(element, nodes, text, bool(element.getElementsByTagNameNS(namespace, "numPr"))) if normalized(text) else None


def next_element(node):
    current = node.nextSibling
    while current is not None and current.nodeType != Node.ELEMENT_NODE:
        current = current.nextSibling
    return current


def paragraph_index(body, namespace):
    paragraphs = [scan_paragraph(e, namespace) for e in body.getElementsByTagNameNS(namespace, "p")]
    index = defaultdict(list)
    for i, paragraph in enumerate(paragraphs):
        if not paragraph:
            continue
        group = []
        for following in paragraphs[i:i+5]:
            if not following or following.element.parentNode is not paragraph.element.parentNode:
                break
            if group and next_element(group[-1].element) is not following.element:
                break
            group.append(following)
            index[normalized("".join(p.text for p in group))].append(tuple(group))
    return index


def proportion(text, lengths):
    total = sum(lengths)
    start = 0
    consumed = 0
    for size in lengths[:-1]:
        consumed += size
        end = max(start, round(len(text) * consumed / total)) if total else start
        yield text[start:end]
        start = end
    yield text[start:]


def paragraph_pieces(text, group):
    """Keep a sentence together when a PDF block covers several Word paragraphs."""
    cuts = [match.end() for match in re.finditer(r"[。！？；]+|[.!?;](?=\s|$)", text)]
    lengths = [len(p.text) for p in group]
    start = 0
    consumed = 0
    for size in lengths[:-1]:
        consumed += size
        aim = round(len(text) * consumed / sum(lengths))
        valid = [pos for pos in cuts if pos > start]
        end = min(valid, key=lambda pos: abs(pos-aim), default=len(text))
        yield text[start:end].strip()
        start = end
    yield text[start:].strip()



def replace_paragraph(paragraph, text):
    lengths = [len(node.firstChild.data) if node.firstChild else 0 for node in paragraph.nodes]
    for node, piece in zip(paragraph.nodes, proportion(text, lengths)):
        if node.firstChild:
            node.firstChild.data = piece
        else:
            node.appendChild(node.ownerDocument.createTextNode(piece))
        node.setAttributeNS(XML, "xml:space", "preserve")


def insert_appendix(document, body, namespace, entries):
    if not entries:
        return
    prefix = body.prefix
    def element(name):
        return document.createElementNS(namespace, f"{prefix}:{name}" if prefix else name)
    section = next((n for n in reversed(body.childNodes) if n.nodeType == Node.ELEMENT_NODE and n.localName == "sectPr"), None)

    def add(text, heading=False):
        p = element("p")
        r = element("r")
        if heading:
            properties = element("rPr")
            properties.appendChild(element("b"))
            r.appendChild(properties)
        t = element("t")
        t.setAttributeNS(XML, "xml:space", "preserve")
        t.appendChild(document.createTextNode(text))
        r.appendChild(t)
        p.appendChild(r)
        body.insertBefore(p, section)

    add("译文附录 · 以下段落未能可靠对应到原文位置", True)
    last_page = None
    for page, text in entries:
        if page != last_page:
            add(f"原稿第 {page} 页", True)
            last_page = page
        add(text)


def apply_translations(xml, translations):
    if b"<!DOCTYPE" in xml.replace(b"\0", b"").upper():
        raise ReaderError("Word 文档包含不支持的 XML 声明。")
    doc = minidom.parseString(xml)
    namespace = doc.documentElement.namespaceURI
    if namespace not in WORD_NAMESPACES:
        raise ReaderError("无法读取 Word 正文结构。")
    body = doc.getElementsByTagNameNS(namespace, "body")[0]
    index = paragraph_index(body, namespace)
    used = set()
    unplaced = []
    for page, source, target in translations:
        # Remove XML-incompatible control characters from model and manual text.
        target = "".join(c if c in "\r\n\t" or ord(c) >= 32 and ord(c) not in (0xfffe,0xffff) else " " for c in target).strip()
        target = " ".join(target.splitlines())
        candidates = index.get(normalized(source), [])
        if not candidates:
            stripped = NUMBERING.sub("", source, count=1)
            if stripped != source:
                numbered = index.get(normalized(stripped), [])
                candidates = [group for group in numbered if group[0].numbered]
                if candidates:
                    target = NUMBERING.sub("", target, count=1)
        if len(candidates) != 1 or any(p.element in used for p in candidates[0]):
            unplaced.append((page, target))
            continue
        group = candidates[0]
        for paragraph, piece in zip(group, paragraph_pieces(target, group)):
            replace_paragraph(paragraph, piece)
            used.add(paragraph.element)
    insert_appendix(doc, body, namespace, unplaced)
    return doc.toxml(encoding="utf-8"), len(unplaced)


def make_docx(source, suffix, translations, temp_root):
    if not translations:
        raise ReaderError("请先翻译或校订至少一个段落，再导出 Word。")
    if suffix != ".docx":
        source = convert_word(source, suffix, temp_root, ".docx")
    try:
        with ZipFile(BytesIO(source)) as original:
            item = original.getinfo(PART)
            if item.file_size > 64 * 1024**2:
                raise ReaderError("Word 正文过大，请按章节拆分后再导出。")
            xml, missed = apply_translations(original.read(item), translations)
            memory = BytesIO()
            with ZipFile(memory, "w", ZIP_DEFLATED) as target:
                for item in original.infolist():
                    if item.filename == PART:
                        target.writestr(item, xml)
                    else:
                        with original.open(item) as inp, target.open(item, "w") as out:
                            copyfileobj(inp, out)
            return memory.getvalue(), missed
    except (BadZipFile, ExpatError, KeyError, IndexError):
        raise ReaderError("无法生成可编辑 Word，请先用 Word 将源文档另存为 .docx 后重新导入。") from None
