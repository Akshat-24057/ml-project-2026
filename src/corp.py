import re
from textutil import numbers_in_segments, find_years
from context import is_original, REVISED, NEG

CO_SUFFIX = r"(?:Holdings|Ltd|Limited|Corp|Corporation|Technologies|Enterprises|Industries|Group|Foods|Systems|Solutions|Pharma|Motors|Textiles|Infotech|Agro|Retail|Logistics|Labs|Industries)"

def companies(text):
    out = []
    for m in re.finditer(r"\b([A-Z][a-z]+) " + CO_SUFFIX + r"\b", text):
        w = m.group(1)
        if w in ('The', 'Rival', 'Its', 'Our', 'For', 'Peer'): continue
        if w not in out: out.append(w)
    return out

METRICS = [
    ('fcst', r"guid|forecast|outlook|expects?|projected|target|plan(?:s|ned)? (?:for|revenue)"),
    ('mcap', r"market capitali[sz]ation|market cap|values? (?:the group|it|the company) at|valuation"),
    ('capex', r"capital expenditure|capex|new facility|set aside"),
    ('totexp', r"total expenses|wider figure|that wider|all-in|total costs?"),
    ('net', r"net profit|profit after tax|PAT\b|net income|bottom line"),
    ('oploss', r"operating loss"),
    ('opprof', r"operating profit|operating cushion|EBIT\b|operating income|operating margin of"),
    ('opex', r"operating (?:expenses|costs?)|opex|running costs|spending|spent|on operations|cost base|(?<!finance )(?<!financing )costs?\b(?! discipline)"),
    ('rev', r"revenue|top line|top-line|sales|turnover|earned|booked"),
]

def metric_first(txt):
    """first metric keyword in a clause (the clause subject)."""
    best, bp = None, 10**9
    for name, rx in METRICS:
        for m in re.finditer(rx, txt, re.I):
            if NEG.search(txt[max(0, m.start() - 40):m.start()]): continue
            if m.start() < bp:
                bp, best = m.start(), name
    return best

def metric_of(txt):
    best, bp = None, -1
    for name, rx in METRICS:
        for m in re.finditer(rx, txt, re.I):
            if NEG.search(txt[max(0, m.start() - 40):m.start()]): continue
            if m.end() > bp or (m.end() == bp and name in ('totexp', 'net', 'fcst')):
                bp, best = m.end(), name
    return best

REL_FOLLOW = re.compile(r"(?:the )?(?:following|next|subsequent) (?:year|period|fiscal|financial year)|a year later|the year after", re.I)
REL_PREV = re.compile(r"a year earlier|the year before|previous year|preceding year|prior year|a year before", re.I)

def extract(text):
    t, segs, recs = numbers_in_segments(text)
    cos = companies(t)
    main = cos[0] if cos else None
    rivals = cos[1:]
    # --- per segment context: section header, entity, year context
    seg_info = []
    section = ''
    ctx_year = None
    qa_year = None
    last_year_mentioned = None
    for sg in segs:
        s = sg['text']
        is_head = (not sg['is_row']) and not re.search(r"\d{3,}|[₹]", s) and (s.startswith('**') or (s.endswith(':') and len(s) < 80))
        if is_head:
            section = s
        ys = [y for _, _, y in find_years(s) if 2000 < y < 2035 and not re.search(r"founded|established|incorporated", s, re.I)]
        if s.startswith('Q:') and ys:
            qa_year = ys[-1]
        seg_info.append(dict(section=section, is_head=is_head, years=ys, qa_year=qa_year))
    # rival flags per segment
    def is_rival_text(s):
        return any(re.search(r"\b%s\b" % re.escape(r), s) for r in rivals) or bool(re.search(r"\brival\b|\bpeer\b|competitor", s, re.I))
    facts = []   # (year, metric, value, kind)
    last_orig_metric = None; last_orig_year = None
    running_year = None
    max_year = None
    last_fact_year = None
    prev_seg_explicit = False
    for si, sg in enumerate(segs):
        info = seg_info[si]
        s = sg['text']
        if info['is_head']:
            ys = [y for _, _, y in find_years(s) if 2000 < y < 2035]
            if ys and not re.search(r"guid|forecast|outlook", s, re.I):
                running_year = ys[-1]; max_year = max(max_year or 0, ys[-1])
            continue
        seg_nums = [n for n in recs if n['seg'] == si]
        sec = info['section']
        sec_rival = bool(rivals) and is_rival_text(sec) and not (main and re.search(r"\b%s\b" % re.escape(main), sec))
        # update running year: explicit years in this segment
        yrs_here = find_years(s)
        seg_last_metric = None
        for n in seg_nums:
            lab = ((n['colhead'] or '') + ' | ' + (n['label'] or '')) if n['is_row'] else ''
            # ---- entity
            if n['is_row']:
                ent_txt = n['label'] or ''
                if rivals and any(re.search(r"\b%s\b" % re.escape(r), ent_txt) for r in rivals): continue
                if rivals and n['colhead'] and any(re.search(r"\b%s\b" % re.escape(r), n['colhead']) for r in rivals): continue
                if sec_rival and not (main and re.search(r"\b%s\b" % re.escape(main), ent_txt)): continue
            else:
                if sec_rival and not (main and re.search(r"\b%s\b" % re.escape(main), s)): continue
                # nearest company mention before the number within the sentence
                b = s[:n['start']]
                pr = max([m.end() for r in rivals for m in re.finditer(r"\b%s\b" % re.escape(r), b)] + [-1])
                pm = max([m.end() for m in re.finditer(r"\b%s\b" % re.escape(main), b)] + [-1]) if main else -1
                if pr > pm: continue
                if pr < 0 and pm < 0 and rivals and any(re.search(r"\b%s\b" % re.escape(r), s) for r in rivals):
                    # rival mentioned only after the number: e.g. 'X, against Rival's Y' -> keep
                    pass
                if pr < 0 and pm < 0 and si > 0 and re.match(r"^(?:Its|It|Their)\b", s):
                    prev_s = segs[si - 1]['text']
                    if is_rival_text(prev_s) and not (main and re.search(r"\b%s\b" % re.escape(main), prev_s)): continue
            # ---- metric
            if n['is_row']:
                cells_before = ' '.join(c for c in re.split(r"\|", n['sent'][:n['start']]) if c.strip())
                metric = metric_of(cells_before) or metric_of(n['colhead'] or '') or metric_of(sec)
            else:
                pre = n['pre']
                clauses = [c for c in re.split(r",\s*|;\s*|\bbut\b|\bwhile\b|\bwhereas\b", pre) if c.strip()]
                clauses = [c for c in clauses if not re.match(r"^\s*(?:meaning|i\.e\.|that is|defined as|which is struck|which is the|which (?:also )?includes?|including|which also|that also|depreciation|and tax|interest)", c, re.I)]
                metric = None
                for c in reversed(clauses):
                    metric = metric_first(c)
                    if metric: break
                if metric is None and seg_last_metric and not re.search(r"[a-z]{4,}", re.sub(r"\b(?:in|and|FY|fiscal|the|year|ended|March|to|then|of)\b", "", pre)):
                    metric = seg_last_metric
                if metric is None:
                    metric = metric_of(n['before'][-120:])
                # post binding '... of Rs X, which put ...' rarely; 'Rs X in revenue'
                m2 = re.match(r"^\s*(?:in|of)\s+(revenue|operating expenses|operating profit|net profit|sales)", n['after'], re.I)
                if m2: metric = metric_of(m2.group(1))
                if metric is None and re.search(r"\b(?:they|it|this|that)\b", pre, re.I) and si > 0:
                    metric = metric_of(segs[si - 1]['text'])
                if metric is None: metric = metric_of(sec)
            if n['pct'] and n['is_row']:
                cell = n['sent'][max(0, n['start'] - 40):n['end'] + 40].split('|')
                celltxt = ' '.join(cell)
                if re.search(r"rose|grew|up|increase|higher|growth|fell|down|decline|lower|drop", celltxt + ' ' + lab, re.I) and re.search(r"revenue|growth|sales", lab, re.I):
                    metric = 'growth_neg' if re.search(r"fell|down|decline|lower|drop|decrease", celltxt, re.I) else 'growth'
                elif re.search(r"operating|expenses|cost", lab, re.I):
                    metric = 'opex_pct'
                else:
                    continue
            elif n['pct']:
                ctxp = (lab if n['is_row'] else n['pre'] + ' ' + n['after'][:50])
                if re.search(r"of (?:that year's |the (?:revised )?|its )?revenue|of revenue|absorbed|ran at|share of revenue|per cent of", n['after'][:60] + ' ' + n['pre'][-40:], re.I) and re.search(r"operating|expenses|costs?", (n['before'][-120:] if not n['is_row'] else lab), re.I):
                    kind = 'opex_pct'
                elif re.search(r"revenue|top line|sales", (n['before'][-100:] + ' ' + n['after'][:30]) if not n['is_row'] else lab, re.I) and re.search(r"grow|grew|rise|rose|fell|fall|decline|drop|slip|increase|decrease|up|down|climb", (n['before'][-80:] + ' ' + n['after'][:20]) if not n['is_row'] else lab, re.I):
                    kind = 'growth'
                    if re.search(r"fell|fall|decline|drop|slip|decrease|down|contract|shr[iu]nk|lower", (n['before'][-60:] + ' ' + n['after'][:15]) if not n['is_row'] else lab, re.I):
                        kind = 'growth_neg'
                else:
                    continue
                metric = kind
            elif not n['money']:
                continue
            if metric in (None, 'fcst', 'mcap', 'capex', 'totexp', 'net') and not (REVISED.search(n['pre'][-60:]) and last_orig_metric and metric is None):
                if is_original(n): last_orig_metric = metric
                continue
            orig = is_original(n)
            revised_inherit = False
            if REVISED.search(n['pre'][-60:]) and last_orig_metric and (metric is None or metric == last_orig_metric or not re.search(r"revenue|expenses|profit", n['pre'])):
                metric = last_orig_metric; revised_inherit = True
            # forecast check
            if re.search(r"guid|forecast|outlook|not a result|projection", (lab if n['is_row'] else n['before'][-90:] + n['after'][:40]), re.I):
                continue
            # ---- year
            year = None
            if n['is_row']:
                if REL_FOLLOW.search(n['label'] or '') and not find_years(n['label'] or ''):
                    year = (max_year + 1) if max_year else 'FOLLOW'
                for txt in ((n['colhead'] or '', n['label'] or '', (n['header'] or [''])[0]) if year is None else ()):
                    ys = [y for _, _, y in find_years(txt)]
                    if ys:
                        year = ys[0] if re.search(r"\bover\b|compared|than|versus", txt, re.I) else ys[-1]
                        if re.search(r"preceding|previous|year before|a year earlier|prior", txt, re.I): year -= 1
                        elif re.search(r"year (?:following|after)|following (?:FY|fiscal|year)", txt, re.I): year += 1
                        break
                if year is None:
                    ys = [y for _, _, y in find_years(sec)]
                    if ys: year = ys[-1]
            elif metric in ('growth', 'growth_neg'):
                yrs_all = [(a, b, y) for a, b, y in find_years(s) if 2000 < y < 2035]
                base = [y for a, b, y in yrs_all if re.search(r"(?:over|compared with|than|against|from|on|versus|vs\.?)\s+(?:the\s+)?(?:FY\s?|fiscal\s|year ended March\s)?$", s[max(0, a - 25):a], re.I)]
                rest = [(a, b, y) for a, b, y in yrs_all if y not in base]
                if rest:
                    year = min(rest, key=lambda t: abs((t[0] + t[1]) / 2 - n['start']))[2]
                elif base:
                    year = max(base) + 1
                else:
                    year = info['qa_year'] or running_year
                    if REL_FOLLOW.search(n['before'][-100:]) and running_year: year = running_year + 1
                    if re.search(r"most recent year|latest (?:completed )?year", n['before'][-100:] + s[:60], re.I): year = 'LATEST'
            else:
                year = nearest_year(n, s)
                if year is None:
                    # relative phrases
                    bb = n['before'][-100:]
                    if re.search(r"most recent year|latest (?:completed )?year|latest year", bb, re.I): year = 'LATEST'
                    elif REL_FOLLOW.search(bb) and (max_year or running_year): year = (max_year or running_year) + 1
                    elif re.search(r"(?:that|the) same year|that year|same period", bb + ' ' + n['after'][:30], re.I) and (last_fact_year or running_year):
                        year = running_year if (prev_seg_explicit and running_year) else last_fact_year
                    elif REL_PREV.search(bb + n['after'][:30]) and running_year: year = running_year - 1
                    elif info['qa_year'] and s.startswith(('A:',)) or (info['qa_year'] and not yrs_here): year = info['qa_year'] if info['qa_year'] else running_year
                    else: year = running_year
                    if year is None:
                        ys = [y for _, _, y in find_years(sec)]
                        if ys: year = ys[-1]
            if orig:
                last_orig_metric = metric; last_orig_year = year
                continue
            if revised_inherit and not n['is_row'] and last_orig_year is not None and (nearest_year(n, s) is None or nearest_year(n, s) == last_orig_year):
                year = last_orig_year
            if year is None and orig: continue
            if year is None: continue
            facts.append((year, metric, n['value'], 'row' if n['is_row'] else 'txt'))
            seg_last_metric = metric
            last_fact_year = year
        # update running year after processing segment
        ys = seg_years(s)
        prev_seg_explicit = bool(ys) and not sg['is_row']
        if ys and not re.search(r"founded|established|guid|forecast", s, re.I):
            running_year = ys[-1]
        ysrow = ys if not sg['is_row'] else [y for _, _, y in find_years(s)]
        if ysrow and not re.search(r"founded|established|guid|forecast|outlook", s, re.I):
            max_year = max([max_year or 0] + ysrow)
        if not sg['is_row'] and REL_FOLLOW.search(s) and not ys and running_year and not re.match(r"^(?:-\s*)?The following year[^.]{0,3}[,:]", s):
            running_year = running_year + 1
    return facts, main, rivals

def seg_years(s):
    out = []
    for a, b, y in find_years(s):
        if not (2000 < y < 2035): continue
        pre = s[max(0, a - 40):a]
        if re.search(r"(?:year|period) (?:earlier|before) than\s+(?:the\s+)?(?:FY\s?|fiscal\s)?$|(?:a year|just|immediately|one year|year) (?:before|preceding)\s+(?:the\s+)?$|preceding\s+(?:the\s+)?$", pre, re.I): y -= 1
        elif re.search(r"(?:year|period) (?:after|following)\s+(?:the\s+)?$", pre, re.I): y += 1
        out.append(y)
    return out

def nearest_year(n, s):
    yrs = [(a, b, y) for a, b, y in find_years(s) if 2000 < y < 2035]
    nb = [(a, b, y) for a, b, y in yrs if not re.search(r"(?:over|compared with|compared to|against|versus|vs\.?|than)\s+(?:the\s+)?(?:FY\s?|fiscal\s|year ended March\s)?$", s[max(0, a - 25):a], re.I)]
    yrs = nb
    if not yrs: return None
    others = [(o['start'], o['end']) for o in n.get('_seg_nums', []) if o['start'] != n['start']]
    def blocked(a, b):
        lo, hi = (b, n['start']) if b <= n['start'] else (n['end'], a)
        return any(lo <= os_ and oe <= hi for os_, oe in others)
    cands = [(a, b, y) for a, b, y in yrs if not blocked(a, b)]
    if not cands:
        distinct = set(y for _, _, y in yrs)
        if len(distinct) == 1 and yrs[0][1] <= n['start']:
            a, b, y = yrs[0]
            if re.search(r"(?:year|period) (?:earlier|before) than\s+(?:the\s+)?(?:FY\s?|fiscal\s)?$|(?:a year|just|immediately|one year|year) (?:before|preceding)\s+(?:the\s+)?$|preceding\s+(?:the\s+)?$", s[max(0, a - 40):a], re.I): y -= 1
            elif re.search(r"(?:year|period) (?:after|following)\s+(?:the\s+)?$", s[max(0, a - 30):a], re.I): y += 1
            return y
        return None
    def dist(t):
        a, b, _ = t
        if b <= n['start']:
            gap = s[b:n['start']]
            pen = 3.0 if re.search(r"\band\b|,", gap) else 1.0
            return (n['start'] - b) * pen
        return 0.7 * (a - n['end'])
    a, b, y = min(cands, key=dist)
    if b <= n['start'] and REL_FOLLOW.search(s[b:n['start']]):
        return y + 1
    if re.search(r"(?:year|period) (?:after|following)\s+(?:the\s+)?(?:FY\s?|fiscal\s)?$", s[max(0, a - 30):a], re.I):
        return y + 1
    if re.search(r"(?:year|period) (?:earlier|before) than\s+(?:the\s+)?(?:FY\s?|fiscal\s)?$|(?:a year|just|immediately|one year|year) (?:before|preceding)\s+(?:the\s+)?$|preceding\s+(?:the\s+)?$", s[max(0, a - 40):a], re.I):
        return y - 1
    # 'from X in 2022 to Y in 2023' / 'X before the period under review'
    if re.search(r"(?:a )?year before\s*$|preceding year[^.]*$", s[:n['start']][-40:], re.I) and b > n['start']:
        return y - 1
    return y

def features(text):
    facts, main, rivals = extract(text)
    ex = [y for y, m, v, k in facts if y not in ('LATEST', 'FOLLOW')]
    if any(y == 'FOLLOW' for y, m, v, k in facts) and ex:
        facts = [((max(ex) + 1) if y == 'FOLLOW' else y, m, v, k) for y, m, v, k in facts]
    facts = [f for f in facts if f[0] != 'FOLLOW']
    ex = [y for y, m, v, k in facts if y != 'LATEST']
    if any(y == 'LATEST' for y, m, v, k in facts):
        mx = max(ex) if ex else None
        L = (mx + 1) if mx is not None else None
        facts = [((L if y == 'LATEST' else y), m, v, k) for y, m, v, k in facts if not (y == 'LATEST' and L is None)]
    by = {}
    for y, m, v, k in facts:
        by.setdefault(y, {}).setdefault(m, []).append(v)
    years = sorted(by)
    if not years: return dict(profits=None, years=None), facts
    g = lambda y, m: (by.get(y, {}).get(m) or [None])[-1]
    rev = {y: g(y, 'rev') for y in years}
    # derive revenue from growth
    for _ in range(2):
        for y in years:
            if rev.get(y) is None and rev.get(y - 1) is not None:
                gp = g(y, 'growth'); gn = g(y, 'growth_neg')
                if gp is not None: rev[y] = rev[y - 1] * (1 + gp / 100)
                elif gn is not None: rev[y] = rev[y - 1] * (1 - gn / 100)
            if rev.get(y) is None and rev.get(y + 1) is not None:
                gp = g(y + 1, 'growth'); gn = g(y + 1, 'growth_neg')
                if gp is not None: rev[y] = rev[y + 1] / (1 + gp / 100)
                elif gn is not None: rev[y] = rev[y + 1] / (1 - gn / 100)
    prof = {}
    for y in years:
        op = g(y, 'opprof'); ol = g(y, 'oploss'); ox = g(y, 'opex'); pc = g(y, 'opex_pct')
        r = rev.get(y)
        if op is not None: prof[y] = op
        elif ol is not None: prof[y] = -ol
        elif r is not None and ox is not None: prof[y] = r - ox
        elif r is not None and pc is not None: prof[y] = r * (1 - pc / 100)
    ymax = max([y for y in years if any(k in by[y] for k in ('rev', 'opex', 'opprof', 'oploss', 'opex_pct', 'growth', 'growth_neg'))] or [max(years)])
    last3 = [ymax - 2, ymax - 1, ymax]
    p = [prof.get(y) for y in last3]
    return dict(profits=p if all(v is not None for v in p) else None, partial=p, years=last3, rev=rev, prof=prof), facts
