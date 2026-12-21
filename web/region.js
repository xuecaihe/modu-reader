let region = null, nativeSelection = null, gesture = null, suppressRegionClick = false;
let imageSelecting=false,imageDrag=null,imageOcr=null,ocrLanguage='en-US';
const regionMenu=$('region-menu'), rangePanel=$('range-result');
function clearRegion(){
 if(region){region.layer.remove();region=null}
 nativeSelection=null;gesture=null;regionMenu.hidden=true;
}
async function sourceWords(s){
 if(s.regionWords)return s.regionWords;
 const pageData=s.data;
 const payload=await api('words',ctx(s.n));
 if(s!==slots[s.n-1] || pageData!==s.data)return [];
 s.regionWords=payload.words.map((word,i)=>{
  const [x,y,r,b]=word.box, cx=(x+r)/2,cy=(y+b)/2;
  const paragraph=pageData.blocks.find(p=>p.boxes.some(q=>cx>=q[0]&&cx<=q[2]&&cy>=q[1]&&cy<=q[3]));
  return {...word,order:i,paragraph:paragraph?.id ?? pageData.blocks.length+i}
 }).sort((a,b)=>a.paragraph-b.paragraph || a.order-b.order);
 return s.regionWords;
}
function relativePoint(s,e){
 const r=s.l.getBoundingClientRect();
 return [100*(e.clientX-r.left)/r.width,100*(e.clientY-r.top)/r.height];
}
function nearestWord(words,[x,y]){
 let closest=-1,distance=Infinity;
 words.forEach(({box:[l,t,r,b]},i)=>{
  const dx=Math.max(l-x,0,x-r),dy=Math.max(t-y,0,y-b);
  const d=dx*dx+dy*dy*7;
  if(d<distance){closest=i;distance=d}
 });
 return closest;
}
function selectionText(selection){
 let text='',previous=null;
 for(const i of selection.indices){
  const word=selection.words[i];
  if(previous && word.line===previous.line)text+=' ';
  else if(previous && word.paragraph===previous.paragraph && /[A-Za-z]-$/.test(text) && /^[a-z]/.test(word.text))text=text.slice(0,-1);
  else if(previous)text+=word.paragraph===previous.paragraph?' ':'\n\n';
  text+=word.text;
  previous=word;
 }
 return text;
}
function drawRegion(){
 const {layer,words,indices}=region;
 layer.replaceChildren();
 const rows=new Map();
 for(const i of indices){
  const w=words[i],k=w.paragraph+':'+w.line;
  if(!rows.has(k))rows.set(k,w.box.slice());
  else {const b=rows.get(k);b[0]=Math.min(b[0],w.box[0]);b[1]=Math.min(b[1],w.box[1]);b[2]=Math.max(b[2],w.box[2]);b[3]=Math.max(b[3],w.box[3])}
 }
 for(const [x,y,r,b] of rows.values()){
  const mark=el('span','region-mark');
  Object.assign(mark.style,{top:y+'%',left:x+'%',width:(r-x)+'%',height:(b-y)+'%'});
  layer.append(mark)
 }
 for(const [side,i] of [['start',indices[0]],['end',indices.at(-1)]]){
  const [x,y,r,b]=words[i].box,handle=el('button','region-handle');
  handle.dataset.edge=side;handle.type='button';
  handle.title=side==='start'?'拖动调整选区起点':'拖动调整选区终点';
  handle.setAttribute('aria-label',handle.title);
  handle.style.left=(side==='start'?x:r)+'%';
  handle.style.top=b+'%';
  layer.append(handle);
 }
 $('region-count').textContent=indices.length+' 个词';
}
function showRegion(g,e){
 const {s,words}=g;
 if(!words.length||g.startWord<0)return;
 const point=relativePoint(s,e),to=nearestWord(words,point);
 const from=g.startWord;
 let indices;
 if(g.edge){
  const a=g.edge==='start'?Math.min(to,g.other):g.other;
  const b=g.edge==='end'?Math.max(to,g.other):g.other;
  indices=Array.from({length:b-a+1},(_,i)=>a+i);
 }else{
  const low=Math.min(from,to),high=Math.max(from,to);
  if(!g.paragraph)indices=Array.from({length:high-low+1},(_,i)=>low+i);
  else{
   const ids=new Set(words.slice(low,high+1).map(w=>w.paragraph));
   indices=words.flatMap((w,i)=>ids.has(w.paragraph)?[i]:[])
  }
 }
 if(region?.s!==s){if(region)region.layer.remove(); const layer=el('div','region-layer');s.l.append(layer);region={s,layer}}
 Object.assign(region,{words,indices});
 nativeSelection=null;drawRegion();hidePreview();
}
function openRegionMenu(x,y){
 $('region-paragraph').hidden=!!nativeSelection;
 $('translate-region').hidden=!!nativeSelection?.translated;
 $('read-region-source').textContent=nativeSelection?.translated?'看对应原段':'看原文';
 regionMenu.hidden=false;
 const margin=12,{offsetWidth:width,offsetHeight:height}=regionMenu;
 regionMenu.style.left=Math.max(margin,Math.min(x,innerWidth-width-margin))+'px';
 regionMenu.style.top=Math.max(margin,Math.min(y+12,innerHeight-height-margin))+'px';
}
function showOriginalCrop(holder,page,areas){
 const image=slots[page-1]?.img;
 holder.replaceChildren();
 if(image?.naturalWidth&&areas.length){
  const bounds=areas.reduce(([l,t,r,b],[x,y,z,w])=>[Math.min(l,x),Math.min(t,y),Math.max(r,z),Math.max(b,w)]);
  const [l,t,r,b]=bounds.map((v,i)=>i<2?Math.max(0,v-2):Math.min(100,v+2));
  const x=image.naturalWidth*l/100,y=image.naturalHeight*t/100;
  const width=image.naturalWidth*(r-l)/100,height=image.naturalHeight*(b-t)/100;
  const canvas=el('canvas','source-crop');
  canvas.setAttribute('aria-label','第 '+page+' 页原文区域');
  canvas.width=Math.max(1,Math.round(width));canvas.height=Math.max(1,Math.round(height));
  canvas.getContext('2d').drawImage(image,x,y,width,height,0,0,canvas.width,canvas.height);
  holder.append(el('p','source-page','第 '+page+' 页'),canvas);
 }
}
function viewSource({source,page,areas=[]}){
 $('source-output').textContent=source;
 const holder=$('source-images');
 showOriginalCrop(holder,page,areas);
 $('source-extracted').open=!holder.childElementCount;
 show('source-result');
}
bind('copy-source',()=>copy($('source-output').textContent));
function selectedRegion(){
 if(nativeSelection)return nativeSelection;
 if(!region)return null;
 const text=selectionText(region);
 return {text,source:text,page:region.s.n,translated:false,areas:region.indices.map(i=>region.words[i].box)};
}
bind('read-region-source',()=>{const selected=selectedRegion();if(selected)viewSource(selected)});
bind('region-paragraph',()=>{
 if(!region)return;
 const ids=new Set(region.indices.map(i=>region.words[i].paragraph));
 region.indices=region.words.flatMap((word,i)=>ids.has(word.paragraph)?[i]:[]);
 drawRegion();
});
for(const pane of [L,R])pane.addEventListener('scroll',()=>{regionMenu.hidden=true});
window.addEventListener('resize',()=>{regionMenu.hidden=true});
function nearText(s,words,point){
 const i=nearestWord(words,point);
 if(i<0)return -1;
 const [x,y]=point,[l,t,r,b]=words[i].box;
 return x>=l-1&&x<=r+1&&y>=t-.6&&y<=b+.6?i:-1;
}
function resetGesture(){
 gesture=null;
 regionMenu.hidden=true;
}
$('left').addEventListener('pointerdown',e=>{
 if(imageSelecting || e.button!==0 || e.pointerType!=='mouse')return;
 const sheet=e.target.closest('.sheet'),s=slots[Number(sheet?.dataset.n)-1];
 if(!s?.data)return;
 const edge=e.target.closest('.region-handle')?.dataset.edge;
 const other=edge&&region?.indices[edge==='start'?region.indices.length-1:0];
 const g={s,edge,other,paragraph:e.shiftKey,x:e.clientX,y:e.clientY,pointer:e.pointerId,point:relativePoint(s,e)};
 resetGesture();gesture=g;
 g.pending=sourceWords(s).then(words=>{g.words=words;g.startWord=edge?nearestWord(words,g.point):nearText(s,words,g.point)}).catch(error=>{g.error=error});
 if(edge){e.preventDefault();$('left').setPointerCapture(e.pointerId)}
});
window.addEventListener('pointermove',e=>{
 const g=gesture;
 if(!g||g.pointer!==e.pointerId||(!g.edge&&Math.hypot(e.clientX-g.x,e.clientY-g.y)<6))return;
 g.dragged=true;
 if(g.words?.length&&g.startWord>=0){if(picking)stopPicking();showRegion(g,e)}
});
window.addEventListener('pointerup',async e=>{
 const g=gesture;if(!g||g.pointer!==e.pointerId)return;
 gesture=null;
 if(!g.dragged){if(!g.edge)clearRegion();else openRegionMenu(e.clientX,e.clientY);return}
 suppressRegionClick=true;setTimeout(()=>suppressRegionClick=false,0);
 try{await g.pending;if(g.error)throw g.error;if(g.s===slots[g.s.n-1]&&g.startWord>=0){if(picking)stopPicking();showRegion(g,e);openRegionMenu(e.clientX,e.clientY)}}catch(error){toast(error.message)}
});
window.addEventListener('pointercancel',()=>gesture=null);
$('left').addEventListener('click',e=>{
 if(suppressRegionClick){e.preventDefault();e.stopImmediatePropagation()}
},true);
async function chooseWord(e){
 if(imageSelecting)return;
 const node=e.target.closest('.sheet'),s=slots[Number(node?.dataset.n)-1];
 if(!s?.data)return;
 e.preventDefault();
 try{
  const words=await sourceWords(s);
  if(s!==slots[s.n-1]||!words.length)return;
  const index=nearText(s,words,relativePoint(s,e));
  if(index<0){clearRegion();return}
  if(picking)stopPicking();
  if(region?.s!==s||!region.indices.includes(index))showRegion({s,words,startWord:index},e);
  openRegionMenu(e.clientX,e.clientY)
 }catch(error){toast(error.message)}
}
$('left').addEventListener('contextmenu',chooseWord);
$('left').addEventListener('dblclick',chooseWord);
bind('clear-region',clearRegion);
bind('translate-region',async()=>{
 const selected=selectedRegion();
 if(!selected||selected.translated||busy)return;
 const {text,page:pageNumber}=selected;
 if(!text.trim())return;
 const request={...ctx(pageNumber),text};
 $('translate-region').disabled=true;
 let locked=false;
 try{
  let result=await api('translate-region',{...request,cache_only:true});
  if(request.doc!==book.doc)return;
  if(!result.cached){
   if(busy)return;
   if(!ready()){configure();return}
   const remote=cfg.active!=='offline';
   if(remote&&!confirm('将向 '+cfg.profiles[cfg.active].base+' 发送选中文字，可能产生费用。继续？'))return;
   lock(true);locked=true;
   status('正在翻译选区…');
   result=await api('translate-region',request);
  }
  const origin=book.name+' · 第 '+pageNumber+' 页';
  $('region-origin').textContent=origin;$('region-source').textContent=text;$('region-output').textContent=result.zh;
  show('range-result')
 }finally{$('translate-region').disabled=false;if(locked)lock(false)}
});
bind('copy-region',()=>copy($('region-output').textContent));
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!rangePanel.open)clearRegion()});

function selectRightText(){
 if(originalLayout)return;
 const selection=getSelection();
 if(!selection||selection.isCollapsed||!selection.rangeCount||!R.contains(selection.anchorNode)||!R.contains(selection.focusNode))return;
 const range=selection.getRangeAt(0);
 const hits=[];
 for(const span of R.querySelectorAll('.block .text')){
  if(!range.intersectsNode(span))continue;
  const part=document.createRange();
  part.selectNodeContents(span);
  if(span.contains(range.startContainer))part.setStart(range.startContainer,range.startOffset);
  if(span.contains(range.endContainer))part.setEnd(range.endContainer,range.endOffset);
  const text=part.toString().trim();
  if(!text)continue;
  const [n,id]=span.closest('[data-idx]').dataset.idx.split('-').map(Number);
  const block=slots[n-1]?.data?.blocks.find(entry=>entry.id===id);
  if(block)hits.push({n,block,text});
 }
 if(!hits.length)return;
 if(picking)stopPicking();
 clearRegion();
 clearHighlight();
 nativeSelection={
  text:hits.map(hit=>hit.text).join('\n\n'),
  source:hits.map(({block,text})=>block.zh?block.text:text).join('\n\n'),
  areas:hits.filter(hit=>hit.n===hits[0].n).flatMap(hit=>hit.block.grid?[hit.block.grid.bounds]:hit.block.boxes),
  page:hits[0].n, endPage:hits.at(-1).n, translated:hits.some(hit=>!!hit.block.zh),
 };
 hidePreview();
 const rect=range.getBoundingClientRect();
 openRegionMenu(rect.left,Math.min(innerHeight-100,rect.bottom));
}
R.addEventListener('pointerup',()=>requestAnimationFrame(selectRightText));
R.addEventListener('keyup',event=>{if(event.shiftKey||event.key==='Shift')selectRightText()});
R.addEventListener('contextmenu',event=>{
 if(originalLayout||!getSelection()?.toString().trim())return;
 event.preventDefault();
 selectRightText();
});
regionMenu.addEventListener('pointerdown',event=>{if(event.target.closest('button'))event.preventDefault()});
document.addEventListener('pointerdown',event=>{
 if(nativeSelection&&!regionMenu.contains(event.target)&&!event.target.closest('dialog'))clearRegion();
});

function setImagePicking(on){
 imageSelecting=on;
 $('image-ocr-select').setAttribute('aria-pressed',String(on));
 $('image-ocr-select').textContent=on?'取消框选':'图中文字';
 L.classList.toggle('image-ocr-picking',on);
 if(!on&&imageDrag){imageDrag.mark.remove();imageDrag=null}
}
bind('image-ocr-select',()=>{
 if(!imageSelecting)clearRegion();
 setImagePicking(!imageSelecting);
 if(imageSelecting)status('在左栏拖动鼠标，框住要识别的图表文字。');
});
function imageBounds(drag,event){
 const end=relativePoint(drag.s,event).map(v=>Math.max(0,Math.min(100,v)));
 return [Math.min(drag.start[0],end[0]),Math.min(drag.start[1],end[1]),
         Math.max(drag.start[0],end[0]),Math.max(drag.start[1],end[1])];
}
L.addEventListener('pointerdown',event=>{
 if(!imageSelecting||event.button!==0)return;
 const node=event.target.closest('.sheet'),s=slots[Number(node?.dataset.n)-1];
 if(!s?.data)return;
 event.preventDefault();
 const mark=el('div','image-ocr-box');
 s.l.append(mark);
 imageDrag={s,mark,start:relativePoint(s,event).map(v=>Math.max(0,Math.min(100,v)))};
 L.setPointerCapture(event.pointerId);
});
L.addEventListener('pointermove',event=>{
 if(!imageDrag)return;
 const [x,y,r,b]=imageBounds(imageDrag,event);
 Object.assign(imageDrag.mark.style,{left:x+'%',top:y+'%',width:(r-x)+'%',height:(b-y)+'%'});
});
L.addEventListener('pointerup',event=>{
 if(!imageDrag)return;
 const box=imageBounds(imageDrag,event),{s}=imageDrag;
 setImagePicking(false);
 suppressRegionClick=true;setTimeout(()=>suppressRegionClick=false,0);
 if(box[2]-box[0]<1||box[3]-box[1]<1)return toast('选区太小，请重新框选。');
 openImageOcr(s.n,box).catch(error=>toast(error.message));
});
L.addEventListener('pointercancel',()=>setImagePicking(false));
document.addEventListener('keydown',event=>{if(event.key==='Escape')setImagePicking(false)});
async function openImageOcr(page,box,wholePage=false){
 const request={...ctx(page),box};
 const languageSelect=$('image-ocr-language'),result=$('image-ocr-status');
 const {languages}=await api('ocr-languages');
 if(request.doc!==book.doc)return;
 imageOcr=request;
 languageSelect.replaceChildren(...languages.map(({tag,name})=>{
  const option=el('option','',name);option.value=tag;return option;
 }));
 if(languages.some(language=>language.tag===ocrLanguage))languageSelect.value=ocrLanguage;
 $('image-ocr-run').disabled=!languages.length;
 $('image-ocr-page').hidden=!wholePage;
 $('image-ocr-page').disabled=!languages.length;
 $('image-ocr-text').value='';
 $('image-ocr-translation').textContent='';
 result.textContent=languages.length?'识别在本机完成。其他语言可在 Windows 的语言选项中安装文字识别组件。':'Windows 未安装可用的文字识别语言。';
 showOriginalCrop($('image-ocr-original'),page,[box]);
 show('image-ocr-dialog');
}
bind('image-ocr-run',async()=>{
 if(!imageOcr)return;
 const button=$('image-ocr-run'),statusNode=$('image-ocr-status');
 const req=imageOcr;
 ocrLanguage=$('image-ocr-language').value;
 $('image-ocr-translation').textContent='';
 statusNode.textContent='正在本地识别…';
 button.disabled=true;
 try{
  const ocr=await api('ocr-region',{...req,language:ocrLanguage});
  if(imageOcr===req){$('image-ocr-text').value=ocr.text;statusNode.textContent='识别完成，可校正文字后再翻译。'}
 }catch(error){statusNode.textContent=error.message}
 finally{button.disabled=false}
});
bind('image-ocr-page',async()=>{
 if(!imageOcr)return;
 ocrLanguage=$('image-ocr-language').value;
 $('image-ocr-dialog').close();
 await go(imageOcr.page,{ocr:ocrLanguage});
});
bind('image-ocr-translate',async()=>{
 if(!imageOcr||busy)return;
 const field=$('image-ocr-text');
 const selected=field.value.slice(field.selectionStart,field.selectionEnd);
 const text=(selected||field.value).trim();
 if(!text)return toast('请先识别图片文字。');
 const request={...imageOcr,text};
 const button=$('image-ocr-translate');
 button.disabled=true;
 try{
  let result=await api('translate-region',{...request,cache_only:true});
  if(!result.cached){
   if(!ready())return toast('请先配置自己的翻译 API 或离线模型。');
   if(cfg.active!=='offline'&&!confirm('将识别出的文字发送到 '+cfg.profiles[cfg.active].base+' 翻译。继续？'))return;
   result=await api('translate-region',request);
  }
  $('image-ocr-translation').textContent=result.zh;
 }finally{button.disabled=false}
});
