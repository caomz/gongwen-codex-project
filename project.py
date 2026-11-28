#!/usr/bin/env python3
"""公文 Codex 项目：固定根目录、显式设置、分进程回归，不自动安装或调用模型。"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
FORWARDED = {'resources': ROOT/'scripts/resource_manager.py',
             'evolve': ROOT/'scripts/skill_evolution.py',
             'knowledge': ROOT/'dsh-gongwen-cluster/scripts/knowledge.py',
             'outcome': ROOT/'dsh-gongwen-cluster/scripts/outcome.py',
             'cluster': ROOT/'dsh-gongwen-cluster/scripts/cluster.py'}


def runtime_python() -> str:
    venv = ROOT/'.venv'
    if venv.is_symlink():
        raise ValueError('VENV_SYMLINK_REJECTED')
    exe = venv/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if venv.exists():
        if not (venv/'pyvenv.cfg').is_file() or not exe.is_file():
            raise ValueError('VENV_INCOMPLETE')
        return str(exe)
    return sys.executable


def run(script: Path, args: list[str], *, use_current=False) -> int:
    # All relative CLI paths refer to project root, even when invoked elsewhere.
    exe = sys.executable if use_current else runtime_python()
    env = {**os.environ, 'PYTHONDONTWRITEBYTECODE':'1', 'PYTHONUTF8':'1'}
    return subprocess.run([exe, str(script), *args], cwd=ROOT, env=env, check=False).returncode


def fresh_output(kind: str) -> str:
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    return f'runs/{kind}-{stamp}'


def main(argv=None) -> int:
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0]=='easy':
        return run(ROOT/'easy.py',argv[1:])
    if argv and argv[0] in FORWARDED:
        name=argv.pop(0)
        if name=='knowledge' and argv and argv[0] in ('doctor','prepare','check','deliver','verify'):
            if not any(v=='--vault' or v.startswith('--vault=') for v in argv):
                argv += ['--vault', str(ROOT/'公文结果知识库')]
        return run(FORWARDED[name], argv)
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('easy',help='启动基层简易入口；无参数时打开本机页面')
    b=sub.add_parser('bootstrap',help='显式创建项目 .venv 并安装固定依赖；不安装Codex/Node/字体')
    b.add_argument('--offline',action='store_true')
    b.add_argument('--wheelhouse')
    b.add_argument('--print-only',action='store_true')
    sub.add_parser('doctor',help='只读检查运行依赖、配套文件与预览字体，不安装')
    sub.add_parser('check',help='只读检查项目Skills路径、转换一致性和原附件指纹')
    sub.add_parser('verify-release',help='核对发布清单，不修复或重算清单')
    t=sub.add_parser('test',help='全套回归：原业务、Codex适配、修复和资源层；跳过不算全通过')
    t.add_argument('--output',help='新日志目录；相对项目根，不覆盖；默认 runs/regression-时间')
    u=sub.add_parser('test-ui',help='独立界面回归：明确模拟API，不声称真实端到端；需已有Playwright和Chromium')
    u.add_argument('--output');u.add_argument('--live',action='store_true',help='另外尝试真实本机浏览器链路；受策略阻止时返回失败，不绕过')
    d=sub.add_parser('demo',help='使用预写合成稿运行真实交接/生成/校验，不调用模型')
    d.add_argument('--output',help='新输出目录；默认 runs/demo-时间')
    d.add_argument('--long',action='store_true')
    d.add_argument('--preview-font',help='明确指定本机已有、获准使用的预览字体')
    for name in FORWARDED:
        sub.add_parser(name,help='转发到原受控工具；所有相对路径从项目根解析')
    a=p.parse_args(argv)
    if a.command=='bootstrap':
        args=[]
        if a.offline:args.append('--offline')
        if a.wheelhouse:args.extend(['--wheelhouse',a.wheelhouse])
        if a.print_only:args.append('--print-only')
        return run(ROOT/'scripts/setup_env.py',args,use_current=True)
    if a.command in ('doctor','check','verify-release'):
        return run(ROOT/'scripts/project_checks.py',[a.command])
    if a.command=='test':
        return run(ROOT/'scripts/regress.py',['--output',a.output or fresh_output('regression')])
    if a.command=='test-ui':
        args=['--output',a.output or fresh_output('ui-regression')]
        if a.live:args.append('--live')
        return run(ROOT/'scripts/run_ui_regression.py',args)
    if a.command=='demo':
        args=['--output',a.output or fresh_output('demo')]
        if a.long:args.append('--long')
        if a.preview_font:args.extend(['--preview-font',a.preview_font])
        return run(ROOT/'验收工具/run_demo.py',args)
    return 2

if __name__=='__main__':
    try:raise SystemExit(main())
    except KeyboardInterrupt:
        print(json.dumps({'ok':False,'code':'INTERRUPTED'}));raise SystemExit(130)
    except (OSError,ValueError) as exc:
        code=str(exc) if str(exc) in {'VENV_SYMLINK_REJECTED','VENV_INCOMPLETE'} else 'PROJECT_RUNTIME_UNAVAILABLE'
        print(json.dumps({'ok':False,'code':code,'hint':'运行 doctor；缺依赖时由操作者显式执行 bootstrap。'},ensure_ascii=False))
        raise SystemExit(2)
