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
 if(region)addVocabulary(selectionText(region),'',book.name+' · 第 '+region.s.n+' 页')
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
