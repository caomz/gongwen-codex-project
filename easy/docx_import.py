"""Strict plain DOCX import with stdlib only. Does not repair or render user files.
Validate the OPC entry graph first. Reject unsupported content explicitly instead of
silently treating cached/hidden/conditional content as visible confirmed facts.
"""
from io import BytesIO
from pathlib import PurePosixPath
import posixpath
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zipfile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R = '{http://schemas.openxmlformats.org/package/2006/relationships}'
CT = '{http://schemas.openxmlformats.org/package/2006/content-types}'
OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument'
MAIN = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'
RELTYPE = 'application/vnd.openxmlformats-package.relationships+xml'


def read_plain_docx(raw):
    # Late import prevents a circular dependency and preserves the public error type.
    from .core import fail
    try:
        with zipfile.ZipFile(BytesIO(raw)) as z:
            infos = z.infolist(); names = [i.filename for i in infos]; name_set = set(names)
            if len(names) != len(name_set) or len(names)>1000 or sum(i.file_size for i in infos)>20*1024*1024:
                fail('DOCX_SIZE','Word内部结构异常或解压过大，请使用核对后的普通文本。')
            if any(i.flag_bits & 1 for i in infos):fail('DOCX_ENCRYPTED','不读取加密文档，请由有权限人员处理。')
            if any(n.startswith('/') or '\\' in n or '..' in n.split('/') for n in names):
                fail('DOCX_PATH','Word包内路径异常。')
            if not {'[Content_Types].xml','_rels/.rels','word/document.xml'} <= name_set:
                fail('DOCX_INVALID','Word包不完整，请在办公软件中核对并另存干净副本。')
            cache = {}
            def xml(n):
                if n not in cache:
                    data=z.read(n)
                    if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
                        fail('DOCX_XML','不读取带自定义实体的Word文件。')
                    cache[n] = ET.fromstring(data)
                return cache[n]
            ct=xml('[Content_Types].xml')
            if ct.tag!=CT+'Types':fail('DOCX_INVALID','Word内容类型入口无效。')
            defaults, overrides = {}, {}
            for e in ct:
                if e.tag==CT+'Default':
                    key=e.get('Extension'); dest=defaults
                elif e.tag==CT+'Override':
                    key=e.get('PartName'); dest=overrides
                else:fail('DOCX_INVALID','Word内容类型定义不受支持。')
                if not key or key in dest or not e.get('ContentType'):
                    fail('DOCX_INVALID','Word内容类型定义重复或不完整。')
                dest[key]=e.get('ContentType')
            def content_type(n):return overrides.get('/'+n, defaults.get(n.rsplit('.',1)[-1]))
            if content_type('word/document.xml')!=MAIN or content_type('_rels/.rels')!=RELTYPE:
                fail('DOCX_INVALID','Word主文档或关系文件类型错误。')
            for n in names:
                if not n.endswith('/') and n!='[Content_Types].xml' and not content_type(n):
                    fail('DOCX_INVALID','Word存在未声明类型的文件部件。')
            relationships={}
            for n in names:
                if not n.endswith('.rels'):continue
                root=xml(n)
                if root.tag!=R+'Relationships':fail('DOCX_INVALID','Word关系文件结构错误。')
                ids=set(); relationships[n]=[]
                for e in root:
                    if e.tag!=R+'Relationship' or not e.get('Id') or e.get('Id') in ids:
                        fail('DOCX_INVALID','Word关系编号缺失或重复。')
                    ids.add(e.get('Id'))
                    if not e.get('Type') or not e.get('Target'):fail('DOCX_INVALID','Word关系不完整。')
                    if e.get('TargetMode')=='External':
                        # Plain hyperlinks need not be fetched. External main/style links cannot be imported.
                        if not e.get('Type').endswith('/hyperlink'):
                            fail('DOCX_COMPLEX','Word依赖外部内容，不联网补读，请制作核对后的文本副本。')
                        continue
                    if e.get('TargetMode') not in (None,'Internal'):
                        fail('DOCX_INVALID','Word关系模式错误。')
                    target=unquote(e.get('Target'))
                    if urlsplit(target).scheme or '\\' in target or '?' in target or '#' in target:
                        fail('DOCX_INVALID','Word内部关系目标无效。')
                    base='' if n=='_rels/.rels' else str(PurePosixPath(n).parent.parent)
                    full=posixpath.normpath(posixpath.join(base,target)) if not target.startswith('/') else target.lstrip('/')
                    if full.startswith('../') or full not in name_set:
                        fail('DOCX_INVALID','Word关系指向缺失文件。')
                    relationships[n].append((e.get('Type'),full))
            office=[target for typ,target in relationships['_rels/.rels'] if typ==OFFICE]
            if office!=['word/document.xml']:fail('DOCX_INVALID','Word主文档入口无效。')
            if any(n.startswith(('word/comments','word/footnotes','word/endnotes','word/embeddings/','word/vba')) for n in names):
                fail('DOCX_COMPLEX','资料含批注、脚注或嵌入对象，本版不能完整读取；请保留原稿并核对文本副本。')
            root=xml('word/document.xml')
            if root.tag!=W+'document' or root.find(W+'body') is None:
                fail('DOCX_INVALID','Word缺少有效正文入口。')
            bad={'ins','del','moveFrom','moveTo','drawing','pict','txbxContent','altChunk','fldChar','instrText','fldSimple',
                 'vanish','webHidden','specVanish','sdt','AlternateContent','contentPart','object','sym','subDoc',
                 'softHyphen','ptab','ruby'}
            if any(e.tag.rsplit('}',1)[-1] in bad for e in root.iter()):
                fail('DOCX_COMPLEX','资料含隐藏文本、自动域、修订或其他不支持内容。请对照原件制作纯文本副本。')
            def crossed(node):
                return node is not None and any(e.tag in (W+'strike',W+'dstrike') and e.get(W+'val','1') not in ('0','false','off') for e in node.iter())
            if crossed(root):fail('DOCX_COMPLEX','正文包含删除线，直接提取会丢失作废标记；请核对后制作文本副本。')
            if root.find('.//'+W+'numPr') is not None:fail('DOCX_NUMBERING','资料使用自动编号或项目符号，本版不推测编号；请在原软件核对并转为带编号的纯文本。')
            if root.find('.//'+W+'tbl') is not None:fail('DOCX_TABLE','本版只读取普通段落。请按行核对表头、单位和期间，再提供文本。')
            # Follow the actual styles relationship, including inherited and default styles.
            style_targets=[target for typ,target in relationships.get('word/_rels/document.xml.rels',[]) if typ.endswith('/styles')]
            if len(style_targets)>1:fail('DOCX_INVALID','Word样式关系不唯一。')
            if style_targets:
                styles=xml(style_targets[0])
                if styles.tag!=W+'styles':fail('DOCX_INVALID','Word样式入口无效。')
                style_map={}
                for st in styles.findall(W+'style'):
                    sid=st.get(W+'styleId')
                    if not sid or sid in style_map:fail('DOCX_INVALID','Word样式标识重复或缺失。')
                    style_map[sid]=st
                active={e.get(W+'val') for e in root.iter() if e.tag in (W+'pStyle',W+'rStyle')}
                active|={sid for sid,st in style_map.items() if st.get(W+'default') in ('1','true','on')}
                defaults_node=styles.find(W+'docDefaults')
                def hidden(node):
                    return node is not None and any(e.tag in (W+'vanish',W+'webHidden') and e.get(W+'val','1') not in ('0','false','off') for e in node.iter())
                if defaults_node is not None and defaults_node.find('.//'+W+'numPr') is not None:
                    fail('DOCX_NUMBERING','默认段落格式含自动编号，请核对编号并转为文本，不能静默省略。')
                if crossed(defaults_node):fail('DOCX_COMPLEX','默认文字格式含删除线，请核对原件后制作文本副本。')
                if hidden(defaults_node):fail('DOCX_COMPLEX','Word默认样式含隐藏文字，不能当作普通可见正文导入。')
                def visit(sid,trail):
                    if sid not in style_map:fail('DOCX_INVALID','Word使用了缺失的样式。')
                    if sid in trail:fail('DOCX_INVALID','Word样式继承出现循环。')
                    st=style_map[sid]
                    if st.find('.//'+W+'numPr') is not None:fail('DOCX_NUMBERING','使用的段落样式含自动编号，不能省略编号后当作普通事实。请核对文本副本。')
                    if crossed(st):fail('DOCX_COMPLEX','使用的样式或父样式含删除线，不能丢掉标记后导入为普通事实。')
                    if hidden(st):fail('DOCX_COMPLEX','实际使用的样式或父样式包含隐藏文字；请先核对并制作文本副本。')
                    parent=st.find(W+'basedOn')
                    if parent is not None:visit(parent.get(W+'val'),trail|{sid})
                for sid in active:visit(sid,set())
            elif any(e.tag in (W+'rStyle',W+'pStyle') for e in root.iter()):
                fail('DOCX_INVALID','正文使用样式，但样式部件没有有效关系。')
            paragraphs=[]
            for p in root.find(W+'body').iter(W+'p'):
                value=''.join('\u2011' if e.tag==W+'noBreakHyphen' else '\t' if e.tag==W+'tab' else '\n' if e.tag in (W+'br',W+'cr') else e.text or ''
                              for e in p.iter() if e.tag in (W+'t',W+'tab',W+'br',W+'cr',W+'noBreakHyphen'))
                if value.strip():paragraphs.append(value.strip())
            return paragraphs
    except (zipfile.BadZipFile,KeyError,ET.ParseError,OSError,ValueError,RecursionError) as e:
        from .core import EasyError
        if isinstance(e,EasyError):raise
        fail('DOCX_INVALID','无法读取有效的普通DOCX，未尝试修复或改变原稿。')
