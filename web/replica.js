
let originalLayout=true;
function releaseReplica(s){
 clearTimeout(s.drawTimer);s.drawVersion=(s.drawVersion||0)+1;
 if(s.replicaURL)URL.revokeObjectURL(s.replicaURL);
 s.replicaURL=null
}
function redraw(s,delay=50){
 if(!originalLayout||!s.data)return;
 clearTimeout(s.drawTimer);
 const version=s.drawVersion=(s.drawVersion||0)+1;
 const pic=s.r.querySelector('.copyPage');
 if(!pic||!s.data.blocks.some(b=>b.zh))return;
 s.drawTimer=setTimeout(async()=>{
 try{
 const blob=await api('facsimile',{...ctx(s.n),scale:cfg.font/17});
 if(version!==s.drawVersion)return;
 const url=URL.createObjectURL(blob);
 if(s.replicaURL)URL.revokeObjectURL(s.replicaURL);
 s.replicaURL=url;pic.onload=()=>pic.classList.add('painted');pic.src=url
 }catch(e){toast('原版式生成失败，可切换段落版。'+e.message)}
 },delay)
}
function addReplica(s){
 s.r.style.setProperty('--aspect',s.data.width+'/'+s.data.height);
 const img=el('img','copyPage');img.src=s.img.src;img.alt='第 '+s.n+' 页译文 · 双击文字校订';
 s.r.prepend(img);
 for(const b of s.data.blocks){
 const node=$('b'+s.n+'-'+b.id);
 if(!node)continue;
 b.boxes.forEach(([x,y,r,t],index)=>{
 const box=index?el('div','box'):node;
 if(index){
 box.dataset.idx=node.dataset.idx;box.onclick=()=>select(s,b.id,'right');s.r.append(box)
 }
 Object.assign(box.style,{top:y+'%',left:x+'%',width:(r-x)+'%',height:(t-y)+'%'});
 if(x>46)box.classList.add('east');
 if(y<8)box.classList.add('low');
 })
 }
 redraw(s)
}
function viewChange(){
 document.body.classList.toggle('fixedLayout',originalLayout);
 $('view').textContent=originalLayout?'原版式 ▾':'段落版 ▾';
 $('view').title=originalLayout?'切换为段落重排阅读':'恢复原文版式';
 $('view').setAttribute('aria-pressed',String(originalLayout))
}
function switchView(){
 hidePreview();
 const at=anchor(leader);
 originalLayout=!originalLayout;viewChange();
 for(const s of slots)if(s.data){releaseReplica(s);render(s)}
 if(at){restore(L,at);restore(R,at)}
}
async function exportPDF(){
 const n=current,full=$('scope').value==='full';
 $('output').close();lock(true);$('translate').disabled=true;
 status('正在生成原版式对照 PDF…');
 try{
 const r=await api('pdf',{...ctx(n),scale:cfg.font/17,full});
 toast('已保存至 '+r.path)
 }finally{lock(false)}
}

const previewCard = document.getElementById('translation-preview');
const previewPane = document.getElementById('right');
let previewAnchor, previewTimer, previewPinned=false;

function hidePreview(){
 clearTimeout(previewTimer);
 previewAnchor?.removeAttribute('aria-describedby');
 previewAnchor = null;
 previewPinned=false;
 document.getElementById('preview-pin').setAttribute('aria-pressed','false');
 previewCard.hidden = true;
}
function showPreview(anchor,pinned=false,explicit=false){
 if(busy)return;
 if((picking&&!explicit) || !originalLayout || !anchor.isConnected || document.querySelector('dialog[open]'))return;
 const [pageNumber,blockId] = anchor.dataset.idx.split('-').map(Number);
 const block = slots[pageNumber-1]?.data?.blocks.find(b => b.id === blockId);
 if(!block?.zh){hidePreview();return}
 hidePreview();
 previewAnchor = anchor;
 previewPinned=pinned;
 document.getElementById('preview-pin').setAttribute('aria-pressed',String(pinned));
 const text=document.getElementById('preview-text');
 text.textContent=block.zh;
 text.scrollTop=0;
 previewCard.hidden = false;
 anchor.setAttribute('aria-describedby','preview-text');
 const box = anchor.getBoundingClientRect();
 const {offsetWidth:width,offsetHeight:height} = previewCard;
 const margin = 12;
 const maxX = Math.max(margin,innerWidth-width-margin);
 const maxY = Math.max(margin,innerHeight-height-margin);
 const alongside = box.left >= width+margin*2;
 const x = alongside ? box.left-width-margin : box.left;
 const y = alongside ? box.top : box.bottom+height+margin*2 <= innerHeight ? box.bottom+margin : box.top-height-margin;
 previewCard.style.left = Math.min(maxX,Math.max(margin,x))+'px';
 previewCard.style.top = Math.min(maxY,Math.max(margin,y))+'px';
}
function previewTarget(target){
 return target instanceof Element && !target.closest('.tools') ? target.closest('[data-idx]') : null;
}
function schedulePreview(anchor,delay){
 if(busy||previewPinned||!anchor||anchor===previewAnchor)return;
 clearTimeout(previewTimer);
 previewTimer=setTimeout(()=>showPreview(anchor),delay);
}
function leavePreview(){
 clearTimeout(previewTimer);
 if(previewPinned)return;
 previewTimer=setTimeout(()=>{
  const selection=getSelection();
  if(selection?.toString()&&previewCard.contains(selection.anchorNode))return;
  hidePreview();
 },400);
}
previewPane.addEventListener('pointerover', e=>{
 if(e.pointerType==='mouse')schedulePreview(previewTarget(e.target),420);
});
previewPane.addEventListener('pointerout', e=>{
 if(e.pointerType==='mouse' && previewTarget(e.target)!==previewTarget(e.relatedTarget))leavePreview();
});
previewPane.addEventListener('focusin',e=>schedulePreview(previewTarget(e.target),180));
previewPane.addEventListener('focusout',leavePreview);
previewCard.addEventListener('pointerenter',()=>clearTimeout(previewTimer));
previewCard.addEventListener('pointerdown',event=>{
 if(event.target.closest('button'))return;
 previewPinned=true;
 document.getElementById('preview-pin').setAttribute('aria-pressed','true');
});
document.getElementById('preview-pin').onclick=()=>{
 previewPinned=!previewPinned;
 document.getElementById('preview-pin').setAttribute('aria-pressed',String(previewPinned));
};
document.getElementById('preview-close').onclick=hidePreview;
document.getElementById('preview-copy').onclick=()=>copy(document.getElementById('preview-text').textContent).catch(error=>toast(error.message));
previewCard.addEventListener('pointerleave',leavePreview);
document.addEventListener('pointerdown',e=>{if(!previewCard.contains(e.target))hidePreview()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')hidePreview()});
document.addEventListener('scroll', e=>{if(!previewPinned&&!previewCard.contains(e.target))hidePreview()},true);
window.addEventListener('resize',hidePreview);
