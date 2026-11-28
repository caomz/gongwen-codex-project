"""Outcome product tests use synthetic sources only. Not commercial effectiveness evidence."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile
import pytest
from lxml import etree
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'vendor/official-doc-writer')]
import cluster as c
import outcome as o
import workflow as w
from content_binding import verify_generation
from official_doc_writer.cli import generate_files


def put(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf8');return path

@pytest.fixture
def case(tmp_path):
    root=tmp_path/'case';shutil.copytree(ROOT/'examples/outcome-demo',root)
    return root

def bind(root):
    m=c.read_json(root/'draft-map.json')
    for key,name in [('order','order'),('context','context'),('document','document')]:m[key+'_sha256']=c.sha256(root/(name+'.json'))
    put(root/'draft-map.json',m)

def check(root):return o.check_case(root,root/'order.json',root/'context.json',root/'document.json',root/'draft-map.json')

def delivery(root,out):return o.deliver(root,root/'order.json',root/'context.json',root/'document.json',root/'draft-map.json',out)

def edit(root,name,fn,rebind=True):
    p=root/(name+'.json');data=c.read_json(p);fn(data);put(p,data)
    if rebind:bind(root)


def test_synthetic_case_passes_and_does_not_assert_semantic_truth(case):
    result=check(case)
    assert result['ok'] and result['source_coverage']==1
    assert not result['semantic_truth_verified'] and not result['automatic_acceptance']

@pytest.mark.parametrize('fault', ['scope','route','environment','classification','period','duplicate-section','length','template-extra'])
def test_order_gates(case,fault):
    def f(d):
        if fault=='scope':d['scope_confirmed']=False
        elif fault=='route':d['data_policy']['model_route']='unknown'
        elif fault=='environment':d['data_policy']['environment_confirmed']=False
        elif fault=='classification':d['data_policy']['classification']='classified'
        elif fault=='period':d['period_start']='2027-01-01'
        elif fault=='duplicate-section':d['required_sections'].append(d['required_sections'][0])
        elif fault=='length':d['max_chars']=100
        else:d['unknown_private_field']='private'
    edit(case,'order',f)
    with pytest.raises(ValueError):check(case)

@pytest.mark.parametrize('fault',['hash','path','outside','unauthorized','wrong-quote','range','unknown-source','unconfirmed','old-period','duplicate-fact','pending','source-text'])
def test_fact_source_and_period_gates(case,fault):
    def f(d):
        if fault=='hash':d['sources'][0]['sha256']='0'*64
        elif fault=='path':d['sources'][0]['path']='sources/missing.txt'
        elif fault=='outside':d['sources'][0]['path']='../external.txt'
        elif fault=='unauthorized':d['sources'][0]['authorized']=False
        elif fault=='wrong-quote':d['facts'][0]['quote']='不存在的引文'
        elif fault=='range':d['facts'][0]['end']-=1
        elif fault=='unknown-source':d['facts'][0]['source_id']='missing'
        elif fault=='unconfirmed':d['facts'][0]['confirmed']=False
        elif fault=='old-period':d['facts'][0].update(period_start='2025-01-01',period_end='2025-01-02')
        elif fault=='duplicate-fact':d['facts'].append(d['facts'][0])
        elif fault=='pending':d['pending'].append({'id':'P1','severity':'blocking','question':'合成缺失'})
    edit(case,'context',f)
    if fault=='source-text':(case/'sources/weekly.txt').write_text('changed',encoding='utf8')
    with pytest.raises((ValueError,OSError)):check(case)

@pytest.mark.parametrize('fault',['expired','future','proposed','revoked','wrong-type','conflict','invalid-period'])
def test_rule_scope_and_confirmation(case,fault):
    def f(d):
        r=d['rules'][0]
        if fault=='expired':r['valid_until']='2026-11-01'
        elif fault=='future':r['valid_from']='2026-12-01'
        elif fault=='proposed':r['status']='proposed'
        elif fault=='revoked':r['status']='revoked'
        elif fault=='wrong-type':r['material_types']=['period_summary']
        elif fault=='invalid-period':r['valid_from']='2027-01-01'
        else:
            other=deepcopy(r);other.update(id='R2',value='相反规则');d['rules'].append(other)
    edit(case,'context',f)
    with pytest.raises(ValueError):check(case)

@pytest.mark.parametrize('fault',['map-version','source-free','missing-block','duplicate-index','wrong-section','wrong-fact','unknown-rule','heading','table','redhead','formal','pending-doc','fonts','attachment','fact-change'])
def test_draft_integrity_gates(case,fault):
    if fault in ('map-version','source-free','missing-block','duplicate-index','wrong-section','wrong-fact','unknown-rule','fact-change'):
        def f(d):
            if fault=='map-version':d['document_sha256']='0'*64
            elif fault=='source-free':d['blocks'][1]['fact_ids']=[]
            elif fault=='missing-block':d['blocks'].pop()
            elif fault=='duplicate-index':d['blocks'][1]['index']=0
            elif fault=='wrong-section':d['blocks'][1]['section_id']='missing'
            elif fault=='wrong-fact':d['blocks'][1]['fact_ids']=['missing']
            elif fault=='unknown-rule':d['blocks'][1]['rule_ids']=['missing']
            else:d['changes']=[{'location':'body','reason':'示例变更','fact_changed':True}]
        edit(case,'draft-map',f,rebind=False)
    else:
        def f(d):
            if fault=='heading':d['body_blocks'][0]['text']='另外的标题'
            elif fault=='table':d['body_blocks'][1]={'kind':'table','rows':[['示例','文本']]}
            elif fault=='redhead':d.update(layout_profile='general',header_mode='electronic',issuer_mark='合成标志')
            elif fault=='formal':d['mode']='formal'
            elif fault=='pending-doc':d['pending_items']=['待核']
            elif fault=='fonts':d['fonts']['body']='UnavailableSyntheticFont-8dd53'
            else:d['attachments']=[{'title':'合成附件','body_blocks':[{'kind':'paragraph','text':'附文'}]}]
        edit(case,'document',f)
    with pytest.raises(ValueError):check(case)

def test_noncritical_advisory_remains_in_candidate(case,tmp_path):
    edit(case,'context',lambda d:d['pending'].append({'id':'P1','severity':'advisory','question':'合成表述请核对'}))
    out=tmp_path/'run';delivery(case,out)
    assert '合成表述请核对' in (out/'pending.md').read_text()
    assert o.package_check(out)['status']=='candidate_pending_customer_acceptance'

@pytest.fixture(scope='module')
def packaged(tmp_path_factory):
    base=tmp_path_factory.mktemp('outcome-package')
    case=base/'case';shutil.copytree(ROOT/'examples/outcome-demo',case)
    out=base/'run';delivery(case,out)
    return out

def test_delivery_is_real_and_complete(packaged):
    from docx import Document
    manifest=o.package_check(packaged)
    assert manifest['status']=='candidate_pending_customer_acceptance'
    assert all((packaged/name).is_file() for name in ('document.docx','facts.md','pending.md','changes.md','candidate.md'))
    doc=Document(packaged/'document.docx')
    assert '本期共登记10项' in '\n'.join(p.text for p in doc.paragraphs)
    assert not manifest['final_issue_approval']

@pytest.mark.parametrize('name',['document.docx','source.json','context.json','order.json','draft-map.json','facts.md','pending.md','sources/weekly.txt','content-check.json','audit.json'])
def test_delivery_tampering_detected(packaged,tmp_path,name):
    out=tmp_path/'clone';shutil.copytree(packaged,out)
    with (out/name).open('ab') as f:f.write(b' ')
    with pytest.raises((ValueError,OSError)):o.package_check(out)

@pytest.mark.parametrize('fault',['extra-artifact','remove-pending','approve','source-hash','wrong-case'])
def test_manifest_cannot_smuggle_approval_or_file(packaged,tmp_path,fault):
    out=tmp_path/'clone';shutil.copytree(packaged,out);m=c.read_json(out/'outcome-manifest.json')
    if fault=='extra-artifact':
        (out/'extra.docx').write_bytes(b'unreviewed');m['files'].append(w._entry(out,out/'extra.docx'))
    elif fault=='remove-pending':m['unverified']=[]
    elif fault=='approve':m['final_issue_approval']=True
    elif fault=='source-hash':m['order_sha256']='0'*64
    else:m['case_id']='WRONG'
    put(out/'outcome-manifest.json',m)
    with pytest.raises(ValueError):o.package_check(out)

def review(out):
    return {'schema_version':'1.0','manifest_sha256':c.sha256(out/'outcome-manifest.json'),'reviewer_declaration':'Synthetic test only',
       'target_editor':c.read_json(out/'order.json')['target_editor'],'reviewed_at':datetime.now(timezone.utc).isoformat(),
       'criteria':{k:True for k in ('scope_complete','facts_supported','current_terms','text_complete','all_pages_checked','editable_in_target','pending_resolved')},
       'unresolved_critical':0,'decision':'accept','notes':'合成声明；不表示实际Word/WPS验收'}

@pytest.mark.parametrize('fault',['none','no-ack','wrong-hash','bad-editor','criterion','critical','future','request-changes'])
def test_human_acceptance_is_explicit_and_version_bound(packaged,tmp_path,fault):
    r=review(packaged)
    if fault=='wrong-hash':r['manifest_sha256']='0'*64
    elif fault=='bad-editor':r['target_editor']='Other'
    elif fault=='criterion':r['criteria']['text_complete']=False
    elif fault=='critical':r['unresolved_critical']=1
    elif fault=='future':r['reviewed_at']='2999-01-01T00:00:00Z'
    elif fault=='request-changes':r['decision']='request_changes';r['criteria']['text_complete']=False
    p=put(tmp_path/'review.json',r);out=tmp_path/'receipt.json'
    if fault in ('none','request-changes'):
        result=o.record_acceptance(packaged,p,out,True)
        assert result['status']==('customer_accepted_declared' if fault=='none' else 'changes_requested')
        assert not result['human_identity_verified'] and not result['final_issue_approval']
    else:
        with pytest.raises(ValueError):o.record_acceptance(packaged,p,out,fault!='no-ack')
        assert not out.exists()

def proposal(packaged,context_path):
    return {'schema_version':'1.0','context_sha256':c.sha256(context_path),'manifest_sha256':c.sha256(packaged/'outcome-manifest.json'),
      'operation':'add','rule':{'id':'R2','kind':'style','key':'paragraphs','value':'每段先说本段结论。','status':'proposed',
      'valid_from':'2026-11-01','valid_until':'2026-12-31','material_types':['brief'],'reason':'合成修改反馈'}}

@pytest.mark.parametrize('fault',['none','no-ack','wrong-context','wrong-delivery','confirmed-proposal','fact-kind','conflict','bad-date'])
def test_feedback_no_silent_learning(packaged,tmp_path,fault):
    ctx=tmp_path/'context.json';shutil.copyfile(packaged/'context.json',ctx);before=ctx.read_bytes()
    p=proposal(packaged,ctx)
    if fault=='wrong-context':p['context_sha256']='0'*64
    elif fault=='wrong-delivery':p['manifest_sha256']='0'*64
    elif fault=='confirmed-proposal':p['rule']['status']='confirmed'
    elif fault=='fact-kind':p['rule']['kind']='fact'
    elif fault=='conflict':p['rule']['key']='claims'
    elif fault=='bad-date':p['rule']['valid_from']='2027-01-01'
    proposal_path=put(tmp_path/'proposal.json',p);out=tmp_path/'context-v2.json'
    if fault=='none':
        result=o.apply_feedback(ctx,proposal_path,packaged,out,True,'Synthetic tester')
        assert result['version']==2 and not result['automatic_learning']
        updated=c.read_json(out);old=c.read_json(ctx)
        assert updated['facts']==old['facts'] and updated['sources']==old['sources']
        assert updated['rules'][-1]['status']=='confirmed'
    else:
        with pytest.raises(ValueError):o.apply_feedback(ctx,proposal_path,packaged,out,fault!='no-ack','Synthetic tester')
        assert not out.exists()
    assert ctx.read_bytes()==before

def test_confirmed_feedback_can_be_revoked(packaged,tmp_path):
    ctx=packaged/'context.json';p=proposal(packaged,ctx);p['operation']='revoke';p['rule']=c.read_json(ctx)['rules'][0]
    path=put(tmp_path/'revoke.json',p);out=tmp_path/'context-v2.json'
    o.apply_feedback(ctx,path,packaged,out,True,'Synthetic tester')
    assert c.read_json(out)['rules'][0]['status']=='revoked'
    assert c.read_json(ctx)['rules'][0]['status']=='confirmed'

@pytest.mark.parametrize('fault',['none','missing-B','different-model','different-task','negative-time','duplicate','quality-worse','critical-error'])
def test_measure_compares_same_model_and_all_labor(case,tmp_path,fault):
    data=c.read_json(case/'synthetic-metrics.json')
    if fault=='missing-B':data['observations'].pop(1)
    elif fault=='different-model':data['observations'][2]['model_id']='Other'
    elif fault=='different-task':data['observations'][2]['task_fingerprint']='0'*64
    elif fault=='negative-time':data['observations'][2]['minutes']['verify']=-1
    elif fault=='duplicate':data['observations'].append(data['observations'][0])
    elif fault=='quality-worse':data['observations'][2]['quality_score']=2
    elif fault=='critical-error':data['observations'][2]['critical_errors']=1
    p=put(tmp_path/'metrics.json',data)
    if fault in ('different-model','different-task','negative-time','duplicate'):
        with pytest.raises(ValueError):o.measure(p)
    else:
        result=o.measure(p)
        assert not result['real_customer_evidence_verified'] and not result['statistical_significance_claimed']
        if fault=='missing-B':assert result['incomplete_groups']==1 and not result['paired_comparisons']
        else:
            comparison=result['paired_comparisons'][0]
            assert comparison['net_minutes_saved_vs_A']==48
            assert comparison['incremental_minutes_saved_vs_B']==33
            assert comparison['quality_gate_met'] is (fault=='none')
            assert result['observations'][2]['contribution_before_fixed_and_acquisition_cost']==27

def test_cli_errors_do_not_echo_unknown_text(case,tmp_path):
    marker='SYNTHETIC_PRIVATE_MARKER'
    edit(case,'order',lambda d:d.update({marker:'secret'}))
    run=subprocess.run([sys.executable,str(ROOT/'scripts/outcome.py'),'plan','--case-root',str(case),'--order',str(case/'order.json'),'--context',str(case/'context.json')],capture_output=True,text=True)
    assert run.returncode==2 and marker not in run.stdout+run.stderr
    assert json.loads(run.stdout)['code']=='SCHEMA_ORDER'

def test_generation_report_forgery_alone_cannot_replace_text(case,tmp_path):
    source=case/'document.json';original=c.read_json(source)
    other=deepcopy(original);other['body_blocks'][1]['text']='替换掉原来的事实。'
    alt=put(tmp_path/'alternate.json',other);target=tmp_path/'different.docx'
    generate_files(alt,target)
    report=c.read_json(target.with_suffix('.report.json'))
    from content_binding import normalized_source
    import hashlib
    report['input_file_sha256']=c.sha256(source)
    report['normalized_document_sha256']=hashlib.sha256(json.dumps(normalized_source(source),ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    with pytest.raises(ValueError):verify_generation(source,target,report)

@pytest.mark.parametrize('name',['candidate.md','facts.md','pending.md','changes.md'])
def test_companion_content_is_not_proven_by_rehashed_manifest(packaged,tmp_path,name):
    out=tmp_path/'clone';shutil.copytree(packaged,out)
    (out/name).write_text('篡改后的不匹配内容。',encoding='utf8')
    manifest=c.read_json(out/'outcome-manifest.json')
    for e in manifest['files']:
        if e['path']==name:e['sha256']=c.sha256(out/name)
    put(out/'outcome-manifest.json',manifest)
    with pytest.raises(o.OutcomeError,match='COMPANION_CONTENT_MISMATCH'):o.package_check(out)

def test_unsupported_template_is_explicitly_refused(case):
    edit(case,'order',lambda d:d.update(template_id='unimplemented-brand-template'))
    with pytest.raises(o.OutcomeError,match='TEMPLATE_NOT_IMPLEMENTED'):check(case)

def test_critical_unconfirmed_fact_cannot_be_omitted(case):
    def change(d):
        extra=deepcopy(d['facts'][0]);extra.update(id='F4',confirmed=False);d['facts'].append(extra)
    edit(case,'context',change)
    with pytest.raises(o.OutcomeError,match='UNCONFIRMED_CRITICAL_FACT'):check(case)

def test_paragraph_mapping_must_follow_current_heading(case):
    d=c.read_json(case/'draft-map.json');d['blocks'][1]['section_id']='next';put(case/'draft-map.json',d)
    with pytest.raises(o.OutcomeError,match='PARAGRAPH_SECTION_MISMATCH'):check(case)

def test_feedback_cannot_cross_profiles(packaged,tmp_path):
    data=c.read_json(packaged/'context.json');data['profile_id']='other-customer'
    context=put(tmp_path/'context.json',data);p=put(tmp_path/'proposal.json',proposal(packaged,context))
    with pytest.raises(o.OutcomeError,match='FEEDBACK_PROFILE_MISMATCH'):
        o.apply_feedback(context,p,packaged,tmp_path/'new.json',True,'Synthetic tester')

@pytest.mark.parametrize('name',['material_notice.json','general_notice.json','upward_request.json','legacy_notice.json'])
def test_independent_projection_covers_legacy_profiles(tmp_path,name):
    source=ROOT/'vendor/official-doc-writer/examples'/name;target=tmp_path/'output.docx'
    result,code=generate_files(source,target)
    assert code==0 and result['ok']
    assert verify_generation(source,target,c.read_json(target.with_suffix('.report.json')))
