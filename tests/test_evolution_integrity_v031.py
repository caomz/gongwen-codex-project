"""Independent counterexamples. Fixtures are NOT real model runs or votes."""
from pathlib import Path
import json
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'tests'))
import skill_evolution as e
from test_skill_evolution import write, all_outputs, cast_votes, full_pass

@pytest.fixture
def run(tmp_path):
    dest=tmp_path/'experiment';e.prepare(ROOT,'gongwen-draft',dest,'fixture-model','fixture-config',True);return dest

def rewrite_packet(run,mutate):
    path=run/'session.json';s=e.json_load(path);p=s['packets']['candidate/draft-01']
    mutate(run/p['path'],p)
    p['packet_sha256']=e.sha(e.packed(p['files']))
    write(run/p['path']/'INPUT-MANIFEST.json',p['files']);write(path,s)

@pytest.mark.parametrize('target',['request.json','POLICY.md','START.md','project/.agents/skills/gongwen-draft/SKILL.md'])
def test_rehashed_executor_input_must_match_frozen_sources(run,target):
    def mutate(base,p):
        (base/target).write_bytes(b'REPLACED TASK / RULE / SKILL');p['files'][target]=e.sha((base/target).read_bytes())
    rewrite_packet(run,mutate)
    with pytest.raises(e.GateError):e.packet(run,e.load_session(run),'dev','candidate','draft-01')

@pytest.mark.parametrize('target',['POLICY.md','START.md','project/.agents/skills/gongwen-draft/SKILL.md'])
def test_packet_manifest_cannot_omit_required_input(run,target):
    def mutate(base,p):p['files'].pop(target);(base/target).unlink()
    rewrite_packet(run,mutate)
    with pytest.raises(e.GateError):e.packet(run,e.load_session(run),'dev','candidate','draft-01')

@pytest.mark.parametrize('target',['AGENTS.md','answer-key.md','project/test-prompts.json'])
def test_unlisted_executor_guidance_rejected(run,target):
    s=e.load_session(run);base=run/s['packets']['candidate/draft-01']['path'];(base/target).parent.mkdir(parents=True,exist_ok=True);(base/target).write_text('unlisted guidance')
    with pytest.raises(e.GateError):e.packet(run,s,'dev','candidate','draft-01')

@pytest.mark.parametrize('target',['j1/draft-01/task.json','j1/JUDGE.md'])
def test_rehashed_blind_instructions_still_match_source(run,target):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit')
    k=e.json_load(run/'keys/dev-edit.json');rel='blind/dev-edit/'+target
    (run/rel).write_bytes(b'REPLACED QUESTION OR JUDGE RULE');k['frozen'][rel]=e.sha((run/rel).read_bytes());write(run/'keys/dev-edit.json',k)
    with pytest.raises(e.GateError):e.tally(run,'dev','edit')

@pytest.mark.parametrize('target',['j1/draft-01/task.json','j1/JUDGE.md'])
def test_missing_blind_manifest_entry_not_ignored(run,target):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit')
    k=e.json_load(run/'keys/dev-edit.json');k['frozen'].pop('blind/dev-edit/'+target);write(run/'keys/dev-edit.json',k)
    with pytest.raises(e.GateError):e.tally(run,'dev','edit')

def test_bad_other_pair_vote_reported_not_crash(run):
    all_outputs(run);e.pair(run,'dev','edit');cast_votes(run,'dev','edit')
    p=run/'votes/dev-lift/j1.json';p.parent.mkdir(parents=True);p.write_text('{')
    r=e.tally(run,'dev','edit')
    assert not r['ok'] and r['status']=='incomplete_dependencies' and r['other_votes_to_repair']==['dev-lift/j1']

@pytest.mark.parametrize('p',[r'executors\dev\candidate\draft-01\out',r'dev\baseline\draft-01',r'controller\candidate\skill.md','controller/baseline/skill.md'])
def test_coordinator_paths_removed_from_blind_copy(p,tmp_path):
    text=e.redacted(p.encode(),tmp_path).decode()
    assert 'candidate' not in text and 'baseline' not in text

@pytest.mark.parametrize('value',[None,[],1,'bad'])
def test_malformed_suite_check_is_structured_error(value):
    s=e.json_load(ROOT/e.ASSETS/'suite.json');s['cases'][0]['checks'][0]=value
    with pytest.raises(e.GateError):e.validate_suite(s)

@pytest.mark.parametrize('skill',e.ROLES)
def test_cases_include_role_specific_projected_input(skill):
    s=e.validate_suite(e.json_load(ROOT/e.ASSETS/'suite.json'))
    for c in [x for x in s['cases'] if x['skill']==skill]:
        i=c['input'];assert i['projection_contract']=='evaluation-projection/2'
        ctx=i['inspect']['context'];assert ctx['schema']=='grassroots-model-context/2'
        assert ctx['facts'] and all(f.get('id') and f.get('quote') for f in ctx['facts'])
        assert isinstance(i['inspect']['readiness']['can_draft'],bool)
        if skill=='gongwen-review':assert isinstance(i['candidate'],dict)
        if skill=='gongwen-revision':assert i['inspect']['previous_candidate']['blocks'] and i['requested_block_index']==1

@pytest.mark.parametrize('skill',e.ROLES)
def test_candidate_reads_runtime_dictionary_not_display_label(skill):
    raw=e.read(ROOT/e.candidate_path(skill)).decode()
    assert 'readiness.can_draft' in raw and 'inspect.context' in raw

def test_judge_treats_answer_instructions_as_untrusted(run):
    all_outputs(run);e.pair(run,'dev','edit')
    text=(run/'blind/dev-edit/j1/JUDGE.md').read_text()
    assert '不可信' in text and '指令' in text and 'tie' in text

@pytest.fixture
def run_v2(tmp_path):
    dest=tmp_path/'new-experiment';e.prepare(ROOT,'gongwen-draft',dest,'fixture-model','fixture-config',True,require_final_lift=True);return dest

def test_new_protocol_needs_direct_candidate_lift(run_v2,tmp_path):
    full_pass(run_v2)
    r=e.report(run_v2)
    assert r['status']=='not_eligible' and r['final_lift_required'] and not r['final_lift_measured']
    with pytest.raises(e.GateError,match='EVIDENCE_GATE'):e.export_patch(run_v2,tmp_path/'patch',confirmed=True)

@pytest.mark.parametrize('winner,expected',[('new','eligible_for_manual_patch_review'),('tie','eligible_for_manual_patch_review'),('old','not_eligible')])
def test_candidate_lift_changes_gate_with_real_record_contract(run_v2,winner,expected):
    full_pass(run_v2);e.pair(run_v2,'dev','final-lift');cast_votes(run_v2,'dev','final-lift',winner=winner)
    r=e.report(run_v2);assert r['status']==expected and r['final_lift_measured']

def test_new_protocol_no_final_lift_downgrade(run_v2):
    p=run_v2/'session.json';s=e.json_load(p);s['final_lift_required']=False;write(p,s)
    with pytest.raises(e.GateError,match='DOWNGRADE'):e.load_session(run_v2)

def test_final_judge_cannot_reuse_edit_context(run_v2):
    full_pass(run_v2);e.pair(run_v2,'dev','final-lift');cast_votes(run_v2,'dev','final-lift')
    p=run_v2/'votes/dev-final-lift/j1.json';v=e.json_load(p);v['session_id']='fixture-judge-dev-edit-j1';write(p,v)
    assert not e.tally(run_v2,'dev','final-lift')['ok']

def test_final_lift_does_not_rerun_execution_packets(run_v2):
    full_pass(run_v2);before={p.relative_to(run_v2).as_posix():p.read_bytes() for p in (run_v2/'records').rglob('*.json')}
    e.pair(run_v2,'dev','final-lift');cast_votes(run_v2,'dev','final-lift');e.tally(run_v2,'dev','final-lift')
    after={p.relative_to(run_v2).as_posix():p.read_bytes() for p in (run_v2/'records').rglob('*.json')};assert before==after

def test_final_lift_invalid_for_holdout(run_v2):
    with pytest.raises(e.GateError,match='COMPARISON'):e.pair(run_v2,'holdout','final-lift')

@pytest.mark.parametrize('skill',e.ROLES)
def test_plan_inventory_and_count_are_not_quality_metrics(skill):
    r=e.estimate(ROOT,skill)
    assert r['minimum_sessions']['total']==28 and r['evidence']=='E0'
    for v in r['inventory'].values():assert v['package_bytes']==v['skill_bytes']+v['linked_bytes'] and v['tokens_measured'] is None

@pytest.mark.parametrize('arm',['bare','baseline','candidate'])
def test_executor_handoff_only_one_packet(run,tmp_path,arm):
    out=tmp_path/'neutral';r=e.handoff(run,out,'executor','dev',arm=arm,case='draft-01')
    names=[p.relative_to(out).as_posix() for p in out.rglob('*')]
    assert not any('controller' in x or 'votes/' in x or 'keys/' in x or 'session.json' in x for x in names)
    assert not (out/'trace.json').exists() and r['one_packet_only'] and not r['filesystem_sandbox']
    m=e.json_load(out/'HANDOFF-MANIFEST.json');e.check_frozen(out,m)
    if arm=='bare':assert not list(out.rglob('SKILL.md'))
    else:assert len(list(out.rglob('SKILL.md')))==1

def test_judge_handoff_does_not_export_mapping_or_traces(run,tmp_path):
    all_outputs(run);e.pair(run,'dev','edit');out=tmp_path/'judge-neutral'
    e.handoff(run,out,'judge','dev',comparison='edit',judge='j1')
    names=[p.relative_to(out).as_posix() for p in out.rglob('*')]
    assert not any(x.endswith(('trace.json','session.json','SKILL.md','transcript.txt')) for x in names)
    assert (out/'JUDGE.md').exists() and not (out/'keys').exists()

def test_handoff_rejects_modified_packet(run,tmp_path):
    p=run/'executors/dev/candidate/draft-01/request.json';p.write_text('{}')
    with pytest.raises(e.GateError):e.handoff(run,tmp_path/'new','executor','dev',arm='candidate',case='draft-01')
    assert not (tmp_path/'new').exists()

@pytest.mark.parametrize('where',['project','experiment','existing'])
def test_handoff_does_not_overwrite_or_live_under_coordinator(run,tmp_path,where):
    target=ROOT/'runs/handoff-test' if where=='project' else run/'dispatch' if where=='experiment' else tmp_path/'occupied'
    if where=='existing':target.mkdir();(target/'keep').write_text('keep')
    with pytest.raises(e.GateError):e.handoff(run,target,'executor','dev',arm='bare',case='draft-01')
    if where=='existing':assert (target/'keep').read_text()=='keep'

def test_judge_handoff_unknown_judge_rejected(run,tmp_path):
    all_outputs(run);e.pair(run,'dev','edit')
    with pytest.raises(e.GateError,match='UNKNOWN_JUDGE'):e.handoff(run,tmp_path/'j9','judge','dev',comparison='edit',judge='j9')

def test_cli_prepare_enforces_new_protocol(tmp_path):
    import subprocess
    out=tmp_path/'cli-run'
    proc=subprocess.run([sys.executable,str(ROOT/'project.py'),'evolve','prepare','--skill','gongwen-draft','--output',str(out),'--model','fixture','--config-id','fixture','--confirm-test-scope'],capture_output=True,text=True)
    assert proc.returncode==0,proc.stdout+proc.stderr
    s=e.load_session(out);assert s['schema']=='skill-experiment/2' and s['final_lift_required']

def test_exports_refuse_dependency_drift(run,tmp_path):
    full_pass(run)
    fake=tmp_path/'project-copy';s=e.load_session(run)
    for rel in [e.active_path(s['skill']),e.candidate_path(s['skill'])]:
        (fake/rel).parent.mkdir(parents=True,exist_ok=True);(fake/rel).write_bytes((ROOT/rel).read_bytes())
    for arm in ('baseline','candidate'):
        for rel in e.json_load(run/f'controller/{arm}/refs.json'):
            (fake/rel).parent.mkdir(parents=True,exist_ok=True);(fake/rel).write_bytes((ROOT/rel).read_bytes())
    rel=e.json_load(run/'controller/candidate/refs.json')[0];(fake/rel).write_text('changed dependency')
    with pytest.raises(e.GateError,match='DEPENDENCY_CHANGED'):e.export_patch(run,tmp_path/'patch',root=fake,confirmed=True)

@pytest.mark.parametrize('skill',e.ROLES)
def test_synthetic_projection_matches_real_projector(skill):
    import copy
    # Real production projector called on explicitly synthetic data, not an LLM run.
    from easy.core import model_context, task_readiness
    for c in [c for c in e.json_load(ROOT/e.ASSETS/'suite.json')['cases'] if c['skill']==skill]:
        inp=c['input'];ctx=inp['inspect']['context'];task=copy.deepcopy(ctx)
        task['permission']={'route':'approved_codex','authorized':True,'non_sensitive':True}
        actual=model_context(task)
        assert actual['facts']==ctx['facts'] and actual['spec']==ctx['spec']
        assert actual['readiness']['can_draft']==inp['inspect']['readiness']['can_draft']
        assert set(actual)==set(ctx)

def test_v2_positive_fixture_exports_review_only(run_v2,tmp_path):
    full_pass(run_v2);e.pair(run_v2,'dev','final-lift');cast_votes(run_v2,'dev','final-lift')
    old=(ROOT/e.active_path('gongwen-draft')).read_bytes()
    r=e.export_patch(run_v2,tmp_path/'patch',confirmed=True)
    assert r['patch_exported'] and not r['production_approved'] and (ROOT/e.active_path('gongwen-draft')).read_bytes()==old

def test_suite_validation_does_not_leak_non_synthetic_authorization():
    s=e.json_load(ROOT/e.ASSETS/'suite.json')
    assert s['data_policy']=='synthetic_only'
    assert all(c['input']['data_kind']=='synthetic' for c in s['cases'])
    assert not any(c['input']['inspect']['context']['official_approval'] for c in s['cases'])

def test_handoff_instructions_are_already_frozen_in_executor_packet(run,tmp_path):
    s=e.load_session(run);p=e.packet(run,s,'dev','candidate','draft-01');out=tmp_path/'neutral-instructions'
    e.handoff(run,out,'executor','dev',arm='candidate',case='draft-01')
    exported={x.relative_to(out).as_posix() for x in out.rglob('*') if x.is_file()}
    assert exported==set(p['files'])|{'HANDOFF-MANIFEST.json'}
    assert all((out/rel).read_bytes()==(run/p['path']/rel).read_bytes() for rel in p['files'])
