"""Build editable Word pages from PDF reading blocks and preserve non-text regions."""
from __future__ import annotations

from html import escape
from io import BytesIO
from statistics import median
from zipfile import ZIP_DEFLATED, ZipFile

from layout import pdf

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
PICTURE = "http://schemas.openxmlformats.org/drawingml/2006/picture"
HEADER = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
DRAWING = "http://schemas.openxmlformats.org/drawingml/2006/main"


def para(text="", size=11, bold=False, align="left"):
    clean = "".join(c if ord(c) >= 32 and ord(c) not in (0xfffe, 0xffff) else " " for c in str(text))
    style = ("<w:b/>" if bold else "") + f'<w:sz w:val="{int(size * 2)}"/>'
    return (f'<w:p><w:pPr><w:spacing w:after="100"/><w:jc w:val="{align}"/></w:pPr>'
            f'<w:r><w:rPr>{style}</w:rPr><w:t xml:space="preserve">{escape(clean)}</w:t></w:r></w:p>')


def table(rows, widths, ruled=True):
    marks = ("top", "left", "bottom", "right", "insideH", "insideV")
    borders = "".join(f'<w:{edge} w:val="single" w:sz="4" w:color="A0A0A0"/>' for edge in marks) if ruled else ""
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
    result = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/>'
              f'<w:tblBorders>{borders}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{grid}</w:tblGrid>']
    for row in rows:
        result.append("<w:tr>")
        for cell, width in zip(row, widths):
            result.append(f'<w:tc><w:tcPr><w:tcW w:type="dxa" w:w="{width}"/></w:tcPr>{cell}</w:tc>')
        result.append("</w:tr>")
    return "".join(result) + "</w:tbl>"


def read_grid(page, rect):
    """Infer a regular grid only when both row counts and column alignments agree."""
    if page.rotation:
        return None
    words = page.get_text("words", clip=rect)
    if len(words) < 4:
        return None
    height = median(word[3] - word[1] for word in words)
    rows = []
    for word in sorted(words, key=lambda w: ((w[1]+w[3])/2, w[0])):
        center = (word[1]+word[3])/2
        if not rows or abs(rows[-1][0] - center) > max(2, height*.55):
            rows.append((center,[word]))
        else:
            rows[-1][1].append(word)
    grid = []
    gap = max(8, height*.92)
    for _, words in rows:
        cells = []
        end = float("-inf")
        for word in sorted(words,key=lambda w:w[0]):
            if word[0]-end > gap:
                cells.append([word[0],word[2],word[4]])
            else:
                cells[-1][1] = word[2]
                cells[-1][2] += " "+word[4]
            end = word[2]
        grid.append(cells)
    count = len(grid[0])
    if len(grid)<2 or not 2<=count<=16 or any(len(row)!=count for row in grid):
        return None
    for col in zip(*grid):
        lefts = [cell[0] for cell in col]
        rights = [cell[1] for cell in col]
        centers = [(l+r)/2 for l,r in zip(lefts,rights)]
        if min(max(points)-min(points) for points in (lefts,rights,centers)) > max(12,height*1.15):
            return None
    return [[cell[2] for cell in row] for row in grid]


class Writer:
    def __init__(self):
        self.media = []

    def picture(self, page, rect, max_width):
        scale = min(1.65, 1800 / max(1, rect.width, rect.height))
        pix = page.get_pixmap(matrix=pdf.Matrix(scale,scale), clip=rect, alpha=False)
        if not pix.width or not pix.height:
            return para()
        self.media.append(pix.tobytes("jpeg"))
        i = len(self.media)
        width = int(min(max_width/20, rect.width, 620)*12700)
        height = int(width*pix.height/pix.width)
        dimensions = f'cx="{width}" cy="{height}"'
        return (f'<w:p><w:r><w:drawing><wp:inline><wp:extent {dimensions}/>'
                f'<wp:docPr id="{i}" name="PDF region {i}"/><a:graphic><a:graphicData uri="{PICTURE}">'
                f'<pic:pic><pic:nvPicPr><pic:cNvPr id="{i}" name="region-{i}"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="rId{i}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext {dimensions}/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
                '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')

    def block(self, page, entry, width):
        kind = entry["kind"]
        if kind == "table_grid":
            cells = entry["cells"]
            widths = [round(w*width) for w in cells[0]["grid"]["widths"]]
            rows = {}
            for cell in cells:
                grid = cell["grid"]
                rows.setdefault(grid["row"], [para()] * len(widths))
                rows[grid["row"]][grid["col"]-1] = para(cell.get("zh") or cell["text"],9,grid["row"]==1)
            return table([rows[key] for key in sorted(rows)],widths)
        if kind in ("figure","table","formula"):
            x,y,r,b = entry["boxes"][0]
            rect = pdf.Rect(x*page.rect.width/100,y*page.rect.height/100,
                            r*page.rect.width/100,b*page.rect.height/100)
            if kind == "table":
                cells = read_grid(page, rect)
                if cells:
                    rows = [[para(cell,9,idx==0) for cell in row] for idx,row in enumerate(cells)]
                    return table(rows,[width//len(rows[0])]*len(rows[0]))
            return self.picture(page,rect,width)
        size = 17 if kind=="title" else 12 if kind=="section" else 9 if kind in ("caption","keep") else 11
        return para(entry.get("zh") or entry["text"],size,kind in ("title","section"),"center" if kind=="title" else "left")

    def page(self, page, info, width):
        blocks, grids = [], {}
        for entry in info["blocks"]:
            grid = entry.get("grid")
            if not grid:
                blocks.append(entry)
                continue
            if grid["id"] not in grids:
                cells = grids[grid["id"]] = []
                blocks.append({"kind":"table_grid","cells":cells,"boxes":[grid["bounds"]]})
            grids[grid["id"]].append(entry)
        if not blocks:
            return self.picture(page,page.rect,width)
        if info["columns"] != 2:
            return "".join(self.block(page,b,width) for b in blocks)
        result, left, right = [], [], []
        half = width//2
        def finish_columns():
            if left or right:
                result.append(table([["".join(left)+para(),"".join(right)+para()]],[half,half],ruled=False))
                left.clear()
                right.clear()
        for block in blocks:
            x,_,r,_ = block["boxes"][0]
            if x < 47 and r > 53:
                finish_columns()
                result.append(self.block(page,block,width))
            else:
                (left if x+r<100 else right).append(self.block(page,block,half-200))
        finish_columns()
        return "".join(result)

    def write(self, source, pages):
        first = source[0].rect
        width = round(max(360,min(900,first.width))*20)
        height = round(max(480,min(1200,first.height))*20)
        body = ['<w:p><w:r><w:br w:type="page"/></w:r></w:p>'.join(
            self.page(source[n-1],p,width-1600) for n,p in enumerate(pages,1))]
        body.append(f'<w:sectPr><w:pgSz w:w="{width}" w:h="{height}"/><w:pgMar w:top="720"'
                    ' w:bottom="720" w:left="800" w:right="800" w:header="400" w:footer="400" w:gutter="0"/></w:sectPr>')
        document = (f'{HEADER}<w:document xmlns:w="{W}" xmlns:r="{R}" '
                    f'xmlns:wp="{DRAWING.rsplit("/",1)[0]}/wordprocessingDrawing" '
                    f'xmlns:a="{DRAWING}" xmlns:pic="{PICTURE}"><w:body>'
                    + "".join(body) + '</w:body></w:document>')
        types = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                 '<Default Extension="xml" ContentType="application/xml"/>'
                 '<Default Extension="jpeg" ContentType="image/jpeg"/>'
                 '<Override PartName="/word/document.xml" '
                 'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                 '</Types>')
        out = BytesIO()
        with ZipFile(out,"w",ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml",HEADER+types)
            z.writestr("_rels/.rels",f'{HEADER}<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>')
            links = [f'{HEADER}<Relationships xmlns="{REL}">']
            for i,data in enumerate(self.media,1):
                z.writestr(f"word/media/region-{i}.jpeg",data)
                links.append(f'<Relationship Id="rId{i}" Type="{R}/image" Target="media/region-{i}.jpeg"/>')
            z.writestr("word/_rels/document.xml.rels","".join(links)+"</Relationships>")
            z.writestr("word/document.xml",document)
        return out.getvalue()
