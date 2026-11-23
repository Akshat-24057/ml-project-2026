"""Helpers to attach meaning to numbers: categories by keyword binding, time (current/previous), originals, neighbours."""
import re
from textutil import find_years

REL_PREV = re.compile(r"(a year earlier|year earlier|previous (?:year|season|financial year|fiscal)|the year before|a season earlier|"
                      r"prior year|comparison year|last season|last year|preceding|baseline|earlier year|"
                      r"before the period under review|season before|launch)", re.I)
ORIG = re.compile(r"((?:first|initially|originally)\s+(?:been\s+)?(?:reported|stated|announced|published|recorded|given|shown|put|presented|disclosed|estimated)|"
                  r"provisional(?:ly)?|earlier (?:reported|stated) (?:as|at)|reported earlier as|preliminary)\b[^.]{0,40}$", re.I)
REVISED = re.compile(r"(revis|correct|restat|replac|amend|updat)", re.I)

def is_original(n):
    return bool(ORIG.search(n['pre'][-90:])) or bool(ORIG.search(n['before'][-70:]) and not REVISED.search(n['pre']))

def time_tag(n, cur_year, segs=None):
    """Return ('prev'|'cur'|'fut', year or None) by nearest temporal token in the segment."""
    s = n['sent']; pos = n['start']
    if re.search(r"\b(?:to|reach(?:ed|ing)?)\s*$", n['pre']) and re.search(r"\bfrom\b", n['before']):
        # 'from X ... to Y' : Y is the later value
        after_years = [y for a, b, y in find_years(s[n['end']:n['end'] + 30])]
        if not after_years or cur_year is None or after_years[0] >= cur_year:
            return 'cur', cur_year
    toks = []
    for a, b, y in find_years(s):
        toks.append((a, b, y))
    for m in REL_PREV.finditer(s):
        toks.append((m.start(), m.end(), 'prev'))
    # a temporal token binds only to numbers with no other number in between
    others = [(o['start'], o['end']) for o in n.get('_seg_nums', []) if o['start'] != n['start']]
    def blocked(t):
        a, b, _ = t
        lo, hi = (b, n['start']) if b <= pos else (n['end'], a)
        return any(lo <= os_ and oe <= hi for os_, oe in others)
    toks = [t for t in toks if not blocked(t)]
    # relative markers after the number must be in the same clause
    toks = [t for t in toks if not (t[0] >= n['end'] and t[2] == 'prev' and re.search(r"[,;]", s[n['end']:t[0]]))]
    if not toks:
        return 'cur', None
    def dist(t):
        a, b, _ = t
        if b <= pos: return pos - b
        return 0.7 * (a - n['end'])
    t = min(toks, key=dist)
    y = t[2]
    if y == 'prev': return 'prev', None
    if cur_year is None: return 'cur', y
    if y < cur_year: return 'prev', y
    if y > cur_year: return 'fut', y
    return 'cur', y

NEG = re.compile(r"\bnot\s+(?:be\s+)?(?:counted\s+|included\s+|treated\s+|read\s+)?(?:within\s+|in\s+|as\s+|part\s+of\s+)?(?:the\s+|a\s+)?(?:\w+\s+)?$", re.I)

def bind_category(n, cats, next_start=None):
    """cats: list of (name, regex). Post-binding ('Rs X earned from KEY'), else last keyword in pre, else label."""
    after = n['after'][:55]
    for name, rx in cats:
        m = re.match(r"^[\s,]*(?:per \w+ )?(?:was |were |is )?(?:earned |received |came |brought in |contributed |raised )?(?:from|of|for|on|towards|in)\s+(?!which)(?:the |its |our )?(?:[\w-]+ ){0,2}?" + rx, after, re.I)
        if m: return name, 'post'
    def scan(txt):
        best, bpos = None, -1
        for name, rx in cats:
            for m in re.finditer(rx, txt, re.I):
                if NEG.search(txt[max(0, m.start() - 40):m.start()]):
                    continue
                if re.search(r"(?:stream|line|item|figure) (?:from|than) (?:the |its )?$", txt[max(0, m.start() - 30):m.start()], re.I) and not re.search(r"\bwhich\b", txt[m.end():]):
                    continue
                if m.end() >= bpos:
                    bpos, best = m.end(), name
        return best
    best = scan(((n['colhead'] or '') + ' ' + (n['label'] or '')) if n['is_row'] else n['pre'])
    if best: return best, 'pre'
    if not n['is_row']:
        best = scan(n['before'])
        if best: return best, 'before'
    return None, None

def doc_cur_year(text, maxyear=2030):
    ys = [y for _, _, y in find_years(text) if 2000 < y <= maxyear]
    return max(ys) if ys else None
