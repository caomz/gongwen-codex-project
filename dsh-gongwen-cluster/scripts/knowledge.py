#!/usr/bin/env python3
"""Explicit Obsidian handoff into the outcome workflow; no discovery or model calls.

Only the reviewed bridge bytes pinned in this package may be loaded. This is not
an OS sandbox, identity service, signature or semantic factuality verifier.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import types

import cluster as c
import outcome as o


class KnowledgeError(ValueError):
    """Fixed error code; no note contents or untrusted property names in stderr."""


def fail(code: str) -> None:
    raise KnowledgeError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def local_file(root: Path, relative: str, limit: int = 2_000_000) -> tuple[Path, bytes]:
    path = root
    if Path(relative).is_absolute() or '..' in Path(relative).parts:
        fail('PAIR_RESOURCE_PATH')
    for component in Path(relative).parts:
        path = path / component
        if path.is_symlink():
            fail('PAIR_SYMLINK_REJECTED')
    if not path.is_file() or path.stat().st_size > limit:
        fail('PAIR_RESOURCE_UNAVAILABLE')
    raw = path.read_bytes()
    if len(raw) > limit:
        fail('PAIR_RESOURCE_LIMIT')
    return path, raw


def load_bridge(vault: str | Path):
    """Load the exact reviewed bytes, not a potentially stale .pyc or arbitrary plugin."""
    root = Path(vault).expanduser().absolute()
    if root.is_symlink() or not root.is_dir():
        fail('VAULT_DIRECTORY_REQUIRED')
    root = root.resolve()
    lock = c.read_json(c.ROOT / 'registry/knowledge-base.json')
    package = c.read_json(c.ROOT / 'package.json')
    _, info_raw = local_file(root, '90_系统/compatibility.json')
    info = json.loads(info_raw)
    if not isinstance(info, dict) or (info.get('cluster_version'), info.get('companion_version'), info.get('handoff_schema')) != (
        lock['cluster_version'], lock['companion_version'], lock['handoff_schema']
    ) or package['version'] != lock['cluster_version']:
        fail('PAIR_VERSION_MISMATCH')
    path, code = local_file(root, lock['bridge_path'])
    if sha(code) != lock['bridge_sha256']:
        fail('BRIDGE_CODE_PIN_MISMATCH')
    for name, expected in lock['schemas'].items():
        _, raw = local_file(root, '90_系统/schemas/' + name)
        if sha(raw) != expected or sha((c.ROOT / 'schemas' / name).read_bytes()) != expected:
            fail('PAIR_SCHEMA_MISMATCH')
    module = types.ModuleType('_reviewed_gongwen_vault_bridge')
    module.__file__ = str(path)
    # Compile the bytes just hashed; never execute content from a Markdown note.
    exec(compile(code, str(path), 'exec'), module.__dict__)
    if module.VERSION != lock['companion_version'] or module.TARGET_CLUSTER != lock['cluster_version']:
        fail('BRIDGE_VERSION_MISMATCH')
    return root, module, lock


def checked_snapshot(vault: str | Path, case_root: str | Path):
    root, bridge, lock = load_bridge(vault)
    snapshot = Path(case_root).expanduser().absolute()
    bridge.verify_case(snapshot, root)
    return root, bridge, lock, snapshot


def snapshot_hashes(snapshot: Path) -> dict[str, str]:
    manifest = c.read_json(snapshot / 'handoff.json')
    names = ['handoff.json'] + [entry['path'] for entry in manifest['files']]
    return {name: c.sha256(snapshot / name) for name in names}


def expected_receipt(snapshot: Path, workspace: Path, lock: dict) -> dict:
    handoff = c.read_json(snapshot / 'handoff.json')
    order = c.read_json(snapshot / 'order.json')
    return {
        'schema_version': '1.0', 'kind': 'knowledge-delivery-binding',
        'cluster_version': lock['cluster_version'], 'companion_version': lock['companion_version'],
        'case_id': order['case_id'], 'task_path': handoff['task_path'],
        'handoff_sha256': c.sha256(snapshot / 'handoff.json'),
        'order_sha256': c.sha256(snapshot / 'order.json'),
        'context_sha256': c.sha256(snapshot / 'context.json'),
        'delivery_manifest_sha256': c.sha256(workspace / 'outcome-manifest.json'),
        'status': 'candidate_pending_customer_acceptance',
        'semantic_truth_verified': False, 'human_identity_verified': False,
        'final_issue_approval': False,
    }


def verify_delivery(vault: str | Path, case_root: str | Path, workspace: str | Path) -> dict:
    root, bridge, lock, snapshot = checked_snapshot(vault, case_root)
    work = Path(workspace).expanduser().absolute()
    if work.is_symlink():
        fail('DELIVERY_SYMLINK_REJECTED')
    before = snapshot_hashes(snapshot)
    o.package_check(work)
    for name in ('order.json', 'context.json'):
        if (work / name).read_bytes() != (snapshot / name).read_bytes():
            fail('DELIVERY_KNOWLEDGE_MISMATCH')
    _, raw = local_file(work, 'knowledge-link.json')
    if json.loads(raw) != expected_receipt(snapshot, work, lock):
        fail('KNOWLEDGE_RECEIPT_MISMATCH')
    bridge.verify_case(snapshot, root)
    if before != snapshot_hashes(snapshot):
        fail('KNOWLEDGE_INPUT_CHANGED')
    return {'ok': True, 'status': 'candidate_pending_customer_acceptance',
            'knowledge_projection_verified': True, 'delivery_binding_verified': True,
            'automatic_acceptance': False, 'semantic_truth_verified': False,
            'final_issue_approval': False}


def prepare(vault: str | Path, task: str, output: str | Path, allow_demo: bool = False) -> dict:
    root, bridge, lock = load_bridge(vault)
    result = bridge.export_case(bridge.Selection(root, task, allow_demo), output)
    snapshot = Path(output).expanduser().absolute()
    bridge.verify_case(snapshot, root)
    plan = o.check_case(snapshot, snapshot / 'order.json', snapshot / 'context.json')
    if plan['blocking_pending']:
        fail('BLOCKING_PENDING')
    return {**result, 'cluster_plan_passed': True, 'cluster_version': lock['cluster_version'],
            'next_action': '宿主按已确认提纲起草候选稿和来源映射；不是模型已起草或客户已验收。'}


def check_or_deliver(command: str, vault: str | Path, case_root: str | Path,
                     document: str | Path, mapping: str | Path, workspace: str | Path | None = None) -> dict:
    root, bridge, lock, snapshot = checked_snapshot(vault, case_root)
    doc, mp = Path(document).expanduser().absolute(), Path(mapping).expanduser().absolute()
    # Never write candidates into the strictly immutable-by-convention snapshot.
    if doc.resolve().is_relative_to(snapshot.resolve()) or mp.resolve().is_relative_to(snapshot.resolve()):
        fail('CANDIDATE_MUST_BE_OUTSIDE_SNAPSHOT')
    before = snapshot_hashes(snapshot)
    result = o.check_case(snapshot, snapshot / 'order.json', snapshot / 'context.json', doc, mp)
    if command == 'deliver':
        if workspace is None:
            fail('WORKSPACE_REQUIRED')
        work = Path(workspace).expanduser().absolute()
        if work.resolve().is_relative_to(snapshot.resolve()):
            fail('WORKSPACE_MUST_BE_OUTSIDE_SNAPSHOT')
        result = o.deliver(snapshot, snapshot / 'order.json', snapshot / 'context.json', doc, mp, work)
    bridge.verify_case(snapshot, root)
    if before != snapshot_hashes(snapshot):
        fail('KNOWLEDGE_INPUT_CHANGED')
    if command == 'deliver':
        for name in ('order.json', 'context.json'):
            if (work / name).read_bytes() != (snapshot / name).read_bytes():
                fail('DELIVERY_KNOWLEDGE_MISMATCH')
        c.new_json(work / 'knowledge-link.json', expected_receipt(snapshot, work, lock))
        verified = verify_delivery(root, snapshot, work)
        result.update(knowledge_projection_verified=verified['knowledge_projection_verified'],
                      delivery_binding_verified=verified['delivery_binding_verified'])
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    p = subs.add_parser('doctor'); p.add_argument('--vault', required=True)
    p = subs.add_parser('prepare'); p.add_argument('--vault', required=True); p.add_argument('--task', required=True)
    p.add_argument('--output', required=True); p.add_argument('--allow-demo', action='store_true')
    for command in ('check', 'deliver'):
        p = subs.add_parser(command); p.add_argument('--vault', required=True); p.add_argument('--case-root', required=True)
        p.add_argument('--document', required=True); p.add_argument('--map', required=True)
        if command == 'deliver': p.add_argument('--workspace', required=True)
    p = subs.add_parser('verify'); p.add_argument('--vault', required=True); p.add_argument('--case-root', required=True)
    p.add_argument('--workspace', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'doctor':
            _, _, lock = load_bridge(args.vault)
            result = {'ok': True, 'cluster_version': lock['cluster_version'], 'companion_version': lock['companion_version'],
                      'pinned_bridge_verified': True, 'schemas_identical': True, 'host_apps_tested': False}
        elif args.command == 'prepare':
            result = prepare(args.vault, args.task, args.output, args.allow_demo)
        elif args.command == 'verify':
            result = verify_delivery(args.vault, args.case_root, args.workspace)
        else:
            result = check_or_deliver(args.command, args.vault, args.case_root, args.document, args.map, getattr(args, 'workspace', None))
        c.output_json(result)
        return 0
    except Exception as exc:
        # Bridge errors are fixed enum-like codes; arbitrary imported exceptions are not echoed.
        code = str(exc) if isinstance(exc, (KnowledgeError, o.OutcomeError)) else 'KNOWLEDGE_OPERATION_REJECTED'
        if type(exc).__name__ == 'KBError' and str(exc).replace('_', '').isalnum() and str(exc).upper() == str(exc):
            code = str(exc)
        c.output_json({'ok': False, 'code': code, 'automatic_acceptance': False,
                       'message': '未完成。检查配套版本、选中笔记、授权声明及快照；不回显正文。失败工作区不得当作完成包。'})
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
