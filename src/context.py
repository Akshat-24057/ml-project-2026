"""Helpers to attach meaning to numbers: categories by keyword binding, time (current/previous), originals, neighbours."""
import re
from textutil import find_years

REL_PREV = re.compile(r"(a year earlier|year earlier|previous (?:year|season|financial year|fiscal)|the year before|a season earlier|"
                      r"prior year|comparison year|last season|last year|preceding|baseline|earlier year|"
                      r"before the period under review|season before|launch)", re.I)
ORIG = re.compile(r"((?:earlier|original|previous) (?:figure|number|price|count|estimate)[^.]{0,30}(?:reported|stated|given|put) (?:as|at)\s*|replaces? the (?:original|earlier)(?: [\w-]+){0,4}? (?:of|at)\s*(?:Rs\.?|INR|₹)?\s*|earlier (?:disclosure|filing|report|statement)[^.]{0,30}(?:put|gave|showed|reported|stated)[^.]{0,25}|previously (?:reported|stated|put|given)[^.]{0,15}|(?:first|initially|originally)\s+(?:been\s+)?(?:reported|stated|announced|published|recorded|given|shown|put|presented|disclosed|estimated)|"
                  r"provisional(?:ly)?|earlier (?:reported|stated) (?:as|at)|reported earlier as|preliminary)\b[^.]{0,40}$", re.I)
REVISED = re.compile(r"(revis|correct|restat|replac|amend|updat|true (?:count|figure|number|total)|actual (?:count|figure|number)|later showed|reconcil)", re.I)

POST_ORIG = re.compile(r"^[^.;]{0,15}?,?\s*but (?:that|the|this) (?:figure|number|count|total|amount|price|value) (?:was|has been) (?:later |since |subsequently )?(?:revised|corrected|restated|superseded|replaced)|^[^.;]{0,25}?(?:was|has been) (?:later|subsequently) (?:revised|corrected|restated)|^[^.;]{0,25}?(?:was|were|had been)\s+(?:reported\s+)?(?:first|originally|initially)\s+(?:reported|stated|given)|^[^.;]{0,25}?(?:was|were)\s+reported\s+originally|^[^.;]{0,30}?\b(?:has|have)\s+(?:since\s+)?been\s+(?:revised|superseded|replaced|corrected|restated)|^[^.;]{0,20}?\(original(?:ly)?|^[^.;|]{0,30}original superseded", re.I)

def is_original(n):
    if n.get('is_row') and re.search(r"original|superseded|first reported|initially reported|provisional", (n.get('label') or ''), re.I) and not re.search(r"revised|corrected|restated", (n.get('label') or ''), re.I):
        return True
    if POST_ORIG.search(n['after'][:60]): return True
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
        if re.search(r"(?:registered|founded|established|incorporated|launched|set up|formed)(?: in)?\s*$|since\s*$|in\s+(?:possession|handover)", s[max(0, a - 25):a], re.I):
            continue
        toks.append((a, b, y))
    for m in REL_PREV.finditer(s):
        toks.append((m.start(), m.end(), 'prev'))
    # a temporal token binds only to numbers with no other number in between
    others = [(o['start'], o['end']) for o in n.get('_seg_nums', []) if o['start'] != n['start']]
    def blocked(t):
        a, b, _ = t
        lo, hi = (b, n['start']) if b <= pos else (n['end'], a)
        return any(lo <= os_ and oe <= hi for os_, oe in others)
    all_toks = list(toks)
    toks = [t for t in toks if not blocked(t)]
    if not toks and all_toks:
        # sentence-level scope, e.g. "In FY21, revenue was X, and N admissions that year"
        toks = [t for t in all_toks if t[1] <= pos]
    if any(t[1] <= pos for t in toks):
        toks = [t for t in toks if t[1] <= pos or not re.search(r"[,;]", s[n['end']:t[0]])]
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

NEG = re.compile(r"\bnot\s+(?:be\s+)?(?:(?:counted|included|treated|read|considered|classed|reported)\s+)?(?:(?:within|in|as|part\s+of|under)\s+)?(?:(?:the|a|an|its|our)\s+)?(?:(?:total|overall|core)\s+)?$", re.I)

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
                if re.search(r"(?:stream|line|item|figure|separate|distinct|different|apart)(?: \w+)? (?:from|than) (?:the |its )?$", txt[max(0, m.start() - 30):m.start()], re.I) and not re.search(r"\bwhich (?:brought|earned|contributed|came|generated|was|were)", txt[m.end():]):
                    continue
                if m.end() >= bpos:
                    bpos, best = m.end(), name
        return best
    best = (scan(n['label'] or '') or scan(n['colhead'] or '')) if n['is_row'] else scan(n['pre'])
    if best: return best, 'pre'
    if not n['is_row']:
        best = scan(n['before'])
        if best: return best, 'before'
    return None, None

def doc_cur_year(text, maxyear=2030):
    ys = [y for _, _, y in find_years(text) if 2000 < y <= maxyear]
    return max(ys) if ys else None
