"""Independent text projection for the bundled DOCX profile; no LLM or network.

Compare all ordered visible body paragraphs and table cells against normalized
source data. It is not semantic verification, rendering or a digital signature.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sys
import zipfile
from lxml import etree
import cluster as c

sys.path.insert(0, str(c.VENDOR))
from official_doc_writer.model import prepare_document, adapt_legacy

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
NORMALIZATION = 'official-doc-writer/2.0.1/canonical-json-v1'

def normalized_source(path, confirmed=False):
    raw = c.read_json(path)
    if isinstance(raw, dict) and 'body' in raw and 'schema_version' not in raw:
        raw, _ = adapt_legacy(raw.get('doc_type', ''), raw)
    if not isinstance(raw, dict): raise ValueError('文稿必须为对象')
    if confirmed: raw['user_confirmed'] = True
    return prepare_document(raw)[0]

def expected_paragraphs(data):
    result = []
    def append(text):
        if text: result.append(text)
    def blocks(items):
        for item in items:
            if item['kind'] == 'table':
                for row in item['rows']:
                    for text in row: append(text)
            else: append(item['text'])
    append(data['copy_number'])
    append((data['secret_level'] + ('★' + data['secret_period'] if data['secret_period'] else '')) if data['secret_level'] else '')
    append(data['urgency'])
    if data['header_mode'] != 'none':
        if data['header_mode'] == 'electronic': append(data['issuer_mark'])
        append(data['doc_number'] + '\t签发人：' + data['signatory'] if data['signatory'] else data['doc_number'])
    append(data['title'])
    if data['recipients']:
        recipients = '、'.join(data['recipients'])
        append(recipients + ('' if recipients.endswith(('：', ':')) else '：'))
    blocks(data['body_blocks'])
    for i, item in enumerate(data['attachments'], 1):
        append(('附件：' if i == 1 else '') + (f'{i}. ' if len(data['attachments']) > 1 else '') + item['title'])
    append(data['issuer_signature']); append(data['signed_date'])
    note = data['note']
    if note: append(note if note.startswith('（') and note.endswith('）') else '（' + note + '）')
    for i, item in enumerate(data['attachments'], 1):
        if 'body_blocks' not in item: continue
        append('附件' + (str(i) if len(data['attachments']) > 1 else ''))
        append(item['title']); blocks(item['body_blocks'])
    if data['copy_to']:
        text = '、'.join(data['copy_to'])
        append('抄送：' + text + ('' if text.endswith('。') else '。'))
    if data['print_issuer'] or data['print_date']:
        append(data['print_issuer'] + '\t' + (data['print_date'] + '印发' if data['print_date'] else ''))
    return result

def actual_paragraphs(path):
    try:
        with zipfile.ZipFile(path) as archive:
            root = etree.fromstring(archive.read('word/document.xml'), etree.XMLParser(resolve_entities=False, no_network=True))
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError):
        raise ValueError('DOCX正文不可读取') from None
    # The bundled generator does not emit revision/embedded/imported content.
    for tag in ('altChunk', 'txbxContent', 'del', 'ins', 'object', 'drawing', 'sdt'):
        if root.find('.//' + W + tag) is not None: raise ValueError('含本版不支持的内容容器')
    body = root.find(W + 'body')
    if body is None: raise ValueError('缺正文')
    result = []
    for p in body.iter(W + 'p'):
        parts = []
        # Only run content is visible text. w:pPr/w:tabs/w:tab defines
        # tab stops and must never be interpreted as a literal tab character.
        for run in p.iter(W + 'r'):
            for node in run:
                if node.tag == W + 't': parts.append(node.text or '')
                elif node.tag == W + 'tab': parts.append('\t')
                elif node.tag in (W + 'br', W + 'cr'): parts.append('\n')
        text = ''.join(parts)
        if text: result.append(text)
    return result

def verify_generation(source, docx, report):
    if not isinstance(report, dict) or report.get('normalization_version') != NORMALIZATION:
        raise ValueError('生成报告版本不支持')
    if report.get('input_file_sha256') != c.sha256(source) or report.get('output_sha256') != c.sha256(docx):
        raise ValueError('生成报告未绑定本次原稿与输出')
    confirmation = report.get('confirmation', {})
    confirmed = confirmation.get('explicit_caller_attestation') is True
    if confirmed and confirmation.get('input_file_sha256') != c.sha256(source):
        raise ValueError('生成报告确认版本不匹配')
    data = normalized_source(source, confirmed)
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    if hashlib.sha256(canonical).hexdigest() != report.get('normalized_document_sha256'):
        raise ValueError('规范化原稿哈希不匹配')
    if report.get('full_compliance_certified') is not False:
        raise ValueError('生成报告不得授予全面合规认证')
    if expected_paragraphs(data) != actual_paragraphs(docx):
        raise ValueError('DOCX可读取正文与原稿投影不一致')
    return True
