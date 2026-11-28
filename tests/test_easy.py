"""Independent beginner-flow regressions. Synthetic data only; no network/model."""
from __future__ import annotations
import base64
import copy
from io import BytesIO
import json
from pathlib import Path
import sys
import threading
import urllib.request
import urllib.error
import zipfile

import pytest
from docx import Document
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from easy import core
from easy.app import Server


def source(txt='本期登记10项任务，其中3项完成，7项推进中。\n上年同期登记8项任务。',name='合成资料.txt'):
    return {'name':name,'content_b64':base64.b64encode(txt.encode()).decode()}

def payload():
    return {'title':'合成工作简报','recipient':'仅供合成测试','kind':'brief','target_chars':600,
      'period_start':'2026-11-01','period_end':'2026-11-22','as_of':'2026-11-25',
      'required_points':'保留本期与历史比较。','unit_requirements':'不能替其他部门承诺。',
      'style_requirements':'先结果后问题。','unknowns':'','authorized':True,'non_sensitive':True,'route':'approved_codex',
      'sources':[source()], 'facts':[
       {'source':0,'paragraph':0,'role':'current','start':'2026-11-01','end':'2026-11-22','confirmed':True,'must_include':True},
       {'source':0,'paragraph':1,'role':'comparison','start':'2025-11-01','end':'2025-11-22','confirmed':True,'must_include':True}]}

def create(tmp_path,p=None):
    r=core.create_task(p or payload(),tmp_path/'tasks');t,folder,h=core.load_task(r['task_id'],tmp_path/'tasks')
    return r,t,folder,h

def candidate(t,h):return {'schema':'grassroots-candidate/1','task_hash':h,'title':t['spec']['title'],'blocks':[{'text':f['quote'],'fact_ids':[f['id']]} for f in t['facts']]}


def test_current_and_comparison_not_relabelled(tmp_path):
    r,t,folder,h=create(tmp_path)
    assert t['facts'][1]['start']=='2025-11-01' and t['facts'][1]['role']=='comparison'
    assert core.validate_candidate(t,h,candidate(t,h))['ok']
    assert '历史比较' in (folder/'任务单.md').read_text()
    assert '历史比较不是本期成绩' in [x['title'] for x in r['reminders']]

@pytest.mark.parametrize('key',['required_points','unit_requirements','style_requirements','unknowns'])
def test_all_user_requirements_in_context_and_note(tmp_path,key):
    p=payload();p[key]='本栏目唯一要求，不得忽略。'
    _,t,f,_=create(tmp_path,p)
    assert t['spec'][key]==p[key] and p[key] in (f/'任务单.md').read_text()

@pytest.mark.parametrize('key',['authorized','non_sensitive'])
@pytest.mark.parametrize('value',[False,'true',1,None])
def test_permissions_not_coerced(tmp_path,key,value):
    p=payload();p[key]=value
    with pytest.raises(core.EasyError,match='PERMISSION_REQUIRED'):core.create_task(p,tmp_path/'tasks')
    assert not (tmp_path/'tasks').exists()

@pytest.mark.parametrize('value',[None,[],'text',3])
def test_root_type_clean_error(tmp_path,value):
    with pytest.raises(core.EasyError,match='TASK_FORMAT'):core.create_task(value,tmp_path/'tasks')

def test_unconfirmed_allows_outline_not_delivery(tmp_path):
    p=payload();p['facts'][0]['confirmed']=False
    r,t,f,h=create(tmp_path,p)
    assert r['status']=='待核对' and 'F001（待核）' in (f/'提纲.md').read_text()
    with pytest.raises(core.EasyError,match='PENDING_FACTS'):core.validate_candidate(t,h,candidate(t,h))

def test_unknowns_do_not_disappear(tmp_path):
    p=payload();p['unknowns']='资金数据未核实'
    _,t,f,h=create(tmp_path,p)
    with pytest.raises(core.EasyError,match='PENDING_FACTS'):core.validate_candidate(t,h,candidate(t,h))
    assert p['unknowns'] in (f/'提纲.md').read_text()

def test_local_only_no_candidate(tmp_path):
    p=payload();p['route']='approved_local';r,t,_,h=create(tmp_path,p)
    assert '不要将资料交给Codex' in r['prompt']
    with pytest.raises(core.EasyError,match='MODEL_ROUTE'):core.validate_candidate(t,h,candidate(t,h))

@pytest.mark.parametrize('field,value,code',[
 ('route','cloud-anywhere','ROUTE_REQUIRED'),('kind','official_notice','KIND'),('target_chars',3001,'LENGTH'),
 ('target_chars',True,'LENGTH'),('as_of','2026-02-30','DATE_INVALID'),('period_end','2026-12-01','FUTURE_PERIOD')])
def test_scope_and_dates(tmp_path,field,value,code):
    p=payload();p[field]=value
    with pytest.raises(core.EasyError,match=code):core.create_task(p,tmp_path/'tasks')

@pytest.mark.parametrize('role,start,end,ok',[
 ('current','2025-11-01','2025-11-22',False),('comparison','2025-11-01','2025-11-22',True),
 ('comparison','2026-11-02','2026-11-10',False),('background','','',True),
 ('plan','2026-11-26','2026-12-01',True),('plan','2026-10-01','2026-10-20',False)])
def test_fact_time_roles(tmp_path,role,start,end,ok):
    p=payload();p['facts']=[p['facts'][0]];p['facts'][0].update(role=role,start=start,end=end)
    if ok:assert create(tmp_path,p)[1]['facts'][0]['role']==role
    else:
        with pytest.raises(core.EasyError):core.create_task(p,tmp_path/'tasks')

def rule():return {'source':0,'quote':'上年同期登记8项任务。','text':'引用时注明上年同期。','valid_from':'2026-11-23','valid_until':'',
                   'applies_on':'2026-11-25','reason':'按拟稿时点核对；此处仅合成表达规则。','confirmed':True}

def test_rule_effective_after_period_and_no_expiry(tmp_path):
    p=payload();p['rules']=[rule()];_,t,_,_=create(tmp_path,p)
    assert t['rules'][0]['valid_until'] is None and t['rules'][0]['applies_on']=='2026-11-25'

@pytest.mark.parametrize('field,value,code',[
 ('quote','文件不存在的依据','RULE_QUOTE'),('source',9,'RULE_SOURCE'),('reason','','REQUIRED'),
 ('confirmed',False,'RULE_UNCONFIRMED'),('valid_until','2026-11-24','RULE_EXPIRED'),('applies_on','2026-11-22','RULE_EXPIRED')])
def test_rule_source_and_applicability(tmp_path,field,value,code):
    p=payload();r=rule();r[field]=value;p['rules']=[r]
    with pytest.raises(core.EasyError,match=code):core.create_task(p,tmp_path/'tasks')

@pytest.mark.parametrize('name',['../资料.txt','x/y.txt','C:\\x.txt','.hidden.txt'])
def test_source_names_reject_paths(name):
    with pytest.raises(core.EasyError):core.extract_source(source(name=name))

@pytest.mark.parametrize('suffix',['.pdf','.doc','.xlsx','.exe'])
def test_unsupported_files_explicit(suffix):
    with pytest.raises(core.EasyError,match='SOURCE_FORMAT'):core.extract_source(source(name='资料'+suffix))

def word_bytes(table=False):
    d=Document();d.add_paragraph('合成Word原文，保留10项记录。')
    if table:d.add_table(rows=1,cols=1).cell(0,0).text='测试表格'
    b=BytesIO();d.save(b);return b.getvalue()

def test_docx_plain_read_without_original_change():
    raw=word_bytes();data={'name':'原稿.docx','content_b64':base64.b64encode(raw).decode()}
    s,after=core.extract_source(data)
    assert raw==after and s['paragraphs']==['合成Word原文，保留10项记录。'] and s['warnings']

def test_docx_table_not_silently_lost():
    with pytest.raises(core.EasyError,match='DOCX_TABLE'):core.extract_source({'name':'表格.docx','content_b64':base64.b64encode(word_bytes(True)).decode()})

@pytest.mark.parametrize('tag',['ins','del','drawing','txbxContent','fldChar','vanish'])
def test_complex_word_rejected(tag):
    original=zipfile.ZipFile(BytesIO(word_bytes()));out=BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for n in original.namelist():
            raw=original.read(n)
            if n=='word/document.xml':raw=raw.replace(b'</w:body>',f'<w:{tag}/></w:body>'.encode())
            z.writestr(n,raw)
    with pytest.raises(core.EasyError,match='DOCX_COMPLEX'):core.extract_source({'name':'复杂.docx','content_b64':base64.b64encode(out.getvalue()).decode()})

@pytest.mark.parametrize('name',['[Content_Types].xml','_rels/.rels','word/document.xml'])
def test_docx_missing_parts(name):
    old=zipfile.ZipFile(BytesIO(word_bytes()));out=BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for n in old.namelist():
            if n!=name:z.writestr(n,old.read(n))
    with pytest.raises(core.EasyError,match='DOCX_INVALID'):core.extract_source({'name':'损坏.docx','content_b64':base64.b64encode(out.getvalue()).decode()})

def test_snapshot_change_not_auto_repaired(tmp_path):
    r,t,f,h=create(tmp_path);(f/'任务单.md').write_text('改写')
    with pytest.raises(core.EasyError,match='SNAPSHOT_CHANGED'):core.load_task(r['task_id'],tmp_path/'tasks')
    assert (f/'任务单.md').read_text()=='改写'

@pytest.mark.parametrize('task_id',['../secret','E20261125-../../abc','',None])
def test_task_path_reject(task_id,tmp_path):
    with pytest.raises(core.EasyError,match='TASK_ID'):core.task_path(task_id,tmp_path)

def test_symlink_task_root_reject(tmp_path):
    actual=tmp_path/'actual';actual.mkdir();link=tmp_path/'link';link.symlink_to(actual,target_is_directory=True)
    with pytest.raises(core.EasyError,match='PATH_LINK'):core.create_task(payload(),link)

def test_hash_mismatch_reject(tmp_path):
    _,t,_,h=create(tmp_path);c=candidate(t,h);c['task_hash']='0'*64
    with pytest.raises(core.EasyError,match='CANDIDATE_VERSION'):core.validate_candidate(t,h,c)

@pytest.mark.parametrize('text_value',['完成30项任务。','支出10万元。','登记-10项任务。'])
def test_changed_numbers_and_units_reject(tmp_path,text_value):
    _,t,_,h=create(tmp_path);c=candidate(t,h);c['blocks'][0]['text']=text_value
    with pytest.raises(core.EasyError,match='NEW_NUMBERS'):core.validate_candidate(t,h,c)

def test_mixed_roles_reject(tmp_path):
    _,t,_,h=create(tmp_path);c=candidate(t,h);c['blocks'][0]['fact_ids']=['F001','F002']
    with pytest.raises(core.EasyError,match='ROLE_MIX'):core.validate_candidate(t,h,c)

def test_required_fact_missing_reject(tmp_path):
    _,t,_,h=create(tmp_path);c=candidate(t,h);c['blocks']=c['blocks'][:1]
    with pytest.raises(core.EasyError,match='FACT_MISSING'):core.validate_candidate(t,h,c)

def test_not_every_selected_fact_is_mandatory(tmp_path):
    p=payload();p['facts'][1]['must_include']=False;_,t,_,h=create(tmp_path,p);c=candidate(t,h);c['blocks']=c['blocks'][:1]
    assert core.validate_candidate(t,h,c)['ok']

def test_defaults_never_reuse_authorizations(tmp_path):
    p=payload();p['confirm_save']=True;core.save_defaults(p,tmp_path/'tasks')
    r=core.load_defaults(tmp_path/'tasks')
    assert set(r['preferences'])=={'recipient','unit_requirements','style_requirements'}
    core.save_defaults(p,tmp_path/'tasks');assert len(list((tmp_path/'tasks/_defaults').glob('D*.json')))==2

def test_defaults_need_human_save(tmp_path):
    with pytest.raises(core.EasyError,match='DEFAULTS_CONFIRM'):core.save_defaults(payload(),tmp_path/'tasks')


def test_real_delivery_and_revision_preserve_old(tmp_path):
    r,t,f,h=create(tmp_path);c=candidate(t,h);font='Noto Sans CJK SC'
    result=core.deliver_candidate(r['task_id'],c,font,tmp_path/'tasks')
    report,d=core.load_delivery(r['task_id'],result['version'],tmp_path/'tasks')
    before=(d/'候选稿.docx').read_bytes()
    assert report['source_text_matches'] and report['official_approval'] is False
    assert '历史比较' in ''.join(p.text for p in Document(d/'候选稿.docx').paragraphs)
    revised=copy.deepcopy(c);revised['blocks'][0]['text']='本期登记10项任务，3项完成，7项仍在推进。'
    revised['revision']={'version':result['version'],'block_index':0,'reason':'合成用户要求压缩第一段'}
    after=core.deliver_candidate(r['task_id'],revised,font,tmp_path/'tasks')
    assert result['version']!=after['version'] and (d/'候选稿.docx').read_bytes()==before
    revised['blocks'][1]['text']='登记8项历史任务。'
    with pytest.raises(core.EasyError,match='REVISION_SCOPE'):core.deliver_candidate(r['task_id'],revised,font,tmp_path/'tasks')


def test_changed_delivery_rejected(tmp_path):
    r,t,_,h=create(tmp_path);c=candidate(t,h);o=core.deliver_candidate(r['task_id'],c,'Noto Sans CJK SC',tmp_path/'tasks')
    _,d=core.load_delivery(r['task_id'],o['version'],tmp_path/'tasks');(d/'候选稿.docx').write_bytes(b'changed')
    with pytest.raises(core.EasyError,match='SNAPSHOT_CHANGED'):core.load_delivery(r['task_id'],o['version'],tmp_path/'tasks')

def request(server,path,data=None,token=True,extra=None):
    headers={'X-Session-Token':server.token} if token else {}
    if data is not None:headers['Content-Type']='application/json'
    headers.update(extra or {})
    req=urllib.request.Request(server.origin+path,data=core.encoded(data) if data is not None else None,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=10) as r:return r.status,r.headers,r.read()
    except urllib.error.HTTPError as e:return e.code,e.headers,e.read()

@pytest.fixture
def server(tmp_path):
    s=Server(tasks=tmp_path/'tasks');thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start()
    yield s
    s.shutdown();s.server_close();thread.join()

def test_server_is_loopback_only_and_ui_has_no_remote_assets(server):
    assert server.server_address[0]=='127.0.0.1'
    status,headers,body=request(server,'/',token=False)
    assert status==200 and headers['Cache-Control']=='no-store' and 'frame-ancestors' in headers['Content-Security-Policy']
    assert b'<script src="/app.js"' in body and b'cdn' not in body

def test_unauthorized_api_refused(server):
    s,_,raw=request(server,'/api/create',payload(),token=False)
    assert s==400 and core.json_read(raw)['code']=='SESSION' and not server.tasks.exists()

@pytest.mark.parametrize('headers',[{'Origin':'https://untrusted.invalid'},{'Host':'untrusted.invalid'},{'X-Session-Token':'bad'}])
def test_host_origin_token_guards(server,headers):
    s,_,_=request(server,'/api/create',payload(),extra=headers)
    assert s==400 and not server.tasks.exists()

def test_api_create_status_outline_flow(server):
    s,_,raw=request(server,'/api/create',payload());assert s==200
    r=core.json_read(raw);task=r['task_id']
    s,_,raw=request(server,'/api/status?id='+task);assert s==200 and core.json_read(raw)['task_id']==task
    s,head,raw=request(server,'/api/outline?id='+task);assert s==200 and 'attachment' in head['Content-Disposition']
    assert '待核提纲' in raw.decode()

def test_extract_checks_permission_before_source(server):
    s,_,raw=request(server,'/api/extract',{'authorized':False,'file':source()})
    assert s==400 and core.json_read(raw)['code']=='PERMISSION_REQUIRED'

def test_api_payload_error_without_body_leak(server):
    p=payload();p['title']=None;p['required_points']='不应进入错误日志的合成哨兵'
    s,_,raw=request(server,'/api/create',p);assert s==400 and '合成哨兵'.encode() not in raw

def test_download_path_not_arbitrary(server):
    s,_,raw=request(server,'/api/download?id=../&version=x&kind=../../x')
    assert s==400 and core.json_read(raw)['code']=='DOWNLOAD'

def test_markdown_new_entry_and_roles_are_consistent():
    guidance=(ROOT/'docs/基层简易流程.md').read_text()
    assert 'grassroots-candidate/1' in guidance and '逐段核对引用是否真正支持结论' in guidance
    for p in (ROOT/'.agents/skills').glob('gongwen-*/SKILL.md'):
        if p.parent.name!='gongwen-regression':assert '基层简易流程' in p.read_text()
    assert len(list((ROOT/'公文结果知识库/15_写作参考').glob('*.md')))==7


def test_source_markdown_is_literal_not_embed(tmp_path):
    p=payload();p['sources']=[source('![remote](https://example.invalid/image)\n```\n合成记录。')]
    p['facts']=p['facts'][:1];p['facts'][0]['role']='background';p['facts'][0]['start']='';p['facts'][0]['end']=''
    p['required_points']='![requirement](https://example.invalid/r)'
    _,t,f,_=create(tmp_path,p)
    note=(f/'任务单.md').read_text()
    assert core.literal(t['facts'][0]['quote']) in note
    assert core.literal(p['required_points']) in note
    assert core.literal('```').startswith('````text')

def test_local_only_inspect_does_not_output_body(tmp_path,monkeypatch,capsys):
    from easy import cli
    p=payload();p['route']='approved_local';r,t,f,h=create(tmp_path,p)
    monkeypatch.setattr(core,'load_task',lambda task_id:(t,f,h))
    assert cli.main(['inspect',r['task_id']])==2
    out=capsys.readouterr().out
    assert 'MODEL_ROUTE' in out and t['facts'][0]['quote'] not in out


def test_rehashed_wrong_docx_still_fails_independent_content_check(tmp_path):
    r,t,_,h=create(tmp_path);c=candidate(t,h)
    o=core.deliver_candidate(r['task_id'],c,'Noto Sans CJK SC',tmp_path/'tasks')
    _,d=core.load_delivery(r['task_id'],o['version'],tmp_path/'tasks')
    doc=Document(d/'候选稿.docx');doc.paragraphs[-1].text='另一个任务的错误正文。';doc.save(d/'候选稿.docx')
    report=core.json_read((d/'report.json').read_bytes());report['docx_sha256']=core.digest((d/'候选稿.docx').read_bytes())
    core.save_json(d/'report.json',report);core.save_json(d/'manifest.json',core.manifest_for(d))
    with pytest.raises(core.EasyError,match='OUTPUT_MISMATCH'):core.load_delivery(r['task_id'],o['version'],tmp_path/'tasks')

def test_sensitive_label_does_not_escape_as_markdown_heading(tmp_path):
    p=payload();p['title']='[合成标题](https://example.invalid)';p['recipient']='![合成对象](https://example.invalid/r)'
    _,t,f,h=create(tmp_path,p);note=(f/'任务单.md').read_text()
    assert core.literal(p['title']) in note and core.literal(p['recipient']) in note
