import re
from textutil import numbers_in_segments
from context import is_original, bind_category, REVISED

PHASE2 = re.compile(r"second phase|phase 2|phase two|following phase|later phase|next phase|phase II\b", re.I)

PROJ_SUFFIX = r"(?:Residency|Heights|Gardens|Enclave|Skyline|Towers|Greens|Meadows|Park|Vista|Homes|City|Court|Residences|Villas|Square|Woods|Grove|Palms|Orchards|Crest|Habitat)"

def project_names(text):
    out = []
    for m in re.finditer(r"\b([A-Z][a-z]+ " + PROJ_SUFFIX + r")\b", text):
        if m.group(1) not in out: out.append(m.group(1))
    return out

def other_flags(segs, text):
    """Segments about sister projects / previous projects (not the main project)."""
    pn = project_names(text)
    names = set(pn[1:]) if pn else set()
    flags = []
    prev = False
    sec_other = False
    for sg in segs:
        s = sg['text']
        f = any(nm in s for nm in names) or bool(re.search(r"sister project|previous\b[^.]{0,40}?project|earlier project|other (?:project|development)|sold out", s, re.I))
        _hd = (not sg['is_row']) and (re.fullmatch(r"\*\*[^*]+\*\*", s.strip()) or (s.strip().endswith(':') and len(s) < 90 and not re.search(r"\d", s)) or re.fullmatch(r"#+ .*", s.strip()))
        if _hd:
            sec_other = bool(re.match(r"^(?:\*\*|#+)?\s*(?:The\s+|Our\s+)?(?:Sister|Partner|Peer|Neighbour|Neighbouring|Previous|Other|Earlier)\b", s.strip(), re.I)) and sg is not segs[0]      # a bold section header about another project covers the lines under it
        elif sec_other:
            f = True
        if not f and prev and (re.match(r"^(?:Of these|There|It|Its|That project|Their|The tower|That tower|The scheme there)\b", s) or re.search(r"\bthere\b(?! (?:are|is|were|was) \d)", s)): f = True
        flags.append(f); prev = f
    return flags, names

M_CATS = [
    ('constr', r"construction|spent|spend|put [^ ]+ into"),
    ('launch_rate', r"(?:rate|price)[^.|]{0,40}?(?:per (?:sq|square)[^.|]{0,20}?at launch|at launch[^.|]{0,30}?per (?:sq|square))|launch rate|per square foot at launch|square foot at launch"),
    ('rate', r"per (?:sq\.? ?ft|square f(?:oo|ee)t)|selling rate|rate per|current rate"),
    ('launch_price', r"at launch|launch average|launch price|launch-time|launch time|soon after launch|launch was|when bookings (?:first )?opened|when sales (?:first )?opened|earlier and lower"),
    ('price', r"current average price|average price|current price|per unit|per apartment|paying|apartment cost|average apartment"),
]

CUES = [('U', r"unsold|unbooked|remain(?:ing)? (?:unsold|available)|still available|yet to be (?:sold|booked)|inventory"),
        ('B', r"booked|sold|bookings|booking"),
        ('T', r"total|in all|comprises|comprising|project has|has\s*$|there are|homes in|apartments in the project|number of apartments|apartments,? (?:spread|across)")]

def count_cat(n, lab):
    if not n['is_row'] and re.match(r"^\s*(?:apartments?|units|homes)?\s*(?:in total|in all)\b", n['after'], re.I):
        return 'T'
    if not n['is_row'] and re.search(r"\b(?:a )?total(?: of)?\s*$|total inventory (?:is|of|stands at|was)\s*$", n['pre'], re.I):
        return 'T'
    if n['is_row']:
        best, bp = None, -1
        cells_before = ' '.join(c for c in n['sent'][:n['start']].split('|') if c.strip() and c.strip() != (lab or '').strip())
        for L in ((lab or ''), cells_before, (n['colhead'] or '')):
            for name, rx in CUES:
                for m in re.finditer(rx, L, re.I):
                    if m.end() > bp: bp, best = m.end(), name
            if best: break
        lab = (lab or '') + ' ' + (n['colhead'] or '')
        if best is None and re.search(r"apartments|units", lab, re.I): best = 'T'
        return best
    pre = re.split(r"[,;:]\s(?!\d)", n['pre'])[-1] if not re.search(r"[:]\s*$", n['pre']) else n['pre'].split(';')[-1]
    best, bp = None, -1
    for name, rx in CUES:
        for m in re.finditer(rx, pre, re.I):
            if m.end() > bp: bp, best = m.end(), name
    clause = re.split(r"[;.,]|\d", n['after'])[0]
    if best in (None, 'T'):
        for name, rx in CUES[:2]:
            if re.search(rx, clause, re.I) and not re.search(r"total", clause, re.I): return name
    if best: return best
    mlab = re.match(r"^([^:|]{3,70}):", n['sent'])
    if mlab and mlab.end() <= n['start']:
        for name, rx in CUES:
            if re.search(rx, mlab.group(1), re.I): return name
        if re.search(r"apartments|units", mlab.group(1), re.I): return 'T'
    after = re.split(r"[;.]|\d", n['after'])[0]
    best, bp = None, 10**9
    for name, rx in CUES:
        m = re.search(rx, after, re.I)
        if m and m.start() < bp: bp, best = m.start(), name
    if best: return best
    if re.match(r"^\s*(?:apartments|units|homes)", n['after'], re.I): return 'T'
    return None

def extract(text):
    t, segs, recs = numbers_in_segments(text)
    oflags, names = other_flags(segs, t)
    pnames = project_names(t)
    F = {k: [] for k in ['T', 'B', 'Bpct', 'U', 'towers', 'floors', 'perfloor', 'P', 'PL', 'R', 'RL', 'S', 'C',
                         'T2', 'B2', 'Bpct2', 'U2', 'P2', 'PL2', 'land']}
    last_orig = None
    for n in recs:
        if oflags[n['seg']]: continue
        labfull = ((n['colhead'] or '') + ' ' + (n['label'] or '') + ' ' + ((n['header'] or [''])[0] or '')) if n['is_row'] else ''
        labph = ((n['colhead'] or '') + ' ' + (n['label'] or '')) if n['is_row'] else ''
        lab = (n['label'] or '') if n['is_row'] else ''
        if n['is_row'] and (any(nm in labfull for nm in names) or re.search(r"previous|sister|other (?:project|development)|earlier project", labfull, re.I)): continue
        ctx_local = lab if n['is_row'] else (n['pre'][-110:])
        sent = n['sent']
        _aft_clause = re.split(r",\s*(?:while|whereas|and|but)\b|;|\.\s", n['after'][:60])[0]
        ph2 = bool(PHASE2.search(labph)) if n['is_row'] else bool(PHASE2.search(n['before'][-160:] + ' ' + _aft_clause))
        if not n['is_row'] and not ph2 and PHASE2.search(sent) and not re.search(r"\bfirst phase|phase 1\b", n['before'][-80:]):
            # number in a sentence that talks about the second phase only after it -> check order
            m = PHASE2.search(sent)
            if m.start() < n['start']: ph2 = True
        if not n['is_row'] and not ph2 and n['seg'] > 0 and re.match(r"^(?:It|Its|That phase|This phase|The phase|There|In that phase|Of these|Of its|In it)\b", sent):
            prev_txt = segs[n['seg'] - 1]['text']
            if PHASE2.search(prev_txt) and not re.search(r"sister|previous", prev_txt, re.I): ph2 = True
        if not n['is_row'] and not ph2 and n['seg'] > 0 and (re.search(r"\bthere\b(?! (?:are|is|were|was) )", sent) or (re.search(r"(?<=[a-z] )there (?:is|was)\b", sent) and not re.search(r"\b(?:and|but|that|so|where|because|if|while) there\b", sent))):
            prev_txt = segs[n['seg'] - 1]['text']
            if PHASE2.search(prev_txt) and not re.search(r"sister|previous", prev_txt, re.I): ph2 = True
        orig = is_original(n)
        if n['money']:
            # launch vs current determined by local wording
            txt = (lab if n['is_row'] else n['pre'][-120:] + ' || ' + n['after'][:50])
            after = n['after'][:60]
            is_rate = bool(re.search(r"^\s*(?:a |per |/\s?)(?:sq|square)", after, re.I)) or bool(re.search(r"per[- ](?:sq|square)|square[- ]f(?:oo|ee)t|rate", lab if n['is_row'] else n['before'][-70:], re.I))
            if not n['is_row'] and re.search(r"(?:per unit|per apartment|an apartment|apartment (?:that )?cost|price of an apartment|average apartment)[^.]{0,40}$", n['before'][-60:], re.I) and not re.match(r"^\s*(?:a |per )(?:sq|square)", after, re.I):
                is_rate = False
            if n['value'] > 2e5: is_rate = False
            if n['value'] < 1e5: is_rate = True
            if REVISED.search(n['pre']) and last_orig and last_orig[0] == 'money' and not re.search(r"launch|current|rate|price", n['pre'][-40:], re.I):
                is_rate = last_orig[2]
            if re.search(r"construction|spent|spend|put .{0,10}into", (lab or '') + ' ' + n['pre'][-90:] + ' ' + after[:40], re.I) and not re.search(r"per (?:sq|square)|per unit|per apartment", after[:25], re.I):
                if not orig: F['C'].append(n['value'])
                continue
            pre = lab if n['is_row'] else n['pre'][-100:]
            pre = re.sub(r"not (?:the )?(?:current|present)|not current", " ", pre, flags=re.I)
            post = '' if n['is_row'] else after[:45]
            LC = r"launch|earlier and lower|early,? lower|initial|\bthen\b|opening|first offered|came to market|opened for sales|at the outset|when (?:sales|bookings) (?:first )?opened"
            CC = r"current|today|now\b|at present|presently|selling rate|holds|in force"
            _cell_launch = None
            if n['is_row']:
                # several prices in one cell: 'Current: Rs 325.5 lakh; at launch: ₹2.21 crore' / '₹1.91 crore at launch; ₹2.18 crore now'
                _cell = re.split(r"[;]", n['sent'][:n['start']].split('|')[-1])[-1]
                _cpost = re.split(r"[;|]", n['sent'][n['end']:])[0]
                if re.search(LC + '|' + CC, _cell + _cpost, re.I) and len(re.findall(r"₹|\bRs\b|\bINR\b", n['sent'].split('|')[min(len(n['sent'][:n['start']].split('|')) - 1, len(n['sent'].split('|')) - 1)])) > 1:
                    lc_ = [m.end() for m in re.finditer(LC, _cell, re.I)]; cc_ = [m.end() for m in re.finditer(CC, _cell, re.I)]
                    if lc_ or cc_: _cell_launch = max(lc_ + [-1]) > max(cc_ + [-1])
                    elif re.search(LC, _cpost, re.I) and not re.search(CC, _cpost, re.I): _cell_launch = True
                    elif re.search(CC, _cpost, re.I): _cell_launch = False
            lpos = max([m.end() for m in re.finditer(LC, pre, re.I)] + [-1])
            cpos = max([m.end() for m in re.finditer(CC, pre, re.I)] + [-1])
            if lpos < 0 and cpos < 0 and not n['is_row']:
                bb = n['before'][-120:]
                lpos = max([m.end() for m in re.finditer(LC, bb, re.I)] + [-1])
                cpos = max([m.end() for m in re.finditer(CC, bb, re.I)] + [-1])
            launch = lpos > cpos
            if _cell_launch is not None: launch = _cell_launch
            to_trans = bool(re.search(r"\bto\s*$", n['pre'])) and not n['is_row']
            if to_trans: launch = False
            UNIT_ = r"^\s*(?:per (?:sq\.? ?ft|square f(?:oo|ee)t|unit|apartment)\s*,?\s*)?(?:each\s*)?(?:(?:on )?average,?\s*)?"
            if post and re.match(UNIT_ + r"(?:at launch|at the time of launch|when (?:it )?launched|soon after launch|then\b|when (?:the project |it )?(?:first )?(?:opened|launched|was launched|came to market))", post, re.I):
                launch = True
            elif post and re.match(UNIT_ + r"(?:now|today|currently|at present)\b", post, re.I):
                launch = False
            elif not n['is_row'] and re.match(r"^[^.;,\d]{0,60}?\b(?:at launch|at the time of launch|at the outset|when (?:sales|bookings|the project|it) (?:first )?(?:opened|launched|was launched))", n['sent'][n['end']:n['end'] + 90], re.I) \
                    and not re.match(r"^[^.;,\d]{0,60}?\b(?:now|today|currently|at present)\b", n['sent'][n['end']:n['end'] + 90], re.I):
                launch = True   # '... Rs 7,500 per square foot the project carried at launch'
            elif not n['is_row'] and re.match(r"^[^.;,\d]{0,60}?\b(?:now|today|currently|at present|that holds)\b", n['after'][:90], re.I) and launch and not re.search(r"\b(?:at launch|then)\s*$", n['pre'][-25:], re.I):
                pass
            elif post and ((lpos < 0 and cpos < 0) or to_trans):
                ml = re.search(r"\b(?:at launch|at the time of launch|when (?:it )?launched|then\b|earlier and lower)", post[:30], re.I)
                mc = re.search(r"\b(?:today|now|at present|currently)\b", post[:30], re.I)
                if ml and (not mc or ml.start() < mc.start()) and re.match(r"^[^.;,]{0,25}$", post[:ml.start()]): launch = True
                elif mc and (not ml or mc.start() < ml.start()) and re.match(r"^[^.;,]{0,25}$", post[:mc.start()]): launch = False
            if orig:
                last_orig = ('money', launch, is_rate); continue
            if is_rate:
                k = 'RL' if launch else 'R'
            else:
                k = 'PL' if launch else 'P'
            if ph2 and k in ('P', 'PL'): k = k + '2'
            F[k].append(n['value'])
            if k == 'PL' and not n['is_row'] and REVISED.search(n['pre']): F.setdefault('PL_rev', []).append(n['value'])
        elif n['pct']:
            if re.search(r"book|sold", lab + ' ' + n['pre'][-60:] + ' ' + n['after'][:70], re.I):
                F['Bpct2' if ph2 else 'Bpct'].append(n['value'])
        else:
            v = n['value']
            if v < 2: continue
            for _nm in pnames: lab = lab.replace(_nm, ' ')
            after = n['after'][:50]
            mlab = re.match(r"^\s*([A-Za-z][^:|]{2,70}):\s*$", n['pre']) if not n['is_row'] and n['pre'] is not None and n['start'] == len(n['pre']) else None
            if mlab and not lab:
                lab = mlab.group(1)
            ctx = lab if n['is_row'] else n['pre'][-80:]
            if re.match(r"^\s*(?:acres?)", after) or re.search(r"land parcel|acres", lab, re.I):
                F['land'].append(v); continue
            if orig and (re.match(r"^\s*(?:sq|square)", after, re.I) or re.search(r"size|square feet|sq ft", lab, re.I)):
                continue
            if re.match(r"^\s*(?:sq|square)", after, re.I) or re.search(r"size|square feet|sq ft", lab, re.I):
                if re.search(r"clubhouse", ctx[-40:] + after[:15], re.I): continue
                if re.search(r"clubhouse", lab, re.I): continue
                F['S'].append(v); continue
            if re.search(r"pool|clubhouse|registration|RERA|floor plan", lab + ' ' + after[:25] + ' ' + ctx[-25:], re.I): continue
            if re.match(r"^\s*(?:residential )?towers?", after, re.I) or re.search(r"towers?\b", lab, re.I) and not re.search(r"each tower|every floor|floors", lab, re.I):
                F['towers'].append(v); continue
            if re.match(r"^\s*(?:residential )?floors?", after, re.I) or re.search(r"floors in each|residential floors", lab, re.I):
                F['floors'].append(v); continue
            if re.match(r"^\s*(?:apartments?|homes|units|flats) (?:on|per) (?:(?:every|each) )?floor", after, re.I) or re.search(r"(?:on|per) (?:every|each) floor|every floor|per floor|each floor", lab + ' ' + ctx[-40:], re.I) and not re.search(r"floors", after[:12]):
                F['perfloor'].append(v); continue
            cat = count_cat(n, lab)
            if cat is None and last_orig and last_orig[0] == 'count' and REVISED.search(n['pre']) and last_orig[1]:
                cat = last_orig[1]
            if cat is None and not n['is_row'] and n['seg'] > 0 and re.match(r"^(?:It|This|That|The figure|The number)\b", sent):
                prev_txt = segs[n['seg'] - 1]['text']
                best, bp = None, -1
                for name, rx in CUES:
                    for m in re.finditer(rx, prev_txt, re.I):
                        if m.end() > bp: bp, best = m.end(), name
                if best is None and re.search(r"apartments|units", prev_txt, re.I): best = 'T'
                cat = best
            if orig:
                last_orig = ('count', cat); continue
            if cat is None and last_orig and last_orig[0] == 'count' and REVISED.search(n['pre']):
                cat = last_orig[1]
            if cat is None: continue
            k = cat + ('2' if ph2 else '')
            if k in F: F[k].append(v)
    return F

def features(text):
    F = extract(text)
    g = lambda k: F[k][-1] if F[k] else None
    out = {}
    T = g('T')
    if T is None and g('towers') and g('floors') and g('perfloor'):
        T = g('towers') * g('floors') * g('perfloor')
    B, U = g('B'), g('U')
    if B is None and g('Bpct') is not None and T: B = T * g('Bpct') / 100
    if T is None and B is not None and U is not None: T = B + U
    if U is None and T is not None and B is not None: U = T - B
    if B is None and T is not None and U is not None: B = T - U
    P, PL = g('P'), g('PL')
    S = g('S')
    if P is None and g('R') and S: P = g('R') * S
    # only a (revised) launch-time price is given: use it rather than no price at all
    if P is None and PL is not None and not g('R') and F.get('PL_rev'): P = F['PL_rev'][-1]
    # the stated average price must agree with rate x size; if not, the price read was not the current one
    if P is not None and g('R') and S and abs(P / (g('R') * S) - 1) > 0.03: P = g('R') * S
    if PL is None and g('RL') and S: PL = g('RL') * S
    T2, B2, U2 = g('T2'), g('B2'), g('U2')
    if B2 is None and g('Bpct2') is not None and T2: B2 = T2 * g('Bpct2') / 100
    if U2 is None and T2 is not None and B2 is not None: U2 = T2 - B2
    if B2 is None and T2 is not None and U2 is not None: B2 = T2 - U2
    if T2 is None and B2 is not None and U2 is not None: T2 = B2 + U2
    out.update(T=T, B=B, U=U, P=P, PL=PL, R=g('R'), RL=g('RL'), S=S, C=g('C'), T2=T2, B2=B2, U2=U2, P2=g('P2'), land=g('land'))
    return out, F
