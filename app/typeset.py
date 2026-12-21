
"""Overlay translated paragraphs on a rendered copy. No edits to the source document."""
import html
import re
import pymupdf as pdf
from layout import render

def distribute(text, boxes):
    weights=[max(0.01,r.get_area()) for r in boxes]
    for i,w in enumerate(weights[:-1]):
        target=round(len(text)*w/sum(weights[i:]))
        candidates=[m.end() for m in re.finditer(r'[。；！？、，：,\s]', text) if abs(m.end()-target)<=min(18,target*.25)]
        cut=min(candidates,key=lambda x:abs(x-target),default=target)
        yield text[:cut]
        text=text[cut:]
    yield text

def paragraph(target, rect, block, text, scale, center):
    heading = block['kind'] in ('title', 'section')
    align = 'center' if heading and abs((rect.x0 + rect.x1) / 2 - center) < 8 else 'left'
    size = block.get('pt') or (15 if heading else 10)
    size = min(size * scale, rect.height * .89)
    css = (
        'body{margin:0;padding:0;color:#111;font-family:sans-serif;line-height:1.16;'
        'text-align:%s;font-size:%.2fpt;font-weight:%s}'
        % (align, size, 'bold' if heading else 'normal')
    )
    # Break long identifiers before escaping, so entities stay intact.
    text = re.sub(r'[a-zA-Z0-9_./-]{20,}', lambda m: '\u200b'.join(
        m.group()[i:i + 10] for i in range(0, len(m.group()), 10)), text.strip())
    safe = html.escape(text).replace('\n', '<br>')
    minimum = min(1, max(.72, (8 if heading else 7) / max(1, size)))
    spare, _ = target.insert_htmlbox(rect, safe, css=css, scale_low=minimum)
    return spare >= 0


ARTWORK = {'formula', 'table', 'figure'}


def ruled_columns(page):
    """Find vertical rulings that bound a table cell in displayed coordinates."""
    columns = []
    for drawing in page.get_drawings():
        for item in drawing['items']:
            if item[0] == 'l':
                a, b = (point * page.rotation_matrix for point in item[1:3])
                if abs(a.x - b.x) <= .4 and abs(a.y - b.y) >= 6:
                    columns.append(((a.x + b.x) / 2, min(a.y, b.y), max(a.y, b.y)))
            elif item[0] == 're':
                rect = item[1] * page.rotation_matrix
                if rect.height >= 6:
                    columns.extend((x, rect.y0, rect.y1) for x in (rect.x0, rect.x1))
    return columns


def cell_text_box(rect, columns, obstacles):
    middle = (rect.y0 + rect.y1) / 2
    edges = [x for x, top, bottom in columns if top <= middle <= bottom]
    left = max((x for x in edges if x <= rect.x0), default=None)
    right = min((x for x in edges if x >= rect.x1), default=None)
    if left is None or right is None or rect.x0 - left > 22:
        return rect
    # Use the available cell width, stopping before another block on the same row.
    limit = min((other.x0 for other in obstacles if other.x0 >= rect.x1
                 and min(rect.y1, other.y1) > max(rect.y0, other.y0)), default=right)
    return pdf.Rect(rect.x0, rect.y0, max(rect.x1, min(right, limit) - 3), rect.y1)


def translated_page(source, info, scale):
    """Prepare the background and a positioned text layer without painting over the PDF."""
    width, height = source.rect.width, source.rect.height
    items = []
    for block in info['blocks']:
        boxes = [pdf.Rect(x * width / 100, y * height / 100,
                          r * width / 100, b * height / 100)
                 for x, y, r, b in block['boxes']]
        items.append((block, boxes))
    protected = [rect for block, boxes in items if block['kind'] in ARTWORK for rect in boxes]
    all_boxes = [rect for _, boxes in items for rect in boxes]
    columns = ruled_columns(source) if any(block.get('zh') for block, _ in items) else []
    with pdf.open() as background, pdf.open() as overlay:
        background.insert_pdf(source.parent, from_page=source.number, to_page=source.number)
        original = background[0]
        for block, boxes in items:
            if not block.get('zh') or block['kind'] in ARTWORK or not boxes:
                continue
            if any(min(rect.width, rect.height) < 2 or any(
                    (rect & art).get_area() > .12 * min(rect.get_area(), art.get_area())
                    for art in protected) for rect in boxes):
                continue
            source_boxes = [rect * original.derotation_matrix for rect in boxes]
            if not all(original.get_textbox(rect + (-.5, -.5, .5, .5)).strip() for rect in source_boxes):
                # Image-only pages have no PDF text to remove safely.
                continue
            text_boxes = [cell_text_box(rect, columns, all_boxes) for rect in boxes]
            layer = overlay.new_page(width=width, height=height)
            if not all(chunk.strip() and paragraph(layer, rect, block, chunk, scale, width / 2)
                       for rect, chunk in zip(text_boxes, distribute(block['zh'], text_boxes))):
                overlay.delete_page(layer.number)
                continue
            for rect in source_boxes:
                original.add_redact_annot(rect, fill=False, cross_out=False)
        if len(overlay):
            original.apply_redactions(images=0, graphics=0, text=0)
        image = render(original, 2800)
        # Page placement is performed before the temporary overlay document closes.
        flattened = overlay.tobytes(garbage=4, deflate=True) if len(overlay) else None
        return image, flattened


def build(doc, source, info, dual=False, scale=1):
    w, h = source.rect.width, source.rect.height
    dx = w + 10 if dual else 0
    target = doc.new_page(width=w + dx, height=h)
    frame = pdf.Rect(dx, 0, dx + w, h)
    if dual:
        target.insert_image(pdf.Rect(0, 0, w, h), stream=render(source, 2800), keep_proportion=False)
        target.draw_rect(pdf.Rect(w, 0, dx, h), fill=(.89,.91,.91), color=None)
    base, layer = translated_page(source, info, scale)
    target.insert_image(frame, stream=base, keep_proportion=False)
    if layer:
        with pdf.open(stream=layer, filetype='pdf') as overlay:
            for index in range(len(overlay)):
                target.show_pdf_page(frame, overlay, index)
    return target

def preview(source,info,scale):
    with pdf.open() as out:
        return render(build(out,source,info,scale=scale),2800)
