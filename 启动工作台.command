#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then .venv/bin/python easy.py serve; else python3 easy.py serve; fi
if [ $? -ne 0 ]; then echo '启动失败，请维护人员准备 Python 3.11 以上。本程序不自动联网安装。'; fi
printf '\n按回车关闭。'; read -r _
