from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import pytest
import jsonschema
import yaml

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import cluster
from make_market_index import build_index

@pytest.fixture
def task():return {'schema_version':'1.0','task_id':'test','task':'draft','deliverable':'docx','classification':'public'}

@pytest.mark.parametrize('kind',cluster.TASKS)
def test_all_tasks_plan_without_claiming_execution(task,kind):
    task['task']=kind
    task['deliverable']=cluster.DELIVERABLES[kind][0]
    plan=cluster.make_plan(task)
    assert plan['executed'] is False
    assert all(x['status']=='not_started' for x in plan['stages'])
    assert plan['human_acceptance_required']
    assert not plan['automatic_network']

def test_format_does_not_draft_or_polish(task):
    task['task']='format'
    assert [s['skill'] for s in cluster.make_plan(task)['stages']]==['gongwen-layout','gongwen-docx-audit','gongwen-release']

def test_polish_gets_review(task):
    task['task']='polish'
    roles=[s['skill'] for s in cluster.make_plan(task)['stages']]
    assert roles.index('gongwen-review')>roles.index('gongwen-style')

def test_optional_style_gets_second_review(task):
    task['style']=True
    assert [s['skill'] for s in cluster.make_plan(task)['stages']].count('gongwen-review')==2

def test_native_revision_is_explicitly_blocked(task):
    task['task']='revise'
    assert cluster.make_plan(task)['blockers'][0]['code']=='NATIVE_REVISION_NOT_CONNECTED'

@pytest.mark.parametrize('classification',['sensitive','classified'])
def test_sensitive_environment_is_not_self_certified(task,classification):
    task['classification']=classification
    assert any(x['code']=='APPROVED_ENVIRONMENT_REQUIRED' for x in cluster.make_plan(task)['blockers'])

@pytest.mark.parametrize('change',[{'task':'unknown'},{'style':'true'},{'deliverable':'pdf'},{'schema_version':'0'},
    {'task_id':'../bad'},{'classification':'secret-auto'},{'extra':'unknown'},{'task':'format','deliverable':'text'},
    {'task':'format','style':True},{'task':'diagnose','style':True}])
def test_invalid_task_rejected(task,change):
    task.update(change)
    with pytest.raises(ValueError):cluster.validate_task(task)

@pytest.mark.parametrize('kind',cluster.TASKS)
def test_schema_agrees_on_valid_tasks(task,kind):
    task['task']=kind
    task['deliverable']=cluster.DELIVERABLES[kind][0]
    jsonschema.validate(task,cluster.read_json(ROOT/'schemas/task.schema.json'))
    cluster.validate_task(task)

def test_registered_skills_have_parseable_yaml_and_matching_descriptions():
    for item in cluster.read_json(ROOT/'registry/skills.json')['skills']:
        text=(ROOT/item['file']).read_text()
        front=text.split('---',2)[1]
        data=yaml.safe_load(front)
        assert data['name']==item['name']
        assert data['description']==item['description']

def test_self_check_and_pinned_engine():
    result=cluster.self_check();assert result['ok'];assert result['skills']==10
    assert result['public_listing'] is False

def test_no_third_party_integration_is_falsely_claimed():
    sources=cluster.read_json(ROOT/'registry/upstreams.json')['sources']
    assert len(sources)==9
    assert all(x['integration_status']=='not-vendored' and x['commit'] is None for x in sources)

def test_duplicate_json_keys_are_rejected(tmp_path):
    p=tmp_path/'bad.json';p.write_text('{"a":1,"a":2}')
    with pytest.raises(ValueError):cluster.read_json(p)

def test_non_finite_json_rejected(tmp_path):
    p=tmp_path/'bad.json';p.write_text('{"a":NaN}')
    with pytest.raises(ValueError):cluster.read_json(p)

def test_output_is_exclusive(tmp_path):
    p=tmp_path/'out.json';cluster.new_json(p,{'a':1})
    with pytest.raises(FileExistsError):cluster.new_json(p,{'a':2})
    assert cluster.read_json(p)=={'a':1}

def test_format_guard_permits_only_layout_fields():
    a=cluster.read_json(ROOT/'examples/document.json');b=deepcopy(a);b['fonts']={'body':'TestFont'}
    assert cluster.guard(a,b,'format')['ok']
    b['body_blocks'][0]['text']='changed';assert not cluster.guard(a,b,'format')['ok']

def test_polish_guard_blocks_numbers_and_protected_meta():
    a={'title':'测试','body_blocks':[{'kind':'paragraph','text':'安排10人。'}],'issuer':'单位甲'}
    b=deepcopy(a);b['body_blocks'][0]['text']='共安排10人。'
    # Numeric-context edits now deliberately require manual review.
    assert not cluster.guard(a,b,'polish')['ok']
    assert cluster.guard(a,b,'polish')['requires_manual_review']
    b['body_blocks'][0]['text']='安排11人。';assert not cluster.guard(a,b,'polish')['ok']
    b=deepcopy(a);b['issuer']='单位乙';assert not cluster.guard(a,b,'polish')['ok']

def test_cli_cross_working_directory(tmp_path):
    run=subprocess.run([sys.executable,str(ROOT/'scripts/cluster.py'),'plan',str(ROOT/'examples/task-format.json')],cwd=tmp_path,capture_output=True,text=True)
    assert run.returncode==0
    assert json.loads(run.stdout)['executed'] is False

def test_generate_audit_and_no_input_change(tmp_path):
    input_file=ROOT/'examples/document.json';before=cluster.sha256(input_file)
    out=tmp_path/'test.docx'
    run=subprocess.run([sys.executable,str(ROOT/'scripts/cluster.py'),'generate',str(input_file),'-o',str(out)],capture_output=True,text=True)
    assert run.returncode==0,run.stdout+run.stderr
    assert cluster.sha256(input_file)==before
    run=subprocess.run([sys.executable,str(ROOT/'scripts/cluster.py'),'audit',str(out)],capture_output=True,text=True)
    assert run.returncode==0
    run=subprocess.run([sys.executable,str(ROOT/'scripts/cluster.py'),'generate',str(input_file),'-o',str(out)],capture_output=True,text=True)
    assert run.returncode==2

def test_index_has_real_schema_shape_and_pinned_commit():
    result=build_index('https://github.com/example/test','abcdef1234'*4,'2026-11-25T00:00:00Z','Test publisher')
    assert result['format']==1
    version=result['plugins'][0]['versions'][0]
    assert version['source']['type']=='git'
    assert len(version['source']['commit'])==40
    assert version['engines']['dsh']=='0.2.3-alpha.2'

@pytest.mark.parametrize('url,commit,date,author',[
    ('http://github.com/example/test','abcdef1234'*4,'2026-11-25T00:00:00Z','Test'),
    ('https://user:pass@github.com/example/test','abcdef1234'*4,'2026-11-25T00:00:00Z','Test'),
    ('https://github.com/example/test','0'*40,'2026-11-25T00:00:00Z','Test'),
    ('https://github.com/example/test','abcdef1234'*4,'2026-11-25T00:00:00','Test'),
    ('https://github.com/example/test','abcdef1234'*4,'2026-11-25T00:00:00Z',''),
])
def test_bad_index_parameters_rejected(url,commit,date,author):
    with pytest.raises(ValueError):build_index(url,commit,date,author)

def test_bind_requires_license_and_blocks_ambiguous_source(tmp_path):
    args=SimpleNamespace(source='cycleuser',role='gongwen-genre')
    with pytest.raises(ValueError):cluster.bind_upstream(args)
    args=SimpleNamespace(source='liuxiangjian',role='gongwen-style',license_reviewed=False,code_reviewed=False)
    with pytest.raises(ValueError):cluster.bind_upstream(args)

def test_local_binding_pins_git_commit_and_hashes(tmp_path):
    root=tmp_path/'repo';root.mkdir()
    def git(*args):return subprocess.run(['git','-c','core.hooksPath=/dev/null','-C',str(root),*args],check=True,capture_output=True,text=True).stdout.strip()
    git('init');git('config','user.email','test@example.invalid');git('config','user.name','Fixture')
    (root/'SKILL.md').write_text('Test fixture, not upstream code.');(root/'LICENSE').write_text('MIT fixture only')
    git('add','SKILL.md','LICENSE');git('commit','-m','fixture');commit=git('rev-parse','HEAD')
    args=SimpleNamespace(source='liuxiangjian',role='gongwen-style',root=str(root),entry='SKILL.md',license_file='LICENSE',commit=commit,
                         license_reviewed=True,code_reviewed=True,base_lock=None,output=str(tmp_path/'lock.json'))
    result=cluster.bind_upstream(args);assert result['integration_mode']=='reference-only'
    lock=cluster.read_json(args.output);assert lock['bindings'][0]['git_head_verified']
    assert lock['bindings'][0]['sha256']==cluster.sha256(root/'SKILL.md')
    (root/'SKILL.md').write_text('tampered');args.output=str(tmp_path/'lock2.json')
    with pytest.raises(ValueError):cluster.bind_upstream(args)
