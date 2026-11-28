#!/usr/bin/env python3
"""Local delivery gates for periodic brief/summary review packages.

No network, automatic authoring, approval, identity authentication or automatic
learning. Host-model skills create candidates; explicit human review is separate.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import cluster as c
import workflow as w

class OutcomeError(ValueError):
    """Safe, fixed code only: never echo user text in CLI errors."""

def fail(code): raise OutcomeError(code)

def validate(name, data):
    from jsonschema import Draft202012Validator, FormatChecker
    schema=c.read_json(c.ROOT / 'schemas' / f'outcome-{name}.schema.json')
    if not Draft202012Validator(schema, format_checker=FormatChecker()).is_valid(data):
        fail('SCHEMA_' + name.upper().replace('-','_'))
    return data

def load(name, path): return validate(name, c.read_json(path))

def period(start, end):
    if date.fromisoformat(start)>date.fromisoformat(end): fail('INVALID_PERIOD')

def unique(values):
    if len(values)!=len(set(values)): fail('DUPLICATE_ID')

def stable_json(path):
    before=c.sha256(path); value=c.read_json(path)
    if before != c.sha256(path): fail('INPUT_CHANGED')
    return value, before

def active_rules(context, order):
    end=order['period_end']
    rules={r['id']:r for r in context['rules'] if r['status']=='confirmed' and r['valid_from']<=end<=r['valid_until'] and order['material_type'] in r['material_types']}
    keys={}
    for rule in rules.values():
        key=(rule['kind'],rule['key'])
        if key in keys and keys[key]!=rule['value']: fail('CONFLICTING_ACTIVE_RULES')
        keys[key]=rule['value']
    return rules

def inspect_context(order, context, case_root):
    period(order['period_start'],order['period_end'])
    if order['template_id'] != 'material-basic-v1': fail('TEMPLATE_NOT_IMPLEMENTED')
    if not order['scope_confirmed']: fail('SCOPE_NOT_CONFIRMED')
    if not order['data_policy']['environment_confirmed'] or order['data_policy']['model_route']=='unknown': fail('DATA_ROUTE_NOT_APPROVED')
    unique([s['id'] for s in order['required_sections']])
    for group in ('sources','facts','rules','pending'): unique([item['id'] for item in context[group]])
    unique([source['path'] for source in context['sources']])
    sources={s['id']:s for s in context['sources']}; texts={}; paths={}
    for sid,source in sources.items():
        if not source['authorized']: fail('SOURCE_NOT_AUTHORIZED')
        file=w.managed_path(Path(case_root).resolve(),source['path'],relative_only=True)
        if file.suffix.lower() not in ('.txt','.md'): fail('SOURCE_REQUIRES_REVIEWED_UTF8_EXTRACTION')
        raw=file.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=source['sha256']: fail('SOURCE_HASH_MISMATCH')
        if len(raw)>c.LIMIT: fail('SOURCE_TOO_LARGE')
        texts[sid]=raw.decode('utf-8');paths[sid]=file
    for fact in context['facts']:
        period(fact['period_start'],fact['period_end'])
        sid=fact['source_id']
        if sid not in texts: fail('SOURCE_REFERENCE_MISSING')
        if fact['start']>=fact['end'] or texts[sid][fact['start']:fact['end']]!=fact['quote']: fail('QUOTE_LOCATION_MISMATCH')
        if fact['critical'] and not fact['confirmed'] and fact['period_start'] >= order['period_start'] and fact['period_end'] <= order['period_end']:
            fail('UNCONFIRMED_CRITICAL_FACT')
    for rule in context['rules']: period(rule['valid_from'],rule['valid_until'])
    rules=active_rules(context,order)
    return sources,paths,rules

def check_case(case_root, order_path, context_path, document_path=None, map_path=None):
    """Deterministic integrity, declared approval and source anchoring only.
    Quote existence does NOT establish entailment or factual truth.
    """
    order,order_hash=stable_json(order_path); validate('order',order)
    context,context_hash=stable_json(context_path); validate('context',context)
    sources,paths,rules=inspect_context(order,context,case_root)
    result={'ok':True,'case_id':order['case_id'],'status':'context_ready_for_model_guided_drafting',
            'active_rules':sorted(rules),'source_count':len(sources),'fact_count':len(context['facts']),
            'semantic_truth_verified':False,'final_issue_approval':False,
            'blocking_pending':sum(p['severity']=='blocking' for p in context['pending'])}
    if not document_path:
        return result
    if map_path is None: fail('MAP_REQUIRED')
    document,document_hash=stable_json(document_path)
    mapping,map_hash=stable_json(map_path);validate('map',mapping)
    if mapping['case_id']!=order['case_id'] or mapping['order_sha256']!=order_hash or mapping['context_sha256']!=context_hash or mapping['document_sha256']!=document_hash:
        fail('DRAFT_VERSION_BINDING')
    sys.path.insert(0,str(c.VENDOR))
    from official_doc_writer.model import prepare_document
    from official_doc_writer.fonts import inspect_fonts
    data,_=prepare_document(document)
    # Product scope is ordinary short material, NOT a formal red-head dispatch.
    if data['mode']!='draft' or data['layout_profile']!='material' or data['header_mode']!='none' or data['secret_level']:
        fail('PRODUCT_SCOPE')
    if data['attachments'] or data['copy_to'] or data['print_issuer'] or data['print_date'] or data['signatory']:
        fail('UNSUPPORTED_PRODUCT_LAYOUT')
    if any(b['kind']=='table' for b in data['body_blocks']): fail('TABLE_OUT_OF_PILOT_SCOPE')
    text=data['title']+''.join(b['text'] for b in data['body_blocks'])
    if len(text)>order['max_chars']:fail('LENGTH_LIMIT')
    if result['blocking_pending'] or data['pending_items']: fail('UNRESOLVED_BLOCKING_ITEMS')
    indices=[b['index'] for b in mapping['blocks']]
    if sorted(indices)!=list(range(len(data['body_blocks']))): fail('BLOCK_COVERAGE')
    sections={s['id']:s['title'] for s in order['required_sections']};facts={f['id']:f for f in context['facts']}
    seen_sections=set();used_facts=set();substantive_facts=set();all_rule_ids=set()
    headings=[]; current_section=None
    for block_map in sorted(mapping['blocks'],key=lambda b:b['index']):
        block=data['body_blocks'][block_map['index']]; sid=block_map['section_id']
        if sid not in sections:fail('UNKNOWN_SECTION')
        unique(block_map['fact_ids']);unique(block_map['rule_ids'])
        if block['kind']=='heading':
            if block['text']!=sections[sid]:fail('HEADING_REQUIREMENT_MISMATCH')
            headings.append(sid); current_section=sid
        else:
            if current_section != sid: fail('PARAGRAPH_SECTION_MISMATCH')
            seen_sections.add(sid)
            if not block_map['fact_ids']:fail('PARAGRAPH_WITHOUT_SOURCE')
        for fid in block_map['fact_ids']:
            if fid not in facts:fail('FACT_REFERENCE_MISSING')
            fact=facts[fid]
            if not fact['confirmed']:fail('UNCONFIRMED_FACT')
            if fact['period_start']<order['period_start'] or fact['period_end']>order['period_end']:fail('OUT_OF_PERIOD_FACT')
            used_facts.add(fid)
            if block['kind']!='heading':substantive_facts.add(fid)
        for rid in block_map['rule_ids']:
            if rid not in rules:fail('EXPIRED_UNCONFIRMED_OR_OUT_OF_SCOPE_RULE')
            all_rule_ids.add(rid)
    if headings!=[s['id'] for s in order['required_sections']] or seen_sections!=set(sections):fail('REQUIRED_SECTION_COVERAGE')
    critical={f['id'] for f in facts.values() if f['critical'] and f['confirmed'] and f['period_start']>=order['period_start'] and f['period_end']<=order['period_end']}
    if not critical.issubset(substantive_facts):fail('CRITICAL_FACT_OMITTED')
    if any(change['fact_changed'] for change in mapping['changes']):fail('FACT_CHANGE_REQUIRES_NEW_CONFIRMED_LEDGER')
    # Explicitly available fonts are mandatory for this delivery path, even draft.
    # Availability is NOT proof of glyph coverage or final layout quality.
    fonts=inspect_fonts(data['fonts'])
    if not fonts['all_available']:fail('AVAILABLE_PREVIEW_FONTS_REQUIRED')
    if c.sha256(order_path)!=order_hash or c.sha256(context_path)!=context_hash or c.sha256(document_path)!=document_hash or c.sha256(map_path)!=map_hash:
        fail('INPUT_CHANGED')
    for sid,file in paths.items():
        if c.sha256(file)!=sources[sid]['sha256']:fail('SOURCE_CHANGED')
    result.update(status='technical_content_gates_passed_human_review_required',
                  referenced_facts=sorted(used_facts),referenced_rules=sorted(all_rule_ids),
                  source_coverage=1.0,automatic_acceptance=False,
                  hashes={'order':order_hash,'context':context_hash,'document':document_hash,'map':map_hash})
    return result

def supporting_texts(document, context, mapping, content_check):
    """Deterministically bind all customer-facing companion files, not just DOCX."""
    candidate='# '+document['title']+'\n\n'+'\n\n'.join(block['text'] for block in document['body_blocks'])+'\n'
    fact_lines=['# 事实与来源对照','本文件包含获准原始资料摘录，请与正文按同等权限保存。引用存在不证明结论真实。','']
    facts={f['id']:f for f in context['facts']}
    for fid in content_check['referenced_facts']:
        fact=facts[fid]
        positions=[str(item['index']) for item in mapping['blocks'] if fid in item['fact_ids']]
        fact_lines += [f"## {fid}",f"来源：{fact['source_id']}；字符范围：[{fact['start']}, {fact['end']})；正文块：{', '.join(positions)}",'引文：'+fact['quote'],'已登记事实：'+fact['statement'],'']
    pending=['# 待确认事项','事实与引文是否真正支持结论','目标Word/WPS逐页检查及文字完整性','客户约定范围验收；不等于签发审批']
    pending += [item['question'] for item in context['pending']]
    changes=['# 修改说明','本工具未改写正文。以下为候选起草或修改阶段申报的说明，尚需人工核对。']
    changes += [item['location']+'：'+item['reason'] for item in mapping['changes']]
    if not mapping['changes']:changes += ['首次交付；无已确认的修改记录。']
    return {'candidate.md':candidate,'facts.md':'\n'.join(fact_lines)+'\n',
            'pending.md':'\n\n'.join(pending)+'\n','changes.md':'\n\n'.join(changes)+'\n'}


def package_check(workspace):
    root=Path(workspace).resolve(strict=True)
    manifest_path=w.managed_path(root,'outcome-manifest.json')
    manifest=c.read_json(manifest_path)
    required={'schema_version','case_id','status','files','pipeline_receipt','order_sha256','context_sha256','document_sha256',
              'checks','unverified','human_identity_verified','final_issue_approval','full_compliance_certified'}
    if not isinstance(manifest,dict) or set(manifest)!=required or manifest['schema_version']!='1.0':fail('MANIFEST_SCHEMA')
    if manifest['status']!='candidate_pending_customer_acceptance' or any(manifest[k] is not False for k in ('human_identity_verified','final_issue_approval','full_compliance_certified')):fail('MANIFEST_APPROVAL_INVALID')
    if not isinstance(manifest['files'],list):fail('MANIFEST_FILES')
    names=[e.get('path') for e in manifest['files'] if isinstance(e,dict)]
    unique(names)
    fixed={'order.json','context.json','source.json','draft-map.json','document.docx','document.report.json','audit.json','delivery-manifest.json','facts.md','pending.md','changes.md','candidate.md','content-check.json'}
    if not fixed.issubset(set(names)):fail('MANIFEST_FILES')
    context=c.read_json(root/'context.json')
    allowed=fixed|{s['path'] for s in validate('context',context)['sources']}
    if set(names)!=allowed:fail('UNAUDITED_DELIVERY_FILE')
    for entry in manifest['files']:w._verify_entry(root,entry)
    entry=manifest['pipeline_receipt']
    receipt=w._verify_entry(root,entry)
    accepted=w.verify_receipt(receipt,root,root/'task.json')
    if accepted['skill']!='gongwen-release':fail('PIPELINE_INCOMPLETE')
    actual=check_case(root,root/'order.json',root/'context.json',root/'source.json',root/'draft-map.json')
    for name, text in supporting_texts(c.read_json(root/'source.json'),context,c.read_json(root/'draft-map.json'),actual).items():
        if (root/name).read_bytes()!=text.encode('utf-8'):fail('COMPANION_CONTENT_MISMATCH')
    if actual!=c.read_json(root/'content-check.json') or manifest['checks']!=actual:fail('CONTENT_CHECK_MISMATCH')
    if (manifest['case_id']!=actual['case_id'] or manifest['order_sha256']!=c.sha256(root/'order.json') or manifest['context_sha256']!=c.sha256(root/'context.json') or manifest['document_sha256']!=c.sha256(root/'document.docx')):fail('MANIFEST_BINDING')
    required_pending={'事实与引文是否真正支持结论','目标Word/WPS逐页检查及文字完整性','客户约定范围验收；不等于签发审批'}
    if not isinstance(manifest['unverified'],list) or not required_pending.issubset(set(manifest['unverified'])):fail('MANUAL_ITEMS_REMOVED')
    return manifest

def deliver(case_root, order_path, context_path, document_path, map_path, workspace):
    result=check_case(case_root,order_path,context_path,document_path,map_path)
    order=load('order',order_path);context=load('context',context_path);mapping=load('map',map_path)
    files={Path(path):c.sha256(path) for path in (order_path,context_path,document_path,map_path)}
    if any(result['hashes'][name]!=files[Path(path)] for name,path in [('order',order_path),('context',context_path),('document',document_path),('map',map_path)]):fail('INPUT_CHANGED')
    # Reserve all source paths before creating anything; no collisions with evidence.
    for source in context['sources']:
        path=Path(source['path'])
        if len(path.parts)<2 or path.parts[0]!='sources':fail('SOURCES_DIRECTORY_REQUIRED')
        file=w.managed_path(Path(case_root).resolve(),source['path'],relative_only=True)
        files[file]=source['sha256']
    snapshots={file:file.read_bytes() for file in files}
    if any(hashlib.sha256(snapshots[file]).hexdigest()!=expected for file,expected in files.items()):fail('INPUT_CHANGED')
    target=Path(workspace).expanduser()
    if target.exists() or target.is_symlink():fail('WORKSPACE_EXISTS')
    # The pipeline makes its own new directory; task and frozen inputs are temporary.
    import tempfile
    from official_doc_writer.files import safe_write
    with tempfile.TemporaryDirectory(prefix='gongwen-outcome-') as temp:
        temp=Path(temp)
        doc=temp/'document.json';doc.write_bytes(snapshots[Path(document_path)])
        task=temp/'task.json'
        c.new_json(task,{'schema_version':'1.0','task_id':order['case_id'],'task':'format','deliverable':'docx','style':False,'classification':'public' if order['data_policy']['classification']=='public' else 'internal'})
        w.run_pipeline(SimpleNamespace(input=doc,task=task,workspace=target,approval=None))
    target=target.resolve()
    for source in context['sources']:
        file=w.managed_path(Path(case_root).resolve(),source['path'],relative_only=True)
        dest=target/source['path'];dest.parent.mkdir(parents=True,exist_ok=True)
        safe_write(dest,snapshots[file])
    for dest,source in [('order.json',order_path),('context.json',context_path),('draft-map.json',map_path)]:
        safe_write(target/dest,snapshots[Path(source)])
    content_check=check_case(target,target/'order.json',target/'context.json',target/'source.json',target/'draft-map.json')
    c.new_json(target/'content-check.json',content_check)
    document=c.read_json(target/'source.json')
    for name, text in supporting_texts(document, context, mapping, content_check).items():
        safe_write(target/name, text.encode('utf-8'))
    pending=['事实与引文是否真正支持结论','目标Word/WPS逐页检查及文字完整性','客户约定范围验收；不等于签发审批']
    pending += [item['question'] for item in context['pending']]
    names=['order.json','context.json','source.json','draft-map.json','document.docx','document.report.json','audit.json','delivery-manifest.json','facts.md','pending.md','changes.md','candidate.md','content-check.json']+[s['path'] for s in context['sources']]
    manifest={'schema_version':'1.0','case_id':order['case_id'],'status':'candidate_pending_customer_acceptance',
        'files':[w._entry(target,target/name) for name in names],'pipeline_receipt':w._entry(target,target/'03-receipt.json'),
        'order_sha256':c.sha256(target/'order.json'),'context_sha256':c.sha256(target/'context.json'),
        'document_sha256':c.sha256(target/'document.docx'),'checks':content_check,
        'unverified':pending,'human_identity_verified':False,'final_issue_approval':False,'full_compliance_certified':False}
    c.new_json(target/'outcome-manifest.json',manifest)
    package_check(target)
    if any(c.sha256(file)!=expected for file,expected in files.items()):fail('EXTERNAL_INPUT_CHANGED')
    return {'ok':True,'status':manifest['status'],'workspace':str(target),'manifest_sha256':c.sha256(target/'outcome-manifest.json'),
            'automatic_acceptance':False,'final_issue_approval':False,'text_exposed_in_stdout':False}

def record_acceptance(workspace, review_path, output, acknowledge):
    if not acknowledge:fail('EXPLICIT_HUMAN_ACKNOWLEDGEMENT_REQUIRED')
    root=Path(workspace).resolve(); manifest=package_check(root)
    review, review_hash = stable_json(review_path); validate('human-review', review)
    order=load('order',root/'order.json')
    manifest_hash=c.sha256(root/'outcome-manifest.json')
    if review['manifest_sha256']!=manifest_hash:fail('REVIEW_VERSION_MISMATCH')
    if review['target_editor']!=order['target_editor']:fail('TARGET_EDITOR_MISMATCH')
    moment=datetime.fromisoformat(review['reviewed_at'].replace('Z','+00:00'))
    if moment.tzinfo is None or moment>datetime.now(timezone.utc):fail('REVIEW_TIME_INVALID')
    passed=review['decision']=='accept' and all(review['criteria'].values()) and review['unresolved_critical']==0
    if review['decision']=='accept' and not passed:fail('ACCEPTANCE_CRITERIA_NOT_MET')
    receipt={'schema_version':'1.0','kind':'customer-delivery-acceptance-declaration','case_id':manifest['case_id'],
             'manifest_sha256':manifest_hash,'review_sha256':review_hash,'review':review,
             'status':'customer_accepted_declared' if passed else 'changes_requested',
             'human_identity_verified':False,'final_issue_approval':False,'full_compliance_certified':False}
    # Reverify against late changes before creating the independent record.
    package_check(root)
    if c.sha256(root/'outcome-manifest.json')!=manifest_hash or c.sha256(review_path)!=review_hash:fail('INPUT_CHANGED')
    c.new_json(output,receipt)
    return {'ok':True,'status':receipt['status'],'receipt_sha256':c.sha256(output),'human_identity_verified':False,'final_issue_approval':False}

def apply_feedback(context_path,proposal_path,workspace,output,acknowledge,actor):
    if not acknowledge or not isinstance(actor,str) or not actor.strip() or len(actor)>120 or any(ord(ch)<32 for ch in actor):fail('EXPLICIT_RULE_CONFIRMATION_REQUIRED')
    context=load('context',context_path);proposal=load('feedback',proposal_path)
    package_check(workspace)
    original_context=load('context',Path(workspace)/'context.json')
    if context['profile_id']!=original_context['profile_id']:fail('FEEDBACK_PROFILE_MISMATCH')
    old_hash=c.sha256(context_path)
    if proposal['context_sha256']!=old_hash or proposal['manifest_sha256']!=c.sha256(Path(workspace)/'outcome-manifest.json'):fail('FEEDBACK_VERSION_MISMATCH')
    rule=proposal['rule'];period(rule['valid_from'],rule['valid_until'])
    changed=deepcopy(context)
    if proposal['operation']=='add':
        if rule['status']!='proposed' or any(r['id']==rule['id'] for r in context['rules']):fail('RULE_NOT_A_NEW_PROPOSAL')
        candidate=deepcopy(rule);candidate['status']='confirmed'
        for r in context['rules']:
            if r['status']=='confirmed' and r['kind']==candidate['kind'] and r['key']==candidate['key'] and r['value']!=candidate['value'] and set(r['material_types'])&set(candidate['material_types']) and max(r['valid_from'],candidate['valid_from'])<=min(r['valid_until'],candidate['valid_until']):fail('CONFLICTING_CONFIRMED_RULE')
        changed['rules'].append(candidate)
    else:
        matches=[r for r in changed['rules'] if r['id']==rule['id']]
        if len(matches)!=1 or matches[0]!=rule or rule['status']!='confirmed':fail('REVOCATION_TARGET_MISMATCH')
        matches[0]['status']='revoked'
    changed['version']+=1
    validate('context',changed)
    out=Path(output);receipt=out.with_suffix('.feedback-receipt.json')
    if out.exists() or receipt.exists():fail('OUTPUT_EXISTS')
    # Sources/facts are preserved; feedback cannot insert new factual claims.
    if changed['sources']!=context['sources'] or changed['facts']!=context['facts']:fail('FACT_MUTATION')
    if c.sha256(context_path)!=old_hash:fail('INPUT_CHANGED')
    c.new_json(out,changed)
    c.new_json(receipt,{'schema_version':'1.0','kind':'confirmed-rule-change','previous_context_sha256':old_hash,
        'new_context_sha256':c.sha256(out),'proposal_sha256':c.sha256(proposal_path),'manifest_sha256':proposal['manifest_sha256'],
        'actor_declaration':actor,'confirmed_at':datetime.now(timezone.utc).isoformat(),
        'human_identity_verified':False,'automatic_learning':False})
    return {'ok':True,'version':changed['version'],'operation':proposal['operation'],'receipt_sha256':c.sha256(receipt),'automatic_learning':False}

def measure(path):
    data=load('metrics',path);groups={};rows=[]
    for row in data['observations']:
        key=(row['task_key'],row['operator_id'])
        group=groups.setdefault(key,{})
        if row['arm'] in group:fail('DUPLICATE_EXPERIMENT_ARM')
        group[row['arm']]=row
        total=sum(row['minutes'].values())+row['setup_minutes']/row['setup_allocation_count']
        margin=row['revenue']-row['variable_cost']-row['supplier_minutes']/60*row['supplier_hourly_cost']
        rows.append({'task_key':row['task_key'],'operator_id':row['operator_id'],'arm':row['arm'],
                     'total_human_minutes':round(total,3),'supplier_minutes':row['supplier_minutes'],
                     'contribution_before_fixed_and_acquisition_cost':round(margin,2)})
    comparisons=[];incomplete=0
    for (task_key,operator),arms in groups.items():
        if set(arms)!=set('ABC'):incomplete+=1;continue
        if len({r['task_fingerprint'] for r in arms.values()})!=1:fail('EXPERIMENT_INPUT_MISMATCH')
        if arms['B']['model_id']!=arms['C']['model_id']:fail('MODEL_NOT_CONTROLLED')
        totals={a:sum(r['minutes'].values())+r['setup_minutes']/r['setup_allocation_count'] for a,r in arms.items()}
        if totals['A']<=0 or totals['B']<=0:fail('INVALID_TIME_BASELINE')
        quality_ok=arms['C']['quality_score']>=max(arms['A']['quality_score'],arms['B']['quality_score']) and arms['C']['critical_errors']==0 and arms['C']['accepted']
        comparisons.append({'task_key':task_key,'operator_id':operator,
            'net_minutes_saved_vs_A':round(totals['A']-totals['C'],3),
            'incremental_minutes_saved_vs_B':round(totals['B']-totals['C'],3),
            'saved_fraction_vs_A':round((totals['A']-totals['C'])/totals['A'],4),
            'quality_gate_met':quality_ok,'value_signal':quality_ok and totals['C']<totals['B'],
            'repeat_payment_observed':arms['C']['repeat_payment_observed']})
    return {'ok':True,'observations':rows,'paired_comparisons':comparisons,'incomplete_groups':incomplete,
            'real_customer_evidence_verified':False,'statistical_significance_claimed':False,
            'limitation':'用户申报数据；非随机对照试验；任务顺序、难度和评价偏差须另行记录；不承诺省时比例。'}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    for name in ('plan','check','deliver'):
        p=commands.add_parser(name);p.add_argument('--case-root',required=True);p.add_argument('--order',required=True);p.add_argument('--context',required=True)
        if name!='plan':p.add_argument('--document',required=True);p.add_argument('--map',required=True)
        if name=='deliver':p.add_argument('--workspace',required=True)
    p=commands.add_parser('verify');p.add_argument('workspace')
    p=commands.add_parser('accept');p.add_argument('workspace');p.add_argument('--review',required=True);p.add_argument('--acknowledge',action='store_true');p.add_argument('-o','--output',required=True)
    p=commands.add_parser('feedback');p.add_argument('--context',required=True);p.add_argument('--proposal',required=True);p.add_argument('--workspace',required=True);p.add_argument('--actor',required=True);p.add_argument('--acknowledge',action='store_true');p.add_argument('-o','--output',required=True)
    p=commands.add_parser('measure');p.add_argument('input')
    args=parser.parse_args(argv)
    try:
        if args.command in ('plan','check'):
            result=check_case(args.case_root,args.order,args.context,getattr(args,'document',None),getattr(args,'map',None))
            if args.command=='plan':result.update(executed=False,roles=['gongwen-intake','gongwen-genre','gongwen-draft','gongwen-review','gongwen-layout','gongwen-docx-audit','gongwen-release'],next_action='起草为宿主模型职责；输出候选稿及来源映射，不得标记客户验收通过')
        elif args.command=='deliver':result=deliver(args.case_root,args.order,args.context,args.document,args.map,args.workspace)
        elif args.command=='verify':
            result=package_check(args.workspace);result={'ok':True,'case_id':result['case_id'],'status':result['status'],'automatic_acceptance':False}
        elif args.command=='accept':result=record_acceptance(args.workspace,args.review,args.output,args.acknowledge)
        elif args.command=='feedback':result=apply_feedback(args.context,args.proposal,args.workspace,args.output,args.acknowledge,args.actor)
        else:result=measure(args.input)
        c.output_json(result);return 0
    except Exception as exc:
        c.output_json({'ok':False,'code':str(exc) if isinstance(exc,OutcomeError) else 'OPERATION_REJECTED',
            'message':'未完成。请检查版本、授权声明、来源、交付条件及依赖；不在错误输出中回显原文。'})
        return 2

if __name__=='__main__':raise SystemExit(main())
