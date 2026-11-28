#!/usr/bin/env python3
"""内置文种/版式参考、只读字体检查与显式离线依赖管理。"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import subprocess
from local_resources import ROOT, ResourceError, catalog_check, asset, inspect_font, bind_font, font_check, read_bytes, fail

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('check',help='只读检查内置资源指纹，不扫描业务库')
    sub.add_parser('list',help='列出资源用途与边界')
    g=sub.add_parser('genre',help='只读取指定文种参考，不调用模型或自动追加结尾');g.add_argument('name')
    sub.add_parser('elements',help='共同/正式文种要素及不得默认事项')
    sub.add_parser('layout',help='一般格式参考；不自动改变文档')
    f=sub.add_parser('font-inspect',help='读取一个指定字库内部名称，不复制/安装');f.add_argument('--file',required=True);f.add_argument('--sample-file')
    f=sub.add_parser('font-check',help='核对字形与系统文件清单，不安装');f.add_argument('--profile',choices=['preview','general-reference'],default='preview');f.add_argument('--family');f.add_argument('--sample-file')
    f=sub.add_parser('font-bind',help='登记操作者本机授权字体引用；不复制/安装');f.add_argument('--role',required=True);f.add_argument('--file',required=True);f.add_argument('--family',required=True);f.add_argument('--face-index',type=int,default=0);f.add_argument('--ack-license',action='store_true');f.add_argument('--replace',action='store_true')
    d=sub.add_parser('deps-plan',help='只打印依赖下载命令，不联网');d.add_argument('--wheelhouse',required=True)
    d=sub.add_parser('deps-seal',help='从已审阅的本机wheel创建新离线包');d.add_argument('--wheelhouse',required=True);d.add_argument('--output',required=True);d.add_argument('--ack-reviewed',action='store_true')
    d=sub.add_parser('deps-verify',help='检查离线依赖包、不执行');d.add_argument('--bundle',required=True)
    d=sub.add_parser('deps-install',help='明确安装到新项目.venv，不覆盖既有环境');d.add_argument('--bundle',required=True);d.add_argument('--ack-install',action='store_true')
    a=p.parse_args(argv)
    if a.command=='check':result=catalog_check()
    elif a.command=='list':
        result={'ok':True,'resources':['10文种可选参考','要素采集检查卡','一般格式参考','字体目录与本机引用','固定Python依赖与离线包校验'],
                'fonts_included':False,'wheels_included':False,'easy_scope':['简报','阶段总结'],'automatic_install':False}
    elif a.command=='genre':
        doc=asset('writing/genre-hints.json');item=next((x for x in doc['genres'] if x['name']==a.name),None)
        if item is None:fail('GENRE_UNKNOWN','参考中没有此文种；普通简报/阶段总结使用知识库现有检查卡。')
        result={'ok':True,'source':doc['source'],'source_sha256':doc['source_sha256'],'reference':item,'text_generated':False}
    elif a.command=='elements':result={'ok':True,'reference':asset('writing/elements.json')}
    elif a.command=='layout':result={'ok':True,'reference':asset('layout/general-reference.json')}
    elif a.command in ('font-inspect','font-check'):
        sample=None
        if a.sample_file:
            try:sample=read_bytes(Path(a.sample_file),200000).decode('utf-8')
            except UnicodeError:fail('FONT_SAMPLE','样本文本须为UTF-8；错误不回显正文。')
        if a.command=='font-inspect':result=inspect_font(Path(a.file),sample or '')
        else:result=font_check(a.profile,a.family,sample)
    elif a.command=='font-bind':result=bind_font(a.role,Path(a.file),a.family,a.face_index,a.ack_license,a.replace)
    else:
        import offline_packages as packages
        if a.command=='deps-plan':result=packages.download_plan(Path(a.wheelhouse))
        elif a.command=='deps-seal':result=packages.seal(Path(a.wheelhouse),Path(a.output),a.ack_reviewed)
        elif a.command=='deps-verify':result=packages.verify(Path(a.bundle))
        else:result=packages.install(Path(a.bundle),a.ack_install)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    return 0 if result['ok'] else 2

if __name__=='__main__':
    try:raise SystemExit(main())
    except ResourceError as exc:
        print(json.dumps(exc.result(),ensure_ascii=False));raise SystemExit(2)
    except KeyboardInterrupt:
        print(json.dumps({'ok':False,'code':'INTERRUPTED','hint':'操作已停止。'},ensure_ascii=False));raise SystemExit(130)
    except (OSError,ValueError,TypeError,KeyError,RecursionError,ImportError,subprocess.SubprocessError):
        print(json.dumps({'ok':False,'code':'RESOURCE_OPERATION_FAILED','hint':'资源操作未完成，请维护人员核对路径、依赖和权限；错误不回显资料正文。'},ensure_ascii=False));raise SystemExit(2)
