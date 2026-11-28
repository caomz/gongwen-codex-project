"""Local resource inventory. Read metadata, never install/copy/upload font binaries."""
from __future__ import annotations
import hashlib
import copy
from functools import lru_cache
import re
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FONT_SUFFIXES = {'.ttf', '.otf', '.ttc', '.otc', '.woff', '.woff2', '.eot', '.pfb', '.pfa'}
MAX_FONT = 64 * 1024 * 1024

class ResourceError(ValueError):
    def __init__(self, code, hint):
        self.code, self.hint = code, hint
        super().__init__(code)
    def result(self):
        return {'ok':False,'code':self.code,'hint':self.hint}

def fail(code, hint):
    raise ResourceError(code, hint)

def safe_path(path):
    p = Path(path).expanduser().absolute()
    if any(x.is_symlink() for x in (p, *p.parents)):
        fail('RESOURCE_SYMLINK', '资源路径含符号链接；请明确提供原文件路径。')
    return p

def read_bytes(path, limit=2*1024*1024):
    p=safe_path(path)
    if not p.is_file() or p.stat().st_size > limit:
        fail('RESOURCE_FILE', '资源不存在、不是普通文件或超过大小限制。')
    with p.open('rb') as f: raw=f.read(limit+1)
    if len(raw)>limit: fail('RESOURCE_SIZE','资源超过大小限制。')
    return raw

def sha(raw): return hashlib.sha256(raw).hexdigest()

def json_bytes(raw):
    try:
        def pairs(values):
            d={}
            for k,v in values:
                if k in d: raise ValueError()
                d[k]=v
            return d
        return json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError,UnicodeError,RecursionError):
        fail('RESOURCE_JSON','资源JSON必须是合法UTF-8，不得重复键或含异常数值。')

def json_read(path):
    return json_bytes(read_bytes(path))

def save_json(path, data, replace=False):
    p=safe_path(path)
    raw=(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')
    if p.exists() and not replace:fail('RESOURCE_EXISTS','目标已经存在；不会覆盖旧配置或证据。')
    p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile(dir=p.parent,prefix='.resource-',delete=False) as f:
        tmp=Path(f.name);f.write(raw);f.flush();os.fsync(f.fileno())
    try:
        if replace:os.replace(tmp,p)
        else:
            # Atomic no-clobber publication, including concurrent calls.
            try:os.link(tmp,p)
            except FileExistsError:fail('RESOURCE_EXISTS','目标在写入期间已建立，未覆盖。')
    finally:
        tmp.unlink(missing_ok=True)

# Versioned core contract, independent of the editable catalog. No user-vault scan.
REQUIRED_RESOURCES = frozenset(('README.md', 'SOURCE_REVIEW.md', 'dependencies/README.md', 'dependencies/pins.json', 'dependencies/requirements-tested.txt', 'fonts/README.md', 'fonts/attachment-inventory.json', 'fonts/profiles.json', 'layout/general-reference.json', 'licenses/official-doc-writer-MIT.txt', 'source-inventory.json', 'writing/elements.json', 'writing/genre-hints.json'))

def _catalog_snapshot(root=ROOT):
    cat=json_read(root/'resources/catalog.json')
    if not isinstance(cat,dict) or cat.get('schema')!='project-resources/1' or not isinstance(cat.get('files'),list):
        fail('RESOURCE_CATALOG','资源登记格式不正确。')
    issues=[];seen=set();content={}
    for entry in cat['files']:
        if not isinstance(entry,dict):
            issues.append({'code':'RESOURCE_RECORD_INVALID'});continue
        try:
            name=entry['path']
            if not isinstance(name,str):raise ValueError()
            rel=PurePosixPath(name)
            if (name in seen or name not in REQUIRED_RESOURCES or rel.as_posix()!=name
                or not re.fullmatch(r'[a-f0-9]{64}',entry.get('sha256',''))):raise ValueError()
            seen.add(name)
            raw=read_bytes(root/'resources'/name,4*1024*1024)
            if sha(raw)!=entry['sha256']:issues.append({'code':'RESOURCE_CHANGED','path':name})
            else:content[name]=raw
        except ResourceError:issues.append({'code':'RESOURCE_UNAVAILABLE','path':entry.get('path','?')})
        except (ValueError,TypeError,KeyError,OSError):issues.append({'code':'RESOURCE_RECORD_INVALID'})
    for name in sorted(REQUIRED_RESOURCES-seen):
        issues.append({'code':'RESOURCE_REQUIRED_MISSING','path':name})
    return ({'ok':not issues,'files_checked':len(seen),'issues':issues,'fonts_distributed':False,
             'runtime_wheels_distributed':False,'business_data_scanned':False},content)

def catalog_check(root=ROOT):
    return _catalog_snapshot(root)[0]

def asset(relative,root=ROOT):
    if not isinstance(relative,str) or relative not in REQUIRED_RESOURCES:
        fail('RESOURCE_UNREGISTERED','只允许读取本版本明确登记的公共资源。')
    result,content=_catalog_snapshot(root)
    if not result['ok']:fail('RESOURCE_CHANGED','内置资源与发行清单不同；请维护人员核对，不自动重算清单。')
    # Decode the exact checked bytes: do not reopen the file after hashing.
    return json_bytes(content[relative])

@lru_cache(maxsize=4)
def _font_metadata(raw):
    try:
        from fontTools.ttLib import TTFont, TTCollection
    except ImportError:fail('FONTTOOLS_REQUIRED','字体内部检查需要已锁定的fonttools；未自动安装。')
    obj=None
    try:
        obj=TTCollection(io.BytesIO(raw),lazy=True) if raw[:4]==b'ttcf' else TTFont(io.BytesIO(raw),lazy=True)
        fonts=obj.fonts if hasattr(obj,'fonts') else [obj]
        if len(fonts)>32:raise ValueError()
        faces=[]
        for i,font in enumerate(fonts):
            names=tuple(sorted({r.toUnicode() for r in font['name'].names if r.nameID in (1,16)}))
            if not names or any(not n or len(n)>200 or any(ord(c)<32 for c in n) for n in names):raise ValueError()
            cmap=font.getBestCmap() or {}
            covered=frozenset(cp for cp,glyph in cmap.items() if glyph and glyph!='.notdef' and font.getGlyphID(glyph)!=0)
            faces.append((i,names,getattr(font.get('OS/2'),'fsType',None),covered))
        return tuple(faces)
    except ResourceError:raise
    except Exception:fail('FONT_UNREADABLE','字库结构无法可靠读取，不按文件名猜测字体，不修改原件。')
    finally:
        if obj is not None:obj.close()

def inspect_font(path, sample=''):
    p=safe_path(path)
    if p.suffix.lower() not in {'.ttf','.otf','.ttc','.otc'}:
        fail('FONT_FORMAT','仅检查本机TTF/OTF/TTC/OTC文件，不解压字体包或转换格式。')
    if not isinstance(sample,str) or len(sample)>50000 or '\x00' in sample:
        fail('FONT_SAMPLE','待检查文字无效或超过50000字符。')
    raw=read_bytes(p,MAX_FONT);wanted={ord(c) for c in sample if not c.isspace()};faces=[]
    for i,names,fs_type,covered in _font_metadata(raw):
        missing=sorted(wanted-covered)
        faces.append({'index':i,'family_names':list(names),'fsType':fs_type,
                      'sample_codepoints':len(wanted),'missing_codepoints':[f'U+{c:04X}' for c in missing],
                      'sample_covered':not missing})
    return {'ok':True,'file_name':p.name,'file_sha256':sha(raw),'size':len(raw),'faces':faces,
            'read_only':True,'font_copied':False,'font_installed':False,
            'license_verified':False,'application_render_verified':False}

def system_inventory():
    """Read installed-name/file inventory; this is not an application rendering test."""
    rows=[]
    if shutil.which('fc-list'):
        try:
            p=subprocess.run(['fc-list','--format=%{file}\t%{family}\n'],capture_output=True,text=True,
                             timeout=30,check=True)
            for line in p.stdout.splitlines():
                name,sep,families=line.partition('\t')
                if sep and name and families:
                    rows.append({'path':name,'families':[f.strip() for f in families.split(',') if f.strip()]})
            return rows,'fontconfig file/family inventory; renderer not verified'
        except (OSError,subprocess.SubprocessError,UnicodeError):pass
    system=platform.system()
    if system=='Windows':roots=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts',Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'Microsoft/Windows/Fonts']
    elif system=='Darwin':roots=[Path('/System/Library/Fonts'),Path('/Library/Fonts'),Path.home()/'Library/Fonts']
    else:roots=[Path('/usr/share/fonts'),Path('/usr/local/share/fonts'),Path.home()/'.fonts',Path.home()/'.local/share/fonts']
    for root in roots:
        if not root.is_dir():continue
        for p in root.rglob('*'):
            if len(rows)>2048:fail('FONT_INVENTORY_LIMIT','系统字库数量超出检查范围，请维护人员使用指定文件检查。')
            if p.suffix.lower() not in {'.ttf','.otf','.ttc','.otc'} or not p.is_file():continue
            try:info=inspect_font(p)
            except (ResourceError,OSError):continue
            rows.append({'path':str(p),'families':sorted({n for f in info['faces'] for n in f['family_names']})})
    return rows,'standard OS font folders; activation/renderer not verified'

def registry(root=ROOT):
    p=root/'.local-resources/fonts.json'
    if not p.exists():return {'schema':'local-font-links/1','bindings':{}}
    obj=json_read(p)
    if not isinstance(obj,dict) or obj.get('schema')!='local-font-links/1' or not isinstance(obj.get('bindings'),dict):
        fail('FONT_REGISTRY','本机字体登记格式错误，请维护人员核对。')
    allowed={'title','body','heading1','heading2','page','preview'}
    if not set(obj['bindings'])<=allowed:fail('FONT_REGISTRY','本机登记包含未知字体角色。')
    for link in obj['bindings'].values():
        if (not isinstance(link,dict) or not isinstance(link.get('path'),str) or not link.get('path')
            or not isinstance(link.get('family'),str) or not link.get('family')
            or type(link.get('face_index')) is not int or not 0<=link['face_index']<32
            or not isinstance(link.get('sha256'),str) or not re.fullmatch('[a-f0-9]{64}',link['sha256'])
            or link.get('authorized_by_operator') is not True or link.get('identity_verified') is not False):
            fail('FONT_REGISTRY','本机字体登记不完整，不允许静默回退。')
        aliases=link.get('family_aliases',[link['family']])
        if not isinstance(aliases,list) or not 1<=len(aliases)<=100 or any(not isinstance(n,str) or not n or len(n)>200 for n in aliases) or link['family'] not in aliases:
            fail('FONT_REGISTRY','本机字体名称登记无效，不允许静默回退。')
    return obj

def _name_eq(a,b):return a.casefold()==b.casefold()

def installed_match(info,family,inventory):
    # Compare source bytes, not just filenames or a possibly substituted font match.
    for record in inventory:
        if not any(_name_eq(family,x) for x in record['families']):continue
        try:
            if sha(read_bytes(record['path'],MAX_FONT))==info['file_sha256']:return True
        except (ResourceError,OSError):continue
    return False

def bind_font(role,path,family,face_index=0,ack_license=False,replace=False,root=ROOT):
    profiles=asset('fonts/profiles.json',root)
    if role not in profiles['roles']:fail('FONT_ROLE','未知字体角色。')
    if ack_license is not True:fail('FONT_AUTHORIZATION','登记前需由实际操作者确认在当前机器与用途下具有适用使用许可。')
    if type(face_index) is not int or face_index<0:fail('FONT_FACE','字面序号不正确。')
    info=inspect_font(path,profiles['default_sample'])
    if face_index>=len(info['faces']):fail('FONT_FACE','集合中不存在此字面。')
    face=info['faces'][face_index]
    if family not in face['family_names']:fail('FONT_FAMILY','填写的family与文件内部名称不一致，不能按文件名替代。')
    if not face['sample_covered']:fail('FONT_GLYPHS','所选字面未覆盖基础中文检查样本，请选用合适字库。')
    p=root/'.local-resources/fonts.json';obj=registry(root)
    if role in obj['bindings'] and not replace:fail('FONT_BINDING_EXISTS','该角色已有登记；核对后使用--replace明确替换本机引用。')
    obj['bindings'][role]={'path':str(safe_path(path)),'family':family,'face_index':face_index,
       'sha256':info['file_sha256'],'authorized_by_operator':True,'identity_verified':False,
       'family_aliases':face['family_names']}
    save_json(p,obj,replace=p.exists())
    rows,method=system_inventory()
    active=installed_match(info,family,rows)
    return {'ok':True,'role':role,'family':family,'local_reference_saved':True,'system_file_identified':active,
            'technical_status':'可进行目标软件预览验收' if active else '已登记，系统尚未识别此文件；请维护人员按许可另行安装后再检查',
            'font_copied':False,'font_installed':False,'license_verified':False,'method':method}

def font_check(profile='preview',family=None,sample=None,root=ROOT, *, _inventory=None):
    profiles=asset('fonts/profiles.json',root);obj=registry(root)
    if family is not None and (not isinstance(family,str) or not family or len(family)>200):
        fail('FONT_FAMILY','字体名称不正确。')
    if profile not in ('preview','general-reference'):fail('FONT_PROFILE','未知字体检查配置。')
    sample=profiles['default_sample'] if sample is None else sample
    rows,method=system_inventory() if _inventory is None else _inventory;roles=['preview'] if profile=='preview' else ['title','body','heading1','heading2','page']
    outputs={}
    for role in roles:
        chosen=family if profile=='preview' else None
        link=obj['bindings'].get(role)
        if chosen and link:
            if not isinstance(link,dict):fail('FONT_REGISTRY','本机字体登记格式错误。')
            aliases=link.get('family_aliases',[link.get('family','')])
            if not isinstance(aliases,list) or any(not isinstance(x,str) for x in aliases):fail('FONT_REGISTRY','字体名称登记无效。')
            # Legacy bindings lack aliases; read if possible, but still protect their declared name.
            if 'family_aliases' not in link:
                try:aliases+=inspect_font(link['path'])['faces'][link['face_index']]['family_names']
                except (ResourceError,OSError,KeyError,TypeError,IndexError):pass
            if not any(_name_eq(chosen,n) for n in [link.get('family',''),*aliases]):link=None
        item={'available':False,'operator_authorization':False,'reason':'FONT_MISSING'}
        if link:
            try:
                if not isinstance(link,dict) or link.get('authorized_by_operator') is not True or link.get('identity_verified') is not False:
                    raise ValueError()
                info=inspect_font(link['path'],sample)
                i=link['face_index'];f=link['family']
                if type(i) is not int or i<0 or i>=len(info['faces']):raise ValueError()
                if info['file_sha256']!=link['sha256']:fail('FONT_CHANGED','已登记字体内容变化，需重新核对，不能沿用旧许可声明。')
                if f not in info['faces'][i]['family_names'] or (chosen and not any(_name_eq(chosen,n) for n in info['faces'][i]['family_names'])):raise ValueError()
                active=installed_match(info,f,rows);cover=info['faces'][i]['sample_covered']
                item={'available':active and cover,'family':chosen or f,'file_sha256':info['file_sha256'],'face_index':i,
                    'selection':'explicit-binding','binding_sha256':sha(json.dumps(link,sort_keys=True,ensure_ascii=False).encode()),
                    'operator_authorization':True,'system_file_identified':active,'sample_covered':cover,
                    'missing_codepoints':info['faces'][i]['missing_codepoints'],
                    'reason':None if active and cover else ('FONT_NOT_SYSTEM_ACTIVE' if not active else 'FONT_GLYPHS')}
            except ResourceError as exc:item['reason']=exc.code
            except (ValueError,TypeError,KeyError,IndexError):item['reason']='FONT_REGISTRY'
        else:
            names=[chosen] if chosen else profiles['roles'][role]
            for name in names:
                for row in rows:
                    if not any(_name_eq(name,f) for f in row['families']):continue
                    try:
                        info=inspect_font(row['path'],sample)
                        face=next((f for f in info['faces'] if any(_name_eq(name,x) for x in f['family_names'])),None)
                        if face is None:continue
                        item={'available':face['sample_covered'],'family':name,'file_sha256':info['file_sha256'],
                             'face_index':face['index'],'selection':'system-inventory','binding_sha256':None,'operator_authorization':False,'system_file_identified':True,
                             'sample_covered':face['sample_covered'],'missing_codepoints':face['missing_codepoints'],
                             'reason':None if face['sample_covered'] else 'FONT_GLYPHS'}
                        break
                    except (ResourceError,OSError):continue
                if item.get('family'):break
        outputs[role]=item
    ready=all(x['available'] for x in outputs.values())
    return {'ok':ready,'profile':profile,'fonts':outputs,'method':method,'read_only':True,
            'document_fonts':{k:v['family'] for k,v in outputs.items() if v['available']},
            'authorization_declared':all(x['operator_authorization'] for x in outputs.values()),
            'application_render_verified':False,'full_compliance_certified':False,
            'note':'ok只代表当前样本与系统文件检查；未确认的授权、实际应用命中和最终正文字符仍须核对。'}

def configured_preview_families(root=ROOT):
    try:
        if 'preview' not in registry(root)['bindings']:return []
        result=font_check(root=root)
        item=result['fonts']['preview']
        return [item['family']] if item['available'] and item['operator_authorization'] else []
    except (ResourceError,OSError):return []


def preview_families(root=ROOT):
    """One resolver for UI and submission; invalid explicit aliases never fall back."""
    profiles=asset('fonts/profiles.json',root);reg=registry(root);inventory=system_inventory()
    names=list(profiles['roles']['preview'])+['Microsoft YaHei','微软雅黑']
    link=reg['bindings'].get('preview')
    if isinstance(link,dict) and isinstance(link.get('family'),str):names.append(link['family'])
    result=[];seen=set()
    for name in names:
        if name.casefold() in seen:continue
        seen.add(name.casefold())
        check=font_check(family=name,root=root,_inventory=inventory)
        if check['ok']:result.append(name)
    return result

def preview_text_evidence(family,sample,root=ROOT):
    """Read actual selected face and actual generated text; never return source text or paths."""
    result=font_check(family=family,sample=sample,root=root)
    item=result['fonts']['preview']
    if not result['ok']:
        reason=item.get('reason') or 'FONT_MISSING'
        hint=('所选字面缺少本次标题、正文或页码用字，未生成候选稿。请维护人员选择完整覆盖的获准字体；不要改字绕过。'
              if reason=='FONT_GLYPHS' else '所选字体文件不可用或绑定已变化，未生成候选稿。请维护人员核对本机字体。')
        fail(reason,hint)
    return {'schema':'preview-font-evidence/1','family':family,'file_sha256':item['file_sha256'],
            'face_index':item['face_index'],'selection':item['selection'],'binding_sha256':item['binding_sha256'],
            'text_sha256':sha(sample.encode('utf-8')),'codepoints_checked':len({ord(c) for c in sample if not c.isspace()}),
            'sample_covered':True,'missing_codepoints':[], 'system_file_identified':True,
            'operator_authorization':item['operator_authorization'],'method':result['method'],
            'license_verified':False,'application_render_verified':False,'full_compliance_certified':False}
