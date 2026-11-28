"""Maintainer/Codex interface. End users use the local browser workbench."""
from __future__ import annotations
import argparse
import base64
from pathlib import Path
import sys
from . import core

def demo(tasks=core.TASKS):
    content='本期登记10项工作，其中3项完成，其余7项推进中。\n上年同期登记8项工作。\n下一阶段拟继续核对记录，不补写没有依据的成效。'
    payload={'title':'合成示例：阶段资料核对总结','recipient':'仅供软件测试，不是真实单位材料','kind':'summary',
        'period_start':'2026-11-01','period_end':'2026-11-22','as_of':'2026-11-25','target_chars':600,
        'required_points':'分别写本期和上年同期，不自动计算同比。','unit_requirements':'不代表任何实际机关。',
        'style_requirements':'实事求是，不夸大。','unknowns':'','authorized':True,'non_sensitive':True,'route':'approved_codex',
        'sources':[{'name':'合成资料.txt','content_b64':base64.b64encode(content.encode()).decode()}],
        'facts':[{'source':0,'paragraph':0,'role':'current','start':'2026-11-01','end':'2026-11-22','confirmed':True,'must_include':True},
                 {'source':0,'paragraph':1,'role':'comparison','start':'2025-11-01','end':'2025-11-22','confirmed':True,'must_include':True},
                 {'source':0,'paragraph':2,'role':'plan','start':'2026-11-26','end':'2026-12-01','confirmed':True,'must_include':True}]}
    r=core.create_task(payload,tasks)
    candidate={'schema':'grassroots-candidate/1','task_hash':r['task_hash'],'title':payload['title'],
               'blocks':[{'text':s,'fact_ids':[f'F{i:03d}']} for i,s in enumerate(content.splitlines(),1)]}
    fonts=core.installed_preview_fonts()
    if not fonts:core.fail('FONT','合成任务已保存，但没有可用中文预览字体；请维护人员准备授权字体后再试。')
    result=core.deliver_candidate(r['task_id'],candidate,fonts[0],tasks)
    result['synthetic']=True;result['model_called']=False
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description='基层简易工作流；日常请使用本机工作台。')
    sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('serve');s.add_argument('--port',type=int,default=0);s.add_argument('--no-open',action='store_true')
    c=sub.add_parser('create');c.add_argument('input')
    i=sub.add_parser('inspect');i.add_argument('task_id');i.add_argument('--version',help='只读经过验证的候选版本，用于局部修订；不读取来源全文')
    b=sub.add_parser('submit');b.add_argument('task_id');b.add_argument('--candidate',required=True);b.add_argument('--font',required=True)
    v=sub.add_parser('verify');v.add_argument('task_id');v.add_argument('version')
    sub.add_parser('fonts');sub.add_parser('demo')
    a=p.parse_args(argv)
    try:
        if a.command=='serve':
            from .app import serve
            serve(a.port,not a.no_open);return 0
        if a.command=='create':result=core.create_task(core.json_read(Path(a.input).read_bytes()))
        elif a.command=='inspect':result=core.inspect_context(a.task_id,a.version)
        elif a.command=='submit':result=core.deliver_candidate(a.task_id,core.json_read(Path(a.candidate).read_bytes()),a.font)
        elif a.command=='verify':result=core.load_delivery(a.task_id,a.version)[0];result={'ok':True,**result}
        elif a.command=='fonts':result={'ok':True,'fonts':core.installed_preview_fonts()}
        elif a.command=='demo':result=demo()
        print(core.encoded(result).decode());return 0
    except core.EasyError as e:print(core.encoded(e.as_dict()).decode());return 2
    except (OSError,ValueError,TypeError,KeyError,ImportError):
        print(core.encoded({'ok':False,'hint':'操作未完成。请检查所选文件、依赖和权限；未输出正文到错误日志。'}).decode());return 2

if __name__=='__main__':raise SystemExit(main())
