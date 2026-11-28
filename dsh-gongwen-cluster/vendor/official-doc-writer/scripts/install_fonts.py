#!/usr/bin/env python3
"""Legacy name retained; all operations are read-only. Font installation is OS-managed."""
from pathlib import Path
import sys
import argparse
import json
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from official_doc_writer.fonts import inspect_fonts


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读字体检查；此脚本不复制、不安装、不导出字体。")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="只读检查（默认）")
    group.add_argument("--dry-run", action="store_true", help="只显示人工安装提示，不产生写操作")
    group.add_argument("--install", action="store_true", help="已停用；请使用操作系统字体安装功能")
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args(argv)
    if args.install:
        print("自动安装已停用。请使用有使用权的字体，在操作系统中自行安装，再执行--check。", file=sys.stderr)
        return 2
    report = inspect_fonts()
    if args.dry_run:
        report["plan"] = "取得适用授权后，通过操作系统的字体管理安装，重启Word/WPS，再运行--check；本命令不写文件。"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if args.strict and not report["all_available"] else 0


if __name__ == "__main__": raise SystemExit(main())
