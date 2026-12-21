"""Use the preinstalled Windows OCR engine on a single page, on explicit user request."""
from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
from pathlib import Path

from layout import render, union, SECTION
from providers import ReaderError


def windows_ocr(args, png=b""):
    exe=Path(os.environ.get("WINDIR",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    if not exe.is_file():
        raise ReaderError("此功能需要 Windows 文字识别组件。")
    try:
        result=subprocess.run([str(exe),"-NoProfile","-NonInteractive","-File",str(Path(__file__).with_suffix(".ps1")),*args],
              input=png,capture_output=True,timeout=75,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if result.returncode==3:
            raise ReaderError("Windows 尚未安装所选语言的文字识别组件。")
        if result.returncode!=0:
            raise ReaderError("Windows OCR 无法启动，请检查语言识别组件与本机脚本权限。")
        return json.loads(result.stdout.decode("utf-8-sig"))
    except (OSError,ValueError,subprocess.TimeoutExpired):
        raise ReaderError("文字识别超时或结果为空，请重试。") from None


def languages():
    return windows_ocr(["-ListLanguages"])


def run_ocr(png, language="en-US"):
    if not isinstance(language,str) or not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,5}",language):
        raise ReaderError("请选择有效的 OCR 语言。")
    return windows_ocr(["-LanguageTag",language],png)


def join_ocr_words(text):
    script = r"[\u3040-\u30ff\u3400-\u9fff]"
    return re.sub(rf"(?<={script}) +(?={script})", "", text)


def read_region(page, bounds, language):
    from math import isfinite
    import pymupdf as pdf
    if (not isinstance(bounds,list) or len(bounds)!=4
            or any(type(v) not in (int,float) or not isfinite(v) or not 0<=v<=100 for v in bounds)):
        raise ReaderError("图片选区无效。")
    x,y,r,b = bounds
    rect = pdf.Rect(x*page.rect.width/100,y*page.rect.height/100,
                    r*page.rect.width/100,b*page.rect.height/100)
    if min(rect.width,rect.height)<2:
        raise ReaderError("图片选区太小，请扩大范围。")
    scale = min(5,2400/max(rect.width,rect.height))
    pixels = page.get_pixmap(matrix=pdf.Matrix(scale,scale),clip=rect,alpha=False)
    data = run_ocr(pixels.tobytes("png"),language)
    rows = []
    for line in data["lines"]:
        words = line["words"]
        if words and isinstance(words[0],str):
            words = [words]
        text, right, height = "", None, 0
        for word,x,y,r,b in words:
            if right is not None and x-right>max(18,height*1.5):
                rows.append(join_ocr_words(text))
                text = ""
            text = (text+" "+word).strip()
            right,height = r,b-y
        if text:
            rows.append(join_ocr_words(text))
    if not rows:
        raise ReaderError("选区内未识别到文字，请调整范围或识别语言。")
    return {"text":"\n".join(rows)[:12000]}


def ocr_records(data,w,h):
    sx=w/data["w"]
    sy=h/data["h"]
    lines=[]
    for item in data["lines"]:
        words=item["words"]
        if not words:
            continue
        if isinstance(words[0],str):
            words=[words]
        parts=[[]]
        for word in words:
            text,x,y,r,b=word
            box=(x*sx,y*sy,r*sx,b*sy)
            if not text.strip():
                continue
            if parts[-1] and box[0]-parts[-1][-1][1][2]>max(w*.018,(box[3]-box[1])*1.85):
                parts.append([])
            parts[-1].append((text,box))
        for part in parts:
            if not part:
                continue
            text=join_ocr_words(" ".join(t[0] for t in part))
            box=union(t[1] for t in part)
            size=statistics.median(t[1][3]-t[1][1] for t in part)*1.36
            lines.append((text,box,max(6,size)))
    if not lines:
        raise ReaderError("本页没有识别出可用的文字。图片或纯公式页可直接查看原图。")
    base=statistics.median(l[2] for l in lines)
    left=sum(len(t) for t,b,s in lines if b[2]<w*.51 and b[2]-b[0]>w*.17)
    right=sum(len(t) for t,b,s in lines if b[0]>w*.49 and b[2]-b[0]>w*.17)
    def column(box):
        if min(left,right)<125:
            return 0
        return 1 if box[2]<w*.51 else (2 if box[0]>w*.49 else 0)
    lines.sort(key=lambda l:(column(l[1]),l[1][1],l[1][0]))
    result=[]
    prev=None
    for t,box,s in lines:
        x,y,r,b=box
        size=round((base if abs(s-base)<.19*base else s),1)
        heading=bool(SECTION.fullmatch(t) or (s>base*1.27 and len(t)<100))
        sp={"text":t, "bbox":box, "origin":(x,b), "size":size,"font":"OCR","flags":16 if heading else 0}
        line={"bbox":box,"dir":(1,0),"spans":[sp]}
        merge=False
        if prev:
            pt,pbox,ps,ph=prev
            merge=(column(pbox)==column(box) and not heading and not ph and
                   -base*.28<y-pbox[3]<base*.82 and abs(x-pbox[0])<base*2.5 and
                   abs(size-ps)<.26*base and not (re.search(r"[.!?]$",pt) and x>pbox[0]+base*.55))
        if merge:
            result[-1]["lines"].append(line)
            result[-1]["bbox"]=union((result[-1]["bbox"],box))
        else:
            result.append({"type":0,"bbox":box,"lines":[line]})
        prev=t,box,size,heading
    return result


def recognize(page, language="en-US"):
    png=render(page,1980)
    data=run_ocr(png,language)
    return ocr_records(data,page.rect.width,page.rect.height)
