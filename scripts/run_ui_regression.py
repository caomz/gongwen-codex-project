"""Optional explicit DOM regression, synthetic workspace, no automatic browser installs."""
import argparse, importlib.util, json, os
from pathlib import Path
import shutil, subprocess, sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from test_workspace import stage
from regress import parse_junit

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True);p.add_argument('--live',action='store_true');a=p.parse_args()
    out=Path(a.output).absolute()
    if out.exists():print(json.dumps({'ok':False,'code':'OUTPUT_EXISTS'}));return 2
    out.mkdir(parents=True)
    if importlib.util.find_spec('playwright') is None or not shutil.which('chromium'):
        result={'ok':False,'code':'UI_DEPENDENCY_MISSING','hint':'需显式准备Playwright和获准Chromium；不会自动安装或修改浏览器策略。','tests':0}
        (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False));return 2
    project=out/'synthetic-test-project';staging=stage(ROOT,project)
    env={**os.environ,'GONGWEN_PROJECT':str(project),'GONGWEN_DOM_OUTPUT':str(out/'dom'),'PYTHONDONTWRITEBYTECODE':'1','PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1','PYTHONUTF8':'1'}
    r=subprocess.run([sys.executable,'-m','pytest','-q','-p','no:cacheprovider',str(project/'tests/browser_repair_acceptance.py'),str(project/'tests/browser_followup_acceptance.py'),str(project/'tests/browser_stability_acceptance.py'),'--junitxml='+str(out/'dom.xml')],env=env,cwd=project,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    (out/'dom.log').write_text(r.stdout,encoding='utf-8');counts=parse_junit(out/'dom.xml')
    result={'ok':r.returncode==0 and not any(counts[k] for k in ('failures','errors','skipped')),**counts,
            'scope':'Chromium DOM with explicit mocked fetch; not live browser/API end-to-end', 'model_called':False,'staging':staging}
    if a.live:
        r=subprocess.run([sys.executable,str(project/'tests/browser_easy_check.py'),'--output',str(out/'live')],env=env,cwd=project,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=150)
        (out/'live.log').write_text(r.stdout,encoding='utf-8');result['live_browser_completed']=r.returncode==0
        result['ok']=result['ok'] and r.returncode==0
    else:result['live_browser_completed']=False
    (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['ok'] else 2
if __name__=='__main__':raise SystemExit(main())
