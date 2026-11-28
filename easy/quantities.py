"""Conservative numeric comparison; normalization is not arithmetic or semantic proof.
Dates are full calendar tokens; quantities keep their sign and unit. No scale conversion.
Only whitespace, Unicode width/minus and exact decimal representations are normalized.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
import re
import unicodedata

DATE = re.compile(r'(?<!\d)(\d{4})\s*(?:年|[-/.])\s*(\d{1,2})\s*(?:月|[-/.])\s*(\d{1,2})\s*日?(?!\d)')
# Longest matches first: 个百分点 must not collapse to 个, 台次 must not become 台.
# This is an explicit, finite vocabulary, not complete Chinese quantity understanding.
BASE_UNITS = (
    '元','人次','人天','人','户','份','批次','批','套','台次','台','辆次','辆','处','家','所',
    '项','个','件','次','吨','亩','千克','公斤','公里','千米','平方米','平方公里','立方米',
    '小时','分钟','工作日','天','年','月','日','倍','个百分点','百分比点','个社区','个村',
    '个项目','个单位','村','社区','册','本','张','笔','宗','间','场','座','组','名','米','升',
    '%','‰','‱')
SCALED_UNITS = tuple(scale+unit for scale in ('千','万','亿')
                     for unit in ('元','人次','人','户','份','套','台次','台','辆','项','件','吨','亩'))
UNITS = sorted(set(BASE_UNITS + SCALED_UNITS), key=lambda s:(-len(s),s))
QUANTITY = re.compile(r'(?<![\d.])([+\-]?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*'
                      + '(' + '|'.join(re.escape(u) for u in UNITS) + ')?')


def tokens(value: str) -> set[str]:
    value = unicodedata.normalize('NFKC', value).translate(str.maketrans({'−':'-','﹣':'-','‑':'-'}))
    found = set()
    def calendar(match):
        try:
            d = date(*(int(match.group(i)) for i in (1,2,3)))
        except ValueError:
            # Never silently treat an impossible date as a valid collection of numbers.
            found.add('invalid-date:' + match.group(0))
        else:
            found.add('date:' + d.isoformat())
        return ' ' * len(match.group(0))
    rest = DATE.sub(calendar, value)
    for m in QUANTITY.finditer(rest):
        raw = re.sub(r'\s+', '', m.group(1)).replace(',', '')
        try:
            n = Decimal(raw)
            normalized = format(n, 'f')
            if '.' in normalized: normalized = normalized.rstrip('0').rstrip('.')
            if n == 0: normalized = '0'
        except InvalidOperation:
            normalized = raw
        found.add('quantity:' + normalized + ':' + (m.group(2) or ''))
    return found
