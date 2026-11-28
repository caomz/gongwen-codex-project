"""Deterministic, reviewed Codex-local views; never edit or execute source notes."""
from __future__ import annotations
from pathlib import Path
import argparse
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
CLUSTER = 'dsh-gongwen-cluster'


def adapt_skill(source: str) -> str:
    """Keep the professional role verbatim except documented path rebasing."""
    source = source.replace('(../../shared/', '(../../../dsh-gongwen-cluster/shared/')
    source = source.replace('(../../docs/', '(../../../dsh-gongwen-cluster/docs/')
    source = source.replace('所有路径从provider给出的集群包根目录解析；不要猜当前目录。',
        '本项目集群根目录固定为项目根下的 dsh-gongwen-cluster/；不要依赖DSH provider或猜当前目录。')
    marker = '\n---\n'
    end = source.find(marker, 4)
    if not source.startswith('---\n') or end < 0:
        raise ValueError('INVALID_SKILL_FRONTMATTER')
    pos = end + len(marker)
    intro = '''
## Codex 项目入口（先读）
这是项目内专业 Skill，无需安装到全局，也无需运行 DSH。
**先判断入口**：用户提到“简易工作台”、基层新手或任务编号 E 开头时，先读[基层简易流程](../../../docs/基层简易流程.md)，使用 `python easy.py` 的独立数据契约；本Skill下文的旧订单、报价、复购与严格单期流程不适用于该分支。保持本角色专业职责，不让用户填技术字段、不代用户核对。简易任务不得强行转换为旧 outcome/knowledge 任务。通过inspect白名单读取选中引文，不直接打开task.json或sources扩大范围；按其readiness和文章结构执行。局部修改时使用 `python easy.py inspect <编号> --version <版本>` 读取已经验证的候选，不直接读取候选目录；只修改用户指定段落。
先读[项目工作流](../../../docs/CODEX_WORKFLOW.md)、[知识库契约](../../../dsh-gongwen-cluster/shared/knowledge-contracts.md)和[结果契约](../../../dsh-gongwen-cluster/shared/outcome-contracts.md)。Codex 不会自动追加 DSH provider 的共同契约。
项目根目录是包含 `project.py` 与 `AGENTS.md` 的目录；默认库是项目内 `公文结果知识库/`。从项目根执行 `python project.py knowledge ...`，它转发至既有受控入口；`--vault` 可显式覆盖默认库，不扫描其他目录。
下文的 `knowledge.py` 对应 `python project.py knowledge`；`outcome.py` 对应 `python project.py outcome`；下文 `<根>/scripts/` 的“根”指 `dsh-gongwen-cluster/`，不是本 Skill 目录。
未提供真实任务时只运行合成演示。不能代用户确认授权、事实或客户验收；不得为让命令通过而改确认字段或降低检查。
'''
    # Selective active integration: no wholesale legacy Skill or script execution.
    role_line=next((line for line in source[:pos].splitlines() if line.startswith('name:')), '')
    role=role_line.partition(':')[2].strip().strip('"')
    usage={
        'gongwen-orchestrator':'先判断资源需求；普通简报/总结不因参考库含10文种就扩大交付范围。',
        'gongwen-intake':'需要补要素时运行 `python project.py resources elements`，只追问缺失阻断项，不自动设今天、授权或密级。',
        'gongwen-genre':'文种判断需要示例时运行 `python project.py resources genre "报告"`（按实际文种选择）；参考结构不是强制章节。',
        'gongwen-draft':'仅在本任务需要时读取指定文种参考。不得把开头/结尾建议自动拼接，不得据模板编造依据、成绩或决策。',
        'gongwen-review':'依据资源中的要素与警示复核，不将语句模板视为事实证据；“根据/经研究决定”须有已确认依据。',
        'gongwen-layout':'预选字体可运行 `python project.py resources font-check --profile preview --family "实际字体名"`；简易submit会强制检查实际标题、正文和页码并绑定所选字面，失败时停止，禁止改字绕过。旧工程入口仍需显式全文预检；一般格式仅用general-reference预检，不自动启用红头。',
        'gongwen-docx-audit':'字体存在、字形覆盖、系统清单与实际Word/WPS渲染分别核对；版式参考不等于全标准认证。',
        'gongwen-release':'简易交付核对font_evidence与本版候选匹配；它只记录生成时字形检查，不证明当前Word/WPS渲染或字体许可。旧版本无此证据须明确说明，不改哈希追认。不携带字体文件、本机字体引用或wheel缓存进入用户材料包。'
    }
    resource=''
    if role in usage:
        resource='\n## 配套内置资源（按需）\n先读[资源使用契约](../../../docs/内置资源接入.md)。'+usage[role]+' 本地字体绑定与离线包准备仅由维护人员在实际授权后执行；不运行附件旧安装器。\n'
    return source[:pos] + intro + resource + source[pos:]


def expected(root: Path = ROOT) -> dict[str, bytes]:
    roles = json.loads((root/CLUSTER/'registry/skills.json').read_bytes())['skills']
    result = {}
    for role in roles:
        result[f'.agents/skills/{role["name"]}/SKILL.md'] = adapt_skill(
            (root/CLUSTER/role['file']).read_text(encoding='utf-8')).encode('utf-8')
    return result


def check(root: Path = ROOT) -> list[str]:
    problems = []
    for name, raw in expected(root).items():
        path = root/name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != raw:
            problems.append(name)
    return problems


def main(argv=None) -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write',action='store_true',help='Explicitly regenerate Codex views after reviewing the source; no source files changed.')
    a=p.parse_args(argv)
    if a.write:
        for name, raw in expected().items():
            target=ROOT/name
            if target.is_symlink():
                raise ValueError('SKILL_SYMLINK_REJECTED')
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(raw)
    errors=check()
    print(json.dumps({'ok':not errors,'mismatched_files':errors,'source_modified':False},ensure_ascii=False))
    return 2 if errors else 0

if __name__=='__main__':raise SystemExit(main())
