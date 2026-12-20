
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

def paragraph(target,r,b,t,scale):
    heading=b['kind'] in ('title','section')
    align='center' if abs((r.x0+r.x1)/2-target.rect.width*.5)<3 else 'left'
    size=b.get('pt') or (15 if heading else 10)
    size=min(size*scale,r.height*.89)
    css=('body{margin:0;padding:0;color:#111;font-family:serif;line-height:1.3;'
         'text-align:%s;font-size:%.2fpt;font-weight:%s}'%(align,size,'bold' if heading else 'normal'))
    safe=html.escape(t.strip()).replace('\n','<br>')
    safe=re.sub(r'[a-zA-Z0-9_./-]{20,}',lambda m:'&#8203;'.join(m.group()[i:i+10] for i in range(0,len(m.group()),10)),safe)
    target.draw_rect(r+(-1.1,-.25,1.1,.25),color=None,fill=(1,1,1),overlay=True)
    target.insert_htmlbox(r,safe,css=css,scale_low=0,overlay=True)

def build(doc,source,info,dual=False,scale=1):
    w,h=source.rect.width,source.rect.height
    dx=w+10 if dual else 0
    target=doc.new_page(width=w+dx,height=h)
    image=render(source,1950,jpeg=True)
    xref=target.insert_image(pdf.Rect(dx,0,dx+w,h),stream=image,keep_proportion=False)
    if dual:
        target.insert_image(pdf.Rect(0,0,w,h),xref=xref,keep_proportion=False)
        target.draw_rect(pdf.Rect(w,0,dx,h),fill=(.89,.91,.91),color=None)
    items=[]
    for b in info['blocks']:
        boxes=[pdf.Rect(dx+x*w/100,y*h/100,dx+r*w/100,z*h/100) for x,y,r,z in b['boxes']]
        items.extend((b,r) for r in boxes)
    for b in info['blocks']:
        if not b.get('zh') or b['kind'] in ('formula','table','figure'):continue
        boxes=[r for block,r in items if block is b]
        for r,t in zip(boxes,distribute(b['zh'],boxes)):
            if not t.strip() or min(r.width,r.height)<2:continue
            # Leave embedded charts, tables and equations intact when extraction overlaps them.
            if any(other['kind'] in ('formula','table','figure') and (r & area).get_area()>.12*min(r.get_area(),area.get_area()) for other,area in items):continue
            paragraph(target,r,b,t,scale)
    return target

def preview(source,info,scale):
    with pdf.open() as out:
        return render(build(out,source,info,scale=scale),1850,jpeg=True)

