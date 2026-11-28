#!/usr/bin/env python3
"""Explicit installation only. Fixed project .venv; no system/global package modification."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT=Path(__file__).resolve().parents[1]


def plan(offline=False,wheelhouse=None):
    dest=ROOT/'.venv'
    exe=dest/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    cmd=[str(exe),'-m','pip','install','--disable-pip-version-check','-r',str(ROOT/'requirements-dev.txt')]
    if offline:cmd+=['--no-index']
    if wheelhouse:cmd+=['--find-links',str(Path(wheelhouse).expanduser().absolute())]
    return dest,cmd


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--offline',action='store_true')
    p.add_argument('--wheelhouse')
    p.add_argument('--print-only',action='store_true')
    a=p.parse_args(argv)
    if sys.version_info<(3,11):
        print(json.dumps({'ok':False,'code':'PYTHON_3_11_REQUIRED'}));return 2
    dest,cmd=plan(a.offline,a.wheelhouse)
    if dest.is_symlink():
        print(json.dumps({'ok':False,'code':'VENV_SYMLINK_REJECTED'}));return 2
    if dest.exists() and not (dest/'pyvenv.cfg').is_file():
        print(json.dumps({'ok':False,'code':'VENV_DIRECTORY_NOT_OWNED'}));return 2
    if a.wheelhouse and not Path(a.wheelhouse).expanduser().is_dir():
        print(json.dumps({'ok':False,'code':'WHEELHOUSE_NOT_FOUND'}));return 2
    if a.print_only:
        print(json.dumps({'ok':True,'dry_run':True,'venv':str(dest),'install_command':cmd,'may_use_network':not a.offline},ensure_ascii=False,indent=2));return 0
    if not dest.exists():venv.EnvBuilder(with_pip=True,clear=False).create(dest)
    result=subprocess.run(cmd,cwd=ROOT,check=False)
    if result.returncode:
        print(json.dumps({'ok':False,'code':'DEPENDENCY_INSTALL_FAILED','venv_kept_for_diagnosis':True}));return 2
    print(json.dumps({'ok':True,'next':'python project.py doctor','fonts_installed':False,'global_config_modified':False},ensure_ascii=False));return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError,subprocess.SubprocessError):
        print(json.dumps({'ok':False,'code':'BOOTSTRAP_FAILED'}));raise SystemExit(2)
