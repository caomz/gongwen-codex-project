"""Independent acceptance probes for the supplied grassroots package.
All inputs synthetic. Does not change source files or loosen original tests.
Run GONGWEN_PROJECT=/path/to/project pytest this_file.py --basetemp /new/path.
Failures intentionally retain unmet expectations; observations are not certifications.
"""
from __future__ import annotations
import os, sys, base64, json, copy, threading, urllib.request, urllib.error
from pathlib import Path
from io import BytesIO
import zipfile
import pytest
ROOT=Path(os.environ['GONGWEN_PROJECT']).resolve();sys.path.insert(0,str(ROOT))
from easy import core, cli
from easy.app import Server
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def src(s,name='合成来源.txt'):
    return {'name':name,'content_b64':base64.b64encode(s.encode('utf-8')).decode()}

def request_data(s='本期登记10项任务，其中3项完成，7项推进中。'):
    return {'title':'合成进展简报','recipient':'只供本次测试','kind':'brief',
            'target_chars':600,'period_start':'2026-11-01','period_end':'2026-11-22',
            'as_of':'2026-11-25','required_points':'如实说明进展。','unit_requirements':'不代其他单位作出承诺。',
            'style_requirements':'保持准确。','unknowns':'','authorized':True,'non_sensitive':True,
            'route':'approved_codex','sources':[src(s)],'facts':[{'source':0,'paragraph':0,
            'role':'current','start':'2026-11-01','end':'2026-11-22','confirmed':True,'must_include':True}], 'rules':[]}

def make(tmp_path,p=None):
    tasks=tmp_path/'tasks';r=core.create_task(p or request_data(),tasks);t,d,h=core.load_task(r['task_id'],tasks)
    c={'schema':'grassroots-candidate/1','task_hash':h,'title':t['spec']['title'],
       'blocks':[{'text':f['quote'],'fact_ids':[f['id']]} for f in t['facts']]}
    return tasks,r,t,d,h,c

def reject(fn,code=None):
    with pytest.raises(core.EasyError) as e:fn()
    if code:assert e.value.code==code

def doc_bytes(d):
    b=BytesIO();d.save(b);return b.getvalue()

def file_input(raw):return {'name':'合成资料.docx','content_b64':base64.b64encode(raw).decode()}


def test_A01_golden_source_candidate_docx_and_readback(tmp_path):
    tasks,r,t,d,h,c=make(tmp_path)
    assert core.validate_candidate(t,h,c)['ok']
    fonts=core.installed_preview_fonts();assert fonts
    out=core.deliver_candidate(r['task_id'],c,fonts[0],tasks)
    report,dest=core.load_delivery(r['task_id'],out['version'],tasks)
    assert [p.text for p in Document(dest/'候选稿.docx').paragraphs if p.text.strip()]==[c['title'],'一、本期进展',c['blocks'][0]['text']]
    assert report['official_approval'] is False and not report['word_wps_verified']
    assert (d/'sources/S1.txt').read_bytes()==base64.b64decode(request_data()['sources'][0]['content_b64'])

@pytest.mark.parametrize('field',['authorized','non_sensitive'])
def test_A02_missing_permission_blocks_before_writes(tmp_path,field):
    p=request_data();p[field]=False
    reject(lambda:core.create_task(p,tmp_path/'tasks'),'PERMISSION_REQUIRED')
    assert not (tmp_path/'tasks').exists()

def test_A03_unconfirmed_facts_allow_outline_block_candidate(tmp_path):
    p=request_data();p['facts'][0]['confirmed']=False
    tasks,r,t,d,h,c=make(tmp_path,p)
    assert (d/'提纲.md').is_file()
    reject(lambda:core.validate_candidate(t,h,c),'PENDING_FACTS')

def test_A04_local_route_blocks_actual_cli_inspect(tmp_path,monkeypatch,capsys):
    p=request_data();p['route']='approved_local';tasks,r,t,d,h,c=make(tmp_path,p)
    orig=core.load_task;monkeypatch.setattr(core,'load_task',lambda tid:orig(tid,tasks))
    assert cli.main(['inspect',r['task_id']])==2
    assert t['facts'][0]['quote'] not in capsys.readouterr().out

def test_A05_task_changed_invalidates_delivery(tmp_path):
    tasks,r,t,d,h,c=make(tmp_path);(d/'任务单.md').write_text('合成修改')
    reject(lambda:core.deliver_candidate(r['task_id'],c,'Noto Sans CJK SC',tasks),'SNAPSHOT_CHANGED')

@pytest.mark.parametrize('changed',['支出10元。','支出100万元。','支出-10万元。'])
def test_A06_contiguous_unit_sign_and_new_amount_blocked(tmp_path,changed):
    tasks,r,t,d,h,c=make(tmp_path,request_data('支出10万元。'));c['blocks'][0]['text']=changed
    reject(lambda:core.validate_candidate(t,h,c),'NEW_NUMBERS')

def test_A07_historical_and_planned_dates_preserved(tmp_path):
    p=request_data('本期登记10项任务。\n上年同期登记8项任务。\n下阶段拟逐项核对。')
    p['facts'] += [dict(source=0,paragraph=1,role='comparison',start='2025-11-01',end='2025-11-22',confirmed=True,must_include=True),
                   dict(source=0,paragraph=2,role='plan',start='2026-11-26',end='2026-12-02',confirmed=True,must_include=True)]
    tasks,r,t,d,h,c=make(tmp_path,p)
    assert core.validate_candidate(t,h,c)['ok']
    assert t['facts'][1]['start']=='2025-11-01' and t['facts'][2]['start']=='2026-11-26'

def test_A08_rules_can_apply_after_statistical_period(tmp_path):
    p=request_data('统计仅计完成验收的事项。');p['rules']=[dict(source=0,quote=p['sources'] and '统计仅计完成验收的事项。',text='验收前不记完成。',valid_from='2026-11-23',valid_until='',applies_on='2026-11-25',reason='合成用例，以拟稿日判断。',confirmed=True)]
    tasks,r,t,d,h,c=make(tmp_path,p);assert t['rules'][0]['valid_until'] is None

def test_A09_required_fact_id_must_be_used(tmp_path):
    p=request_data('第一项已完成。\n第二项在推进。');p['facts'].append({**p['facts'][0],'paragraph':1})
    tasks,r,t,d,h,c=make(tmp_path,p);c['blocks']=c['blocks'][:1]
    reject(lambda:core.validate_candidate(t,h,c),'FACT_MISSING')

def test_A10_local_revision_keeps_original_and_other_blocks(tmp_path):
    p=request_data('第一事项已完成。\n第二事项推进中。');p['facts'].append({**p['facts'][0],'paragraph':1})
    tasks,r,t,d,h,c=make(tmp_path,p);font=core.installed_preview_fonts()[0]
    a=core.deliver_candidate(r['task_id'],c,font,tasks);old=Path(a['directory'])/'候选稿.docx';old_bytes=old.read_bytes()
    revised=copy.deepcopy(c);revised['blocks'][0]['text']='第一事项已经完成。';revised['revision']={'version':a['version'],'block_index':0,'reason':'合成表达修改'}
    b=core.deliver_candidate(r['task_id'],revised,font,tasks);assert b['version']!=a['version'] and old.read_bytes()==old_bytes
    revised['blocks'][1]['text']='第二事项全部完成。'
    reject(lambda:core.deliver_candidate(r['task_id'],revised,font,tasks),'REVISION_SCOPE')

def test_A11_do_not_restore_authorization_with_preferences(tmp_path):
    p=request_data();p['confirm_save']=True;core.save_defaults(p,tmp_path/'tasks')
    prefs=core.load_defaults(tmp_path/'tasks')['preferences']
    assert set(prefs)=={'recipient','unit_requirements','style_requirements'}

def test_A12_docx_table_explicitly_rejected(tmp_path):
    d=Document();d.add_paragraph('表格示例');d.add_table(rows=1,cols=1).cell(0,0).text='10项'
    reject(lambda:core.extract_source(file_input(doc_bytes(d))),'DOCX_TABLE')

def test_A13_task_fields_reach_snapshot(tmp_path):
    p=request_data();p['required_points']='合成必写要求';p['unit_requirements']='合成职责界限';p['style_requirements']='合成表达要求'
    tasks,r,t,d,h,c=make(tmp_path,p)
    for k in ['required_points','unit_requirements','style_requirements']:
        assert p[k] in (d/'任务单.md').read_text() and t['spec'][k]==p[k]

# Goal acceptance: retain failures to show gaps, not change original contracts.
@pytest.mark.parametrize('mode',['unused_paragraph','unused_file'])
def test_G01_inspect_should_only_include_selected_paragraphs(tmp_path,monkeypatch,capsys,mode):
    sentinel='未选中合成哨兵_AUDIT_ONLY_629714'
    p=request_data()
    if mode=='unused_paragraph':p['sources']=[src('本期登记10项任务。\n'+sentinel)]
    else:p['sources'].append(src(sentinel,'未选资料.txt'))
    tasks,r,t,d,h,c=make(tmp_path,p)
    assert sentinel not in '\n'.join(f['quote'] for f in t['facts'])
    orig=core.load_task;monkeypatch.setattr(core,'load_task',lambda tid:orig(tid,tasks))
    assert cli.main(['inspect',r['task_id']])==0
    assert sentinel not in capsys.readouterr().out, 'Deselected text reaches model-facing inspect context'

@pytest.mark.parametrize('case',['unknowns','local_only'])
def test_G02_status_must_not_promise_ready_when_delivery_blocked(tmp_path,case):
    p=request_data()
    if case=='unknowns':p['unknowns']='还要核实资金。'
    else:p['route']='approved_local'
    tasks,r,t,d,h,c=make(tmp_path,p)
    reject(lambda:core.validate_candidate(t,h,c))
    assert r['status']!='可起草候选稿', 'Display says ready while pipeline blocks'

@pytest.mark.parametrize('before,after',[
 ('支出10 万元。','支出10 元。'),('人员变动−10人。','人员变动10人。')])
def test_G03_basic_numeric_guard_should_catch_unit_or_minus_change(tmp_path,before,after):
    tasks,r,t,d,h,c=make(tmp_path,request_data(before));c['blocks'][0]['text']=after
    reject(lambda:core.validate_candidate(t,h,c),'NEW_NUMBERS')

@pytest.mark.parametrize('before,after',[
 ('本期核对10 项任务。','本期核对10项任务。'),
 ('本期登记10项任务。','2026年11月1日至2026年11月22日登记10项任务。')])
def test_G04_equivalent_number_or_date_format_should_not_be_blocked(tmp_path,before,after):
    tasks,r,t,d,h,c=make(tmp_path,request_data(before));c['blocks'][0]['text']=after
    assert core.validate_candidate(t,h,c)['ok']

def test_G05_explicit_no_heading_requirement_should_be_implementable(tmp_path):
    p=request_data();p['required_points']='全文只用一个自然段，不要编号小标题。'
    tasks,r,t,d,h,c=make(tmp_path,p)
    out=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],tasks)
    texts=[p.text for p in Document(Path(out['directory'])/'候选稿.docx').paragraphs if p.text.strip()]
    assert texts==[c['title'],c['blocks'][0]['text']],f'Generator inserts non-configurable headings: {texts}'

def test_G06_one_bad_version_should_not_hide_healthy_versions(tmp_path):
    tasks,r,t,d,h,c=make(tmp_path);font=core.installed_preview_fonts()[0]
    a=core.deliver_candidate(r['task_id'],c,font,tasks);b=core.deliver_candidate(r['task_id'],c,font,tasks)
    (Path(b['directory'])/'逐段依据.md').write_text('合成损坏')
    report,_=core.load_delivery(r['task_id'],a['version'],tasks);assert report['status']=='候选稿待人工检查'
    status=core.status(r['task_id'],tasks)
    assert any(v['version']==a['version'] for v in status['versions'])

def test_G07_inherited_hidden_text_should_not_be_silently_imported(tmp_path):
    d=Document();d.add_paragraph('可见正文。');s=d.styles.add_style('合成隐藏样式',WD_STYLE_TYPE.CHARACTER);s.font.hidden=True
    run=d.add_paragraph().add_run('隐藏合成哨兵_HIDDEN_719');run.style=s
    reject(lambda:core.extract_source(file_input(doc_bytes(d))),'DOCX_COMPLEX')

def test_G08_simple_field_should_not_be_silently_imported(tmp_path):
    d=Document();p=d.add_paragraph('自动日期：');field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'DATE')
    run=OxmlElement('w:r');txt=OxmlElement('w:t');txt.text='2020年1月1日';run.append(txt);field.append(run);p._p.append(field)
    reject(lambda:core.extract_source(file_input(doc_bytes(d))),'DOCX_COMPLEX')

def test_G09_corrupt_content_types_docx_should_be_rejected(tmp_path):
    d=Document();d.add_paragraph('合成正文');original=zipfile.ZipFile(BytesIO(doc_bytes(d)));b=BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        for n in original.namelist():z.writestr(n,b'not xml' if n=='[Content_Types].xml' else original.read(n))
    with pytest.raises(Exception):Document(BytesIO(b.getvalue()))
    reject(lambda:core.extract_source(file_input(b.getvalue())),'DOCX_INVALID')

@pytest.fixture
def http_server(tmp_path):
    s=Server(tasks=tmp_path/'http-tasks');thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start()
    yield s
    s.shutdown();s.server_close();thread.join()

def req(s,path,data=None,headers=None):
    h={'Host':s.origin[7:],'X-Session-Token':s.token,'Origin':s.origin,'Content-Type':'application/json'};h.update(headers or {})
    try:
        r=urllib.request.urlopen(urllib.request.Request(s.origin+path,data=core.encoded(data) if data is not None else None,headers=h),timeout=10)
    except urllib.error.HTTPError as e:r=e
    return r.status,r.read()

@pytest.mark.parametrize('headers',[{'X-Session-Token':'wrong'},{'Origin':'http://example.invalid'},{'Host':'other.invalid'}])
def test_H01_http_guards_actual_server(http_server,headers):
    code,body=req(http_server,'/api/create',request_data(),headers);assert code==400 and not http_server.tasks.exists()

def test_H02_real_http_create_then_generate_then_download(http_server):
    code,raw=req(http_server,'/api/create',request_data());assert code==200;r=json.loads(raw)
    t,folder,h=core.load_task(r['task_id'],http_server.tasks)
    c={'schema':'grassroots-candidate/1','task_hash':h,'title':t['spec']['title'],'blocks':[{'text':t['facts'][0]['quote'],'fact_ids':['F001']}]}
    d=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],http_server.tasks)
    code,body=req(http_server,f'/api/download?id={r["task_id"]}&version={d["version"]}&kind=docx')
    assert code==200 and body==(Path(d['directory'])/'候选稿.docx').read_bytes()


def test_H03_http_excluded_paragraph_does_not_become_fact(http_server):
    p=request_data('本期核对10项。\n未选哨兵。');code,raw=req(http_server,'/api/create',p);assert code==200
    r=json.loads(raw);t,_,_=core.load_task(r['task_id'],http_server.tasks)
    assert len(t['facts'])==1 and t['facts'][0]['quote']=='本期核对10项。'


def test_H04_http_bad_candidate_damage_is_blocked(http_server):
    code,raw=req(http_server,'/api/create',request_data());r=json.loads(raw)
    t,folder,h=core.load_task(r['task_id'],http_server.tasks)
    c={'schema':'grassroots-candidate/1','task_hash':h,'title':t['spec']['title'],'blocks':[{'text':t['facts'][0]['quote'],'fact_ids':['F001']}]}
    d=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],http_server.tasks)
    (Path(d['directory'])/'候选稿.docx').write_bytes(b'bad')
    code,body=req(http_server,f'/api/download?id={r["task_id"]}&version={d["version"]}&kind=docx')
    assert code==400 and json.loads(body)['code']=='SNAPSHOT_CHANGED'
