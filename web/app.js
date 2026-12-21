'use strict';
const $=id=>document.getElementById(id), el=(tag,cls,txt)=>{const e=document.createElement(tag);e.className=cls||'';if(txt!=null)e.textContent=txt;return e};
let cfg,book,page,current=1,active=-1,zoom=100,busy=false,stop=false,editing,toastTimer,imageURL,generation=0,reading=false;
const dialogs=[...document.querySelectorAll('dialog')];
let importing=false;
function toast(t){
 const d=dialogs.find(d=>d.open);(d||document.body).append($('toast'));$('toast').textContent=t;$('toast').hidden=false;
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,6000);
}
function status(t){$('status').textContent=t;$('status').title=t}
async function api(action,body={}){
 const opt={method:'POST',headers:{'X-Reader':'1','Content-Type':'application/json'},body:JSON.stringify(body)};
 if(body instanceof File){opt.body=body;opt.headers['X-Name']=encodeURIComponent(body.name);opt.headers['Content-Type']='application/octet-stream'}
 const r=await fetch(action,opt).catch(()=>{throw Error('本地阅读器已断开，请重新双击启动。')});
 if(r.ok&&['image','facsimile'].includes(action))return r.blob();
 const v=await r.json();if(!r.ok)throw Error(v.error||'操作失败');return v;
}
function bind(id,fn){$(id).onclick=async e=>{e.preventDefault();try{await fn(e)}catch(ex){toast(ex.message)}}}
function show(id){$('toast').hidden=true;$(id).showModal()}
for(const b of document.querySelectorAll('[data-close]'))b.onclick=e=>{e.preventDefault();b.closest('dialog').close()};
document.querySelector('form').onsubmit=e=>e.preventDefault();
const ctx=(n=current)=>({doc:book.doc,page:n});
const blockReq=b=>({...ctx(b.n),id:b.id,machine:b.machine});
const ready=()=>cfg.active==='offline'?cfg.offline:cfg.active==='deepseek'?cfg.profiles.deepseek.hasKey:cfg.profiles.custom.hasKey||/^http[s]?:\/\/(localhost|127\.0\.0\.1|\[::1\])([:/]|$)/i.test(cfg.profiles.custom.base);
function displaySettings(){
 let p=cfg.profiles[cfg.active];$('settings').textContent=(cfg.active==='deepseek'?'DeepSeek · '+(ready()?(p.model==='deepseek-flash'?'Flash':p.model):'配置 Key'):cfg.active==='offline'?'本机 · Hy-MT2':p.model)+'  ▾';
 $('settings').title='翻译设置 · '+(p.base||'本机离线');
 document.body.style.setProperty('--fs',cfg.font+'px');document.body.classList.toggle('night',cfg.theme==='night');$('link').classList.toggle('on',cfg.linked);
}
async function settings(){cfg=await api('settings');$('provider').options[2].disabled=!cfg.offline;if(!cfg.offline)$('provider').options[2].textContent='本机离线 · 当前目录未包含模型';displaySettings()}
async function pref(v){await api('prefs',v);Object.assign(cfg,v);preserve(displaySettings);if(v.font)slots.forEach(s=>redraw(s));if(v.linked)sync(leader)}
function formFill(){
 const n=$('provider').value,p=cfg.profiles[n];$('online').hidden=n==='offline';$('local').hidden=n!=='offline';$('base').readOnly=n==='deepseek';
 $('base').value=p.base;$('key').value='';$('remember').checked=p.remember;$('key').placeholder=p.hasKey?'已配置，留空继续使用':'粘贴此服务的 API Key';
 $('model').value=p.model;$('forget').disabled=!p.hasKey;$('feedback').textContent='';list(n==='deepseek'?['deepseek-flash','deepseek-v4-pro']:[]);
}
function list(items){$('models').replaceChildren(...items.map(t=>new Option(t,t)))}
function form(){return {provider:$('provider').value,base:$('base').value.trim(),key:$('key').value.trim(),model:$('model').value.trim(),remember:$('remember').checked}}
function configure(){$('provider').value=cfg.active;formFill();show('config')}
bind('settings',configure);$('config').onclose=()=>{$('key').value=''};$('provider').onchange=formFill;
$('base').oninput=()=>{$('key').value='';$('key').placeholder='请填写该地址对应的密钥';$('feedback').textContent='';list([])};
async function test(op){
 const q=form();$('feedback').textContent='正在连接…';
 const button=$(op==='models'?'load':'trial');button.disabled=true;
 try{const r=await api(op,q);if(q.provider!==form().provider||q.base!==form().base)return;
 if(op==='models'){list(r);$('feedback').textContent='已获取 '+r.length+' 个模型，在模型框中选择或输入 ID。';if(!r.includes(q.model))$('model').value=r[0];$('model').focus();$('model').select()}
 else $('feedback').textContent='试译成功 · '+r.zh;
 }catch(e){$('feedback').textContent=e.message}finally{button.disabled=false}
}
bind('trial',()=>test('trial'));bind('load',()=>test('models'));
bind('save',async()=>{await api('save',form());$('config').close();await settings();await go(current);toast('已保存，点击翻译本页即可开始。')});
bind('forget',async()=>{await api('forget',form());await settings();formFill();$('feedback').textContent='已清除该服务的密钥。'});
bind('terms',()=>{$('words').value=cfg.glossary;show('gloss')});
bind('saveTerms',async()=>{await pref({glossary:$('words').value});$('gloss').close();await go(current)});
bind('more',()=>{if(!page)return;$('mode').value=page.mode;$('ocr').textContent=page.ocr?'使用 PDF 文字层':'OCR 识别本页';show('options')});
$('mode').onchange=()=>{$('options').close();go(current,{mode:$('mode').value}).catch(e=>toast(e.message))};
bind('ocr',async()=>{
 const n=current;
 $('options').close();
 if(page.ocr){await go(n,{native:true});return}
 await openImageOcr(n,[0,0,100,100],true);
});
bind('theme',()=>pref({theme:cfg.theme==='night'?'paper':'night'}));
bind('clear',async()=>{if(confirm('清除这篇论文所有模型的译文和人工校订？此操作无法撤销。')){await api('clear',ctx());$('options').close();await go(current)}});
bind('demo',async()=>{$('options').close();await openBook(await api('demo'))});
bind('open',()=>$('file').click());
async function loadFile(file){
 if(!file||busy||importing)return;
 if(file.size>200*1024**2)return toast('请打开 200 MB 以内的 PDF 或 Word 文档。');
 importing=true;status(/\.(docx|doc)$/i.test(file.name)?'正在用本机 Word 转换页面…':'正在本机解析 PDF…');
 const panels=document.querySelectorAll('header,nav,main,footer');
 panels.forEach(p=>p.inert=true);
 try{await openBook(await api('open',file))}catch(e){status(e.message);toast(e.message)}
 finally{importing=false;panels.forEach(p=>p.inert=false)}
}
$('file').onchange=e=>{loadFile(e.target.files[0]);e.target.value=''};
window.ondragover=e=>{e.preventDefault();document.body.classList.add('drag')};window.ondragleave=()=>document.body.classList.remove('drag');
window.ondrop=e=>{e.preventDefault();document.body.classList.remove('drag');if(!dialogs.some(d=>d.open))loadFile(e.dataTransfer.files[0])};
async function openBook(info){
 clearRegion();
 stopPicking();
 book=info;$('name').textContent=book.name;$('name').title=book.name;$('total').textContent='/ '+book.count;document.title=book.name+' · 墨读';
 setZoom(100);await go(book.page);
}
function setZoom(z){zoom=Math.min(300,Math.max(60,z));preserve(()=>document.body.style.setProperty('--zoom',zoom+'%'));$('fit').textContent=zoom===100?'适宽':zoom+'%'}
bind('minus',()=>setZoom(zoom-20));bind('plus',()=>setZoom(zoom+20));bind('fit',()=>setZoom(100));
bind('bigger',()=>pref({font:Math.min(26,cfg.font+1)}));bind('smaller',()=>pref({font:Math.max(14,cfg.font-1)}));
bind('link',()=>pref({linked:!cfg.linked}));
$('num').onchange=()=>jump(Number($('num').value));
$('num').onkeydown=e=>{if(e.key==='Enter')$('num').blur()};
document.onkeydown=e=>{if(importing||!book||(busy&&!reading)||dialogs.some(d=>d.open)||e.target.matches('input,textarea,select'))return;
 if(e.ctrlKey&&e.key==='o'){e.preventDefault();$('open').click()}
};
function refresh(){if(!page)return;
 const blocks=page.blocks.filter(b=>b.can),n=blocks.filter(b=>b.zh).length;
 $('progress').textContent=n+' / '+blocks.length+' 段';
 $('translate').textContent=busy?'暂停':n&&n===blocks.length?'重译本页':'翻译本页';
 $('translate').disabled=!busy&&!blocks.length;
 $('columns').textContent=(page.ocr?'OCR · ':'')+(page.columns===2?'双栏':'单栏');
 if(!busy)status(book.demo?'内置示例 · 拖入 PDF 或 Word 开始阅读':page.ocr?'OCR · 请核对识别结果':page.scanned?'图片页 · 可在更多选项中识别文字':n===blocks.length?'本页已完成 · 拖选原文可查看或翻译':'拖选原文可查看或翻译');
}

const L=$('left'),R=$('right'),bar=$('split'), narrow=matchMedia('(max-width:710px)');
let slots=[],observers=[],drag=null,visitTimer,resizeTimer,leader=L;
const ignored=new WeakMap();
function place(p,y){
 p.scrollTop=y;ignored.set(p,p.scrollTop)
}
function anchor(p){
 if(!slots.length)return null;
 const y=p.scrollTop+p.clientHeight*.32;
 let lo=0,hi=slots.length-1;
 while(lo<hi){let m=(lo+hi+1)>>1;if(p.children[m].offsetTop<=y)lo=m;else hi=m-1}
 const node=p.children[lo];
 return [lo,(y-node.offsetTop)/Math.max(1,node.offsetHeight)]
}
function restore(p,a){
 if(!a)return;
 const node=p.children[a[0]];
 if(node)place(p,node.offsetTop+a[1]*node.offsetHeight-p.clientHeight*.32)
}
function preserve(fn){
 const a=anchor(L),b=anchor(R);fn();restore(L,a);restore(R,b)
}
function ratio(v){
 const rect=bar.parentElement.getBoundingClientRect(),size=narrow.matches?rect.height:rect.width;
 const min=Math.min(38,Math.max(10,(narrow.matches?100:205)*100/size));
 v=Math.max(min,Math.min(100-min,v));
 document.body.style.setProperty('--ratio',v+'%');bar.setAttribute('aria-valuenow',Math.round(v));bar.setAttribute('aria-orientation',narrow.matches?'horizontal':'vertical');
 return v
}
function remember(v){cfg.split=v;api('prefs',{split:v}).catch(e=>toast(e.message))}
bar.onpointerdown=e=>{
 if(e.button!==0)return;
 bar.setPointerCapture(e.pointerId);document.body.classList.add('sizing');
 drag={a:anchor(L),b:anchor(R),v:cfg.split}
};
bar.onpointermove=e=>{
 if(!drag)return;
 const r=bar.parentElement.getBoundingClientRect();
 drag.v=ratio(100*(narrow.matches?(e.clientY-r.top)/r.height:(e.clientX-r.left)/r.width));
 restore(L,drag.a);restore(R,drag.b)
};
bar.onlostpointercapture=()=>{if(drag){remember(drag.v);drag=null;document.body.classList.remove('sizing')}};
bar.ondblclick=()=>preserve(()=>remember(ratio(50)));
bar.onkeydown=e=>{if(!e.key.startsWith('Arrow'))return;e.stopPropagation();e.preventDefault();preserve(()=>remember(ratio(cfg.split+(['ArrowRight','ArrowDown'].includes(e.key)?2:-2))))};
window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>ratio(cfg.split),90)});
function focusPage(n){
 const s=slots[n-1];if(!s)return;
 current=n;page=s.data;
 if(document.activeElement!==$('num'))$('num').value=n;
 if(page)refresh();else{$('translate').disabled=!busy;$('progress').textContent='载入中…';$('columns').textContent=''}
 clearTimeout(visitTimer);visitTimer=setTimeout(()=>{if(s===slots[n-1]&&s.data)api('page',{...ctx(n),visit:true}).catch(()=>{})},350)
}
function sync(p){
 const a=anchor(p);if(!a)return;
 const other=p===L?R:L;
 if(cfg.linked){
 if(p.scrollTop<1)place(other,0);
 else if(p.scrollTop+p.clientHeight>=p.scrollHeight-1)place(other,other.scrollHeight);
 else restore(other,a)
 }
 const n=p.scrollTop+p.clientHeight>=p.scrollHeight-1&&p.scrollTop>0?slots.length:a[0]+1;
 if(n!==current)focusPage(n)
}
for(const p of [L,R]){
 p.onscroll=()=>{if(drag||!slots.length||ignored.get(p)===p.scrollTop)return;ignored.delete(p);leader=p;sync(p)};
}
function clearHighlight(){
 active=-1;
 document.querySelectorAll('.active[data-idx]').forEach(node=>node.classList.remove('active'));
}
function select(s,i,from){
 if(!s?.data||busy)return;
 const key=s.n+'-'+i;
 if(active===key){clearHighlight();return}
 clearHighlight();
 focusPage(s.n);
 active=key;
 document.querySelectorAll('[data-idx="'+active+'"]').forEach(node=>node.classList.add('active'));
 if(document.body.classList.contains('source-only'))return;
 const pane=from==='right'?L:R;
 const node=$(from==='right'?'mark'+active:'b'+active);
 if(node){node.scrollIntoView({block:'center',inline:'nearest'});ignored.set(pane,pane.scrollTop)}
}
for(const pane of [L,R])pane.addEventListener('click',event=>{
 if(event.target.closest('[data-idx],button')||getSelection()?.toString().trim())return;
 clearHighlight();
 if(picking){rangeStart=null;picked.clear();showPicked()}
});
document.addEventListener('keydown',event=>{
 if(event.key==='Escape'&&!document.querySelector('dialog[open]'))clearHighlight();
});
function render(s){
 if(region?.s===s)clearRegion();
 const p=s.data,marks=el('div','marks'),article=s.r,grids=new Map();
 s.l.replaceChildren(s.img,marks);s.l.style.setProperty('--aspect',p.width+'/'+p.height);
 article.classList.remove('blank');article.replaceChildren();
 if(p.scanned||!p.blocks.length)article.append(el('div','hint','未检测到足够文字。请在 ••• 里选择OCR 识别本页。'));
 else if(!book.demo&&s.n===1&&!p.blocks.some(b=>b.zh))article.append(el('div','hint','以下为本机提取的段落，可翻译本页或选段翻译。'));
 for(const b of p.blocks){
  b.n=s.n;
  b.boxes.forEach(([x,y,r,t],j)=>{const m=el('div','box');m.dataset.idx=s.n+'-'+b.id;if(!j)m.id='mark'+m.dataset.idx;
   Object.assign(m.style,{left:x+'%',top:y+'%',width:(r-x)+'%',height:(t-y)+'%'});m.onclick=()=>select(s,b.id,'left');marks.append(m)});
  const node=block(b);
  if(!originalLayout&&b.grid){
   const key=b.grid.id;
   if(!grids.has(key)){
    const grid=el('div','paper-grid');
    grid.setAttribute('role','table');
    grid.style.gridTemplateColumns=b.grid.widths.map(w=>'minmax(0,'+w+'fr)').join(' ');
    article.append(grid);grids.set(key,grid);
   }
   grids.get(key).append(node);
  }else article.append(node)
 }
 if(originalLayout)addReplica(s)
 if(picking)showPicked()
}
function drop(s){if(region?.s===s)clearRegion();releaseReplica(s);
 if(s.url)URL.revokeObjectURL(s.url);
 s.r.style.setProperty('--estimate',s.r.offsetHeight+'px');s.r.classList.add('blank');s.r.replaceChildren();s.l.replaceChildren();
 s.img=s.url=s.data=null;
}
async function fill(s,extra={}){
 if(s.loading)return s.loading;
 if(s.data&&!Object.keys(extra).length)return;
 const epoch=generation;
 s.loading=(async()=>{
 const [data,blob]=await Promise.all([api('page',{...ctx(s.n),...extra}),api('image',ctx(s.n))]);
 if(epoch!==generation)return;
 const img=new Image();img.alt='原文第 '+s.n+' 页';img.src=URL.createObjectURL(blob);
 try{await img.decode()}catch(e){URL.revokeObjectURL(img.src);throw e}
 if(epoch!==generation){URL.revokeObjectURL(img.src);return}
 if(s.url)URL.revokeObjectURL(s.url);
 s.img=img;s.url=img.src;s.data=data;
 for(const b of data.blocks)if(s.changes.has(b.machine))Object.assign(b,s.changes.get(b.machine));
 s.changes.clear();
 preserve(()=>render(s));
 if(s.n===current)focusPage(s.n);
 if(cfg.linked&&!drag&&anchor(leader)?.[0]===s.n-1)restore(leader===L?R:L,anchor(leader));
 for(const old of slots)if(old.data&&!old.visible.size&&Math.abs(old.n-current)>3&&old.n!==editing?.n)drop(old);
 })();
 try{await s.loading}finally{s.loading=null}
}
async function go(n,extra={}){
 if(!Number.isInteger(n)||n<1||n>book.count){$('num').value=current;return}
 const seq=++generation;
 clearTimeout(visitTimer);observers.forEach(o=>o.disconnect());slots.forEach(s=>{releaseReplica(s);if(s.url)URL.revokeObjectURL(s.url)});
 clearRegion();L.replaceChildren();R.replaceChildren();slots=[];leader=L;active=-1;ratio(cfg.split||50);
 for(let j=1;j<=book.count;j++){
 const l=el('div','sheet'),r=el('article','blank');
 l.dataset.n=r.dataset.n=j;r.dataset.total=book.count;
 L.append(l);R.append(r);slots.push({l,r,n:j,visible:new Set(),changes:new Map()})
 }
 status(extra.ocr?'正在本地识别文字…':'正在载入…');
 focusPage(n);place(L,slots[n-1].l.offsetTop-18);place(R,slots[n-1].r.offsetTop-(originalLayout?18:0));
 try{await fill(slots[n-1],extra)}catch(e){if(seq===generation&&Object.keys(extra).length)await go(n);throw e}
 if(seq!==generation)return;
 place(L,slots[n-1].l.offsetTop-18);place(R,slots[n-1].r.offsetTop-(originalLayout?18:0));
 observers=[L,R].map(p=>{
 const ob=new IntersectionObserver(entries=>{
 for(const e of entries){
 const s=slots[+e.target.dataset.n-1];if(!s||seq!==generation)return;
 if(e.isIntersecting){s.visible.add(p);fill(s).catch(err=>toast(err.message))}
 else s.visible.delete(p)
 }
 },{root:p,rootMargin:'80% 0px'});
 for(const child of p.children)ob.observe(child);return ob
 })
}
function jump(n){
 if(!slots[n-1]){$('num').value=current;return}
 const s=slots[n-1];focusPage(n);place(L,s.l.offsetTop-18);place(R,s.r.offsetTop-(originalLayout?18:0));fill(s).catch(e=>toast(e.message))
}
function updateBlock(b,n){
 const s=slots[n-1];if(!s)return;
 if(s.loading)s.changes.set(b.machine,b);
 if(!s.data)return;
 b.n=n;s.data.blocks[b.id]=b;const node=block(b);
 if(originalLayout){
 const old=$(node.id);
 if(old){node.style.cssText=old.style.cssText;node.classList.toggle('east',old.classList.contains('east'));node.classList.toggle('low',old.classList.contains('low'))}
 redraw(s,180)
 }
 preserve(()=>$(node.id)?.replaceWith(node));
 if(active===n+'-'+b.id && !busy)node.classList.add('active');
 if(picking)showPicked();
 if(current===n)refresh()
}

function crop(b){
 const [x,y,r,t]=b.boxes[0],im=slots[b.n-1].img,c=el('canvas','art');c.width=Math.ceil(im.naturalWidth*(r-x)/100);c.height=Math.ceil(im.naturalHeight*(t-y)/100);
 c.getContext('2d').drawImage(im,im.naturalWidth*x/100,im.naturalHeight*y/100,c.width,c.height,0,0,c.width,c.height);
 c.style.width=Math.min(100,(r-x)*1.32)+'%';return c;
}
function action(label,callback){
 const bt=el('button','',label);bt.onclick=async e=>{e.stopPropagation();try{await callback()}catch(ex){toast(ex.message)}};return bt;
}
function block(b){
 let d=el('div','block '+b.kind+(b.can&&!b.zh?' pending':''));d.dataset.idx=b.n+'-'+b.id;d.id='b'+d.dataset.idx;d.tabIndex=0;
 if(b.grid){
  d.style.gridColumn=b.grid.col+' / '+b.grid.colEnd;
  d.style.gridRow=b.grid.row+' / '+b.grid.rowEnd;
  d.setAttribute('role','cell');
 }
 if(['table','figure','formula'].includes(b.kind)){
  d.append(crop(b));
  if(b.kind!=='formula'){
   const tools=el('div','tools');
   tools.append(action('看原文',()=>viewSource({source:b.text,page:b.n,areas:b.boxes})));
   tools.append(action('识别图中文字',()=>openImageOcr(b.n,b.boxes[0])));
   d.append(tools);
  }
 }
 else{
 if(b.can&&!b.zh)d.append(el('span','label','待翻译'));
 d.append(el('span','text',b.zh||b.text));
 if(b.manual)d.append(el('span','label','已校订'));
 if(b.notes?.length)d.append(el('span','warn','△ '+b.notes.join(' · ')));
 const tools=el('div','tools');
 if(!b.manual)tools.append(action(b.zh?'重译':'翻译此段',()=>translate('single',b)));
 if(b.zh&&originalLayout)tools.append(action('看译文',()=>showPreview(d,true,true)));
 tools.append(action('看原文',()=>viewSource({
  source:b.text,page:b.n,areas:[b.grid?.bounds||b.boxes[0]],
 })));
 tools.append(action('复制原文',()=>copy(b.text)));
 if(b.zh)tools.append(action('复制译文',()=>copy(b.zh)));
 tools.append(action('校订',()=>edit(b)));d.append(tools)
 }
 d.onclick=()=>{if(!getSelection()?.toString().trim())select(slots[b.n-1],b.id,'right')};
 d.onkeydown=e=>{if(e.target===d&&e.key==='Enter')select(slots[b.n-1],b.id,'right')};
 d.ondblclick=e=>{if(originalLayout&&!e.target.closest('button')&&b.text&&b.kind!=='formula')edit(b)};
 return d;
}
async function copy(t){await navigator.clipboard.writeText(t);toast('已复制')}
function edit(b){if(busy)return;editing=b;$('original').textContent=b.text;$('edited').value=b.zh||'';$('reset').disabled=!b.manual;show('editor')}
async function saveEdit(reset){
 const text=reset?'':$('edited').value.trim();if(!text&&!reset)return toast('译文不能为空。');
 const b=await api('edit',{...blockReq(editing),text});$('editor').close();updateBlock(b,editing.n);refresh();
}
bind('commit',()=>saveEdit(false));bind('reset',()=>saveEdit(true));
function lock(on,allowRead=false){
 busy=on;stop=false;reading=allowRead;
 if(on){
  clearHighlight();
  hidePreview();
 }
 for(const id of ['open','settings','terms','more','export','num','all','pick'])$(id).disabled=on;
 $('num').disabled=on&&!reading;showPicked();refresh()
}
async function translate(scope,single){
 if(busy){if(!single){stop=true;status('将在当前段落结束后暂停…')}else toast('请先暂停当前任务。');return}
 if(!ready()){configure();return}
  const selection=scope==='picked'?[...picked.values()]:null;
 if(selection&&!selection.length)return;
 if(single)focusPage(single.n);if(!page&&!selection)return;
 const full=scope==='all',force=!!single||(!full&&!selection&&page.blocks.filter(b=>b.can).every(b=>b.zh));
 let remote=cfg.active!=='offline',target=remote?cfg.profiles[cfg.active].base:'本机离线模型';
 if((full||force&&!single||remote)&&!confirm((full?'翻译全文（'+book.count+' 页）':selection?'翻译所选 '+selection.length+' 段':single?'翻译所选段落':force?'重译本页':'翻译本页')+'？\n'+(remote?'将向 '+target+' 发送待译文字和匹配术语，可能产生费用。':'使用本机离线模型。')+'\n'+(force?'将更新机器译文，保留人工校订。':'已翻译的段落会跳过。')))return;
 lock(true,full);let count=0,skip=0,error='';
 try{
 const nums=selection?[...new Set(selection.map(b=>b.n))].sort((a,b)=>a-b):full?[current,...Array.from({length:book.count},(_,i)=>i+1).filter(n=>n!==current)]:[current];
 for(const n of nums){
 if(stop)break;
 const a=slots[n-1].data||await api('page',ctx(n));
  const jobs=single?[single]:a.blocks.filter(b=>b.can&&!b.manual&&(force||!b.zh)&&
   (!selection||selection.some(item=>item.n===n&&item.id===b.id&&item.text===b.text)));
 if(!a.blocks.some(b=>b.can)&&a.scanned)skip++;
 for(const [idx,b] of jobs.entries()){
 if(stop)break;
 status('第 '+n+' 页 · 正在翻译 '+(idx+1)+' / '+jobs.length+' 段');
 const r=await api('translate',{...ctx(n),id:b.id,machine:b.machine,force});count++;
 slots[n-1].r.querySelector('.hint')?.remove();updateBlock(r,n)
 }
 }
 }catch(e){error=e.message;toast(error)}
 finally{const paused=stop;lock(false);if(selection&&!paused&&!error)stopPicking();status(error||((paused?'已暂停':'已完成')+' · 本次翻译 '+count+' 段'+(skip?' · '+skip+' 页无可译文字':'')))}
}
const picked = new Map();
let picking = false;
let rangeStart = null;

function showPicked(){
 document.body.classList.toggle('picking',picking);
 $('pick').setAttribute('aria-pressed',String(picking));
 $('pick').textContent=picking?'退出整段多选':'整段多选';
 $('translatePicked').hidden=!picking;
 $('translatePicked').disabled=busy||!picked.size;
 $('translatePicked').textContent='翻译所选'+(picked.size?'（'+picked.size+'）':'');
 document.querySelectorAll('[data-idx]').forEach(node=>{
  node.classList.toggle('picked',picked.has(node.dataset.idx))
 });
}
function stopPicking(){
 picking=false;rangeStart=null;picked.clear();showPicked()
}
function pickParagraph(event,node){
 if(busy)return;
 const [n,id]=node.dataset.idx.split('-').map(Number);
 const blocks=slots[n-1]?.data?.blocks;
 const b=blocks?.find(item=>item.id===id);
 if(!b?.can||b.manual)return;
 if(event.shiftKey && rangeStart?.n===n){
  const low=Math.min(id,rangeStart.id),high=Math.max(id,rangeStart.id);
  for(const item of blocks)if(item.id>=low&&item.id<=high&&item.can&&!item.manual){
   picked.set(n+'-'+item.id,{n,id:item.id,text:item.text})
  }
 } else if(picked.has(node.dataset.idx))picked.delete(node.dataset.idx);
 else picked.set(node.dataset.idx,{n,id,text:b.text});
 rangeStart={n,id};
 showPicked();
}
for(const pane of [$('left'),$('right')]){
 const handle=event=>{
  if(!picking||event.target.closest('.tools')||(pane===R&&!originalLayout&&getSelection()?.toString().trim()))return;
  const node=event.target.closest('[data-idx]');
  if(!node)return;
  event.preventDefault();event.stopImmediatePropagation();
  if(event.type!=='dblclick')pickParagraph(event,node)
 };
 pane.addEventListener('click',handle,true);
 pane.addEventListener('dblclick',handle,true);
 pane.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' ')handle(e)},true);
}
bind('source-only',()=>{
 const at=anchor(L),only=document.body.classList.toggle('source-only');
 $('source-only').setAttribute('aria-pressed',String(only));
 $('source-only').textContent=only?'原译对照':'仅原文';
 hidePreview();stopPicking();clearHighlight();
 restore(L,at);
 if(!only)restore(R,at);
});
bind('pick',()=>{
 if(busy)return;
 if(picking){stopPicking();return}
 picking=true;
 clearHighlight();
 showPicked();status('点击段落多选，Shift 连选。拖动可以直接划选词句。')
});
bind('translatePicked',()=>translate('picked'));

bind('all',()=>translate('all'));bind('translate',()=>translate('page'));
bind('folder',()=>api('folder'));bind('export',()=>show('output'));
const esc=t=>String(t).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
function dataUrl(blob){return new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(blob)})}
async function output(html){
 const start=current,full=$('scope').value==='full';$('output').close();lock(true);$('translate').textContent='取消导出';
 let chunks=html?['<!doctype html><meta charset=utf-8><meta name="referrer" content="no-referrer"><title>'+esc(book.name)+'</title><style>body{margin:2%;font:17px/1.9 Microsoft YaHei,sans-serif;background:#f4f7f6;color:#223234}section{display:grid;grid-template-columns:1fr 1fr;gap:3%;margin-bottom:3em;background:white;padding:2%;break-after:page}img{width:100%;position:sticky;top:0}article{min-width:0;overflow-wrap:anywhere}small,h3{color:#08685d}p{white-space:pre-wrap}@media print{img{position:static}body{font-size:10pt}section:last-child{break-after:auto}}</style>']:['# '+book.name+'\n'];
 try{
 for(let i=full?1:start;i<=(full?book.count:start);i++){
 if(stop)return;status('正在导出第 '+i+' 页…');
 const a=await api('page',ctx(i));
 if(html){let img=await dataUrl(await api('image',ctx(i)));chunks.push('<section><div><img src="'+img+'"></div><article><small>第 '+i+' 页</small>')}
 else chunks.push('\n## 第 '+i+' 页\n\n');
 for(const b of a.blocks){
 let zh=b.zh||(b.can?'【待翻译】'+b.text:b.text||'【图表见原页】');
 if(b.notes?.length)zh+='\n〔'+b.notes.join(' · ')+'〕';
 if(html){const tag=b.kind==='title'?'h2':b.kind==='section'?'h3':'p';chunks.push('<'+tag+'>'+esc(zh)+'</'+tag+'>')}
 else chunks.push((b.text?'> '+esc(b.text).replaceAll('\n','\n> ')+'\n\n':'')+(b.zh||!b.text?esc(zh):b.can?'【待翻译】':'')+'\n\n')
 }
 if(html)chunks.push('</article></section>')
 }
 if(stop)return;
 const ext=html?'html':'md';
 const res=await fetch(ext,{method:'POST',headers:{'X-Reader':'1','X-Name':encodeURIComponent(book.name.replace(/\.(pdf|docx|doc)$/i,'')+(full?'':'-第'+start+'页'))},body:new Blob(chunks)});
 const result=await res.json();if(!res.ok)throw Error(result.error);
 toast('已保存至 '+result.path)
 }finally{lock(false)}
}
async function exportWord(){
 const request=ctx(current);
 $('output').close();
 lock(true);
 $('translate').disabled=true;
 status('正在生成可编辑 Word…');
 try{
  const result=await api('docx',request);
  const summary=result.rebuilt?'已写入 '+result.placed+' 段译文':'原位置 '+result.placed+' 段，文末附录 '+result.appendix+' 段';
  toast('已保存至 '+result.path+'。'+summary);
  return summary
 }finally{lock(false)}
}
bind('docx',async()=>status('Word 已导出。'+await exportWord()));
bind('view',switchView);bind('pdf',exportPDF);viewChange();bind('html',()=>output(true));bind('md',()=>output(false));
window.addEventListener("DOMContentLoaded",()=>{
(async()=>{await settings();await openBook(await api('info'));if(cfg.notice)toast(cfg.notice);setInterval(()=>api('ping').catch(()=>status('阅读器已断开，请重新启动')),30000)})().catch(e=>toast(e.message));
}, {once:true});
