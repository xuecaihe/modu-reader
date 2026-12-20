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


def run_ocr(png):
    exe=Path(os.environ.get("WINDIR",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    if not exe.is_file():
        raise ReaderError("此功能需要 Windows 自带的英文 OCR。请先为扫描件添加文字层。")
    try:
        result=subprocess.run([str(exe),"-NoProfile","-NonInteractive","-File",str(Path(__file__).with_suffix(".ps1"))],
              input=png,capture_output=True,timeout=75,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if result.returncode==3:
            raise ReaderError("未找到英文 OCR，请在 Windows 可选功能中安装英语文字识别。")
        if result.returncode!=0:
            raise ReaderError("Windows OCR 无法启动，请检查英语识别组件与本机脚本权限。仍可阅读原页。")
        return json.loads(result.stdout.decode("utf-8-sig"))
    except (OSError,ValueError,subprocess.TimeoutExpired):
        raise ReaderError("本页识别超时或结果为空，请换页重试。") from None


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
            text=" ".join(t[0] for t in part)
            box=union(t[1] for t in part)
            size=statistics.median(t[1][3]-t[1][1] for t in part)*1.36
            lines.append((text,box,max(6,size)))
    if not lines:
        raise ReaderError("本页没有识别出可用的英文文字。图片或纯公式页可直接查看原图。")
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


def recognize(page):
    png=render(page,1980)
    data=run_ocr(png)
    return ocr_records(data,page.rect.width,page.rect.height)
