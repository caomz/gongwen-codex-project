"""Cross-contract critical-fact coverage regression, independent of the vault."""
from pathlib import Path
import json,shutil,sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import outcome as o

def test_critical_fact_on_heading_only_does_not_count_as_substantive_coverage(tmp_path):
    case=tmp_path/'case';shutil.copytree(ROOT/'examples/outcome-demo',case)
    p=case/'draft-map.json';m=json.loads(p.read_bytes())
    m['blocks'][0]['fact_ids']=['F1'];m['blocks'][1]['fact_ids']=['F2']
    p.write_text(json.dumps(m,ensure_ascii=False)+'\n',encoding='utf8')
    with pytest.raises(o.OutcomeError,match='CRITICAL_FACT_OMITTED'):
        o.check_case(case,case/'order.json',case/'context.json',case/'document.json',p)
