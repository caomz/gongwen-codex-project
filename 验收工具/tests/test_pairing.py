"""Synthetic paired-contract regression; not GUI, authorization or writing-quality proof."""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from urllib.parse import unquote

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker

ROOT=Path(__file__).resolve().parents[2]
CLUSTER=ROOT/'dsh-gongwen-cluster'
VAULT=ROOT/'公文结果知识库'
sys.path[:0]=[str(CLUSTER/'scripts'),str(CLUSTER/'vendor/official-doc-writer')]
import cluster as c
import outcome as o
import knowledge as k
_, b, _ = k.load_bridge(VAULT)

DEMO='80_合成演示/'
TASK=DEMO+'07_任务/DEMO-WEEK-01.md'
FACT=DEMO+'03_事实/F1.md'
PROFILE=DEMO+'01_单位/DEMO-单位.md'
RULE=DEMO+'05_偏好/R1.md'
TEMPLATES=sorted((VAULT/'99_模板').glob('*.md'))
ROLES=json.loads((CLUSTER/'registry/skills.json').read_bytes())['skills']


def put(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    return path


def edit_note(root,name,**kwargs):
    p=root/name;props,body=b.parse_note(p.read_bytes());props.update(kwargs)
    p.write_text('---\n'+yaml.safe_dump(props,allow_unicode=True,sort_keys=False,width=100000)+'---\n'+body,encoding='utf8')


def rehash_snapshot(snap):
    manifest=c.read_json(snap/'handoff.json')
    for e in manifest['files']:e['sha256']=c.sha256(snap/e['path'])
    put(snap/'handoff.json',manifest)


@pytest.fixture
def vault(tmp_path):
    dest=tmp_path/'有 空格的知识库'
    shutil.copytree(VAULT,dest,ignore=shutil.ignore_patterns('__pycache__','.pytest_cache'))
    return dest


@pytest.fixture
def snapshot(vault):
    out=vault/'70_导出/PAIR-TEST-v1'
    result=k.prepare(vault,TASK,out,True)
    assert result['cluster_plan_passed']
    return out


def candidate(snap,base):
    base.mkdir(parents=True,exist_ok=True)
    doc=base/'document.json';doc.write_bytes((VAULT/(DEMO+'candidate.document.json')).read_bytes())
    mp=c.read_json(VAULT/(DEMO+'candidate.map.reference.json'))
    for key,p in [('order',snap/'order.json'),('context',snap/'context.json'),('document',doc)]:mp[key+'_sha256']=c.sha256(p)
    return doc,put(base/'draft-map.json',mp)


@pytest.fixture(scope='module')
def delivered(tmp_path_factory):
    base=tmp_path_factory.mktemp('pair-delivery');v=base/'vault'
    shutil.copytree(VAULT,v,ignore=shutil.ignore_patterns('__pycache__','.pytest_cache'))
    snap=v/'70_导出/DEMO-v1';k.prepare(v,TASK,snap,True)
    doc,mp=candidate(snap,base/'work');work=base/'delivery'
    k.check_or_deliver('deliver',v,snap,doc,mp,work)
    return v,snap,work


@pytest.mark.parametrize('template',TEMPLATES,ids=lambda p:p.stem)
def test_template_properties_registered_and_safe_defaults(template):
    props,body=b.parse_note(template.read_bytes())
    registry=c.read_json(VAULT/'90_系统/integration/template-contracts.json')['templates']
    entry=next(e for e in registry if e['template']==template.relative_to(VAULT).as_posix())
    assert props['type']==entry['type'] and sorted(props)==entry['properties']
    assert props['kb_schema']=='1.0' and props['demo'] is False
    for field in ('authorized','confirmed','scope_confirmed','environment_confirmed','accepted','measurement_recorded','final_issue_approval'):
        if field in props:assert props[field] is False
    assert set(entry['roles']) <= {r['name'] for r in ROLES}


@pytest.mark.parametrize('role',ROLES,ids=lambda r:r['name'])
def test_skill_frontmatter_description_and_knowledge_link(role):
    path=CLUSTER/role['file'];text=path.read_text()
    fm=yaml.safe_load(text.split('---',2)[1])
    assert fm['name']==role['name'] and fm['description']==role['description']
    assert fm['metadata']['version']=='0.2.0-alpha.2'
    assert '../../shared/knowledge-contracts.md' in text
    assert '配套知识库模式' in text


def text_without_code(text):
    text=re.sub(r'(?m)^(`{3,}|~{3,}).*?\n[\s\S]*?^\1\s*$', '',text)
    return re.sub(r'`[^`\n]*`','',text)


@pytest.mark.parametrize('root',[CLUSTER,VAULT],ids=['cluster','vault'])
def test_local_markdown_links_resolve(root):
    errors=[]
    for path in root.rglob('*.md'):
        if '.pytest_cache' in path.parts:continue
        text=text_without_code(path.read_text(encoding='utf8'))
        for target in re.findall(r'\]\(([^)]+)\)',text):
            if re.match(r'[a-zA-Z][a-zA-Z0-9+.-]*:',target) or target.startswith('#'):continue
            target=unquote(target.split('#')[0].split(' "')[0])
            if not (path.parent/target).exists():errors.append((path.relative_to(root).as_posix(),target))
        if root==VAULT:
            for target in re.findall(r'!?\[\[([^\]]+)\]\]',text):
                target=target.split('|')[0].split('#')[0]
                if not target:continue
                p=root/target
                if not (p.exists() or p.with_suffix('.md').exists()):errors.append((path.relative_to(root).as_posix(),target))
    assert errors==[]


def test_eight_automatic_and_six_manual_template_types():
    entries=c.read_json(VAULT/'90_系统/integration/template-contracts.json')['templates']
    assert sum(e['automatic_export'] for e in entries)==8
    assert {e['type'] for e in entries if not e['automatic_export']}=={'sample','feedback','acceptance','experiment','archive','rule_change'}


@pytest.mark.parametrize('name',['outcome-order.schema.json','outcome-context.schema.json'])
def test_shared_schemas_identical(name):
    assert (CLUSTER/'schemas'/name).read_bytes()==(VAULT/'90_系统/schemas'/name).read_bytes()


def test_json_and_base_configuration_parse_only():
    for p in (VAULT/'.obsidian').glob('*.json'):json.loads(p.read_bytes())
    for p in (VAULT/'00_工作台').glob('*.base'):
        data=yaml.safe_load(p.read_text());assert data['views'] and data['filters']
    assert c.read_json(VAULT/'.obsidian/community-plugins.json')==[]


def test_human_review_template_maps_without_guessing_fields():
    card,body=b.parse_note((VAULT/'99_模板/11_客户验收.md').read_bytes())
    # Synthetic declarations only, never executed as customer acceptance.
    card.update(manifest_sha256='a'*64,reviewer_declaration='synthetic',target_editor='synthetic editor',reviewed_at='2026-11-25T00:00:00Z')
    keys=['scope_complete','facts_supported','current_terms','text_complete','all_pages_checked','editable_in_target','pending_resolved']
    obj={key:card[key] for key in ['manifest_sha256','reviewer_declaration','target_editor','reviewed_at','unresolved_critical','decision']}
    obj.update(schema_version='1.0',criteria={key:card[key] for key in keys},notes='Synthetic mapping only')
    o.validate('human-review',obj)
    assert obj['decision']=='request_changes' and not any(obj['criteria'].values())


def test_experiment_template_has_all_schema_fields_but_is_not_recorded():
    card,_=b.parse_note((VAULT/'99_模板/12_效果实验.md').read_bytes())
    schema=c.read_json(CLUSTER/'schemas/outcome-metrics.schema.json')['properties']['observations']['items']
    for key in schema['required']:
        if key=='minutes':
            assert all(name+'_minutes' in card for name in schema['properties'][key]['required'])
        else:assert key in card
    assert card['measurement_recorded'] is False


def test_feedback_rule_template_has_exact_target_fields():
    card,body=b.parse_note((VAULT/'99_模板/05_表达偏好.md').read_bytes())
    target=c.read_json(CLUSTER/'schemas/outcome-feedback.schema.json')['properties']['rule']['required']
    assert set(target)-set(card)=={'key','value','reason'}
    assert 'rule_key' in card and '## 规则内容' in body and '## 依据与边界' in body
    assert card['status']=='proposed'


@pytest.mark.parametrize('field',['audience','fact-statement','rule-value','context-version'])
def test_rehashed_snapshot_still_must_derive_from_selected_notes(vault,snapshot,field):
    path=snapshot/('order.json' if field=='audience' else 'context.json');data=c.read_json(path)
    if field=='audience':data['audience']='changed synthetic audience'
    elif field=='fact-statement':data['facts'][0]['statement']='changed synthetic statement'
    elif field=='rule-value':data['rules'][0]['value']='changed synthetic rule'
    else:data['version']+=1
    put(path,data);rehash_snapshot(snapshot)
    with pytest.raises(b.KBError,match='SNAPSHOT_DERIVATION_MISMATCH'):b.verify_case(snapshot,vault)


@pytest.mark.parametrize('field',['revoked','expired','blocking','unknown-route','scope'])
def test_snapshot_semantic_structure_gates_work_without_live_vault(vault,snapshot,field):
    order=c.read_json(snapshot/'order.json');ctx=c.read_json(snapshot/'context.json')
    if field=='revoked':ctx['rules'][0]['status']='revoked'
    elif field=='expired':ctx['rules'][0]['valid_until']='2026-11-01'
    elif field=='blocking':ctx['pending'].append({'id':'P','severity':'blocking','question':'synthetic'})
    elif field=='unknown-route':order['data_policy']['model_route']='unknown'
    else:order['scope_confirmed']=False
    put(snapshot/'order.json',order);put(snapshot/'context.json',ctx);rehash_snapshot(snapshot)
    with pytest.raises(b.KBError):b.verify_case(snapshot)


def test_modified_task_stops_new_delivery(vault,snapshot,tmp_path):
    doc,mp=candidate(snapshot,tmp_path/'candidate')
    edit_note(vault,TASK,audience='new recipient')
    with pytest.raises(Exception):k.check_or_deliver('deliver',vault,snapshot,doc,mp,tmp_path/'rejected')
    assert not (tmp_path/'rejected').exists()


def test_nonselected_note_not_read(vault):
    (vault/'03_事实/PRIVATE-UNSELECTED.md').write_bytes(b'\xff\xff')
    out=vault/'70_导出/CLEAN-v1';assert k.prepare(vault,TASK,out,True)['ok']
    assert 'PRIVATE-UNSELECTED' not in (out/'handoff.json').read_text()


def test_demo_runner_copies_only_selection(vault,tmp_path,monkeypatch):
    sys.path.insert(0,str(VAULT/'90_系统/tools'))
    spec=importlib.util.spec_from_file_location('pair_demo_runner',VAULT/'90_系统/tools/run_compatibility.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    secret=vault/'03_事实/NOT-SELECTED.md';secret.write_text('synthetic private sentinel')
    (vault/'02_来源/附件/outside-link').symlink_to(tmp_path/'does-not-exist')
    def forbidden(*a,**kw):raise AssertionError('No full-vault copy is allowed')
    monkeypatch.setattr(mod.shutil,'copytree',forbidden)
    out=tmp_path/'demo-copy';result=mod.copy_selected_demo(vault,out)
    sel=b.Selection(vault,TASK,True);sel.build()
    assert {p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file()}==set(sel.store.snapshots)
    assert not result['whole_vault_copied']


@pytest.mark.parametrize('fault',['code','schema','version','symlink'])
def test_pair_pin_rejects_unreviewed_code_before_execution(vault,tmp_path,fault):
    code=vault/'90_系统/tools/vault_bridge.py'
    marker=tmp_path/'MUST-NOT-EXECUTE'
    if fault=='code':code.write_text('from pathlib import Path\nPath('+repr(str(marker))+').touch()\n')
    elif fault=='schema':(vault/'90_系统/schemas/outcome-order.schema.json').write_text('{}')
    elif fault=='version':
        p=vault/'90_系统/compatibility.json';data=c.read_json(p);data['companion_version']='0.1.0';put(p,data)
    else:
        raw=code.read_bytes();external=tmp_path/'external.py';external.write_bytes(raw);code.unlink();code.symlink_to(external)
    with pytest.raises(k.KnowledgeError):k.load_bridge(vault)
    assert not marker.exists()


def test_prepare_refuses_overwrite_and_keeps_notes(vault,snapshot):
    selected=b.Selection(vault,TASK,True);selected.build()
    before={name:sha for name,sha in [(n,b.digest(raw)) for n,raw in selected.store.snapshots.items()]}
    with pytest.raises(Exception):k.prepare(vault,TASK,snapshot,True)
    assert before=={name:c.sha256(vault/name) for name in before}


def test_new_snapshot_matches_cluster_plan(vault,snapshot):
    result=o.check_case(snapshot,snapshot/'order.json',snapshot/'context.json')
    assert result['ok'] and result['blocking_pending']==0
    assert b.verify_case(snapshot,vault)['note_projection_verified']


def test_delivery_binds_notes_and_output_without_acceptance(delivered):
    v,snap,work=delivered
    result=k.verify_delivery(v,snap,work)
    assert result['knowledge_projection_verified'] and result['delivery_binding_verified']
    assert result['status']=='candidate_pending_customer_acceptance'
    assert not result['automatic_acceptance'] and not result['final_issue_approval']
    assert (work/'order.json').read_bytes()==(snap/'order.json').read_bytes()


@pytest.mark.parametrize('key',['handoff_sha256','context_sha256','delivery_manifest_sha256','final_issue_approval','cluster_version'])
def test_receipt_replacement_rejected(delivered,tmp_path,key):
    v,snap,work=delivered;out=tmp_path/'copy';shutil.copytree(work,out)
    p=out/'knowledge-link.json';data=c.read_json(p);data[key]=True if key=='final_issue_approval' else '0'*64;put(p,data)
    with pytest.raises(k.KnowledgeError,match='KNOWLEDGE_RECEIPT_MISMATCH'):k.verify_delivery(v,snap,out)


def test_receipt_is_required_for_knowledge_verify(delivered,tmp_path):
    v,snap,work=delivered;out=tmp_path/'copy';shutil.copytree(work,out);(out/'knowledge-link.json').unlink()
    with pytest.raises(Exception):k.verify_delivery(v,snap,out)


def test_document_tamper_is_not_hidden_by_knowledge_receipt(delivered,tmp_path):
    v,snap,work=delivered;out=tmp_path/'copy';shutil.copytree(work,out)
    with (out/'document.docx').open('ab') as f:f.write(b'altered')
    with pytest.raises(Exception):k.verify_delivery(v,snap,out)


def test_cli_works_outside_package_with_spaces(vault,tmp_path):
    p=subprocess.run([sys.executable,str(CLUSTER/'scripts/knowledge.py'),'doctor','--vault',str(vault)],cwd=tmp_path,capture_output=True,text=True,timeout=30)
    assert p.returncode==0 and json.loads(p.stdout)['ok']


def test_cli_errors_do_not_echo_note_or_traceback(vault,tmp_path):
    secret='PRIVATE_SYNTHETIC_8871';edit_note(vault,FACT,confirmed=secret)
    p=subprocess.run([sys.executable,str(CLUSTER/'scripts/knowledge.py'),'prepare','--vault',str(vault),'--task',TASK,'--allow-demo','--output',str(vault/'70_导出/REJECTED')],cwd=tmp_path,capture_output=True,text=True,timeout=30)
    assert p.returncode==2 and secret not in p.stdout+p.stderr and 'Traceback' not in p.stderr
    assert json.loads(p.stdout)['ok'] is False
    assert not (vault/'70_导出/REJECTED').exists()
