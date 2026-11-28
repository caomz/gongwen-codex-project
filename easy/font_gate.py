"""Selected-face text coverage at actual delivery boundaries; no license/render claims.
A historical report describes generation time. It does not prove the receiving
computer has the same font and never installs or embeds a font.
"""
from __future__ import annotations
import re
import sys


def sample_text(task, candidate):
    from . import core
    # The exact title and generated sections, plus all possible numeric page labels.
    return '\n'.join([candidate['title'],*[b['text'] for b in core.article_blocks(task,candidate)],'— 0123456789'])


def check(task, candidate, font):
    from . import core
    sys.path.insert(0,str(core.ROOT/'scripts'))
    from local_resources import preview_text_evidence, ResourceError
    try:
        result=preview_text_evidence(font,sample_text(task,candidate),root=core.ROOT)
    except ResourceError as exc:
        core.fail(exc.code,exc.hint)
    except (OSError,ValueError):
        core.fail('FONT_CHECK','无法完成本次全文字形检查，未交付候选稿。请维护人员核对字体。')
    result['candidate_sha256']=core.digest(core.encoded(candidate))
    result['document_sha256']=core.digest(core.encoded(core.document_payload(task,candidate,font)))
    return result


def validate_saved(task, candidate, report):
    """Validate historical evidence bindings. Not a signature or current-OS check."""
    from . import core
    value=report.get('font_evidence')
    try:
        if not isinstance(value,dict) or value.get('schema')!='preview-font-evidence/1':raise ValueError()
        sample=sample_text(task,candidate)
        expected={'family':report['preview_font'],'text_sha256':core.digest(sample.encode('utf-8')),
                  'codepoints_checked':len({ord(c) for c in sample if not c.isspace()}),
                  'candidate_sha256':core.digest(core.encoded(candidate)),
                  'document_sha256':core.digest(core.encoded(core.document_payload(task,candidate,report['preview_font']))),
                  'sample_covered':True,'missing_codepoints':[],'system_file_identified':True,
                  'license_verified':False,'application_render_verified':False,'full_compliance_certified':False}
        if any(value.get(k)!=v or type(value.get(k))!=type(v) for k,v in expected.items()):raise ValueError()
        if not re.fullmatch('[a-f0-9]{64}',value.get('file_sha256','')):raise ValueError()
        if type(value.get('face_index')) is not int or not 0<=value['face_index']<32:raise ValueError()
        if type(value.get('operator_authorization')) is not bool:raise ValueError()
        if value.get('selection') not in ('system-inventory','explicit-binding'):raise ValueError()
        if value['selection']=='explicit-binding':
            if value['operator_authorization'] is not True or not re.fullmatch('[a-f0-9]{64}',value.get('binding_sha256','')):raise ValueError()
        elif value.get('binding_sha256') is not None:raise ValueError()
        if not isinstance(value.get('method'),str) or not value['method']:raise ValueError()
    except (ValueError,KeyError,TypeError):
        core.fail('FONT_EVIDENCE','本次字形检查记录缺失或不对应候选稿，请保留旧版并重新生成。')
