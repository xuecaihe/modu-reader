"""Credentials are handled only by the loopback backend. No third-party client or browser SDK."""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import threading
from urllib.parse import urlsplit, urlunsplit


DEEPSEEK = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
LOCAL_MODEL = "Hy-MT2-1.8B-Q6_K"
PROVIDERS = ("deepseek", "custom", "offline")
MAX_BODY = 4_000_000


class ReaderError(Exception):
    """Safe to show in the reader. Avoid including remote data or secrets here."""


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",",":"), allow_nan=False).encode("utf-8")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_url(raw):
    s = str(raw).strip().rstrip("/")
    if not s:
        raise ReaderError("请填写服务的 Base URL，例如 https://api.example.com/v1。")
    if len(s)>512 or re.search(r"[\s\\?#@\x00-\x1f\x7f]",s):
        raise ReaderError("Base URL 不能包含空格、账号、查询参数、密钥或片段。")
    try:
        u = urlsplit(s)
        host, port = u.hostname, u.port
        if not host or u.scheme not in ("http","https") or not u.netloc or port==0:
            raise ValueError()
        if not re.fullmatch(r"[A-Za-z0-9.-]+|::1", host) or u.netloc.endswith(":"):
            raise ValueError()
        if any(seg in (".","..") for seg in u.path.split("/")) or not re.fullmatch(r"[/a-zA-Z0-9_.~%+-]*",u.path):
            raise ValueError()
    except (ValueError,UnicodeError):
        raise ReaderError("服务地址无效，请填写完整的 HTTPS 地址。") from None
    if u.scheme=="http" and host not in ("localhost","127.0.0.1","::1"):
        raise ReaderError("远程接口请使用 HTTPS。仅允许本机回环地址使用 HTTP。")
    path = re.sub(r"/(?:chat/completions|models)$","",u.path,flags=re.I).rstrip("/")
    return urlunsplit((u.scheme,u.netloc.lower(),path,"",""))


def protect(blob:bytes, binding:str, decrypt=False):
    """Windows DPAPI, current user and provider URL. No portable plaintext fallback."""
    if os.name != "nt":
        raise ReaderError("持久保存密钥需要 Windows。可取消勾选，仅在本次打开期间使用。")
    class Data(ctypes.Structure):
        _fields_ = [("cbData",wintypes.DWORD),("pbData",ctypes.c_void_p)]
    def buf(x):
        raw = ctypes.create_string_buffer(x)
        return raw, Data(len(x),ctypes.addressof(raw))
    raw, source = buf(blob)
    entropy, extra = buf(hashlib.sha256(("modu:v1:"+binding).encode()).digest())
    out = Data()
    crypt = ctypes.windll.crypt32
    func = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not func(ctypes.byref(source),None,ctypes.byref(extra),None,None,1,ctypes.byref(out)):
        raise ReaderError("无法使用当前 Windows 账户保护或读取密钥，请重新填写或选择仅本次使用。")
    try:
        return ctypes.string_at(out.pbData,out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.pbData))


def endpoint(provider, data):
    if provider=="offline":
        return "",LOCAL_MODEL
    if provider not in PROVIDERS:
        raise ReaderError("未知的翻译方式。")
    url = DEEPSEEK if provider=="deepseek" else normalize_url(data.get("base",""))
    model = str(data.get("model","")).strip()
    if len(model)>180 or re.search(r"[\x00-\x1f\x7f]",model):
        raise ReaderError("模型名称格式有误。请填写服务商提供的模型 ID。")
    return url,model


class Profiles:
    def __init__(self,directory):
        self.lock = threading.RLock()
        self.path = Path(directory)/"settings.json"
        self.active = "deepseek"
        self.options = {
            "deepseek":{"base":DEEPSEEK,"model":DEFAULT_MODEL},
            "custom":{"base":"","model":""},
            "offline":{"base":"","model":LOCAL_MODEL},
        }
        self.keys = {}
        self.notice = ""
        self.font = 17
        self.theme = "paper"
        self.linked = True
        self.split=50
        self.glossary = ""
        self._load()

    def _load(self):
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_bytes())
            for name in ("deepseek","custom"):
                opt = raw.get("options",{}).get(name)
                if not opt or not opt.get("base"):
                    continue
                url,model = endpoint(name,opt)
                self.options[name]={"base":url,"model":model}
                token = opt.get("protected")
                if token:
                    try:
                        key = protect(base64.b64decode(token,validate=True),name+"|"+url,True).decode("ascii")
                        self.keys[(name,url)] = key
                        self.options[name]["protected"] = token
                    except (ReaderError, ValueError, TypeError):
                        self.notice = "无法在此账户读取保存的密钥，请在翻译设置中重新填写。"
            self.active = raw.get("active") if raw.get("active") in PROVIDERS else "deepseek"
            self.glossary = parse_glossary(raw.get("glossary",""))[0]
            self.font = min(26,max(14,int(raw.get("font",17))))
            self.theme = "night" if raw.get("theme")=="night" else "paper"
            self.split=min(90,max(10,float(raw.get("split",50))))
            self.linked = raw.get("linked",True) is not False
        except (ValueError,TypeError,ReaderError,AttributeError,OSError):
            self.notice = "本机设置文件有误，部分设置已恢复默认值。"

    def _write(self):
        settings = {"active":self.active,"options":self.options,"glossary":self.glossary,
                    "theme":self.theme,"font":self.font,"split":self.split,"linked":self.linked}
        try:
            self.path.parent.mkdir(exist_ok=True,parents=True)
            tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(encode(settings))
            os.replace(tmp,self.path)
        except OSError:
            raise ReaderError("设置无法保存。请把整个文件夹解压到可写的位置。") from None

    def current(self):
        with self.lock:
            return self.resolve({"provider":self.active,**self.options[self.active]})

    def public(self):
        with self.lock:
            public = {}
            for name,opt in self.options.items():
                public[name]={"base":opt["base"],"model":opt["model"],
                              "hasKey":bool(self.keys.get((name,opt["base"]))),
                              "remember":bool(opt.get("protected"))}
            return {"active":self.active,"profiles":public,"glossary":self.glossary,
                    "theme":self.theme,"font":self.font,"split":self.split,"linked":self.linked,"notice":self.notice}

    def resolve(self,form,allow_empty_model=False):
        with self.lock:
            provider = form.get("provider")
            url,model = endpoint(provider,form)
            if not model and not allow_empty_model:
                raise ReaderError("请先填写模型 ID，也可尝试“获取模型列表”。")
            key = str(form.get("key","")).strip()
            if key and not re.fullmatch(r"[\x21-\x7e]{1,1024}",key):
                raise ReaderError("密钥中有空格或无效字符，请只粘贴 API Key。")
            if provider=="offline":
                key = ""
            elif not key and not form.get("clear"):
                key = self.keys.get((provider,url),"")
            if provider=="deepseek" and not key:
                raise ReaderError("请先在翻译设置中填写 DeepSeek API Key，或选择本机离线模式。")
            if provider=="custom" and not key and urlsplit(url).hostname not in ("127.0.0.1","localhost","::1"):
                if not form.get("noKey") and not self.options["custom"].get("noKey"):
                    raise ReaderError("请填写此服务的 API Key。仅无鉴权服务可选择免密钥。")
            return {"provider":provider,"base":url,"model":model,"key":key}

    def save(self,form):
        with self.lock:
            p=self.resolve(form)
            name,url,key=p["provider"],p["base"],p["key"]
            opt={"base":url,"model":p["model"]}
            if name=="custom" and not key:
                opt["noKey"]=True
            if key and form.get("remember") is True:
                opt["protected"]=base64.b64encode(protect(key.encode("ascii"),name+"|"+url)).decode("ascii")
            self.keys = {k:v for k,v in self.keys.items() if k[0]!=name}
            if key:
                self.keys[(name,url)]=key
            self.options[name]=opt
            self.active=name
            self.notice=""
            self._write()
            return self.public()

    def forget(self,name):
        with self.lock:
            if name not in ("deepseek","custom"):
                raise ReaderError("没有可清除的密钥。")
            self.keys = {k:v for k,v in self.keys.items() if k[0]!=name}
            self.options[name].pop("protected",None)
            self._write()
            return self.public()

    def prefs(self,body):
        with self.lock:
            if "glossary" in body:
                self.glossary = parse_glossary(body["glossary"])[0]
            if "font" in body:
                self.font = min(26,max(14,int(body["font"])))
            if "theme" in body:
                self.theme = "night" if body["theme"]=="night" else "paper"
            if "split" in body:
                self.split=min(90,max(10,float(body["split"])))
            if "linked" in body:
                self.linked = bool(body["linked"])
            self._write()
            return self.public()

    def identity(self):
        with self.lock:
            opt = self.options[self.active]
            return sha("|".join(("v1.2",self.active,opt["base"],opt["model"])))


def parse_glossary(text):
    if not isinstance(text,str) or len(text)>16000:
        raise ReaderError("术语表最多 16,000 个字符。")
    rows = {}
    for i,line in enumerate(text.splitlines(),1):
        if not line.strip():
            continue
        pair=re.split(r"\s*(?:=|＝|\t|→)\s*",line.strip(),maxsplit=1)
        if len(pair)!=2 or any(not t or len(t)>100 for t in pair):
            raise ReaderError(f"第 {i} 行需要写成「英文术语 = 指定译法」，两侧各不超过 100 个字符。")
        rows[pair[0].casefold()]=tuple(pair)
    if len(rows)>300:
        raise ReaderError("术语表最多可保存 300 条。")
    return "\n".join(f"{a} = {b}" for a,b in rows.values()),list(rows.values())


def matching_terms(text,glossary):
    lower=text.casefold()
    matches=[]
    for src,dst in parse_glossary(glossary)[1]:
        if src.casefold() in lower and re.search(r"(?<![a-z0-9])"+re.escape(src.casefold())+r"(?![a-z0-9])",lower):
            matches.append((src,dst))
    return sorted(matches,key=lambda t:-len(t[0]))[:32]


HTTP_ERRORS={
    400:"请求格式或模型参数不受支持，请核对模型 ID 及接口类型。",
    401:"API Key 无效或已过期，请检查密钥是否属于当前服务。",
    402:"接口余额不足，请检查服务商账户。",
    403:"没有访问该模型的权限，请检查账户与模型授权。",
    404:"未找到接口或模型。请核对 Base URL 是否需要 /v1 及模型 ID。",
    405:"接口不支持该请求。可以直接填写模型 ID，再试译一句。",
    413:"服务商拒绝了过长的输入。",422:"接口不接受当前参数，请核对模型 ID。",
    429:"请求频率或额度达到上限，请稍后继续。",
    500:"服务端暂时出错，请稍后继续。",502:"网关暂时不可用。",503:"服务繁忙，请稍后继续。",
    504:"网关超时，请稍后继续。"
}


def exchange(profile,route,payload=None,timeout=100):
    """Use one exact origin, verified TLS and no redirects, telemetry, or proxy discovery."""
    url=urlsplit(profile["base"])
    local=url.hostname in ("127.0.0.1","localhost","::1")
    if url.scheme!="https" and not (url.scheme=="http" and local):
        raise ReaderError("接口地址必须使用 HTTPS 或本机回环地址。")
    Conn=http.client.HTTPSConnection if url.scheme=="https" else http.client.HTTPConnection
    con=Conn(url.hostname,url.port,timeout=timeout)
    headers={"Accept":"application/json","Content-Type":"application/json","User-Agent":"Modu-Reader/1.0"}
    if profile.get("key"):
        headers["Authorization"]="Bearer "+profile["key"]
    try:
        con.request("GET" if payload is None else "POST",url.path.rstrip("/")+"/"+route,
                    None if payload is None else encode(payload),headers)
        r=con.getresponse()
        if 300<=r.status<400:
            raise ReaderError("接口返回了重定向。为保护密钥，请改填最终的服务地址。")
        if r.status!=200:
            detail=HTTP_ERRORS.get(r.status,"请核对服务配置。")
            if route=="models" and r.status in (404,405):
                detail="此服务没有提供模型列表，可手动填写模型 ID，再试译一句。"
            raise ReaderError(f"HTTP {r.status} · {detail}")
        raw=r.read(MAX_BODY+1)
        if len(raw)>MAX_BODY:
            raise ReaderError("接口返回的数据过大。")
        value=json.loads(raw)
        if not isinstance(value,dict) or value.get("error"):
            raise ReaderError("接口未返回有效的结果，请检查模型权限或余额。")
        return value
    except ssl.SSLError:
        raise ReaderError("无法验证服务的 TLS 证书，请检查证书和系统时间。") from None
    except (TimeoutError,socket.timeout):
        raise ReaderError("接口超时。已暂停翻译，请稍后继续。") from None
    except (OSError,http.client.HTTPException):
        raise ReaderError("连接失败，请检查网络、服务地址和端口。") from None
    except (ValueError,TypeError,UnicodeError):
        raise ReaderError("服务没有返回可用的 JSON。请检查是否填写了网页地址。") from None
    finally:
        con.close()


def get_models(profile):
    if profile["provider"]=="offline":
        return [LOCAL_MODEL]
    result=exchange(profile,"models",timeout=20)
    items=result.get("data") or result.get("models") or []
    ids=[]
    for item in items:
        name=item.get("id") if isinstance(item,dict) else item
        if (isinstance(name,str) and name and len(name)<=180 and
                (not profile["key"] or profile["key"] not in name) and not re.search(r"[\x00-\x1f]",name)):
            ids.append(name)
    if not ids:
        raise ReaderError("接口没有返回可选模型，请手填模型 ID。")
    return sorted(set(ids))[:2000]


def content(data,key=""):
    try:
        choice=data["choices"][0]
        if choice.get("finish_reason") in ("length","content_filter"):
            raise ReaderError("接口返回的译文不完整，本段未写入缓存。请重试或更换模型。")
        text=choice["message"]["content"]
        if isinstance(text,list):
            text="".join(p.get("text","") for p in text if isinstance(p,dict) and p.get("type") in ("text","output_text"))
        if not isinstance(text,str):
            raise ValueError()
        text=re.sub(r"^\s*<think>.*?</think>\s*","",text,flags=re.S|re.I).strip()
        text=re.sub(r"^(\x60\x60\x60(?:text|markdown)?\s*\n)(.*)\n\x60\x60\x60$",r"\2",text,flags=re.S)
        if key and len(key)>6 and key in text:
            raise ReaderError("接口返回内容异常，已拦截。请检查 API 服务。")
        if not text or "<think>" in text.lower():
            raise ValueError()
        usage=data.get("usage") or {}
        return text, [int(usage.get(k,0) or 0) for k in ("prompt_tokens","completion_tokens")]
    except (ValueError,TypeError,AttributeError,KeyError,IndexError):
        raise ReaderError("模型返回空白或不符合 Chat Completions 格式，请检查接口与模型。") from None
