#!/usr/bin/env python3
"""Re-run bundled synthetic regressions in isolated processes; no dependency installation."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
C=ROOT/'dsh-gongwen-cluster';V=ROOT/'公文结果知识库'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,help='New log directory; not overwritten')
    args=parser.parse_args(argv);out=Path(args.output).expanduser().absolute()
    if out.exists() or out.is_symlink():
        print(json.dumps({'ok':False,'code':'OUTPUT_EXISTS'}));return 2
    out.mkdir(parents=True,mode=0o700)
    groups=[('node',C,['node','--test']+[str(p) for p in sorted((C/'tests').glob('*.test.mjs'))]),
            ('cluster',C,[sys.executable,'-m','pytest','-q','-p','no:cacheprovider','tests','vendor/official-doc-writer/tests']),
            ('vault',V,[sys.executable,'-m','pytest','-q','-p','no:cacheprovider','90_系统/tests/test_bridge.py']),
            ('pairing',ROOT,[sys.executable,'-m','pytest','-q','-p','no:cacheprovider','验收工具/tests'])]
    results=[]
    for name,cwd,command in groups:
        if name!='node':command+=['--junitxml='+str(out/(name+'.xml'))]
        started=time.monotonic()
        try:
            proc=subprocess.run(command,cwd=cwd,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},
                                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=300)
            (out/(name+'.log')).write_text(proc.stdout,encoding='utf8')
            result={'group':name,'returncode':proc.returncode,'seconds':round(time.monotonic()-started,3)}
            if name=='node':
                for label in ('tests','pass','fail','skipped','cancelled'):
                    matches=re.findall(r'^# '+label+r' (\d+)\s*$',proc.stdout,re.M)
                    result[label]=int(matches[-1]) if matches else None
            else:
                tree=ET.parse(out/(name+'.xml'))
                suites=tree.findall('.//testsuite')
                result.update({key:sum(int(s.attrib.get(key,0)) for s in suites) for key in ('tests','failures','errors','skipped')})
            result['ok']=proc.returncode==0 and result.get('tests',0)>0 and result.get('skipped')==0
            results.append(result)
        except Exception:
            results.append({'group':name,'ok':False,'code':'GROUP_NOT_COMPLETED'})
    result={'ok':all(r['ok'] for r in results),'groups':results,
            'tests':sum(r.get('tests') or 0 for r in results),'gui_acceptance':False,'business_effectiveness_proven':False}
    (out/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['ok'] else 2

if __name__=='__main__':raise SystemExit(main())
