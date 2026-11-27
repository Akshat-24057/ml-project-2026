"""Shared deterministic text utilities: segmentation, numbers-in-context, years, entity names."""
import re
from numparse import normalise, extract_numbers

ORG_SUFFIX = (r"(?:Kisan FPO|FPO|Agro Producer Cooperative|Krishak Sahakari Samiti|Kisan Samiti|Farmers Producer Company|"
              r"Producer Cooperative|Cooperative|Samiti|Multispeciality Hospital|Hospital|Healthcare|Medical Centre|"
              r"Holdings|Ltd|Limited|Corp|Corporation|Technologies|Enterprises|Industries|Group|Infra|Estates|Developers|Builders|"
              r"Gardens|Enclave|Residency|Skyline|Heights|Towers|Greens|Meadows|Park|Vista|Homes|Apartments|City|Court)")
NAME_RE = re.compile(r"((?:[A-Z][a-z]+ ){0,3}[A-Z][a-z]+) " + ORG_SUFFIX + r"\b")

def split_segments(text):
    """Split into segments: table rows (label | value...) and sentences. Returns list of dict(text, is_row, cells, para)."""
    segs = []
    header = None
    for pi, para in enumerate(text.split('\n')):
        p = para.strip()
        if not p:
            header = None; continue
        if p.startswith('|'):
            cells = [c.strip() for c in p.strip('|').split('|')]
            if all(re.fullmatch(r':?-+:?', c) for c in cells if c):
                continue
            if header is None:
                header = cells
                segs.append(dict(text=p, is_row=True, cells=cells, header=None, is_header=True, para=pi))
            else:
                segs.append(dict(text=p, is_row=True, cells=cells, header=header, is_header=False, para=pi))
            continue
        header = None
        p = re.sub(r'^[-*•]\s+', '', p)
        for s in re.split(r'(?<=[.!?])\s+(?=[A-Z"\'(*₹])', p):
            if s.strip():
                segs.append(dict(text=s.strip(), is_row=False, cells=None, header=None, is_header=False, para=pi))
    return segs

YEAR_PATS = [
    (re.compile(r"\bFY\s?(\d{2})\b(?![.,]\d)"), lambda m: 2000 + int(m.group(1))),
    (re.compile(r"(?<![\d.,₹])\b(?:FY\s?)?(20\d{2})\s?[-–/]\s?(\d{2})\b(?![.,]\d)"), lambda m: int(m.group(1)) + 1),
    (re.compile(r"(?<![\d.,₹])\b(?:FY\s?|fiscal\s|year ended March\s|March\s)?(20\d{2})\b(?![.,]\d)(?!\s*(?:rupees|crore|lakh|per |quintal|acres|tonnes|apartments|units|mm\b))"), lambda m: int(m.group(1))),
]

def find_years(s):
    """Return list of (start, end, year_end) for year mentions in a string."""
    out, taken = [], []
    for pat, fn in YEAR_PATS:
        for m in pat.finditer(s):
            if any(not (m.end() <= a or m.start() >= b) for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            out.append((m.start(), m.end(), fn(m)))
    return sorted(out)

def numbers_in_segments(text):
    t = normalise(text)
    segs = split_segments(t)
    recs = []
    for si, sg in enumerate(segs):
        s = sg['text']
        nums = extract_numbers(s)
        # drop numbers that are years / part of year tokens / registration ids
        yrs = find_years(s)
        prev_end = 0
        for n in nums:
            if any(not (n['end'] <= a or n['start'] >= b) for a, b, _ in yrs) and not n['money'] and not n['pct']:
                continue
            if re.fullmatch(r'(19|20)\d\d', n['raw']):
                continue
            # 'the one realised', 'replaces the original one': the word 'one' used as a pronoun is not a figure
            if n['raw'].strip() == '1' and not n['money'] and not n['pct'] \
                    and re.search(r"\b(?:the|this|that|earlier|original|first|previous|later|revised|new|different|corrected|other|same|older|current)\s*$", s[:n['start']], re.I) \
                    and not re.match(r"\s*(?:of|in|per|%|apartments?|units?|acres?|quintals?|towers?|floors?|crore|lakh|year|season|phase|hospital|cooperative)", s[n['end']:], re.I):
                continue
            n = dict(n)
            n['seg'] = si
            n['pre'] = s[prev_end:n['start']]
            n['sent'] = s
            n['after'] = s[n['end']:n['end'] + 60]
            n['before'] = s[max(0, n['start'] - 90):n['start']]
            n['is_row'] = sg['is_row']
            if sg['is_row']:
                cells = sg['cells']
                # which cell contains the number
                pos, ci = 1, 0
                acc = 1
                for k, c in enumerate(cells):
                    idx = s.find(c, acc - 1)
                    if idx <= n['start'] < idx + len(c) + 1:
                        ci = k; break
                n['cell'] = ci
                n['label'] = cells[0]
                n['colhead'] = (sg['header'][ci] if sg['header'] and ci < len(sg['header']) else '')
                n['header'] = sg['header']
            else:
                n['cell'] = None; n['label'] = None; n['colhead'] = None; n['header'] = None
            prev_end = n['end']
            recs.append(n)
        seg_nums = [r for r in recs if r['seg'] == si]
        for r in seg_nums:
            r['_seg_nums'] = [dict(start=o['start'], end=o['end']) for o in seg_nums]
    return t, segs, recs

def org_names(text):
    names = []
    for m in NAME_RE.finditer(text):
        nm = m.group(0)
        nm = re.sub(r'^(?:The|For|Our|In|On|At|By|As|From|Its|A|An|And|Rival|Sister|Partner|Neighbour|Neighbouring) ', '', nm)
        if nm not in names:
            names.append(nm)
    return names
