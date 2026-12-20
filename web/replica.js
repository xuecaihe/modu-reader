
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
 if(b.zh)box.title=b.zh;else if(b.can)box.title='待翻译 · 点击选段';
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

