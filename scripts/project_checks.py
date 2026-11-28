#!/usr/bin/env python3
"""Read-only project checks. Never scans user business notes or repairs hashes."""
from __future__ import annotations
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from urllib.parse import unquote

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import skill_adapter

PINS={'python-docx':'1.2.0','lxml':'6.1.1','fonttools':'4.63.0',
      'jsonschema':'4.26.0','PyYAML':'6.0.3','pytest':'9.0.2'}


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_safe(root: Path, relative: str) -> bytes:
    rel=PurePosixPath(relative)
    if rel.is_absolute() or '..' in rel.parts or not rel.parts:
        raise ValueError('INVALID_MANIFEST_PATH')
    path=root
    for part in rel.parts:
        path/=part
        if path.is_symlink():raise ValueError('MANIFEST_SYMLINK')
    return path.read_bytes()


def verify_entries(root: Path, entries: list[dict]) -> list[dict]:
    issues=[];seen=set()
    for e in entries:
        name=e['path']
        if name in seen:
            issues.append({'code':'MANIFEST_DUPLICATE','path':name});continue
        seen.add(name)
        try:
            if hashlib.sha256(read_safe(root,name)).hexdigest()!=e['sha256']:
                issues.append({'code':'CONTENT_CHANGED','path':name})
        except (OSError,ValueError):issues.append({'code':'FILE_UNAVAILABLE','path':name})
    return issues


def local_links(path: Path, root: Path) -> list[dict]:
    text=path.read_text(encoding='utf-8')
    text=re.sub(r'(?ms)^```.*?^```\s*','',text)
    issues=[]
    for target in re.findall(r'\]\(([^)]+)\)',text):
        if re.match(r'[a-zA-Z][a-zA-Z0-9+.-]*:',target) or target.startswith('#'):continue
        rel=unquote(target.split('#')[0].split(' "')[0])
        dest=(path.parent/rel).resolve()
        if not dest.is_relative_to(root.resolve()) or not dest.exists():
            issues.append({'code':'BROKEN_LOCAL_LINK','file':path.relative_to(root).as_posix(),'target':rel})
    return issues


def audit(root: Path=ROOT) -> dict:
    issues=[]
    manifest=json.loads((root/'manifests/imported-source.json').read_bytes())
    issues+=verify_entries(root,manifest['files'])
    for name in json.loads((root/'manifests/project-files.json').read_bytes()).get('required_directories',[]):
        path=root/name
        if not path.is_dir() or path.is_symlink():issues.append({'code':'REQUIRED_DIRECTORY_MISSING','path':name})
    for path in skill_adapter.check(root):issues.append({'code':'CODEX_VIEW_DRIFT','path':path})
    roles=json.loads((root/'dsh-gongwen-cluster/registry/skills.json').read_bytes())['skills']
    expected={r['name'] for r in roles}|{'gongwen-regression'}
    paths=sorted((root/'.agents/skills').glob('*/SKILL.md'))
    actual={p.parent.name for p in paths}
    if actual!=expected:issues.append({'code':'SKILL_SET_MISMATCH'})
    for p in paths:
        if p.is_symlink() or p.parent.is_symlink():issues.append({'code':'SKILL_SYMLINK'});continue
        text=p.read_text(encoding='utf-8')
        front=text.split('---',2)[1] if text.startswith('---\n') and text.count('---')>=2 else ''
        if not re.search(r'^name:\s*'+re.escape(p.parent.name)+r'\s*$',front,re.M):
            issues.append({'code':'SKILL_NAME_MISMATCH','path':p.relative_to(root).as_posix()})
        if not re.search(r'^description:\s*\S',front,re.M):issues.append({'code':'SKILL_DESCRIPTION_MISSING'})
        issues+=local_links(p,root)
    for rel in ('AGENTS.md','README.md','docs/CODEX_WORKFLOW.md','docs/REGRESSION.md'):
        if not (root/rel).is_file():issues.append({'code':'PROJECT_DOC_MISSING','path':rel})
        else:issues+=local_links(root/rel,root)
    from local_resources import catalog_check, ResourceError
    try:
        resource_result=catalog_check(root)
        issues+=resource_result['issues']
    except (ResourceError,OSError,ValueError,KeyError,TypeError):
        issues.append({'code':'RESOURCE_CATALOG_UNAVAILABLE'})
    return {'ok':not issues,'skill_count':len(paths),'business_skills':len(roles),
            'source_files_checked':len(manifest['files']),'issues':issues,
            'business_notes_scanned':False,'codex_live_tested':False}


def binary_version(name: str) -> str | None:
    if not shutil.which(name):return None
    try:
        p=subprocess.run([name,'--version'],capture_output=True,text=True,timeout=15)
        return p.stdout.strip().splitlines()[0] if p.returncode==0 and p.stdout.strip() else None
    except (OSError,subprocess.SubprocessError):return None


def doctor(root: Path=ROOT) -> dict:
    deps={}
    for name,want in PINS.items():
        try:actual=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:actual=None
        deps[name]={'required':want,'installed':actual,'ok':actual==want}
    checks=audit(root)
    node=binary_version('node');git=binary_version('git')
    n=re.search(r'v?(\d+)',node or '')
    node_ok=bool(n and int(n.group(1))>=22)
    preview={'name':'Noto Sans CJK SC','available':False,'installed_by_project':False}
    if all(e['ok'] for e in deps.values()):
        sys.path.insert(0,str(root/'dsh-gongwen-cluster/vendor/official-doc-writer'))
        try:
            from local_resources import font_check
            checked=font_check(family=preview['name'],root=root)
            preview['available']=checked['ok']
            preview['method']=checked['method']
        except Exception:preview['check_failed']=True
    runtime_ok=sys.version_info>=(3,11) and all(e['ok'] for e in deps.values())
    full_ready=runtime_ok and checks['ok'] and node_ok and bool(git) and preview['available'] and os.name=='posix'
    warnings=[]
    if not preview['available']:warnings.append('合成回归夹具使用Noto Sans CJK SC；请自行准备获准字体。demo可显式指定其他本机预览字体。')
    if os.name!='posix':warnings.append('原回归含POSIX/Git和链接测试；Windows原生可能跳过，严格全通过建议在Linux/WSL2复跑。')
    return {'ok':runtime_ok and checks['ok'] and node_ok and bool(git),
            'python':sys.version.split()[0],'python_executable':sys.executable,
            'dependencies':deps,'node':node,'node_ok_for_local_tests':node_ok,'git':git,
            'preview_font':preview,'full_regression_prerequisites_met':full_ready,
            'project_checks':checks,'warnings':warnings,
            'codex_cli_present':bool(shutil.which('codex')),'codex_live_tested':False,
            'network_calls':False,'dsh_engine_compatibility_claimed':False}


def verify_release(root: Path=ROOT) -> dict:
    path=root/'SOURCE_SHA256SUMS'
    if not path.is_file():return {'ok':False,'code':'RELEASE_MANIFEST_MISSING'}
    entries=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        sha,sep,name=line.partition('  ')
        if not sep or not re.fullmatch('[a-f0-9]{64}',sha):return {'ok':False,'code':'RELEASE_MANIFEST_INVALID'}
        entries.append({'path':name,'sha256':sha})
    issues=verify_entries(root,entries)
    return {'ok':not issues,'files_checked':len(entries),'issues':issues,
            'unlisted_business_files_not_scanned':True,'signature_verified':False}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['check','doctor','verify-release'])
    a=p.parse_args(argv)
    result={'check':audit,'doctor':doctor,'verify-release':verify_release}[a.command]()
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['ok'] else 2

if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError,KeyError,IndexError):
        print(json.dumps({'ok':False,'code':'PROJECT_FILES_INVALID'}));raise SystemExit(2)
