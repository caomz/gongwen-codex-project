"""v0.2.2 regression: synthetic sources only. Previous suites remain unchanged."""
import copy, json, base64, threading, urllib.request, urllib.error
from pathlib import Path
import pytest
from easy import core, cli
from easy.app import Server
from test_repairs import payload, create, source


def rehash(folder):
    core.save_json(folder/'manifest.json',core.manifest_for(folder))


def delivery(tmp_path):
    tasks,r,t,d,h,c=create(tmp_path)
    out=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],tasks)
    return tasks,r,t,d,h,c,out,Path(out['directory'])


@pytest.mark.parametrize('name',['task.json','sources/S1.txt','任务单.md','核对与提醒.md','提纲.md'])
def test_manifest_cannot_omit_managed_task_file(tmp_path,name):
    tasks,r,t,d,h,c=create(tmp_path)
    m=core.json_read((d/'manifest.json').read_bytes());m.pop(name);core.save_json(d/'manifest.json',m)
    with pytest.raises(core.EasyError):core.load_task(r['task_id'],tasks)


@pytest.mark.parametrize('field',['authorized','non_sensitive'])
def test_saved_permission_false_is_never_ready(tmp_path,field):
    tasks,r,t,d,h,c=create(tmp_path)
    t['permission'][field]=False
    assert not core.task_readiness(t)['can_draft']
    core.save_json(d/'task.json',t);rehash(d)
    with pytest.raises(core.EasyError):core.load_task(r['task_id'],tasks)


@pytest.mark.parametrize('mutation',['quote','paragraphs','source_hash','source_path','rule_source','fact_id','task_schema','source_bytes'])
def test_rehashed_task_cross_checks_originals(tmp_path,mutation):
    tasks,r,t,d,h,c=create(tmp_path)
    if mutation=='quote':t['facts'][0]['quote']='任务已全部完成。'
    elif mutation=='paragraphs':t['sources'][0]['paragraphs']=['任务已全部完成。'];t['facts'][0]['quote']='任务已全部完成。'
    elif mutation=='source_hash':t['sources'][0]['sha256']='0'*64
    elif mutation=='source_path':t['sources'][0]['snapshot']='../task.json'
    elif mutation=='rule_source':t['rules']=[{'id':'R001','text':'编造规则','source_id':'S99','quote':'编造','valid_from':'2026-01-01','valid_until':None,'applies_on':'2026-11-25','reason':'合成','confirmed':True}]
    elif mutation=='fact_id':t['facts'][0]['id']='F999'
    elif mutation=='task_schema':t['schema']='unrecognized/9'
    elif mutation=='source_bytes':(d/'sources/S1.txt').write_text('替换原始文件。')
    core.save_json(d/'task.json',t);rehash(d)
    with pytest.raises(core.EasyError):core.load_task(r['task_id'],tasks)


@pytest.mark.parametrize('name',['逐段依据.md','送审前提醒.md','修改说明.md','document.json'])
def test_rehashed_delivery_supporting_content_is_verified(tmp_path,name):
    tasks,r,t,d,h,c,out,folder=delivery(tmp_path)
    if name.endswith('.json'):
        obj=core.json_read((folder/name).read_bytes());obj['title']='与任务不符的标题';core.save_json(folder/name,obj)
    else:(folder/name).write_text('合成篡改：误称已经审核通过。')
    rehash(folder)
    with pytest.raises(core.EasyError):core.load_delivery(r['task_id'],out['version'],tasks)


@pytest.mark.parametrize('name',['report.json','candidate.json','候选稿.docx','逐段依据.md','内容审校清单.md'])
def test_delivery_manifest_must_cover_downloaded_files(tmp_path,name):
    tasks,r,t,d,h,c,out,folder=delivery(tmp_path)
    m=core.json_read((folder/'manifest.json').read_bytes());m.pop(name);core.save_json(folder/'manifest.json',m)
    with pytest.raises(core.EasyError):core.load_delivery(r['task_id'],out['version'],tasks)


@pytest.mark.parametrize('field',['word_wps_verified','model_quality_verified','semantic_truth_verified'])
def test_false_certification_not_allowed_by_rehash(tmp_path,field):
    tasks,r,t,d,h,c,out,folder=delivery(tmp_path)
    report=core.json_read((folder/'report.json').read_bytes())
    if field=='semantic_truth_verified':report['validation'][field]=True
    else:report[field]=True
    core.save_json(folder/'report.json',report);rehash(folder)
    with pytest.raises(core.EasyError):core.load_delivery(r['task_id'],out['version'],tasks)


@pytest.mark.parametrize('value',[[],None,'bad',42])
def test_malformed_report_quarantined_not_crash_whole_list(tmp_path,value):
    tasks,r,t,d,h,c,out,folder=delivery(tmp_path)
    core.save_json(folder/'report.json',value);rehash(folder)
    st=core.status(r['task_id'],tasks)
    assert st['ok'] and st['versions'][0]['available'] is False


@pytest.mark.parametrize('value',[[],{},False,'',0])
def test_explicit_malformed_revision_not_silently_ignored(tmp_path,value):
    tasks,r,t,d,h,c=create(tmp_path);c['revision']=value
    with pytest.raises(core.EasyError):core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],tasks)
    assert not (d/'deliveries').exists()


def test_task_changed_during_generation_not_published(tmp_path,monkeypatch):
    tasks,r,t,d,h,c=create(tmp_path)
    import official_doc_writer.cli as gen
    original=gen.generate_files
    def mutate(*args,**kwargs):
        result=original(*args,**kwargs)
        # Coherent new input snapshot, not merely a broken manifest.
        p=payload();p['unit_requirements']='另一版要求，不是此前确认的输入。'
        new=core.create_task(p,tmp_path/'other')
        newt,_,_=core.load_task(new['task_id'],tmp_path/'other')
        newt.update(id=t['id'],created_at=t['created_at'])
        core.save_json(d/'task.json',newt)
        (d/'任务单.md').write_text(core.task_markdown(newt));(d/'提纲.md').write_text(core.outline(newt));(d/'核对与提醒.md').write_text(core.reminder_markdown(newt));rehash(d)
        return result
    monkeypatch.setattr(gen,'generate_files',mutate)
    with pytest.raises(core.EasyError):core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],tasks)
    assert not list((d/'deliveries').glob('V*'))


def test_candidate_caller_mutation_during_generation_isolated(tmp_path,monkeypatch):
    tasks,r,t,d,h,c=create(tmp_path)
    import official_doc_writer.cli as gen
    original=gen.generate_files
    def mutate(*args,**kwargs):
        result=original(*args,**kwargs);c['blocks'][0]['text']='生成过程中改成别的内容。';return result
    monkeypatch.setattr(gen,'generate_files',mutate)
    out=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],tasks)
    report,folder=core.load_delivery(r['task_id'],out['version'],tasks)
    saved=core.json_read((folder/'candidate.json').read_bytes())
    assert saved['blocks'][0]['text']==t['facts'][0]['quote']


@pytest.mark.parametrize('bad',['\x01','\x0b','\x1f','\ud800'])
def test_invisible_xml_invalid_text_rejected_before_save(tmp_path,bad):
    p=payload();p['required_points']='合成'+bad+'要求'
    with pytest.raises(core.EasyError):core.create_task(p,tmp_path/'tasks')
    assert not (tmp_path/'tasks').exists()


@pytest.mark.parametrize('bad',['\x01','\x0b','\x1f'])
def test_source_control_characters_not_silently_split_or_kept(tmp_path,bad):
    p=payload('合成'+bad+'原文。')
    with pytest.raises(core.EasyError):core.create_task(p,tmp_path/'tasks')


@pytest.mark.parametrize('role',['comparison','plan','background'])
def test_noncurrent_evidence_cannot_claim_current_completion(tmp_path,role):
    p=payload('登记10项工作。');p['facts'][0]['role']=role
    if role=='comparison':p['facts'][0].update(start='2025-11-01',end='2025-11-22')
    if role=='plan':p['facts'][0].update(start='2026-11-26',end='2026-12-01')
    # This is deliberately NOT a semantic-proof requirement. Only check reminder scope.
    tasks,r,t,d,h,c=create(tmp_path,p)
    assert core.validate_candidate(t,h,c)['semantic_truth_verified'] is False


def test_revision_inspect_exposes_validated_candidate_only(tmp_path,monkeypatch,capsys):
    tasks,r,t,d,h,c,out,folder=delivery(tmp_path)
    loader=core.load_task;delivery_loader=core.load_delivery
    monkeypatch.setattr(core,'load_task',lambda tid,*args,**kwargs:loader(tid,tasks))
    monkeypatch.setattr(core,'load_delivery',lambda tid,ver,*args,**kwargs:delivery_loader(tid,ver,tasks))
    assert cli.main(['inspect',r['task_id'],'--version',out['version']])==0
    obj=core.json_read(capsys.readouterr().out.encode())
    assert obj['previous_candidate']['blocks']==c['blocks']
    assert obj['previous_version']==out['version'] and 'snapshot' not in json.dumps(obj,ensure_ascii=False)


@pytest.mark.parametrize('field,limit',[('recipient',200),('unit_requirements',4000),('style_requirements',2000)])
def test_defaults_obey_same_limits_as_task_form(tmp_path,field,limit):
    p={'authorized':True,'non_sensitive':True,'confirm_save':True,field:'测'*(limit+1)}
    with pytest.raises(core.EasyError):core.save_defaults(p,tmp_path/'tasks')
    assert not (tmp_path/'tasks').exists()


@pytest.mark.parametrize('style',['List Bullet','List Number','direct'])
def test_docx_automatic_numbering_not_silently_lost(tmp_path,style):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from test_repairs import doc_input
    d=Document();p=d.add_paragraph('第一个合成事项。')
    if style=='direct':
        num=OxmlElement('w:numPr');ident=OxmlElement('w:numId');ident.set(qn('w:val'),'1');num.append(ident);p._p.get_or_add_pPr().append(num)
    else:p.style=style
    with pytest.raises(core.EasyError,match='DOCX_NUMBERING'):core.extract_source(doc_input(d))


def test_docx_explicit_carriage_return_preserved():
    from docx import Document
    from docx.oxml import OxmlElement
    from test_repairs import doc_input
    d=Document();p=d.add_paragraph();r=p.add_run('合成第一行');r._r.append(OxmlElement('w:cr'));p.add_run('合成第二行')
    out,_=core.extract_source(doc_input(d))
    assert out['paragraphs']==['合成第一行\n合成第二行']


def test_revision_lineage_rechecked_after_all_hashes_recomputed(tmp_path):
    p=payload('第一事项完成。\n第二事项推进中。');p['facts'].append({**p['facts'][0],'paragraph':1})
    tasks,r,t,d,h,c=create(tmp_path,p);font=core.installed_preview_fonts()[0]
    a=core.deliver_candidate(r['task_id'],c,font,tasks)
    wrong=copy.deepcopy(c);wrong['blocks'][1]['text']='第二事项仍在推进。'
    b=core.deliver_candidate(r['task_id'],wrong,font,tasks);folder=Path(b['directory'])
    wrong['revision']={'version':a['version'],'block_index':0,'reason':'只改第一段的合成声明'}
    core.save_json(folder/'candidate.json',wrong)
    for name,value in core.supporting_documents(t,wrong,h).items():(folder/name).write_text(value)
    report=core.json_read((folder/'report.json').read_bytes());report['revision']=wrong['revision'];report['candidate_sha256']=core.digest((folder/'candidate.json').read_bytes());core.save_json(folder/'report.json',report);rehash(folder)
    with pytest.raises(core.EasyError,match='REVISION_SCOPE'):core.load_delivery(r['task_id'],b['version'],tasks)


def test_old_original_task_can_still_be_loaded(tmp_path):
    tasks,r,t,d,h,c=create(tmp_path)
    t['spec'].pop('structure');core.save_json(d/'task.json',t)
    # Compatibility: v0.2.0 notes lacked the adopted-structure line.
    (d/'任务单.md').write_text('原版任务单，无结构选项。');rehash(d)
    restored,_,_=core.load_task(r['task_id'],tasks)
    assert 'structure' not in restored['spec'] and core.task_readiness(restored)['can_draft']


@pytest.fixture
def local_server(tmp_path):
    s=Server(tasks=tmp_path/'http-tasks');thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start()
    yield s
    s.shutdown();s.server_close();thread.join()


def http(s,path,obj=None):
    headers={'X-Session-Token':s.token,'Origin':s.origin,'Content-Type':'application/json'}
    req=urllib.request.Request(s.origin+path,data=None if obj is None else core.encoded(obj),headers=headers)
    try:r=urllib.request.urlopen(req,timeout=20)
    except urllib.error.HTTPError as exc:r=exc
    return r.status,r.read()


@pytest.mark.parametrize('name',['逐段依据.md','修改说明.md','送审前提醒.md'])
def test_real_http_rehashed_support_file_not_downloadable(local_server,name):
    s=local_server;code,raw=http(s,'/api/create',payload());assert code==200
    r=core.json_read(raw);t,_,h=core.load_task(r['task_id'],s.tasks)
    c={'schema':'grassroots-candidate/1','title':t['spec']['title'],'task_hash':h,'blocks':[{'text':t['facts'][0]['quote'],'fact_ids':['F001']}]}
    out=core.deliver_candidate(r['task_id'],c,core.installed_preview_fonts()[0],s.tasks);folder=Path(out['directory'])
    (folder/name).write_text('合成改动');rehash(folder)
    code,raw=http(s,f'/api/download?id={r["task_id"]}&version={out["version"]}&kind=docx')
    assert code==400 and core.json_read(raw)['ok'] is False
    code,raw=http(s,f'/api/status?id={r["task_id"]}')
    assert code==200 and core.json_read(raw)['versions'][0]['available'] is False


@pytest.mark.parametrize('path,obj',[('/api/create',[]),('/api/extract',{'authorized':False,'non_sensitive':True,'route':'approved_codex','file':source('合成内容')}),('/api/create',{'authorized':True,'non_sensitive':True,'route':'approved_codex','title':'\u0001'})])
def test_real_http_invalid_inputs_are_structured_errors(local_server,path,obj):
    code,raw=http(local_server,path,obj)
    assert code==400 and core.json_read(raw)['ok'] is False
    assert not local_server.tasks.exists()
