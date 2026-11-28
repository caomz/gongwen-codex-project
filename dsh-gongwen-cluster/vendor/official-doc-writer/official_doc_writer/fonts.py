"""Read-only font inventory. No installation, downloading, copying, or registry edits."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil
import subprocess
from functools import lru_cache

from .model import DEFAULT_FONTS, Issue

FONT_ALIASES = {
    "title": ("方正小标宋_GBK", "方正小标宋GBK", "方正小标宋简体", "FZXiaoBiaoSong-B05S", "FZXiaoBiaoSong-B05"),
    "body": ("仿宋", "FangSong", "仿宋_GB2312", "FangSong_GB2312"),
    "heading1": ("黑体", "SimHei"),
    "heading2": ("楷体", "KaiTi", "楷体_GB2312", "KaiTi_GB2312"),
    "page": ("宋体", "SimSun"),
}


def _key(name: str) -> str:
    return name.casefold().replace(" ", "").replace("_", "").replace("-", "")


@lru_cache(maxsize=1)
def installed_families() -> tuple[frozenset[str], str]:
    if shutil.which("fc-list"):
        try:
            result = subprocess.run(["fc-list", "--format=%{family}\n"], capture_output=True, text=True, timeout=30, check=True)
            names = frozenset(name.strip() for line in result.stdout.splitlines() for name in line.split(",") if name.strip())
            return names, "fontconfig inventory (no fallback matching)"
        except (OSError, subprocess.SubprocessError, UnicodeError):
            pass
    system = platform.system()
    if system == "Windows":
        roots = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
                 Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Microsoft/Windows/Fonts"]
    elif system == "Darwin":
        roots = [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
    else:
        roots = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts", Path.home() / ".local/share/fonts"]
    try:
        from fontTools.ttLib import TTFont, TTCollection
    except ImportError:
        return frozenset(), "unavailable: install fonttools for read-only inspection"
    names: set[str] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.suffix.lower() not in (".ttf", ".otf", ".ttc", ".otc") or not path.is_file():
                continue
            try:
                container = TTCollection(str(path), lazy=True) if path.suffix.lower() in (".ttc", ".otc") else TTFont(str(path), lazy=True)
                fonts = container.fonts if hasattr(container, "fonts") else [container]
                for font in fonts:
                    for record in font["name"].names:
                        if record.nameID in (1, 16):
                            try: names.add(record.toUnicode())
                            except (UnicodeError, LookupError): pass
                container.close()
            except Exception:
                # An unreadable third-party font must not abort inventory of other files.
                continue
    return frozenset(names), "font internal family names (OS/application activation not verified)"


def inspect_fonts(requested: dict[str, str] | None = None) -> dict:
    requested = {**DEFAULT_FONTS, **(requested or {})}
    inventory, method = installed_families()
    lookup = {_key(name): name for name in sorted(inventory)}
    result = {}
    for role, name in requested.items():
        is_standard_family = _key(name) in {_key(alias) for alias in FONT_ALIASES[role]}
        candidates = [name] + (list(FONT_ALIASES[role]) if is_standard_family else [])
        resolved = next((lookup[_key(candidate)] for candidate in candidates if _key(candidate) in lookup), None)
        result[role] = {"requested": name, "resolved": resolved, "available": resolved is not None,
                        "recognized_family": is_standard_family}
    return {"read_only": True, "method": method, "fonts": result,
            "all_available": all(item["available"] for item in result.values()),
            "limitation": "仅确认本机清单及内部family名称；不证明授权、应用实际命中、印制或国标合规。"}


def font_issues(report: dict, formal: bool) -> list[Issue]:
    issues = []
    severity = "error" if formal else "warning"
    for role, info in report["fonts"].items():
        if not info["available"]:
            issues.append(Issue(severity, "FONT_MISSING", "fonts." + role, "指定字体未在本机检测到；草稿可能由阅读软件替代，正式模式阻断"))
        if not info["recognized_family"]:
            issues.append(Issue(severity, "FONT_CUSTOM", "fonts." + role, "自定义字体不在本版公文字体family列表内，仅供草稿预览"))
        if info["available"] and info["resolved"] != info["requested"]:
            issues.append(Issue("info", "FONT_NAME_RESOLVED", "fonts." + role, "已按本机真实family名称写入，具体名称见字体检查结果"))
    return issues
