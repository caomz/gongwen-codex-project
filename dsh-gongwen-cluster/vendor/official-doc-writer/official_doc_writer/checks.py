"""Independent, read-only OOXML checks. A pass is not a visual/compliance certificate."""
from __future__ import annotations

from pathlib import Path
import re
import posixpath
from urllib.parse import unquote
import zipfile
from lxml import etree

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
      "r": "http://schemas.openxmlformats.org/package/2006/relationships"}
W = "{" + NS["w"] + "}"

R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
FOOTER_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer"


def _on(node) -> bool:
    return node is not None and node.get(W + "val", "true") not in ("0", "false", "off")


def _page_paragraphs(footer):
    """Recognize active simple/complex PAGE fields, not orphan instruction text."""
    result = []
    for paragraph in footer.xpath(".//w:p", namespaces=NS):
        found = any(re.match(r"^\s*PAGE(?:\s|$)", node.get(W + "instr", ""))
                    for node in paragraph.findall(".//" + W + "fldSimple"))
        stack = []
        for node in paragraph.iter():
            if node.tag == W + "fldChar":
                kind = node.get(W + "fldCharType")
                if kind == "begin": stack.append({"code": "", "separated": False})
                elif kind == "separate" and stack: stack[-1]["separated"] = True
                elif kind == "end" and stack:
                    field = stack.pop()
                    if field["separated"] and re.match(r"^\s*PAGE(?:\s|$)", field["code"]): found = True
            elif node.tag == W + "instrText" and stack and not stack[-1]["separated"]:
                stack[-1]["code"] += node.text or ""
        if found: result.append(paragraph)
    return result


def _active_footers(xml, sections):
    """Resolve section inheritance and footerReference -> internal relationship -> part."""
    relationships = xml.get("word/_rels/document.xml.rels")
    rels = {} if relationships is None else {node.get("Id"): node for node in relationships}
    settings = xml.get("word/settings.xml")
    even_enabled = settings is not None and _on(settings.find(W + "evenAndOddHeaders"))
    valid = even_enabled and bool(sections)
    inherited = {}
    active = []
    for section in sections:
        declared = set()
        for reference in section.findall(W + "footerReference"):
            kind = reference.get(W + "type")
            relation = rels.get(reference.get(R + "id"))
            if kind not in ("default", "even", "first") or kind in declared:
                valid = False; continue
            declared.add(kind)
            target = None
            if relation is not None and relation.get("Type") == FOOTER_REL and relation.get("TargetMode", "Internal") == "Internal":
                name = unquote(relation.get("Target", ""))
                if name and "\\" not in name and ":" not in name and "?" not in name and "#" not in name:
                    resolved = posixpath.normpath(name.lstrip("/") if name.startswith("/") else posixpath.join("word", name))
                    if resolved.startswith("word/") and resolved in xml and xml[resolved].tag == W + "ftr":
                        target = resolved
            inherited[kind] = target
            if target is None: valid = False
        required = ["default", "even"]
        if _on(section.find(W + "titlePg")): required.append("first")
        for kind in required:
            name = inherited.get(kind)
            if name is None:
                valid = False
            else:
                active.append((kind, name, xml[name]))
    return bool(valid), active


def _effective_checks(xml, active):
    """Check direct run formatting and style inheritance in our supported profile.

    Font-family equality is an XML check, NOT installed-font matching. GWMeta
    allows signatory/security-label role fonts; issuer size is user configurable.
    """
    styles = xml["word/styles.xml"]
    registry = {node.get(W + "styleId"): node for node in styles.findall(W + "style")}
    defaults = styles.find(W + "docDefaults/" + W + "rPrDefault/" + W + "rPr")
    def chain(sid):
        values, visited = [], set()
        while sid:
            if sid in visited or sid not in registry: return values, False
            visited.add(sid)
            item = registry[sid]
            values.append(item.find(W + "rPr"))
            base = item.find(W + "basedOn")
            sid = base.get(W + "val") if base is not None else None
        return values, True
    def value(layers, tag, attribute="val"):
        for layer in layers:
            if layer is not None:
                child = layer.find(W + tag)
                if child is not None and child.get(W + attribute) is not None:
                    return child.get(W + attribute)
        return None
    expected = {"GWBody": "32", "GWTitle": "44", "GWPage": "28", "GWMeta": "32",
                "GWTable": "28", "GWImprint": "28", "GWAttachmentLabel": "32",
                **{f"Heading{i}": "32" for i in range(1, 5)}}
    size_ok, font_ok, covered, runs_checked = True, True, True, 0
    parts = [xml["word/document.xml"]] + list({name: part for _, name, part in active}.values())
    for part in parts:
        for paragraph in part.xpath(".//w:p", namespaces=NS):
            node = paragraph.find(W + "pPr/" + W + "pStyle")
            sid = node.get(W + "val") if node is not None else "Normal"
            p_layers, p_valid = chain(sid)
            profile = sid
            visited = set()
            while profile not in expected and profile != "GWIssuer" and profile in registry and profile not in visited:
                visited.add(profile)
                base = registry[profile].find(W + "basedOn")
                profile = base.get(W + "val") if base is not None else None
            for run in paragraph.xpath(".//w:r[w:t]", namespaces=NS):
                text = "".join(run.xpath("./w:t/text()", namespaces=NS))
                if not text.strip(): continue
                if not p_valid or profile not in (*expected, "GWIssuer"):
                    covered = False; continue
                runs_checked += 1
                rpr = run.find(W + "rPr")
                rstyle = rpr.find(W + "rStyle") if rpr is not None else None
                r_layers, r_valid = chain(rstyle.get(W + "val")) if rstyle is not None else ([], True)
                layers = [rpr, *r_layers, *p_layers, defaults]
                if not r_valid: covered = False
                if profile in expected and value(layers, "sz") != expected[profile]: size_ok = False
                if _on(next((layer.find(W + "cs") for layer in layers if layer is not None and layer.find(W + "cs") is not None), None)):
                    if profile in expected and value(layers, "szCs") not in (None, expected[profile]): size_ok = False
                # Role-specific overrides in metadata are intentional; see not_checked.
                if profile not in ("GWMeta",):
                    for attr in ("ascii", "hAnsi", "eastAsia"):
                        wanted = value([*p_layers, defaults], "rFonts", attr)
                        actual = value(layers, "rFonts", attr)
                        if not wanted or actual != wanted: font_ok = False
    return size_ok, font_ok, covered and runs_checked > 0, runs_checked


def check_docx(path: str | Path) -> dict:
    checks: list[dict] = []
    def record(code: str, passed: bool, message: str) -> None:
        checks.append({"code": code, "passed": bool(passed), "message": message})
    target = Path(path)
    if not target.is_file() or target.stat().st_size > 50_000_000:
        raise ValueError("DOCX不存在或超过50MB检查上限")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False, huge_tree=False)
    with zipfile.ZipFile(target) as archive:
        infos = archive.infolist()
        if len(infos) > 2000 or sum(item.file_size for item in infos) > 100_000_000:
            raise ValueError("DOCX解压大小/成员数量超出安全上限")
        names = set(archive.namelist())
        if len(names) != len(infos): raise ValueError("DOCX包含重复ZIP成员")
        if "word/document.xml" not in names or "word/styles.xml" not in names:
            raise ValueError("不是有效的Word DOCX包")
        xml = {}
        for name in names:
            if name.endswith((".xml", ".rels")):
                raw = archive.read(name)
                if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                    raise ValueError("拒绝含DTD/实体声明的XML")
                xml[name] = etree.fromstring(raw, parser)
        # Validate the OPC entry graph before trusting local Word parts.
        ct_ns = "{http://schemas.openxmlformats.org/package/2006/content-types}"
        if "[Content_Types].xml" not in xml or "_rels/.rels" not in xml:
            raise ValueError("DOCX缺少内容类型或根关系")
        ct = xml["[Content_Types].xml"]
        if ct.tag != ct_ns + "Types": raise ValueError("内容类型根节点错误")
        overrides, defaults = {}, {}
        for item in ct:
            if item.tag == ct_ns + "Override":
                key = item.get("PartName", "")
                if not key.startswith("/") or key in overrides or key[1:] not in names:
                    raise ValueError("内容类型覆盖无效")
                overrides[key] = item.get("ContentType", "")
            elif item.tag == ct_ns + "Default":
                key = item.get("Extension", "")
                if not key or key in defaults: raise ValueError("默认内容类型重复或为空")
                defaults[key] = item.get("ContentType", "")
            else: raise ValueError("未知内容类型节点")
        if overrides.get("/word/document.xml") != "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml":
            raise ValueError("主文档内容类型错误")
        main_relationships = []
        for name, relations in xml.items():
            if not name.endswith(".rels"): continue
            if relations.tag != "{" + NS["r"] + "}Relationships": raise ValueError("关系根节点无效")
            ids = set()
            base = "" if name == "_rels/.rels" else posixpath.dirname(posixpath.dirname(name))
            for rel in relations:
                rid, target_name = rel.get("Id", ""), unquote(rel.get("Target", ""))
                if not rid or rid in ids: raise ValueError("关系ID重复或为空")
                ids.add(rid)
                if rel.get("TargetMode") == "External": continue
                if not target_name or any(x in target_name for x in ("\\", ":", "?", "#")):
                    raise ValueError("包内关系目标非法")
                destination = posixpath.normpath(target_name.lstrip("/") if target_name.startswith("/") else posixpath.join(base, target_name))
                if destination.startswith("../") or destination not in names:
                    raise ValueError("包内关系目标不存在")
                if name == "_rels/.rels" and rel.get("Type") == "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument":
                    main_relationships.append(destination)
        if main_relationships != ["word/document.xml"]: raise ValueError("根主文档关系无效")
        for name in names:
            if name == "[Content_Types].xml" or name.endswith("/"): continue
            if "/" + name not in overrides and name.rsplit(".", 1)[-1] not in defaults:
                raise ValueError("包内组件没有内容类型")
        from docx import Document
        try: Document(target)
        except Exception: raise ValueError("独立DOCX读取器拒绝文件包") from None
        record("OPC_PACKAGE_GRAPH", True, "内容类型、根主文档关系、包内目标及独立打开检查通过")
        root = xml["word/document.xml"]
        sections = root.xpath("//w:sectPr", namespaces=NS)
        def near(node, key, target_mm):
            try: return abs(int(node.get(W + key, "-100000")) / 1440 * 25.4 - target_mm) <= .1
            except (ValueError, AttributeError): return False
        geom = bool(sections)
        for section in sections:
            size = section.find(W + "pgSz")
            margin = section.find(W + "pgMar")
            geom = geom and near(size, "w", 210) and near(size, "h", 297)
            geom = geom and all(near(margin, key, mm) for key, mm in (("top", 37), ("bottom", 35), ("left", 28), ("right", 26)))
        record("PAGE_GEOMETRY", geom, "A4及一般版心156×225mm；仅检查XML参数")
        linked, active = _active_footers(xml, sections)
        footers = list({name: element for _, name, element in active}.values())
        fields_ok = linked and bool(active) and all(_page_paragraphs(part) for _, _, part in active)
        record("FOOTER_REFERENCES", linked, "各节实际页脚引用链有效，奇偶页启用；继承与首页单独页脚均核验")
        record("PAGE_FIELDS", fields_ok, "实际生效页脚具有完整PAGE域；不计未引用部件或孤立instrText")
        align_ok = linked and bool(active)
        for kind, _, part in active:
            expected_alignment = "left" if kind == "even" else "right"
            page_paras = _page_paragraphs(part)
            align_ok = align_ok and bool(page_paras) and all(
                paragraph.xpath("./w:pPr/w:jc/@w:val", namespaces=NS) == [expected_alignment]
                for paragraph in page_paras)
        record("PAGE_ALIGNMENT", align_ok, "PAGE域所在段落奇页右/偶页左；无直接对齐的外部样式需另行诊断")
        size_ok, font_ok, coverage, runs_checked = _effective_checks(xml, active)
        record("EFFECTIVE_RUN_SIZES", size_ok, "正文/标题/表格/页脚字号检查包括run直接格式、字符与段落样式继承")
        record("EFFECTIVE_FONT_NAMES", font_ok, "检查常规角色字体名称是否被run/字符样式覆盖；不证明实际字体命中")
        record("SUPPORTED_STYLE_COVERAGE", coverage, "所有非空文字须可归入本引擎支持的段落样式；外部DOCX不据此认证国标")
        styles = xml["word/styles.xml"]
        good_headings = True
        for level in range(1, 5):
            matches = styles.xpath(f"//w:style[@w:styleId='Heading{level}']/w:pPr/w:outlineLvl/@w:val", namespaces=NS)
            good_headings = good_headings and matches == [str(level - 1)]
        record("NATIVE_HEADINGS", good_headings, "四级原生标题样式及大纲级别存在")
        sizes = {"GWBody": "32", "GWTitle": "44", "GWPage": "28", "Heading1": "32", "Heading2": "32", "Heading3": "32", "Heading4": "32"}
        record("STYLE_SIZES", all(styles.xpath(f"//w:style[@w:styleId='{sid}']/w:rPr/w:sz/@w:val", namespaces=NS) == [size] for sid, size in sizes.items()), "正文三号、标题二号、页码四号的样式字号")
        external = []
        for name, element in xml.items():
            if name.endswith(".rels"):
                external += element.xpath("//r:Relationship[@TargetMode='External']", namespaces=NS)
        record("NO_EXTERNAL_RELATIONSHIPS", not external, "包内无远程模板/外链/远程图片关系（不是完整安全审计）")
        record("NO_EMBEDDED_FONTS_OR_MACROS", not any(name.startswith("word/fonts/") or "vbaproject" in name.lower() for name in names), "未发现嵌入字体或VBA项目")
        text = "\n".join(root.xpath("//w:t/text()", namespaces=NS))
        record("NO_CHARACTER_RULES", re.search(r"[_═─]{8,}", text) is None, "未使用长串重复字符模拟分隔线；正文中的此类字符也会触发")
        red = root.xpath("//w:pBdr/w:bottom[@w:color='FF0000']", namespaces=NS)
        record("RULE_ELEMENT", all(node.get(W + "val") == "single" for node in red), "红线（如有）使用可控的段落边框")
        record("NO_FIXED_GRID_CONFLICT", not root.xpath("//w:docGrid", namespaces=NS), "未继承默认docGrid与显式行距冲突")
        paragraphs = root.xpath("//w:body/w:p", namespaces=NS)
        counters = {"body_paragraphs": len(paragraphs), "tables": len(root.xpath("//w:tbl", namespaces=NS)),
                    "native_heading_paragraphs": len(root.xpath("//w:pPr/w:pStyle[starts-with(@w:val,'Heading')]", namespaces=NS)),
                    "page_footer_parts": len(footers), "effective_runs_checked": runs_checked}
    return {"structure_passed": all(check["passed"] for check in checks), "checks": checks, "counts": counters,
            "full_compliance_certified": False,
            "not_checked": ["可配置机关标志字号与元数据多字体角色的业务适用性", "主题字体映射及复杂脚本文字渲染", "分页后的全部可见效果", "实际字体命中及字体许可", "首页是否有正文", "22行×28字", "版记末页贴底", "事实真实性与签发权限", "实体印制及装订"]}
