'use strict';
// No remote libraries, analytics, localStorage, or model calls. Session token only in tab-scoped sessionStorage; no business data.
const $=id=>document.getElementById(id);
const token=location.hash.slice(1);history.replaceState(null,'',location.pathname);
let activeToken=token;
try { if(token)sessionStorage.setItem('gongwen-session',token);else activeToken=sessionStorage.getItem('gongwen-session')||''; } catch (_) { /* opaque-origin offline tests or disabled session storage */ }
let lastRoute='';
const sourceList=[];const ruleList=[];let currentTask='';let busy=false;
let formRevision=0, dirty=false, permissionEpoch=0, pendingImports=0;
let viewEpoch=0, listEpoch=0;
function draftNotice(){const old=Boolean(currentTask&&dirty);$('draft_notice').hidden=!old;$('copy_prompt').disabled=old;$('draft_notice').textContent=old?'表单有未保存修改。下面仍是旧任务的候选稿；请另存新任务后再复制起草指令。旧稿仍可下载，不会被覆盖。':'';}
function touchDraft(){formRevision++;dirty=true;draftNotice();}
function message(s){$('message').textContent=s;$('message').hidden=!s;}
function el(tag,txt,cls){const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;if(cls)x.className=cls;return x;}
function field(label,input){const l=el('label',label);l.append(input);return l;}
function input(type,value=''){const i=el('input');i.type=type;i.value=value;return i;}
function checkbox(label,checked=false){const i=input('checkbox');i.checked=checked;return {node:field(label,i),input:i};}
function requirePermission(){if(!$('authorized').checked||!$('non_sensitive').checked)throw Error('先确认使用边界，再读取文件。不确定的资料不要导入。');if(!['approved_local','approved_codex'].includes($('route').value))throw Error('请先选择本次实际获准的处理路线，再导入资料。');}
async function api(path,data){const r=await fetch(path,{method:data===undefined?'GET':'POST',headers:{'X-Session-Token':activeToken,...(data===undefined?{}:{'Content-Type':'application/json'})},body:data===undefined?undefined:JSON.stringify(data)});const obj=await r.json();if(!r.ok||obj.ok===false)throw Error(obj.hint||'操作未完成，请按项目说明联系维护人员。');return obj;}
async function download(path,name){const r=await fetch(path,{headers:{'X-Session-Token':activeToken}});if(!r.ok){const o=await r.json();throw Error(o.hint||'下载失败');}const url=URL.createObjectURL(await r.blob());const a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
async function attempt(fn){message('');try{await fn();}catch(e){message(e.message||'操作未完成');}}
function base64(bytes){let s='';for(let i=0;i<bytes.length;i+=16384)s+=String.fromCharCode(...bytes.subarray(i,i+16384));return btoa(s);}
async function addFile(file){
 requirePermission();if(sourceList.length>=10)throw Error('最多10份资料，请只选必要文件。');
 if(file.size>5*1024*1024)throw Error('文件超过5MB，请拆分。');
 const epoch=permissionEpoch,route=$('route').value;pendingImports++;
 try {
  const data={name:file.name,content_b64:base64(new Uint8Array(await file.arrayBuffer()))};
  if(epoch!==permissionEpoch)throw Error('导入期间使用边界已改变，本次内容未加入；请核对后重新选择。');
  requirePermission();
  const extracted=await api('/api/extract',{authorized:true,non_sensitive:true,route,file:data});
  if(epoch!==permissionEpoch)throw Error('导入期间使用边界已改变，本次内容未加入；请核对后重新选择。');
  requirePermission();
  if(sourceList.length>=10)throw Error('最多10份资料，请只选必要文件。');
  sourceList.push({data,extracted,facts:[]});updateRuleSources();renderSources();touchDraft();
 } finally {pendingImports--;}
}
function updateRuleSources(selected=null){
 for(const r of ruleList){const choice=selected?selected.get(r):Number(r.source.value);r.source.replaceChildren();
  sourceList.forEach((s,i)=>{const o=el('option',`${i+1}：${s.extracted.name}`);o.value=i;r.source.append(o);});
  r.source.value=String(choice);
 }
}
function removeSource(index){
 if(busy)throw Error('任务正在保存，请保存完成后再移除资料。');
 const affected=ruleList.filter(r=>Number(r.source.value)===index).length;
 if(!confirm(`从当前未保存选集中移除这份资料及关联的${affected}条口径规则吗？原文件和已经保存的旧任务不会删除。`))return;
 const selected=new Map();
 for(const r of [...ruleList]){const old=Number(r.source.value);
  if(old===index){r.holder.remove();ruleList.splice(ruleList.indexOf(r),1);}
  else selected.set(r,old>index?old-1:old);
 }
 sourceList.splice(index,1);updateRuleSources(selected);renderSources();touchDraft();
 message('已从当前选集移除资料及它的口径规则。其余资料和核对声明保持不变；保存后成为新任务。旧任务仍在本机，不会自动删除。');
}
async function openSavedTask(id){
 if(busy)throw Error('任务正在保存，请查看保存结果后再切换任务。');
 const request=++viewEpoch;
 try{const r=await api('/api/status?id='+encodeURIComponent(id));if(request!==viewEpoch)return;showResult(r);}
 catch(e){if(request===viewEpoch)throw e;}
}
function renderSources(){const box=$('sources');box.replaceChildren();if(!sourceList.length)box.append(el('p','尚无资料；请先确认使用边界，再导入本次必要文件。','empty'));sourceList.forEach((s,idx)=>{
 const section=el('section',undefined,'source');section.append(el('h3',`资料 ${idx+1}：${s.extracted.name}`));
 const remove=el('button','移除这份资料','secondary');remove.type='button';remove.onclick=()=>attempt(async()=>removeSource(idx));section.append(remove);
 for(const w of s.extracted.warnings)section.append(el('p',w,'hint'));
 s.extracted.paragraphs.forEach((quote,pi)=>{
 const old=s.facts[pi]||{};const f=el('div',undefined,'fact');f.append(el('p',`第 ${pi+1} 段`),el('div',quote,'quote'));
 const controls=el('div',undefined,'fact-controls');const use=checkbox('本次使用',old.use===undefined?true:old.use);use.node.className='check';
 const conf=checkbox('我已核对这条内容',old.confirmed||false);conf.node.className='check';
 const must=checkbox('本篇必须写到',old.must_include||false);must.node.className='check';controls.append(use.node,conf.node,must.node);f.append(controls);
 const select=el('select');[['current','本期进展'],['comparison','历史比较'],['background','背景说明'],['plan','已确认安排']].forEach(([v,n])=>{const o=el('option',n);o.value=v;select.append(o);});select.value=old.role||'current';
 const start=input('date',old.start===undefined?$('period_start').value:old.start);const end=input('date',old.end===undefined?$('period_end').value:old.end);
 const row=el('div',undefined,'grid three');row.append(field('这条资料属于',select),field('事实／执行开始日',start),field('事实／执行结束日',end));f.append(row);
 const state={source:idx,paragraph:pi,use:use.input.checked,confirmed:conf.input.checked,must_include:must.input.checked,role:select.value,start:start.value,end:end.value};s.facts[pi]=state;
 const sync=()=>Object.assign(state,{use:use.input.checked,confirmed:conf.input.checked,must_include:must.input.checked,role:select.value,start:start.value,end:end.value});
 [use.input,conf.input,must.input].forEach(i=>i.addEventListener('change',sync));[start,end].forEach(i=>{const changed=()=>{conf.input.checked=false;sync();};i.addEventListener('input',changed);i.addEventListener('change',changed);});select.addEventListener('change',()=>{start.value='';end.value='';conf.input.checked=false;sync();});
 section.append(f);});box.append(section);});}
function addRule(initial=null){if(ruleList.length>=20)throw Error('本次最多20条口径规则，请只保留必要项。');if(!sourceList.length)throw Error('请先添加规则的原文来源。');const holder=el('div',undefined,'rule');const source=el('select');sourceList.forEach((s,i)=>{const o=el('option',`${i+1}：${s.extracted.name}`);o.value=i;source.append(o);});
 const text=el('textarea'),quote=el('textarea'),reason=el('textarea');[text,quote,reason].forEach(x=>{x.rows=2;x.maxLength=3000;});reason.maxLength=1000;
 const from=input('date'),until=input('date'),at=input('date',$('as_of').value);const confirm=checkbox('我已核对原文、适用范围和适用时点');confirm.node.className='check';
 holder.append(field('依据来自哪份资料',source),field('本次采用的规则内容',text),field('逐字复制依据原文（须能唯一定位）',quote));const dates=el('div',undefined,'grid three');dates.append(field('起效日期',from),field('到期日期（无固定期限留空）',until),field('本次按哪天判断适用',at));holder.append(dates,field('适用范围与选择此时点的理由',reason),confirm.node);
 if(initial){source.value=String(initial.source);text.value=initial.text;quote.value=initial.quote;reason.value=initial.reason;from.value=initial.valid_from||'';until.value=initial.valid_until||'';at.value=initial.applies_on||'';confirm.input.checked=initial.confirmed===true;}
 [source,text,quote,reason,from,until,at].forEach(i=>{i.addEventListener('input',()=>{confirm.input.checked=false;});i.addEventListener('change',()=>{confirm.input.checked=false;});});
 const record={holder,source,text,quote,reason,from,until,at,confirm};ruleList.push(record);const remove=el('button','删除这条规则','secondary');remove.type='button';remove.onclick=()=>{holder.remove();ruleList.splice(ruleList.indexOf(record),1);touchDraft();};holder.append(remove);$('rules').append(holder);}
function payload(){if(pendingImports)throw Error('仍有资料正在导入，请核对导入结果后再保存。');requirePermission();if(!sourceList.length)throw Error('请先选择至少一份本次必要资料，再保存任务。');const obj={};['title','recipient','kind','required_points','unit_requirements','style_requirements','unknowns','period_start','period_end','as_of','route','structure'].forEach(id=>obj[id]=$(id).value);obj.target_chars=Number($('target_chars').value);obj.authorized=$('authorized').checked;obj.non_sensitive=$('non_sensitive').checked;obj.sources=sourceList.map(s=>s.data);obj.facts=sourceList.flatMap(s=>s.facts.filter(f=>f.use).map(({use,...rest})=>rest));if(!obj.facts.length)throw Error('请至少选择一条本次使用的资料段落。');obj.rules=ruleList.map(r=>({source:Number(r.source.value),text:r.text.value,quote:r.quote.value,reason:r.reason.value,valid_from:r.from.value,valid_until:r.until.value,applies_on:r.at.value,confirmed:r.confirm.input.checked}));return obj;}
function showResult(r){currentTask=r.task_id;$('result').hidden=false;$('task_label').textContent='任务编号：'+r.task_id+'（修改要求请另存新任务，原版保留）';$('status_label').textContent='资料状态：'+r.status;$('prompt').value=r.prompt;
 $('reminders').replaceChildren();for(const item of r.reminders){const d=el('div',undefined,'reminder');d.append(el('strong',`${item.level}｜${item.title}`),el('p',item.action));$('reminders').append(d);}renderDeliveries(r.versions||[]);draftNotice();$('adopted').textContent=r.adopted_structure==='plain'?'已采用：不加小标题。事实分类仍保留用于核对。':r.adopted_structure==='role_sections'?'已采用：按证据分组添加小标题。':'';}
function renderDeliveries(versions){const taskForLinks=currentTask;$('deliveries').replaceChildren();if(!versions.length){$('deliveries').append(el('p','还没有候选稿。这不是“自动写稿失败”：本页只整理资料，请在获准的 Codex 会话完成起草。','hint'));return;}
 for(const v of versions){const d=el('div',undefined,'delivery');d.append(el('strong',v.version+' · '+v.status));if(v.available===false){d.append(el('p','此版本不可用，请保留文件交由维护人员检查；可继续下载其他正常版本。','hint'));$('deliveries').append(d);continue;}const a=el('div',undefined,'actions');[['review','内容审校清单','内容审校清单.md'],['docx','下载Word候选稿','候选稿.docx'],['evidence','查看逐段依据','逐段依据.md'],['reminders','送审前提醒','送审前提醒.md'],['changes','修改说明','修改说明.md']].forEach(([kind,label,name])=>{const b=el('button',label,'secondary');b.onclick=()=>attempt(()=>download(`/api/download?id=${taskForLinks}&version=${v.version}&kind=${kind}`,name));a.append(b);});d.append(a);$('deliveries').append(d);}}
$('files').onchange=()=>attempt(async()=>{for(const f of $('files').files)await addFile(f);$('files').value='';});
$('add_paste').onclick=()=>attempt(async()=>{const s=$('paste_text').value;if(!s.trim())throw Error('请先粘贴获准原文。');const file=new File([s],$('paste_name').value,{type:'text/plain'});await addFile(file);if($('paste_text').value===s)$('paste_text').value='';});
$('add_rule').onclick=()=>attempt(async()=>{addRule();touchDraft();});
$('taskform').onsubmit=e=>{e.preventDefault();attempt(async()=>{if(busy)return;busy=true;$('save').disabled=true;$('progress').textContent='正在检查并保存…';try{const data=payload(),savedRevision=formRevision,request=++viewEpoch;const r=await api('/api/create',data);if(request!==viewEpoch)return;if(formRevision===savedRevision)dirty=false;showResult(r);$('result').scrollIntoView({behavior:'smooth'});}finally{busy=false;$('save').disabled=false;$('progress').textContent='';}});};
$('copy_prompt').onclick=()=>attempt(async()=>{if(navigator.clipboard){await navigator.clipboard.writeText($('prompt').value);message('已复制。请仅在获准的项目会话中使用。');}else{$('prompt').select();message('请复制已选中的指令。');}});
$('outline').onclick=()=>attempt(()=>download('/api/outline?id='+currentTask,'待核提纲.md'));
$('refresh').onclick=()=>attempt(()=>openSavedTask(currentTask));
const today=new Date();const local=new Date(today.getTime()-today.getTimezoneOffset()*60000).toISOString().slice(0,10);$('as_of').value=local;
if(!activeToken)message('会话口令缺失，请从启动窗口重新打开工作台；不要直接打开HTML文件。');

$('save_defaults').onclick=()=>attempt(async()=>{requirePermission();if(!confirm('只保存用途、单位要求和表达习惯到本机，下次作为待核对建议。确定保存吗？'))return;
 const o={authorized:true,non_sensitive:true,confirm_save:true};['recipient','unit_requirements','style_requirements'].forEach(k=>o[k]=$(k).value);const r=await api('/api/defaults',o);message(r.hint);});
if(activeToken)attempt(async()=>{const initialRevision=formRevision;const r=await api('/api/defaults');if(formRevision!==initialRevision)return;for(const [k,v] of Object.entries(r.preferences)){if(['recipient','unit_requirements','style_requirements'].includes(k))$(k).value=v;}if(Object.keys(r.preferences).length)message('已带入本机常用要求，请核对是否适合这次任务。授权和事实没有自动确认。');});

// A later route change invalidates route-specific declarations, not unchanged fact content.
$('route').addEventListener('change',()=>{const next=$('route').value;if(lastRoute && next!==lastRoute){$('authorized').checked=false;$('non_sensitive').checked=false;message('处理路线已改变，请按新路线重新确认使用边界；原资料核对不会自动当成新授权。');}lastRoute=next;});
async function showTasks(offset=0){const request=++listEpoch;const r=await api('/api/tasks?offset='+offset);if(request!==listEpoch)return;const box=$('task_list');box.replaceChildren();if(!r.tasks.length)box.append(el('p','暂无已保存任务。'));
 for(const t of r.tasks){const d=el('div',undefined,'delivery');d.append(el('strong',t.title),el('p',t.task_id+' · '+t.status));if(t.available){const open=el('button','继续查看／下载','secondary');open.type='button';open.onclick=()=>attempt(()=>openSavedTask(t.task_id));const edit=el('button','继续编辑为新任务','secondary');edit.type='button';edit.onclick=()=>attempt(()=>resumeTask(t.task_id));d.append(open,edit);}box.append(d);}
 if(r.next_offset!==null){const more=el('button','下一页','secondary');more.onclick=()=>attempt(()=>showTasks(r.next_offset));box.append(more);}if(offset>0){const back=el('button','返回第一页','secondary');back.onclick=()=>attempt(()=>showTasks(0));box.append(back);}}
async function resumeTask(id){if(busy)throw Error('任务正在保存，请查看保存结果后再载入其他任务。');if(dirty&&!confirm('当前表单有未保存内容。放弃这些修改并载入旧任务吗？已保存的原件和版本不会删除。'))return;const startRevision=formRevision,request=++viewEpoch;let r;try{r=await api('/api/resume?id='+encodeURIComponent(id));}catch(e){if(request===viewEpoch)throw e;else return;}if(request!==viewEpoch)return;if(formRevision!==startRevision)throw Error('载入期间表单又有修改，未替换当前内容。请确认后重新打开。');const p=r.payload;permissionEpoch++;
 for(const k of ['title','recipient','kind','target_chars','required_points','unit_requirements','style_requirements','unknowns','period_start','period_end','as_of','route','structure'])if($(k))$(k).value=p[k]||'';
 $('authorized').checked=false;$('non_sensitive').checked=false;lastRoute=p.route;
 sourceList.splice(0);ruleList.splice(0);$('rules').replaceChildren();
 p.sources.forEach((data,i)=>{const facts=r.extracted[i].paragraphs.map((_,j)=>({source:i,paragraph:j,use:false,confirmed:false,must_include:false,role:'current',start:'',end:''}));p.facts.filter(f=>f.source===i).forEach(f=>facts[f.paragraph]={...f,use:true,start:f.start||'',end:f.end||''});sourceList.push({data,extracted:r.extracted[i],facts});});
 renderSources();for(const rule of p.rules)addRule(rule);$('result').hidden=true;currentTask='';touchDraft();message(r.hint);$('permission').scrollIntoView({behavior:'smooth'});}
$('list_tasks').onclick=()=>attempt(()=>showTasks());
$('open_task').onclick=()=>attempt(()=>openSavedTask($('task_id').value.trim()));
$('resume_task').onclick=()=>attempt(()=>resumeTask($('task_id').value.trim()));
$('edit_current').onclick=()=>attempt(()=>resumeTask(currentTask));
$('reconnect').onclick=()=>attempt(async()=>{let value=$('session_link').value.trim();if(value.startsWith('http')){const u=new URL(value);if(u.origin!==location.origin)throw Error('服务已重启或端口不同，请直接打开启动窗口的新链接；不要向其他地址发送口令。');value=u.hash.slice(1);}if(!/^[A-Za-z0-9_-]{32,100}$/.test(value))throw Error('请粘贴当前启动窗口中的完整本机链接或会话口令。');activeToken=value;try{sessionStorage.setItem('gongwen-session',value);}catch(_){}await showTasks();$('session_link').value='';message('已重新连接。请从“我的任务”继续；授权不会自动勾选。');});

// Unsaved edits are never silently presented as an existing saved task.
['input','change'].forEach(event=>{
 $('taskform').addEventListener(event,touchDraft);
 $('permission').addEventListener(event,()=>{permissionEpoch++;touchDraft();});
});
window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
$('new_task').onclick=()=>attempt(async()=>{
 if(busy)throw Error('任务正在保存，请查看保存结果后再新建。');
 if(dirty&&!confirm('放弃当前未保存内容并新建空白任务吗？已保存任务不会删除。'))return;
 viewEpoch++;permissionEpoch++;formRevision++;$('taskform').reset();$('route').value='';lastRoute='';
 $('authorized').checked=false;$('non_sensitive').checked=false;
 sourceList.splice(0);ruleList.splice(0);$('sources').replaceChildren(el('p','尚无资料；确认新任务使用边界后再导入。','empty'));$('rules').replaceChildren();
 $('as_of').value=local;currentTask='';dirty=false;$('result').hidden=true;$('prompt').value='';draftNotice();
 message('已新建空白任务。授权、资料和核对均未沿用；旧任务仍在“我的任务”中。');
 $('permission').scrollIntoView({behavior:'smooth'});
});
