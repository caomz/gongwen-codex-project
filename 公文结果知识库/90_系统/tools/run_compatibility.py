#!/usr/bin/env python3
"""Synthetic-only compatibility run against the explicitly supplied original cluster.
Runs its local Python tools; no host-app install, download, model invocation or acceptance.
"""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
import vault_bridge as b

VAULT=Path(__file__).resolve().parents[2]
TASK='80_合成演示/07_任务/DEMO-WEEK-01.md'

def copy_selected_demo(source: Path, destination: Path) -> dict:
 # Only read the explicit demo selection, never enumerate/copy the live vault.
 selected=b.Selection(source,TASK,True)
 selected.build();selected.store.unchanged()
 destination.mkdir(mode=0o700)
 (destination/'70_导出').mkdir(mode=0o700)
 for name,raw in selected.store.snapshots.items():
  p=destination/name;p.parent.mkdir(parents=True,exist_ok=True)
  with p.open('xb') as f:f.write(raw)
 selected.store.unchanged()
 return {'selected_file_count':len(selected.store.snapshots),'whole_vault_copied':False}

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--cluster',required=True);p.add_argument('--output',required=True)
 a=p.parse_args();cluster=Path(a.cluster).expanduser().resolve();out=Path(a.output).expanduser().absolute()
 try:
  package=json.loads((cluster/'package.json').read_bytes())
  if package['name']!='dsh-gongwen-cluster' or package['version']!=b.TARGET_CLUSTER:b.fail('CLUSTER_VERSION')
  for name in ('outcome-order.schema.json','outcome-context.schema.json'):
   if (cluster/'schemas'/name).read_bytes()!=(VAULT/'90_系统/schemas'/name).read_bytes():b.fail('SCHEMA_MISMATCH')
  if out.exists() or out.is_symlink():b.fail('OUTPUT_EXISTS')
  out.mkdir(parents=True,mode=0o700)
  stages=[]
  def run(label,command):
   proc=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,
                       env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},timeout=120)
   (out/(label+'.stdout.json')).write_text(proc.stdout,encoding='utf-8')
   (out/(label+'.stderr.txt')).write_text(proc.stderr,encoding='utf-8')
   try:result=json.loads(proc.stdout)
   except ValueError:b.fail('UPSTREAM_RESPONSE_NOT_JSON')
   stages.append({'name':label,'returncode':proc.returncode,'ok':result.get('ok') is True})
   if proc.returncode or result.get('ok') is not True:b.fail('UPSTREAM_STAGE_FAILED')
  with tempfile.TemporaryDirectory(prefix='gongwen-kb-') as temp:
   v=Path(temp)/'vault'
   copy_selected_demo(VAULT,v)
   snap=v/'70_导出/COMPAT-SNAPSHOT'
   b.export_case(b.Selection(v,TASK,True),snap);b.verify_case(snap,v)
   case=out/'case';shutil.copytree(snap,case)
  # The fixed demonstration candidate is NOT a model-generated answer.
  doc=out/'candidate.document.json'
  shutil.copy2(VAULT/'80_合成演示/candidate.document.json',doc)
  mapping=json.loads((VAULT/'80_合成演示/candidate.map.reference.json').read_bytes())
  for key,path in [('order_sha256',case/'order.json'),('context_sha256',case/'context.json'),('document_sha256',doc)]:
   mapping[key]=b.digest(path.read_bytes())
  mp=out/'candidate.map.json';mp.write_bytes(b.json_bytes(mapping))
  exe=[sys.executable,str(cluster/'scripts/outcome.py')]
  args=['--case-root',str(case),'--order',str(case/'order.json'),'--context',str(case/'context.json')]
  run('01-plan',exe+['plan']+args)
  run('02-check',exe+['check']+args+['--document',str(doc),'--map',str(mp)])
  run('03-deliver',exe+['deliver']+args+['--document',str(doc),'--map',str(mp),'--workspace',str(out/'delivery')])
  run('04-verify',exe+['verify',str(out/'delivery')])
  result={'ok':True,'synthetic_only':True,'cluster_version':package['version'],'stages':stages,
          'obsidian_gui_tested':False,'dsh_host_tested':False,'model_drafting_tested':False,
          'real_customer_acceptance':False,'visual_inspection_required':True}
  (out/'compatibility-result.json').write_bytes(b.json_bytes(result))
  print(json.dumps(result,ensure_ascii=False));return 0
 except Exception as exc:
  code=str(exc) if isinstance(exc,b.KBError) else 'COMPATIBILITY_RUN_FAILED'
  print(json.dumps({'ok':False,'code':code},ensure_ascii=False));return 2

if __name__=='__main__':raise SystemExit(main())
