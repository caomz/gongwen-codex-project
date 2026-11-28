"""Independent release-gate probes for the uploaded alpha.1, NOT a patched plugin.

All input documents/repositories are synthetic and temporary. These tests assert
intended safety/integrity invariants; failures on alpha.1 reproduce review findings.
Set GONGWEN_CLUSTER_ROOT to an extracted package root before running pytest.
"""
from __future__ import annotations
import contextlib
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import jsonschema
from lxml import etree
import pytest

ROOT = Path(os.environ.get('GONGWEN_CLUSTER_ROOT', '.')).expanduser().resolve()
if not (ROOT / 'scripts/cluster.py').is_file():
    raise RuntimeError('Set GONGWEN_CLUSTER_ROOT to the extracted dsh-gongwen-cluster root')
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'vendor/official-doc-writer'))
import cluster
from official_doc_writer import cli
from official_doc_writer.checks import check_docx

NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
W = '{' + NS['w'] + '}'

@pytest.fixture
def document():
    return cluster.read_json(ROOT / 'examples/document.json')

@pytest.mark.parametrize('field,value', [('user_confirmed', True), ('mode', 'formal')])
def test_format_guard_preserves_approval_and_workflow(document, field, value):
    document.setdefault('user_confirmed', False)
    document.setdefault('mode', 'draft')
    changed = deepcopy(document)
    changed[field] = value
    assert cluster.guard(document, changed, 'format')['ok'] is False, (
        'format-only comparison must not approve changes to confirmation or workflow state')

@pytest.mark.parametrize('before,after', [
    ('变动-10万元。', '变动10万元。'),
    ('预算10万元。', '预算10元。'),
    ('甲部门10人，乙部门20人。', '甲部门20人，乙部门10人。'),
])
def test_polish_guard_rejects_changed_quantities(before, after):
    source = {'title': '合成测试', 'body_blocks': [{'kind': 'paragraph', 'text': before}]}
    changed = deepcopy(source)
    changed['body_blocks'][0]['text'] = after
    assert cluster.guard(source, changed, 'polish')['ok'] is False, (
        'unchanged aggregate digit counts cannot establish unchanged quantities')

@pytest.fixture(scope='session')
def generated(tmp_path_factory):
    directory = tmp_path_factory.mktemp('synthetic-docx')
    target = directory / 'generated.docx'
    run = subprocess.run([sys.executable, str(ROOT / 'scripts/cluster.py'), 'generate',
                          str(ROOT / 'examples/document.json'), '-o', str(target)],
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
    return target

def test_report_input_hash_identifies_raw_input(generated):
    report = cluster.read_json(generated.with_suffix('.report.json'))
    assert report['input_sha256'] == cluster.sha256(ROOT / 'examples/document.json'), (
        'raw file SHA256 and normalized model SHA256 need separate named fields')

def rewrite_xml(original, output, transform):
    with zipfile.ZipFile(original) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    root = etree.fromstring(parts['word/document.xml'])
    transform(root)
    parts['word/document.xml'] = etree.tostring(root)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)

def test_audit_rejects_disconnected_page_footers(generated, tmp_path):
    def disconnect(root):
        nodes = root.xpath('//w:footerReference', namespaces=NS)
        assert nodes, 'fixture must originally have linked footers'
        for node in nodes:
            node.getparent().remove(node)
    target = tmp_path / 'orphan-footers.docx'
    rewrite_xml(generated, target, disconnect)
    checks = {item['code']: item for item in check_docx(target)['checks']}
    assert checks['PAGE_FIELDS']['passed'] is False, (
        'orphaned footer XML must not be counted as active page numbering')

def test_audit_rejects_wrong_effective_font_sizes(generated, tmp_path):
    def override(root):
        runs = root.xpath('//w:body//w:r[w:t]', namespaces=NS)
        assert runs
        for run in runs:
            properties = run.find(W + 'rPr')
            if properties is None:
                properties = etree.Element(W + 'rPr')
                run.insert(0, properties)
            size = properties.find(W + 'sz')
            if size is None:
                size = etree.SubElement(properties, W + 'sz')
            size.set(W + 'val', '80')  # 40 pt, synthetic negative example.
    target = tmp_path / 'wrong-sizes.docx'
    rewrite_xml(generated, target, override)
    assert check_docx(target)['structure_passed'] is False, (
        'correct unused style definitions are not proof of actual document formatting')

def test_doctor_fails_when_required_dependencies_are_missing():
    def missing(name):
        raise cli.PackageNotFoundError(name)
    with patch.object(cli, 'version', missing), \
         patch.object(cli, 'inspect_fonts', return_value={'all_available': True}), \
         contextlib.redirect_stdout(io.StringIO()):
        result = cli.doctor_main(['--strict'])
    assert result != 0, 'missing required packages must not give a successful health-check exit status'

def stage_result():
    return {'schema_version': '1.0', 'skill': 'gongwen-review', 'status': 'passed',
            'input_sha256': '0' * 64, 'findings': [], 'artifacts': [], 'unverified': []}

def test_stage_contract_rejects_unknown_roles():
    stage = stage_result()
    stage['skill'] = 'gongwen-does-not-exist'
    validator = jsonschema.Draft202012Validator(cluster.read_json(ROOT / 'schemas/stage-result.schema.json'))
    assert not validator.is_valid(stage), 'stage results must identify an actual registered role'

def test_stage_contract_rejects_passed_with_blocking_errors():
    stage = stage_result()
    stage['findings'] = [{'severity': 'error', 'code': 'BLOCKING', 'location': 'body',
                          'evidence': 'synthetic unresolved error', 'suggestion': 'stop',
                          'requires_confirmation': True}]
    validator = jsonschema.Draft202012Validator(cluster.read_json(ROOT / 'schemas/stage-result.schema.json'))
    assert not validator.is_valid(stage), 'unresolved blocking errors cannot be marked passed'

@pytest.mark.skipif(os.name != 'posix' or shutil.which('git') is None,
                    reason='local Git helper fixture uses POSIX sh and Git')
def test_reference_binding_does_not_run_repository_helper(tmp_path):
    repository = tmp_path / 'repo'
    repository.mkdir()
    def git(*arguments):
        run = subprocess.run(['git', '-C', str(repository), *arguments], check=True,
                             capture_output=True, text=True, timeout=15)
        return run.stdout.strip()
    git('init')
    git('config', 'user.name', 'Synthetic audit fixture')
    git('config', 'user.email', 'audit@example.invalid')
    (repository / 'SKILL.md').write_text('Synthetic reference, no upstream content.', encoding='utf8')
    (repository / 'LICENSE').write_text('Synthetic license fixture.', encoding='utf8')
    git('add', 'SKILL.md', 'LICENSE')
    git('-c', 'core.hooksPath=/dev/null', 'commit', '-m', 'fixture')
    commit = git('rev-parse', 'HEAD')
    marker = tmp_path / 'local-helper-was-run'
    helper = tmp_path / 'local-helper.sh'
    helper.write_text('#!/bin/sh\nprintf ran > "' + str(marker) + '"\nprintf "audit-token\\0"\n', encoding='utf8')
    helper.chmod(0o700)
    git('config', 'core.fsmonitor', str(helper))
    arguments = SimpleNamespace(source='liuxiangjian', role='gongwen-style', root=str(repository),
        entry='SKILL.md', license_file='LICENSE', commit=commit, license_reviewed=True,
        code_reviewed=True, base_lock=None, output=str(tmp_path / 'reference-lock.json'))
    cluster.bind_upstream(arguments)
    assert not marker.exists(), 'reference-only binding executed a repository-configured helper'

@pytest.mark.skipif(not hasattr(os, 'link'), reason='hard links not available')
def test_explicit_output_overwrite_still_preserves_original_input(tmp_path, document):
    source = tmp_path / 'source.json'
    source.write_text(json.dumps(document, ensure_ascii=False), encoding='utf8')
    target = tmp_path / 'output.docx'
    try:
        os.link(source, target)
    except OSError as exc:
        pytest.skip(f'filesystem does not permit hard-link fixture: {type(exc).__name__}')
    original = source.read_bytes()
    subprocess.run([sys.executable, str(ROOT / 'scripts/cluster.py'), 'generate', str(source),
                    '-o', str(target), '--overwrite'], capture_output=True, text=True, timeout=60)
    unchanged = source.read_bytes() == original
    assert unchanged, (
        'post-write input hashing is too late to preserve an input/output hard-link alias')

def test_review_docx_request_is_rejected_or_has_matching_delivery_plan():
    task = {'schema_version': '1.0', 'task_id': 'audit', 'task': 'review',
            'deliverable': 'docx', 'classification': 'public'}
    try:
        plan = cluster.make_plan(task)
    except ValueError:
        return
    assert plan['blockers'] or any(stage['skill'] == 'gongwen-layout' for stage in plan['stages']), (
        'accepted DOCX delivery request has no matching output stage and no blocker')
