#!/usr/bin/env python3
"""Open this project on an approved computer; launch the local beginner workflow."""
from pathlib import Path
import os
import subprocess
import sys
ROOT=Path(__file__).resolve().parent
if __name__=='__main__':
    # Use project environment when explicitly prepared; never install implicitly.
    venv=ROOT/'.venv'
    exe=venv/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if venv.is_symlink():
        print('项目虚拟环境不能是符号链接，请联系维护人员。');raise SystemExit(2)
    if exe.is_file() and Path(sys.prefix).resolve()!=venv.resolve():
        raise SystemExit(subprocess.run([str(exe),str(__file__),*sys.argv[1:]],cwd=ROOT).returncode)
    from easy.cli import main
    raise SystemExit(main(sys.argv[1:] or ['serve']))
