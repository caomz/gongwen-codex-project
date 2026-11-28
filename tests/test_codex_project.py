"""Project integration regressions; all data synthetic, no Codex/network/GUI calls."""
from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest
import yaml

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import skill_adapter as adapter
import project_checks as checks
import regress
import setup_env
import test_workspace
spec=importlib.util.spec_from_file_location('project_cli_under_test',ROOT/'project.py')
project=importlib.util.module_from_spec(spec);spec.loader.exec_module(project)
ROLES=json.loads((ROOT/'dsh-gongwen-cluster/registry/skills.json').read_bytes())['skills']


def invoke(args,cwd=None):
    return subprocess.run([sys.executable,str(ROOT/'project.py'),*args],cwd=cwd or ROOT,
                          capture_output=True,text=True,encoding='utf-8',timeout=50,
                          env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONUTF8':'1'})


@pytest.mark.parametrize('role',ROLES,ids=lambda r:r['name'])
def test_ten_project_skills_rebase_and_preserve_role(role):
    source=(ROOT/'dsh-gongwen-cluster'/role['file']).read_text(encoding='utf-8')
    path=ROOT/'.agents/skills'/role['name']/'SKILL.md'
    text=path.read_text(encoding='utf-8')
    assert text==adapter.adapt_skill(source)
    props=yaml.safe_load(text.split('---',2)[1])
    assert props['name']==role['name'] and props['description']==role['description']
    assert '## 唯一职责' in text and 'Codex 项目入口' in text
    assert '所有路径从provider' not in text
    assert checks.local_links(path,ROOT)==[]
    assert not path.is_symlink()


def test_skill_count_and_root_guidance():
    paths=list((ROOT/'.agents/skills').glob('*/SKILL.md'))
    names=[yaml.safe_load(p.read_text(encoding='utf-8').split('---',2)[1])['name'] for p in paths]
    assert len(names)==11 and len(set(names))==11
    assert 'gongwen-regression' in names
    text=(ROOT/'AGENTS.md').read_text(encoding='utf-8')
    for expected in ('python project.py test','不扫描','candidate_pending_customer_acceptance'):
        # "不扫描" is represented more precisely in the actual project rules.
        if expected=='不扫描':assert '不索引、扫描' in text
        else:assert expected in text
    assert not (ROOT/'.codex').exists()


def test_all_imported_files_are_byte_identical():
    m=json.loads((ROOT/'manifests/imported-source.json').read_bytes())
    assert len(m['files'])==198
    assert checks.verify_entries(ROOT,m['files'])==[]
    assert checks.audit()['ok']


def test_audit_does_not_read_unselected_business_note(monkeypatch,tmp_path):
    # Construct only a minimal manifest. Guard any attempt to read a real note.
    root=tmp_path/'live';root.mkdir();(root/'manifests').mkdir()
    (root/'manifests/imported-source.json').write_text(json.dumps({'files':[{'path':'seed.txt'}]}))
    (root/'manifests/project-files.json').write_text(json.dumps({'files':['AGENTS.md']}))
    (root/'seed.txt').write_text('synthetic');(root/'AGENTS.md').write_text('synthetic rules')
    private=root/'公文结果知识库/02_来源/PRIVATE_NOT_SELECTED.md'
    private.parent.mkdir(parents=True);private.write_text('synthetic sentinel must not be copied')
    raw=Path.read_bytes
    def protect(path,*a,**kw):
        if path==private:raise AssertionError('Unexpected business read')
        return raw(path,*a,**kw)
    monkeypatch.setattr(Path,'read_bytes',protect)
    dest=tmp_path/'isolated'
    result=test_workspace.stage(root,dest)
    assert result['files_copied']==2 and not result['whole_vault_enumerated']
    assert not (dest/'公文结果知识库').exists()


@pytest.mark.parametrize('rel',['../escape','/absolute','a/../../escape'])
def test_manifest_rejects_escaping_paths(tmp_path,rel):
    with pytest.raises(ValueError):checks.read_safe(tmp_path,rel)


def test_file_manifest_detects_change_and_duplicate(tmp_path):
    p=tmp_path/'a';p.write_bytes(b'a');record={'path':'a','sha256':checks.checksum(p)}
    assert checks.verify_entries(tmp_path,[record])==[]
    p.write_bytes(b'b')
    issues=checks.verify_entries(tmp_path,[record,record])
    assert {e['code'] for e in issues}=={'CONTENT_CHANGED','MANIFEST_DUPLICATE'}


def test_adapter_detects_modified_view_without_repair(tmp_path,monkeypatch):
    expected={'.agents/skills/x/SKILL.md':b'expected'}
    monkeypatch.setattr(adapter,'expected',lambda root:expected)
    p=tmp_path/'.agents/skills/x/SKILL.md';p.parent.mkdir(parents=True);p.write_bytes(b'changed')
    assert adapter.check(tmp_path)==['.agents/skills/x/SKILL.md']
    assert p.read_bytes()==b'changed'


def test_adapter_rejects_missing_frontmatter():
    with pytest.raises(ValueError):adapter.adapt_skill('No frontmatter')


@pytest.mark.parametrize('args',[['--help'],['knowledge','--help'],['outcome','--help'],['cluster','--help']])
def test_cli_help_from_unrelated_directory(tmp_path,args):
    p=invoke(args,tmp_path)
    assert p.returncode==0 and 'usage:' in p.stdout and 'Traceback' not in p.stderr


def test_cli_check_is_relocatable_from_other_cwd(tmp_path):
    p=invoke(['check'],tmp_path)
    assert p.returncode==0 and json.loads(p.stdout)['skill_count']==11


@pytest.mark.parametrize('extra',[[],['--vault','公文结果知识库'],['--vault=公文结果知识库']])
def test_knowledge_doctor_default_and_explicit_vault_from_outside(tmp_path,extra):
    p=invoke(['knowledge','doctor',*extra],tmp_path)
    assert p.returncode==0
    assert json.loads(p.stdout)['pinned_bridge_verified']


def test_unknown_command_reports_failure(tmp_path):
    p=invoke(['not-a-command'],tmp_path)
    assert p.returncode!=0 and 'Traceback' not in p.stderr


@pytest.mark.parametrize('name',['knowledge','outcome','cluster'])
def test_forward_dispatch_uses_no_shell_and_project_cwd(monkeypatch,name):
    calls=[]
    monkeypatch.setattr(project,'runtime_python',lambda:sys.executable)
    def fake(cmd,**kwargs):calls.append((cmd,kwargs));return SimpleNamespace(returncode=0)
    monkeypatch.setattr(project.subprocess,'run',fake)
    assert project.main([name,'--help'])==0
    cmd,kw=calls[0]
    assert cmd[:2]==[sys.executable,str(project.FORWARDED[name])]
    assert kw['cwd']==ROOT and not kw.get('shell',False)


def test_explicit_vault_not_replaced_by_default(monkeypatch):
    calls=[]
    monkeypatch.setattr(project,'run',lambda p,args,**kw:calls.append(args) or 0)
    project.main(['knowledge','doctor','--vault=/explicit/library'])
    assert calls[0]==['doctor','--vault=/explicit/library']


def test_current_interpreter_used_when_no_project_venv(tmp_path,monkeypatch):
    monkeypatch.setattr(project,'ROOT',tmp_path)
    assert project.runtime_python()==sys.executable


def test_local_venv_preferred_and_incomplete_refused(tmp_path,monkeypatch):
    monkeypatch.setattr(project,'ROOT',tmp_path)
    v=tmp_path/'.venv';v.mkdir()
    with pytest.raises(ValueError,match='VENV_INCOMPLETE'):project.runtime_python()
    (v/'pyvenv.cfg').write_text('synthetic')
    exe=v/('Scripts/python.exe' if os.name=='nt' else 'bin/python');exe.parent.mkdir();exe.write_bytes(b'synthetic')
    assert project.runtime_python()==str(exe)


def test_bootstrap_dry_run_no_files_created(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(setup_env,'ROOT',tmp_path)
    assert setup_env.main(['--print-only'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['dry_run'] and not (tmp_path/'.venv').exists()
    assert result['may_use_network'] is True


def test_bootstrap_offline_wheelhouse_plan(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(setup_env,'ROOT',tmp_path)
    wheels=tmp_path/'wheels';wheels.mkdir()
    assert setup_env.main(['--offline','--wheelhouse',str(wheels),'--print-only'])==0
    result=json.loads(capsys.readouterr().out)
    assert '--no-index' in result['install_command'] and not result['may_use_network']
    assert not (tmp_path/'.venv').exists()


def test_bootstrap_refuses_unowned_venv_directory(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(setup_env,'ROOT',tmp_path)
    v=tmp_path/'.venv';v.mkdir();(v/'important').write_text('keep')
    assert setup_env.main(['--print-only'])==2
    assert json.loads(capsys.readouterr().out)['code']=='VENV_DIRECTORY_NOT_OWNED'
    assert (v/'important').read_text()=='keep'


def test_bootstrap_missing_wheelhouse_has_no_side_effect(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(setup_env,'ROOT',tmp_path)
    assert setup_env.main(['--offline','--wheelhouse',str(tmp_path/'missing')])==2
    assert not (tmp_path/'.venv').exists()


@pytest.mark.parametrize('bad',[
    {'returncode':2},{'tests':0},{'skipped':1},{'failures':1},{'errors':1},{'cancelled':1}
])
def test_regression_never_counts_incomplete_as_success(bad):
    result={'returncode':0,'tests':10,'failures':0,'errors':0,'skipped':0,'cancelled':0}
    assert regress.group_ok(result)
    result.update(bad);assert not regress.group_ok(result)


def test_junit_aggregation_counts_errors_and_skips(tmp_path):
    p=tmp_path/'a.xml';p.write_text('<testsuites><testsuite tests="2" failures="1" errors="0" skipped="0"/><testsuite tests="3" failures="0" errors="1" skipped="1"/></testsuites>')
    assert regress.parse_junit(p)=={'tests':5,'failures':1,'errors':1,'skipped':1}


def test_no_junit_suites_rejected(tmp_path):
    p=tmp_path/'empty.xml';p.write_text('<testsuites/>')
    with pytest.raises(ValueError):regress.parse_junit(p)


@pytest.mark.parametrize('command',['test','demo'])
def test_existing_output_rejected_without_damage(tmp_path,command):
    dest=tmp_path/'有 空格';dest.mkdir();marker=dest/'keep.txt';marker.write_text('KEEP')
    p=invoke([command,'--output',str(dest)])
    assert p.returncode!=0 and 'OUTPUT_EXISTS' in p.stdout
    assert marker.read_text()=='KEEP' and list(dest.iterdir())==[marker]


def test_real_project_demo_then_independent_verify_from_outside(tmp_path):
    out=tmp_path/'中文 新交付'
    p=invoke(['demo','--output',str(out)],tmp_path)
    assert p.returncode==0,p.stdout+p.stderr
    result=json.loads((out/'demo-result.json').read_bytes())
    assert result['ok'] and result['prewritten_candidate'] and not result['model_drafting_tested']
    assert not result['whole_vault_copied'] and not result['final_issue_approval']
    assert (out/'delivery/document.docx').is_file()
    p=invoke(['knowledge','verify','--vault',str(out/'synthetic-vault'),
              '--case-root',str(out/'synthetic-vault/70_导出/DEMO-v1'),
              '--workspace',str(out/'delivery')],tmp_path)
    r=json.loads(p.stdout)
    assert p.returncode==0 and r['delivery_binding_verified'] and r['knowledge_projection_verified']


def test_missing_dependency_doctor_is_not_success(monkeypatch):
    real=checks.importlib.metadata.version
    def missing(name):
        if name=='python-docx':raise checks.importlib.metadata.PackageNotFoundError(name)
        return real(name)
    monkeypatch.setattr(checks.importlib.metadata,'version',missing)
    r=checks.doctor()
    assert not r['ok'] and not r['full_regression_prerequisites_met']
    assert r['dependencies']['python-docx']['installed'] is None


def test_missing_node_doctor_is_not_success(monkeypatch):
    real=checks.binary_version
    monkeypatch.setattr(checks,'binary_version',lambda name:None if name=='node' else real(name))
    r=checks.doctor()
    assert not r['ok'] and not r['node_ok_for_local_tests']


def test_unsupported_node_doctor_is_not_success(monkeypatch):
    real=checks.binary_version
    monkeypatch.setattr(checks,'binary_version',lambda name:'v20.0.0' if name=='node' else real(name))
    assert not checks.doctor()['ok']


def test_release_verification_missing_or_changed_manifest(tmp_path):
    assert checks.verify_release(tmp_path)['code']=='RELEASE_MANIFEST_MISSING'
    p=tmp_path/'a.md';p.write_text('original')
    (tmp_path/'SOURCE_SHA256SUMS').write_text(checks.checksum(p)+'  a.md\n')
    assert checks.verify_release(tmp_path)['ok']
    p.write_text('modified')
    assert not checks.verify_release(tmp_path)['ok']


def test_gitignore_protects_business_areas(tmp_path):
    shutil.copyfile(ROOT/'.gitignore',tmp_path/'.gitignore')
    subprocess.run(['git','init','-q'],cwd=tmp_path,check=True)
    names=['公文结果知识库/02_来源/客户材料.txt','公文结果知识库/07_任务/CASE.md','runs/demo/document.docx','.venv/bin/python','公文结果知识库/00_工作台/收件箱/私人.md','公文结果知识库/02_来源/原文/private.txt']
    for name in names:
        p=subprocess.run(['git','check-ignore','-q',name],cwd=tmp_path)
        assert p.returncode==0,name
    for name in ['.agents/skills/gongwen-draft/SKILL.md','公文结果知识库/99_模板/03_本期事实.md','公文结果知识库/02_来源/README.md','公文结果知识库/02_来源/原文/.gitkeep']:
        p=subprocess.run(['git','check-ignore','-q',name],cwd=tmp_path)
        assert p.returncode==1,name


@pytest.mark.parametrize('name',['公文结果知识库/02_来源/private.md','.venv/bin/python','../outside','runs/output.txt'])
def test_test_workspace_rejects_expanded_project_scope(tmp_path,name):
    (tmp_path/'manifests').mkdir()
    (tmp_path/'manifests/imported-source.json').write_text(json.dumps({'files':[]}))
    (tmp_path/'manifests/project-files.json').write_text(json.dumps({'files':[name]}))
    with pytest.raises(ValueError):test_workspace.selected_paths(tmp_path)


def test_real_isolated_test_checkout_matches_selected_source(tmp_path):
    dest=tmp_path/'隔离 项目'
    result=test_workspace.stage(ROOT,dest)
    assert result['files_copied']>198
    assert result['empty_directories_preserved']==3
    for name in ('02_来源/原文','02_来源/附件','00_工作台/收件箱'):
        assert (dest/'公文结果知识库'/name).is_dir()
    assert checks.audit(dest)['ok']
    assert not (dest/'.venv').exists()
    assert not (dest/'runs').exists()
    assert (dest/'.agents/skills/gongwen-regression/SKILL.md').is_file()


def test_test_workspace_refuses_existing_destination(tmp_path):
    dest=tmp_path/'exists';dest.mkdir();(dest/'keep').write_text('keep')
    with pytest.raises(ValueError,match='TEST_WORKSPACE_EXISTS'):test_workspace.stage(ROOT,dest)
    assert (dest/'keep').read_text()=='keep'



def test_git_clone_preserves_imported_bytes_and_empty_folders(tmp_path):
    repo=tmp_path/'source';clone=tmp_path/'克隆 有 空格'
    test_workspace.stage(ROOT,repo)
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update({'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull})
    def git(args,cwd):
        return subprocess.run(['git',*args],cwd=cwd,env=env,capture_output=True,text=True,check=True,timeout=30)
    git(['init','-q'],repo)
    git(['-c','core.autocrlf=true','add','--','.'],repo)
    git(['-c','user.name=Synthetic QA','-c','user.email=qa@example.invalid',
         '-c','commit.gpgsign=false','commit','-qm','Synthetic checkout'],repo)
    git(['clone','--quiet',str(repo),str(clone)],tmp_path)
    assert checks.audit(clone)['ok']
    assert (clone/'公文结果知识库/02_来源/原文/.gitkeep').is_file()
    assert (clone/'公文结果知识库/02_来源/附件/.gitkeep').is_file()
    assert (clone/'公文结果知识库/00_工作台/收件箱/.gitkeep').is_file()
