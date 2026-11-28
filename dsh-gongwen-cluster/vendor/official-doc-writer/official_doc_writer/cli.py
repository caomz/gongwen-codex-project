"""CLI entry points. Reports omit document body by design."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import os
import tempfile
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import shutil
import sys

from .fonts import inspect_fonts
from .model import InputError, MANUAL_CHECKS, adapt_legacy, prepare_document


def read_json(path: str) -> dict:
    file = Path(path)
    if file.stat().st_size > 2_000_000:
        raise ValueError("JSON超过2MB输入上限，请拆分文档")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise ValueError("JSON包含重复键，拒绝静默覆盖")
            result[key] = value
        return result
    def reject_constant(_): raise ValueError("JSON不允许NaN/Infinity")
    return json.loads(file.read_text(encoding="utf-8-sig"), object_pairs_hook=unique, parse_constant=reject_constant)


def _print_json(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _load(path):
    raw = read_json(path)
    if isinstance(raw, dict) and "body" in raw and "schema_version" not in raw:
        return adapt_legacy(raw.get("doc_type", ""), raw)
    return raw, []


def _failure(exc: Exception) -> int:
    if isinstance(exc, InputError):
        _print_json({"ok": False, "issues": [i.to_dict() for i in exc.issues]})
    elif isinstance(exc, FileExistsError):
        _print_json({"ok": False, "error": "输出已存在；使用新路径或显式--overwrite。"})
    elif isinstance(exc, json.JSONDecodeError):
        _print_json({"ok": False, "error": "JSON语法错误", "line": exc.lineno, "column": exc.colno})
    else:
        # Exception messages from parser/dependencies can leak document text.
        _print_json({"ok": False, "error_type": type(exc).__name__, "error": "操作失败；检查输入格式、路径、权限和依赖。未输出正文到日志。"})
    return 2


def _distinct_files(paths: list[Path]) -> None:
    """Reject lexical, symlink-resolved and hard-link aliases before publishing."""
    resolved = [path.resolve() for path in paths]
    if len(set(resolved)) != len(paths):
        raise ValueError("输入、输出、报告必须为不同文件")
    for i, left in enumerate(paths):
        for right in paths[i + 1:]:
            if left.exists() and right.exists() and os.path.samefile(left, right):
                raise ValueError("输入、输出或报告指向同一个底层文件")


def generate_files(input_path: str | Path, output_path: str | Path, *, report_path=None,
                   overwrite: bool = False, confirm: bool = False, expected_input_sha256: str | None = None,
                   expected_task: tuple | None = None) -> tuple[dict, int]:
    """One result after all checks. Never prints an intermediate success.

    Multi-file publication is not an atomic transaction. On a report write failure
    the DOCX may exist, but no success is returned. The input is never a write target.
    """
    from .generator import build_document, safe_write
    from .checks import check_docx
    source = Path(input_path).expanduser()
    output = Path(output_path).expanduser()
    report_file = Path(report_path).expanduser() if report_path else output.with_suffix(".report.json")
    if output.suffix.lower() != ".docx": raise ValueError("输出须为.docx")
    if not source.is_file(): raise FileNotFoundError(source)
    _distinct_files([source, output, report_file])
    for path in (output, report_file):
        if path.is_symlink(): raise ValueError("不写入符号链接")
        if not path.parent.is_dir(): raise FileNotFoundError("目录不存在")
        if path.exists() and not overwrite: raise FileExistsError(path)
        if path.exists() and not path.is_file(): raise ValueError("输出须为普通文件")
    original = source.read_bytes()
    input_hash = sha256(original).hexdigest()
    if expected_input_sha256 is not None and input_hash != expected_input_sha256:
        raise ValueError('生成输入不是已核对的版本')
    if expected_task and sha256(Path(expected_task[0]).read_bytes()).hexdigest() != expected_task[1]:
        raise ValueError('生成任务不是已核对的版本')
    raw, migration = _load(str(source))
    if source.read_bytes() != original: raise ValueError("读取期间输入发生变化")
    if not isinstance(raw, dict): raise ValueError("输入须为对象")
    # An editable Boolean in the document is not an authorization event.
    if raw.get("mode") == "formal" and not confirm:
        raise ValueError("正式排版须独立显式确认，user_confirmed字段本身不构成授权")
    if confirm: raw["user_confirmed"] = True
    document, report = build_document(raw, extra_issues=migration)
    buffer = BytesIO(); document.save(buffer)
    content = buffer.getvalue()
    # Audit an isolated temporary copy before exposing the final output.
    with tempfile.TemporaryDirectory(prefix="gongwen-audit-") as folder:
        candidate = Path(folder) / "candidate.docx"
        candidate.write_bytes(content)
        report["docx_checks"] = check_docx(candidate)
    report.update(input_file_sha256=input_hash, input_sha256=input_hash,
                  input_sha256_semantics="deprecated alias of input_file_sha256 (raw bytes)",
                  output_sha256=sha256(content).hexdigest(),
                  confirmation={"explicit_caller_attestation": bool(confirm),
                                "input_file_sha256": input_hash if confirm else None,
                                "human_identity_verified": False})
    if not report["docx_checks"]["structure_passed"]:
        return {"ok": False, "status": "structure_check_failed", "published": False,
                "docx_checks": report["docx_checks"]}, 3
    if source.read_bytes() != original: raise ValueError("生成期间输入发生变化；拒绝发布")
    if expected_task and sha256(Path(expected_task[0]).read_bytes()).hexdigest() != expected_task[1]:
        raise ValueError('生成期间任务版本变化')
    _distinct_files([source, output, report_file])
    safe_write(output, content, overwrite=overwrite)
    safe_write(report_file, json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8"), overwrite=overwrite)
    if source.read_bytes() != original: raise ValueError("发布期间输入被外部修改；不返回成功")
    return {"ok": True, "status": report["status"], "output": str(output),
            "report": str(report_file), "input_file_sha256": input_hash,
            "output_sha256": report["output_sha256"],
            "warnings": sum(i["severity"] == "warning" for i in report["issues"]),
            "full_compliance_certified": False}, 0


def generate_main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="公文DOCX生成；不自动认证国标合规。")
    parser.add_argument("input", help="UTF-8 JSON")
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--report")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--confirm", action="store_true", help="本地调用者显式核对声明，不是身份或签发权限认证")
    args = parser.parse_args(argv)
    try:
        result, code = generate_files(args.input, args.output, report_path=args.report,
                                      overwrite=args.overwrite, confirm=args.confirm)
        _print_json(result)
        return code
    except (InputError, OSError, ValueError, TypeError, KeyError, ImportError) as exc:
        return _failure(exc)


def validate_main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="只读校验JSON；不生成文件、不修改输入、不验证事实真伪。")
    parser.add_argument("input")
    args = parser.parse_args(argv)
    try:
        raw, migration = _load(args.input)
        _, issues = prepare_document(raw)
        _print_json({"ok": True, "scope": "data_only", "issues": [i.to_dict() for i in migration + issues], "manual_checks": MANUAL_CHECKS})
        return 0
    except (InputError, OSError, ValueError, TypeError, KeyError, ImportError) as exc:
        return _failure(exc)


def check_main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="独立只读DOCX结构检查，不是完整格式认证。")
    parser.add_argument("input")
    args = parser.parse_args(argv)
    try:
        from .checks import check_docx
        report = check_docx(args.input)
        _print_json(report)
        return 0 if report["structure_passed"] else 3
    except Exception as exc:
        return _failure(exc)


def doctor_main(argv=None, *, additional_packages=()) -> int:
    parser = argparse.ArgumentParser(description="只读依赖/字体检查，绝不自动安装。")
    parser.add_argument("--strict", action="store_true", help="字体缺失时返回2")
    parser.add_argument("--config", help="可选JSON，读取其中fonts配置")
    args = parser.parse_args(argv)
    try:
        packages = {}
        for name in ("python-docx", "lxml", "fonttools", *additional_packages):
            try: packages[name] = version(name)
            except PackageNotFoundError: packages[name] = None
        requested = read_json(args.config).get("fonts", {}) if args.config else None
        report = {"read_only": True, "python": platform.python_version(), "platform": platform.system(),
                  "packages": packages, "libreoffice_available": shutil.which("libreoffice") is not None,
                  "font_check": inspect_fonts(requested)}
        report["dependencies_available"] = all(value is not None for value in packages.values())
        report["ok"] = report["dependencies_available"] and (not args.strict or report["font_check"]["all_available"])
        report["font_policy"] = "required" if args.strict else "warning_only"
        _print_json(report)
        return 0 if report["ok"] else 2
    except Exception as exc:
        return _failure(exc)
