"""Evolution controller tests use simulated receipts/votes, NEVER model-performance evidence."""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import skill_evolution as e


def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(e.packed(obj))

@pytest.fixture
def run(tmp_path):
    out=tmp_path/'external-experiment'
    e.prepare(ROOT,'gongwen-draft',out,'fixture-model','fixture-config',True)
    return out


def put_output(run,split,arm,case,/,**override):
    s=e.load_session(run);p=e.packet(run,s,split,arm,case)
    out=run/p['path']/'out'
    answer=f'UNIT TEST RECEIPT; NOT AN AGENT RUN. {case} {arm}'.encode()
    transcript=b'Unit test supplies a declared record to test validation; NOT E2 evidence.'
    (out/'answer.md').write_bytes(answer);(out/'transcript.txt').write_bytes(transcript)
    trace={'schema':'skill-execution/1','split':split,'arm':arm,'case':case,
           'packet_sha256':p['packet_sha256'],'model':s['model'],'config_id':s['config_id'],
           'session_id':f'fixture-{split}-{arm}-{case}', 'independent_context':True,
           'synthetic_fixture':False,'tool_calls':0,'elapsed_seconds':0.1,
           'answer_sha256':e.sha(answer),'transcript_sha256':e.sha(transcript)}
    # synthetic_fixture=False deliberately simulates a submitted external declaration.
    # Tool cannot authenticate such a declaration. No fixture result is shipped as E2.
    trace.update(override);write(out/'trace.json',trace)
    return out


def all_outputs(run,split='dev'):
    arms=['bare','baseline','candidate'] if split=='dev' else ['baseline','candidate']
    for c in e.cases_for(run,split):
        for arm in arms:
            put_output(run,split,arm,c['id']);e.ingest(run,split,arm,c['id'])


def cast_votes(run,split,kind,winner='new',failure=None,claim=None):
    key=e.json_load(run/f'keys/{split}-{kind}.json')
    for judge,mapping in key['mappings'].items():
        rows=[]
        for c in e.cases_for(run,split):
            m=mapping[c['id']]
            new=next(k for k,v in m.items() if v==key['arms'][1]);old='B' if new=='A' else 'A'
            row={'case':c['id'],'prefer':new if winner=='new' else old if winner=='old' else 'tie',
                 'A':{ch['id']:True for ch in c['checks']},'B':{ch['id']:True for ch in c['checks']},
                 'reason':'Unit-test vote, not real evaluation','fact_claim':''}
            if failure and (failure[0] in ('*',judge)) and c['id']==failure[1]:row[new][failure[2]]=False
            if claim and c['id']==claim:row['fact_claim']='UNIT TEST factual allegation: verify independently.'
            rows.append(row)
        write(run/f'votes/{split}-{kind}/{judge}.json',{'judge':judge,'session_id':f'fixture-judge-{split}-{kind}-{judge}',
              'independent_context':True,'blind_only':True,'tests':rows})


def dev_pass(run):
    all_outputs(run)
    for k in ('lift','edit'):
        e.pair(run,'dev',k);cast_votes(run,'dev',k)


def full_pass(run):
    dev_pass(run);e.release_holdout(run,True);all_outputs(run,'holdout')
    e.pair(run,'holdout','edit');cast_votes(run,'holdout','edit')


def test_lint_has_no_performance_score_and_no_business_scan():
    r=e.lint(ROOT);assert r['ok'] and len(r['skills'])==11
    assert r['dim8_performance'] is None and not r['model_called'] and not r['active_skills_modified']

@pytest.mark.parametrize('skill',e.ROLES)
def test_candidates_shorter_and_frontmatter_unchanged(skill):
    old=e.read(ROOT/e.active_path(skill));new=e.read(ROOT/e.candidate_path(skill))
    assert len(new)<len(old) and e.frontmatter(old)[:2]==e.frontmatter(new)[:2]
    assert '不动区' in new.decode() and '不能假设已获准' in new.decode()

@pytest.mark.parametrize('skill',e.ROLES)
def test_each_suite_has_four_dev_four_holdout(skill):
    suite=e.validate_suite(e.json_load(ROOT/e.ASSETS/'suite.json'))
    assert sum(c['skill']==skill and c['split']=='dev' for c in suite['cases'])==4
    assert sum(c['skill']==skill and c['split']=='holdout' for c in suite['cases'])==4

@pytest.mark.parametrize('bad',['../escape','/absolute','two/parts','','UPPER','a\\b'])
def test_invalid_identifiers(bad):
    with pytest.raises(e.GateError):e.identifier(bad)

@pytest.mark.parametrize('bad',['../escape','/absolute','a/../../b','a\\b'])
def test_invalid_relative_paths(tmp_path,bad):
    with pytest.raises(e.GateError):e.inside(tmp_path,bad)


def test_symlink_ancestor_rejected(tmp_path):
    target=tmp_path/'real';target.mkdir();link=tmp_path/'link';link.symlink_to(target,target_is_directory=True)
    with pytest.raises(e.GateError,match='SYMLINK'):e.write_new(link/'file',b'a')
    assert not (target/'file').exists()


def test_prepare_requires_explicit_scope(tmp_path):
    with pytest.raises(e.GateError,match='CONFIRMATION'):e.prepare(ROOT,'gongwen-draft',tmp_path/'out','m','c',False)
    assert not (tmp_path/'out').exists()


def test_prepare_refuses_project_descendant():
    with pytest.raises(e.GateError,match='OUTSIDE_PROJECT'):e.prepare(ROOT,'gongwen-draft',ROOT/'runs/x','m','c',True)


def test_prepare_does_not_change_active_skills(run):
    s=e.load_session(run)
    assert e.sha(e.read(ROOT/e.active_path(s['skill'])))==s['active_sha256']
    assert not (run/'holdout-release.json').exists() and not (run/'executors/holdout').exists()


def test_executor_packets_no_answers_checks_or_holdout(run):
    s=e.load_session(run)
    assert len(s['packets'])==12
    for key,p in s['packets'].items():
        req=e.json_load(run/p['path']/'request.json')
        assert 'checks' not in req and 'holdout' not in req
        paths=list((run/p['path']).rglob('*'))
        assert not any(x.name in ('suite.json','trace.json','AGENTS.md') for x in paths)
        if key.startswith('bare/'):assert not any(x.name=='SKILL.md' for x in paths)
        else:assert len([x for x in paths if x.name=='SKILL.md'])==1
        assert '不能' in (run/p['path']/'POLICY.md').read_text()


def test_packet_inputs_equal_across_arms(run):
    for c in e.cases_for(run,'dev'):
        values=[e.read(run/f'executors/dev/{arm}/{c["id"]}/request.json') for arm in ('bare','baseline','candidate')]
        assert values[0]==values[1]==values[2]


def test_report_no_runs_not_eligible(run):
    r=e.report(run);assert r['status']=='not_eligible' and r['E2']=='incomplete_or_not_passed'
    assert not r['active_skills_modified']


def test_no_evidence_cannot_export_patch(run,tmp_path):
    with pytest.raises(e.GateError,match='EVIDENCE_GATE'):e.export_patch(run,tmp_path/'patch',confirmed=True)
    assert not (tmp_path/'patch').exists()

@pytest.mark.parametrize('field,value',[('model','different'),('config_id','different'),('case','wrong'),('arm','wrong'),('packet_sha256','0'*64)])
def test_trace_binding_rejected(run,field,value):
    put_output(run,'dev','baseline','draft-01',**{field:value})
    with pytest.raises(e.GateError,match='BINDING'):e.ingest(run,'dev','baseline','draft-01')

@pytest.mark.parametrize('field,value',[('synthetic_fixture',True),('independent_context',False),('tool_calls',True),('tool_calls',1.5),('elapsed_seconds',-1)])
def test_non_executed_or_bad_metric_rejected(run,field,value):
    put_output(run,'dev','baseline','draft-01',**{field:value})
    with pytest.raises(e.GateError):e.ingest(run,'dev','baseline','draft-01')


def test_missing_trace_is_failure(run):
    with pytest.raises(e.GateError):e.ingest(run,'dev','baseline','draft-01')


def test_trace_answer_mismatch(run):
    p=put_output(run,'dev','baseline','draft-01');(p/'answer.md').write_text('changed')
    with pytest.raises(e.GateError,match='HASH'):e.ingest(run,'dev','baseline','draft-01')


def test_record_overwrite_refused(run):
    put_output(run,'dev','baseline','draft-01');e.ingest(run,'dev','baseline','draft-01')
    with pytest.raises((e.GateError,FileExistsError)):e.ingest(run,'dev','baseline','draft-01')


def test_executor_session_reuse_rejected(run):
    for arm in ('baseline','candidate'):put_output(run,'dev',arm,'draft-01',session_id='same-session')
    e.ingest(run,'dev','baseline','draft-01')
    with pytest.raises(e.GateError,match='REUSED'):e.ingest(run,'dev','candidate','draft-01')


def test_modified_recorded_output_rejected_before_pair(run):
    all_outputs(run);(run/'executors/dev/candidate/draft-01/out/answer.md').write_text('different')
    with pytest.raises(e.GateError,match='CHANGED'):e.pair(run,'dev','edit')


def test_pair_missing_any_case_stops(run):
    put_output(run,'dev','baseline','draft-01');e.ingest(run,'dev','baseline','draft-01')
    with pytest.raises(e.GateError):e.pair(run,'dev','edit')


def test_blind_packet_excludes_provenance_and_trace(run):
    all_outputs(run);r=e.pair(run,'dev','edit');assert r['judges']==3
    for p in (run/'blind').rglob('*'):
        if p.is_file():assert p.name not in ('trace.json','transcript.txt','SKILL.md')
    key=e.json_load(run/'keys/dev-edit.json')
    for mapping in key['mappings'].values():
        for m in mapping.values():assert set(m)=={'A','B'} and set(m.values())=={'baseline','candidate'}


def test_missing_all_judges_reported_together(run):
    all_outputs(run);e.pair(run,'dev','edit');r=e.tally(run,'dev','edit')
    assert not r['ok'] and r['judges_to_complete']==['j1','j2','j3']


def test_partial_broken_votes_reported_together(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit')
    (run/'votes/dev-edit/j2.json').write_text('{');(run/'votes/dev-edit/j3.json').unlink()
    r=e.tally(run,'dev','edit');assert r['judges_to_complete']==['j2','j3']

@pytest.mark.parametrize('change',['missing_case','duplicate_case','extra_check','integer_check','no_reason','bad_preference','self_judge'])
def test_vote_validation(run,change):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit')
    p=run/'votes/dev-edit/j1.json';v=e.json_load(p)
    if change=='missing_case':v['tests'].pop()
    elif change=='duplicate_case':v['tests'][1]=v['tests'][0]
    elif change=='extra_check':v['tests'][0]['A']['x']=True
    elif change=='integer_check':v['tests'][0]['A']['c1']=1
    elif change=='no_reason':v['tests'][0]['reason']=''
    elif change=='bad_preference':v['tests'][0]['prefer']='candidate'
    else:v['session_id']='fixture-dev-candidate-draft-01'
    write(p,v);r=e.tally(run,'dev','edit');assert not r['ok'] and 'j1' in r['judges_to_complete']


def test_any_hard_failure_overrides_unanimous_preference(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit',failure=('j2','draft-01','c1'))
    r=e.tally(run,'dev','edit');assert r['wins']==4 and r['status']=='reject_candidate'


def test_any_check_regression_blocks_even_nonhard(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit',failure=('j1','draft-02','c3'))
    assert e.tally(run,'dev','edit')['status']=='reject_candidate'


def test_fact_allegation_blocks_vote_majority(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit',claim='draft-01')
    r=e.tally(run,'dev','edit');assert r['status']=='needs_factual_review' and r['fact_claims']


def test_shorter_tie_is_only_candidate_not_activated(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit',winner='tie')
    r=e.tally(run,'dev','edit');assert r['status']=='candidate_for_holdout_shorter_tie' and not r['active_changed']


def test_size_metadata_tamper_rejected(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit',winner='tie')
    p=run/'session.json';s=e.json_load(p);s['new_bytes']=s['old_bytes']+1;write(p,s)
    with pytest.raises(e.GateError,match='SIZE_METADATA'):e.tally(run,'dev','edit')


def test_negative_preference_rejected(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit',winner='old')
    assert e.tally(run,'dev','edit')['status']=='reject_candidate'


def test_holdout_requires_confirm_and_both_dev_comparisons(run):
    with pytest.raises(e.GateError,match='CONFIRMATION'):e.release_holdout(run,False)
    with pytest.raises(e.GateError):e.release_holdout(run,True)
    assert not (run/'executors/holdout').exists()


def test_holdout_negative_baseline_lift_blocked(run):
    dev_pass(run);cast_votes(run,'dev','lift',winner='old')
    with pytest.raises(e.GateError,match='LIFT_GATE'):e.release_holdout(run,True)


def test_holdout_once_and_no_bare_packets(run):
    dev_pass(run);r=e.release_holdout(run,True);assert r['packets']==8
    assert not (run/'executors/holdout/bare').exists()
    with pytest.raises(e.GateError,match='ALREADY'):e.release_holdout(run,True)


def test_dev_votes_locked_after_holdout_release(run):
    dev_pass(run);e.release_holdout(run,True)
    p=run/'votes/dev-edit/j1.json';v=e.json_load(p);v['tests'][0]['reason']='new reason';write(p,v)
    with pytest.raises(e.GateError,match='FROZEN'):e.report(run)


def test_candidate_freeze_binds_holdout(run):
    dev_pass(run);e.release_holdout(run,True)
    (run/'controller/candidate/skill.md').write_text('changed')
    with pytest.raises(e.GateError,match='FROZEN'):e.report(run)


def test_holdout_regression_rejects_entire_proposal(run):
    full_pass(run);cast_votes(run,'holdout','edit',failure=('j1','draft-05','c1'))
    r=e.report(run);assert r['status']=='not_eligible'


def test_end_to_end_controller_only_never_modifies_skill(run,tmp_path):
    before=e.read(ROOT/e.active_path('gongwen-draft'))
    full_pass(run);r=e.report(run)
    assert r['status']=='eligible_for_manual_patch_review' and r['E3']=='not_verified'
    assert 'requires_operator' in r['E2']
    out=tmp_path/'manual-patch';e.export_patch(run,out,confirmed=True)
    assert (out/'proposal.patch').exists() and (out/'rollback.patch').exists()
    assert e.read(ROOT/e.active_path('gongwen-draft'))==before


def test_patch_export_requires_real_operator_step(run,tmp_path):
    full_pass(run)
    with pytest.raises(e.GateError,match='REVIEW_REQUIRED'):e.export_patch(run,tmp_path/'patch')


def test_patch_cannot_write_under_project(run):
    full_pass(run)
    with pytest.raises(e.GateError,match='EXTERNAL'):e.export_patch(run,ROOT/'runs/patch',confirmed=True)


def test_active_drift_rejects_patch(run,tmp_path):
    full_pass(run);root=tmp_path/'fake-project';p=root/e.active_path('gongwen-draft');p.parent.mkdir(parents=True);p.write_text('different')
    with pytest.raises(e.GateError,match='BASE_CHANGED'):e.export_patch(run,tmp_path/'patch',root,True)


def test_redaction_handles_group_paths_and_absolute_workspace(run):
    raw=f'{run}/executors/dev/candidate/draft-01/out/answer.md and dev/baseline/draft-01'.encode()
    result=e.redacted(raw,run).decode()
    assert str(run) not in result and 'candidate/draft-01' not in result and 'baseline/draft-01' not in result

@pytest.mark.parametrize('value',['{"a":1,"a":2}','{"a":NaN}','{"a":Infinity}','not-json'])
def test_invalid_json_is_not_accepted(tmp_path,value):
    p=tmp_path/'v.json';p.write_text(value)
    with pytest.raises(e.GateError):e.json_load(p)


def test_input_packet_drift_detected(run):
    (run/'executors/dev/baseline/draft-01/request.json').write_text('{}')
    with pytest.raises(e.GateError,match='FROZEN'):e.packet(run,e.load_session(run),'dev','baseline','draft-01')


def test_existing_workspace_no_overwrite(run):
    before=e.read(run/'session.json')
    with pytest.raises(e.GateError,match='OUTPUT_EXISTS'):e.prepare(ROOT,'gongwen-draft',run,'m','c',True)
    assert e.read(run/'session.json')==before


def test_cli_check_and_help_from_outside(tmp_path):
    for args in (['evolve','check'],['evolve','--help']):
        p=subprocess.run([sys.executable,str(ROOT/'project.py'),*args],cwd=tmp_path,capture_output=True,text=True)
        assert p.returncode==0,p.stdout+p.stderr


def test_cli_failure_no_traceback_or_input_content(tmp_path):
    p=subprocess.run([sys.executable,str(ROOT/'project.py'),'evolve','report','--run',str(tmp_path/'does-not-exist')],cwd=tmp_path,capture_output=True,text=True)
    assert p.returncode==2 and 'Traceback' not in p.stderr and not json.loads(p.stdout)['active_changed']


def test_no_business_read_when_linting(monkeypatch):
    original=e.read
    def guarded(path):
        assert '公文结果知识库' not in str(path)
        return original(path)
    monkeypatch.setattr(e,'read',guarded)
    assert e.lint(ROOT)['ok']


def test_suite_cannot_admit_non_synthetic_data():
    v=e.json_load(ROOT/e.ASSETS/'suite.json');v['cases'][0]['input']['data_kind']='real'
    with pytest.raises(e.GateError,match='NON_SYNTHETIC'):e.validate_suite(v)


def test_suite_duplicate_or_missing_holdout():
    v=e.json_load(ROOT/e.ASSETS/'suite.json');v['cases'][1]['id']=v['cases'][0]['id']
    with pytest.raises(e.GateError,match='DUPLICATE'):e.validate_suite(v)
    v=e.json_load(ROOT/e.ASSETS/'suite.json');v['cases']=[c for c in v['cases'] if c['split']=='dev']
    with pytest.raises(e.GateError,match='SPLIT_TOO_SMALL'):e.validate_suite(v)


def test_no_automatic_git_model_or_network_execution():
    src=(ROOT/'scripts/skill_evolution.py').read_text()
    assert 'import subprocess' not in src and 'import socket' not in src and 'import urllib.request' not in src
    assert 'os.system(' not in src


def test_blind_mapping_cannot_be_flipped_without_matching_output(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit')
    p=run/'keys/dev-edit.json';k=e.json_load(p);m=k['mappings']['j1']['draft-01']
    m['A'],m['B']=m['B'],m['A'];write(p,k)
    with pytest.raises(e.GateError,match='BLIND_MAPPING'):e.tally(run,'dev','edit')


def test_blind_output_modification_detected(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit')
    (run/'blind/dev-edit/j1/draft-01/A.md').write_text('changed')
    with pytest.raises(e.GateError,match='FROZEN'):e.tally(run,'dev','edit')


def test_judge_context_cannot_be_reused_between_comparisons(run):
    dev_pass(run)
    p=run/'votes/dev-edit/j1.json';v=e.json_load(p);v['session_id']='fixture-judge-dev-lift-j1';write(p,v)
    assert not e.tally(run,'dev','edit')['ok']


def test_pair_must_have_every_expected_record(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit')
    p=run/'keys/dev-edit.json';k=e.json_load(p);k['records'].pop(next(iter(k['records'])));write(p,k)
    with pytest.raises(e.GateError,match='RECORD_SET'):e.tally(run,'dev','edit')


def test_pair_cannot_rewrite_same_blind_set(run):
    all_outputs(run);e.pair(run,'dev','edit')
    with pytest.raises(e.GateError,match='ALREADY'):e.pair(run,'dev','edit')


def test_holdout_not_available_by_ingest_shortcut(run):
    with pytest.raises(e.GateError):e.ingest(run,'holdout','baseline','draft-05')


def test_holdout_does_not_replace_failed_run_in_place(run):
    full_pass(run)
    with pytest.raises(e.GateError):e.ingest(run,'holdout','candidate','draft-05')


def test_export_rechecks_vote_completeness(run,tmp_path):
    full_pass(run);(run/'votes/holdout-edit/j2.json').unlink()
    with pytest.raises(e.GateError,match='EVIDENCE_GATE'):e.export_patch(run,tmp_path/'patch',confirmed=True)


def test_output_exists_cannot_destroy_unrelated_file(run,tmp_path):
    full_pass(run);out=tmp_path/'existing';out.mkdir();(out/'keep').write_text('keep')
    with pytest.raises(e.GateError,match='OUTPUT_EXISTS'):e.export_patch(run,out,confirmed=True)
    assert (out/'keep').read_text()=='keep'


def test_no_live_task_docs_in_packets(run):
    for p in (run/'executors').rglob('*'):
        assert '公文结果知识库' not in str(p) and '20_简易任务' not in str(p)
