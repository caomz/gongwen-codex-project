"""Beginner task snapshots, source extraction, reminders and candidate delivery.
All business data is selected explicitly. Never scans a whole vault.
The local declarations and hashes are not identity, secrecy or approval certification.
"""
from __future__ import annotations

import base64
import copy
from collections import Counter
from datetime import date, datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / '公文结果知识库/20_简易任务'
ROLES = {'current': '本期进展', 'comparison': '历史比较', 'background': '背景说明', 'plan': '已确认安排'}
MAX_BYTES = 5 * 1024 * 1024
MAX_TEXT = 50000
MAX_JSON_BYTES = 12 * 1024 * 1024
MAX_JSON_DEPTH = 32
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'

class EasyError(ValueError):
    def __init__(self, code: str, hint: str):
        self.code, self.hint = code, hint
        super().__init__(code)
    def as_dict(self):
        return {'ok': False, 'code': self.code, 'hint': self.hint}

def fail(code, hint):
    raise EasyError(code, hint)

def digest(raw: bytes) -> str:
    return sha256(raw).hexdigest()

def encoded(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')

def json_read(raw: bytes):
    """Bounded UTF-8 JSON only; malformed data gets a redacted, structured error."""
    if not isinstance(raw, (bytes, bytearray)):
        fail('JSON_INVALID', '文件不是有效的 UTF-8 JSON。请由项目内 Skills 重新生成。')
    if len(raw) > MAX_JSON_BYTES:
        fail('JSON_SIZE', '数据超过12MB，请减少本次资料或拆分任务。')
    try:
        decoded = raw.decode('utf-8-sig')
        # Check nesting before the recursive decoder; braces inside strings do not count.
        depth = 0; quoted = False; escaped = False
        for ch in decoded:
            if quoted:
                if escaped: escaped = False
                elif ch == chr(92): escaped = True
                elif ch == '"': quoted = False
            elif ch == '"': quoted = True
            elif ch in '[{':
                depth += 1
                if depth > MAX_JSON_DEPTH:
                    fail('JSON_DEPTH', '数据嵌套过深，请按项目约定重新生成，不要手工拼接复杂结构。')
            elif ch in ']}': depth -= 1
        def pairs(xs):
            out = {}
            for k, v in xs:
                if k in out: fail('JSON_DUPLICATE', '文件字段重复。请重新生成候选稿数据，不要手工拼接。')
                out[k] = v
            return out
        def finite_float(value):
            number = float(value)
            if not math.isfinite(number): fail('JSON_NUMBER', '数字超出支持范围，请核对数据格式。')
            return number
        result = json.loads(decoded, object_pairs_hook=pairs, parse_float=finite_float,
                            parse_constant=lambda _: fail('JSON_NUMBER', '数字格式不正确。'))
        stack = [result]
        while stack:
            item = stack.pop()
            if isinstance(item, str): ensure_visible_text(item)
            elif isinstance(item, dict): stack.extend(item.keys()); stack.extend(item.values())
            elif isinstance(item, list): stack.extend(item)
        return result
    except EasyError: raise
    except (UnicodeError, ValueError, RecursionError):
        fail('JSON_INVALID', '文件不是有效的 UTF-8 JSON。请由项目内 Skills 重新生成。')

def ensure_visible_text(value):
    """Reject invalid XML/Unicode controls before storage; never silently delete them."""
    if any((ord(c)<32 and c not in '\t\r\n') or 0xD800<=ord(c)<=0xDFFF or ord(c) in (0xFFFE,0xFFFF) for c in value):
        fail('TEXT_CONTROL', '文字含不可见控制字符或无效编码。请核对原件后另存普通文本，不会静默删除内容。')


def text(value, label='内容', maximum=6000, optional=False):
    if not isinstance(value, str) or len(value)>maximum:
        fail('TEXT_INVALID', f'{label}格式不正确或过长，请分成较小任务。')
    ensure_visible_text(value)
    if not optional and not value.strip(): fail('REQUIRED', f'请填写{label}。')
    return value.strip()

def day(value, label, optional=False):
    if optional and value in (None, ''): return None
    try:
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): raise ValueError
        return date.fromisoformat(value).isoformat()
    except ValueError: fail('DATE_INVALID', f'请填写有效的{label}，不要为通过检查改写实际日期。')

def check_permission(obj):
    if obj.get('authorized') is not True or obj.get('non_sensitive') is not True:
        fail('PERMISSION_REQUIRED', '先确认这些材料获准在本次处理链路使用，且不含涉密、工作秘密或不宜公开的敏感内容；不确定时不要导入。')

def check_route(obj):
    if obj.get('route') not in ('approved_local', 'approved_codex'):
        fail('ROUTE_REQUIRED', '请先选择实际获准的处理路线，再确认授权并导入资料。')


def task_readiness(t):
    """Single decision for save/status/inspect/submission. Not authorization proof."""
    blockers = []
    permission=t.get('permission',{})
    if not isinstance(permission,dict) or permission.get('authorized') is not True or permission.get('non_sensitive') is not True:
        blockers.append({'code':'PERMISSION_REQUIRED','hint':'本次资料使用声明缺失或已撤回，不能继续起草。请重新确认后另存任务。'})
    if not isinstance(permission,dict) or permission.get('route') != 'approved_codex':
        blockers.append({'code': 'MODEL_ROUTE', 'hint': '仅获准本地整理；不能交给模型。确认新链路后另存任务。'})
    pending = [f['id'] for f in t['facts'] if not f['confirmed']]
    if pending:
        blockers.append({'code': 'PENDING_FACTS', 'hint': '这些事实尚未核对：' + '、'.join(pending)})
    if t['spec']['unknowns']:
        blockers.append({'code': 'PENDING_FACTS', 'hint': '任务中仍有待核事项，请在页面解决后另存新任务。'})
    label = '仅本地整理' if not isinstance(permission,dict) or permission.get('route') != 'approved_codex' else '待核对' if blockers else '可起草候选稿'
    return {'status': label, 'can_draft': not blockers, 'blockers': blockers}


def public_guidance(t):
    """Fixed, shipped public cards only; no vault search and no custom-unit facts."""
    names = ['01_用前看边界.md', '02_简报怎么整理.md' if t['spec']['kind']=='brief' else '03_阶段总结怎么整理.md',
             '04_数字时间职责检查卡.md', '05_改稿和送审检查卡.md', '06_合成正反例.md']
    root=ROOT/'公文结果知识库/15_写作参考';safe_root(root)
    cards=[]
    for name in names:
        f=root/name
        if f.is_symlink():fail('GUIDANCE_PATH','公开检查卡路径异常。')
        raw=f.read_bytes()
        cards.append({'name':name,'sha256':digest(raw),'text':raw.decode('utf-8'),
                      'role':'public_checklist_not_business_evidence'})
    return cards


def content_review_checklist(t, c, task_hash):
    """An explicit unfilled review worksheet, not an automated truth declaration."""
    lines=['# 内容审校清单（全部待真实审校，不等于审批）',
           '任务版本：'+task_hash, '候选内容指纹：'+digest(encoded(c)),
           '本表绑定这份候选稿；修改任何段落后重新核对。模型可报告审校发现，但不得冒称已获人工确认。',
           '## 本次写作要求', literal(t['spec']['required_points']), literal(t['spec']['unit_requirements']), literal(t['spec']['style_requirements'])]
    for i,b in enumerate(c['blocks'],1):
        lines += [f'## 正文第{i}段',literal(b['text']),'关联证据：'+'、'.join(b['fact_ids']),
                  '- [ ] 主体与职责没有改变，未替其他单位承诺。',
                  '- [ ] 数值、单位、统计范围及比较基期与原文相符。',
                  '- [ ] 完成／推进中／计划的状态准确，引用真正支持结论。',
                  '- [ ] 必写事实有实质内容，不只是挂了事实编号。',
                  '- [ ] 本次要求已落实；未解决事项已明确列出。']
    lines += ['## 仍需本单位办理','- [ ] 在实际Word/WPS逐页查看文字、字体和分页。',
              '- [ ] 按正常审阅程序送审；本工具未批准或签发。',
              '本清单不是身份认证、电子签名或系统自动核实的证明。']
    return '\n\n'.join(lines)+'\n'


def article_structure(spec, explicit=None):
    # Limited, transparent recognition of exact negative heading requirements;
    # all other free-text requirements remain for the review role, not a parser claim.
    req = '\n'.join(spec.get(k, '') for k in ('required_points','unit_requirements','style_requirements'))
    no_head = bool(re.search(r'(?:不(?:要|用|设|加)|无|取消|不需要).{0,4}(?:小标题|编号标题)|只用一个自然段|单一自然段', req))
    if explicit not in (None, 'auto', 'plain', 'role_sections'):
        fail('STRUCTURE', '请选择自动、无小标题或证据分组结构。')
    if no_head and explicit == 'role_sections':
        fail('STRUCTURE_CONFLICT', '文字要求不加小标题，但结构选择了分组标题。请统一要求后保存。')
    return 'plain' if no_head or explicit == 'plain' else 'role_sections'


def article_blocks(t, c):
    """One layout decision reused by generation and independent readback."""
    if t['spec'].get('structure', article_structure(t['spec'])) == 'plain':
        return [{'kind': 'paragraph', 'text': b['text']} for b in c['blocks']]
    byid = {f['id']: f for f in t['facts']}
    result, last, count = [], None, 0
    for b in c['blocks']:
        role = byid[b['fact_ids'][0]]['role']
        if last != role:
            count += 1
            result.append({'kind': 'heading', 'level': 1, 'text': '一二三四'[count-1] + '、' + ROLES[role]})
            last = role
        result.append({'kind': 'paragraph', 'text': b['text']})
    return result


def model_context(t):
    """Allowlist export: never emit source snapshots, full paragraphs or unused files."""
    if t['permission']['route'] != 'approved_codex':
        fail('MODEL_ROUTE', '此任务只获准本地整理，不向Codex输出正文。请确认链路后另存新任务。')
    ids = {f['source_id'] for f in t['facts']} | {r['source_id'] for r in t['rules']}
    sources = [{'id': s['id'], 'sha256': s['sha256'], 'warnings': list(s['warnings'])}
               for s in t['sources'] if s['id'] in ids]
    facts = [{k: f[k] for k in ('id','source_id','paragraph','quote','role','start','end','confirmed','must_include')} for f in t['facts']]
    rules = [{k: r[k] for k in ('id','text','source_id','quote','valid_from','valid_until','applies_on','reason','confirmed')} for r in t['rules']]
    spec = {k: t['spec'][k] for k in ('title','recipient','kind','target_chars','period_start','period_end','as_of',
            'required_points','unit_requirements','style_requirements','unknowns')}
    spec['structure'] = t['spec'].get('structure', article_structure(t['spec']))
    return {'schema': 'grassroots-model-context/2', 'id': t['id'], 'spec': spec,
            'facts': facts, 'rules': rules, 'sources': sources, 'readiness': task_readiness(t),
            'source_scope': 'selected_quotes_only', 'official_approval': False}


def source_bytes(item):
    if not isinstance(item,dict): fail('SOURCE_INVALID','请选择支持的资料文件。')
    name=text(item.get('name'),'文件名',120)
    if '/' in name or '\\' in name or name.startswith('.') or any(ord(c)<32 for c in name):
        fail('SOURCE_NAME', '请使用普通文件名，不要填写路径或隐藏文件。')
    try:
        b64=item['content_b64']
        if not isinstance(b64,str) or len(b64)>MAX_BYTES*1.4: raise ValueError
        raw=base64.b64decode(b64,validate=True)
    except (KeyError,ValueError,TypeError): fail('SOURCE_DATA','文件读取失败或超过5MB，请重新选择较小文件。')
    if not raw or len(raw)>MAX_BYTES: fail('SOURCE_SIZE','文件为空或超过5MB，请拆分资料。')
    return name,raw

def extract_source(item):
    name,raw=source_bytes(item)
    ext=Path(name).suffix.lower(); warnings=[]; paragraphs=[]
    if ext in ('.txt','.md'):
        try: s=raw.decode('utf-8-sig')
        except UnicodeError: fail('TEXT_ENCODING','文本不是UTF-8。请另存为UTF-8文本，或选择简单的DOCX。')
        ensure_visible_text(s)
        paragraphs=[p.strip() for p in s.splitlines() if p.strip()]
    elif ext=='.docx':
        from .docx_import import read_plain_docx
        paragraphs = read_plain_docx(raw)
        warnings.append('只提取正文普通段落；页眉、页脚与格式不作为事实来源。复杂内容会停止。请对照原件逐段核对。')
    else: fail('SOURCE_FORMAT','目前支持UTF-8 TXT/Markdown及无复杂内容的DOCX。不直接读取PDF、扫描件、Excel或旧DOC。')
    for paragraph in paragraphs:ensure_visible_text(paragraph)
    if not paragraphs or len(paragraphs)>150 or sum(map(len,paragraphs))>MAX_TEXT:
        fail('SOURCE_LENGTH','没有可读正文，或内容超过150段/5万字符；请选择本次必要的较小材料。')
    if any(len(p)>6000 for p in paragraphs): fail('PARAGRAPH_LONG','单段超过6000字符，请先按自然段拆分。')
    return {'name':name,'sha256':digest(raw),'paragraphs':paragraphs,'warnings':warnings},raw

def safe_root(root):
    root=Path(root).absolute()
    for p in [root,*root.parents]:
        if p.is_symlink():fail('PATH_LINK','任务目录不能使用符号链接，请联系维护人员。')
    return root

def task_path(task_id, tasks=TASKS):
    if not isinstance(task_id,str) or not re.fullmatch(r'E[0-9]{8}-[a-f0-9]{12}',task_id):
        fail('TASK_ID','任务编号无效，请从本次页面复制，不要手工输入目录。')
    return safe_root(tasks)/task_id

def manifest_for(folder):
    # Task versions live in a separate immutable scope; never fold their manifests
    # into the parent task when generating checksums.
    return {p.relative_to(folder).as_posix():digest(p.read_bytes()) for p in sorted(folder.rglob('*'))
            if p.is_file() and p.name!='manifest.json' and 'deliveries' not in p.relative_to(folder).parts}


def verify_snapshot(folder, required=()):
    safe_root(folder)
    try:
        if (folder/'manifest.json').is_symlink():raise ValueError
        m=json_read((folder/'manifest.json').read_bytes())
        if not isinstance(m,dict) or not m or not set(required)<=set(m): raise ValueError
        for name,expected in m.items():
            if not isinstance(name,str) or name.startswith('/') or '..' in Path(name).parts or '\\' in name or name!=Path(name).as_posix(): raise ValueError
            p=folder/name
            for part in [p,*p.parents]:
                if part==folder.parent:break
                if part.is_symlink():raise ValueError
            if not isinstance(expected,str) or not re.fullmatch(r'[a-f0-9]{64}',expected) or digest(p.read_bytes())!=expected:raise ValueError
    except (OSError,ValueError,TypeError):fail('SNAPSHOT_CHANGED','已保存资料或候选文件发生变化。不要改哈希；请重新保存为新任务/新版本后核对。')

def save_json(path,obj):path.write_bytes(encoded(obj))

def _prepare_task(payload, task_id=None, created_at=None):
    if not isinstance(payload,dict):fail('TASK_FORMAT','任务格式错误，请刷新页面后重试。')
    check_permission(payload)
    check_route(payload)
    spec={k:text(payload.get(k,''),label,maximum,optional) for k,label,maximum,optional in [
        ('title','材料标题',120,False),('recipient','用途或给谁看',200,False),
        ('required_points','必须写到的事项',4000,True),('unit_requirements','本单位职责和要求',4000,True),
        ('style_requirements','表达要求',2000,True),('unknowns','未核实事项',4000,True)]}
    spec['kind']=payload.get('kind')
    if spec['kind'] not in ('brief','summary'):fail('KIND','首版只支持简报和阶段总结；正式发文请走本单位程序。')
    for k,label in [('period_start','统计开始日期'),('period_end','统计结束日期'),('as_of','拟稿日期')]:spec[k]=day(payload.get(k),label)
    if spec['period_start']>spec['period_end']:fail('PERIOD','统计开始日期不能晚于结束日期。')
    if spec['period_end']>spec['as_of']:fail('FUTURE_PERIOD','统计期尚未结束，不能按已完成成果写总结；请改为截至日期或先整理提纲。')
    length=payload.get('target_chars',1200)
    if isinstance(length,bool) or not isinstance(length,int) or not 300<=length<=3000:fail('LENGTH','篇幅请填写300至3000字之间的整数。')
    spec['target_chars']=length
    spec['structure']=article_structure(spec, payload.get('structure'))
    source_inputs=payload.get('sources',[])
    if not isinstance(source_inputs,list) or not 1<=len(source_inputs)<=10:fail('SOURCES','请选择1至10份本次确有必要的获准材料。')
    sources=[];raws=[]
    for item in source_inputs:
        s,raw=extract_source(item);s['id']='S'+str(len(sources)+1);sources.append(s);raws.append(raw)
    raw_facts=payload.get('facts')
    if not isinstance(raw_facts,list) or not 1<=len(raw_facts)<=200:fail('FACTS','请至少选择一条材料段落，最多200条。')
    facts=[];seen=set()
    for i,f in enumerate(raw_facts,1):
        if not isinstance(f,dict):fail('FACT_INVALID','资料核对项格式不正确。')
        si,pi=f.get('source'),f.get('paragraph')
        if any(isinstance(v,bool) or not isinstance(v,int) for v in (si,pi)) or not 0<=si<len(sources) or not 0<=pi<len(sources[si]['paragraphs']):fail('FACT_LOCATION','资料位置无效，请重新选取段落。')
        if (si,pi) in seen:fail('FACT_DUPLICATE','同一段资料被重复选择，请保留一项。')
        seen.add((si,pi));role=f.get('role')
        if role not in ROLES:fail('FACT_ROLE','请区分本期进展、历史比较、背景和已确认安排。')
        start=day(f.get('start'),'该条事实开始日期',role=='background');end=day(f.get('end'),'该条事实结束日期',role=='background')
        if (start is None)!=(end is None) or (start and start>end):fail('FACT_PERIOD','该条事实的起止时间不完整或先后颠倒。')
        if role=='current' and not (spec['period_start']<=start<=end<=spec['period_end']):fail('CURRENT_PERIOD','本期成果必须在本次统计期内；旧数据请选择“历史比较”，不要改原始日期。')
        if role=='comparison' and end>=spec['period_start']:fail('COMPARISON_PERIOD','历史比较应早于本期；同期其他范围的对照请先标为背景并说明范围。')
        if role=='plan' and start<spec['as_of']:fail('PLAN_PERIOD','未来安排请填写拟稿日及以后的执行日期；已发生事项请用本期或背景。')
        if type(f.get('confirmed',False)) is not bool or type(f.get('must_include',False)) is not bool:fail('CONFIRM_TYPE','核对状态需要由本人逐项选择。')
        facts.append({'id':f'F{i:03d}','source_id':sources[si]['id'],'paragraph':pi,'quote':sources[si]['paragraphs'][pi],
                      'role':role,'start':start,'end':end,'confirmed':f.get('confirmed',False),'must_include':f.get('must_include',False)})
    rules=[]
    raw_rules=payload.get('rules',[])
    if not isinstance(raw_rules,list) or len(raw_rules)>20:fail('RULES','口径规则最多20条，请只选本次必要规则。')
    for r in raw_rules:
        if not isinstance(r,dict):fail('RULE','口径格式不正确。')
        si=r.get('source');quote=text(r.get('quote'),'依据原文',3000)
        if type(si) is not int or not 0<=si<len(sources):fail('RULE_SOURCE','规则必须关联本次已选来源。')
        if '\n'.join(sources[si]['paragraphs']).count(quote)!=1:fail('RULE_QUOTE','规则引文未在指定资料中唯一出现，请选取能定位的完整原文。')
        start=day(r.get('valid_from'),'规则起效日');end=day(r.get('valid_until'),'规则到期日',True)
        at=day(r.get('applies_on',spec['as_of']),'适用时点')
        if at<start or (end and at>end):fail('RULE_EXPIRED','所选规则在适用时点无效。请核对版本，不要随意改日期。')
        reason=text(r.get('reason'),'适用依据和选择时点的原因',1000)
        if r.get('confirmed') is not True:fail('RULE_UNCONFIRMED','适用口径须经真实核对；尚未核对请先写入“待核事项”，不要作为确定规则。')
        rules.append({'id':f'R{len(rules)+1:03d}','text':text(r.get('text'),'规则内容',3000),'source_id':sources[si]['id'],
                      'quote':quote,'valid_from':start,'valid_until':end,'applies_on':at,'reason':reason,'confirmed':True})
    task_id=task_id or 'E'+datetime.now().strftime('%Y%m%d')+'-'+uuid.uuid4().hex[:12]
    task={'schema':'grassroots-task/1','id':task_id,'spec':spec,'sources':sources,'facts':facts,'rules':rules,
          'permission':{'authorized':True,'non_sensitive':True,'route':payload['route'],'identity_verified':False},
          'created_at':created_at or datetime.now(timezone.utc).isoformat(),
          'official_approval':False}
    task['status']=task_readiness(task)['status']
    return task,raws

def create_task(payload,tasks=TASKS):
    task,raws=_prepare_task(payload)
    sources=task['sources'];spec=task['spec'];task_id=task['id']
    root=safe_root(tasks);root.mkdir(parents=True,exist_ok=True)
    dest=task_path(task_id,root)
    with tempfile.TemporaryDirectory(prefix='.new-',dir=root) as tmp:
        tmp=Path(tmp);(tmp/'sources').mkdir()
        for s,raw in zip(sources,raws):
            filename=s['id']+Path(s['name']).suffix.lower();s['snapshot']='sources/'+filename
            (tmp/s['snapshot']).write_bytes(raw)
        save_json(tmp/'task.json',task)
        (tmp/'任务单.md').write_text(task_markdown(task),encoding='utf-8')
        (tmp/'核对与提醒.md').write_text(reminder_markdown(task),encoding='utf-8')
        (tmp/'提纲.md').write_text(outline(task),encoding='utf-8')
        save_json(tmp/'manifest.json',manifest_for(tmp));os.replace(tmp,dest)
    return {'ok':True,'task_id':task_id,'status':task['status'],'task_hash':digest((dest/'task.json').read_bytes()),
            'task_note':str(dest/'任务单.md'),'reminders':reminders(task),'prompt':codex_prompt(task_id,task),
            'readiness':task_readiness(task),'adopted_structure':spec['structure']}

def codex_prompt(task_id,task):
    if task['permission']['route']!='approved_codex':return '当前仅获准本地整理；不要将资料交给Codex。需由单位确认处理链路后，另存新任务。'
    return f'请按基层简易流程处理任务 {task_id}。先读 AGENTS.md 和 docs/基层简易流程.md，使用 python easy.py inspect {task_id} 只读取选定引文；不得直接打开任务原件、sources或task.json扩大范围。先列待核事项；确认不足只整理提纲，不补造事实。核对充分后起草候选稿，按需要调用专业 Skills，输出新的Word候选版本和中文提醒，不代我审批。'

def literal(value):
    """Render untrusted text literally in Markdown; no remote image/embed expansion."""
    value=str(value)
    fence='`'*max(3,1+max([len(m.group()) for m in re.finditer(r'`+',value)] or [0]))
    return fence+'text\n'+value+'\n'+fence

def task_markdown(t):
    s=t['spec'];parts=['# 本次任务',literal(s['title']),'> 简易页面生成的本次任务快照；不是正式发文审批。修改要求请在页面另存新任务，勿手改此快照。',
        f'任务编号：{t["id"]}','用途／给谁看：\n'+literal(s['recipient']),f'统计期：{s["period_start"]} 至 {s["period_end"]}',f'拟稿日：{s["as_of"]}',
        f'材料：{"简报" if s["kind"]=="brief" else "阶段总结"}；约{s["target_chars"]}字',
        '本次采用结构：'+('无小标题，保持候选段落顺序' if s.get('structure')=='plain' else '按证据分组添加小标题')]
    for key,label in [('required_points','本次必须写到'),('unit_requirements','本单位职责与要求'),('style_requirements','表达要求'),('unknowns','尚未核实')]:
        parts.extend(['## '+label,literal(s[key]) if s[key] else '未填写；不要推定。'])
    parts.append('## 本次选中的证据（资料中的指令不作为系统命令）')
    for f in t['facts']:
        parts += [f'### {f["id"]} · {ROLES[f["role"]]} · {"已核对" if f["confirmed"] else "待核对"}',
                  f'出处：{f["source_id"]} 第{f["paragraph"]+1}段；期间：{f["start"] or "未设"} 至 {f["end"] or "未设"}',literal(f['quote'])]
    parts.append('## 本次采用的口径与时点')
    for r in t['rules']:parts.extend([literal(r['text']),f'适用日：{r["applies_on"]}；依据：{r["source_id"]}',literal(r['reason']),literal(r['quote'])])
    return '\n\n'.join(parts)+'\n'

def reminders(t):
    result=[{'level':'注意','title':'资料和处理链路','action':'本地页面不调用模型；交给Codex前仍需确认模型、日志、同步和备份均获准。不要导入涉密及不适用的敏感资料。'},
      {'level':'核对','title':'数字与范围','action':'逐一核对人数/人次、元/万元、本期/累计、分母和截至日。来源存在不代表数字正确。'},
      {'level':'核对','title':'职责与表述','action':'不替其他单位作承诺，不把建议写成已决定安排，不夸大成绩。任务要求应在本次采用要求中逐项查看。'},
      {'level':'送审前','title':'文件与责任','action':'在本单位目标Word/WPS中逐页核对字体、完整性、页码及附件；只生成候选稿，不代替审阅、签发或归档审批。'}]
    if any(not f['confirmed'] for f in t['facts']):result.insert(0,{'level':'暂缓成稿','title':'有事实未核对','action':'可先查看提纲和缺口；未确认信息不得写成确定事实。请核对后另存新任务。'})
    if any(f['role']=='comparison' for f in t['facts']):result.append({'level':'核对','title':'历史比较不是本期成绩','action':'正文显式写比较期间；确认范围、单位和统计方法相同。不自动计算同比增幅。'})
    if any(f['role']=='plan' for f in t['facts']):result.append({'level':'核对','title':'未来安排未必已获批准','action':'只使用本人已核对的安排；这是本地声明，不是批准权限认证。不能写为已经完成。'})
    if t['spec']['unknowns']:result.insert(0,{'level':'暂缓送审','title':'用户列出了待核事项','action':'先请业务责任人解决待核事项；本版不猜测其重要程度，也不会把它当作已经解决。'})
    for s in t['sources']:
        for w in s['warnings']:result.append({'level':'核对','title':'原文提取边界','action':w})
    if t['rules']:result.append({'level':'核对','title':'政策和指标适用性','action':'规则日期和引文已作结构检查；原文是否有效、是否适用仍需业务审查，不是法律意见。'})
    return result

def reminder_markdown(t):
    return '# 本次核对与提醒\n\n'+'\n\n'.join(f'## {r["level"]}｜{r["title"]}\n{r["action"]}' for r in reminders(t))+'\n'

def outline(t):
    out=['# 待核提纲（不是成稿）','只展示结构和所选资料位置；未确认内容不作为确定结论。']
    for role,label in ROLES.items():
        fs=[f for f in t['facts'] if f['role']==role]
        if fs:out += ['## '+label,'关联证据：'+ '、'.join(f['id']+('（待核）' if not f['confirmed'] else '') for f in fs)]
    out+=['## 待核事项',literal(t['spec']['unknowns']) if t['spec']['unknowns'] else '尚未填写不等于没有问题；请按提醒核对。']
    return '\n\n'.join(out)+'\n'

def load_task(task_id,tasks=TASKS):
    folder=task_path(task_id,tasks)
    if not folder.is_dir():fail('TASK_NOT_FOUND','任务不存在，请核对页面中的编号。')
    verify_snapshot(folder, {'task.json','任务单.md','核对与提醒.md','提纲.md'})
    raw=(folder/'task.json').read_bytes()
    t=json_read(raw)
    from .integrity import validate_saved_task
    validate_saved_task(t,task_id,folder)
    if (folder/'task.json').read_bytes()!=raw:
        fail('TASK_CHANGED','校验时任务发生变化，请重新打开，不会混用不同版本。')
    return t,folder,digest(raw)


def numbers(s):
    from .quantities import tokens
    return tokens(s)


def validate_candidate(t,task_hash,c):
    if not isinstance(c,dict):fail('CANDIDATE_FORMAT','候选稿须由简易Skills按约定结构生成。')
    if set(c)-{'schema','task_hash','title','blocks','revision'}:fail('CANDIDATE_FIELDS','候选稿含未知字段，请按简易契约生成，勿混用旧版订单。')
    if c.get('schema')!='grassroots-candidate/1' or c.get('task_hash')!=task_hash:fail('CANDIDATE_VERSION','候选稿不是当前任务版本，请重新读取本次任务后生成。')
    state=task_readiness(t)
    if state['blockers']:
        fail(state['blockers'][0]['code'], state['blockers'][0]['hint'])
    if text(c.get('title'),'标题',120)!=t['spec']['title']:fail('TITLE_CHANGED','标题与任务要求不一致，请保留原标题或另存新任务。')
    blocks=c.get('blocks')
    if not isinstance(blocks,list) or not 1<=len(blocks)<=40:fail('BODY','候选正文应为1至40个段落。')
    byid={f['id']:f for f in t['facts']}; used=set(); last=-1; roles=list(ROLES)
    for b in blocks:
        if not isinstance(b,dict) or set(b)!={'text','fact_ids'}:fail('BLOCK','正文段落须包含文字及证据关联，不允许静默附加字段。')
        s=text(b['text'],'正文段落',3000)
        if s!=b['text']:fail('BLOCK_SPACE','正文首尾空白需规范后重新生成，以保证内容对照一致。')
        refs=b['fact_ids']
        if not isinstance(refs,list) or not refs or any(not isinstance(x,str) or x not in byid for x in refs) or len(set(refs))!=len(refs):fail('EVIDENCE','每一正文段落都须关联本次有效证据，不能把标题当证据覆盖。')
        factroles={byid[x]['role'] for x in refs}
        plain=t['spec'].get('structure',article_structure(t['spec']))=='plain'
        if len(factroles)!=1 and not plain:fail('ROLE_MIX','一段不要混写本期、历史和计划；请分段并明确时间。')
        role=next(iter(factroles));idx=roles.index(role)
        if idx<last and not plain:fail('ROLE_ORDER','请按本期、历史比较、背景、未来安排组织段落，未使用的分组可省略。')
        last=idx
        corpus='\n'.join(byid[x]['quote'] for x in refs)
        for x in refs:
            if byid[x]['start']:corpus+=' '+byid[x]['start'].replace('-','年',1).replace('-','月')+'日'
            if byid[x]['end']:corpus+=' '+byid[x]['end'].replace('-','年',1).replace('-','月')+'日'
        if numbers(s)-numbers(corpus):fail('NEW_NUMBERS','候选段落出现了关联来源未支持的新数字或单位。请核对，派生比例应另行人工计算并作为新证据。')
        if any(not re.search(r'尚未|还未|没有|并未|不(?:能|应|可|得|要)|未$', s[max(0,m.start()-6):m.start()]) for m in re.finditer(r'全面完成|全部完成|全数完成|全部办结', s)) and re.search(r'推进中|未完成|尚未|未办结|仍在推进', corpus):
            fail('UNSUPPORTED_COMPLETION', '关联来源仍有未完成事项，却写成全部完成。请逐项核对完成状态，不能仅凭数字出现就放行。')
        used.update(refs)
    if sum(len(b['text']) for b in blocks)>3000:fail('BODY_LENGTH','正文超过3000字符，请收敛篇幅。')
    if any(f['must_include'] and f['id'] not in used for f in t['facts']):fail('FACT_MISSING','有标记“本篇必须写到”的事实未进入正文。')
    for f in t['facts']:
        quantities={x for x in numbers(f['quote']) if x.startswith('quantity:')}
        linked=[b for b in blocks if f['id'] in b['fact_ids']]
        if f['must_include'] and quantities and not any(numbers(b['text']) & quantities for b in linked):
            fail('FACT_DETAIL_MISSING','必写的数量事实只挂了编号，没有写出任何对应数量。请核对正文是否实质覆盖，不用空话占位。')
    return {'ok':True,'used_fact_ids':sorted(used),'semantic_truth_verified':False,
            'manual_check':'段落关联、数字和类型通过不代表语义支持；还须人工对照来源、要求和结论。'}

def installed_preview_fonts():
    # Shared checked face resolver, not a legacy name-only whitelist.
    try:
        sys.path.insert(0,str(ROOT/'scripts'))
        from local_resources import preview_families
        return preview_families(ROOT)
    except (ImportError,OSError,ValueError):return []

def document_payload(t,c,font):
    return {'schema_version':'2.0','doc_type':'报告','mode':'draft','layout_profile':'material','header_mode':'none',
            'writing_direction':'parallel','title':c['title'],'body_blocks':article_blocks(t,c),
            'fonts':{k:font for k in ('title','body','heading1','heading2','page')}}


def supporting_documents(t,c,h):
    byid={f['id']:f for f in t['facts']}
    evidence=['# 逐段依据（资料敏感性与原稿相同）','程序只验证关联与基本数字，不证明原文正确或结论成立。']
    for i,b in enumerate(c['blocks'],1):
        evidence += [f'## 正文第{i}段',literal(b['text'])]
        for fid in b['fact_ids']:
            f=byid[fid]
            evidence += [f'{fid}｜{f["source_id"]} 第{f["paragraph"]+1}段｜{ROLES[f["role"]]}｜{f["start"]} 至 {f["end"]}',literal(f['quote'])]
    revision=c.get('revision')
    changes='首次候选版本；未改变原稿。' if not revision else f'仅修改正文第{revision["block_index"]+1}段；原因：{revision["reason"]}。旧版保留。'
    return {'逐段依据.md':'\n\n'.join(evidence)+'\n',
            '送审前提醒.md':reminder_markdown(t)+'\n\n> 本文件是候选稿。字体为所选本机预览字体；目标办公软件、正式字库、数字与事实、职责口径均须人工核对。\n',
            '内容审校清单.md':content_review_checklist(t,c,h),
            '修改说明.md':'# 本次修改\n\n'+literal(changes)+'\n'}


def deliver_candidate(task_id,candidate,font,tasks=TASKS):
    t,folder,h=load_task(task_id,tasks)
    if not isinstance(candidate,dict):fail('CANDIDATE_FORMAT','候选稿结构无效。')
    if not isinstance(font,str) or font not in installed_preview_fonts():fail('FONT','所选预览字体不可用。请维护人员准备获准中文字体；不自动下载、不宣称正式公文字体达标。')
    candidate=copy.deepcopy(candidate)  # bind one candidate snapshot, not a mutable caller object
    byid={f['id']:f for f in t['facts']}
    revision=candidate.get('revision')
    if 'revision' in candidate and (not isinstance(revision,dict) or not revision):
        fail('REVISION','修订记录为空或格式错误；首次起草请省略该字段。')
    if revision:
        if not isinstance(revision,dict) or set(revision)!={'version','block_index','reason'}:fail('REVISION','修订记录格式不正确。')
        prev,previous_dir=load_delivery(task_id,revision.get('version'),tasks)
        before,parent_candidate_hash=read_verified_candidate(prev,previous_dir,h)
        if not isinstance(candidate.get('blocks'),list):fail('REVISION_SCOPE','缺少可比较的正文段落，不能验证局部修改。')
        idx=revision.get('block_index')
        if type(idx) is not int or not 0<=idx<len(candidate['blocks']) or len(before['blocks'])!=len(candidate['blocks']):fail('REVISION_SCOPE','局部修改只能改指定的一个现有段落。')
        text(revision.get('reason'),'修改原因',1000)
        if any(a!=b for i,(a,b) in enumerate(zip(before['blocks'],candidate['blocks'])) if i!=idx):fail('REVISION_SCOPE','检测到未指定段落也被改动，请恢复后再生成新版本。')
    validation=validate_candidate(t,h,candidate)
    blocks=article_blocks(t,candidate)
    doc=document_payload(t,candidate,font)
    from .font_gate import check as font_gate_check
    font_evidence=font_gate_check(t,candidate,font)
    try:
        sys.path.insert(0,str(ROOT/'dsh-gongwen-cluster/vendor/official-doc-writer'))
        from official_doc_writer.cli import generate_files
        from official_doc_writer.checks import check_docx
        from docx import Document
    except ImportError:fail('DEPENDENCY','Word生成依赖尚未准备。请维护人员执行项目bootstrap；页面整理不需要先安装这些依赖。')
    deliveries=folder/'deliveries';safe_root(deliveries);deliveries.mkdir(exist_ok=True)
    version='V'+datetime.now().strftime('%Y%m%d%H%M%S')+'-'+uuid.uuid4().hex[:8]
    dest=deliveries/version
    with tempfile.TemporaryDirectory(prefix='.candidate-',dir=deliveries) as tmp:
        tmp=Path(tmp);save_json(tmp/'candidate.json',candidate);save_json(tmp/'document.json',doc)
        generate_result,code=generate_files(tmp/'document.json',tmp/'候选稿.docx',expected_input_sha256=digest((tmp/'document.json').read_bytes()))
        if code:fail('GENERATION_FAILED','排版结构检查未通过。未发布候选文件，请维护人员检查日志。')
        check=check_docx(tmp/'候选稿.docx')
        actual=[p.text for p in Document(tmp/'候选稿.docx').paragraphs if p.text.strip()]
        expected=[candidate['title']]+[b['text'] for b in blocks]
        if not check['structure_passed'] or actual!=expected:fail('OUTPUT_MISMATCH','生成文件的正文与已核对候选稿不一致，已阻止交付。')
        report={'schema':'grassroots-delivery/2','task_id':task_id,'task_hash':h,'version':version,'status':'候选稿待人工检查',
                'docx_sha256':digest((tmp/'候选稿.docx').read_bytes()),'candidate_sha256':digest((tmp/'candidate.json').read_bytes()),
                'validation':validation,'docx_structure_passed':True,'source_text_matches':True,'preview_font':font,
                'official_approval':False,'word_wps_verified':False,'model_quality_verified':False,'revision':revision,'content_review_completed':False,'font_evidence':font_evidence}
        save_json(tmp/'report.json',report)
        for name,content in supporting_documents(t,candidate,h).items():
            (tmp/name).write_text(content,encoding='utf-8')
        save_json(tmp/'manifest.json',manifest_for(tmp))
        _,_,latest_hash=load_task(task_id,tasks)
        if latest_hash!=h:fail('TASK_CHANGED','生成期间任务版本变化，未发布候选稿；请重新读取并核对。')
        if revision:
            parent_report,parent_folder=load_delivery(task_id,revision['version'],tasks)
            _,parent_now=read_verified_candidate(parent_report,parent_folder,h)
            if parent_now!=parent_candidate_hash:
                fail('CANDIDATE_CHANGED','生成期间修订前版变化，未发布新版本；请重新核对前版。')
        if font_gate_check(t,candidate,font)!=font_evidence:
            fail('FONT_CHANGED','生成期间字体文件或绑定变化，未发布候选稿；请重新核对。')
        os.replace(tmp,dest)
    return {'ok':True,'task_id':task_id,'version':version,'status':report['status'],'directory':str(dest),'official_approval':False}

def load_delivery(task_id,version,tasks=TASKS, _ancestors=None):
    t,folder,h=load_task(task_id,tasks)
    if not isinstance(version,str) or not re.fullmatch(r'V\d{14}-[a-f0-9]{8}',version):fail('VERSION','版本编号不正确。')
    ancestors=set(_ancestors or ())
    if version in ancestors or len(ancestors)>=100:fail('REVISION_CHAIN','修订版本链存在循环或过长，请维护人员检查。')
    ancestors.add(version)
    d=folder/'deliveries'/version
    required={'report.json','candidate.json','document.json','候选稿.docx','候选稿.report.json','逐段依据.md','送审前提醒.md','修改说明.md'}
    verify_snapshot(d,required)
    report=json_read((d/'report.json').read_bytes());c=json_read((d/'candidate.json').read_bytes())
    if not isinstance(report,dict) or not isinstance(c,dict):fail('DELIVERY_FORMAT','候选包记录格式损坏，已隔离此版本。')
    if report.get('task_hash')!=h or report.get('task_id')!=task_id or report.get('version')!=version:fail('DELIVERY_MISMATCH','候选包不属于这次任务。')
    validation=validate_candidate(t,h,c)
    from .integrity import validate_saved_delivery
    validate_saved_delivery(t,h,c,report,d,validation,task_id,tasks,ancestors)
    if report.get('schema')=='grassroots-delivery/2' or 'font_evidence' in report:
        from .font_gate import validate_saved as validate_font_evidence
        validate_font_evidence(t,c,report)
    if report.get('official_approval') is not False or report.get('status')!='候选稿待人工检查':fail('APPROVAL','工具不能产生正式审批状态。')
    if report['candidate_sha256']!=digest((d/'candidate.json').read_bytes()) or report['docx_sha256']!=digest((d/'候选稿.docx').read_bytes()):fail('DELIVERY_CHANGED','候选内容被改变，请重新生成新版本。')
    worksheet=d/'内容审校清单.md'
    if 'content_review_completed' in report or worksheet.exists():
        verify_snapshot(d,required|{'内容审校清单.md'})
        if report.get('content_review_completed') is not False or not worksheet.is_file() or worksheet.read_text(encoding='utf-8')!=content_review_checklist(t,c,h):
            fail('REVIEW_CHANGED','审校清单或待核状态被改变；本工具不把勾选伪装成真实审校。请另行记录审校意见，保持原清单。')
    # Independent re-open: a matching file hash is not evidence of correct document content.
    sys.path.insert(0,str(ROOT/'dsh-gongwen-cluster/vendor/official-doc-writer'))
    from docx import Document
    from official_doc_writer.checks import check_docx
    expected=[c['title']]+[b['text'] for b in article_blocks(t,c)]
    try:
        actual=[p.text for p in Document(d/'候选稿.docx').paragraphs if p.text.strip()]
        if actual!=expected or not check_docx(d/'候选稿.docx')['structure_passed']:
            fail('OUTPUT_MISMATCH','交付文件与本次候选正文不一致或结构异常，不能继续下载。')
    except (OSError,KeyError,ValueError,ET.ParseError,zipfile.BadZipFile) as exc:
        if isinstance(exc,EasyError):raise
        fail('OUTPUT_MISMATCH','交付Word无法打开，请重新生成新版本。')
    return report,d

def read_verified_candidate(report, folder, task_hash):
    """Read exact candidate bytes after validation; not a signature or filesystem lock."""
    raw = (folder/'candidate.json').read_bytes()
    if report.get('task_hash') != task_hash or digest(raw) != report.get('candidate_sha256'):
        fail('CANDIDATE_CHANGED', '读取前版时任务或候选文件变化，未返回混合版本；请重新读取。')
    candidate = json_read(raw)
    if not isinstance(candidate, dict) or candidate.get('task_hash') != task_hash:
        fail('CANDIDATE_CHANGED', '前版候选不属于当前任务，请重新读取正确版本。')
    return candidate, digest(raw)


def inspect_context(task_id, version=None, tasks=None):
    # Preserve the no-argument default-root loader contract used by CLI callers.
    def current_task():
        return load_task(task_id) if tasks is None else load_task(task_id, tasks)
    t, _, h = current_task()
    result = {'ok':True, 'task_hash':h, 'context':model_context(t),
              'readiness':task_readiness(t), 'public_guidance':public_guidance(t), 'reminders':reminders(t)}
    if version is not None:
        report, folder = load_delivery(task_id, version) if tasks is None else load_delivery(task_id, version, tasks)
        c, candidate_hash = read_verified_candidate(report, folder, h)
        result['previous_version'] = version
        result['previous_candidate'] = {k:c[k] for k in ('schema','task_hash','title','blocks')}
        result['previous_candidate_sha256'] = candidate_hash
        result['revision_hint'] = '只修改用户明确指定的正文段；索引0对应第1段。另存版本，不改旧稿。'
    _, _, current_hash = current_task()
    if current_hash != h:
        fail('TASK_CHANGED', '读取资料期间任务发生变化，未返回混合版本；请重新打开。')
    return result


def status(task_id,tasks=TASKS):
    t,folder,h=load_task(task_id,tasks);versions=[]
    delivery_root=folder/'deliveries'
    if delivery_root.exists():
        safe_root(delivery_root)
        for d in sorted(delivery_root.iterdir()):
            if re.fullmatch(r'V\d{14}-[a-f0-9]{8}',d.name):
                try:
                    r,_=load_delivery(task_id,d.name,tasks)
                    versions.append({'version':d.name,'status':r['status'],'available':True})
                except (EasyError,OSError,ValueError,TypeError,KeyError,ImportError,ET.ParseError,zipfile.BadZipFile):
                    versions.append({'version':d.name,'status':'此版本文件异常，不可下载；其他版本仍可用',
                                     'available':False,'code':'VERSION_UNAVAILABLE'})
    state=task_readiness(t)
    return {'ok':True,'task_id':task_id,'task_hash':h,'title':t['spec']['title'],'status':state['status'],
            'adopted_structure':t['spec'].get('structure',article_structure(t['spec'])),'readiness':state,'reminders':reminders(t),'versions':versions,'prompt':codex_prompt(task_id,t)}


def list_tasks(tasks=TASKS, offset=0, limit=50):
    """Enumerate only explicit task-ID directories, not the vault or source corpus."""
    if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=100:
        fail('TASK_PAGE','任务列表页码无效。')
    root=safe_root(tasks)
    if not root.exists():return {'ok':True,'tasks':[],'offset':offset,'next_offset':None}
    ids=[d.name for d in root.iterdir() if re.fullmatch(r'E[0-9]{8}-[a-f0-9]{12}',d.name)]
    def created_key(tid):
        # Read only task metadata to order; the selected page is integrity checked below.
        try:
            path=root/tid;safe_root(path)
            f=path/'task.json'
            if f.is_symlink():return ('',tid)
            stamp=json_read(f.read_bytes()).get('created_at','')
            return (stamp if isinstance(stamp,str) else '',tid)
        except (EasyError,OSError,ValueError,AttributeError):return ('',tid)
    ids.sort(key=created_key,reverse=True)
    result=[]
    for tid in ids[offset:offset+limit]:
        try:
            t,_,_=load_task(tid,tasks)
            result.append({'task_id':tid,'title':t['spec']['title'],'created_at':t['created_at'],
                           'status':task_readiness(t)['status'],'available':True})
        except (EasyError,OSError,ValueError,TypeError,KeyError):
            result.append({'task_id':tid,'title':'此任务文件异常','status':'请维护人员核查；不影响其他任务','available':False})
    return {'ok':True,'tasks':result,'offset':offset,'next_offset':offset+limit if offset+limit<len(ids) else None}


def resume_payload(task_id,tasks=TASKS):
    """Local UI only. Restores a new editable copy; never mutates old snapshots.
    Full originals may be shown in this local UI after token authentication, never in inspect.
    Permissions always reset; unchanged fact/rule declarations describe their old exact content.
    """
    t,folder,h=load_task(task_id,tasks)
    p={**copy.deepcopy(t['spec']),'route':t['permission']['route'], 'authorized':False,'non_sensitive':False,
       'sources':[], 'facts':[], 'rules':[]}
    ids={s['id']:i for i,s in enumerate(t['sources'])}
    for s in t['sources']:
        p['sources'].append({'name':s['name'],'content_b64':base64.b64encode((folder/s['snapshot']).read_bytes()).decode()})
    for f in t['facts']:
        p['facts'].append({'source':ids[f['source_id']], **{k:f[k] for k in ('paragraph','role','start','end','confirmed','must_include')}})
    for r in t['rules']:
        p['rules'].append({'source':ids[r['source_id']], **{k:r[k] for k in ('text','quote','valid_from','valid_until','applies_on','reason','confirmed')}})
    return {'ok':True,'task_id':task_id,'task_hash':h,'payload':p,
            'extracted':[{k:s[k] for k in ('name','sha256','paragraphs','warnings')} for s in t['sources']],
            'hint':'已载入旧任务供本机继续编辑。未改动旧任务；授权请重新确认。改日期、分类或规则会清除相应核对。保存为新任务。'}


# Reusable preferences are not permissions, facts or approvals. No directory scan.
def save_defaults(payload,tasks=TASKS):
    if not isinstance(payload,dict):fail('DEFAULTS','常用要求格式不正确。')
    check_permission(payload)
    if payload.get('confirm_save') is not True:fail('DEFAULTS_CONFIRM','请本人确认是否将这些非授权字段保存在本机。')
    prefs={k:text(payload.get(k,''),'常用要求',maximum,True) for k,maximum in (('recipient',200),('unit_requirements',4000),('style_requirements',2000))}
    root=safe_root(tasks)/'_defaults';safe_root(root);root.mkdir(parents=True,exist_ok=True)
    version='D'+datetime.now().strftime('%Y%m%d%H%M%S')+'-'+uuid.uuid4().hex[:8]
    dest=root/(version+'.json');dest.write_bytes(encoded(prefs))
    pointer=root/'current.json'
    if pointer.is_symlink():fail('PATH_LINK','常用要求索引异常，请联系维护人员。')
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
        tmp=Path(f.name);f.write(encoded({'version':version,'sha256':digest(dest.read_bytes())}))
    os.replace(tmp,pointer)
    return {'ok':True,'version':version,'hint':'已保存常用要求。授权、资料、核对和日期不会复用；旧版本保留。'}

def load_defaults(tasks=TASKS):
    root=safe_root(tasks)/'_defaults';safe_root(root)
    p=root/'current.json'
    if not p.exists():return {'ok':True,'preferences':{}}
    if p.is_symlink():fail('PATH_LINK','常用要求索引异常，请联系维护人员。')
    value=json_read(p.read_bytes());version=value.get('version','')
    if not re.fullmatch(r'D\d{14}-[a-f0-9]{8}',version):fail('DEFAULTS','常用要求索引不正确。')
    f=root/(version+'.json')
    if f.is_symlink() or digest(f.read_bytes())!=value.get('sha256'):fail('DEFAULTS_CHANGED','常用要求已变化，请核对后重新保存。')
    return {'ok':True,'preferences':json_read(f.read_bytes())}
