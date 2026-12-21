"""Local PDF layout analysis. Coordinates on the wire are percentages of the visible page."""
from __future__ import annotations

import collections
import math
import re
import unicodedata
from dataclasses import dataclass, field

import pymupdf as pdf

FLAGS = pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES & ~pdf.TEXT_PRESERVE_LIGATURES
CAPTION = re.compile(r"^(?:Fig(?:ure)?s?\.?|Table|Scheme|Algorithm|Plate)\s*(?:S?\d+[a-z]?|[IVXLCDM]+)\s*(?:[.:\-|–—)]|\s)", re.I)
SECTION = re.compile(r"^(?:(?:\d+(?:\.\d+)*\.?|[IVX]+\.?)\s+)?(?:abstract|summary|introduction|keywords?|index terms|background|related work|results?|discussion|conclusions?|methods?|materials and methods|methodology|experiments?|limitations?|references|bibliography|acknowledg(?:e)?ments?|appendix(?: [A-Z])?|further work|implementation|evaluation|future work)[:.]?$", re.I)
REFERENCE = re.compile(r"^(?:[0-9.IVX]+\s+)?(?:References|Bibliography|Works Cited|Literature Cited)\s*[.:]?$", re.I)
CJK = re.compile(r"[\u3400-\u9fff]")
MATH = re.compile(r"[∆∇∂∏∑∫∈∉√∞≤≥≈≠±×÷⊕∗→⇔∧∨∥∥∩∪⊂⊆α-ωΑ-Ω=^_{}+<>∼−]")
WORD = re.compile(r"[A-Za-z]{3,}")
PAGE_NO = re.compile(r"^(?:page\s*)?[\s|·\-—–]*(?:\d{1,5}|[ivx]+)(?:\s*(?:/|of)\s*\d+)?[\s|·\-—–]*$", re.I)
PREFIXES = {"pre", "post", "well", "self", "multi", "non", "cross", "domain", "zero",
            "one", "few", "fine", "high", "low", "real", "large", "end", "state", "two",
            "long", "short", "out", "semi", "task",
            "machine", "document", "language", "open", "sub", "mid", "full", "user"}
FIX_LIGATURES = str.maketrans({"ﬀ":"ff","ﬁ":"fi","ﬂ":"fl","ﬃ":"ffi","ﬄ":"ffl","ﬅ":"st","ﬆ":"st",
                                "\u00ad":"", "\u200b":"", "\ufeff":"", "\u00a0":" ", "\u2010":"-"})


def clean(text):
    text = unicodedata.normalize("NFC", text.translate(FIX_LIGATURES))
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)).strip()


def join_line(a, b):
    """Join a physical line ending, distinguishing broken words from compound adjectives."""
    if not a or not b:
        return a + b
    if re.search(r"(?:https?://|www\.)\S*[-./_]$", a):
        return a + b
    if a.endswith("-") and b[0].isalpha():
        before = re.search(r"([A-Za-z]+)-$", a)
        if (before and len(before[1]) > 1 and not before[1].isupper() and b[0].islower()
                and before[1].lower() not in PREFIXES and not re.match(r"(based|level|specific|to|of|the|free|like|aware|wise|scale|shot|tuned|tuning|oriented|driven)\b", b)):
            return a[:-1] + b
        return a + b
    if a[-1] in "([/{–—" or b[0] in ",.;:!?)]}/" or (CJK.search(a[-1]) and CJK.search(b[0])):
        return a + b
    return a + " " + b


def union(boxes):
    boxes = list(boxes)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def within(box, area):
    x, y = (box[0]+box[2])/2, (box[1]+box[3])/2
    return area[0]-1 <= x <= area[2]+1 and area[1]-1 <= y <= area[3]+1


def pct(box, w, h):
    return [round(max(0, min(100, v / (h if i % 2 else w) * 100)), 4) for i, v in enumerate(box)]


def display_box(page, box):
    return tuple(pdf.Rect(box) * page.rotation_matrix)


def font_mode(data):
    weights = collections.Counter()
    for block in data:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                size = round(span["size"]*2)/2
                if 6.5 <= size <= 22:
                    weights[size] += len("".join(WORD.findall(span["text"])))
    return weights.most_common(1)[0][0] if weights else 10.0


def infer_columns(data, w, base):
    left, right, full = 0, 0, 0
    for b in data:
        if not b.get("lines"):
            continue
        box = b["bbox"]
        total = sum(len(s["text"].strip()) for l in b["lines"] for s in l["spans"] if s["size"] >= base*.83)
        if total < 35 or box[2] - box[0] < w*.17:
            continue
        if box[2] <= w*.511:
            left += total
        elif box[0] >= w*.489:
            right += total
        else:
            full += total
    return 2 if min(left, right) >= 85 and (left+right) > full*.60 else 1


@dataclass
class Block:
    text: str
    box: tuple
    size: float
    bold: bool = False
    rows: int = 1
    kind: str = ""
    extra: list = field(default_factory=list)
    col: int = 0
    raw_count: int = 0


def merge_spans(spans):
    prev = None
    line = ""
    for s in spans:
        v = s["text"]
        if not v:
            continue
        if prev and line and not line.endswith(" ") and not v.startswith(" "):
            gap = s["bbox"][0] - prev["bbox"][2]
            if gap > max(1.1, .15*min(s["size"], prev["size"])) and v[0] not in ".,;:)]" and line[-1] not in "([":
                line += " "
        line += v
        prev = s
    return clean(line)


COVER_LABEL = re.compile(r"^(?:manuscript (?:number|id)|article type|keywords?|abstract)\s*[:：]", re.I)
COVER_NUMBER = re.compile(r"^manuscript (?:number|id)\s*[:：]", re.I)


def manuscript_cover(data, width):
    """Editorial cover sheets often place prose in the right cell of a metadata grid."""
    spans = [span for block in data for line in block.get("lines", [])
             for span in line["spans"] if span["text"].strip()]
    labels = [s for s in spans if COVER_LABEL.match(s["text"].strip())]
    if not any(COVER_NUMBER.match(s["text"].strip()) for s in labels):
        return None
    if not any(s["text"].strip().lower().startswith("abstract") for s in labels):
        return None
    candidates = []
    for label in labels:
        x, _, right, _ = label["bbox"]
        for s in spans:
            left = s["bbox"][0]
            if (abs(s["origin"][1]-label["origin"][1]) < 2
                    and left-right > .025*width and .14*width < left-x < .58*width):
                candidates.append(left)
    if not candidates:
        return None
    return (min(s["bbox"][1] for s in labels), min(candidates) - .5)


def block_rows(b, two, w, cover=None):
    # Some PDF generators emit several independent "lines" on the same baseline.
    pieces = []
    for l in b.get("lines", []):
        if abs(l["dir"][0]) < .75:
            continue
        spans = [s for s in l["spans"] if s["text"] and s["size"] > 0]
        if not spans:
            continue
        main = max(spans, key=lambda s: len(s["text"].strip())*max(s["size"], 1))
        pieces.append((main["origin"][1], l["bbox"][0], main["size"], spans))
    rows = []
    for y, x, size, spans in sorted(pieces, key=lambda t:(t[0], t[1])):
        if rows and abs(y-rows[-1][0]) < max(size*.36, 1.7):
            rows[-1][1].extend(spans)
        else:
            rows.append((y, spans.copy()))
    separated = {0:[], 1:[], 2:[]}
    for y, spans in rows:
        spans.sort(key=lambda s:s["bbox"][0])
        groups = {0:spans}
        if cover and y >= cover[0]:
            left = [s for s in spans if s["bbox"][0] < cover[1]]
            right = [s for s in spans if s["bbox"][0] >= cover[1]]
            groups = {k: group for k, group in ((1,left),(2,right)) if group}
        elif two and spans[0]["bbox"][0] < w*.45 and spans[-1]["bbox"][2] > w*.55:
            for k in range(1, len(spans)):
                if spans[k-1]["bbox"][2] <= w*.495 and spans[k]["bbox"][0] >= w*.505 and spans[k]["bbox"][0]-spans[k-1]["bbox"][2] > w*.021:
                    groups = {1:spans[:k], 2:spans[k:]}
                    break
        for side, row in groups.items():
            t = merge_spans(row)
            if not t:
                continue
            box = union(s["bbox"] for s in row)
            separated[side].append((y, t, box, row))
    for entries in separated.values():
        if not entries:
            continue
        run = []
        for row in entries:
            if run:
                last = run[-1]
                size = max(s["size"] for s in row[3])
                # A large vertical break or a new indented sentence often indicates a new paragraph.
                if (row[0]-last[0] > max(4, size*1.83) or
                    (len(run)>1 and row[2][0]-min(e[2][0] for e in run)>size*.8
                     and re.search(r"[.!?]\s*$",last[1]) and re.match("[A-Z]",row[1]))):
                    yield make_block(run)
                    run = []
            run.append(row)
        if run:
            yield make_block(run)


def make_block(rows):
    text, spans = "", []
    for y, t, box, row in rows:
        text = join_line(text, t)
        spans.extend(row)
    sizes = collections.Counter()
    bold, n = 0, 0
    for sp in spans:
        k = len(sp["text"].strip())
        sizes[round(sp["size"],1)] += k
        n += k
        if sp["flags"] & 16 or re.search(r"(?:bold|[-+]bd|semibold)", sp["font"], re.I):
            bold += k
    return Block(text, union(r[2] for r in rows), sizes.most_common(1)[0][0], bold > n*.62, len(rows),
                 raw_count=n)


def art_regions(page, w, h, entries, base):
    """Use image bounds, enclosure paths and ruling lines to keep figures and tables intact."""
    boxes = []
    for img in page.get_image_info():
        x, y, r, b = img["bbox"]
        if r-x > w*.13 and b-y > 24 and (r-x)*(b-y) < w*h*.72:
            boxes.append(((x,y,r,b),"figure"))
    paths = page.get_cdrawings()
    lines = collections.defaultdict(list)
    for d in paths:
        if "rect" not in d:
            continue
        x,y,r,b = d["rect"]
        if (r-x < w*.23 or r-x > w*.96 or y < h*.04 or y>h*.955):
            continue
        if abs(b-y)<2:
            lines[(round(x/6),round(r/6))].append((x,y,r,b))
        elif b-y > 42 and b-y < .66*h:
            # Avoid treating a background, shaded abstract or text panel as a figure.
            inside = [e for e in entries if within(e.box, (x,y,r,b))]
            if not any(e.size>.85*base and len(e.text)>115 for e in inside):
                boxes.append(((x,y,r,b), "figure"))
    for ls in lines.values():
        ls.sort(key=lambda r:r[1])
        if len(ls) < 3:
            continue
        chunk = []
        for j, row in enumerate(ls):
            chunk.append(row)
            nxt = ls[j+1] if j+1<len(ls) else None
            if nxt and nxt[1]-row[1] < 160 and not any(
                e.box[1]>=row[1] and e.box[3]<=nxt[1] and within(e.box,(row[0],row[1],row[2],nxt[1]))
                and (CAPTION.match(e.text) or (len(e.text)>110 and e.size>=base*.90 and
                     e.box[2]-e.box[0] > .74*(row[2]-row[0]))) for e in entries):
                continue
            if len(chunk)>=3 and chunk[-1][1]-chunk[0][1]>14:
                boxes.append((union(chunk), "table"))
            chunk = []
    result = []
    for box, kind in sorted(boxes, key=lambda v:v[0][1]):
        # Overlapping/vector subfigures in one visual area should produce a single crop.
        i=0
        while i<len(result):
            other, old = result[i]
            dx = min(box[2],other[2])-max(box[0],other[0])
            dy = min(box[3],other[3])-max(box[1],other[1])
            if dx >= -3 and dy >= -3 and (dx>8 or dy>8):
                box = union([box,other])
                kind = "figure" if "figure" in (kind,old) else "table"
                result.pop(i)
                i = 0
            else:
                i += 1
        result.append((box,kind))
    return [Block("",(max(0,x-1.8),max(0,y-1.8),min(w,r+1.8),min(h,b+1.8)),base,kind=kind)
            for (x,y,r,b),kind in result if b-y < .82*h]


def table_regions(page, width, height, entries, base):
    """Use rules and repeated column gaps before neighboring text can be joined."""
    if page.rotation:
        return []
    horizontal, vertical = collections.defaultdict(list), []
    for path in page.get_cdrawings():
        segments = []
        for item in path['items']:
            if item[0] == 'l':
                segments.append((*item[1], *item[2]))
            elif item[0] == 're':
                x,y,r,b = item[1]
                segments.extend(((x,y,r,y),(x,b,r,b),(x,y,x,b),(r,y,r,b)))
        for x,y,r,b in segments:
            x,r = sorted((x,r))
            y,b = sorted((y,b))
            if b-y <= .7 and r-x > 8:
                horizontal[round((y+b)/2,1)].append((x,r))
            elif r-x <= .7 and b-y > 8:
                vertical.append((round((x+r)/2,1),y,b))
    groups = collections.defaultdict(list)
    for y, intervals in horizontal.items():
        merged = []
        for x,r in sorted(intervals):
            if merged and x <= merged[-1][1] + 2:
                merged[-1][1] = max(r,merged[-1][1])
            else:
                merged.append([x,r])
        for x,r in merged:
            if r-x >= width*.22 and 15 <= y <= height-12:
                groups[(round(x/6),round(r/6))].append((x,y,r))
    candidates = []
    for rules in groups.values():
        band = []
        for rule in sorted(rules,key=lambda x:x[1]):
            if band and rule[1]-band[-1][1] > max(155,height*.34):
                if len(band)>=3:
                    candidates.append(band)
                band = []
            if not band or rule[1]-band[-1][1] >= 4:
                band.append(rule)
        if len(band)>=3:
            candidates.append(band)
    result = []
    for band in sorted(candidates,key=lambda rules:len(rules),reverse=True):
        left,top,right = band[0]
        bottom = band[-1][1]
        box = (left,top,right,bottom)
        if any(within(box,other) and within(other,box) for other,_ in result):
            continue
        content = [e for e in entries if within(e.box,box)]
        if len(content)<2 or any(CAPTION.match(e.text) or e.kind == "formula" for e in content):
            continue
        words = page.get_text("words",clip=pdf.Rect(box)+(-.5,-.5,.5,.5))
        if len(words)<6:
            continue
        rules_x = sorted({x for x,y,b in vertical
                          if left+5 < x < right-5 and min(b,bottom)-max(top,y) > 10})
        if rules_x:
            cuts = rules_x
        else:
            # Shared blank gutters in a booktabs table give the true column breaks.
            occupied = []
            for x,_,r,*_ in sorted(words):
                if occupied and x <= occupied[-1][1]+.5:
                    occupied[-1][1] = max(r,occupied[-1][1])
                else:
                    occupied.append([x,r])
            cuts = [(a[1]+b[0])/2 for a,b in zip(occupied,occupied[1:])
                    if b[0]-a[1] >= max(6,base*.67)]
            if len(cuts)<2:
                # Border-only structures with prose crossing the width are unreliable.
                if len(cuts)==1 and len(band)>=4:
                    result.append((box,None))
                continue
        xs = [left,*cuts,right]
        if len(xs)>15 or any(b-a<6 for a,b in zip(xs,xs[1:])):
            result.append((box,None))
            continue
        y_rules = [y for _,y,_ in band]
        ys = [top]
        for y,b in zip(y_rules,y_rules[1:]):
            if not rules_x:
                # Booktabs often draw only top, header and bottom rules. Additional
                # row boundaries are safe when each baseline spans multiple columns.
                lines = collections.defaultdict(set)
                for x,t,r,z,*_ in words:
                    cy = (t+z)/2
                    if y < cy < b:
                        lines[round(cy/2)*2].add(sum((x+r)/2>cut for cut in cuts))
                baselines = sorted(lines)
                if len(baselines)>1 and all(len(lines[line])>=2 for line in baselines):
                    ys.extend((a+c)/2 for a,c in zip(baselines,baselines[1:]))
                elif len(baselines)>1 and b-y>max(25,base*2.5):
                    ys = []
                    break
            ys.append(b)
        if not ys or (len(xs)-1)*(len(ys)-1)>300:
            result.append((box,None))
            continue
        cells = []
        used = 0
        for row,(y,b) in enumerate(zip(ys,ys[1:]),1):
            for col,(x,r) in enumerate(zip(xs,xs[1:]),1):
                inner = (x+1,y+.35,r-1,b-.35)
                if inner[2] <= inner[0] or inner[3] <= inner[1]:
                    continue
                text = ''
                for line in page.get_textbox((x,y,r,b)).splitlines():
                    text = join_line(text,clean(line))
                used += bool(text)
                cells.append((inner,text,col,col+1,row,row+1))
        if used >= max(3,len(xs)-1):
            result.append((box,(xs,ys,cells)))
    return result


def math_line(text):
    symbolic = len(MATH.findall(text))
    words = len(WORD.findall(text))
    if words >= 10 or len(text)>205:
        return False
    return bool((symbolic >= 2 and words<=4) or (words<=2 and "=" in text)
                or (words<=4 and re.search(r"\(\d+[a-z]?\)$", text) and symbolic))


def classify(e, page_index, w, h, base):
    t, (x,y,r,b), s = e.text,e.box,e.size
    if e.kind:
        return e.kind
    if not t or r<=0 or b<=0 or x>=w or y>=h:
        return "skip"
    if ((y>h*.90 or b<h*.10) and PAGE_NO.fullmatch(t)) or (y>h*.941 and s<=base*.94 and len(t)<190):
        return "skip"
    if b < h*.07 and s < 1.09*base and len(t)<110:
        return "skip"
    if re.match(r"(?:arXiv:|doi:|https?://|www\.)",t,re.I) or re.search(r"[\w.%-]+@[\w.-]+",t):
        return "keep" if len(t)<450 else "body"
    if CAPTION.match(t) and len(t)<1000 and (e.rows<6 or s<base) and not re.match(
        r"^(?:Fig(?:ure)?s?\.?|Table|Scheme|Algorithm)\s*\w+\s+(?:shows?|lists?|summari[sz]es?|reports?|provides?|compares?|presents?|illustrates?|depicts?|describes?|gives?|contains?|demonstrates?|is|are|was|were|can|also)\b",t,re.I):
        return "caption"
    if SECTION.fullmatch(t):
        return "section"
    if page_index==0 and y<h*.31 and s>=base*1.24 and len(t)<400:
        return "title"
    if math_line(t):
        return "formula"
    if len(t)<140 and e.rows<=3 and (s>=base*1.12 or (e.bold and s>=base*.92)
        or re.match(r"^(?:\d+(?:\.\d+)+|[IVX]{1,6}\.)\s+[A-Z]",t)):
        return "section"
    if not WORD.search(t) or (len(CJK.findall(t)) > max(2, len(WORD.findall(t))*2)):
        return "keep"
    if (s < .755*base and len(t)<95) or e.raw_count>len(t)*1.6+2:
        return "small"
    if len(t)<4 or (len(t)<32 and not re.search(r"[a-z]{2,}", t) and not e.bold):
        return "keep"
    return "body"


def order_entries(entries, columns, w):
    if columns==1:
        return sorted(entries,key=lambda e:(round(e.box[1]/3),e.box[0]))
    full, rest = [], []
    for e in entries:
        x,y,r,b = e.box
        if (x < w*.485 and r>w*.515 or e.kind=="title" or
               x < .50*w and r>.50*w and abs((x+r)/2-.5*w)<.13*w):
            full.append(e)
        else:
            e.col = 1 if (x+r)/2 < w/2 else 2
            rest.append(e)
    answer = []
    def append_cols(group):
        answer.extend(sorted(group,key=lambda e:(e.col,round(e.box[1]/3),e.box[0])))
    for item in sorted(full, key=lambda e:e.box[1]):
        above = [e for e in rest if (e.box[1]+e.box[3])*.5 < item.box[1]+1]
        rest = [e for e in rest if (e.box[1]+e.box[3])*.5 >= item.box[1]+1]
        append_cols(above)
        answer.append(item)
    append_cols(rest)
    return answer


def combine(entries, w, base):
    result = []
    for e in entries:
        if result:
            last = result[-1]
            gap = e.box[1]-last.box[3]
            if last.col==e.col and -base*1.6<gap<base*.85 and last.kind==e.kind=="title" and abs(last.size-e.size)<2:
                last.text=join_line(last.text,e.text)
                last.box=union((last.box,e.box))
                continue
            if (last.col==e.col and last.kind==e.kind=="body" and len(last.text)<2200
                and abs(last.size-e.size)<1.1 and -base*.44<=gap<=base*.42
                and abs(last.box[0]-e.box[0])<base*1.5 and not re.search(r'[.!?:;”"]$',last.text)
                and not re.match(r"^([•●\-]|\(\d+\)|\d+\.)\s",e.text)):
                last.text = join_line(last.text,e.text)
                last.box = union((last.box,e.box))
                last.rows+=e.rows
                continue
            if (e.kind in ("small","keep","formula") and last.kind==e.kind and e.col==last.col
                    and -base*2.5<=gap<base*1.1 and (e.kind!="keep" or len(last.text)<350)):
                last.text+="\n"+e.text
                last.box=union([last.box,e.box])
                continue
        result.append(e)
    # Rejoin a sentence broken at the end of the left column, skipping floating captions.
    left = [e for e in result if e.col==1 and e.kind in ("body","section") and e.size>=.91*base]
    right = [e for e in result if e.col==2 and e.kind in ("body","section") and e.size>=.91*base]
    if left and right:
        a,b=left[-1],right[0]
        if (a.kind==b.kind=="body" and a.box[1]>b.box[1] and len(a.text)+len(b.text)<3600 and
             not re.search(r'[.!?:;”"]$',a.text) and not b.text.startswith(("•","●"))):
            a.text=join_line(a.text,b.text)
            a.extra.append(b.box)
            result.remove(b)
    return result


def analyze(page, mode="auto", ocr_lines=None, references=False, *, structured_tables=True):
    width, height = page.rect.width, page.rect.height
    if min(width,height)<=0 or not math.isfinite(width+height):
        raise ValueError("这页的尺寸异常。")
    if ocr_lines is None:
        w,h = page.cropbox.width,page.cropbox.height
        data = page.get_text("dict", flags=FLAGS)["blocks"]
    else:
        w,h = width,height
        data = ocr_lines
    base = font_mode(data)
    columns = {"one":1,"two":2}.get(mode) or infer_columns(data,w,base)
    cover = manuscript_cover(data, w) if page.number == 0 and ocr_lines is None else None
    if cover and mode == "auto":
        columns = 1
    entries = [e for block in data if block.get("type",0)==0 for e in block_rows(block, columns==2, w, cover)]
    if len(entries)>5000:
        raise ValueError("此页含过多零散字形，请改用“识别本页”。")
    areas = [] if ocr_lines is not None else art_regions(page,w,h,entries,base)
    grids = {}
    if structured_tables and ocr_lines is None and not cover:
        for box,grid in table_regions(page,w,h,entries,base):
            area = pdf.Rect(box)
            if any((area & pdf.Rect(existing)).get_area() > .65*area.get_area() for existing in grids):
                continue
            areas = [a for a in areas if not within(a.box, box) and not within(box, a.box)]
            areas.append(Block("",box,base,kind="table-grid" if grid else "table"))
            grids[box] = grid
    if cover:
        areas = [region for region in areas if region.kind != "table" or region.box[3] < cover[0]]
    if areas:
        available = [e for e in entries if not any(within(e.box,a.box) for a in areas)]
        size_weights = collections.Counter()
        for e in available:
            if 6.5 <= e.size <= 20:
                size_weights[round(e.size*2)/2] += len(e.text)
        if size_weights and sum(size_weights.values())>380:
            base=size_weights.most_common(1)[0][0]
        if mode=="auto" and not cover and any(a.box[2]-a.box[0]>.60*w for a in areas):
            columns=infer_columns([b for b in data if not any(within(b["bbox"],a.box) for a in areas)],w,base)
    kept = []
    for e in entries:
        if any(within(e.box,a.box) for a in areas):
            continue
        e.kind = classify(e,page.number,w,h,base)
        if ocr_lines is not None and e.kind in ('keep','small') and not CJK.search(e.text):
            if sum(c.isalpha() and not c.isascii() for c in e.text) >= 3:
                e.kind = 'body'
        if cover:
            if e.box[3] < cover[0] and e.bold and e.size >= base and WORD.search(e.text):
                e.kind = "title"
            elif e.box[1] >= cover[0] - 2 and e.box[2] < cover[1] and COVER_LABEL.fullmatch(e.text):
                e.kind = "section"
        if e.kind!="skip":
            kept.append(e)
    if page.number==0 and not cover:
        titles = [e for e in kept if e.kind=="title"]
        if titles:
            title_size = max(e.size for e in titles)
            end_title = max(e.box[3] for e in titles if e.size>=title_size*.94)
            cut = min((e.box[1] for e in kept if re.fullmatch(r"(?:abstract|summary)[.:]?",e.text,re.I)),default=0)
            for e in kept:
                if e.box[1] >= end_title-1.5 and e.box[3] < (cut or min(.32*h,end_title+100))+2 and e.kind not in ("caption","formula"):
                    if (cut and e.box[1] < cut and len(e.text)<650) or (
                        not cut and (e.kind=="title" or len(e.text)<130 and not SECTION.fullmatch(e.text)
                                     and (re.search(r"@|university|institute|department|laboratory",e.text,re.I) or e.text.count(',')>=2))):
                        e.kind="keep"
    ordered = order_entries(kept+areas,columns,w)
    items = combine(ordered,w,base)
    result = []
    for e in items:
        if e.kind == "table-grid":
            xs,ys,cells = grids[e.box]
            extent = pct(display_box(page,e.box),width,height)
            identity = f"{page.number+1}:{len(result)}"
            widths = [round((r-x)/(xs[-1]-xs[0]),5) for x,r in zip(xs,xs[1:])]
            for box,text,col,col_end,row,row_end in cells:
                result.append({"id":len(result), "pt":round(base,2), "kind":"table_cell",
                               "text":text, "boxes":[pct(display_box(page,box),width,height)],
                               "can":bool(WORD.search(text) and re.search(r"[a-z]{2}",text)
                                          and (" " in text or not re.search(r"[-_0-9]",text))),
                               "grid":{"id":identity, "bounds":extent,"widths":widths,
                                       "col":col,"colEnd":col_end,"row":row,"rowEnd":row_end}})
            continue
        if REFERENCE.fullmatch(e.text):
            references = True
        elif e.kind=="section" and re.match(r"^(?:Appendix|Supplement|[A-Z](?:\.\d+)*\s+[A-Z])",e.text,re.I if e.text.lower().startswith(("appendix","supplement")) else 0):
            references = False
        elif references and e.kind in ("body","small","section"):
            e.kind = "keep"
        if e.kind=="small":
            e.kind="table" if "\n" in e.text else "keep"
        if not e.text and e.kind not in ("table","figure"):
            continue
        boxes = [pct(display_box(page,b) if ocr_lines is None else b,width,height) for b in [e.box]+e.extra]
        if any(b[2]<=b[0] or b[3]<=b[1] for b in boxes):
            continue
        result.append({"id":len(result), "pt":round(e.size,2), "kind":e.kind,"text":e.text,"boxes":boxes,
                       "can":e.kind in ("title","section","body","caption")})
    return {"page":page.number+1,"width":round(width,3),"height":round(height,3),
            "columns":columns,"ocr":ocr_lines is not None, "blocks":result, "references":references,
            "structured_tables":bool(grids),
            "scanned":not any(len(WORD.findall(b["text"]))>=2 or CJK.search(b["text"]) for b in result)}


def render(page, target_width=1600, *, jpeg=False):
    w,h = page.rect.width, page.rect.height
    if min(w,h)<=0 or max(w,h)/min(w,h)>35:
        raise ValueError("这一页的长宽比异常。")
    scale = min(target_width/w, 4500/max(w,h), math.sqrt(10500000/(w*h)))
    pix = page.get_pixmap(matrix=pdf.Matrix(scale,scale),alpha=False,colorspace=pdf.csRGB)
    return pix.tobytes("jpeg",jpg_quality=91) if jpeg else pix.tobytes("png")
