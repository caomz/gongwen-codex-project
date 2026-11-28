#!/usr/bin/env python3
"""Local cluster utilities. Planning is not autonomous execution; no networking."""
from __future__ import annotations
import argparse
from datetime import datetime
import hashlib
import json
import os
import unicodedata
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / 'vendor' / 'official-doc-writer'
TASKS = ('draft', 'polish', 'review', 'format', 'diagnose', 'revise', 'deliver')
CLASSIFICATIONS = ('public', 'internal', 'sensitive', 'classified')
EXCLUDED_FORMAT_KEYS = {'fonts', 'layout', 'layout_profile', 'header_mode'}
EDITABLE_POLISH_KEYS = {'title', 'body_blocks', 'attachments'}
LIMIT = 2_000_000
DELIVERABLES = {
    'draft': ('text', 'docx'), 'polish': ('text', 'docx'),
    'review': ('text', 'report'), 'format': ('docx',),
    'diagnose': ('text', 'report'), 'revise': ('docx',),
    'deliver': ('report',),
}


def read_json(path: str | Path) -> Any:
    file = Path(path)
    if not file.is_file() or file.stat().st_size > LIMIT:
        raise ValueError('JSON不存在或超过2MB限制')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('JSON存在重复键')
            result[key] = value
        return result
    def reject(_):
        raise ValueError('不允许NaN/Infinity')
    return json.loads(file.read_text(encoding='utf-8-sig'), object_pairs_hook=unique, parse_constant=reject)


def sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def output_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def new_json(path: str | Path, value: Any) -> None:
    target = Path(path).expanduser()
    if target.is_symlink() or target.exists():
        raise FileExistsError('输出已存在，使用新文件名')
    sys.path.insert(0, str(VENDOR))
    from official_doc_writer.files import safe_write
    safe_write(target, (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8'))


def validate_task(task: Any) -> None:
    if not isinstance(task, dict):
        raise ValueError('任务须为JSON对象')
    allowed = {'schema_version', 'task_id', 'task', 'deliverable', 'style', 'classification'}
    if set(task) - allowed:
        raise ValueError('任务包含未知字段')
    if task.get('schema_version') != '1.0':
        raise ValueError('任务schema_version须为1.0')
    if not isinstance(task.get('task_id'), str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}', task['task_id']):
        raise ValueError('task_id格式非法')
    if task.get('task') not in TASKS:
        raise ValueError('未知任务')
    if task.get('deliverable', 'text') not in ('text', 'docx', 'report'):
        raise ValueError('未知交付形式')
    if type(task.get('style', False)) is not bool:
        raise ValueError('style必须为布尔值')
    if task.get('classification', 'internal') not in CLASSIFICATIONS:
        raise ValueError('未知资料类别')
    deliverable = task.get('deliverable', 'text')
    if deliverable not in DELIVERABLES[task['task']]:
        raise ValueError('当前任务不支持此交付形式，请按交付矩阵选择')
    if task['task'] in ('format', 'revise') and task.get('deliverable') != 'docx':
        raise ValueError('format/revise任务必须显式指定docx交付')
    if task.get('style') and task['task'] not in ('draft', 'polish'):
        raise ValueError('style仅适用于起草或润色任务，不能隐式改写只排版任务')


def make_plan(task: dict) -> dict:
    validate_task(task)
    flow = {
        'draft': ['intake', 'genre', 'draft', 'review'],
        'polish': ['intake', 'style', 'review'],
        'review': ['intake', 'genre', 'review'],
        'format': ['layout', 'docx-audit', 'release'],
        'diagnose': ['docx-audit'],
        'revise': ['docx-audit', 'revision', 'docx-audit', 'release'],
        'deliver': ['release'],
    }[task['task']][:]
    if task['task'] == 'draft' and task.get('style'):
        flow += ['style', 'review']
    if task['task'] in ('draft', 'polish') and task.get('deliverable') == 'docx':
        flow += ['layout', 'docx-audit', 'release']
    registry = {s['name']: s for s in read_json(ROOT/'registry/skills.json')['skills']}
    blockers = []
    if task['task'] == 'revise':
        blockers.append({'code': 'NATIVE_REVISION_NOT_CONNECTED', 'stage': 'gongwen-revision', 'message': '仅可提供修订计划；原生修订/批注引擎未接入。'})
    if task.get('classification') in ('sensitive', 'classified'):
        blockers.append({'code': 'APPROVED_ENVIRONMENT_REQUIRED', 'stage': 'all', 'message': '先由部署方确认处理环境和模型数据链路，本工具不认证涉密适用性。'})
    stages = []
    for idx, role in enumerate(flow, 1):
        item = registry['gongwen-'+role]
        stages.append({'step': idx, 'skill': item['name'], 'implementation': item['implementation'],
                       'status': 'not_started', 'contract': item['contract']})
    return {'schema_version': '1.0', 'task_id': task['task_id'], 'orchestrator': 'gongwen-orchestrator',
            'execution_model': 'host-model-guided; not an autonomous runner', 'executed': False,
            'stages': stages, 'blockers': blockers, 'automatic_network': False,
            'human_acceptance_required': True}


def projection(document: dict, excluded: set[str]) -> dict:
    return {k: v for k, v in document.items() if k not in excluded}


def guard(before: dict, after: dict, scope: str) -> dict:
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError('前后版本必须为文档对象')
    if scope == 'format':
        equal = projection(before, EXCLUDED_FORMAT_KEYS) == projection(after, EXCLUDED_FORMAT_KEYS)
        return {'ok': equal, 'scope': scope, 'content_and_metadata_equal': equal,
                'semantic_review_complete': False, 'method': 'strict structured content comparison'}
    if scope != 'polish':
        raise ValueError('未知保护范围')
    metadata_equal = projection(before, EDITABLE_POLISH_KEYS | EXCLUDED_FORMAT_KEYS) == projection(after, EDITABLE_POLISH_KEYS | EXCLUDED_FORMAT_KEYS)
    # Preserve quantity position, sign, unit, order and local context. Any edited
    # number-bearing leaf is conservatively escalated instead of semantically
    # "proven" by aggregate digit counts. Chinese quantities are also escalated.
    number = re.compile(r'[+−－-]?\d+(?:[.,]\d+)*(?:[%％])?|[零〇一二两三四五六七八九十百千万亿]+')
    def evidence(doc):
        records = []
        def visit(value, path):
            if isinstance(value, str):
                normalized = unicodedata.normalize('NFKC', value)
                if number.search(normalized):
                    records.append((path, normalized))
            elif isinstance(value, list):
                for index, child in enumerate(value): visit(child, f'{path}/{index}')
            elif isinstance(value, dict):
                for key in sorted(value): visit(value[key], f'{path}/{key}')
        for key in sorted(EDITABLE_POLISH_KEYS): visit(doc.get(key), '/' + key)
        return records
    numeric_equal = evidence(before) == evidence(after)
    text_changed = any(before.get(key) != after.get(key) for key in EDITABLE_POLISH_KEYS)
    checks_passed = metadata_equal and numeric_equal
    return {'ok': checks_passed, 'scope': scope, 'protected_metadata_equal': metadata_equal,
            'numeric_tokens_equal': numeric_equal,  # Deprecated; stronger context check now.
            'quantity_context_equal': numeric_equal, 'semantic_review_complete': False,
            'automatic_acceptance': False, 'requires_manual_review': True,
            'text_changed': text_changed,
            'status': 'manual_review_required' if checks_passed else 'blocked',
            'method': 'conservative per-field quantity-context comparison; no semantic proof',
            'limitations': ['含数量文字的局部改写一律回人工核对，可能保守误报。',
                           '未证明事实真实、主体归属或语义不变；ok仅表示有限检查未发现冲突，不是审批。']}


def self_check() -> dict:
    errors, warnings = [], []
    package = read_json(ROOT/'package.json')
    skills = read_json(ROOT/'registry/skills.json')['skills']
    names = [s['name'] for s in skills]
    if len(names) != len(set(names)): errors.append('DUPLICATE_SKILL_NAME')
    for skill in skills:
        path = (ROOT/skill['file']).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file():
            errors.append('MISSING_SKILL:'+skill['name']); continue
        text = path.read_text(encoding='utf-8')
        if not text.startswith('---\n') or f'name: {skill["name"]}\n' not in text:
            errors.append('BAD_FRONTMATTER:'+skill['name'])
        # Only verify local markdown resource links; no URL fetching.
        for target in re.findall(r'\]\(([^)#]+)(?:#[^)]*)?\)', text):
            if '://' in target or target.startswith('#'): continue
            if not (path.parent/target).resolve().is_file(): errors.append('BROKEN_RESOURCE:'+skill['name'])
    lock = read_json(ROOT/'registry/vendor-lock.json')
    for entry in lock['files']:
        path = (ROOT/entry['path']).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file() or sha256(path) != entry['sha256']:
            errors.append('VENDOR_HASH_MISMATCH:'+entry['path'])
    if package.get('dsh',{}).get('bundle',{}).get('patch') != './cordis.patch.yml': errors.append('MISSING_BUNDLE_PATCH')
    if not (ROOT/'cordis.patch.yml').is_file(): errors.append('MISSING_PATCH_FILE')
    for filename in ('index.mjs', 'src/provider.mjs', 'schemas/task.schema.json', 'schemas/stage-result.schema.json'):
        if not (ROOT/filename).is_file(): errors.append('MISSING_FILE:'+filename)
    for path in ROOT.rglob('*'):
        if path.is_file() and path.suffix.lower() in ('.ttf','.otf','.ttc','.woff','.woff2'):
            errors.append('FONT_BINARY_IN_PACKAGE')
    warnings += ['DSH_HOST_SMOKE_NOT_RUN', 'NATIVE_REVISION_NOT_CONNECTED', 'UPSTREAM_CODE_NOT_VENDORED']
    return {'ok': not errors, 'skills': len(skills), 'vendor_files_verified': len(lock['files']),
            'errors': errors, 'warnings': warnings, 'full_compliance_certified': False, 'public_listing': False}


def read_local_resource(root: Path, entry: str) -> Path:
    if not entry or Path(entry).is_absolute() or '\\' in entry or '..' in Path(entry).parts:
        raise ValueError('上游资源路径必须位于仓库内部')
    file = (root/entry).resolve(strict=True)
    if not file.is_relative_to(root) or not file.is_file() or file.stat().st_size > 1024*1024:
        raise ValueError('上游文件超出范围或过大')
    return file


def git_read(root: Path, *arguments: str) -> bytes:
    """Read local Git objects with helpers/network disabled, no worktree filters.

    Requires a trusted Git executable and local repository/filesystem. Not a
    sandbox for malformed Git object parsers. No status, textconv, filters,
    remote transports, interactive prompts or automatic lazy object fetching.
    """
    environment = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    environment.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_CONFIG_SYSTEM=os.devnull, GIT_TERMINAL_PROMPT='0',
                       GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='',
                       GIT_NO_REPLACE_OBJECTS='1', GIT_LITERAL_PATHSPECS='1',
                       GIT_PAGER='cat')
    return subprocess.run(['git', '--no-optional-locks',
                           '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=' + os.devnull,
                           '-c', 'core.untrackedCache=false', '-c', 'core.pager=cat',
                           '-c', 'protocol.allow=never', '-c', 'credential.helper=',
                           '-c', 'maintenance.auto=false', '-c', 'gc.auto=0',
                           '-C', str(root), *arguments], env=environment,
                          check=True, capture_output=True, timeout=10).stdout


def bind_upstream(args) -> dict:
    sources = read_json(ROOT/'registry/upstreams.json')['sources']
    source = next((s for s in sources if s['id'] == args.source), None)
    if not source or args.role not in source['roles']:
        raise ValueError('上游与角色不匹配')
    if source['eligibility'] == 'blocked-license-ambiguity':
        raise ValueError('此上游许可证范围尚未澄清，本版不允许绑定')
    if not args.license_reviewed or not args.code_reviewed:
        raise ValueError('必须显式完成许可与资料/代码审阅，不自动代替用户确认')
    if not re.fullmatch(r'[a-f0-9]{40}', args.commit):
        raise ValueError('commit须为40位小写SHA')
    root = Path(args.root).expanduser().resolve(strict=True)
    entry = read_local_resource(root, args.entry)
    lic = read_local_resource(root, args.license_file)
    head = git_read(root, 'rev-parse', '--verify', 'HEAD').decode().strip()
    top = git_read(root, 'rev-parse', '--show-toplevel').decode().strip()
    if Path(top).resolve() != root or head != args.commit:
        raise ValueError('上游仓库根目录或HEAD与指定commit不匹配')
    pinned_hashes = {}
    for relative_path, file in ((args.entry, entry), (args.license_file, lic)):
        if (root/relative_path).is_symlink(): raise ValueError('参考入口不能是符号链接')
        rows = git_read(root, 'ls-tree', '-z', head, '--', relative_path).split(b'\0')
        rows = [row for row in rows if row]
        if len(rows) != 1: raise ValueError('参考路径须唯一对应已提交普通文件')
        metadata, stored_path = rows[0].split(b'\t', 1)
        mode, kind, oid = metadata.decode('ascii').split()
        if mode not in ('100644', '100755') or kind != 'blob' or stored_path.decode('utf-8') != relative_path:
            raise ValueError('参考入口必须是提交中的普通blob文件')
        size = int(git_read(root, 'cat-file', '-s', oid))
        if size > 1024 * 1024: raise ValueError('参考对象超出限制')
        blob = git_read(root, 'cat-file', 'blob', oid)
        # Raw byte identity: do not invoke attributes filters even for comparison.
        if blob != file.read_bytes(): raise ValueError('参考文件与固定提交字节不同；拒绝过滤器或未提交修改')
        pinned_hashes[relative_path] = hashlib.sha256(blob).hexdigest()
    if git_read(root, 'rev-parse', '--verify', 'HEAD').decode().strip() != head:
        raise ValueError('核验期间HEAD变化')
    bindings = read_json(args.base_lock)['bindings'] if args.base_lock else []
    if not isinstance(bindings,list): raise ValueError('锁文件bindings必须为列表')
    if any(b.get('role')==args.role and b.get('source_id')==args.source for b in bindings): raise ValueError('已有相同角色/来源绑定')
    bindings.append({'source_id':args.source,'role':args.role,'root':str(root),'entry':args.entry,
                     'sha256':pinned_hashes[args.entry],'license_file':args.license_file,'license_sha256':pinned_hashes[args.license_file],
                     'commit':head,'git_head_verified':True,'reviewed':True,'license_approved':True,
                     'integration_mode':'reference-only'})
    if sha256(entry) != pinned_hashes[args.entry] or sha256(lic) != pinned_hashes[args.license_file]:
        raise ValueError('核验期间参考文件发生变化')
    lock={'schema_version':'1.0','bindings':bindings,'redistribution':False}
    new_json(args.output,lock)
    return {'ok':True,'binding_created':True,'integration_mode':'reference-only',
            'plugin_config':{'upstreamLockfile':str(Path(args.output).resolve())},
            'code_execution_adapter_installed':False}


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    p=commands.add_parser('plan');p.add_argument('task')
    commands.add_parser('self-check');commands.add_parser('sources')
    p=commands.add_parser('guard');p.add_argument('before');p.add_argument('after');p.add_argument('--scope',choices=['format','polish'],required=True)
    for command in ('validate','audit'):
        p=commands.add_parser(command);p.add_argument('input')
    p=commands.add_parser('doctor');p.add_argument('--strict',action='store_true')
    p=commands.add_parser('generate');p.add_argument('input');p.add_argument('-o','--output',required=True);p.add_argument('--report');p.add_argument('--overwrite',action='store_true');p.add_argument('--confirm',action='store_true');p.add_argument('--approval');p.add_argument('--task')
    p=commands.add_parser('bind');p.add_argument('source');p.add_argument('--role',required=True);p.add_argument('--root',required=True);p.add_argument('--entry',default='SKILL.md');p.add_argument('--license-file',default='LICENSE');p.add_argument('--commit',required=True);p.add_argument('--license-reviewed',action='store_true');p.add_argument('--code-reviewed',action='store_true');p.add_argument('--base-lock');p.add_argument('-o','--output',required=True)
    p=commands.add_parser('confirm');p.add_argument('input');p.add_argument('--task',required=True);p.add_argument('--actor',required=True);p.add_argument('--acknowledge',action='store_true');p.add_argument('-o','--output',required=True)
    p=commands.add_parser('accept-stage');p.add_argument('result');p.add_argument('--task',required=True);p.add_argument('--input',required=True);p.add_argument('--workspace',required=True);p.add_argument('--previous');p.add_argument('-o','--output',required=True)
    p=commands.add_parser('pipeline');p.add_argument('input');p.add_argument('--task',required=True);p.add_argument('--workspace',required=True);p.add_argument('--approval')
    args=parser.parse_args(argv)
    try:
        if args.command=='plan': output_json(make_plan(read_json(args.task)));return 0
        if args.command=='self-check':
            result=self_check();output_json(result);return 0 if result['ok'] else 2
        if args.command=='sources': output_json(read_json(ROOT/'registry/upstreams.json'));return 0
        if args.command=='guard':
            result=guard(read_json(args.before),read_json(args.after),args.scope);output_json(result);return 0 if result['ok'] else 3
        if args.command=='bind': output_json(bind_upstream(args));return 0
        if args.command in ('confirm', 'accept-stage', 'pipeline'):
            from workflow import create_confirmation, accept_stage, run_pipeline
            if args.command == 'confirm': result = create_confirmation(args)
            elif args.command == 'accept-stage': result = accept_stage(args)
            else: result = run_pipeline(args)
            output_json(result);return 0
        sys.path.insert(0,str(VENDOR))
        from official_doc_writer import cli
        if args.command=='doctor': return cli.doctor_main(['--strict'] if args.strict else [], additional_packages=('jsonschema',))
        if args.command=='validate': return cli.validate_main([args.input])
        if args.command=='audit': return cli.check_main([args.input])
        if args.command=='generate':
            from workflow import check_confirmation
            raw = read_json(args.input)
            if not isinstance(raw, dict): raise ValueError('输入须为JSON对象')
            expected_input = sha256(args.input)
            expected_task = None
            if args.task:
                expected_task = sha256(args.task)
                task = read_json(args.task)
                plan = make_plan(task)
                if task['task'] not in ('draft', 'polish', 'format') or task.get('deliverable') != 'docx' or plan['blockers']:
                    raise ValueError('任务不允许此生成操作')
            if raw.get('mode') == 'formal' and not args.approval:
                raise ValueError('正式排版必须先使用confirm创建独立确认记录，并提供--approval及--task')
            confirmed = False
            if args.approval:
                if not args.task: raise ValueError('确认记录须绑定任务文件')
                receipt = check_confirmation(args.approval, args.input, args.task)
                expected_input = receipt['input_file_sha256']
                expected_task = receipt['task_file_sha256']
                confirmed = True
            elif args.confirm:
                raise ValueError('集群不接受排版命令内临时确认；请先独立运行confirm')
            if expected_task is not None and sha256(args.task) != expected_task:
                raise ValueError('生成前任务版本已变化')
            result, code = cli.generate_files(args.input, args.output, report_path=args.report,
                                               overwrite=args.overwrite, confirm=confirmed,
                                               expected_input_sha256=expected_input,
                                               expected_task=(args.task, expected_task) if args.task else None)
            output_json(result)
            return code

    except (ValueError,KeyError,TypeError,OSError,RuntimeError,ImportError,subprocess.SubprocessError) as exc:
        output_json({'ok':False,'error_type':type(exc).__name__,
                     'message':'操作被拒绝或失败：请检查数据类型、路径、权限、commit/哈希及显式确认。未将正文写入错误日志。'})
        return 2
    return 2

if __name__=='__main__':
    raise SystemExit(main())
