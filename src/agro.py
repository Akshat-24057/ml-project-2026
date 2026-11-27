import re
from textutil import numbers_in_segments
from context import is_original, time_tag, doc_cur_year, REVISED

ORG = r"(?:Kisan FPO|FPO|Agro Producer Cooperative|Agro Cooperative|Krishak Sahakari Samiti|Kisan Samiti|Sahakari Samiti|Farmers Producer Company|Producer Company|Producer Cooperative|Cooperative|Samiti)"

def org_list(text):
    out = []
    for m in re.finditer(r"\b((?:[A-Z][a-z]+ )+?)" + ORG + r"\b", text):
        nm = m.group(1).strip().split()[-1]   # distinctive first word e.g. 'Arkavista'
        first = m.group(1).strip().split()[0]
        if first in ('The', 'Our', 'For', 'Neighbouring', 'Neighbour', 'Its', 'A', 'In', 'By', 'Members', 'Government'):
            words = m.group(1).strip().split()[1:]
            if not words: continue
            first = words[0]
        if first not in out: out.append(first)
    return out

def neighbour_flags(segs, text):
    orgs = org_list(text)
    main = orgs[0] if orgs else None
    others = [o for o in orgs[1:] if o != main]
    flags, prev = [], False
    section_neigh = False
    for sg in segs:
        s = sg['text']
        is_head = (not sg['is_row']) and not re.search(r"\d", s) and (s.startswith('**') or s.endswith(':') or len(s) < 60)
        if is_head:
            section_neigh = bool(re.search(r"neighbour|comparison|peer|rival|benchmark" if not s.startswith('Q:') else r"neighbour|peer|rival", s, re.I)) or any(re.search(r"\b%s\b" % re.escape(o), s) for o in others)
        f = any(re.search(r"\b%s\b" % re.escape(o), s) for o in others) or bool(re.search(r"\bneighbour", s, re.I))
        if f and main and re.search(r"\b%s\b" % re.escape(main), s) and not re.search(r"\bneighbour", s, re.I):
            # sentence mentions both: keep, numbers resolved by proximity later
            f = 'mixed'
        if not f and prev and re.match(r"^(?:Its|It|Their|They|That (?:cooperative|samiti|FPO|society|group|neighbour)|The neighbour)\b", s, re.I): f = True
        if not f and section_neigh and not is_head: f = True
        flags.append(f); prev = bool(f) and f != 'mixed'
    return flags, main, others

def extract(text):
    t, segs, recs = numbers_in_segments(text)
    cy = doc_cur_year(t)
    flags, main, others = neighbour_flags(segs, t)
    F = {k: [] for k in ['yield', 'yield_prev', 'area', 'area_prev', 'prod', 'price', 'msp', 'mandi', 'cost_acre', 'cost_total', 'subsidy']}
    last_orig = None
    for n in recs:
        fl = flags[n['seg']]
        lab = ((n['colhead'] or '') + ' ' + (n['label'] or '')) if n['is_row'] else ''
        if n['is_row'] and others and any(re.search(r"\b%s\b" % re.escape(o), lab + ' ' + ((n['header'] or [''])[0] or '')) for o in others): continue
        if fl is True and not n['is_row']:
            # numbers before the first neighbour cue in a sentence still belong to the main cooperative
            cue = [m.start() for o in others for m in re.finditer(r"\b%s\b" % re.escape(o), n['sent'])] + \
                  [m.start() for m in re.finditer(r"neighbour", n['sent'], re.I)]
            if cue and n['start'] < min(cue) and not re.match(r"^(?:Its|It|Their|They)\b|^(?:That|This) compares\b", n['sent']) and not n.get('_section', False) \
                    and not re.match(r"^[^.;,]{0,40}?\b(?:reported|recorded|posted|achieved|realised|realized|obtained|spent|paid)?\s*(?<!that )(?:by|at|for|of|in)\s+(?:the\s+)?(?:neighbour|%s)" % '|'.join([re.escape(o) for o in others] + ['neighbour']), n['after'], re.I):
                pass
            else:
                continue
        elif fl is True:
            continue
        if fl == 'mixed':
            # attribute to the nearest org mention before the number
            before = n['sent'][:n['start']]
            pos_o = max([m.end() for o in others for m in re.finditer(r"\b%s\b" % re.escape(o), before)] + [-1])
            pos_m = max([m.end() for m in re.finditer(r"\b%s\b" % re.escape(main), before)] + [-1])
            if pos_o > pos_m: continue
            if others and re.match(r"^[^.;,]{0,30}?\b(?:for|of|at|by|from|in)\s+(?:the\s+)?(?:neighbouring\s+)?(?:%s)\b" % '|'.join(re.escape(o) for o in others), n['after'][:60]):
                continue
        orig = is_original(n)
        after = n['after'][:40]
        ctx = lab if n['is_row'] else n['pre'][-120:]
        wide = lab + ' ' + (n['before'][-120:] if not n['is_row'] else '')
        tt, _ = time_tag(n, cy)
        if n['money']:
            per_q = bool(re.match(r"^\s*(?:per|/|a)\s*quintal", after, re.I)) or bool(re.search(r"per quintal", lab, re.I))
            per_a = bool(re.match(r"^\s*(?:per|/|an?)\s*acre", after, re.I)) or bool(re.search(r"per acre", lab, re.I))
            cellpre = n['sent'][:n['start']].split('|')[-1] if n['is_row'] else ''
            if (re.search(r"fertili[sz]er (?:alone|cost per acre)|fertili[sz]er[^.|]{0,30}component|component", ctx[-80:] + ' ' + cellpre, re.I)
                    or (re.search(r"fertili[sz]er", ctx[-60:] + ' ' + cellpre, re.I) and not re.match(r"^[^.]{0,25}?,?\s*of which", after, re.I)
                        and re.search(r"^[^.]{0,40}\b(?:only )?(?:one|1|a) component|^[^.]{0,40}\bpart of the", after + n['after'][40:60], re.I))) \
                    and not re.search(r"covering seed", ctx[-80:] + cellpre, re.I):
                continue
            if re.search(r"subsid", (lab if n['is_row'] else re.split(r"[.;]", ctx)[-1][-110:]) + ' ' + after[:30], re.I) and not re.search(r"cultivation cost (?:per acre|averaged|was)", ctx[-40:], re.I):
                if not orig: F['subsidy'].append(n['value'])
                continue
            _pc = [m.end() for m in re.finditer(r"price|realis|MSP|support|mandi|modal|obtained|received", ctx[-120:], re.I)]
            _cc = [m.end() for m in re.finditer(r"\bcost", ctx[-120:], re.I)]
            _post_real = bool(re.match(r"^\s*(?:per quintal\s*)?,?\s*(?:as\s+)?(?:the\s+|an?\s+)?(?:average\s+)?(?:price\s+)?(?:that\s+)?(?:we|it|the \w+)?\s*(?:actually\s+)?(?:realis|realiz|obtain|receiv)", after, re.I)) and not n['is_row']
            if per_q or (_pc or _post_real) and n['value'] < 20000 and not per_a and not re.search(r"cost", ctx[-40:], re.I) and not (_cc and _pc and max(_cc) > max(_pc)):
                # which price?  segment from previous number
                seg_txt = lab if n['is_row'] else n['pre']
                post = after
                kind = None
                CUE = [('mandi', r"mandi|modal|open[- ]market|market price"), ('msp', r"minimum support|\bMSP\b|support price|support level|policy price|policy floor"),
                       ('price', r"realis|realiz|obtained|received|\bsold\b|average price|price (?:the|it|we)|averaged|\bgot\b")]
                pb = re.match(r"^\s*(?:per quintal\s*)?,?\s*(?:as\s+)?(?:the\s+|an?\s+)?([^.;]{0,45})", post)
                ptxt = pb.group(1) if pb else ''
                if re.match(r"^(?:average\s+)?(?:we|the (?:cooperative|samiti|fpo|company)|it)?\s*(?:actually\s+)?(?:realis|realiz|obtain|receiv)|^(?:average\s+)?realised price|^average (?:price )?(?:that )?(?:we|it|the \w+) (?:actually )?(?:realis|realiz|obtain|receiv)", ptxt, re.I):
                    kind = 'price'
                elif re.match(r"^(?:government\s+)?(?:minimum\s+)?support price|^MSP|^policy price", ptxt, re.I):
                    kind = 'msp'
                if kind is None and not n['is_row']:
                    _tail = re.search(r"(realis(?:ed|ation) price|realiz(?:ed|ation) price|price (?:it|we|the \w+) (?:actually )?(?:realised|realized|obtained|received)|mandi (?:modal )?price|modal (?:price|rate)|open[- ]market (?:price|rate)|(?:minimum )?support price|\bMSP)\s*(?:per quintal\s*)?(?:of|was|at|stood at|is|came to|averaged)?\s*(?:about\s+)?$", seg_txt, re.I)
                    if _tail:
                        tl = _tail.group(1).lower()
                        kind = 'mandi' if re.search(r"mandi|modal|market", tl) else 'msp' if re.search(r"support|msp", tl) else 'price'
                if kind is None and not n['is_row']:
                    seg_txt = re.sub(r"^\s*(?:per quintal)?\s*,\s*which (?:is|was) [^,]*,", " ", seg_txt, flags=re.I)
                if kind is None:
                    def pick(txt):
                        for kname, rx in CUE:   # priority: mandi > msp > realised
                            for mm in re.finditer(rx, txt, re.I):
                                if re.search(r"(?:not|from|than)\s+what\s+(?:\w+\s+){0,3}$", txt[max(0, mm.start() - 40):mm.start()], re.I): continue
                                return kname
                        return None
                    last_clause = re.split(r",\s*(?:while|whereas)\b|;\s*|\bbut\b", seg_txt)[-1]
                    kind = pick(last_clause) or pick(seg_txt)
                if n['is_row'] and kind is None and re.search(r"price", lab, re.I): kind = 'price'
                # strong post-binding: 'Rs X per quintal, the MSP' rarely; 'X ... a policy price'
                if kind is None:
                    if re.match(r"^[^.]{0,40}(?:policy price|support price|MSP)", post, re.I): kind = 'msp'
                    elif re.match(r"^[^.]{0,40}(?:mandi|modal)", post, re.I): kind = 'mandi'
                if kind is None and REVISED.search(n['pre']) and last_orig: kind = last_orig
                if kind is None: kind = 'price'
                if re.search(r"\bfrom\s+(?:the\s+)?(?:government\s+)?(?:minimum support|MSP|policy)[^.]{0,40}$", n['before'][-60:], re.I): kind = 'msp'
                if orig: last_orig = kind; continue
                if tt == 'prev' and kind == 'price': continue
                F[kind].append(n['value']); continue
            # costs
            if per_a or re.search(r"per acre", ctx[-60:], re.I) and n['value'] < 2e5:
                if orig: last_orig = 'cost_acre'; continue
                F['cost_acre'].append(n['value']); continue
            if re.search(r"cost|spent|spend|seed, fertili", wide[-160:], re.I) or (REVISED.search(n['pre']) and last_orig in ('cost_total', 'cost_acre')):
                k = 'cost_total' if n['value'] >= 2e5 else 'cost_acre'
                if orig: last_orig = k; continue
                F[k].append(n['value']); continue
            if REVISED.search(n['pre']) and last_orig in ('price', 'msp', 'mandi'):
                F[last_orig].append(n['value']); continue
        elif n['pct']:
            continue
        else:
            v = n['value']
            if v < 0.5 or v == 1: continue
            unit_q_acre = bool(re.match(r"^\s*quintals? (?:per|an?|/)\s*acre", after, re.I)) or bool(re.search(r"yield", lab, re.I))
            if unit_q_acre:
                prev = tt == 'prev' or bool(re.search(r"last season|previous|a season earlier|earlier season|season before|from\s*$", n['pre'][-40:] + ' ' + after[:45], re.I) and not re.search(r"this season|to\s*$", n['pre'][-15:]))
                if n['is_row']:
                    prev = bool(re.search(r"last season|previous|earlier|season before", lab, re.I)) or tt == 'prev'
                else:
                    # 'from X ... to Y' / 'improved from X'
                    if re.search(r"\bfrom\s*$", n['pre']): prev = True
                    elif re.search(r"\bto\s*$", n['pre']): prev = False
                if orig: last_orig = 'yield'; continue
                F['yield_prev' if prev else 'yield'].append(v); continue
            if re.match(r"^\s*acres?", after, re.I) or re.search(r"\barea\b|acres", lab, re.I):
                if re.search(r"per acre", after[:12], re.I): continue
                prev = tt == 'prev'
                if not n['is_row']:
                    if re.search(r"(?<!harvested )(?<!grown )(?<!cultivated )(?<!produced )(?<!obtained )\bfrom\s*$|against\s*$|compared with\s*$", n['pre'][-20:]): prev = True
                    elif re.search(r"(?:area of|acres) [^.]{0,10}$", n['pre']) and re.search(r"earlier|last|previous", after[:40], re.I) and not re.search(r"replac\w* (?:the |its )?(?:earlier|previous|original)|(?:expansion|increase|rise|up|down|decline|drop|fall) (?:on|from|over) (?:the )?(?:last|previous)", after[:40], re.I): prev = True
                    elif re.search(r"last season|previous season|a season earlier|in 20\d\d", after[:30], re.I) and tt == 'prev': prev = True
                    if re.search(r"\bto\s*$|expanded to\s*$|revised to\s*$", n['pre'][-25:]): prev = False
                if re.match(r"^\s*acres?(?: of \w+| under \w+)?\s*(?:this season|this year|in (?:the )?(?:kharif|rabi|current)|during the season)", after, re.I): prev = False
                if orig: last_orig = 'area'; continue
                F['area_prev' if prev else 'area'].append(v); continue
            if re.match(r"^\s*(?:quintals?)\b(?!\s*(?:per|an?)\s*acre)", after, re.I) or re.search(r"production[^|]*quintal", lab, re.I) or (n['is_row'] and re.search(r"production", lab, re.I) and re.search(r"quintal", n['colhead'] or '', re.I)):
                if orig: last_orig = 'prod'; continue
                if tt == 'prev': continue
                F['prod'].append(v); continue
            if (re.match(r"^\s*tonnes", after, re.I) and re.search(r"production|output|produced|harvest", n['before'][-80:], re.I) and not re.search(r"warehouse|capacity|storage", n['before'][-50:], re.I)) or (re.search(r"production[^|]*tonnes", lab, re.I)):
                if orig: last_orig = 'prod_t'; continue
                if tt == 'prev': continue
                F['prod'].append(v * 10); continue
            if orig: 
                last_orig = None; continue
            if REVISED.search(n['pre']) and last_orig in ('yield', 'area', 'prod', 'prod_t'):
                F[last_orig if last_orig != 'prod_t' else 'prod'].append(v * (10 if last_orig == 'prod_t' else 1)); continue
    return F

def features(text):
    F = extract(text)
    g = lambda k: F[k][-1] if F[k] else None
    y, area, prod = g('yield'), g('area'), g('prod')
    # prefer the more precise derived values when both pieces are printed (stated per-acre figures are rounded)
    if area and prod and (y is None or abs(prod / area / y - 1) < 0.08): y = prod / area
    if area is None and y and prod: area = prod / y
    ca, ct = g('cost_acre'), g('cost_total')
    if ct and area and (ca is None or abs(ct / area / ca - 1) < 0.08): ca = ct / area
    return dict(yield_=y, price=g('price'), cost_acre=ca, area=area, prod=prod, msp=g('msp'), mandi=g('mandi'), cost_total=ct,
                yield_prev=g('yield_prev')), F
