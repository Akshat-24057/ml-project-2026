import re
from textutil import numbers_in_segments
from context import is_original, time_tag, bind_category, doc_cur_year, REVISED

H_CATS = [
    ('pharm', r"pharmacy|ancillary"),
    ('grant', r"grant|cardiac wing"),
    ('opex', r"operating (?:expenses|costs)|running (?:costs|expenses)|operating cost"),
    ('surplus', r"surplus"),
    ('op', r"outpatient|out-patient"),
    ('ip', r"inpatient|in-patient|admitted care|inpatient side"),
    ('tot', r"total patient revenue|\bpatient revenue|total revenue|combining inpatient and outpatient|inpatient (?:plus|and) outpatient"),
]
NEIGH = re.compile(r"\b(sister|partner|peer|neighbour)\b", re.I)

def neighbour_flags(segs, text):
    names = set(m.group(0) for m in re.finditer(r"\b(?:Sister|Partner) (?:[A-Z][a-z]+ ){0,3}(?:Hospital|Healthcare|Medical Centre|Institute)\b", text))
    flags = []
    prev = False
    sec_neigh = False
    for sg in segs:
        s = sg['text']
        f = any(nm in s for nm in names) or bool(re.search(r"sister (?:hospital|facility|institution)|partner hospital", s, re.I))
        _hd = (not sg['is_row']) and (re.fullmatch(r"\*\*[^*]+\*\*", s.strip()) or (s.strip().endswith(':') and len(s) < 90 and not re.search(r"\d", s)) or re.fullmatch(r"#+ .*", s.strip()))
        if _hd:
            sec_neigh = bool(re.match(r"^(?:\*\*|#+)?\s*(?:The\s+|Our\s+)?(?:Sister|Partner|Peer|Neighbour|Neighbouring|Previous|Other|Earlier)\b", s.strip(), re.I)) and sg is not segs[0]      # a bold section header about the sister/partner hospital covers the lines under it
        elif sec_neigh:
            f = True
        if not f and prev and re.match(r"^(?:(?:In|For|During|Over|Across) [^,]{0,40}?,? )?(?:it|its|It|Its|The sister|That hospital|These|There)\b", s):
            f = True
        if not f and prev and re.match(r"^(?:In [\w\s-]{0,40} it\b)", s):
            f = True
        flags.append(f)
        prev = f
    return flags, names

NM_CATS = [('beds', r"\bbeds?\b|capacity"), ('doctors', r"doctors|medical staff|staff"), ('surg', r"surger|operations|procedures|surgical caseload"),
           ('visits', r"outpatient|visits|consultations"), ('occ', r"occupancy"), ('surg2', r"procedures|surgical|caseload"),
           ('adm', r"admission|admitted|inpatients|inpatient")]

def nonmoney_cat(n):
    if n['is_row']:
        lab = (n['colhead'] or '') + ' ' + (n['label'] or '')
        best, bp = None, -1
        for name, rx in NM_CATS:
            for m in re.finditer(rx, lab, re.I):
                if m.end() >= bp: bp, best = m.end(), name
        return best
    a = n['after'][:40]
    for name, rx in NM_CATS:
        if re.match(r"^\s*(?:[A-Za-z-]+\s+){0,2}?(?:%s)" % rx, a, re.I):
            return name
    best, bp = None, -1
    txt = n['pre'] if re.search(r"[a-z]{3}", n['pre']) else n['before']
    for name, rx in NM_CATS:
        for m in re.finditer(rx, txt, re.I):
            if m.end() >= bp: bp, best = m.end(), name
    if best is None:
        for name, rx in NM_CATS:
            for m in re.finditer(rx, n['before'], re.I):
                if m.end() >= bp: bp, best = m.end(), name
    return best

def extract(text):
    t, segs, recs = numbers_in_segments(text)
    cy = doc_cur_year(t)
    nflags, names = neighbour_flags(segs, t)
    F = dict(ip=[], op=[], tot=[], adm_year=[], adm_month=[], adm_day=[], ip_share=[], op_share=[],
             ip_prev=[], adm_prev=[], beds=[], occ=[], opex=[], surplus=[])
    last_orig_cat = None; last_orig_nm = None
    for n in recs:
        neigh = nflags[n['seg']]
        if n['is_row'] and n.get('colhead') and any(nm in n['colhead'] for nm in names): neigh = True
        if n['is_row'] and n.get('label') and any(nm in n['label'] for nm in names): neigh = True
        if neigh: continue
        tt, _ = time_tag(n, cy)
        ctx = (n['label'] or '') + ' ' + n['pre']
        if n['money'] and not re.search(r"₹|\bRs\b|\bINR\b|rupees", n['raw'] if n.get('raw') else '', re.I) \
                and re.search(r"visits|consultations|patients|admissions", ((n['label'] or '') + ' ' + n['pre'][-60:] + ' ' + n['after'][:30]), re.I):
            continue   # '1.5 lakh outpatient visits' is a count, not money
        if n['money']:
            cat, how = bind_category(n, H_CATS)
            if cat is None and not n['is_row'] and n['seg'] > 0 and re.match(r"^(?:A:\s*)?(?:It|This|That|The (?:figure|number|amount|total|hospital|institute|trust))\b", n['sent']) \
                    and (is_original(n) or REVISED.search(n['pre'])):
                for back in (1, 2):
                    if n['seg'] - back < 0: break
                    pt = segs[n['seg'] - back]['text']
                    c2 = None; bp = -1
                    for name, rx in H_CATS:
                        for m in re.finditer(rx, pt, re.I):
                            if m.end() >= bp: bp, c2 = m.end(), name
                    if c2: cat = c2; break
            if is_original(n):
                last_orig_cat = cat; continue
            if (cat is None or how == 'before') and REVISED.search(n['pre']) and last_orig_cat:
                cat = last_orig_cat
            if cat == 'ip':
                (F['ip_prev'] if tt == 'prev' else F['ip']).append(n['value'])
            elif cat in ('op', 'tot', 'opex', 'surplus') and tt != 'prev':
                F[cat].append(n['value'])
        elif n['pct']:
            c2 = (n['label'] or '') + ' ' + n['pre'] + ' ' + n['after'][:40]
            if re.search(r"occupancy", c2, re.I): F['occ'].append(n['value']); continue
            cat, how = bind_category(n, [('op', r"outpatient"), ('ip', r"inpatient")])
            if cat == 'ip': F['ip_share'].append(n['value'])
            elif cat == 'op': F['op_share'].append(n['value'])
        else:
            if n['value'] < 5: continue
            cat = nonmoney_cat(n)
            if is_original(n):
                last_orig_nm = cat; continue
            if cat is None and n['seg'] > 0 and not n['is_row'] and re.match(r"^(?:The (?:number|figure|count|total)|It|This|That)\b", n['sent']):
                if re.search(r"admission|admitted|inpatients", segs[n['seg'] - 1]['text'], re.I): cat = 'adm'
            if is_original(n) and cat == 'adm':
                last_orig_nm = cat; continue
            if cat is None and REVISED.search(n['pre']) and last_orig_nm:
                cat = last_orig_nm
            if cat == 'beds': F['beds'].append(n['value']); continue
            if cat != 'adm': continue
            lab = n['label'] or ''
            # frequency words that belong to the previous figure ('139 per day ..., against N') do not apply here
            _pre_own = re.sub(r"^\s*(?:inpatient\s+)?(?:admissions\s+)?(?:per day|a day|daily|every day|each day|per month|a month|monthly|each month|every month)\b[^,;]*[,;]?", " ", n['pre'], flags=re.I) if n['pre'] is not None else ''
            freq_ctx = (lab + ' ' + (n['colhead'] or '') + ' ' + n['after'][:25]) if n['is_row'] else (n['after'][:45] + ' ' + (_pre_own[-70:] if _pre_own.strip() else n['before'][-70:]))
            if not n['is_row'] and re.match(r"^[^.;,\d]{0,30}?\b(?:in the (?:previous|prior|preceding) year|a year earlier|the year before|in the year before)", n['after'][:60], re.I):
                tt = 'prev'
            if tt == 'prev': F['adm_prev'].append(n['value']); continue
            if re.search(r"per day|a day|daily|every day|each day", freq_ctx, re.I): F['adm_day'].append(n['value'])
            elif re.search(r"per month|a month|monthly|each month|every month", freq_ctx, re.I): F['adm_month'].append(n['value'])
            else: F['adm_year'].append(n['value'])
    return F, cy

def days_in_year(fy_end):
    if fy_end is None: return 365
    # fiscal year Apr(y-1)..Mar(y): leap if Feb of y is leap
    y = fy_end
    return 366 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 365

def features(text):
    F, cy = extract(text)
    first = lambda k: F[k][-1] if F[k] else None
    ip = first('ip'); tot = first('tot'); op = first('op')
    share = first('ip_share'); opshare = first('op_share')
    if ip is None and tot is not None:
        if op is not None: ip = tot - op
        elif share is not None: ip = tot * share / 100
        elif opshare is not None: ip = tot * (1 - opshare / 100)
    if F['adm_year']: adm = F['adm_year'][-1]
    elif F['adm_month']: adm = F['adm_month'][-1] * 12
    elif F['adm_day']: adm = F['adm_day'][-1] * 365
    else: adm = None
    return dict(ip=ip, adm=adm, F=F, cy=cy)
