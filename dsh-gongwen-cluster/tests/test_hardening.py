"""alpha.2 regression coverage beyond the unchanged 14 external review probes."""
from __future__ import annotations
import contextlib
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import jsonschema
from lxml import etree
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
sys.path.insert(0,str(ROOT/'vendor/official-doc-writer'))
import cluster as c
import workflow as w
from official_doc_writer import cli
from official_doc_writer.files import safe_write
from official_doc_writer.checks import check_docx

NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
W='{'+NS['w']+'}'

@pytest.fixture
def document():return c.read_json(ROOT/'examples/document.json')

@pytest.fixture
def task():return c.read_json(ROOT/'examples/task-format.json')

@pytest.fixture
def base(tmp_path,document,task):
    (tmp_path/'input.json').write_text(json.dumps(document,ensure_ascii=False),encoding='utf-8')
    (tmp_path/'task.json').write_text(json.dumps(task),encoding='utf-8')
    return tmp_path

@pytest.fixture(scope='module')
def generated(tmp_path_factory):
    p=tmp_path_factory.mktemp('generated')/'sample.docx'
    result,code=cli.generate_files(ROOT/'examples/document.json',p)
    assert code==0,result
    return p

@pytest.mark.parametrize('scope',['format','polish'])
@pytest.mark.parametrize('field,value',[('user_confirmed',True),('mode','formal'),('issuer','different'),('signed_date','2026-11-21')])
def test_protected_state_and_metadata(document,scope,field,value):
    a=deepcopy(document);a.setdefault('user_confirmed',False);a.setdefault('mode','draft')
    b=deepcopy(a);b[field]=value
    assert not c.guard(a,b,scope)['ok']

@pytest.mark.parametrize('before,after',[
    ('预算10万元。','预算10元。'),('变动-10万元。','变动10万元。'),
    ('甲部门10人，乙部门20人。','乙部门10人，甲部门20人。'),
    ('甲部门10人，乙部门20人。','甲部门20人，乙部门10人。'),
    ('增幅10%。','增幅10。'),('款项USD10。','款项CNY10。'),
    ('预算十万元。','预算十元。'),('计划两人。','计划三人。'),
])
def test_quantity_context_drift(before,after):
    a={'title':'测试','body_blocks':[{'kind':'paragraph','text':before}]}
    b=deepcopy(a);b['body_blocks'][0]['text']=after
    result=c.guard(a,b,'polish')
    assert not result['ok'] and not result['automatic_acceptance']

@pytest.mark.parametrize('kind',['table','attachment','swap-blocks'])
def test_quantities_keep_their_structural_location(kind):
    if kind=='table':
        a={'body_blocks':[{'kind':'table','rows':[['甲','10人'],['乙','20人']]}]}
        b=deepcopy(a);b['body_blocks'][0]['rows'].reverse()
    elif kind=='attachment':
        a={'attachments':[{'title':'附件','body_blocks':[{'kind':'paragraph','text':'10万元'}]}]}
        b=deepcopy(a);b['attachments'][0]['body_blocks'][0]['text']='10元'
    else:
        a={'body_blocks':[{'kind':'paragraph','text':'甲10人'},{'kind':'paragraph','text':'乙20人'}]}
        b=deepcopy(a);b['body_blocks'].reverse()
    assert not c.guard(a,b,'polish')['ok']

def test_even_clean_polish_never_claims_semantic_approval():
    a={'body_blocks':[{'kind':'paragraph','text':'请认真核对资料。'}]}
    b={'body_blocks':[{'kind':'paragraph','text':'请核对资料。'}]}
    result=c.guard(a,b,'polish')
    assert result['ok'] and result['requires_manual_review']
    assert not result['semantic_review_complete'] and not result['automatic_acceptance']

@pytest.mark.parametrize('kind',c.TASKS)
@pytest.mark.parametrize('delivery',[None,'text','docx','report','pdf'])
def test_entire_delivery_matrix_matches_schema(kind,delivery):
    task={'schema_version':'1.0','task_id':'matrix','task':kind}
    if delivery is not None:task['deliverable']=delivery
    expected=(delivery or 'text') in c.DELIVERABLES[kind]
    if kind in ('format','revise','deliver') and delivery is None:expected=False
    validator=jsonschema.Draft202012Validator(c.read_json(ROOT/'schemas/task.schema.json'))
    assert validator.is_valid(task)==expected
    if expected:c.validate_task(task)
    else:
        with pytest.raises(ValueError):c.validate_task(task)

@pytest.mark.parametrize('pair',[('input.json','out.docx'),('input.json','out.report.json'),('out.docx','out.report.json')])
def test_generation_rejects_all_hardlink_aliases_before_writing(base,pair):
    left,right=(base/name for name in pair)
    if not left.exists():left.write_bytes(b'Existing output protected')
    try:os.link(left,right)
    except OSError:pytest.skip('hardlinks not supported')
    snapshots={p:p.read_bytes() for p in base.iterdir() if p.is_file()}
    with pytest.raises(ValueError):
        cli.generate_files(base/'input.json',base/'out.docx',overwrite=True)
    assert all(p.read_bytes()==data for p,data in snapshots.items())

def test_safe_replace_does_not_modify_hardlink_referent(tmp_path):
    original=tmp_path/'original';alias=tmp_path/'alias'
    original.write_bytes(b'original')
    try:os.link(original,alias)
    except OSError:pytest.skip('hardlinks not supported')
    safe_write(alias,b'replacement',overwrite=True)
    assert original.read_bytes()==b'original'
    assert alias.read_bytes()==b'replacement'
    assert not os.path.samefile(original,alias)

@pytest.mark.parametrize('exists',[False,True])
def test_safe_write_failure_is_not_partial_publication(tmp_path,exists):
    output=tmp_path/'out'
    if exists:output.write_bytes(b'protected')
    with patch('official_doc_writer.files.os.replace',side_effect=OSError('synthetic failure')):
        with pytest.raises(OSError):safe_write(output,b'new content',overwrite=True)
    assert output.read_bytes()==b'protected' if exists else not output.exists()
    assert not list(tmp_path.glob('.gongwen-*.tmp'))

@pytest.mark.parametrize('target',['output','report'])
def test_generate_refuses_output_symlinks(base,target):
    original=base/'protected';original.write_bytes(b'protected')
    link=base/('out.docx' if target=='output' else 'out.report.json')
    try:link.symlink_to(original)
    except OSError:pytest.skip('symlink unavailable')
    with pytest.raises(ValueError):cli.generate_files(base/'input.json',base/'out.docx',overwrite=True)
    assert original.read_bytes()==b'protected'

def test_failed_report_write_prints_one_failure_not_success(base,capsys):
    def fail_report(path,data,**kw):
        if str(path).endswith('.report.json'):raise OSError('synthetic')
        return safe_write(path,data,**kw)
    with patch('official_doc_writer.generator.safe_write',fail_report):
        assert cli.generate_main([str(base/'input.json'),'-o',str(base/'out.docx')])==2
    result=json.loads(capsys.readouterr().out)
    assert result['ok'] is False
    assert c.read_json(base/'input.json')['schema_version']=='2.0'

@pytest.mark.parametrize('missing',['python-docx','lxml','fonttools'])
@pytest.mark.parametrize('strict',[False,True])
def test_doctor_missing_dependency_always_fails(missing,strict,capsys):
    def version(name):
        if name==missing:raise cli.PackageNotFoundError(name)
        return 'test'
    with patch.object(cli,'version',version),patch.object(cli,'inspect_fonts',return_value={'all_available':True}):
        assert cli.doctor_main(['--strict'] if strict else [])==2
    assert json.loads(capsys.readouterr().out)['ok'] is False

@pytest.mark.parametrize('strict',[False,True])
def test_doctor_font_policy_is_explicit(strict,capsys):
    with patch.object(cli,'version',return_value='test'),patch.object(cli,'inspect_fonts',return_value={'all_available':False}):
        assert cli.doctor_main(['--strict'] if strict else [])==(2 if strict else 0)
    report=json.loads(capsys.readouterr().out)
    assert report['dependencies_available'] and report['ok']==(not strict)

def test_hashes_distinguish_raw_normalized_and_output(base):
    _,code=cli.generate_files(base/'input.json',base/'first.docx');assert code==0
    first=c.read_json(base/'first.report.json')
    assert first['input_file_sha256']==first['input_sha256']==c.sha256(base/'input.json')
    assert first['output_sha256']==c.sha256(base/'first.docx')
    original=c.read_json(base/'input.json')
    (base/'input.json').write_text(json.dumps(original,ensure_ascii=False,indent=4)+'\n',encoding='utf8')
    cli.generate_files(base/'input.json',base/'second.docx')
    second=c.read_json(base/'second.report.json')
    assert first['input_file_sha256']!=second['input_file_sha256']
    assert first['normalized_document_sha256']==second['normalized_document_sha256']

def mutate_docx(source,target,mutator):
    with zipfile.ZipFile(source) as z:parts={n:z.read(n) for n in z.namelist()}
    parsed={n:etree.fromstring(v) for n,v in parts.items() if n.endswith(('.xml','.rels'))}
    mutator(parsed)
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for n,data in parts.items():z.writestr(n,etree.tostring(parsed[n]) if n in parsed else data)

@pytest.mark.parametrize('fault',['missing-rel','external-rel','even-disabled','first-missing','wrong-align','orphan-instr','wrong-size','char-style-size','wrong-font','unknown-style'])
def test_effective_docx_checks_reject_more_corruptions(generated,tmp_path,fault):
    def edit(parts):
        doc=parts['word/document.xml'];settings=parts['word/settings.xml']
        rels=parts['word/_rels/document.xml.rels']
        if fault in ('missing-rel','external-rel'):
            rel=next(n for n in rels if n.get('Type','').endswith('/footer'))
            if fault=='missing-rel':rels.remove(rel)
            else:rel.set('TargetMode','External')
        elif fault=='even-disabled':settings.find(W+'evenAndOddHeaders').set(W+'val','0')
        elif fault=='first-missing':etree.SubElement(doc.find('.//'+W+'sectPr'),W+'titlePg')
        elif fault in ('wrong-align','orphan-instr'):
            for n,part in parts.items():
                if n.startswith('word/footer'):
                    if fault=='wrong-align':
                        for node in part.xpath('//w:jc',namespaces=NS):node.set(W+'val','center')
                    else:
                        for node in part.xpath('//w:fldChar',namespaces=NS):node.getparent().remove(node)
        else:
            p=doc.xpath('//w:p[w:pPr/w:pStyle[@w:val="GWBody"]][w:r/w:t]',namespaces=NS)[0]
            run=p.find(W+'r');rpr=run.find(W+'rPr')
            if rpr is None:rpr=etree.Element(W+'rPr');run.insert(0,rpr)
            if fault=='wrong-size':etree.SubElement(rpr,W+'sz').set(W+'val','80')
            elif fault=='char-style-size':
                style=etree.SubElement(parts['word/styles.xml'],W+'style');style.set(W+'type','character');style.set(W+'styleId','BadChar')
                sr=etree.SubElement(style,W+'rPr');etree.SubElement(sr,W+'sz').set(W+'val','80')
                etree.SubElement(rpr,W+'rStyle').set(W+'val','BadChar')
            elif fault=='wrong-font':etree.SubElement(rpr,W+'rFonts').set(W+'eastAsia','WrongSyntheticFont')
            else:p.find(W+'pPr/'+W+'pStyle').set(W+'val','UnknownCustom')
    output=tmp_path/'broken.docx';mutate_docx(generated,output,edit)
    assert not check_docx(output)['structure_passed']

@pytest.fixture
def stage_case(base,generated,task):
    # outcome alpha: generate from this exact source, supply mandatory matching report.
    cli.generate_files(base/'input.json',base/'document.docx')
    stage={'schema_version':'1.1','task_id':task['task_id'],'step':1,'skill':'gongwen-layout',
           'status':'manual_review_required','input_file_sha256':c.sha256(base/'input.json'),
           'previous_receipt_sha256':None,'findings':[],
           'artifacts':[{'path':'document.docx','sha256':c.sha256(base/'document.docx')},
                        {'path':'document.report.json','sha256':c.sha256(base/'document.report.json')}],
           'unverified':['Word/WPS验收尚未执行']}
    c.new_json(base/'stage.json',stage)
    args=SimpleNamespace(workspace=str(base),task=str(base/'task.json'),input=str(base/'input.json'),
                         result=str(base/'stage.json'),previous=None,output=str(base/'receipt.json'))
    return base,stage,args

def save_stage(case,stage):
    base,_,args=case;(base/'stage.json').write_text(json.dumps(stage,ensure_ascii=False),encoding='utf8')

def test_stage_acceptance_validates_chain_not_just_schema(stage_case):
    base,stage,args=stage_case
    result=w.accept_stage(args)
    assert result['stage_accepted'] and not result['final_issue_approval']
    verified=w.verify_receipt(base/'receipt.json',base,base/'task.json')
    assert verified['step']==1 and verified['stage_status']=='manual_review_required'

@pytest.mark.parametrize('change',[
    {'skill':'gongwen-does-not-exist'},{'skill':'gongwen-style'},{'task_id':'wrong'},
    {'step':2},{'input_file_sha256':'f'*64},{'status':'blocked'},
    {'status':'passed'},{'previous_receipt_sha256':'f'*64},
    {'artifacts':[]},{'schema_version':'1.0'},
])
def test_stage_rejects_invalid_identity_versions_states(stage_case,change):
    base,stage,args=stage_case;stage.update(change);save_stage(stage_case,stage)
    with pytest.raises(ValueError):w.accept_stage(args)
    assert not (base/'receipt.json').exists()

@pytest.mark.parametrize('fault',['artifact-hash','artifact-path','artifact-symlink','receipt-outside','error-with-passed','error-with-manual'])
def test_stage_rejects_bad_evidence_and_blocking_findings(stage_case,tmp_path,fault):
    base,stage,args=stage_case
    if fault=='artifact-hash':stage['artifacts'][0]['sha256']='0'*64
    elif fault=='artifact-path':stage['artifacts'][0]['path']='../outside.docx'
    elif fault=='artifact-symlink':
        link=base/'alias.docx'
        try:link.symlink_to(base/'document.docx')
        except OSError:pytest.skip('symlinks unavailable')
        stage['artifacts'][0]['path']='alias.docx'
    elif fault=='receipt-outside':args.output=str(base.parent/'bad-receipt.json')
    else:
        stage['status']='passed' if fault.endswith('passed') else 'manual_review_required'
        stage['unverified']=[]
        stage['findings']=[{'severity':'error','code':'STOP','location':'input','evidence':'synthetic',
                            'suggestion':'stop','requires_confirmation':False}]
    save_stage(stage_case,stage)
    with pytest.raises(ValueError):w.accept_stage(args)

@pytest.mark.parametrize('fault',['artifact','input','task','stage','receipt'])
def test_prior_receipt_detects_later_tampering(stage_case,fault):
    base,stage,args=stage_case;w.accept_stage(args)
    paths={'artifact':'document.docx','input':'input.json','task':'task.json','stage':'stage.json','receipt':'receipt.json'}
    p=base/paths[fault]
    if fault=='receipt':
        record=c.read_json(p);record['step']=2;p.write_text(json.dumps(record))
    else:
        with p.open('ab') as out:out.write(b' ')
    with pytest.raises(ValueError):w.verify_receipt(base/'receipt.json',base,base/'task.json')

def confirmation(base):
    args=SimpleNamespace(input=str(base/'input.json'),task=str(base/'task.json'),actor='Synthetic tester',
                         acknowledge=True,output=str(base/'confirmation.json'))
    w.create_confirmation(args)
    return args

@pytest.mark.parametrize('change',['none','input','task','identity','acknowledgement'])
def test_confirmation_is_independent_and_version_bound(base,change):
    args=confirmation(base)
    if change=='none':
        record=w.check_confirmation(args.output,args.input,args.task)
        assert not record['human_identity_verified'];return
    if change in ('input','task'):
        with Path(args.input if change=='input' else args.task).open('ab') as f:f.write(b' ')
    else:
        record=c.read_json(args.output)
        record['human_identity_verified' if change=='identity' else 'acknowledged']=change=='identity'
        Path(args.output).write_text(json.dumps(record))
    with pytest.raises(ValueError):w.check_confirmation(args.output,args.input,args.task)

def test_confirmation_requires_explicit_acknowledgement(base):
    args=SimpleNamespace(input=str(base/'input.json'),task=str(base/'task.json'),actor='Synthetic tester',
                         acknowledge=False,output=str(base/'confirmation.json'))
    with pytest.raises(ValueError):w.create_confirmation(args)
    assert not Path(args.output).exists()

@pytest.mark.parametrize('confirmed',[False,True])
def test_editable_confirmation_boolean_cannot_authorize_formal_cli(base,confirmed,capsys):
    raw=c.read_json(base/'input.json');raw.update(mode='formal',user_confirmed=confirmed)
    (base/'input.json').write_text(json.dumps(raw),encoding='utf8')
    assert c.main(['generate',str(base/'input.json'),'-o',str(base/'out.docx')])==2
    assert not (base/'out.docx').exists()
    assert json.loads(capsys.readouterr().out)['ok'] is False

@pytest.fixture(scope='module')
def pipeline(tmp_path_factory):
    workspace=tmp_path_factory.mktemp('pipelines')/'result'
    result=w.run_pipeline(SimpleNamespace(input=str(ROOT/'examples/document.json'),task=str(ROOT/'examples/task-format.json'),workspace=str(workspace),approval=None))
    return workspace,result

def test_pipeline_real_three_stage_chain(pipeline):
    workspace,result=pipeline
    assert result['stages_accepted']==3 and result['status']=='technical_checks_completed_manual_review_required'
    assert not result['final_issue_approval']
    receipt=w.verify_receipt(workspace/'03-receipt.json',workspace,workspace/'task.json')
    assert receipt['step']==3 and receipt['stage_status']=='manual_review_required'
    manifest=c.read_json(workspace/'delivery-manifest.json')
    assert manifest['input_file_sha256']==c.sha256(workspace/'source.json')
    assert manifest['output_sha256']==c.sha256(workspace/'document.docx')
    assert manifest['unverified'] and not manifest['full_compliance_certified']
    assert (workspace/'source.json').read_bytes()==(ROOT/'examples/document.json').read_bytes()

@pytest.mark.parametrize('fault',['no-previous','wrong-previous-hash','skipped-step','unrelated-input','wrong-audit-report'])
def test_second_stage_cannot_skip_or_forge_lineage(pipeline,tmp_path,fault):
    original,_=pipeline
    workspace=tmp_path/'clone';shutil.copytree(original,workspace)
    stage=c.read_json(workspace/'02-stage.json');previous=workspace/'01-receipt.json'
    input_path=workspace/'document.docx'
    if fault=='no-previous':previous=None
    elif fault=='wrong-previous-hash':stage['previous_receipt_sha256']='0'*64
    elif fault=='skipped-step':stage['step']=3;stage['skill']='gongwen-release'
    elif fault=='unrelated-input':
        shutil.copyfile(input_path,workspace/'unaccepted.docx');input_path=workspace/'unaccepted.docx'
    else:
        report=c.read_json(workspace/'audit.json');report['structure_passed']=False
        (workspace/'audit.json').write_text(json.dumps(report))
        for item in stage['artifacts']:
            if item['path']=='audit.json':item['sha256']=c.sha256(workspace/'audit.json')
    (workspace/'candidate-stage.json').write_text(json.dumps(stage),encoding='utf8')
    args=SimpleNamespace(workspace=str(workspace),task=str(workspace/'task.json'),input=str(input_path),
        result=str(workspace/'candidate-stage.json'),previous=str(previous) if previous else None,output=str(workspace/'new-receipt.json'))
    with pytest.raises(ValueError):w.accept_stage(args)
    assert not (workspace/'new-receipt.json').exists()

@pytest.mark.parametrize('fault',['formal-no-approval','classified','wrong-task','existing-workspace'])
def test_pipeline_refuses_unimplemented_or_unauthorized_paths(base,fault):
    task=c.read_json(base/'task.json');raw=c.read_json(base/'input.json');workspace=base/'run'
    if fault=='formal-no-approval':raw.update(mode='formal',user_confirmed=True)
    elif fault=='classified':task['classification']='classified'
    elif fault=='wrong-task':task['task']='draft'
    else:workspace.mkdir()
    (base/'input.json').write_text(json.dumps(raw));(base/'task.json').write_text(json.dumps(task))
    before=(base/'input.json').read_bytes()
    with pytest.raises((ValueError,FileExistsError)):
        w.run_pipeline(SimpleNamespace(input=str(base/'input.json'),task=str(base/'task.json'),workspace=str(workspace),approval=None))
    assert (base/'input.json').read_bytes()==before
    assert not (workspace/'document.docx').exists()

def test_generate_cli_returns_one_json_from_another_cwd(tmp_path):
    run=subprocess.run([sys.executable,str(ROOT/'scripts/cluster.py'),'generate',str(ROOT/'examples/document.json'),'-o',str(tmp_path/'doc.docx')],cwd=tmp_path,capture_output=True,text=True,timeout=60)
    assert run.returncode==0,run.stdout+run.stderr
    assert json.loads(run.stdout)['ok']

@pytest.mark.skipif(os.name!='posix' or not shutil.which('git'),reason='POSIX synthetic Git fixture')
def test_git_filters_and_injected_git_environment_are_not_used(tmp_path,monkeypatch):
    repo=tmp_path/'repo';repo.mkdir()
    def git(*args):return subprocess.run(['git','-c','core.hooksPath=/dev/null','-C',str(repo),*args],capture_output=True,text=True,check=True).stdout.strip()
    git('init');git('config','user.name','Fixture');git('config','user.email','fixture@example.invalid')
    (repo/'SKILL.md').write_text('Synthetic reference.');(repo/'LICENSE').write_text('Synthetic license.')
    (repo/'.gitattributes').write_text('*.md filter=synthetic\n')
    git('add','.');git('commit','-m','fixture');commit=git('rev-parse','HEAD')
    marker=tmp_path/'marker';helper=tmp_path/'helper.sh'
    helper.write_text('#!/bin/sh\nprintf ran > "'+str(marker)+'"\ncat\n');helper.chmod(0o700)
    git('config','filter.synthetic.clean',str(helper));git('config','filter.synthetic.smudge',str(helper))
    git('config','core.fsmonitor',str(helper))
    monkeypatch.setenv('GIT_DIR',str(tmp_path/'does-not-exist'))
    monkeypatch.setenv('GIT_CONFIG_COUNT','1');monkeypatch.setenv('GIT_CONFIG_KEY_0','core.fsmonitor');monkeypatch.setenv('GIT_CONFIG_VALUE_0',str(helper))
    args=SimpleNamespace(source='liuxiangjian',role='gongwen-style',root=str(repo),entry='SKILL.md',license_file='LICENSE',commit=commit,license_reviewed=True,code_reviewed=True,base_lock=None,output=str(tmp_path/'lock.json'))
    assert c.bind_upstream(args)['ok']
    assert not marker.exists()


def test_cluster_doctor_also_requires_runtime_schema_dependency(capsys):
    def version(name):
        if name=='jsonschema':raise cli.PackageNotFoundError(name)
        return 'test'
    with patch.object(cli,'version',version),patch.object(cli,'inspect_fonts',return_value={'all_available':True}):
        assert c.main(['doctor'])==2
    report=json.loads(capsys.readouterr().out)
    assert report['packages']['jsonschema'] is None and not report['ok']


def test_formal_confirmation_cli_bridge_still_runs_font_gate(base,monkeypatch,capsys):
    from official_doc_writer.model import DEFAULT_FONTS
    import official_doc_writer.fonts as font_module
    raw=c.read_json(base/'input.json')
    raw.update(mode='formal',user_confirmed=False,layout_profile='general',header_mode='electronic',
               issuer='虚构测试机关',issuer_mark='虚构测试机关文件',doc_number='测试〔2026〕1号',
               issuer_signature='虚构测试机关',signed_date='2026-11-20',recipients=['虚构测试单位'],
               writing_direction='downward')
    (base/'input.json').write_text(json.dumps(raw,ensure_ascii=False),encoding='utf8')
    args=confirmation(base)
    monkeypatch.setattr(font_module,'installed_families',lambda:(frozenset(),'synthetic empty inventory'))
    assert c.main(['generate',args.input,'--task',args.task,'--approval',args.output,'-o',str(base/'missing-fonts.docx')])==2
    assert not (base/'missing-fonts.docx').exists()
    capsys.readouterr()
    # Only a mocked inventory for interface testing; NOT installed target fonts.
    monkeypatch.setattr(font_module,'installed_families',lambda:(frozenset(DEFAULT_FONTS.values()),'synthetic mocked inventory'))
    assert c.main(['generate',args.input,'--task',args.task,'--approval',args.output,'-o',str(base/'formal.docx')])==0
    report=c.read_json(base/'formal.report.json')
    assert report['status']=='formal_pending_review'
    assert not c.read_json(args.input)['user_confirmed']
    assert report['confirmation']['explicit_caller_attestation']
    assert not report['confirmation']['human_identity_verified']
