let region = null, gesture = null, suppressRegionClick = false;
const regionMenu=$('region-menu'), rangePanel=$('range-result');
function clearRegion(){
 if(region){region.layer.remove();region=null}
 gesture=null;regionMenu.hidden=true;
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
 if(!words.length){toast('本页没有可选择的文字层。');return}
 const point=relativePoint(s,e),to=nearestWord(words,point);
 const from=g.startWord;
 let indices;
 if(g.edge){
  const a=g.edge==='start'?Math.min(to,g.other):g.other;
  const b=g.edge==='end'?Math.max(to,g.other):g.other;
  indices=Array.from({length:b-a+1},(_,i)=>a+i);
 }else{
  const low=Math.min(from,to),high=Math.max(from,to);
  if(g.exact)indices=Array.from({length:high-low+1},(_,i)=>low+i);
  else{
   const ids=new Set(words.slice(low,high+1).map(w=>w.paragraph));
   indices=words.flatMap((w,i)=>ids.has(w.paragraph)?[i]:[])
  }
 }
 if(region?.s!==s){if(region)region.layer.remove(); const layer=el('div','region-layer');s.l.append(layer);region={s,layer}}
 Object.assign(region,{words,indices});
 drawRegion();regionMenu.hidden=false;hidePreview();
}
$('left').addEventListener('pointerdown',e=>{
 if(e.button!==0 || e.pointerType!=='mouse' || busy || picking)return;
 const sheet=e.target.closest('.sheet'),s=slots[Number(sheet?.dataset.n)-1];
 if(!s?.data)return;
 const edge=e.target.closest('.region-handle')?.dataset.edge;
 const other=edge&&region?.indices[edge==='start'?region.indices.length-1:0];
 const g={s,edge,other,exact:e.altKey,x:e.clientX,y:e.clientY,pointer:e.pointerId,point:relativePoint(s,e)};
 gesture=g;
 g.pending=sourceWords(s).then(words=>{g.words=words;g.startWord=nearestWord(words,g.point)}).catch(error=>{g.error=error});
 if(edge){e.preventDefault();$('left').setPointerCapture(e.pointerId)}
});
window.addEventListener('pointermove',e=>{
 const g=gesture;
 if(!g||g.pointer!==e.pointerId||(!g.edge&&Math.hypot(e.clientX-g.x,e.clientY-g.y)<6))return;
 g.dragged=true;
 if(g.words?.length)showRegion(g,e);
});
window.addEventListener('pointerup',async e=>{
 const g=gesture;if(!g||g.pointer!==e.pointerId)return;
 gesture=null;
 if(!g.dragged){if(!g.edge)clearRegion();return}
 suppressRegionClick=true;setTimeout(()=>suppressRegionClick=false,0);
 try{await g.pending;if(g.error)throw g.error;if(g.s===slots[g.s.n-1])showRegion(g,e)}catch(error){toast(error.message)}
});
window.addEventListener('pointercancel',()=>gesture=null);
$('left').addEventListener('click',e=>{
 if(suppressRegionClick){e.preventDefault();e.stopImmediatePropagation()}
},true);
$('left').addEventListener('contextmenu',async e=>{
 if(busy||picking)return;
 const node=e.target.closest('.sheet'),s=slots[Number(node?.dataset.n)-1];
 if(!s?.data)return;
 e.preventDefault();
 try{
  const words=await sourceWords(s);
  if(!words.length){toast('本页没有可选择的文字层。');return}
  const index=nearestWord(words,relativePoint(s,e));
  if(region?.s!==s||!region.indices.includes(index))showRegion({s,words,startWord:index},e);
  regionMenu.hidden=false; $('translate-region').focus({preventScroll:true})
 }catch(error){toast(error.message)}
});
bind('clear-region',clearRegion);
bind('translate-region',async()=>{
 if(!region||busy)return;
 if(!ready()){configure();return}
 const text=selectionText(region);
 if(!text.trim())return;
 const remote=cfg.active!=='offline';
 if(remote&&!confirm('将向 '+cfg.profiles[cfg.active].base+' 发送这段选中文字，可能产生费用。继续？'))return;
 lock(true);
 $('translate-region').disabled=true;
 try{
  status('正在翻译选区…');
  const origin=book.name+' · 第 '+region.s.n+' 页';
  const result=await api('translate-region',{...ctx(region.s.n),text});
  $('region-origin').textContent=origin;$('region-source').textContent=text;$('region-output').textContent=result.zh;
  show('range-result')
 }finally{$('translate-region').disabled=false;lock(false)}
});
bind('copy-region',()=>copy($('region-output').textContent));
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!rangePanel.open)clearRegion()});
