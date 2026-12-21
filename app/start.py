import csv, io, re, sys, os, json, hashlib, secrets, threading, time, sqlite3, webbrowser, argparse
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote
from providers import Profiles, ReaderError, encode, matching_terms, sha, get_models
from translator import Translator, ROOT, check_translation
from layout import pdf, analyze, render, clean, display_box, pct
from ocr import recognize, languages as ocr_languages, read_region as ocr_region
import typeset
from word_import import to_pdf
from word_export import make_docx
from vocabulary import vocabulary
from pdf_word import Writer as PDFWordWriter

sample=(ROOT/'demo/sample.pdf').read_bytes()
demo={clean(a):b for a,b in json.loads((ROOT/'demo/sample.json').read_bytes())}
demo['A simulated example']='仿真示例'
pool=ThreadPoolExecutor(1)
engine=Translator()
token=secrets.token_urlsafe(24)
last=time.monotonic()
busy=0

class Book:
    def __init__(self,path):
        self.db=sqlite3.connect(path/'cache.sqlite',isolation_level=None)
        self.db.executescript("""CREATE TABLE IF NOT EXISTS tr(doc TEXT,k TEXT,v TEXT,PRIMARY KEY(doc,k));
          CREATE TABLE IF NOT EXISTS pos(doc TEXT PRIMARY KEY,n INTEGER);""")
        self.pdf=None
        self.open(sample,'示例 · 采样与信号重建.pdf')

    def open(self,data,name):
        suffix=Path(name).suffix.lower()
        original_data=data
        if suffix in ('.docx','.doc'):
            data=to_pdf(data,suffix,ROOT/'temp')
        elif suffix!='.pdf':
            raise ReaderError('请选择 PDF 或 Word 文档（.docx、.doc）。')
        if b'%PDF-' not in data[:1024]:
            raise ReaderError('文件未能生成有效的 PDF 页面。')
        try:
            d=pdf.open(stream=data,filetype='pdf')
            if d.needs_pass or not len(d):
                raise ReaderError('请使用已解锁、有可读页面的 PDF。')
            self.count=len(d)
        except ReaderError: raise
        except Exception: raise ReaderError('文件损坏或无法打开，请更换 PDF。')
        if self.pdf: self.pdf.close()
        self.pdf=d
        self.original=(original_data,suffix)
        self.doc=hashlib.sha256(original_data).hexdigest()
        self.demo=original_data==sample
        self.name=name[:200]
        self.pages={}
        self.db.execute('CREATE TABLE IF NOT EXISTS modes(doc TEXT,n INTEGER,mode TEXT,PRIMARY KEY(doc,n))')
        self.modes=dict(self.db.execute('SELECT n,mode FROM modes WHERE doc=?',(self.doc,)))
        self.ocr={}
        return self.info()

    def info(self):
        row=self.db.execute('SELECT n FROM pos WHERE doc=?',(self.doc,)).fetchone()
        return dict(doc=self.doc,name=self.name,count=self.count,demo=self.demo,page=min(self.count,max(1,row[0])) if row else 1)

    def page(self,q):
        if q['doc']!=self.doc: raise ReaderError('文档已更换，请刷新。')
        n=int(q['page'])
        if not 1<=n<=self.count: raise ReaderError('页码超出范围。')
        if q.get('ocr'):
            self.ocr[n]=recognize(self.pdf[n-1], q['ocr'] if isinstance(q['ocr'],str) else 'en-US')
            self.pages.pop(n,None)
        if q.get('native'):
            self.ocr.pop(n,None)
            self.pages.pop(n,None)
        if q.get('mode') in ('one','two','auto'):
            self.modes[n]=q['mode']
            self.db.execute('INSERT OR REPLACE INTO modes VALUES(?,?,?)',(self.doc,n,q['mode']))
            self.pages.pop(n,None)
        if n not in self.pages:
            prev=self.pages.get(n-1,{}).get('references',False)
            source = self.pdf[n-1]
            mode = self.modes.get(n,'auto')
            a=analyze(source,mode,self.ocr.get(n),prev)
            if a['structured_tables']:
                legacy = analyze(source,mode,self.ocr.get(n),prev,structured_tables=False)
                def location(block):
                    return (block['text'], block['kind'], tuple(tuple(box) for box in block['boxes']))
                old_ids = {location(block): block['id'] for block in legacy['blocks']}
                for block in a['blocks']:
                    old_id = old_ids.get(location(block))
                    if old_id is not None:
                        block['prior_id'] = old_id
            a['mode']=mode
            if len(self.pages)>100: self.pages.pop(next(iter(self.pages)))
            self.pages[n]=a
        if q.get('visit'):
            self.db.execute('INSERT OR REPLACE INTO pos VALUES (?,?)',(self.doc,n))
        a=self.pages[n]
        blocks=[]
        with cfg.lock:
            ident=cfg.identity()
            for orig in a['blocks']:
                b=orig.copy()
                prior = b.pop('prior_id', None)
                pos = str(b['id']) if not a['structured_tables'] else (
                    str(prior) if prior is not None else 'grid-v1:'+str(b['id']))
                key=sha(str(n)+'|'+pos+'|'+b['text'])
                terms=matching_terms(b['text'],cfg.glossary)
                machine=sha(key+ident+str(terms))
                b.update(key=key,machine=machine)
                for k in (key,machine):
                    row=self.db.execute('SELECT v FROM tr WHERE doc=? AND k=?',(self.doc,k)).fetchone()
                    if row:
                        b.update(json.loads(row[0]))
                        break
                else:
                    if self.demo and b['text'] in demo:
                        b.update(zh=demo[b['text']],via='示例译文')
                blocks.append(b)
        return dict(a,blocks=blocks)

    def export_word(self, q):
        translations = []
        pages = []
        for n in range(1, self.count + 1):
            page = self.page(dict(q, page=n))
            pages.append(page)
            translations.extend((n, block["text"], block["zh"])
                                for block in page["blocks"] if block.get("zh") and block["text"])
        original, suffix = self.original
        if not translations:
            raise ReaderError("请先翻译或校订至少一个段落，再导出 Word。")
        if suffix == ".pdf":
            data, unplaced = PDFWordWriter().write(self.pdf, pages), 0
        else:
            data, unplaced = make_docx(original, suffix, translations, ROOT / "temp")
        result = export_file(data, Path(self.name).stem + "-可编辑", "docx")
        return dict(result, placed=len(translations) - unplaced, appendix=unplaced, rebuilt=suffix==".pdf")

    def action(self,op,q):
        if op in ('vocab-list','vocab-save','vocab-delete','vocab-grade','vocab-import'): return vocabulary(self.db,op,q)
        if op=='info': return self.info()
        if op=='demo': return self.open(sample,'示例 · 采样与信号重建.pdf')
        if q['doc']!=self.doc: raise ReaderError('文档已更换，请刷新。')
        if op == 'paper-term-source':
            n = int(q.get('page', 0))
            info = self.page(q)
            blocks = [b['text'] for b in info['blocks'] if b['can'] and b['text']]
            return {"name": self.name, "page": n, "text": '\n\n'.join(blocks)[:7000]}
        if op=='words':
            n=int(q['page'])
            if not 1<=n<=self.count:
                raise ReaderError('页码超出范围。')
            page=self.pdf[n-1]
            raw=page.get_text("words")
            if len(raw)>12000:
                raise ReaderError('本页文字过多，请缩小操作范围或另存文档。')
            return {"words":[{"box":pct(display_box(page,w[:4]),page.rect.width,page.rect.height),
                              "text":w[4],"line":f"{w[5]}:{w[6]}"} for w in raw]}
        if op == 'ocr-region':
            n=int(q['page'])
            if not 1<=n<=self.count:
                raise ReaderError('页码超出范围。')
            return ocr_region(self.pdf[n-1],q.get('box'),q.get('language'))
        if op=='image': return render(self.pdf[int(q['page'])-1],2800)
        if op in ('facsimile','pdf'):
            scale=max(.75,min(1.65,float(q.get('scale',1))))
            if op=='facsimile':
                info=self.page(q)
                return typeset.preview(self.pdf[info['page']-1],info,scale)
            nums=range(1,self.count+1) if q.get('full') else [int(q['page'])]
            with pdf.open() as out:
                for n in nums:
                    info=self.page(dict(q,page=n))
                    typeset.build(out,self.pdf[n-1],info,True,scale)
                return export_file(out.tobytes(garbage=4,deflate=True),Path(self.name).stem+'-原版式','pdf')
        if op=='docx': return self.export_word(q)
        if op=='clear':
            self.db.execute('DELETE FROM tr WHERE doc=?',(self.doc,))
            return {}
        a=self.page(q)
        if op=='page': return a
        b=a['blocks'][int(q['id'])]
        if b['machine']!=q['machine']: raise ReaderError('设置或段落已更新，请重新加载本页。')
        if op=='edit':
            t=q['text'].strip()
            if len(t)>50000: raise ReaderError('校订过长。')
            if t:
                self.put(self.doc,b['key'],dict(zh=t,manual=True,via='人工校订',notes=check_translation(b['text'],t)))
            else: self.db.execute('DELETE FROM tr WHERE doc=? AND k=?',(self.doc,b['key']))
            return self.page(q)['blocks'][b['id']]
        return b

    def cached_region(self, doc, key):
        if doc != self.doc:
            raise ReaderError('文档已更换，请刷新。')
        row = self.db.execute('SELECT v FROM tr WHERE doc=? AND k=?', (doc, key)).fetchone()
        return json.loads(row[0]) if row else None

    def put_region(self, doc, key, result):
        if doc != self.doc:
            raise ReaderError('文档已更换，请刷新。')
        self.put(doc, key, result)
        self.db.execute("""DELETE FROM tr WHERE rowid IN (
            SELECT rowid FROM tr WHERE doc=? AND k LIKE 'region:%'
            ORDER BY rowid DESC LIMIT -1 OFFSET 500)""", (doc,))

    def put(self,doc,key,value):
        self.db.execute('INSERT OR REPLACE INTO tr VALUES (?,?,?)',(doc,key,encode(value)))

def worker(fn,*args):
    return pool.submit(fn,*args).result()


def export_file(data,filename,ext):
    folder=output_dir.resolve()
    if folder.drive.upper()!='D:':
        raise ReaderError('仅允许保存到 D 盘。')
    folder.mkdir(parents=True,exist_ok=True)
    stem=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_',filename)[:88].strip(' .') or '论文'
    path=folder/(stem+'-对照-'+time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(2)+'.'+ext)
    with path.open('xb') as f: f.write(data)
    return {'path':str(path)}

def dispatch(op,q):
    if op=='folder':
        os.startfile(str(output_dir))
        return {}
    if op=='ping': return {}
    if op=='ocr-languages': return {'languages':ocr_languages()}
    if op=='settings': return dict(cfg.public(),offline=engine.engine.available)
    if op=='save': return cfg.save(q)
    if op=='prefs': return cfg.prefs(q)
    if op=='forget': return cfg.forget(q['provider'])
    if op=='models': return get_models(cfg.resolve(q,True))
    if op=='trial':
        with engine.lock:
            return engine.translate(cfg.resolve(q),'The sampling rate was increased from 4 Hz to 12 Hz.')
    if op == 'paper-term-source':
        return worker(book.action, op, q)
    if op in ('paper-terms', 'export-paper-terms'):
        info = worker(book.action, 'paper-term-source', q)
        if op == 'paper-terms':
            source, selected = q.get('text', ''), q.get('selected', '')
            if not isinstance(source, str) or not isinstance(selected, str) or len(source)>7000 or len(selected)>2000:
                raise ReaderError('请缩小术语提取的文字范围。')
            source = source.strip() or info['text']
            if not source:
                raise ReaderError('这一页没有可提取的文字。')
            with engine.lock:
                terms = engine.paper_terms(cfg.current(), source, selected)
            origin = (info['name'][:210] + f" · 第 {info['page']} 页")
            return {"words": [dict(entry, source=origin) for entry in terms]}
        words = q.get('words')
        if not isinstance(words, list) or not 1 <= len(words) <= 240:
            raise ReaderError('请勾选要导出的论文术语。')
        stream = io.StringIO(newline='')
        table = csv.writer(stream)
        table.writerow(['term', 'meaning', 'source'])
        for row in words:
            if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or len(row[k])>limit
                                                for k, limit in [('term',160),('meaning',1000),('source',240)]):
                raise ReaderError('术语格式不正确。')
            # Prevent spreadsheet formula execution in exported fields.
            table.writerow([("'" + row[k]) if row[k].lstrip().startswith(('=', '+', '-', '@')) else row[k]
                            for k in ('term', 'meaning', 'source')])
        return export_file(stream.getvalue().encode('utf-8-sig'), Path(info['name']).stem+'-论文术语', 'csv')
    if op=='translate-region':
        raw=q.get("text")
        if not isinstance(raw,str) or not raw.strip() or len(raw)>12000:
            raise ReaderError('请选择 12000 字以内的非空文字。')
        raw = raw.strip()
        doc = q.get('doc')
        with engine.lock:
            with cfg.lock:
                glossary = cfg.glossary
                identity = cfg.identity()
                terms = encode(matching_terms(raw, glossary)).decode("utf-8")
                key = 'region:v2:' + sha(identity + terms + raw)
            existing = worker(book.cached_region, doc, key)
            if existing:
                return dict(existing, cached=True)
            if q.get('cache_only') is True:
                return {"cached": False}
            with cfg.lock:
                if identity != cfg.identity() or glossary != cfg.glossary:
                    raise ReaderError('翻译设置已变更，请重试。')
                profile = cfg.current()
            result = engine.translate(profile, raw, glossary)
            worker(book.put_region, doc, key, result)
            return result
    if op=='translate':
        with engine.lock:
            b=worker(book.action,op,q)
            if b.get('manual') or (b.get('zh') and not q.get('force')): return b
            if not b['text']: raise ReaderError('没有可翻译的文字。')
            with cfg.lock:
                p=cfg.current()
                g=cfg.glossary
                if b['machine']!=sha(b['key']+cfg.identity()+str(matching_terms(b['text'],g))):
                    raise ReaderError('设置已变更，请刷新。')
            r=engine.translate(p,b['text'],g,b['kind'])
            worker(book.put,q['doc'],b['machine'],r)
            return dict(b,**r)
    if op in ('vocab-list','vocab-save','vocab-delete','vocab-grade','vocab-import') or op in ('info','demo','image','words','ocr-region','facsimile','pdf','docx','page','edit','clear'): return worker(book.action,op,q)
    raise ReaderError('不支持的操作。')

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,v,mime='application/json',code=200):
        data=v if isinstance(v,bytes) else encode(v)
        self.send_response(code)
        for k,s in [('Content-Type',mime),('Content-Length',str(len(data))),('Cache-Control','no-store'),
            ('X-Content-Type-Options','nosniff'),('Referrer-Policy','no-referrer'),
            ('Content-Security-Policy',"default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")]:
            self.send_header(k,s)
        self.end_headers()
        self.wfile.write(data)
    def valid(self):
        return self.headers.get('Host')==host and self.path.startswith('/'+token+'/')
    def do_GET(self):
        if not self.valid():return self.send_error(404)
        f=self.path.split('/')[-1] or 'index.html'
        mime={'index.html':'text/html; charset=utf-8','replica.js':'text/javascript; charset=utf-8','app.js':'text/javascript; charset=utf-8','region.js':'text/javascript; charset=utf-8','vocabulary.js':'text/javascript; charset=utf-8','style.css':'text/css'}
        if f not in mime:return self.send_error(404)
        self.reply((ROOT/'web'/f).read_bytes(),mime[f])
    def do_POST(self):
        global last,busy
        if not self.valid() or self.headers.get('X-Reader')!='1' or self.headers.get('Origin','http://'+host)!='http://'+host:
            return self.send_error(403)
        busy+=1
        try:
            op=self.path.split('/')[-1]
            n=int(self.headers.get('Content-Length','0'))
            if n<0 or n>(200*1024**2 if op=='open' else (768*1024**2 if op in ('html','md') else 1024**2)): raise ReaderError('文件过大，导入上限为 200 MB。')
            data=self.rfile.read(n)
            if op=='open': result=worker(book.open,data,unquote(self.headers.get('X-Name','paper.pdf')))
            elif op in ('html','md'):
                if len(data)!=n: raise ReaderError('导出未完成。')
                result=export_file(data,unquote(self.headers.get('X-Name','paper')),op)
            else: result=dispatch(op,json.loads(data or b'{}'))
            self.reply(result,'image/png' if op in ('image','facsimile') else 'application/json')
        except ReaderError as e:self.reply({'error':str(e)},code=400)
        except (ConnectionError,BrokenPipeError): pass
        except Exception as e:
            print('操作失败',type(e).__name__,flush=True)
            self.reply({'error':'操作未完成，请刷新或改用其他页面。'},code=400)
        finally:
            last=time.monotonic()
            busy-=1

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--desktop',action='store_true')
    parser.add_argument('--data',type=Path,default=ROOT/'data')
    args=parser.parse_args()
    if args.data.resolve().drive.upper()!='D:': raise RuntimeError('请在 D 盘运行墨读。')
    output_dir=(ROOT if args.data==ROOT/'data' else args.data)/'导出'
    output_dir.mkdir(exist_ok=True,parents=True)
    args.data.mkdir(exist_ok=True,parents=True)
    cfg=Profiles(args.data)
    book=worker(Book,args.data)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.timeout=2
    host='127.0.0.1:'+str(server.server_port)
    url='http://'+host+'/'+token+'/'
    print(url,flush=True)
    print('墨读已启动。请保留此窗口，退出请按 Ctrl+C。关闭阅读页几分钟后自动退出。',flush=True)
    closed = threading.Event()
    if args.desktop:
        def watch_window():
            sys.stdin.read()
            closed.set()
        threading.Thread(target=watch_window, daemon=True).start()
    elif not args.no_browser:
        webbrowser.open(url)
    try:
        while busy or (not closed.is_set() and (args.desktop or time.monotonic()-last<240)):
            server.handle_request()
            engine.engine.release_idle()
    except KeyboardInterrupt: pass
    finally:
        server.server_close()
        engine.engine.stop()
        pool.shutdown()
