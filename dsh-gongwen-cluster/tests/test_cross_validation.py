"""Independent acceptance tests against the *unmodified* delivered alpha.2 package.

Only synthetic data, temporary files and isolated subprocesses are used.
Failing tests are intentional release requirements, not xfails or altered results.
Set GONGWEN_TEST_ROOT to either extracted ZIP or TGZ root before running.
"""
from __future__ import annotations
import copy, hashlib, io, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path
from types import SimpleNamespace as Args
from unittest.mock import patch
import pytest
from lxml import etree
from jsonschema import Draft202012Validator
from docx import Document

ROOT=Path(os.environ['GONGWEN_TEST_ROOT']).resolve()
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'vendor/official-doc-writer')]
import cluster as c
import workflow as w
from official_doc_writer import cli
from official_doc_writer.checks import check_docx, W, NS
from official_doc_writer.files import safe_write
from official_doc_writer.model import prepare_document
DOC=json.loads((ROOT/'examples/document.json').read_text())
TASK=json.loads((ROOT/'examples/task-format.json').read_text())

def write(p, value):
    p.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    return p

def run(*args):
    return subprocess.run([sys.executable,str(ROOT/'scripts/cluster.py'),*map(str,args)],capture_output=True,text=True,timeout=30,cwd='/tmp',env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})

@pytest.fixture
def inputs(tmp_path):
    return tmp_path,write(tmp_path/'source.json',DOC),write(tmp_path/'task.json',TASK)

@pytest.fixture
def generated(inputs):
    root,source,task=inputs
    target=root/'good.docx'
    report,code=cli.generate_files(source,target)
    assert code==0 and report['ok']
    assert check_docx(target)['structure_passed']
    Document(target)
    return root,source,task,target

@pytest.fixture
def pipeline(inputs):
    root,source,task=inputs
    workspace=root/'run'
    result=w.run_pipeline(Args(input=str(source),task=str(task),workspace=str(workspace),approval=None))
    assert result['ok']
    return workspace,result


def entry(workspace,path):
    p=workspace/path
    return {'path':path,'sha256':c.sha256(p)}

def accept(workspace,step,role,input_name,artifact_names,*,previous=None,status='manual_review_required',unverified=None):
    result={'schema_version':'1.1','task_id':TASK['task_id'],'step':step,'skill':role,'status':status,
        'input_file_sha256':c.sha256(workspace/input_name),
        'previous_receipt_sha256':c.sha256(workspace/previous) if previous else None,
        'findings':[],'artifacts':[entry(workspace,p) for p in artifact_names],
        'unverified':['Synthetic test; not approved'] if unverified is None else unverified}
    name=f'external-{step}-stage.json';receipt=f'external-{step}-receipt.json'
    write(workspace/name,result)
    accepted=w.accept_stage(Args(workspace=str(workspace),task='task.json',input=input_name,result=name,previous=previous,output=receipt))
    return accepted,receipt


def mutate(source,target,part,edit=None,drop=False):
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as changed:
        for name in original.namelist():
            if name==part and drop:continue
            content=original.read(name)
            if name==part and edit:
                xml=etree.fromstring(content)
                edit(xml)
                content=etree.tostring(xml,xml_declaration=True,encoding='UTF-8',standalone=True)
            changed.writestr(name,content)
    return target

def rejected_docx(path):
    try:return not check_docx(path)['structure_passed']
    except (ValueError,KeyError,etree.XMLSyntaxError,zipfile.BadZipFile):return True

# ---- positive end-to-end and cross-engine tests ----
def test_pipeline_preserves_original_and_evidence(inputs):
    root,source,task=inputs
    originals=(source.read_bytes(),task.read_bytes())
    workspace=root/'pipeline'
    result=w.run_pipeline(Args(input=str(source),task=str(task),workspace=str(workspace),approval=None))
    manifest=c.read_json(workspace/'delivery-manifest.json')
    assert result['stages_accepted']==3
    assert (source.read_bytes(),task.read_bytes())==originals
    assert manifest['input_file_sha256']==c.sha256(source)
    assert manifest['output_sha256']==c.sha256(workspace/'document.docx')
    assert manifest['final_issue_approval'] is False
    assert manifest['unverified']
    assert w.verify_receipt(workspace/'03-receipt.json',workspace,workspace/'task.json')['accepted']
    document=Document(workspace/'document.docx')
    text='\n'.join(p.text for p in document.paragraphs)
    for block in DOC['body_blocks']:assert block['text'] in text

def test_valid_docx_opc_graph_and_independent_reader(generated):
    _,_,_,target=generated
    doc=Document(target)
    assert len(doc.paragraphs)>len(DOC['body_blocks'])
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None
        assert {'[Content_Types].xml','_rels/.rels','word/document.xml'}<=set(z.namelist())
        import posixpath
        for n in z.namelist():
            if not n.endswith('.rels'):continue
            root=etree.fromstring(z.read(n)); ids=[]
            base='' if n=='_rels/.rels' else posixpath.dirname(posixpath.dirname(n))
            for rel in root:
                ids.append(rel.get('Id'))
                if rel.get('TargetMode')=='External':continue
                dest=rel.get('Target','')
                dest=posixpath.normpath(dest.lstrip('/') if dest.startswith('/') else posixpath.join(base,dest))
                assert dest in z.namelist(),(n,dest)
            assert len(ids)==len(set(ids))

def test_task_schema_runtime_contract_cross_product():
    schema=c.read_json(ROOT/'schemas/task.schema.json')
    v=Draft202012Validator(schema)
    cases=0
    for task in c.TASKS:
        for deliverable in ['text','docx','report',None]:
            for style in [False,True]:
                for classification in ['public','classified']:
                    data={'schema_version':'1.0','task_id':'cross','task':task,'style':style,'classification':classification}
                    if deliverable is not None:data['deliverable']=deliverable
                    try:c.validate_task(data); runtime=True
                    except ValueError:runtime=False
                    assert runtime==v.is_valid(data),data
                    cases+=1
    assert cases==112

@pytest.mark.parametrize('kind',['hardlink','symlink','samepath'])
def test_input_aliases_refused_before_write(inputs,kind):
    root,source,_=inputs
    original=source.read_bytes()
    output=root/'same.docx'
    if kind=='hardlink':os.link(source,output)
    elif kind=='symlink':output.symlink_to(source)
    else:
        output=root/'same.docx';source.rename(output);source=output
    with pytest.raises((ValueError,OSError)):
        cli.generate_files(source,output,overwrite=True)
    assert source.read_bytes()==original

@pytest.mark.parametrize('kind',['hardlink','symlink'])
def test_report_aliases_refused_before_write(inputs,kind):
    root,source,_=inputs; original=source.read_bytes();report=root/'alias.json'
    if kind=='hardlink':os.link(source,report)
    else:report.symlink_to(source)
    with pytest.raises((ValueError,OSError)):
        cli.generate_files(source,root/'output.docx',report_path=report,overwrite=True)
    assert source.read_bytes()==original and not (root/'output.docx').exists()

def test_overwrite_does_not_truncate_external_hardlink(tmp_path):
    external=tmp_path/'external';external.write_bytes(b'untouched')
    output=tmp_path/'output';os.link(external,output)
    safe_write(output,b'new',overwrite=True)
    assert external.read_bytes()==b'untouched' and output.read_bytes()==b'new'

@pytest.mark.parametrize('after',['甲组20人、乙组10人','甲组10人、乙组20元','甲组-10人、乙组20人'])
def test_quantity_owner_unit_sign_changes_block(after):
    original=copy.deepcopy(DOC); original['body_blocks']=[{'kind':'paragraph','text':'甲组10人、乙组20人'}]
    changed=copy.deepcopy(original);changed['body_blocks'][0]['text']=after
    assert not c.guard(original,changed,'polish')['ok']

@pytest.mark.parametrize('field,value',[('mode','formal'),('user_confirmed',True),('signed_date','2026-11-21')])
def test_format_guard_preserves_authority_fields(field,value):
    original=copy.deepcopy(DOC);original['user_confirmed']=False
    changed=copy.deepcopy(original);changed[field]=value
    assert not c.guard(original,changed,'format')['ok']

# ---- task and approval checks across public entrances ----
@pytest.mark.parametrize('classification',['sensitive','classified'])
def test_generate_applies_supplied_task_blockers(inputs,classification):
    root,source,task=inputs;write(task,dict(TASK,classification=classification))
    assert c.make_plan(c.read_json(task))['blockers']
    result=run('generate',source,'--task',task,'-o',root/'out.docx')
    assert result.returncode!=0 and not (root/'out.docx').exists(),result.stdout

@pytest.mark.parametrize('task_kind,deliverable',[('review','text'),('diagnose','report'),('revise','docx')])
def test_generate_does_not_silently_execute_other_task(inputs,task_kind,deliverable):
    root,source,task=inputs;write(task,dict(TASK,task=task_kind,deliverable=deliverable))
    result=run('generate',source,'--task',task,'-o',root/'out.docx')
    assert result.returncode!=0 and not (root/'out.docx').exists(),result.stdout

def test_generate_does_not_ignore_nonexistent_task(inputs):
    root,source,_=inputs
    result=run('generate',source,'--task',root/'absent-task.json','-o',root/'out.docx')
    assert result.returncode!=0 and not (root/'out.docx').exists(),result.stdout

@pytest.mark.parametrize('classification',['sensitive','classified'])
def test_pipeline_blocks_sensitive_task_before_workspace(inputs,classification):
    root,source,task=inputs;write(task,dict(TASK,classification=classification))
    result=run('pipeline',source,'--task',task,'--workspace',root/'run')
    assert result.returncode!=0 and not (root/'run').exists()

def test_approval_rejects_prior_input_change(inputs):
    root,source,task=inputs;approval=root/'approval.json'
    w.create_confirmation(Args(input=source,task=task,actor='Synthetic reviewer',acknowledge=True,output=approval))
    changed=copy.deepcopy(DOC);changed['body_blocks'][0]['text']='已改变的合成内容。';write(source,changed)
    result=run('generate',source,'--task',task,'--approval',approval,'-o',root/'out.docx')
    assert result.returncode!=0 and not (root/'out.docx').exists()

def test_approval_rejects_change_between_check_and_generation(inputs,monkeypatch,capsys):
    """Controlled schedule injection; real confirmation checker and generator remain in use."""
    root,source,task=inputs;approval=root/'approval.json';out=root/'out.docx'
    w.create_confirmation(Args(input=source,task=task,actor='Synthetic reviewer',acknowledge=True,output=approval))
    check=w.check_confirmation
    def replace_after_check(*args):
        accepted=check(*args)
        changed=copy.deepcopy(DOC);changed['body_blocks'][0]['text']='在核对之后替换的内容，从未被该确认记录核对。';write(source,changed)
        return accepted
    monkeypatch.setattr(w,'check_confirmation',replace_after_check)
    code=c.main(['generate',str(source),'--task',str(task),'--approval',str(approval),'-o',str(out)])
    captured=capsys.readouterr()
    assert code!=0 and not out.exists(),captured.out

@pytest.mark.parametrize('root_value',[None,[], 'not-an-object', 7])
def test_generate_invalid_root_is_structured_error(inputs,root_value):
    root,source,_=inputs;write(source,root_value)
    result=run('generate',source,'-o',root/'out.docx')
    assert result.returncode!=0
    assert 'Traceback' not in result.stderr, result.stderr
    answer=json.loads(result.stdout)
    assert answer['ok'] is False

# ---- independent DOCX corruption matrix ----
@pytest.mark.parametrize('part',['[Content_Types].xml','_rels/.rels','word/_rels/document.xml.rels','word/styles.xml'])
def test_audit_rejects_missing_essential_package_part(generated,part):
    root,_,_,target=generated
    changed=mutate(target,root/'bad.docx',part,drop=True)
    try:Document(changed); reader_accepts=True
    except Exception:reader_accepts=False
    assert rejected_docx(changed),f'audit accepted invalid package; python-docx reader_accepts={reader_accepts}; removed={part}'

@pytest.mark.parametrize('change',['missing-main-target','wrong-main-type'])
def test_audit_rejects_broken_root_relationship(generated,change):
    root,_,_,target=generated
    def edit(xml):
        main=next(r for r in xml if r.get('Type','').endswith('/officeDocument'))
        if change=='missing-main-target':main.set('Target','word/absent.xml')
        else:main.set('Type','urn:wrong-type')
    changed=mutate(target,root/'bad.docx','_rels/.rels',edit)
    with pytest.raises(Exception):Document(changed)
    assert rejected_docx(changed),'essential root relationship is broken but audit passes'

@pytest.mark.parametrize('change',['drop-footer-reference','orphan-page-code','direct-body-size','external-relation','remove-even-settings','duplicate-member','dtd'])
def test_audit_existing_hardening_still_blocks(generated,change):
    root,_,_,target=generated;changed=root/'bad.docx'
    if change=='drop-footer-reference':
        def edit(xml):
            for node in xml.xpath('//w:footerReference',namespaces=NS):node.getparent().remove(node)
        mutate(target,changed,'word/document.xml',edit)
    elif change=='orphan-page-code':
        def edit(xml):
            for node in xml.xpath('//w:fldChar',namespaces=NS):node.getparent().remove(node)
        mutate(target,changed,'word/footer1.xml',edit)
    elif change=='direct-body-size':
        def edit(xml):
            para=xml.xpath('//w:p[w:pPr/w:pStyle[@w:val="GWBody"]]',namespaces=NS)[0]
            run=para.find(W+'r');props=run.find(W+'rPr')
            if props is None:props=etree.SubElement(run,W+'rPr')
            size=etree.SubElement(props,W+'sz');size.set(W+'val','80')
        mutate(target,changed,'word/document.xml',edit)
    elif change=='external-relation':
        def edit(xml):
            r=etree.SubElement(xml,'{'+NS['r']+'}Relationship');r.set('Id','external-test');r.set('Type','urn:test');r.set('TargetMode','External');r.set('Target','https://example.invalid/')
        mutate(target,changed,'word/_rels/document.xml.rels',edit)
    elif change=='remove-even-settings':
        def edit(xml):
            for node in xml.findall(W+'evenAndOddHeaders'):xml.remove(node)
        mutate(target,changed,'word/settings.xml',edit)
    elif change=='duplicate-member':
        shutil.copyfile(target,changed)
        with zipfile.ZipFile(changed,'a') as z:z.writestr('word/document.xml',z.read('word/document.xml'))
    else:
        with zipfile.ZipFile(target) as z,zipfile.ZipFile(changed,'w') as out:
            for n in z.namelist():
                data=z.read(n)
                if n=='docProps/custom.xml':continue
                out.writestr(n,data)
            out.writestr('docProps/custom.xml',b'<!DOCTYPE x [<!ENTITY benign "synthetic">]><x>&benign;</x>')
    assert rejected_docx(changed)

# ---- stage acceptance must enforce role-specific invariants ----
def test_external_stage_chain_cannot_substitute_document(inputs):
    root,source,task=inputs
    # A trusted source and a different, structurally valid DOCX. No old evidence is rewritten.
    changed=copy.deepcopy(DOC);changed['body_blocks'][0]['text']='被替换的正文：示例甲组原有10人，现改为100人。'
    alternate=write(root/'different-source.json',changed)
    cli.generate_files(alternate,root/'document.docx')
    write(root/'audit.json',check_docx(root/'document.docx'))
    caught=False
    try:
        _,prev=accept(root,1,'gongwen-layout','source.json',['document.docx','document.report.json'])
        _,prev=accept(root,2,'gongwen-docx-audit','document.docx',['document.docx','audit.json'],previous=prev)
        write(root/'delivery.json',{'status':'manual_review_required','final_issue_approval':False,'files':[entry(root,'document.docx')]})
        _,prev=accept(root,3,'gongwen-release','document.docx',['document.docx','delivery.json'],previous=prev)
        w.verify_receipt(root/prev,root,task)
    except (ValueError,OSError):caught=True
    assert caught,'All three stages accepted a DOCX produced from a different source; report input hash already proves mismatch'

def test_release_rejects_unreviewed_replacement_artifact(pipeline):
    workspace,_=pipeline
    (workspace/'unreviewed.docx').write_bytes(b'This is not a Word document and was never audited.')
    with pytest.raises((ValueError,OSError)):
        accept(workspace,3,'gongwen-release','document.docx',['unreviewed.docx'],previous='02-receipt.json')

def test_release_requires_valid_pending_manifest(pipeline):
    workspace,_=pipeline
    write(workspace/'false-approval.json',{'final_issue_approval':True,'full_compliance_certified':True,'status':'approved'})
    with pytest.raises((ValueError,OSError)):
        accept(workspace,3,'gongwen-release','document.docx',['document.docx','false-approval.json'],previous='02-receipt.json')

@pytest.mark.parametrize('changed_file',['document.docx','source.json','task.json','audit.json','01-stage.json'])
def test_receipt_detects_after_acceptance_modification(pipeline,changed_file):
    workspace,_=pipeline
    target=workspace/changed_file
    target.write_bytes(target.read_bytes()+b' ')
    with pytest.raises((ValueError,OSError)):
        w.verify_receipt(workspace/'03-receipt.json',workspace,workspace/'task.json')

@pytest.mark.parametrize('case',['error-status','skip-step','wrong-task','artifact-hash','outside-path'])
def test_stage_rejects_inconsistent_evidence(pipeline,case):
    workspace,_=pipeline
    data=c.read_json(workspace/'03-stage.json')
    if case=='error-status':
        data['status']='passed';data['unverified']=[]
        data['findings']=[{'severity':'error','code':'TEST','location':'test','evidence':'synthetic','suggestion':'review','requires_confirmation':True}]
    elif case=='skip-step':data['step']=4
    elif case=='wrong-task':data['task_id']='wrong'
    elif case=='artifact-hash':data['artifacts'][0]['sha256']='0'*64
    else:data['artifacts'][0]['path']='../outside.docx'
    write(workspace/'bad-stage.json',data)
    with pytest.raises((ValueError,OSError)):
        w.accept_stage(Args(workspace=str(workspace),task='task.json',input='document.docx',result='bad-stage.json',previous='02-receipt.json',output='bad-receipt.json'))

# ---- log privacy: schema violations must not echo user-controlled field names ----
def test_validation_does_not_echo_unknown_sensitive_key(inputs):
    root,source,_=inputs;secret='SYNTHETIC_PRIVATE_MARKER_8dd53'
    changed=copy.deepcopy(DOC);changed[secret]='test';write(source,changed)
    result=run('validate',source)
    assert result.returncode!=0
    assert secret not in result.stdout+result.stderr,'Unknown JSON keys are copied into issue.field and printed'
