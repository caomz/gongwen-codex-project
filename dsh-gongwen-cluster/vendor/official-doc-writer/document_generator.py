"""Compatibility facade for the original root-level API. No duplicate rendering logic."""
from pathlib import Path
import warnings
from official_doc_writer.generator import build_document, generate_document as generate_v2
from official_doc_writer.model import DOCUMENT_TYPES as SUPPORTED_TYPES, adapt_legacy


class OfficialDocumentGenerator:
    """Result facade for create_notice/report/etc.; old incremental add_* methods are retired."""
    def __init__(self, doc_type: str, content: dict):
        self.payload, migration = adapt_legacy(doc_type, content, origin="alternate")
        self.doc, self.report = build_document(self.payload, extra_issues=migration)
        for issue in self.report["issues"]:
            if issue["severity"] == "warning":
                warnings.warn(issue["code"] + ": " + issue["message"], UserWarning, stacklevel=2)

    def save(self, filepath: str, *, overwrite: bool = False) -> str:
        from io import BytesIO
        from official_doc_writer.generator import safe_write
        if Path(filepath).suffix.lower() != ".docx": raise ValueError("输出须为.docx")
        stream = BytesIO(); self.doc.save(stream)
        safe_write(filepath, stream.getvalue(), overwrite=overwrite)
        return str(filepath)


def create_notice(content): return OfficialDocumentGenerator("通知", content)
def create_report(content): return OfficialDocumentGenerator("报告", content)
def create_request(content): return OfficialDocumentGenerator("请示", content)
def create_letter(content): return OfficialDocumentGenerator("函", content)
def create_minutes(content): return OfficialDocumentGenerator("纪要", content)

DOCUMENT_TYPES = {name: (lambda content, kind=name: OfficialDocumentGenerator(kind, content)) for name in SUPPORTED_TYPES}


def generate_document(doc_type: str, content: dict, output_path: str, *, overwrite: bool = False) -> str:
    payload, migration = adapt_legacy(doc_type, content, origin="alternate")
    report = generate_v2(payload, output_path, overwrite=overwrite, extra_issues=migration)
    for issue in report["issues"]:
        if issue["severity"] == "warning": warnings.warn(issue["code"] + ": " + issue["message"], UserWarning, stacklevel=2)
    return str(output_path)


if __name__ == "__main__":
    from official_doc_writer.cli import generate_main
    raise SystemExit(generate_main())
