"""Loopback-only, token-protected UI. Stdlib, no cloud calls or request-body logging."""
from __future__ import annotations
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
from urllib.parse import parse_qs, urlsplit
import webbrowser

from . import core
ASSETS=Path(__file__).parent
MAX_REQUEST=core.MAX_JSON_BYTES

class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self, port=0, tasks=core.TASKS):
        self.token=secrets.token_urlsafe(32)
        self.tasks=core.safe_root(tasks)
        super().__init__(('127.0.0.1',port),Handler)
        self.origin=f'http://127.0.0.1:{self.server_port}'
    @property
    def url(self):return self.origin+'/#'+self.token

class Handler(BaseHTTPRequestHandler):
    server_version='LocalWritingDesk'
    sys_version=''
    def log_message(self,*args):pass
    def setup(self):
        super().setup();self.connection.settimeout(30)
    def headers_common(self):
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
    def reply(self,data,status=200,ctype='application/json; charset=utf-8',filename=None):
        raw=core.encoded(data) if not isinstance(data,bytes) else data
        self.send_response(status);self.headers_common()
        self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(raw)))
        if filename:self.send_header('Content-Disposition','attachment; filename="'+filename+'"')
        self.end_headers();self.wfile.write(raw)
    def protected(self):
        if self.headers.get('Host')!=self.server.origin.removeprefix('http://'):
            core.fail('HOST','请从启动时打开的本机地址访问，不支持局域网或远程地址。')
        origin=self.headers.get('Origin')
        if origin is not None and origin!=self.server.origin:
            core.fail('ORIGIN','拒绝来自其他网页的操作。请重新打开本机工作台。')
        tokens=self.headers.get_all('X-Session-Token',[])
        if len(tokens)!=1 or not hmac.compare_digest(tokens[0].encode('utf-8'),self.server.token.encode('ascii')):
            core.fail('SESSION','页面会话已失效。请从启动窗口重新打开工作台，不要分享启动链接。')
    def do_GET(self):
        try:
            u=urlsplit(self.path)
            if self.headers.get('Host')!=self.server.origin.removeprefix('http://'):
                core.fail('HOST','请使用本机启动地址。')
            assets={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8')}
            if u.path in assets:
                name,ctype=assets[u.path];return self.reply((ASSETS/name).read_bytes(),ctype=ctype)
            self.protected();q=parse_qs(u.query)
            if u.path=='/api/tasks':return self.reply(core.list_tasks(self.server.tasks,int(q.get('offset',['0'])[0])))
            if u.path=='/api/resume':return self.reply(core.resume_payload(q.get('id',[''])[0],self.server.tasks))
            if u.path=='/api/defaults':return self.reply(core.load_defaults(self.server.tasks))
            if u.path=='/api/fonts':return self.reply({'ok':True,'fonts':core.installed_preview_fonts(),'required_for_form':False})
            if u.path=='/api/status':return self.reply(core.status(q.get('id',[''])[0],self.server.tasks))
            if u.path=='/api/download':
                task_id=q.get('id',[''])[0];version=q.get('version',[''])[0];kind=q.get('kind',[''])[0]
                names={'review':('内容审校清单.md','review-checklist.md','text/markdown; charset=utf-8'),
                       'docx':('候选稿.docx','candidate.docx','application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
                       'evidence':('逐段依据.md','evidence.md','text/markdown; charset=utf-8'),
                       'reminders':('送审前提醒.md','reminders.md','text/markdown; charset=utf-8'),
                       'changes':('修改说明.md','changes.md','text/markdown; charset=utf-8')}
                if kind not in names:core.fail('DOWNLOAD','此文件不在允许下载的交付清单中。')
                _,folder=core.load_delivery(task_id,version,self.server.tasks)
                name,dl,ctype=names[kind];return self.reply((folder/name).read_bytes(),ctype=ctype,filename=dl)
            if u.path=='/api/outline':
                t,_,_=core.load_task(q.get('id',[''])[0],self.server.tasks)
                return self.reply(core.outline(t).encode(),ctype='text/markdown; charset=utf-8',filename='outline.md')
            self.reply({'ok':False,'hint':'页面不存在。'},404)
        except core.EasyError as e:self.reply(e.as_dict(),400)
        except (OSError,ValueError,KeyError,TypeError):self.reply({'ok':False,'hint':'操作未完成。请维护人员检查文件或依赖；未输出正文到日志。'},500)
    def do_POST(self):
        try:
            self.protected()
            if self.headers.get('Transfer-Encoding') or self.headers.get('Content-Type','').split(';')[0]!='application/json':core.fail('REQUEST','仅接受有长度的JSON请求。')
            try:length=int(self.headers.get('Content-Length','0'))
            except ValueError:core.fail('REQUEST','请求长度无效。')
            if not 0<length<=MAX_REQUEST:core.fail('REQUEST_SIZE','本次文件总量过大，请减少本次资料；单次请求上限12MB。')
            obj=core.json_read(self.rfile.read(length))
            if not isinstance(obj,dict):core.fail('REQUEST','请从页面提交任务，不要发送其他数据类型。')
            if self.path=='/api/extract':
                core.check_permission(obj);core.check_route(obj);result,_=core.extract_source(obj.get('file'));return self.reply({'ok':True,**result})
            if self.path=='/api/defaults':return self.reply(core.save_defaults(obj,self.server.tasks))
            if self.path=='/api/create':return self.reply(core.create_task(obj,self.server.tasks))
            self.reply({'ok':False,'hint':'操作不存在。'},404)
        except core.EasyError as e:self.reply(e.as_dict(),400)
        except (OSError,ValueError,KeyError,TypeError):self.reply({'ok':False,'hint':'任务未保存。请核对输入或联系维护人员；未输出正文到日志。'},500)

def serve(port=0,open_browser=True,tasks=core.TASKS):
    server=Server(port,tasks)
    print('基层材料工作台已启动。只在本机运行；关闭此窗口即停止。',flush=True)
    print('请勿分享这个带会话口令的本机链接：\n'+server.url,flush=True)
    if open_browser:webbrowser.open(server.url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
