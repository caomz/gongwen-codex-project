"""Local stage acceptance and deterministic layout->audit->delivery evidence.

Receipts bind file versions, not human identities. A local user who controls all
files can rewrite evidence; the host must enforce authorization/access control.
No networking, no publishing and no model-driven task is executed here.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import cluster as c


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _digest_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def create_confirmation(args) -> dict:
    task = c.read_json(args.task)
    c.validate_task(task)
    if task['task'] not in ('draft', 'polish', 'format'):
        raise ValueError('确认记录只适用于内容排版任务')
    if not args.acknowledge:
        raise ValueError('必须显式声明已核对该版本；不能从user_confirmed字段推断')
    if not isinstance(args.actor, str) or not args.actor.strip() or len(args.actor) > 120 or any(ord(ch) < 32 for ch in args.actor):
        raise ValueError('actor须为明确的调用者声明')
    if not isinstance(c.read_json(args.input), dict): raise ValueError('确认对象须为JSON文稿')
    receipt = {
        'schema_version': '1.0', 'kind': 'local-content-confirmation',
        'task_id': task['task_id'], 'task_file_sha256': c.sha256(args.task),
        'input_file_sha256': c.sha256(args.input),
        'purpose': 'content-for-layout', 'acknowledged': True,
        'actor_declaration': args.actor.strip(), 'confirmed_at': _utc(),
        'human_identity_verified': False,
    }
    c.new_json(args.output, receipt)
    return {'ok': True, 'confirmation': str(Path(args.output).resolve()),
            'sha256': c.sha256(args.output), 'input_file_sha256': receipt['input_file_sha256'],
            'human_identity_verified': False, 'final_issue_approval': False}


def check_confirmation(receipt_path, input_path, task_path) -> dict:
    receipt, task = c.read_json(receipt_path), c.read_json(task_path)
    c.validate_task(task)
    expected = {'schema_version', 'kind', 'task_id', 'task_file_sha256', 'input_file_sha256',
                'purpose', 'acknowledged', 'actor_declaration', 'confirmed_at', 'human_identity_verified'}
    if not isinstance(receipt, dict) or set(receipt) != expected:
        raise ValueError('无效确认记录')
    if (receipt['schema_version'] != '1.0' or receipt['kind'] != 'local-content-confirmation'
            or receipt['purpose'] != 'content-for-layout' or receipt['acknowledged'] is not True
            or receipt['human_identity_verified'] is not False
            or task['task'] not in ('draft', 'polish', 'format')
            or receipt['task_id'] != task['task_id']
            or receipt['task_file_sha256'] != c.sha256(task_path)
            or receipt['input_file_sha256'] != c.sha256(input_path)):
        raise ValueError('确认记录与当前任务或文稿版本不匹配')
    actor = receipt['actor_declaration']
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 120 or any(ord(ch) < 32 for ch in actor):
        raise ValueError('确认记录缺少合法调用者声明')
    moment = datetime.fromisoformat(receipt['confirmed_at'])
    if moment.tzinfo is None: raise ValueError('确认时间缺少时区')
    return receipt


def managed_path(workspace: Path, value: str | Path, *, existing=True, relative_only=False) -> Path:
    """Workspace-contained regular paths; reject symlinks in every component."""
    workspace = workspace.resolve(strict=True)
    p = Path(value)
    if not str(value) or ('\\' in str(value) and (relative_only or os.name != 'nt')) or '..' in p.parts or (relative_only and p.is_absolute()):
        raise ValueError('工作区资源路径非法')
    candidate = p if p.is_absolute() else workspace / p
    try: relative = candidate.relative_to(workspace)
    except ValueError: raise ValueError('工作区资源越界') from None
    cursor = workspace
    for part in relative.parts:
        cursor /= part
        if cursor.is_symlink(): raise ValueError('工作区资源不可经过符号链接')
    resolved = candidate.resolve(strict=existing)
    if not resolved.is_relative_to(workspace): raise ValueError('工作区资源越界')
    if existing and (not resolved.is_file() or resolved.stat().st_size > 100_000_000):
        raise ValueError('工作区资源不是允许大小的普通文件')
    return resolved


def _entry(workspace, path):
    file = managed_path(workspace, path)
    return {'path': file.relative_to(workspace).as_posix(), 'sha256': c.sha256(file)}


def _verify_entry(workspace, entry):
    if not isinstance(entry, dict) or set(entry) != {'path', 'sha256'}:
        raise ValueError('无效文件证据')
    file = managed_path(workspace, entry['path'], relative_only=True)
    if not re.fullmatch(r'[a-f0-9]{64}', str(entry['sha256'])) or c.sha256(file) != entry['sha256']:
        raise ValueError('产物哈希不匹配')
    return file


def _validate_stage(result, task, input_path, workspace, previous):
    from jsonschema import Draft202012Validator
    schema = c.read_json(c.ROOT / 'schemas/stage-result.schema.json')
    if not Draft202012Validator(schema).is_valid(result):
        raise ValueError('阶段结果不符合1.1契约；拒绝未知角色、自相矛盾状态或缺失证据')
    plan = c.make_plan(task)
    if plan['blockers']: raise ValueError('计划存在阻断条件')
    step = result['step']
    if result['task_id'] != task['task_id'] or step > len(plan['stages']):
        raise ValueError('阶段任务或步骤不匹配')
    if result['skill'] != plan['stages'][step - 1]['skill']:
        raise ValueError('阶段角色与计划不匹配')
    if result['status'] not in ('passed', 'findings', 'manual_review_required'):
        raise ValueError('未完成或被阻断的阶段不可接收')
    if any(f['severity'] == 'error' for f in result['findings']):
        raise ValueError('未解决的阻断问题不可接收')
    if result['input_file_sha256'] != c.sha256(input_path):
        raise ValueError('阶段输入版本不匹配')
    if step == 1:
        if previous is not None or result['previous_receipt_sha256'] is not None:
            raise ValueError('首阶段不能伪造前序')
    else:
        if previous is None: raise ValueError('缺少前序阶段接收证据')
        previous_receipt, previous_file = previous
        if previous_receipt['task_id'] != task['task_id'] or previous_receipt['step'] != step - 1:
            raise ValueError('阶段链跳步或串任务')
        if result['previous_receipt_sha256'] != c.sha256(previous_file):
            raise ValueError('前序接收证据版本不匹配')
        # A stage can keep reading the same accepted input, or consume an artifact.
        available = [previous_receipt['input_file'], *previous_receipt['artifacts']]
        if _entry(workspace, input_path) not in available:
            raise ValueError('输入不是前序已接收的版本')
    artifacts = []
    for item in result['artifacts']:
        _verify_entry(workspace, item)
        artifacts.append(item)
    if len({i['path'] for i in artifacts}) != len(artifacts): raise ValueError('产物路径重复')
    if result['skill'] == 'gongwen-layout':
        from content_binding import verify_generation
        documents = [item for item in artifacts if item['path'].lower().endswith('.docx')]
        reports = [item for item in artifacts if item['path'].lower().endswith('.json')]
        if len(documents) != 1 or len(reports) != 1 or len(artifacts) != 2:
            raise ValueError('排版阶段须提供唯一DOCX及生成报告')
        document_path = managed_path(workspace, documents[0]['path'], relative_only=True)
        report_path = managed_path(workspace, reports[0]['path'], relative_only=True)
        verify_generation(input_path, document_path, c.read_json(report_path))
    if result['skill'] == 'gongwen-docx-audit':
        sys.path.insert(0, str(c.VENDOR))
        from official_doc_writer.checks import check_docx
        actual = check_docx(input_path)
        if not actual['structure_passed']: raise ValueError('独立结构复核未通过')
        reports = [managed_path(workspace, a['path'], relative_only=True) for a in artifacts if a['path'].endswith('.json')]
        if len(artifacts) != 2 or _entry(workspace, input_path) not in artifacts or len(reports) != 1 or not any(c.read_json(file) == actual for file in reports):
            raise ValueError('诊断阶段缺少与当前文件匹配的独立检查报告')
    if result['skill'] == 'gongwen-release':
        if result['status'] != 'manual_review_required' or previous is None:
            raise ValueError('交付必须有实际审计前序且保留人工待核状态')
        audit_receipt = previous[0]
        if audit_receipt['skill'] != 'gongwen-docx-audit': raise ValueError('交付前须完成独立诊断')
        audited = audit_receipt['input_file']
        if _entry(workspace, input_path) != audited: raise ValueError('交付不是已审计的精确文件')
        newly_added = [entry for entry in artifacts if entry not in audit_receipt['artifacts']]
        if len(artifacts) != 3 or len(newly_added) != 1 or not newly_added[0]['path'].endswith('.json'):
            raise ValueError('交付只允许已审计文件、审计报告和一份清单')
        if any(entry not in artifacts for entry in audit_receipt['artifacts']):
            raise ValueError('交付遗漏已审计产物')
        manifest = c.read_json(managed_path(workspace, newly_added[0]['path'], relative_only=True))
        required = {'schema_version','task_id','status','input_file_sha256','normalized_document_sha256',
                    'output_sha256','files','unverified','final_issue_approval','dsh_host_tested','full_compliance_certified'}
        if not isinstance(manifest, dict) or set(manifest) != required:
            raise ValueError('交付清单结构非法')
        if (manifest['schema_version'] != '1.0' or manifest['task_id'] != task['task_id']
                or manifest['status'] != 'technical_checks_completed_manual_review_required'
                or any(manifest[key] is not False for key in ('final_issue_approval','full_compliance_certified','dsh_host_tested'))
                or manifest['output_sha256'] != audited['sha256']):
            raise ValueError('交付清单状态或版本冲突')
        prior_file = _verify_entry(workspace, audit_receipt['previous_receipt'])
        layout_receipt = c.read_json(prior_file)
        if layout_receipt['skill'] != 'gongwen-layout': raise ValueError('缺排版证据')
        expected_files = list(layout_receipt['artifacts'])
        expected_files += [e for e in audit_receipt['artifacts'] if e not in expected_files]
        if not isinstance(manifest['files'], list) or sorted(manifest['files'], key=lambda e: e['path']) != sorted(expected_files, key=lambda e:e['path']):
            raise ValueError('交付文件名单与前序不一致')
        for entry in manifest['files']: _verify_entry(workspace, entry)
        gen = c.read_json(managed_path(workspace, next(e['path'] for e in layout_receipt['artifacts'] if e['path'].endswith('.json')), relative_only=True))
        if manifest['input_file_sha256'] != layout_receipt['input_file']['sha256'] or manifest['normalized_document_sha256'] != gen['normalized_document_sha256']:
            raise ValueError('交付清单原稿版本不一致')
        previous_result = c.read_json(_verify_entry(workspace, audit_receipt['stage_result_file']))
        must_keep = set(gen['manual_checks']) | set(previous_result['unverified'])
        if not isinstance(manifest['unverified'], list) or not must_keep.issubset(set(manifest['unverified'])) or not must_keep.issubset(set(result['unverified'])):
            raise ValueError('不得删除前序人工待核事项')
    return artifacts


def verify_receipt(path, workspace: Path, task_path, seen=None):
    """Revalidate the complete bounded chain, not an editable accepted:true flag."""
    seen = set() if seen is None else seen
    file = managed_path(workspace, path)
    if file in seen or len(seen) >= 30: raise ValueError('阶段证据链循环或超限')
    seen.add(file)
    record = c.read_json(file)
    keys = {'schema_version', 'kind', 'task_id', 'step', 'skill', 'stage_status', 'accepted',
            'accepted_at', 'task_file', 'input_file', 'stage_result_file', 'artifacts',
            'previous_receipt', 'final_issue_approval', 'human_identity_verified'}
    if (not isinstance(record, dict) or set(record) != keys or record.get('schema_version') != '1.1'
            or record.get('kind') != 'local-stage-receipt' or record.get('accepted') is not True
            or record.get('final_issue_approval') is not False or record.get('human_identity_verified') is not False):
        raise ValueError('阶段接收证据非法')
    recorded_task = _verify_entry(workspace, record['task_file'])
    if recorded_task != managed_path(workspace, task_path): raise ValueError('任务文件不匹配')
    task = c.read_json(recorded_task)
    result_file = _verify_entry(workspace, record['stage_result_file'])
    result = c.read_json(result_file)
    input_path = _verify_entry(workspace, record['input_file'])
    previous = None
    if record['previous_receipt'] is not None:
        prev_file = _verify_entry(workspace, record['previous_receipt'])
        previous = (verify_receipt(prev_file, workspace, task_path, seen), prev_file)
    artifacts = _validate_stage(result, task, input_path, workspace, previous)
    if (record['task_id'] != result['task_id'] or record['step'] != result['step']
            or record['skill'] != result['skill'] or record['stage_status'] != result['status']
            or record['artifacts'] != artifacts):
        raise ValueError('接收证据与原阶段结果不一致')
    return record


def accept_stage(args) -> dict:
    workspace = Path(args.workspace).expanduser().resolve(strict=True)
    if not workspace.is_dir(): raise ValueError('工作区不存在')
    task_path = managed_path(workspace, args.task)
    input_path = managed_path(workspace, args.input)
    result_path = managed_path(workspace, args.result)
    output = managed_path(workspace, args.output, existing=False)
    watched = {file: c.sha256(file) for file in (task_path, input_path, result_path)}
    task, result = c.read_json(task_path), c.read_json(result_path)
    previous = None
    if args.previous:
        previous_path = managed_path(workspace, args.previous)
        previous = (verify_receipt(previous_path, workspace, task_path), previous_path)
    # Hash source files before and after verification to reject concurrent edits.
    if previous is not None: watched[previous[1]] = c.sha256(previous[1])
    artifacts = _validate_stage(result, task, input_path, workspace, previous)
    if any(c.sha256(path) != digest for path, digest in watched.items()):
        raise ValueError('阶段验证期间文件发生变化')
    record = {
        'schema_version': '1.1', 'kind': 'local-stage-receipt', 'task_id': task['task_id'],
        'step': result['step'], 'skill': result['skill'], 'stage_status': result['status'],
        'accepted': True, 'accepted_at': _utc(), 'task_file': _entry(workspace, task_path),
        'input_file': _entry(workspace, input_path), 'stage_result_file': _entry(workspace, result_path),
        'artifacts': artifacts, 'previous_receipt': _entry(workspace, previous[1]) if previous else None,
        'final_issue_approval': False, 'human_identity_verified': False,
    }
    c.new_json(output, record)
    return {'ok': True, 'stage_accepted': True, 'receipt': str(output), 'sha256': c.sha256(output),
            'status': result['status'], 'final_issue_approval': False}


def run_pipeline(args) -> dict:
    """Only the local format task: snapshot -> generate -> audit -> pending manifest."""
    sys.path.insert(0, str(c.VENDOR))
    from official_doc_writer.cli import generate_files
    from official_doc_writer.checks import check_docx
    from official_doc_writer.files import safe_write
    task_start_hash, source_start_hash = c.sha256(args.task), c.sha256(args.input)
    task = c.read_json(args.task)
    plan = c.make_plan(task)
    if task['task'] != 'format' or plan['blockers']:
        raise ValueError('本地pipeline只执行无阻断的format任务；不执行模型起草或修订')
    document = c.read_json(args.input)
    if not isinstance(document, dict): raise ValueError('输入须为文稿对象')
    approval = getattr(args, 'approval', None)
    if document.get('mode') == 'formal' and not approval:
        raise ValueError('正式排版必须提供独立版本确认记录')
    if approval: check_confirmation(approval, args.input, args.task)
    source = Path(args.input).expanduser().resolve(strict=True)
    source_bytes, task_bytes = source.read_bytes(), Path(args.task).read_bytes()
    if _digest_bytes(source_bytes) != source_start_hash or _digest_bytes(task_bytes) != task_start_hash:
        raise ValueError('快照建立期间输入变化')
    workspace = Path(args.workspace).expanduser()
    if workspace.exists() or workspace.is_symlink(): raise FileExistsError('请使用不存在的新工作区')
    if not workspace.parent.is_dir(): raise FileNotFoundError('工作区父目录不存在')
    workspace.mkdir(mode=0o700)
    workspace = workspace.resolve()
    safe_write(workspace/'source.json', source_bytes)
    safe_write(workspace/'task.json', task_bytes)
    if approval:
        safe_write(workspace/'confirmation.json', Path(approval).read_bytes())
        check_confirmation(workspace/'confirmation.json', workspace/'source.json', workspace/'task.json')
    result, code = generate_files(workspace/'source.json', workspace/'document.docx', confirm=bool(approval),
                                  expected_input_sha256=source_start_hash, expected_task=(workspace/'task.json', task_start_hash))
    if code: raise ValueError('生成结构检查未通过；工作区保留诊断资料，无成功接收证据')
    generation = c.read_json(workspace/'document.report.json')
    audit = check_docx(workspace/'document.docx')
    c.new_json(workspace/'audit.json', audit)
    if not audit['structure_passed']: raise ValueError('独立审计未通过')
    unresolved = list(dict.fromkeys(generation['manual_checks'] + audit['not_checked']))
    # Always pending: neither model nor this runner can impersonate final human acceptance.
    findings = [{'severity':'warning', 'code':item['code'], 'location':item.get('field','input'),
                 'evidence':'生成器已记录此问题；详见document.report.json', 'suggestion':'人工核对后再决定发文',
                 'requires_confirmation':True} for item in generation['issues'] if item['severity']=='warning']
    previous = None
    roles = [stage['skill'] for stage in plan['stages']]
    for step, role in enumerate(roles, 1):
        input_file = workspace/('source.json' if step == 1 else 'document.docx')
        if step == 1:
            artifacts = ['document.docx', 'document.report.json']
        elif step == 2:
            artifacts = ['document.docx', 'audit.json']
        else:
            manifest = {'schema_version':'1.0', 'task_id':task['task_id'],
                        'status':'technical_checks_completed_manual_review_required',
                        'input_file_sha256':_digest_bytes(source_bytes),
                        'normalized_document_sha256':generation['normalized_document_sha256'],
                        'output_sha256':c.sha256(workspace/'document.docx'),
                        'files':[_entry(workspace,workspace/name) for name in ('document.docx','document.report.json','audit.json')],
                        'unverified':unresolved, 'final_issue_approval':False,
                        'dsh_host_tested':False, 'full_compliance_certified':False}
            c.new_json(workspace/'delivery-manifest.json', manifest)
            artifacts = ['document.docx','audit.json','delivery-manifest.json']
        stage = {'schema_version':'1.1', 'task_id':task['task_id'], 'step':step, 'skill':role,
                 'status':'manual_review_required', 'input_file_sha256':c.sha256(input_file),
                 'previous_receipt_sha256':c.sha256(previous) if previous else None,
                 'findings':findings if step == 1 else [],
                 'artifacts':[_entry(workspace, workspace/file) for file in artifacts],
                 'unverified':unresolved}
        stage_path=workspace/f'{step:02d}-stage.json'
        receipt_path=workspace/f'{step:02d}-receipt.json'
        c.new_json(stage_path, stage)
        accept_stage(SimpleNamespace(workspace=str(workspace),task=str(workspace/'task.json'),
                     input=str(input_file), result=str(stage_path), previous=str(previous) if previous else None,
                     output=str(receipt_path)))
        previous=receipt_path
    verify_receipt(previous, workspace, workspace/'task.json')
    if source.read_bytes()!=source_bytes or Path(args.task).read_bytes()!=task_bytes:
        raise ValueError('原输入在流程中被外部修改，不能声明版本一致')
    return {'ok':True, 'status':'technical_checks_completed_manual_review_required',
            'workspace':str(workspace), 'output':str(workspace/'document.docx'),
            'manifest':str(workspace/'delivery-manifest.json'), 'stages_accepted':len(roles),
            'final_receipt':str(previous), 'final_issue_approval':False,
            'full_compliance_certified':False}
