"""v0.2.1 independent regression extensions, synthetic only; no test changes upstream."""
import base64, copy, json, threading, urllib.request, urllib.error, zipfile
from io import BytesIO
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from easy import core, cli
from easy.app import Server
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def source(s):return {'name':'合成来源.txt','content_b64':base64.b64encode(s.encode()).decode()}
def payload(s='本期登记10项任务，其中3项完成，7项推进中。'):
    return {'title':'合成核对简报','recipient':'仅供测试','kind':'brief','target_chars':600,
        'period_start':'2026-11-01','period_end':'2026-11-22','as_of':'2026-11-25',
        'required_points':'据实写作。','unit_requirements':'不代表实际单位。','style_requirements':'简洁。',
        'unknowns':'','authorized':True,'non_sensitive':True,'route':'approved_codex',
        'sources':[source(s)],'facts':[dict(source=0,paragraph=0,role='current',start='2026-11-01',end='2026-11-22',confirmed=True,must_include=True)]}
def create(tmp,p=None):
    tasks=tmp/'tasks';r=core.create_task(p or payload(),tasks);t,d,h=core.load_task(r['task_id'],tasks)
    c={'schema':'grassroots-candidate/1','task_hash':h,'title':t['spec']['title'],'blocks':[{'text':f['quote'],'fact_ids':[f['id']]} for f in t['facts']]}
    return tasks,r,t,d,h,c

def test_allowlist_excludes_unknown_source_metadata(tmp_path):
    tasks,r,t,d,h,c=create(tmp_path);t['sources'][0]['new_secret']='unused_sentinel';t['sources'][0]['snapshot']='secret_snapshot'
    t['other_future_field']='unused_sentinel';ctx=core.model_context(t)
    assert 'unused_sentinel' not in json.dumps(ctx) and 'secret_snapshot' not in json.dumps(ctx)
    assert ctx['source_scope']=='selected_quotes_only' and 'paragraphs' not in ctx['sources'][0]

def test_rules_include_only_selected_quote(tmp_path):
    p=payload('本期登记10项任务。\n适用规则原文。\n未选中的哨兵。');p['rules']=[dict(source=0,quote='适用规则原文。',text='按此核对。',valid_from='2026-01-01',valid_until='',applies_on='2026-11-25',reason='合成规则。',confirmed=True)]
    _,_,t,_,_,_=create(tmp_path,p);ctx=json.dumps(core.model_context(t),ensure_ascii=False)
    assert '适用规则原文' in ctx and '未选中的哨兵' not in ctx

@pytest.mark.parametrize('route,pending,unknown,ready',[
    ('approved_codex',False,'',True),('approved_codex',True,'',False),('approved_codex',False,'需核对',False),
    ('approved_local',False,'',False),('approved_local',True,'需核对',False)])
def test_shared_readiness_across_save_status_inspect(tmp_path,route,pending,unknown,ready):
    p=payload();p.update(route=route,unknowns=unknown);p['facts'][0]['confirmed']=not pending
    tasks,r,t,d,h,c=create(tmp_path,p);state=core.task_readiness(t)
    assert state['can_draft'] is ready and r['status']==core.status(r['task_id'],tasks)['status']==state['status']
    if ready:assert core.validate_candidate(t,h,c)['ok']
    else:
        with pytest.raises(core.EasyError):core.validate_candidate(t,h,c)

@pytest.mark.parametrize('before,after',[
    ('支出10 万元。','支出10万元。'),('支出１０万元。','支出10万元。'),('增长−10%。','增长-10%。'),
    ('记录10.00项。','记录10项。'),('支出1,000元。','支出1000元。'),
    ('2026-11-01登记10项。','2026年11月1日登记10项。'),('本期登记10项。','2026年11月01日登记10项。')])
def test_safe_numeric_equivalents(tmp_path,before,after):
    _,_,t,_,h,c=create(tmp_path,payload(before));c['blocks'][0]['text']=after
    assert core.validate_candidate(t,h,c)['ok']

@pytest.mark.parametrize('before,after',[
    ('支出10 万元。','支出10元。'),('支出10\u00a0万元。','支出10元。'),('增长−10%。','增长10%。'),
    ('增长－10%。','增长10%。'),('10人次。','10人。'),('10亿元。','10万元。'),
    ('10项。','2026年11月2日登记10项。'),('10项。','2026年11月32日登记10项。')])
def test_quantity_changes_rejected(tmp_path,before,after):
    _,_,t,_,h,c=create(tmp_path,payload(before));c['blocks'][0]['text']=after
    with pytest.raises(core.EasyError,match='NEW_NUMBERS'):core.validate_candidate(t,h,c)

def test_teaching_negative_completion_is_blocked(tmp_path):
    _,_,t,_,h,c=create(tmp_path);c['blocks'][0]['text']='全面完成10项任务，取得显著成效。'
    with pytest.raises(core.EasyError,match='UNSUPPORTED_COMPLETION'):core.validate_candidate(t,h,c)

@pytest.mark.parametrize('text',['10项任务尚未全部完成。','10项任务并未全部完成。','不能写成全部完成10项任务。'])
def test_negated_completion_not_misclassified(tmp_path,text):
    _,_,t,_,h,c=create(tmp_path);c['blocks'][0]['text']=text
    assert core.validate_candidate(t,h,c)['semantic_truth_verified'] is False

def test_plain_structure_keeps_order_and_allows_mixed_evidence(tmp_path):
    p=payload('本期登记10项任务。\n上期登记8项任务。');p['structure']='plain';p['facts'].append(dict(source=0,paragraph=1,role='comparison',start='2025-11-01',end='2025-11-22',confirmed=True,must_include=True))
    _,_,t,_,h,c=create(tmp_path,p);c['blocks']=[{'text':'本期登记10项任务，上期登记8项任务。','fact_ids':['F001','F002']}]
    assert core.validate_candidate(t,h,c)['ok'] and len(core.article_blocks(t,c))==1

@pytest.mark.parametrize('field',['required_points','style_requirements','unit_requirements'])
def test_no_headings_requests_apply_in_all_user_requirement_fields(tmp_path,field):
    p=payload();p[field]='不要小标题。';_,_,t,_,_,c=create(tmp_path,p)
    assert t['spec']['structure']=='plain' and len(core.article_blocks(t,c))==1

def test_conflicting_structure_is_rejected_before_writes(tmp_path):
    p=payload();p.update(required_points='不要小标题。',structure='role_sections')
    with pytest.raises(core.EasyError,match='STRUCTURE_CONFLICT'):core.create_task(p,tmp_path/'tasks')
    assert not (tmp_path/'tasks').exists()

def test_resume_retains_selected_scope_but_not_permissions(tmp_path):
    p=payload('本期登记10项。\n本机保留但不提供模型。');tasks,r,t,d,h,c=create(tmp_path,p)
    before=(d/'task.json').read_bytes();res=core.resume_payload(r['task_id'],tasks)
    assert res['payload']['authorized'] is False and res['payload']['non_sensitive'] is False
    assert len(res['payload']['facts'])==1 and res['payload']['facts'][0]['paragraph']==0
    assert (d/'task.json').read_bytes()==before
    p2=res['payload'];p2['authorized']=p2['non_sensitive']=True
    r2=core.create_task(p2,tasks);t2,_,_=core.load_task(r2['task_id'],tasks)
    assert r2['task_id']!=r['task_id'] and '本机保留' not in json.dumps(core.model_context(t2),ensure_ascii=False)

def test_history_quarantines_corrupt_task_and_ignores_other_dirs(tmp_path):
    tasks,r,t,d,h,c=create(tmp_path);r2=core.create_task(payload(),tasks);d2=tasks/r2['task_id'];(d2/'task.json').write_text('broken')
    (tasks/'private-notes').mkdir();(tasks/'private-notes/secret.txt').write_text('never read')
    listed=core.list_tasks(tasks)['tasks'];assert len(listed)==2 and sum(x['available'] for x in listed)==1
    assert all('quote' not in x for x in listed)

@pytest.mark.parametrize('offset,limit',[(-1,50),(0,101),(True,10),(0,False)])
def test_history_pagination_rejects_bad_inputs(tmp_path,offset,limit):
    with pytest.raises(core.EasyError,match='TASK_PAGE'):core.list_tasks(tmp_path/'tasks',offset,limit)

def doc_input(d,transform=None):
    b=BytesIO();d.save(b);raw=b.getvalue()
    if transform:
        old=zipfile.ZipFile(BytesIO(raw));out=BytesIO()
        with zipfile.ZipFile(out,'w') as z:
            for n in old.namelist():z.writestr(n,transform(n,old.read(n)))
        raw=out.getvalue()
    return {'name':'合成资料.docx','content_b64':base64.b64encode(raw).decode()}

@pytest.mark.parametrize('level',['run','paragraph','default'])
def test_inherited_hidden_styles_rejected(tmp_path,level):
    d=Document();p=d.add_paragraph('可见');parent=d.styles.add_style('hidden-parent',WD_STYLE_TYPE.CHARACTER if level=='run' else WD_STYLE_TYPE.PARAGRAPH);parent.font.hidden=True
    child=d.styles.add_style('hidden-child',WD_STYLE_TYPE.CHARACTER if level=='run' else WD_STYLE_TYPE.PARAGRAPH);child.base_style=parent
    if level=='run':p.add_run('隐藏').style=child
    elif level=='paragraph':p.style=child
    else:
        v=OxmlElement('w:vanish');d.styles.element.find(qn('w:docDefaults')).find(qn('w:rPrDefault')).find(qn('w:rPr')).append(v)
    with pytest.raises(core.EasyError,match='DOCX_COMPLEX'):core.extract_source(doc_input(d))

def test_unused_hidden_style_is_not_read_as_active(tmp_path):
    d=Document();d.add_paragraph('普通可见段落。');d.styles.add_style('UnusedHidden',WD_STYLE_TYPE.CHARACTER).font.hidden=True
    out,_=core.extract_source(doc_input(d));assert out['paragraphs']==['普通可见段落。']

@pytest.mark.parametrize('mode',['ct_wrong','rel_missing','styles_bad','external_main'])
def test_opc_cross_checks(tmp_path,mode):
    d=Document();d.add_paragraph('普通正文。')
    def corrupt(n,b):
        if mode=='ct_wrong' and n=='[Content_Types].xml':return b.replace(b'wordprocessingml.document.main+xml',b'wordprocessingml.bad.main+xml')
        if mode=='rel_missing' and n=='_rels/.rels':return b.replace(b'Target="word/document.xml"',b'Target="missing.xml"')
        if mode=='styles_bad' and n=='word/styles.xml':return b'not xml'
        if mode=='external_main' and n=='_rels/.rels':return b.replace(b'Target="word/document.xml"',b'Target="https://example.invalid/x" TargetMode="External"')
        return b
    with pytest.raises(core.EasyError):core.extract_source(doc_input(d,corrupt))

@pytest.mark.parametrize('tag',['fldSimple','webHidden','AlternateContent','sdt'])
def test_extra_unsupported_content_rejected(tmp_path,tag):
    d=Document();p=d.add_paragraph('普通正文。');p._p.append(OxmlElement('w:'+tag))
    with pytest.raises(core.EasyError,match='DOCX_COMPLEX'):core.extract_source(doc_input(d))

def test_review_worksheet_is_bound_and_not_auto_confirmed(tmp_path):
    tasks,r,t,d,h,c=create(tmp_path);out=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],tasks);report,folder=core.load_delivery(r['task_id'],out['version'],tasks)
    note=(folder/'内容审校清单.md').read_text();assert h in note and '[x]' not in note and report['content_review_completed'] is False
    (folder/'内容审校清单.md').write_text(note.replace('[ ]','[x]'));core.save_json(folder/'manifest.json',core.manifest_for(folder))
    with pytest.raises(core.EasyError,match='REVIEW_CHANGED'):core.load_delivery(r['task_id'],out['version'],tasks)

@pytest.mark.parametrize('kind,card',[('brief','02_简报怎么整理.md'),('summary','03_阶段总结怎么整理.md')])
def test_guidance_is_explicit_public_set_not_vault_search(tmp_path,kind,card):
    p=payload();p['kind']=kind;_,_,t,_,_,_=create(tmp_path,p);g=core.public_guidance(t)
    assert len(g)==5 and card in [c['name'] for c in g]
    assert all(len(c['sha256'])==64 and c['role']=='public_checklist_not_business_evidence' for c in g)

@pytest.fixture
def server(tmp_path):
    s=Server(tasks=tmp_path/'http-tasks');thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start();yield s
    s.shutdown();s.server_close();thread.join()

def request(s,path,data=None,token=True):
    heads={'Origin':s.origin,'Content-Type':'application/json'}
    if token:heads['X-Session-Token']=s.token
    try:r=urllib.request.urlopen(urllib.request.Request(s.origin+path,data=core.encoded(data) if data is not None else None,headers=heads),timeout=10)
    except urllib.error.HTTPError as e:r=e
    return r.status,core.json_read(r.read())

@pytest.mark.parametrize('route',['',None,'unknown'])
def test_http_import_requires_explicit_route(server,route):
    code,out=request(server,'/api/extract',dict(authorized=True,non_sensitive=True,route=route,file=source('10项。')))
    assert code==400 and out['code']=='ROUTE_REQUIRED'

@pytest.mark.parametrize('path',['/api/tasks','/api/resume?id=E20261125-123456abcdef'])
def test_history_and_resume_are_authenticated(server,path):
    code,out=request(server,path,token=False);assert code==400 and out['code']=='SESSION'

def test_real_http_list_resume_edit_and_old_snapshot_untouched(server):
    code,r=request(server,'/api/create',payload());assert code==200
    t,d,h=core.load_task(r['task_id'],server.tasks);before=(d/'task.json').read_bytes()
    code,listing=request(server,'/api/tasks');assert code==200 and listing['tasks'][0]['task_id']==r['task_id']
    code,res=request(server,'/api/resume?id='+r['task_id']);assert code==200
    p=res['payload'];assert not p['authorized'];code,out=request(server,'/api/create',p);assert code==400
    p['authorized']=p['non_sensitive']=True;p['required_points']='新增说明，不改旧版。';code,new=request(server,'/api/create',p)
    assert code==200 and new['task_id']!=r['task_id'] and before==(d/'task.json').read_bytes()

def test_arbitrary_precision_numeric_comparison_does_not_round():
    a='1234567890123456789012345678901元';b='1234567890123456789012345678902元'
    assert core.numbers(a)!=core.numbers(b)


def test_required_numeric_fact_cannot_be_replaced_by_empty_slogan(tmp_path):
    _,_,t,_,h,c=create(tmp_path);c['blocks'][0]['text']='工作有序开展。'
    with pytest.raises(core.EasyError,match='FACT_DETAIL_MISSING'):core.validate_candidate(t,h,c)


def test_history_order_uses_creation_time_not_random_id(tmp_path,monkeypatch):
    from types import SimpleNamespace
    values=iter(['f'*32,'e'*32,'1'*32]);monkeypatch.setattr(core.uuid,'uuid4',lambda:SimpleNamespace(hex=next(values)))
    r1=core.create_task(payload(),tmp_path/'tasks');r2=core.create_task(payload(),tmp_path/'tasks');r3=core.create_task(payload(),tmp_path/'tasks')
    assert [t['task_id'] for t in core.list_tasks(tmp_path/'tasks')['tasks']]==[r3['task_id'],r2['task_id'],r1['task_id']]
