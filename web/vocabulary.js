let vocabState={words:[],today:''}, vocabEditing=null, reviewQueue=[], reviewCurrent=null;
function addVocabulary(text='', meaning='', source=''){
 if(text.length>160){toast('请缩小选区，词书适合保存单词或短语。');return}
 vocabEditing=null;
 $('vocab-term').value=text;$('vocab-meaning').value=meaning;
 $('vocab-source').value=source;
 if($('range-result').open)$('range-result').close();
 if($('vocab-dialog').open)$('vocab-dialog').close();
 show('vocab-edit')
}
async function loadVocabulary(){
 vocabState=await api('vocab-list');
 drawVocabulary();
}
function drawVocabulary(){
 const q=$('vocab-search').value.trim().toLowerCase(), list=$('vocab-list');
 list.replaceChildren();
 const due=vocabState.words.filter(w=>w.due<=vocabState.today&&w.meaning);
 $('vocab-due').textContent=due.length+' 个词待复习';
 $('vocab-review').disabled=!due.length;
 for(const word of vocabState.words.filter(w=>[w.term,w.meaning,w.source].some(t=>t.toLowerCase().includes(q)))){
  const row=el('li','vocab-row'), info=el('div');
  info.append(el('strong','',word.term),el('div','',word.meaning||'还未添加释义'));
  if(word.source)info.append(el('small','',word.source));
  const edit=el('button','','编辑'), remove=el('button','','删除');
  edit.onclick=()=>{addVocabulary(word.term,word.meaning,word.source);vocabEditing=word.id};
  remove.onclick=async()=>{
   if(!confirm('从词书删除「'+word.term+'」？'))return;
   try{await api('vocab-delete',{id:word.id});await loadVocabulary()}catch(e){toast(e.message)}
  };
  row.append(info,edit,remove);list.append(row)
 }
 if(!list.children.length)list.append(el('li','hint',q?'没有匹配的词条。':'选中文字后点「加到词书」，或手动添加。'));
}
function showReview(){
 reviewCurrent=reviewQueue.shift();
 $('review-term').textContent=reviewCurrent?.term||'本轮复习完成';
 $('review-meaning').textContent=reviewCurrent?.meaning||'';
 $('review-meaning').hidden=true;
 $('review-reveal').hidden=!reviewCurrent;
 $('review-grade').hidden=true;
}
async function grade(known){
 if(!reviewCurrent)return;
 const word=reviewCurrent;
 reviewCurrent=null;
 try{await api('vocab-grade',{id:word.id,known}); showReview()}
 catch(e){reviewCurrent=word;throw e}
}
bind('vocab',async()=>{await loadVocabulary();show('vocab-dialog')});
bind('vocab-add',()=>addVocabulary());
$('vocab-search').oninput=drawVocabulary;
bind('vocab-save',async()=>{
 await api('vocab-save',{id:vocabEditing,term:$('vocab-term').value,meaning:$('vocab-meaning').value,source:$('vocab-source').value});
 $('vocab-edit').close();await loadVocabulary();show('vocab-dialog');toast('已保存到我的词书')
});
bind('vocab-review',()=>{
 reviewQueue=vocabState.words.filter(w=>w.due<=vocabState.today&&w.meaning);
 $('vocab-dialog').close();showReview();show('vocab-card')
});
bind('review-reveal',()=>{$('review-meaning').hidden=false;$('review-grade').hidden=false;$('review-reveal').hidden=true});
bind('review-known',()=>grade(true));
bind('review-again',()=>grade(false));
bind('save-region-word',()=>{
 const selected=selectedRegion();
 if(!selected)return;
 if(selected.translated){openPaperTerms(selected);return}
 addVocabulary(selected.text,'',book.name+' · 第 '+selected.page+' 页');
});
bind('save-result-word',()=>addVocabulary($('region-source').textContent,$('region-output').textContent,$('region-origin').textContent));

let vocabularyImportFormat = '';
function closeVocabularyImport(){
 $('vocab-import-dialog').close();
 show('vocab-dialog');
}
bind('vocab-import',()=>{
 vocabularyImportFormat='';
 $('vocab-file').value='';
 $('vocab-import-text').value='';
 $('vocab-dialog').close();
 show('vocab-import-dialog');
});
bind('vocab-import-cancel',closeVocabularyImport);
$('vocab-import-dialog').addEventListener('cancel',event=>{
 event.preventDefault();
 closeVocabularyImport();
});
$('vocab-file').addEventListener('change',async ()=>{
 const file=$('vocab-file').files[0];
 if(!file)return;
 try{
  if(file.size>1_000_000)throw Error('词表文件过大，请拆分后再导入。');
  $('vocab-import-text').value=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
  vocabularyImportFormat=file.name.split('.').at(-1).toLowerCase();
 }catch(error){toast(error instanceof TypeError?'请把词表保存为 UTF-8 再导入。':error.message)}
});
bind('vocab-import-save',async()=>{
 const button=$('vocab-import-save');
 const text=$('vocab-import-text').value;
 const header=text.split(/\r?\n/).find(line=>line.trim())||'';
 const format=vocabularyImportFormat||(header.includes('\t')?'tsv':/^\s*"(?:[^"]|"")*"\s*,|^\s*[^=,]+,/.test(header)?'csv':'txt');
 button.disabled=true;
 try{
  const result=await api('vocab-import',{text,format});
  await loadVocabulary();
  closeVocabularyImport();
  toast('已导入 '+result.inserted+' 个词条，跳过 '+result.skipped+' 个重复词条');
 }finally{button.disabled=false}
});
bind('vocab-lookup',async()=>{
 const field=$('vocab-meaning'),term=$('vocab-term').value.trim();
 if(!term)return toast('先填写单词或短语。');
 if(busy)return toast('请等当前翻译完成。');
 const request={...ctx(),text:term};
 let result=await api('translate-region',{...request,cache_only:true});
 if(!result.cached){
  if(!ready())return toast('请先在翻译设置中配置你自己的 API Key 或离线模型。');
  if(cfg.active!=='offline'&&!confirm('将词条发送到 '+cfg.profiles[cfg.active].base+' 查询释义。继续？'))return;
  const button=$('vocab-lookup');
  button.disabled=true;
  try{result=await api('translate-region',request)}finally{button.disabled=false}
 }
 if(!$('vocab-edit').open||$('vocab-term').value.trim()!==term)return;
 if(field.value.trim()&&!confirm('用查到的释义替换当前内容？'))return;
 field.value=result.zh.slice(0,1000);
});

let paperTermRequest, paperTermRows=[];
const paperTermList=$('paper-terms-list');
function paperTermChecked(){
 return paperTermRows.filter((_,i)=>paperTermList.querySelector('[data-term="'+i+'"]')?.checked);
}
function updatePaperTermActions(){
 const count=paperTermChecked().length;
 $('paper-terms-save').disabled=!count;
 $('paper-terms-export').disabled=!count;
}
function openPaperTerms(selected=null){
 paperTermRequest={doc:book.doc,selected,page:selected?.page||current};
 paperTermRows=[];
 paperTermList.replaceChildren();
 updatePaperTermActions();
 $('paper-terms-from').value=$('paper-terms-to').value=paperTermRequest.page;
 $('paper-terms-from').max=$('paper-terms-to').max=book.count;
 $('paper-terms-scope').hidden=!!selected;
 $('paper-terms-info').textContent=selected
  ? (selected.translated?'从划选译文对应的原段提取英文术语。':'从划选的原文提取术语。')
  : book.name+' · 默认提取当前页，也可以指定页码范围。';
 $('paper-terms-state').textContent='';
 show('paper-terms-dialog');
}
bind('paper-terms-open',()=>openPaperTerms());
bind('extract-region-terms',()=>{const selected=selectedRegion();if(selected)openPaperTerms(selected)});
paperTermList.addEventListener('change',updatePaperTermActions);
bind('paper-terms-extract',async()=>{
 if(busy)return toast('请等待当前翻译完成。');
 if(!ready())return toast('请先在翻译设置中配置自己的 API Key 或离线模型。');
 const request=paperTermRequest,selection=request.selected;
 const from=selection?.page||Number($('paper-terms-from').value);
 const to=selection?.page||Number($('paper-terms-to').value);
 if(!Number.isInteger(from)||!Number.isInteger(to)||from<1||to<from||to>book.count||to-from>=20){
  return toast('请选择有效的页码范围，每次最多 20 页。');
 }
 if(selection&&(selection.source.length>7000||(selection.translated&&selection.text.length>2000))){
  return toast('选区过长，请缩小选区后再提取。');
 }
 if(selection?.endPage&&selection.endPage!==selection.page)return toast('请一次划选一页，或在论文术语里指定多页。');
 const remote=cfg.active!=='offline';
 if(remote&&!confirm('将向 '+cfg.profiles[cfg.active].base+' 发送'+(selection?'所选范围对应的原文':'所选页码的原文')+'用于术语提取，可能产生费用。继续？'))return;
 const button=$('paper-terms-extract'),state=$('paper-terms-state');
 button.disabled=true;
 paperTermRows=[];paperTermList.replaceChildren();updatePaperTermActions();
 const seen = new Set();
 lock(true);
 try{
  for(let n=from;n<=to;n++){
   if(!$('paper-terms-dialog').open||stop)break;
   state.textContent='正在提取第 '+n+' 页…';
   const requestBody={doc:request.doc,page:n};
   if(selection){requestBody.text=selection.source;if(selection.translated)requestBody.selected=selection.text}
   const result=await api('paper-terms',requestBody);
   for(const word of result.words){
    const key=word.term.toLowerCase();
    if(seen.has(key))continue;
    seen.add(key);
    const row=el('li'),label=el('label'),check=document.createElement('input'),content=el('span');
    check.type='checkbox';check.checked=true;check.dataset.term=paperTermRows.length;
    content.append(el('strong','',word.term),el('span','',' · '+word.meaning),el('small','',word.source));
    label.append(check,content);row.append(label);paperTermList.append(row);
    paperTermRows.push(word);
   }
  }
  state.textContent=paperTermRows.length?'找到 '+paperTermRows.length+' 个术语，勾选后可保存或导出。':'选定范围没有匹配到术语。';
 }catch(error){state.textContent=error.message}
 finally{button.disabled=false;lock(false);updatePaperTermActions()}
});
const csvCell=value=>'"'+value.replaceAll('"','""')+'"';
bind('paper-terms-save',async()=>{
 const words=paperTermChecked();
 if(!words.length)return;
 const text=words.map(({term,meaning,source})=>[term,meaning,source].map(csvCell).join(',')).join('\n');
 const result=await api('vocab-import',{text,format:'csv'});
 $('paper-terms-state').textContent='已加入词书 '+result.inserted+' 个，跳过 '+result.skipped+' 个已有词条。';
});
bind('paper-terms-export',async()=>{
 const words=paperTermChecked();
 if(!words.length)return;
 const {path}=await api('export-paper-terms',{doc:paperTermRequest.doc,page:paperTermRequest.page,words});
 $('paper-terms-state').textContent='已导出到 '+path;
});
