"""Explicitly seal/verify/install reviewed local wheels. No implicit network or source builds."""
from __future__ import annotations
from email.parser import BytesParser
import io
import base64
import csv
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import venv
import zipfile
from local_resources import ROOT, FONT_SUFFIXES, ResourceError, fail, safe_path, read_bytes, sha, json_read, save_json, asset, json_bytes

MAX_WHEEL=150*1024*1024
MAX_BUNDLE=300*1024*1024

def _packaging():
    try:
        from packaging.utils import canonicalize_name,parse_wheel_filename
        from packaging.tags import sys_tags,parse_tag
        from packaging.requirements import Requirement
        from packaging.version import Version
        from packaging.specifiers import SpecifierSet
    except ImportError:
        try:
            from pip._vendor.packaging.utils import canonicalize_name,parse_wheel_filename
            from pip._vendor.packaging.tags import sys_tags,parse_tag
            from pip._vendor.packaging.requirements import Requirement
            from pip._vendor.packaging.version import Version
            from pip._vendor.packaging.specifiers import SpecifierSet
        except ImportError:fail('PACKAGE_READER_REQUIRED','需已有packaging或pip才能核对wheel元数据；不自动安装。')
    return canonicalize_name,parse_wheel_filename,sys_tags,parse_tag,Requirement,Version,SpecifierSet

def _member_path(name, directory=False):
    if not isinstance(name,str) or not name or any(ord(c)<32 or ord(c)==127 for c in name):
        fail('WHEEL_PATH','wheel成员路径无效。')
    value=name[:-1] if directory and name.endswith('/') else name
    rel=PurePosixPath(value)
    if (not value or rel.is_absolute() or '..' in rel.parts or '\\' in value or ':' in value
            or rel.as_posix()!=value or any(p.endswith((' ','.')) for p in rel.parts)):
        fail('WHEEL_PATH','wheel包含越界、别名路径或链接。')
    return value


def _check_record(z,parent,entries):
    """Verify all bytes/CRC and RECORD; never extract or execute a wheel."""
    record=parent+'/RECORD';signatures={record+'.jws',record+'.p7s'}
    files={i.filename:i for i in entries if not i.is_dir()}
    if files[record].file_size>4*1024*1024:fail('WHEEL_BOUNDS','RECORD超过大小限制。')
    try:
        rows=list(csv.reader(io.StringIO(z.read(record).decode('utf-8'),newline=''),strict=True))
        recorded={}
        for row in rows:
            if len(row)!=3:raise ValueError()
            name,hashfield,size=row;_member_path(name)
            if name in recorded or name not in files or name in signatures:raise ValueError()
            if name==record:
                if hashfield or size:raise ValueError()
            else:
                alg,sep,encoded=hashfield.partition('=')
                if (not sep or alg not in {'sha256','sha384','sha512','sha3_256','sha3_384','sha3_512'}
                    or not re.fullmatch(r'[A-Za-z0-9_-]+',encoded) or not re.fullmatch(r'0|[1-9][0-9]*',size)
                    or int(size)!=files[name].file_size):raise ValueError()
                if len(encoded)!=len(base64.urlsafe_b64encode(hashlib.new(alg).digest()).rstrip(b'=')):raise ValueError()
            recorded[name]=(hashfield,size)
        if set(recorded)!=(set(files)-signatures):raise ValueError()
    except ResourceError:raise
    except (ValueError,UnicodeError,csv.Error,KeyError):
        fail('WHEEL_RECORD','wheel内部RECORD缺项、重复、弱哈希或字段错误；未封装、未安装。')
    for info in entries:
        name=info.filename
        if info.file_size>MAX_WHEEL:fail('WHEEL_BOUNDS','单个解压成员过大。')
        alg=None;wanted=None
        if name in recorded and name!=record:
            alg,_,wanted=recorded[name][0].partition('=')
        digest=hashlib.new(alg) if alg else None;total=0
        # Reading to EOF checks CRC, including ignored directory/signature entries.
        with z.open(info) as stream:
            while True:
                chunk=stream.read(1024*1024)
                if not chunk:break
                total+=len(chunk)
                if total>MAX_WHEEL:fail('WHEEL_BOUNDS','成员解压大小超过限制。')
                if digest is not None:digest.update(chunk)
        if total!=info.file_size or (info.is_dir() and total):fail('WHEEL_RECORD','成员长度不正确。')
        if digest is not None:
            actual=base64.urlsafe_b64encode(digest.digest()).rstrip(b'=').decode('ascii')
            if not hmac.compare_digest(actual,wanted):
                fail('WHEEL_RECORD_HASH','wheel内部成员与RECORD哈希不符，未安装。')


def wheel_info(path):
    p=safe_path(path)
    if p.suffix!='.whl':fail('WHEEL_ONLY','只接收wheel，不接收源码包、可执行安装包或字体。')
    raw=read_bytes(p,MAX_WHEEL)
    canon,parse_filename,sys_tags,parse_tag,Requirement,Version,Spec=_packaging()
    try:
        name,version,_,tags=parse_filename(p.name)
        if not (set(tags)&set(sys_tags())):fail('WHEEL_PLATFORM','wheel与当前Python/系统/CPU不兼容，请在与部署机一致的环境准备。')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries=z.infolist();names=z.namelist()
            if len(names)>20000 or len(names)!=len(set(names)) or sum(i.file_size for i in entries)>600*1024*1024:
                fail('WHEEL_BOUNDS','wheel目录重复或超出大小限制。')
            for info in entries:
                rel=PurePosixPath(_member_path(info.filename,info.is_dir()))
                if ((info.external_attr>>16)&0o170000) not in (0,0o100000,0o040000) or info.flag_bits & 1:
                    fail('WHEEL_PATH','wheel包含越界路径或链接。')
                if rel.suffix.lower() in FONT_SUFFIXES:fail('WHEEL_FONT','此资源流程不接收或分发字体文件；请移除混入的字体包。')
            metas=[n for n in names if n.endswith('.dist-info/METADATA')]
            if len(metas)!=1:raise ValueError()
            parent=metas[0].rsplit('/',1)[0]
            if '/' in parent or parent!=f"{str(name).replace('-','_')}-{version}.dist-info":raise ValueError()
            if {n.split('/')[0] for n in names if n.split('/')[0].endswith('.dist-info')}!={parent}:raise ValueError()
            for required in (parent+'/WHEEL',parent+'/RECORD'):
                if required not in names:raise ValueError()
            mraw=z.read(metas[0])
            if len(mraw)>2*1024*1024:raise ValueError()
            meta=BytesParser().parsebytes(mraw)
            if len(meta.get_all('Name',[]))!=1 or len(meta.get_all('Version',[]))!=1:raise ValueError()
            if canon(meta['Name'] or '')!=name or Version(meta['Version'] or '')!=version:raise ValueError()
            python_req=meta.get('Requires-Python','')
            if python_req and not Spec(python_req).contains(platform.python_version(),prereleases=True):
                fail('WHEEL_PYTHON','包要求的Python版本与本机不匹配。')
            wheel=BytesParser().parsebytes(z.read(parent+'/WHEEL'))
            if len(wheel.get_all('Wheel-Version',[]))!=1:raise ValueError()
            wheel_version=wheel.get('Wheel-Version','')
            if not re.fullmatch(r'1\.[0-9]+',wheel_version):
                fail('WHEEL_VERSION','不支持此wheel格式主版本，未创建环境。')
            if len(wheel.get_all('Root-Is-Purelib',[]))!=1 or wheel.get('Root-Is-Purelib') not in ('true','false'):raise ValueError()
            declared=set()
            for tag in wheel.get_all('Tag',[]):declared |= set(parse_tag(tag))
            if declared!=set(tags):raise ValueError()
            requires=meta.get_all('Requires-Dist',[])
            for r in requires:
                req=Requirement(r)
                if req.url:fail('WHEEL_REMOTE_DEP','离线依赖声明不能包含远程URL或本地绝对路径。')
            _check_record(z,parent,entries)
            license_files=sorted(n for n in names if n.startswith(parent+'/') and ('license' in n.lower() or 'copying' in n.lower()))
            return {'file':p.name,'name':name,'version':str(version),'sha256':sha(raw),'bytes':len(raw),
                    'requires_dist':requires,'requires_python':python_req,'license_files':license_files,
                    'license_expression':meta.get('License-Expression'),
                    'tags':sorted(str(t) for t in tags),'license_reviewed_by_tool':False,
                    'wheel_version':wheel_version,'record_checked':True,
                    'format_warnings':['WHEEL_NEWER_MINOR'] if int(wheel_version.split('.')[1])>0 else []}
    except ResourceError:raise
    except Exception:fail('WHEEL_METADATA','wheel元数据不完整或与文件名不一致。')

def closure(records,root=ROOT):
    canon,_,_,_,Requirement,Version,_=_packaging()
    pins=asset('dependencies/pins.json',root)
    by={r['name']:r for r in records}
    if len(by)!=len(records):fail('WHEEL_DUPLICATE','同一包只允许一个经过选择的兼容wheel。')
    for n,v in pins['direct'].items():
        record=by.get(canon(n))
        if not record or record['version']!=v:fail('WHEEL_DIRECT_PIN','缺少固定核心依赖或版本不匹配。')
    queue=[(canon(n),set()) for n in pins['direct']];seen={};used=set()
    while queue:
        name,extras=queue.pop(0)
        previous=seen.get(name)
        if previous is not None and extras<=previous:continue
        extras=extras|(previous or set());seen[name]=extras
        rec=by[name];used.add(name)
        for spec in rec['requires_dist']:
            req=Requirement(spec)
            if req.marker and not any(req.marker.evaluate({'extra':e}) for e in extras|{''}):continue
            child=canon(req.name)
            if child not in by or (req.specifier and not req.specifier.contains(by[child]['version'],prereleases=True)):
                fail('WHEEL_DEPENDENCY','离线包缺少传递依赖或版本不满足要求；不会回退联网。')
            queue.append((child,set(req.extras)))
    if set(by)!=used:fail('WHEEL_UNSELECTED','目录混入本任务不需要的wheel；请使用独立且最小的依赖目录。')
    tested={canon(k):v for k,v in pins['tested_environment_closure'].items()}
    for name in used:
        if name in tested and by[name]['version']!=tested[name]:fail('WHEEL_TESTED_PIN','依赖版本不同于本项目回归基线，请先另行验证，不静默更新。')
    return used

def target():return {'python':list(sys.version_info[:2]),'implementation':platform.python_implementation(),'system':platform.system(),'machine':platform.machine()}

def lock_text(records):
    return '# Reviewed local wheel bundle; every dependency pinned and hashed.\n'+''.join(
        f"{r['name']}=={r['version']} --hash=sha256:{r['sha256']}\n" for r in sorted(records,key=lambda r:r['name']))

def seal(wheelhouse,output,ack_reviewed=False,root=ROOT):
    if ack_reviewed is not True:fail('PACKAGE_REVIEW_REQUIRED','须由维护人员审阅包来源和许可证后显式确认；哈希不是安全认证。')
    folder=safe_path(wheelhouse);out=safe_path(output)
    if not folder.is_dir():fail('WHEELHOUSE_MISSING','离线wheel目录不存在。')
    if out.exists():fail('RESOURCE_EXISTS','离线资源输出目录已存在，不覆盖。')
    files=sorted(folder.iterdir())
    if not files or len(files)>100 or any(not p.is_file() or p.suffix!='.whl' for p in files):fail('WHEELHOUSE_CONTENT','准备目录应只包含完整、已审阅的wheel，最多100个。')
    records=[wheel_info(p) for p in files]
    if sum(r['bytes'] for r in records)>MAX_BUNDLE:fail('WHEEL_BOUNDS','依赖资源超过总大小限制。')
    closure(records,root)
    content={p.name:read_bytes(p,MAX_WHEEL) for p in files}
    if any(sha(content[r['file']])!=r['sha256'] for r in records):fail('WHEEL_CHANGED','封装期间原wheel变化，未建立离线包。')
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.resource-bundle-') as t:
        tmp=Path(t);(tmp/'wheels').mkdir()
        for name,raw in content.items():(tmp/'wheels'/name).write_bytes(raw)
        (tmp/'requirements.lock').write_text(lock_text(records),encoding='utf-8')
        save_json(tmp/'bundle.json',{'schema':'offline-deps/1','target':target(),'records':records,
            'requirements_sha256':sha((tmp/'requirements.lock').read_bytes()),'reviewed_by_operator':True,
            'source_authenticity_verified':False,'font_files_included':False})
        # Refuse pre-existing destinations, including races; mkdir is no-clobber.
        try:out.mkdir(mode=0o700)
        except FileExistsError:fail('RESOURCE_EXISTS','输出目录在封装期间已存在。')
        for p in tmp.iterdir():shutil.move(str(p),str(out/p.name))
    return {'ok':True,'directory':str(out),'wheels':len(records),'network_used':False,'installed':False}

def verify(bundle,root=ROOT):
    b=safe_path(bundle);manifest_bytes=read_bytes(b/'bundle.json');m=json_bytes(manifest_bytes)
    if not isinstance(m,dict) or m.get('schema')!='offline-deps/1' or m.get('target')!=target():fail('BUNDLE_TARGET','离线包目标不匹配当前Python、系统或CPU。')
    if m.get('reviewed_by_operator') is not True or m.get('source_authenticity_verified') is not False or m.get('font_files_included') is not False:
        fail('BUNDLE_CLAIM','离线包审阅声明无效；工具不能认证发布者身份。')
    records=m.get('records')
    if not isinstance(records,list) or not 1<=len(records)<=100:fail('BUNDLE_RECORDS','离线包清单无效。')
    if {p.name for p in b.iterdir()}!={'bundle.json','requirements.lock','wheels'}:fail('BUNDLE_EXTRA','离线包有未登记文件，停止安装。')
    wheels=safe_path(b/'wheels')
    if not wheels.is_dir():fail('WHEELHOUSE_MISSING','离线包wheel目录不可用。')
    try:
        names=[r['file'] for r in records]
        if len(names)!=len(set(names)) or any(not isinstance(n,str) or Path(n).name!=n or '/' in n or '\\' in n for n in names):raise ValueError()
        if {p.name for p in wheels.iterdir()}!=set(names):fail('BUNDLE_EXTRA','wheel内容与清单不一致。')
        actual=[wheel_info(wheels/n) for n in names]
        if actual!=records:fail('BUNDLE_CHANGED','wheel内容或记录发生变化，重新审阅后建立新包。')
        if sum(r['bytes'] for r in actual)>MAX_BUNDLE:fail('WHEEL_BOUNDS','依赖资源超过总大小限制。')
        closure(actual,root)
        lock=read_bytes(b/'requirements.lock')
        if sha(lock)!=m['requirements_sha256'] or lock.decode('utf-8')!=lock_text(actual):fail('BUNDLE_LOCK','锁定清单不由这些wheel唯一推导。')
    except ResourceError:raise
    except (KeyError,TypeError,ValueError,UnicodeError):fail('BUNDLE_RECORDS','离线包清单字段不合法。')
    return {'ok':True,'wheels':len(records),'records':records,'network_used':False,'target':target(),'publisher_authenticated':False,
            'snapshot':{'bundle.json':sha(manifest_bytes),'requirements.lock':sha(lock),
                        **{'wheels/'+r['file']:r['sha256'] for r in actual}}}

def download_plan(wheelhouse,root=ROOT):
    p=safe_path(wheelhouse)
    return {'ok':True,'executed':False,'may_use_network_when_run':True,'target':target(),
      'command':[sys.executable,'-m','pip','download','--only-binary=:all:','--dest',str(p),'-r',str(root/'resources/dependencies/requirements-tested.txt')],
      'note':'只打印命令。在获准网络且与部署机匹配的系统/Python中运行；没有下载成功就没有内置wheel。'}

def install(bundle,ack_install=False,root=ROOT):
    b=safe_path(bundle);validated=verify(b,root)
    dest=safe_path(root/'.venv')
    if ack_install is not True:
        fail('INSTALL_CONFIRM_REQUIRED','安装第三方代码需要显式--ack-install；未创建环境。')
    if dest.exists():fail('VENV_EXISTS','项目已有.venv，不覆盖；请维护人员先备份并确认迁移方案。')
    local=safe_path(root/'.local-resources');local.mkdir(exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(dir=local,prefix='install-') as td:
        staged=Path(td)/'bundle';staged.mkdir();(staged/'wheels').mkdir()
        # Copy ONLY the initially verified bytes; later self-consistent bundles are not approval.
        for name,expected in validated['snapshot'].items():
            raw=read_bytes(b/name,MAX_WHEEL if name.startswith('wheels/') else 2*1024*1024)
            if sha(raw)!=expected:fail('BUNDLE_CHANGED','复制期间离线包发生变化，未创建环境。请重新审阅。')
            (staged/name).write_bytes(raw)
        staged_check=verify(staged,root)
        if staged_check['snapshot']!=validated['snapshot'] or staged_check['records']!=validated['records']:
            fail('BUNDLE_CHANGED','暂存内容与首次核验不一致，未创建环境。')
        # Reserve own empty directory; never clear a pre-existing environment.
        try:dest.mkdir(mode=0o700)
        except FileExistsError:fail('VENV_EXISTS','安装前环境目录已经建立，停止以免覆盖。')
        venv.EnvBuilder(with_pip=True,clear=False).create(dest)
        exe=dest/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
        cmd=[str(exe),'-m','pip','--isolated','install','--disable-pip-version-check','--no-index','--no-cache-dir',
             '--only-binary=:all:','--require-hashes','--find-links',str(staged/'wheels'),'-r',str(staged/'requirements.lock')]
        env={k:v for k,v in os.environ.items() if not k.startswith('PIP_') and k not in ('PYTHONPATH','PYTHONHOME')}
        env['PIP_CONFIG_FILE']=os.devnull
        run=subprocess.run(cmd,cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=300,check=False)
        # Package diagnostics only; no task content or user font paths.
        (local/'last-deps-install.log').write_text(run.stdout,encoding='utf-8')
        if run.returncode:fail('OFFLINE_INSTALL_FAILED','离线安装未完成；保留.venv和维护日志，不联网补包。')
        if verify(staged,root)['snapshot']!=validated['snapshot']:
            fail('BUNDLE_CHANGED','安装期间暂存文件变化，未记录成功；保留环境供维护人员检查。')
        save_json(local/'last-deps-install.json',{'schema':'offline-install-evidence/1',
            'target':validated['target'],'snapshot':validated['snapshot'],
            'installed_to':'.venv','network_used':False,'publisher_authenticated':False},replace=True)
    return {'ok':True,'installed_to':'.venv','wheels':validated['wheels'],'network_used':False,'fonts_installed':False}
