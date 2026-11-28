#!/usr/bin/env python3
"""Read explicitly selected Obsidian notes; export immutable-by-convention input snapshots.
No network, auto-discovery, model calls, approval, note edits, or executable plugins.
Local hashes are integrity evidence, not authentication, encryption or authorization.
"""
from __future__ import annotations
import argparse
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
from typing import Any

VERSION = '0.1.1'
TARGET_CLUSTER = '0.2.0-alpha.2'
SYSTEM = Path(__file__).resolve().parents[1]
MAX_FILE = 2_000_000
MAX_TOTAL = 20_000_000
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$')
HEX = re.compile(r'^[a-f0-9]{64}$')
DIRECTORIES = {'profile': {'01_单位'}, 'source': {'02_来源'}, 'fact': {'03_事实'},
               'rule': {'04_口径','05_偏好','11_规范'}, 'delivery_spec': {'11_规范'},
               'task': {'07_任务'}, 'pending': {'12_待核'}}

class KBError(ValueError):
    """Only fixed codes are returned to callers; no note content in error logs."""

def fail(code: str):
    raise KBError(code)

def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def json_bytes(data: Any) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode('utf-8')

def required_text(data: dict, key: str, limit: int = 2000) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value)>limit or '{{' in value:
        fail('REQUIRED_TEXT')
    return value

def identifier(data: dict, key: str) -> str:
    value = required_text(data,key,80)
    if not ID.fullmatch(value): fail('INVALID_ID')
    return value

def boolean(data: dict,key: str) -> bool:
    value=data.get(key)
    if type(value) is not bool: fail('BOOLEAN_REQUIRED')
    return value

def integer(data: dict,key: str,lo: int,hi: int) -> int:
    value=data.get(key)
    if type(value) is not int or not lo<=value<=hi: fail('INTEGER_RANGE')
    return value

def dates(data: dict,first: str,last: str) -> tuple[str,str]:
    a,b=required_text(data,first,10),required_text(data,last,10)
    try:
        if date.fromisoformat(a).isoformat()!=a or date.fromisoformat(b).isoformat()!=b or a>b:
            fail('INVALID_PERIOD')
    except ValueError:
        fail('INVALID_PERIOD')
    return a,b

def strings(data: dict,key: str,minimum: int=0,maximum: int=500) -> list[str]:
    value=data.get(key)
    if not isinstance(value,list) or not minimum<=len(value)<=maximum or any(not isinstance(x,str) or not x.strip() for x in value):
        fail('LIST_REQUIRED')
    if len(set(value))!=len(value):fail('DUPLICATE_REFERENCE')
    return value

def relative_name(value: str, note: bool=False) -> str:
    if not isinstance(value,str): fail('INVALID_PATH')
    if value.startswith('[[') and value.endswith(']]'):
        value=value[2:-2]
    if not value or any(c in value for c in ('\\',':','\x00','|','#','[',']')):
        fail('UNSAFE_PATH')
    parts=value.split('/')
    if len(parts)<2 or any(p in ('','.','..') or p.startswith('.') for p in parts):fail('UNSAFE_PATH')
    if PurePosixPath(value).is_absolute():fail('UNSAFE_PATH')
    if note and not value.endswith('.md'):value+='.md'
    if note and Path(value).suffix!='.md':fail('NOTE_EXTENSION')
    return value

class Store:
    def __init__(self,root: str | Path):
        raw=Path(root).expanduser().absolute()
        if raw.is_symlink() or not raw.is_dir():fail('VAULT_DIRECTORY_REQUIRED')
        self.root=raw.resolve()
        self.snapshots: dict[str,bytes]={}
        self.total=0
    def path(self,name: str) -> Path:
        name=relative_name(name)
        p=self.root
        for component in name.split('/'):
            p=p/component
            if p.is_symlink():fail('SYMLINK_REJECTED')
        if not p.resolve().is_relative_to(self.root):fail('PATH_ESCAPE')
        return p
    def read(self,name: str) -> bytes:
        name=relative_name(name)
        if name in self.snapshots:return self.snapshots[name]
        p=self.path(name)
        try:
            fd=os.open(p,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
            with os.fdopen(fd,'rb') as f:
                st=os.fstat(f.fileno())
                if not stat.S_ISREG(st.st_mode) or st.st_size>MAX_FILE:fail('FILE_LIMIT')
                raw=f.read(MAX_FILE+1)
        except OSError:fail('INPUT_UNAVAILABLE')
        if len(raw)>MAX_FILE:fail('FILE_LIMIT')
        self.total+=len(raw)
        if self.total>MAX_TOTAL:fail('SELECTION_LIMIT')
        self.snapshots[name]=raw
        return raw
    def unchanged(self):
        for name,raw in self.snapshots.items():
            p=self.path(name)
            try:
                if p.stat().st_size!=len(raw) or digest(p.read_bytes())!=digest(raw):fail('INPUT_CHANGED')
            except OSError:fail('INPUT_CHANGED')

# Imports stay lazy so "--help" works before installation.
def parse_note(raw: bytes) -> tuple[dict,str]:
    try:
        import yaml
        from yaml.tokens import AliasToken, AnchorToken, TagToken
    except ImportError:fail('MISSING_PYYAML')
    try:text=raw.decode('utf-8-sig')
    except UnicodeError:fail('UTF8_REQUIRED')
    match=re.match(r'\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)',text,re.S)
    if not match or len(match.group(1))>65536:fail('FRONTMATTER_REQUIRED')
    class UniqueLoader(yaml.SafeLoader):pass
    def mapping(loader,node,deep=False):
        out={}
        for key_node,value_node in node.value:
            key=loader.construct_object(key_node,deep=deep)
            if not isinstance(key,str) or key in out:fail('DUPLICATE_OR_INVALID_PROPERTY')
            out[key]=loader.construct_object(value_node,deep=deep)
        return out
    UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,mapping)
    try:
        for token in yaml.scan(match.group(1)):
            if isinstance(token,(AliasToken,AnchorToken,TagToken)):fail('YAML_FEATURE_REJECTED')
        props=yaml.load(match.group(1),Loader=UniqueLoader)
    except KBError:raise
    except yaml.YAMLError:fail('INVALID_YAML')
    if not isinstance(props,dict):fail('PROPERTY_OBJECT_REQUIRED')
    for k,v in list(props.items()):
        if isinstance(v,datetime):props[k]=v.isoformat()
        elif isinstance(v,date):props[k]=v.isoformat()
        elif isinstance(v,dict) or (isinstance(v,list) and any(isinstance(x,(list,dict)) for x in v)):
            fail('FLAT_PROPERTIES_REQUIRED')
    return props,text[match.end():]

def section(body: str,title: str) -> str:
    matches=list(re.finditer(r'^## '+re.escape(title)+r'\s*\r?$',body,re.M))
    if len(matches)!=1:fail('SECTION_MISSING_OR_DUPLICATE')
    start=matches[0].end()
    end=re.search(r'^## ',body[start:],re.M)
    result=body[start:start+end.start() if end else len(body)].strip('\r\n')
    if not result.strip():fail('EMPTY_SECTION')
    return result

def quote_section(body: str) -> str:
    text=section(body,'原文摘录')
    m=re.fullmatch(r'```text\r?\n(.*?)\r?\n```',text,re.S)
    if not m or not m.group(1):fail('QUOTE_BLOCK_REQUIRED')
    return m.group(1)

def validate_schema(name: str,value: dict):
    try:from jsonschema import Draft202012Validator,FormatChecker
    except ImportError:fail('MISSING_JSONSCHEMA')
    schema=json.loads((SYSTEM/'schemas'/f'outcome-{name}.schema.json').read_text(encoding='utf-8'))
    if not Draft202012Validator(schema,format_checker=FormatChecker()).is_valid(value):fail('OUTPUT_SCHEMA_'+name.upper())

class Selection:
    def __init__(self,vault: str | Path,task: str,allow_demo: bool=False):
        self.store=Store(vault)
        self.task_path=relative_name(task,note=True)
        self.demo=self.task_path.startswith('80_合成演示/')
        if self.demo and not allow_demo:fail('DEMO_REQUIRES_EXPLICIT_FLAG')
        self.scope='80_合成演示/' if self.demo else ''
        self.notes: dict[str,tuple[dict,str]]={}
        self.profile_id: str | None=None
        self.org_id: str | None=None
        self.task,self.task_body=self.load(self.task_path,'task')
        self.profile_id=identifier(self.task,'profile_id');self.org_id=identifier(self.task,'org_id')
    def load(self,path: str,kind: str) -> tuple[dict,str]:
        name=relative_name(path,note=True)
        if name.startswith('80_合成演示/') != self.demo:fail('DEMO_REAL_MIX')
        stripped=name[len(self.scope):]
        if stripped.split('/')[0] not in DIRECTORIES[kind]:fail('NOTE_FOLDER_MISMATCH')
        if name not in self.notes:self.notes[name]=parse_note(self.store.read(name))
        data,body=self.notes[name]
        if data.get('kb_schema')!='1.0' or data.get('type')!=kind:fail('NOTE_TYPE_OR_VERSION')
        identifier(data,'id')
        if boolean(data,'demo')!=self.demo:fail('DEMO_REAL_MIX')
        if self.profile_id is not None and (data.get('profile_id')!=self.profile_id or data.get('org_id')!=self.org_id):fail('PROFILE_SCOPE_MISMATCH')
        return data,body
    def group(self,key: str,kind: str,minimum: int=0,maximum: int=500):
        refs=strings(self.task,key,minimum,maximum)
        pairs=[];names=set();ids=set()
        for ref in refs:
            name=relative_name(ref,note=True)
            item,body=self.load(name,kind)
            if name in names or item['id'] in ids:fail('DUPLICATE_ID')
            names.add(name);ids.add(item['id']);pairs.append((name,item,body))
        return pairs
    def build(self) -> tuple[dict,dict,dict[str,bytes]]:
        task=self.task
        profile,_=self.load(required_text(task,'profile_ref'),'profile')
        spec,_=self.load(required_text(task,'delivery_ref'),'delivery_spec')
        if profile['id']!=self.profile_id:fail('PROFILE_ID_MISMATCH')
        if not boolean(profile,'environment_confirmed') or profile.get('model_route') not in ('local_model','approved_external_model'):
            fail('ENVIRONMENT_NOT_CONFIRMED')
        classification=profile.get('classification')
        if classification not in ('public','authorized_non_sensitive'):fail('CLASSIFICATION_NOT_SUPPORTED')
        required_text(profile,'authorized_by',120)
        authority=required_text(profile,'authority_reference',300)
        if not boolean(task,'scope_confirmed'):fail('SCOPE_NOT_CONFIRMED')
        required_text(task,'confirmed_by',120)
        if not boolean(spec,'confirmed'):fail('DELIVERY_NOT_CONFIRMED')
        required_text(spec,'confirmed_by',120)
        a,b=dates(task,'period_start','period_end')
        material=task.get('material_type')
        if material not in ('brief','period_summary') or material not in strings(spec,'material_types',1,2):fail('MATERIAL_NOT_SUPPORTED')
        if spec.get('template_id')!='material-basic-v1':fail('TEMPLATE_NOT_IMPLEMENTED')
        section_ids=strings(spec,'section_ids',1,8);section_titles=strings(spec,'section_titles',1,8)
        if len(section_ids)!=len(section_titles) or any(not ID.fullmatch(s) for s in section_ids):fail('SECTION_LIST_MISMATCH')
        order={'schema_version':'1.0','case_id':task['id'],'product':'periodic-review-package','material_type':material,
               'period_start':a,'period_end':b,'audience':required_text(task,'audience',200),
               'purpose':required_text(task,'purpose',500),'max_chars':integer(spec,'max_chars',100,3000),
               'max_revisions':integer(spec,'max_revisions',0,3),
               'required_sections':[{'id':sid,'title':title} for sid,title in zip(section_ids,section_titles)],
               'template_id':spec['template_id'],'target_editor':required_text(spec,'target_editor',100),
               'scope_confirmed':True,'data_policy':{'classification':classification,'authority_reference':authority,
                    'model_route':profile['model_route'],'environment_confirmed':True}}
        source_cards={};source_data=[];files={};raw_paths=set();texts={}
        for name,card,_ in self.group('source_refs','source',1,100):
            if not boolean(card,'authorized'):fail('SOURCE_NOT_AUTHORIZED')
            required_text(card,'authorization_ref',500)
            if card.get('classification') not in ('public','authorized_non_sensitive'):fail('SOURCE_CLASSIFICATION')
            if classification=='public' and card.get('classification')!='public':fail('SOURCE_CLASSIFICATION')
            if profile['model_route'] not in strings(card,'allowed_model_routes',1,2):fail('SOURCE_ROUTE_NOT_ALLOWED')
            if any(route not in ('local_model','approved_external_model') for route in card['allowed_model_routes']):fail('SOURCE_ROUTE_NOT_ALLOWED')
            fmt=card.get('original_format')
            if fmt not in ('text','pdf','docx','other'):fail('ORIGINAL_FORMAT')
            if fmt!='text' and (not boolean(card,'extraction_reviewed') or not required_text(card,'origin_reference',1000)):
                fail('EXTRACTION_NOT_REVIEWED')
            name_raw=relative_name(required_text(card,'source_path',500))
            if not name_raw.startswith(self.scope+'02_来源/原文/') or Path(name_raw).suffix not in ('.txt','.md'):fail('SOURCE_DIRECTORY_OR_FORMAT')
            if name_raw in raw_paths:fail('DUPLICATE_SOURCE_FILE')
            raw_paths.add(name_raw)
            raw=self.store.read(name_raw)
            expected=required_text(card,'sha256',64)
            if not HEX.fullmatch(expected) or digest(raw)!=expected:fail('SOURCE_HASH_MISMATCH')
            try:texts[card['id']]=raw.decode('utf-8')
            except UnicodeError:fail('SOURCE_UTF8_REQUIRED')
            if texts[card['id']].startswith('\ufeff'):fail('SOURCE_BOM_REQUIRES_REVIEW')
            output='sources/'+card['id']+Path(name_raw).suffix
            source_cards[name]=card
            source_data.append({'id':card['id'],'path':output,'sha256':expected,'authorized':True})
            files[output]=raw
        facts=[]
        for _,card,body in self.group('fact_refs','fact',1,500):
            ref=relative_name(required_text(card,'source_ref'),note=True)
            if ref not in source_cards:fail('SOURCE_NOT_SELECTED')
            if not boolean(card,'confirmed'):fail('FACT_NOT_CONFIRMED')
            required_text(card,'confirmed_by',120)
            fa,fb=dates(card,'period_start','period_end')
            if fa<a or fb>b:fail('FACT_OUT_OF_PERIOD')
            quote=quote_section(body);sid=source_cards[ref]['id'];text=texts[sid]
            places=[m.start() for m in re.finditer('(?='+re.escape(quote)+')',text)]
            occurrence=integer(card,'quote_occurrence',0,100000)
            if not places:fail('QUOTE_NOT_FOUND')
            if occurrence==0 and len(places)!=1:fail('AMBIGUOUS_QUOTE')
            if occurrence>len(places):fail('QUOTE_OCCURRENCE')
            start=places[(occurrence or 1)-1]
            facts.append({'id':card['id'],'source_id':sid,'start':start,'end':start+len(quote),'quote':quote,
                          'statement':section(body,'事实表述').strip(),'period_start':fa,'period_end':fb,
                          'confirmed':True,'critical':boolean(card,'critical')})
        # Copy only selected source files actually used by selected facts.
        if {f['source_id'] for f in facts}!={s['id'] for s in source_data}:fail('UNUSED_SOURCE_SELECTED')
        rules=[];keys={}
        for _,card,body in self.group('rule_refs','rule',0,200):
            if card.get('status')!='confirmed':fail('RULE_NOT_CONFIRMED')
            required_text(card,'confirmed_by',120)
            ra,rb=dates(card,'valid_from','valid_until')
            if not ra<=b<=rb:fail('RULE_EXPIRED_OR_NOT_YET_VALID')
            kinds=('terminology','style','delivery')
            if card.get('kind') not in kinds:fail('RULE_KIND')
            kinds_material=strings(card,'material_types',1,2)
            if material not in kinds_material or any(x not in ('brief','period_summary') for x in kinds_material):fail('RULE_MATERIAL_MISMATCH')
            key=identifier(card,'rule_key');value=section(body,'规则内容').strip()
            pair=(card['kind'],key)
            if pair in keys and keys[pair]!=value:fail('RULE_CONFLICT')
            keys[pair]=value
            rules.append({'id':card['id'],'kind':card['kind'],'key':key,'value':value,'status':'confirmed',
                          'valid_from':ra,'valid_until':rb,'material_types':kinds_material,
                          'reason':section(body,'依据与边界').strip()})
        pending=[]
        for _,card,body in self.group('pending_refs','pending',0,100):
            if card.get('severity')=='blocking':fail('BLOCKING_PENDING')
            if card.get('severity')!='advisory':fail('PENDING_SEVERITY')
            pending.append({'id':card['id'],'severity':'advisory','question':section(body,'待确认问题').strip()})
        context={'schema_version':'1.0','profile_id':self.profile_id,'version':integer(profile,'version',1,1000000),
                 'sources':source_data,'facts':facts,'rules':rules,'pending':pending}
        validate_schema('order',order);validate_schema('context',context)
        return order,context,files

def export_case(selection: Selection,output: str | Path) -> dict:
    order,context,files=selection.build()
    files={'order.json':json_bytes(order),'context.json':json_bytes(context),**files}
    # Root JSON paths are not note paths; reading them below uses a dedicated helper.
    output=Path(output).expanduser().absolute()
    export_root=selection.store.root/'70_导出'
    if export_root.is_symlink() or not export_root.is_dir():fail('EXPORT_ROOT_REQUIRED')
    if output.parent.resolve()!=export_root.resolve() or output.parent.is_symlink() or not ID.fullmatch(output.name):fail('OUTPUT_MUST_BE_NEW_EXPORT_CHILD')
    if output.exists() or output.is_symlink():fail('OUTPUT_EXISTS')
    selection.store.unchanged()
    manifest={'schema_version':'1.1','kind':'obsidian-context-snapshot','bridge_version':VERSION,
              'cluster_version':TARGET_CLUSTER,'case_id':order['case_id'],'demo':selection.demo,
              'task_path':selection.task_path,
              'status':'context_prepared_not_drafted','semantic_truth_verified':False,'human_identity_verified':False,
              'final_issue_approval':False,
              'files':[{'path':name,'sha256':digest(raw)} for name,raw in sorted(files.items())],
              'origin_files':[{'path':name,'sha256':digest(raw)} for name,raw in sorted(selection.store.snapshots.items())]}
    try:output.mkdir(mode=0o700)
    except OSError:fail('OUTPUT_RESERVATION_FAILED')
    try:
        for name,raw in files.items():
            target=output/name;target.parent.mkdir(exist_ok=True,mode=0o700)
            with target.open('xb') as f:f.write(raw)
        selection.store.unchanged()
        with (output/'handoff.json').open('xb') as f:f.write(json_bytes(manifest))
        verify_case(output)
    except Exception:
        shutil.rmtree(output,ignore_errors=True)
        raise
    return {'ok':True,'status':manifest['status'],'demo':selection.demo,'source_count':len(context['sources']),
            'fact_count':len(context['facts']),'rule_count':len(context['rules']),
            'selected_file_count':len(selection.store.snapshots),'note_files_modified':0,
            'requires_semantic_review':True,'automatic_acceptance':False}

def read_bundle(root: Path,name: str) -> bytes:
    # Only exact known paths; never traverse through arbitrary manifest entries.
    if name not in ('order.json','context.json','handoff.json') and not re.fullmatch(r'sources/[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.(txt|md)',name):fail('SNAPSHOT_PATH')
    p=root
    for part in name.split('/'):
        p=p/part
        if p.is_symlink():fail('SYMLINK_REJECTED')
    try:
        if not p.is_file() or p.stat().st_size>MAX_FILE:fail('SNAPSHOT_FILE')
        raw=p.read_bytes()
    except OSError:fail('SNAPSHOT_FILE')
    return raw

def verify_case(case_root: str | Path,against_vault: str | Path | None=None) -> dict:
    root=Path(case_root).expanduser().absolute()
    if root.is_symlink() or not root.is_dir():fail('SNAPSHOT_DIRECTORY')
    try:
        manifest=json.loads(read_bundle(root,'handoff.json'))
        order=json.loads(read_bundle(root,'order.json'));context=json.loads(read_bundle(root,'context.json'))
    except (ValueError,UnicodeError):fail('SNAPSHOT_JSON')
    if not isinstance(manifest,dict):fail('SNAPSHOT_MANIFEST')
    required={'schema_version','kind','bridge_version','cluster_version','case_id','demo','status','task_path',
              'semantic_truth_verified','human_identity_verified','final_issue_approval','files','origin_files'}
    if set(manifest)!=required or manifest['schema_version']!='1.1' or manifest['kind']!='obsidian-context-snapshot' or manifest['bridge_version']!=VERSION or manifest['cluster_version']!=TARGET_CLUSTER:fail('SNAPSHOT_MANIFEST')
    if manifest['status']!='context_prepared_not_drafted' or any(manifest[k] is not False for k in ('semantic_truth_verified','human_identity_verified','final_issue_approval')) or type(manifest['demo']) is not bool:fail('SNAPSHOT_STATUS')
    validate_schema('order',order);validate_schema('context',context)
    if manifest['case_id']!=order['case_id']:fail('SNAPSHOT_CASE_MISMATCH')
    expected={'order.json','context.json'}|{s['path'] for s in context['sources']}
    if not isinstance(manifest['files'],list) or len(manifest['files'])!=len(expected):fail('SNAPSHOT_FILE_SET')
    entries={}
    for entry in manifest['files']:
        if not isinstance(entry,dict) or set(entry)!={'path','sha256'} or not isinstance(entry['path'],str) or entry['path'] in entries or not isinstance(entry['sha256'],str) or not HEX.fullmatch(entry['sha256']):fail('SNAPSHOT_FILE_SET')
        entries[entry['path']]=entry['sha256']
    if set(entries)!=expected:fail('SNAPSHOT_FILE_SET')
    actual=set()
    for path in root.rglob('*'):
        if path.is_symlink():fail('SYMLINK_REJECTED')
        if path.is_file():actual.add(path.relative_to(root).as_posix())
    if actual!=expected|{'handoff.json'}:fail('SNAPSHOT_EXTRA_OR_MISSING_FILE')
    for name,h in entries.items():
        if digest(read_bundle(root,name))!=h:fail('SNAPSHOT_HASH_MISMATCH')
    # A snapshot must retain the same deterministic eligibility gates as export.
    if not order['scope_confirmed'] or not order['data_policy']['environment_confirmed'] or order['data_policy']['model_route']=='unknown':
        fail('SNAPSHOT_DECLARATIONS')
    dates(order,'period_start','period_end')
    task_name=relative_name(manifest['task_path'],note=True)
    if task_name != manifest['task_path'] or task_name.startswith('80_合成演示/') != manifest['demo']:
        fail('SNAPSHOT_TASK')
    prefix='80_合成演示/' if manifest['demo'] else ''
    if not task_name.startswith(prefix+'07_任务/'):
        fail('SNAPSHOT_TASK')
    rule_keys={}
    for rule in context['rules']:
        ra,rb=dates(rule,'valid_from','valid_until')
        if rule['status']!='confirmed' or not ra<=order['period_end']<=rb or order['material_type'] not in rule['material_types']:
            fail('SNAPSHOT_RULE')
        key=(rule['kind'],rule['key'])
        if key in rule_keys and rule_keys[key]!=rule['value']:
            fail('SNAPSHOT_RULE_CONFLICT')
        rule_keys[key]=rule['value']
    if any(p['severity']=='blocking' for p in context['pending']):fail('SNAPSHOT_BLOCKING_PENDING')
    sources={}
    for source in context['sources']:
        if source['id'] in sources or not source['authorized']:fail('SNAPSHOT_SOURCE')
        raw=read_bundle(root,source['path'])
        if digest(raw)!=source['sha256']:fail('SNAPSHOT_SOURCE')
        try:sources[source['id']]=raw.decode('utf-8')
        except UnicodeError:fail('SOURCE_UTF8_REQUIRED')
    for fact in context['facts']:
        dates(fact,'period_start','period_end')
        if fact['source_id'] not in sources or not fact['confirmed'] or not order['period_start']<=fact['period_start']<=fact['period_end']<=order['period_end']:fail('SNAPSHOT_FACT')
        if sources[fact['source_id']][fact['start']:fact['end']]!=fact['quote'] or fact['start']>=fact['end']:fail('SNAPSHOT_QUOTE')
    if {f['source_id'] for f in context['facts']}!=set(sources):fail('SNAPSHOT_UNUSED_SOURCE')
    for key in ('sources','facts','rules','pending'):
        if len({v['id'] for v in context[key]})!=len(context[key]):fail('SNAPSHOT_DUPLICATE_ID')
    if not isinstance(manifest['origin_files'],list) or not manifest['origin_files']:fail('SNAPSHOT_ORIGINS')
    seen=set();store=Store(against_vault) if against_vault is not None else None
    for item in manifest['origin_files']:
        if not isinstance(item,dict) or set(item)!={'path','sha256'}:fail('SNAPSHOT_ORIGINS')
        name=relative_name(item['path'])
        if name in seen or not isinstance(item['sha256'],str) or not HEX.fullmatch(item['sha256']):fail('SNAPSHOT_ORIGINS')
        seen.add(name)
        if name.startswith('80_合成演示/') != manifest['demo']:fail('SNAPSHOT_ORIGINS')
        if store and digest(store.read(name))!=item['sha256']:fail('VAULT_VERSION_CHANGED')
    if task_name not in seen:fail('SNAPSHOT_TASK')
    if store:
        # Hashes alone do not show that JSON was derived from these notes.
        # Rebuild only this task's allowlist and compare its exact projection.
        selected=Selection(store.root,task_name,allow_demo=manifest['demo'])
        rebuilt_order,rebuilt_context,rebuilt_sources=selected.build()
        selected.store.unchanged()
        origins={e['path']:e['sha256'] for e in manifest['origin_files']}
        current={n:digest(raw) for n,raw in selected.store.snapshots.items()}
        if origins!=current:fail('SNAPSHOT_ORIGIN_SET_MISMATCH')
        if order!=rebuilt_order or context!=rebuilt_context:fail('SNAPSHOT_DERIVATION_MISMATCH')
        if any(read_bundle(root,n)!=raw for n,raw in rebuilt_sources.items()):fail('SNAPSHOT_DERIVATION_MISMATCH')
        store.unchanged()
    return {'ok':True,'status':'snapshot_integrity_checked','compares_live_vault':store is not None,
            'note_projection_verified':store is not None,
            'semantic_truth_verified':False,'human_identity_verified':False,'final_issue_approval':False}

def main(argv: list[str] | None=None) -> int:
    parser=argparse.ArgumentParser(description='公文 Obsidian 只读选取与快照导出；不调用模型、不安装插件、不替用户确认。')
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ('check','export'):
        p=sub.add_parser(name);p.add_argument('--vault',required=True);p.add_argument('--task',required=True);p.add_argument('--allow-demo',action='store_true')
        if name=='export':p.add_argument('--output',required=True)
    p=sub.add_parser('hash');p.add_argument('--vault',required=True);p.add_argument('--path',required=True)
    p=sub.add_parser('verify');p.add_argument('--case-root',required=True);p.add_argument('--against-vault')
    args=parser.parse_args(argv)
    try:
        if args.command=='hash':
            store=Store(args.vault);raw=store.read(args.path);result={'ok':True,'sha256':digest(raw),'bytes':len(raw)}
        elif args.command=='verify':result=verify_case(args.case_root,args.against_vault)
        else:
            selection=Selection(args.vault,args.task,args.allow_demo)
            if args.command=='export':result=export_case(selection,args.output)
            else:
                order,context,_=selection.build();selection.store.unchanged()
                result={'ok':True,'status':'selection_ready_for_export','source_count':len(context['sources']),
                        'fact_count':len(context['facts']),'rule_count':len(context['rules']),
                        'selected_file_count':len(selection.store.snapshots),'semantic_truth_verified':False,
                        'human_identity_verified':False,'automatic_acceptance':False}
        print(json.dumps(result,ensure_ascii=False));return 0
    except KBError as exc:
        print(json.dumps({'ok':False,'code':str(exc)},ensure_ascii=False));return 2
    except (OSError,UnicodeError,ValueError,TypeError,KeyError):
        print(json.dumps({'ok':False,'code':'INVALID_INPUT_OR_IO'},ensure_ascii=False));return 2

if __name__=='__main__':raise SystemExit(main())
