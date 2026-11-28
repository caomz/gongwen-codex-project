#!/usr/bin/env python3
"""Run a prewritten synthetic paired demo without reading unselected business notes."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
CLUSTER=ROOT/'dsh-gongwen-cluster'
VAULT=ROOT/'公文结果知识库'
sys.path[:0]=[str(CLUSTER/'scripts'),str(CLUSTER/'vendor/official-doc-writer')]
import knowledge as k
import cluster as c

TASK='80_合成演示/07_任务/DEMO-WEEK-01.md'


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,help='New directory; never overwritten')
    p.add_argument('--long',action='store_true',help='Synthetic repeated-text summary pagination stress fixture')
    p.add_argument('--preview-font',help='Explicit locally installed licensed preview font; never downloaded')
    a=p.parse_args(argv)
    out=Path(a.output).expanduser().absolute()
    try:
        _,b,_=k.load_bridge(VAULT)
        selected=b.Selection(VAULT,TASK,True);selected.build();selected.store.unchanged()
        if out.exists() or out.is_symlink():raise k.KnowledgeError('OUTPUT_EXISTS')
        out.mkdir(parents=True,mode=0o700)
        v=out/'synthetic-vault';v.mkdir();(v/'70_导出').mkdir()
        # Do not enumerate/copy the source vault. Only the explicit allowlist and
        # four reviewed system resources are needed in the isolated demo vault.
        files=dict(selected.store.snapshots)
        for name in ('90_系统/tools/vault_bridge.py','90_系统/compatibility.json',
                     '90_系统/schemas/outcome-order.schema.json','90_系统/schemas/outcome-context.schema.json'):
            _,files[name]=k.local_file(VAULT,name)
        for name,raw in files.items():
            target=v/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
        selected.store.unchanged()
        document=json.loads((VAULT/'80_合成演示/candidate.document.json').read_bytes())
        mapping=json.loads((VAULT/'80_合成演示/candidate.map.reference.json').read_bytes())
        if a.long:
            import yaml
            def update(name,**fields):
                target=v/name;props,body=b.parse_note(target.read_bytes());props.update(fields)
                target.write_text('---\n'+yaml.safe_dump(props,allow_unicode=True,sort_keys=False)+'---\n'+body,encoding='utf8')
            update(TASK,material_type='period_summary')
            update('80_合成演示/11_规范/DEMO-规范.md',max_chars=3000)
            update('80_合成演示/05_偏好/R1.md',material_types=['brief','period_summary'])
            document['title']='合成阶段总结分页压力样例'
            old_blocks=document['body_blocks'];old_maps=mapping['blocks'];blocks=[];maps=[]
            for block,blockmap in zip(old_blocks,old_maps):
                count=1 if block['kind']=='heading' else 9
                for _ in range(count):
                    blocks.append(dict(block));maps.append({**blockmap,'index':len(blocks)-1})
            document['body_blocks']=blocks;mapping['blocks']=maps
        if a.preview_font:
            document['fonts']={name:a.preview_font for name in document['fonts']}
        snap=v/'70_导出/DEMO-v1'
        stages=[{'step':'prepare','result':k.prepare(v,TASK,snap,True)}]
        candidate=out/'candidate';candidate.mkdir()
        doc=candidate/'document.json';doc.write_bytes(b.json_bytes(document))
        for key,path in [('order',snap/'order.json'),('context',snap/'context.json'),('document',doc)]:
            mapping[key+'_sha256']=c.sha256(path)
        mp=candidate/'draft-map.json';mp.write_bytes(b.json_bytes(mapping))
        stages.append({'step':'check','result':k.check_or_deliver('check',v,snap,doc,mp)})
        stages.append({'step':'deliver','result':k.check_or_deliver('deliver',v,snap,doc,mp,out/'delivery')})
        stages.append({'step':'verify','result':k.verify_delivery(v,snap,out/'delivery')})
        result={'ok':True,'synthetic_only':True,'prewritten_candidate':True,'pagination_stress_only':a.long,
                'whole_vault_copied':False,'business_notes_modified':False,'stages':stages,
                'visual_review_required':True,'model_drafting_tested':False,'real_customer_acceptance':False,
                'host_apps_tested':False,'final_issue_approval':False}
        (out/'demo-result.json').write_bytes(b.json_bytes(result))
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except Exception as exc:
        code=str(exc) if isinstance(exc,k.KnowledgeError) else 'SYNTHETIC_DEMO_FAILED'
        print(json.dumps({'ok':False,'code':code,'message':'未完成；请查看依赖、字体和配套版本。失败工作区不能视为交付。'},ensure_ascii=False))
        return 2

if __name__=='__main__':raise SystemExit(main())
