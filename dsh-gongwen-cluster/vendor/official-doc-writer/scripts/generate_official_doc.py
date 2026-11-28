"""v1 default entry: preserved as an adapter, not a second generator."""
from pathlib import Path
import sys
import warnings
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from official_doc_writer.generator import build_document
from official_doc_writer.model import adapt_legacy
from official_doc_writer.cli import generate_main


def create_official_document(doc_type, content):
    payload, migration = adapt_legacy(doc_type, content, origin="default")
    document, report = build_document(payload, extra_issues=migration)
    for issue in report["issues"]:
        if issue["severity"] == "warning":
            warnings.warn(issue["code"] + ": " + issue["message"], UserWarning, stacklevel=2)
    return document


if __name__ == "__main__":
    raise SystemExit(generate_main())
