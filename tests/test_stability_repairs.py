"""v0.2.3 independent regressions. All inputs synthetic; old suites unchanged."""
import base64
import copy
import json
import threading
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path
import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from easy import core, cli
from easy.app import Server
from test_repairs import create, payload, doc_input

@pytest.mark.parametrize('before,after',[
 ('配置10台设备。','配置10辆设备。'),('发放10份资料。','发放10套资料。'),
 ('走访10家单位。','走访10所单位。'),('提升10个百分点。','提升10个。'),
 ('覆盖10个社区。','覆盖10个村。'),('投入10人天。','投入10人。'),
 ('运输10吨。','运输10千克。'),('服务10台次。','服务10次。'),
 ('提升10‰。','提升10%。'),('备案10处。','备案10户。'),
 ('发放1.2万份资料。','发放1.2份资料。')])
def test_additional_quantity_units_cannot_be_replaced(tmp_path,before,after):
    _,_,t,_,h,c=create(tmp_path,payload(before));c['blocks'][0]['text']=after
    with pytest.raises(core.EasyError,match='NEW_NUMBERS'):core.validate_candidate(t,h,c)

@pytest.mark.parametrize('before,after',[
 ('配置１０ 台设备。','配置10台设备。'),('提升10 个百分点。','提升10个百分点。'),
 ('发放1,000份资料。','发放1000份资料。'),('发放1.20 万份资料。','发放1.2万份资料。'),
 ('服务10 台次。','服务10台次。'),('变动−10‰。','变动-10‰。')])
def test_quantity_unit_equivalents_still_work(tmp_path,before,after):
    _,_,t,_,h,c=create(tmp_path,payload(before));c['blocks'][0]['text']=after
    assert core.validate_candidate(t,h,c)['ok']

@pytest.mark.parametrize('count',[33,2000])
def test_excessive_json_nesting_is_structured_error(count):
    with pytest.raises(core.EasyError):core.json_read(b'['*count+b'0'+b']'*count)

@pytest.mark.parametrize('enc',['utf-16','utf-32'])
def test_json_claiming_utf8_does_not_accept_other_encoding(enc):
    with pytest.raises(core.EasyError,match='JSON_INVALID'):core.json_read('{"title":"合成"}'.encode(enc))

@pytest.mark.parametrize('raw',[b'{"v":1e999}',b'{"v":-1e999}',b'{"v":NaN}',b'{"v":Infinity}',b'{"v":'+b'9'*5000+b'}'])
def test_out_of_range_json_number_rejected(raw):
    with pytest.raises(core.EasyError):core.json_read(raw)

@pytest.mark.parametrize('raw',[b'{"text":"\\ud800"}',b'{"\\ud800":"value"}'])
def test_json_rejects_unpaired_surrogates_without_echoing_them(raw):
    with pytest.raises(core.EasyError):core.json_read(raw)

def test_utf8_bom_and_quoted_brackets_are_safe():
    o={'title':'合成简报','text':'[]{}\\"','list':[{'a':10.5}]}
    assert core.json_read(('\ufeff'+json.dumps(o,ensure_ascii=False)).encode())==o

def test_json_size_bound_before_parse():
    with pytest.raises(core.EasyError):core.json_read(b'"'+b'a'*(12*1024*1024)+b'"')

@pytest.mark.parametrize('tag',['noBreakHyphen','softHyphen'])
def test_docx_special_hyphen_is_preserved_or_explicitly_rejected(tag):
    d=Document();p=d.add_paragraph();p.add_run('编号A');r=p.add_run();r._r.append(OxmlElement('w:'+tag));p.add_run('01')
    if tag=='softHyphen':
        with pytest.raises(core.EasyError,match='DOCX_COMPLEX'):core.extract_source(doc_input(d))
    else:assert core.extract_source(doc_input(d))[0]['paragraphs']==['编号A\u201101']

@pytest.mark.parametrize('tag',['strike','dstrike'])
@pytest.mark.parametrize('placement',['run','style','default'])
def test_docx_crossed_out_text_not_imported_as_unmarked_fact(tag,placement):
    d=Document();p=d.add_paragraph('有效内容。');r=p.add_run('作废内容。');node=OxmlElement('w:'+tag)
    if placement=='run':r._r.get_or_add_rPr().append(node)
    elif placement=='style':
        st=d.styles.add_style('SyntheticCrossed',WD_STYLE_TYPE.CHARACTER);st.element.get_or_add_rPr().append(node);r.style=st
    else:d.styles.element.find(qn('w:docDefaults')).find(qn('w:rPrDefault')).find(qn('w:rPr')).append(node)
    with pytest.raises(core.EasyError,match='DOCX_COMPLEX'):core.extract_source(doc_input(d))

@pytest.mark.parametrize('tag',['strike','dstrike'])
def test_disabled_crossed_out_flag_does_not_block_plain_text(tag):
    d=Document();r=d.add_paragraph().add_run('有效内容。');node=OxmlElement('w:'+tag);node.set(qn('w:val'),'0');r._r.get_or_add_rPr().append(node)
    assert core.extract_source(doc_input(d))[0]['paragraphs']==['有效内容。']

def test_unused_crossed_style_is_not_active():
    d=Document();d.add_paragraph('有效内容。');s=d.styles.add_style('UnusedStrike',WD_STYLE_TYPE.CHARACTER);s.font.strike=True
    assert core.extract_source(doc_input(d))[0]['paragraphs']==['有效内容。']

def test_docx_default_numbering_is_not_silently_discarded():
    d=Document();d.add_paragraph('合成编号段落。');node=OxmlElement('w:numPr');ident=OxmlElement('w:numId');ident.set(qn('w:val'),'1');node.append(ident)
    defaults=d.styles.element.find(qn('w:docDefaults'));p=defaults.find(qn('w:pPrDefault')).find(qn('w:pPr'));p.append(node)
    with pytest.raises(core.EasyError,match='DOCX_NUMBERING'):core.extract_source(doc_input(d))

@pytest.mark.parametrize('tag',['ptab','ruby','specVanish'])
def test_unsupported_inline_content_is_explicitly_rejected(tag):
    d=Document();r=d.add_paragraph().add_run('原文');r._r.append(OxmlElement('w:'+tag))
    with pytest.raises(core.EasyError,match='DOCX_COMPLEX'):core.extract_source(doc_input(d))

@pytest.mark.parametrize('versioned',[False,True])
def test_cli_and_library_inspection_share_single_implementation(monkeypatch,capsys,versioned):
    def inspect(tid,version=None):return {'ok':True,'single_implementation':True,'task':tid,'version':version}
    monkeypatch.setattr(core,'inspect_context',inspect)
    args=['inspect','E20261125-123456abcdef']+(['--version','V20261125000000-abcdef12'] if versioned else [])
    assert cli.main(args)==0
    assert json.loads(capsys.readouterr().out)['single_implementation'] is True

def test_inspect_previous_candidate_changed_after_validation_is_rejected(tmp_path,monkeypatch):
    tasks,r,t,d,h,c=create(tmp_path);out=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],tasks)
    original=core.load_delivery
    def swapped(*args,**kw):
        report,folder=original(*args,**kw);changed=copy.deepcopy(c);changed['blocks'][0]['text']='验证后换入的另一份候选稿。'
        core.save_json(folder/'candidate.json',changed);return report,folder
    monkeypatch.setattr(core,'load_delivery',swapped)
    with pytest.raises(core.EasyError):core.inspect_context(r['task_id'],out['version'],tasks)

def test_inspect_version_must_match_inspected_task_hash(tmp_path,monkeypatch):
    tasks,r,t,d,h,c=create(tmp_path);out=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],tasks)
    original=core.load_task;calls=0
    def changed(*args,**kwargs):
        nonlocal calls
        result=original(*args,**kwargs);calls+=1
        if calls==1:return result[0],result[1],'0'*64
        return result
    monkeypatch.setattr(core,'load_task',changed)
    with pytest.raises(core.EasyError):core.inspect_context(r['task_id'],out['version'],tasks)

@pytest.fixture
def http_server(tmp_path):
    server=Server(tasks=tmp_path/'tasks');t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    yield server
    server.shutdown();server.server_close();t.join()

def request(server,raw,token=None):
    req=urllib.request.Request(server.origin+'/api/create',data=raw,headers={'Content-Type':'application/json','X-Session-Token':token or server.token})
    try:
        with urllib.request.urlopen(req,timeout=10) as r:return r.status,json.loads(r.read())
    except urllib.error.HTTPError as e:return e.code,json.loads(e.read())

@pytest.mark.parametrize('raw',[b'['*40+b'0'+b']'*40,b'{"v":1e999}','{"a":1}'.encode('utf-16')])
def test_http_bad_json_is_400_and_server_remains_available(http_server,raw):
    status,obj=request(http_server,raw)
    assert status==400 and obj['ok'] is False and 'code' in obj
    with urllib.request.urlopen(urllib.request.Request(http_server.origin+'/api/tasks',headers={'X-Session-Token':http_server.token}),timeout=10) as r:
        assert r.status==200 and json.loads(r.read())['ok'] is True
    assert not http_server.tasks.exists()

def test_non_ascii_session_token_is_denied_as_session_error(http_server):
    status,obj=request(http_server,b'{}',token='caf\xe9')
    assert status==400 and obj.get('code')=='SESSION'

def test_inspect_plain_result_is_rechecked_after_context_build(tmp_path,monkeypatch):
    tasks,r,t,d,h,c=create(tmp_path)
    original=core.model_context
    def context_and_change(value):
        result=original(value)
        # Rebuild an internally coherent new task, retaining its ID. No forged human approval.
        t['spec']['required_points']='读取期间变更的合成要求。'
        core.save_json(d/'task.json',t)
        (d/'任务单.md').write_text(core.task_markdown(t),encoding='utf-8')
        (d/'提纲.md').write_text(core.outline(t),encoding='utf-8')
        (d/'核对与提醒.md').write_text(core.reminder_markdown(t),encoding='utf-8')
        core.save_json(d/'manifest.json',core.manifest_for(d))
        return result
    monkeypatch.setattr(core,'model_context',context_and_change)
    with pytest.raises(core.EasyError,match='TASK_CHANGED'):core.inspect_context(r['task_id'],None,tasks)

def test_revision_parent_changed_during_generation_is_not_published(tmp_path,monkeypatch):
    tasks,r,t,d,h,c=create(tmp_path);font=core.installed_preview_fonts()[0]
    first=core.deliver_candidate(r['task_id'],c,font,tasks)
    new=copy.deepcopy(c);new['blocks'][0]['text']='据核对，'+new['blocks'][0]['text']
    new['revision']={'version':first['version'],'block_index':0,'reason':'合成局部改稿测试。'}
    import official_doc_writer.cli as gen
    original=gen.generate_files
    def change_parent(*args,**kwargs):
        result=original(*args,**kwargs)
        parent=Path(first['directory'])/'candidate.json'
        parent.write_text('{"changed":true}',encoding='utf-8')
        return result
    monkeypatch.setattr(gen,'generate_files',change_parent)
    with pytest.raises(core.EasyError):core.deliver_candidate(r['task_id'],new,font,tasks)
    assert len(list((d/'deliveries').glob('V*')))==1

def test_revision_successful_readback_and_scope_still_work(tmp_path):
    tasks,r,t,d,h,c=create(tmp_path);font=core.installed_preview_fonts()[0]
    first=core.deliver_candidate(r['task_id'],c,font,tasks)
    old=core.inspect_context(r['task_id'],first['version'],tasks)
    assert old['previous_candidate']==c
    new=copy.deepcopy(c);new['blocks'][0]['text']='据核对，'+new['blocks'][0]['text']
    new['revision']={'version':first['version'],'block_index':0,'reason':'合成局部改稿测试。'}
    second=core.deliver_candidate(r['task_id'],new,font,tasks)
    old2=core.inspect_context(r['task_id'],second['version'],tasks)
    assert old2['previous_candidate']['blocks']==new['blocks']
    assert len(core.status(r['task_id'],tasks)['versions'])==2
