"""Copy only enumerated distributed files for tests; never enumerate a live Vault."""
from __future__ import annotations
import json
from pathlib import Path, PurePosixPath
from project_checks import read_safe


def selected_paths(root: Path) -> list[str]:
    imported=json.loads((root/'manifests/imported-source.json').read_bytes())['files']
    project=json.loads((root/'manifests/project-files.json').read_bytes())['files']
    # Duplicate/escaping entries are rejected, not silently collapsed.
    names=[e['path'] for e in imported]+list(project)
    if len(names)!=len(set(names)):raise ValueError('TEST_MANIFEST_DUPLICATE')
    allowed_prefixes=('.agents/skills/','scripts/','tests/','docs/','manifests/','resources/','easy/','公文结果知识库/15_写作参考/')
    allowed_top={'easy.py','启动工作台.bat','启动工作台.command','开始使用.md','公文结果知识库/00_基层入口.md','AGENTS.md','README.md','project.py','project.json','requirements.txt',
                 'requirements-dev.txt','.gitignore','.gitattributes','LICENSE',
                 '公文结果知识库/00_工作台/收件箱/.gitkeep',
                 '公文结果知识库/02_来源/原文/.gitkeep',
                 '公文结果知识库/02_来源/附件/.gitkeep'}
    for name in project:
        if name not in allowed_top and not name.startswith(allowed_prefixes):
            raise ValueError('TEST_PROJECT_SCOPE_REJECTED')
        rel=PurePosixPath(name)
        if rel.is_absolute() or '..' in rel.parts or any(x in rel.parts for x in ('.venv','__pycache__','.git')):
            raise ValueError('TEST_PROJECT_PATH_REJECTED')
    # The imported-source manifest itself is the reviewed fixed distribution list;
    # its content bytes are also checked against the release manifest when available.
    for name in names:
        rel=PurePosixPath(name)
        if rel.is_absolute() or '..' in rel.parts:raise ValueError('TEST_PATH_REJECTED')
    return names


def stage(root: Path, dest: Path) -> dict:
    if dest.exists() or dest.is_symlink():raise ValueError('TEST_WORKSPACE_EXISTS')
    names=selected_paths(root)
    directories=json.loads((root/'manifests/project-files.json').read_bytes()).get('required_directories',[])
    for name in directories:
        rel=PurePosixPath(name)
        if rel.is_absolute() or '..' in rel.parts or not name.startswith('公文结果知识库/'):
            raise ValueError('TEST_DIRECTORY_SCOPE_REJECTED')
    # Read the exact selected bytes first; reject missing/symlink resources before copying.
    content={name:read_safe(root,name) for name in names}
    dest.mkdir(parents=True,mode=0o700)
    for name in directories:(dest/name).mkdir(parents=True,exist_ok=True)
    for name,raw in content.items():
        target=dest/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    return {'files_copied':len(content),'empty_directories_preserved':len(directories),'unlisted_files_copied':False,'whole_vault_enumerated':False,
            'runtime_environment_copied':False}
