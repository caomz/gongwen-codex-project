#!/usr/bin/env python3
"""One-command full regression with preserved legacy suites and explicit skip accounting."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from project_checks import audit
from test_workspace import stage


def parse_junit(path: Path) -> dict:
    tree=ET.parse(path)
    suites=list(tree.iter('testsuite'))
    if not suites:raise ValueError('NO_JUNIT_SUITES')
    return {key:sum(int(s.attrib.get(key,0)) for s in suites)
            for key in ('tests','failures','errors','skipped')}


def group_ok(result: dict) -> bool:
    return (result.get('returncode')==0 and result.get('tests',0)>0
            and all(result.get(k,0)==0 for k in ('failures','errors','skipped','cancelled')))


def write_json(path: Path, data: dict):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True)
    a=p.parse_args(argv);out=Path(a.output).expanduser().absolute()
    if out.exists() or out.is_symlink():
        print(json.dumps({'ok':False,'code':'OUTPUT_EXISTS'}));return 2
    out.mkdir(parents=True,mode=0o700)
    started=time.monotonic();pre=audit();write_json(out/'precheck.json',pre)
    if not pre['ok']:
        result={'ok':False,'code':'PROJECT_PRECHECK_FAILED','tests':0,'issues':pre['issues']}
        write_json(out/'summary.json',result);print(json.dumps(result,ensure_ascii=False));return 2
    test_root=out/'synthetic-test-project'
    staging=stage(ROOT,test_root)
    write_json(out/'test-workspace.json',staging)
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1','PYTHONUTF8':'1'}
    groups=[]
    commands=[('inherited',[sys.executable,str(test_root/'验收工具/run_all.py'),'--output',str(out/'inherited')],900),
              ('codex_project',[sys.executable,'-m','pytest','-q','-p','no:cacheprovider','tests',
                                '--junitxml='+str(out/'codex-project.xml')],300)]
    for name,command,timeout in commands:
        t=time.monotonic()
        try:
            proc=subprocess.run(command,cwd=test_root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                text=True,encoding='utf-8',errors='replace',timeout=timeout)
            (out/(name+'.log')).write_text(proc.stdout,encoding='utf-8')
            if name=='inherited':
                raw=json.loads((out/'inherited/summary.json').read_bytes())
                g={'group':name,'returncode':proc.returncode,'tests':raw['tests'],
                   'failures':sum(x.get('failures',x.get('fail',0)) for x in raw['groups']),
                   'errors':sum(x.get('errors',0) for x in raw['groups']),
                   'skipped':sum(x.get('skipped',0) or 0 for x in raw['groups']),
                   'cancelled':sum(x.get('cancelled',0) or 0 for x in raw['groups']),
                   'details':raw['groups']}
                g['ok']=raw['ok'] and raw['tests']==618 and group_ok(g)
            else:
                g={'group':name,'returncode':proc.returncode,**parse_junit(out/'codex-project.xml')}
                g['ok']=group_ok(g)
        except (OSError,ValueError,KeyError,ET.ParseError,subprocess.SubprocessError):
            g={'group':name,'ok':False,'code':'GROUP_NOT_COMPLETED','tests':0}
        g['seconds']=round(time.monotonic()-t,3);groups.append(g)
        print(json.dumps({'group':name,'ok':g['ok'],'tests':g['tests']},ensure_ascii=False),flush=True)
    post=audit();write_json(out/'postcheck.json',post)
    result={'ok':all(g['ok'] for g in groups) and post['ok'],
            'tests':sum(g['tests'] for g in groups),
            'failures':sum(g.get('failures',0) for g in groups),
            'errors':sum(g.get('errors',0) for g in groups),
            'skipped':sum(g.get('skipped',0) for g in groups),
            'groups':groups,'source_unchanged':post['ok'],'test_workspace':staging,
            'seconds':round(time.monotonic()-started,3),'utc':datetime.now(timezone.utc).isoformat(),
            'codex_live_tested':False,'gui_tested':False,'model_drafting_tested':False,
            'real_customer_effectiveness_proven':False,'final_issue_approval':False}
    write_json(out/'summary.json',result)
    (out/'SUMMARY.md').write_text('# 本次回归\n\n'+
        f"通过判定：{result['ok']}。用例 {result['tests']}；失败 {result['failures']}；错误 {result['errors']}；跳过 {result['skipped']}。\n\n"+
        '这是本地合成回归，不包含Codex登录/实机会话、模型写作、GUI或客户验收。任何跳过均不算严格全通过。\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['ok'] else 2

if __name__=='__main__':
    try:raise SystemExit(main())
    except KeyboardInterrupt:
        print(json.dumps({'ok':False,'code':'REGRESSION_INTERRUPTED'}));raise SystemExit(130)
    except (OSError,ValueError):
        print(json.dumps({'ok':False,'code':'REGRESSION_NOT_STARTED'}));raise SystemExit(2)
