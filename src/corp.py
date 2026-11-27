import re, os
DBG = bool(os.environ.get('CDBG'))
from textutil import numbers_in_segments, find_years
from context import is_original, REVISED, NEG

CO_SUFFIX = r"(?:Holdings|Ltd|Limited|Corp|Corporation|Technologies|Enterprises|Industries|Group|Foods|Systems|Solutions|Pharma|Motors|Textiles|Infotech|Agro|Retail|Logistics|Labs|Industries)"

def companies(text):
    out, full = [], []
    for m in re.finditer(r"\b([A-Z][a-z]+) " + CO_SUFFIX + r"\b", text):
        w = m.group(1)
        if w in ('The', 'Rival', 'Its', 'Our', 'For', 'Peer'): continue
        if w not in out: out.append(w)
        if m.group(0) not in full: full.append(m.group(0))
    # two companies with the same first word ('Pravista Ltd' and its rival 'Pravista Corp'): use full names
    if len(set(f.split()[0] for f in full)) < len(full) and len(out) == 1:
        return full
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
    ('rev', r"revenue|top line|top-line|sales|turnover"),
]

def metric_first(txt):
    """first metric keyword in a clause (the clause subject)."""
    if re.search(r"total expenses|total costs", txt, re.I) and (not re.search(r"operating expenses", txt, re.I) or re.search(r"confus|distinct|different|separate|not the same|wider|broader", txt, re.I)):
        return 'totexp'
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

REL_FOLLOW = re.compile(r"(?<!that )(?<!this )(?<!same )(?:the )?(?:following|next|subsequent) (?:year|period|fiscal|financial year)|a year later|the year after|(?:the|fiscal) year (?:that|which) followed|year that came after", re.I)
REL_PREV = re.compile(r"a year earlier|the year before|previous year|preceding year|prior year|a year before", re.I)
# relative phrase directly before a year token: 'the year (right|immediately) after FY21', 'immediately after FY 2020-21'
AFTER_PRE = re.compile(r"(?:(?:year|period)(?: \w+){0,2}? (?:after|following|followed)|\b(?:immediately|right|just) (?:after|following)|\b(?:1|one) (?:that|which) (?:followed|came after))\s+(?:the\s+)?(?:FY\s?|fiscal\s)?$", re.I)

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
        s_noyear = re.sub(r"(?:FY\s?)?20\d\d(?:\s?[-–]\s?\d\d)?|FY\d\d", "", s)
        is_head = (not sg['is_row']) and not re.search(r"\d{3,}|[₹]", s) and (s.startswith('**') or (s.endswith(':') and len(s) < 80))
        _hm = re.match(r"^\*\*[^*]+\*\*(.*)$", s)
        if is_head and _hm and re.search(r"\d", _hm.group(1)):
            is_head = False   # '**FY25.** Revenue rose 8.5% over FY24.': a bold lead-in followed by a sentence with figures
        if not is_head and not sg['is_row'] and re.fullmatch(r"\*\*[^*₹]{3,60}\*\*", s.strip()) and find_years(s) and not re.search(r"[₹]|\bRs\b|crore|lakh|million|billion|%", s):
            is_head = True    # a bold section title naming a year: '**Fiscal 2024**' 
        if is_head:
            section = s
        ys = [y for _, _, y in find_years(s) if 2000 < y < 2035 and not re.search(r"founded|established|incorporated", s, re.I)]
        if s.startswith('Q:') and ys:
            _qy = seg_years(s, skip_base=False)   # 'Q: And the year that followed FY24?' -> FY25
            qa_year = _qy[-1] if _qy else ys[-1]
        elif s.startswith('Q:') and qa_year is not None:
            # 'Q: And the year before that?' / 'Q: What about the following year?'
            if re.search(r"\b(?:the )?year before (?:that|it)\b|\bprevious year\b|\bpreceding year\b|\ba year earlier\b|\bprior year\b", s, re.I): qa_year -= 1
            elif REL_FOLLOW.search(s) or re.search(r"\byear after (?:that|it)\b", s, re.I): qa_year += 1
        seg_info.append(dict(section=section, is_head=is_head, years=ys, qa_year=qa_year))
    # rival flags per segment
    def is_rival_text(s):
        return any(re.search(r"\b%s\b" % re.escape(r), s) for r in rivals) or bool(re.search(r"\brival\b|\bpeer\b|competitor", s, re.I))
    facts = []   # (year, metric, value, kind)
    orphans = []  # main-company figures whose year could not be resolved
    cand_map = {}  # fact index -> candidate years (facts without an explicit year)
    seg_ys = []
    for sg in segs:
        st = sg['text']
        if re.search(r"guid|forecast|outlook|founded|established|before the (?:period|review)", st, re.I): seg_ys.append([]); continue
        seg_ys.append(seg_years(st))
    next_explicit = []
    for i in range(len(segs)):
        nx = None
        for j in range(i + 1, len(segs)):
            if seg_ys[j]: nx = seg_ys[j][0]; break
        next_explicit.append(nx)
    last_orig_metric = None; last_orig_year = None
    _seg_metric_hold = [None]
    running_year = None
    max_year = None
    last_fact_year = None
    last_fact_relp = False
    last_orig_relp = False
    running_relp = False
    sec_relp = False
    prev_seg_explicit = False
    last_between = None
    last_prev_ref = None
    prev_seg_metric = None
    _ft_year = None
    for si, sg in enumerate(segs):
        if si > 0 and segs[si - 1]['text'] and _seg_metric_hold[0] is not None:
            prev_seg_metric = _seg_metric_hold[0]
        _seg_metric_hold[0] = None
        info = seg_info[si]
        s = sg['text']
        _mbw = re.search(r"year between\s+((?:FY\s?|fiscal\s)?(?:20\d\d|\d\d)(?:-\d\d)?)", s, re.I)
        if _mbw:
            _yb = find_years(_mbw.group(1))
            if _yb: last_between = _yb[0][2] + 1
        if info['is_head']:
            ys = seg_years(s)
            if ys and not re.search(r"guid|forecast|outlook", s, re.I):
                running_year = ys[-1]; max_year = max(max_year or 0, ys[-1])
            elif REL_FOLLOW.search(s) and (max_year or running_year):
                running_year = (max_year or running_year) + 1
            sec_relp = bool(REL_PREV.search(s)) and not ys
            continue
        seg_nums = [n for n in recs if n['seg'] == si]
        sec = info['section']
        sec_rival = bool(rivals) and is_rival_text(sec) and not (main and re.search(r"\b%s\b" % re.escape(main), sec))
        # update running year: explicit years in this segment
        yrs_here = find_years(s)
        seg_last_metric = None
        seg_last_year = None
        seg_fact_idx = []
        for n in seg_nums:
            relp = False
            relp_alt = None
            lab = ((n['colhead'] or '') + ' | ' + (n['label'] or '')) if n['is_row'] else ''
            # ---- entity
            if n['is_row']:
                ent_txt = n['label'] or ''
                if rivals and any(re.search(r"\b%s\b" % re.escape(r), ent_txt) for r in rivals): continue
                if rivals and n['colhead'] and any(re.search(r"\b%s\b" % re.escape(r), n['colhead']) for r in rivals): continue
                _cb_cells = ' '.join(c for c in n['sent'][:n['start']].split('|') if c.strip() and not re.search(r"\d", c))
                if rivals and any(re.search(r"\b%s\b" % re.escape(r), _cb_cells) for r in rivals) and not (main and re.search(r"\b%s\b" % re.escape(main), _cb_cells)): continue
                h0 = (n['header'] or [''])[0] or ''
                if rivals and any(re.search(r"\b%s\b" % re.escape(r), h0) for r in rivals) and not (main and re.search(r"\b%s\b" % re.escape(main), h0)): continue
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
                if pr < 0 and pm < 0 and si > 0 and re.match(r"^(?:(?:In|For|During) [^,]{0,40}?,? )?(?:Its|It|Their|its|it|their)\b", s):
                    prev_s = segs[si - 1]['text']
                    if is_rival_text(prev_s) and not (main and re.search(r"\b%s\b" % re.escape(main), prev_s)): continue
            # ---- metric
            if n['is_row']:
                cells_before = ' '.join(c for c in re.split(r"\|", n['sent'][:n['start']]) if c.strip() and not re.search(r"₹|\bRs\b|\bINR\b|crore|\bcr\b|lakh|million|billion|%|per ?cent|percent|not shown|n/a|–", c, re.I))
                metric = metric_first(n['label'] or '') or metric_of(cells_before) or metric_of(n['colhead'] or '') or (metric_of(sec) if sec and len(sec) < 70 and sec is not segs[0]['text'] else None)
            else:
                pre = re.sub(r",\s*(?:meaning|being|which is|which means|i\.e\.|that is,|defined as|calculated as)[^,]*,", ",", n['pre'])
                pre = re.sub(r",\s*(?:(?:a|an|the)\s+)?(?:[\w-]+\s+){0,3}?(?:wider|broader|different|separate|distinct|larger|fuller)\b[^,]*?(?:than|from)\s+(?:the\s+)?operating (?:expenses|costs)[^,]*,", ",", pre, flags=re.I)
                # '... Rs X of revenue in FY22 to a cost bill of Rs Y': the leading 'of revenue' names the previous figure
                pre = re.sub(r"^\s*(?:of|in)\s+(?:revenue|sales|turnover|operating (?:expenses|costs)|operating profit|net profit|total expenses)\b", " ", pre, flags=re.I)
                clauses = [c for c in re.split(r",\s*|;\s*|\bbut\b|\bwhile\b|\bwhereas\b", pre) if c.strip()]
                clauses = [c for c in clauses if not re.match(r"^\s*(?:meaning|being|i\.e\.|that is,|defined as|calculated as|computed as|which is struck|which is the|which (?:also )?includes?|including|which also|that also|depreciation|and tax|interest)", c, re.I)]
                metric = None
                tail = re.search(r"(operating profit|operating loss|operating expenses|net profit|total expenses|revenue|sales)\s*(?:of|was|were|at|stood at|came to|amounted to|totalled|reached|is|of about)?\s*$", pre, re.I)
                if tail and not NEG.search(pre[:tail.start()][-40:]):
                    metric = metric_of(tail.group(1))
                if metric is None and clauses and re.search(r"\b(?:they|it)\s+(?:were|was|stood|came|amounted|totalled|reached)\s*$", clauses[-1], re.I) and not metric_first(clauses[-1]):
                    metric = metric_first(s[:n['start']])
                if metric is None and re.fullmatch(r"\s*,?\s*(?:and\s+)?(?:then\s+)?(?:up |down )?to\s+(?:about\s+|roughly\s+)?", pre, re.I):
                    _mf = None
                    for _m in re.finditer(r"(revenue|top line|sales|operating (?:expenses|costs)|operating profit)[^.;]{0,40}?\b(?:rose|grew|fell|climbed|moved|increased|declined|dipped|slipped|went|jumped|eased|improved)\s+from\b", s[:n['start']], re.I):
                        _mf = _m.group(1)
                    if _mf: metric = metric_of(_mf)
                if re.search(r"\b(?:that|this|the) (?:wider |broader |overall )?total\b", pre, re.I) and not re.search(r"revenue|operating", pre, re.I) and si > 0 \
                        and re.search(r"total expenses|total costs|wider|broader", segs[si - 1]['text'] + ' ' + s[:n['start']], re.I):
                    continue
                for c in (reversed(clauses) if metric is None else []):
                    metric = metric_first(c)
                    if metric: break
                if metric is None and seg_last_metric and not re.search(r"[a-z]{4,}", re.sub(r"\b(?:in|and|FY|fiscal|the|year|ended|March|to|then|of)\b", "", pre)):
                    metric = seg_last_metric
                if metric is None and re.search(r"\b(?:they|it)\s+(?:were|was|stood|came|amounted|totalled|reached)", pre, re.I):
                    metric = metric_first(s[:n['start']])
                if metric is None:
                    metric = metric_of(n['before'][-120:])
                # post binding '... of Rs X, which put ...' rarely; 'Rs X in revenue'
                m2 = re.match(r"^\s*(?:in|of)\s+(revenue|operating expenses|operating profit|net profit|sales|total expenses)", n['after'], re.I)
                if m2: metric = metric_of(m2.group(1))
                if metric is None and REVISED.search(pre[-60:]) and last_orig_metric:
                    metric = last_orig_metric
                if metric is None and re.search(r"\b(?:we|the company|the group|it)\s+(?:booked|earned|recorded|posted|generated|reported|made|achieved|did)\s*$", pre, re.I) and si > 0:
                    for back in range(1, 3):
                        if si - back < 0: break
                        metric = metric_first(segs[si - back]['text'])
                        if metric in ('rev', 'opex', 'opprof'): break
                        metric = None
                if metric is None and re.search(r"\b(?:they|it|this|that)\b", pre, re.I) and si > 0:
                    for back in range(1, 4):
                        if si - back < 0: break
                        metric = metric_first(segs[si - back]['text'])
                        if metric in ('rev', 'opex', 'opprof'): break
                        metric = None
                if metric is None and sec and len(sec) < 70 and sec is not segs[0]['text']: metric = metric_of(sec)
            if n['pct'] and n['is_row']:
                cell = n['sent'][max(0, n['start'] - 40):n['end'] + 40].split('|')
                celltxt = ' '.join(cell)
                rowlab = lab + ' ' + ' '.join(c for c in re.split(r"\|", n['sent'][:n['start']]) if c.strip())
                if re.search(r"rose|grew|\bup\b|increase|higher|growth|rise|fell|fall|down|decline|lower|drop", celltxt + ' ' + rowlab, re.I) and re.search(r"revenue|growth|sales", rowlab, re.I) and not re.search(r"share of|as a share|to revenue|of revenue|of that year", rowlab, re.I):
                    metric = 'growth_neg' if re.search(r"fell|fall|down|decline|lower|drop|decrease", celltxt + ' ' + rowlab, re.I) else 'growth'
                elif re.search(r"operating|expenses|cost", rowlab, re.I):
                    metric = 'opex_pct'
                else:
                    continue
            elif n['pct'] and re.search(r"operating (?:expenses|costs)|running costs|\bcosts\b", re.split(r",\s*|;\s*", n['pre'])[-1], re.I) and (not re.search(r"gr[eo]w|rose|rise|rising|fell|fall|declin|climb|jump|dipp|slipp", re.split(r",\s*|;\s*", n['pre'])[-1], re.I)
                    or re.match(r"^\s*(?:%|per ?cent|percent)?\s*of\s+(?:the\s+|that\s+|its\s+)?(?:(?:FY\s?|fiscal\s)?[\d-]+\s+|same\s+)?(?:year's\s+)?(?:revenue|sales)", n['after'], re.I)):
                metric = 'opex_pct'
            elif n['pct'] and re.search(r"cost share|cost ratio|expense ratio|(?:consumed|absorbed|took up|took|ran at|stood at)\s*$|\bthey (?:were|was|came to|stood at)\s*$", n['pre'][-30:], re.I) and re.search(r"^\s*(?:of (?:that |the |its )?(?:same )?(?:year's )?revenue|of (?:sales|it|that figure))|cost share|cost ratio", n['after'][:40] + n['pre'][-30:], re.I):
                metric = 'opex_pct'
            elif n['pct'] and not n['is_row'] and prev_seg_metric in ('opex_pct', 'growth', 'growth_neg') and re.match(r"^(?:That|This|It) (?:compares|stands|is set|sits) (?:with|against|beside)\b[^.%]{0,40}$", s[:n['start']]):
                metric = prev_seg_metric   # 'That compares with 87% in FY23'
            elif n['pct'] and not n['is_row'] and si > 0 and re.search(r"\b(?:the|that|this) (?:cost |expense )?(?:ratio|share|proportion)\b|\b(?:brought|cut|pushed|lowered|reduced|got|trimmed) (?:that|it|this)(?: \w+)? (?:back )?(?:down )?to\s*$|\b(?:they|it) (?:were|was|stood at|ran at)\s*$", s[:n['start']], re.I) \
                    and not re.search(r"revenue|sales|top line|profit", s[:n['start']], re.I) and re.search(r"operating (?:expenses|costs)[^.]{0,60}(?:%|per ?cent|percent)", ' '.join(sg_['text'] for sg_ in segs[max(0, si - 2):si]), re.I):
                metric = 'opex_pct'
            elif n['pct'] and not n['is_row'] and seg_last_metric == 'opex_pct' and re.search(r"\b(?:they|it|the ratio|the share|that ratio|that share)\s+(?:rose|fell|climbed|eased|increased|decreased|improved|worsened|went|moved|dropped|jumped|edged|crept|slipped)\s+(?:up |down |back )?to\s*$", n['pre'], re.I):
                metric = 'opex_pct'
            elif n['pct'] and not n['is_row'] and seg_last_metric in ('opex_pct', 'growth', 'growth_neg') and re.fullmatch(r"[\s,;]*(?:(?:in|for|and|then|to|the|year|ended|March|FY|fiscal|while|against|compared|with|versus|of|revenue|sales|that|year's|\d{2,4}|[-–])[\s,;]*)*", n['pre'], re.I):
                metric = seg_last_metric   # list continuation: '72% in FY23, 65% in FY24 and 69% in FY25'
            elif n['pct']:
                ctxp = (lab if n['is_row'] else n['pre'] + ' ' + n['after'][:50])
                if (re.search(r"of (?:that year's |the (?:revised )?|its |that )?revenue|of (?:that |the |its )?(?:same )?year's revenue|of revenue|absorbed|ran at|share of revenue|per cent of|of (?:that|this|the) (?:figure|amount|top line|sales)|of it\b|of sales", n['after'][:60] + ' ' + n['pre'][-40:], re.I) or re.search(r"(?:against|relative to) (?:that |the |its )?(?:same )?(?:year's )?revenue,?\s*(?:came to|was|were|stood at|equalled)?\s*$", n['pre'], re.I)) and re.search(r"operating|expenses|costs?", (n['before'][-120:] if not n['is_row'] else lab), re.I):
                    kind = 'opex_pct'
                elif (re.search(r"revenue|top line|sales", (n['before'][-100:] + ' ' + n['after'][:30]) if not n['is_row'] else lab, re.I) or (not n['is_row'] and re.search(r"\bit\s+(?:rose|grew|fell|increased|climbed|slipped|declined|dropped|jumped)", n['pre'], re.I) and si > 0 and re.search(r"revenue", segs[si - 1]['text'], re.I))) and re.search(r"gr[eo]w|ris[ei]|rising|rose|fell|fall|declin|drop|slip|increas|decreas|\bup\b|down|climb|jump|surg|expan|contract|shr[iu]nk|improv|gain|add(?:ed)?|slid|dip", (n['before'][-80:] + ' ' + n['after'][:20]) if not n['is_row'] else lab, re.I):
                    kind = 'growth'
                    if re.search(r"fell|fall|declin|drop|slip|decreas|\bdown\b|contract|shr[iu]nk|lower|slid|dip", (n['before'][-60:] + ' ' + n['after'][:15]) if not n['is_row'] else lab, re.I):
                        kind = 'growth_neg'
                elif seg_last_metric in ('opex_pct', 'growth', 'growth_neg') and not re.search(r"[A-Za-z]{3,}.*(?:revenue|profit|expenses)", n['pre']):
                    kind = seg_last_metric
                else:
                    continue
                metric = kind
            elif not n['money']:
                continue
            if metric in (None, 'fcst', 'mcap', 'capex', 'totexp', 'net') and not (REVISED.search(n['pre'][-60:]) and last_orig_metric and metric is None):
                if is_original(n): last_orig_metric = metric
                elif metric is None and n['money'] and not re.search(r"guid|forecast|capital|capex|market|valu|grant|net profit|total expenses|tax", n['sent'], re.I):
                    orphans.append(('?', n['value']))
                continue
            orig = is_original(n)
            revised_inherit = False
            if REVISED.search(n['pre'][-60:]) and last_orig_metric and (metric is None or metric == last_orig_metric or not re.search(r"revenue|expenses|profit", n['pre'])):
                metric = last_orig_metric; revised_inherit = True
            # forecast check
            if re.search(r"guid|forecast|outlook|not a result|projection|\bexpects?\b|\bexpected\b|\banticipat|pencils? in", (lab if n['is_row'] else n['before'][-90:] + n['after'][:40]), re.I):
                continue
            # ---- year
            year = None
            _row_prev = False
            if n['is_row']:
                _cbr = n['sent'][:n['start']]
                if REL_FOLLOW.search(_cbr) and not find_years(_cbr):
                    year = (max_year + 1) if max_year else 'FOLLOW'
                cb_raw = n['sent'][:n['start']]
                cb = ' '.join(c for c in re.split(r"\|", cb_raw) if c.strip())
                for txt in ((n['colhead'] or '', cb, n['label'] or '', (n['header'] or [''])[0]) if year is None else ()):
                    if txt is cb:
                        cells_ = [c for c in re.split(r"\|", cb_raw) if find_years(c)]
                        if len(cells_) > 1: cells_ = [c for c in cells_ if not re.search(r"\bover\b|compared|\bthan\b|versus|\bon\s+(?:FY|fiscal|20)", c, re.I)] or cells_
                        txt = cells_[-1] if cells_ else ''
                    ys = [y for _, _, y in find_years(txt)]
                    if ys:
                        year = ys[0] if re.search(r"\bover\b|compared|than|versus", txt, re.I) else ys[-1]
                        if len(ys) == 1 and re.search(r"(?:growth|rise|increase|decline|fall|change|up|down)[^|]{0,20}?\b(?:over|on|compared with|versus|against)\s+(?:the\s+)?(?:FY\s?|fiscal\s|year ended March\s)?\d", txt, re.I) \
                                and not re.search(r"(?:year|period)(?: \w+){0,2}? (?:after|following|before|preceding)", txt, re.I):
                            year = ys[0] + 1      # '| Revenue growth over fiscal 2024 | 26% |' is the growth in fiscal 2025
                        _over_follow = REL_FOLLOW.search(txt) and re.search(r"(?:over|than|compared with|versus)\s+(?:the\s+)?(?:FY\s?|fiscal\s)?20", txt, re.I) and len(ys) == 1
                        if _over_follow:
                            year = ys[0] + 1
                        if re.search(r"preceding|previous|year before|a year earlier|prior|(?:immediately|right|just) before", txt, re.I):
                            year -= 1; last_prev_ref = year
                        elif not _over_follow and re.search(r"year(?: (?:immediately|right|just))? (?:following|after)|\b(?:immediately|right|just) after|following (?:FY|fiscal|year)", txt, re.I): year += 1
                        break
                if year is None:
                    ys = [y for _, _, y in find_years(sec)]
                    if ys: year = ys[-1]
                if year is None and re.search(r"preceding year|previous year|year before|prior year", (n['colhead'] or '') + ' ' + (n['label'] or ''), re.I):
                    tys = [y for _, _, y in find_years(' '.join(n['header'] or []))]
                    k_ = si - 1
                    while k_ >= 0 and segs[k_]['is_row']:
                        tys += [y for _, _, y in find_years((segs[k_]['text'].split('|') + ['', ''])[1])]
                        k_ -= 1
                    k_ = si + 1
                    while k_ < len(segs) and segs[k_]['is_row']:
                        tys += [y for _, _, y in find_years((segs[k_]['text'].split('|') + ['', ''])[1])]
                        k_ += 1
                    tys = [y for y in tys if 2000 < y < 2035]
                    if tys: year = min(tys) - 1; _row_prev = True
                if year is None and REL_FOLLOW.search((n['colhead'] or '') + ' ' + ((n['header'] or [''])[0] or '')) and (max_year or running_year):
                    year = (max_year or running_year) + 1
                if year is None and re.search(r"preceding|previous|earlier|that year|same year|year before", (n['label'] or '') + ' ' + (n['header'] or [''])[0], re.I) and running_year:
                    year = running_year
            elif metric in ('growth', 'growth_neg'):
                yrs_all = [(a, b, y) for a, b, y in find_years(s) if 2000 < y < 2035]
                base_t = [(a, b, y) for a, b, y in yrs_all if re.search(r"(?:over|compared with|than|against|from|on|versus|vs\.?)\s+(?:the\s+)?(?:(?:level|figure)(?: \w+)? (?:of|in|for)\s+(?:the\s+)?)?(?:(?:year|period)(?: \w+)? (?:that |which )?(?:after|following|followed|before|preceding)\s+(?:the\s+)?)?(?:FY\s?|fiscal\s|year ended March\s)?$", s[max(0, a - 50):a], re.I)]
                base = [y for a, b, y in base_t]
                rest = [t for t in yrs_all if t not in base_t]
                prec = [(a, b, y) for a, b, y in yrs_all if b <= n['start'] and not any(n2['start'] > b and n2['end'] <= n['start'] for n2 in n.get('_seg_nums', []) if n2['start'] != n['start'])]
                close_after = [(a, b, y) for a, b, y in rest if a >= n['end'] and a - n['end'] < 25]
                # 'rose by X% over FY20' / '... over the year between FY22 and FY24': the growth year is the base + 1
                _ba = re.match(r"^\s*(?:%|per\s?cent|percent)?\s*(?:over|on|compared with|against)\s+(?:the\s+)?(?:level (?:of|in|reached in)\s+(?:the\s+)?)?(year between\s+|(?:year|period)(?: \w+){0,2}? (?:after|following|that followed)\s+(?:the\s+)?)?(?:FY\s?|fiscal\s|year ended March\s)?(?=\d|FY)", n['sent'][n['end']:n['end'] + 70], re.I)
                _bt = [(a, b, y) for a, b, y in yrs_all if n['end'] <= a <= n['end'] + _ba.end() + 2] if _ba else []
                if _bt:
                    year = _bt[0][2] + 1 + (1 if _ba.group(1) else 0)
                elif close_after:
                    year = close_after[0][2]
                elif False and prec:
                    a_, b_, year = max(prec, key=lambda t: t[1])
                    if AFTER_PRE.search(s[max(0, a_ - 30):a_]): year += 1
                elif rest:
                    a_, b_, year = min(rest, key=lambda t: abs((t[0] + t[1]) / 2 - n['start']))
                    if AFTER_PRE.search(s[max(0, a_ - 30):a_]): year += 1
                elif base:
                    year = max(base) + 1
                else:
                    year = info['qa_year'] or running_year
                    if REL_FOLLOW.search(n['before'][-100:]) and running_year: year = running_year + 1
                    if re.search(r"most recent year|latest (?:completed )?year", n['before'][-100:] + s[:60], re.I): year = 'LATEST'
            else:
                year = nearest_year(n, s)
                aft = n['after'][:40]
                _cl = re.split(r",\s*(?:while|whereas|and|but)\b|;", s[:n['start']])
                if len(_cl) > 1 and re.search(r"\b(?:the|that) (?:preceding|previous|prior) year|\ba year earlier\b|\bthe year before\b", _cl[-1], re.I) and not find_years(_cl[-1]):
                    _py = [y_ for a_, b_, y_ in find_years(' '.join(_cl[:-1])) if 2000 < y_ < 2035]
                    if _py and not re.search(r"(?:over|than|compared with|against)\s+(?:the\s+)?(?:preceding|previous|prior)", _cl[-1], re.I):
                        year = _py[-1] - 1
                # 'from X in FY21 to Y' with no year after Y: Y belongs to the next year
                _ft = re.match(r"^\s*(?:in|for|during)\s+(?:the\s+)?([^,;.]{0,40}?)\s+to\s+(?:about\s+|roughly\s+)?$", n['pre'], re.I)
                _prev = [o['start'] for o in n.get('_seg_nums', []) if o['end'] <= n['start'] - len(n['pre']) + 1]
                if _ft and _prev and re.search(r"\bfrom\s*(?:a\s+|an\s+)?$", s[:max(_prev)][-12:], re.I):
                    _fy = find_years(_ft.group(1))
                    _after_y = re.match(r"^[^.;,\d]{0,30}?(?:FY\s?|fiscal\s|year ended March\s)?20\d\d|^[^.;,\d]{0,30}?FY\d\d", aft, re.I)
                    if len(_fy) == 1 and not _after_y and not REL_PREV.search(aft):
                        year = _fy[0][2] + 1
                        _ft_year = (si, n['end'], year)
                elif _ft_year and _ft_year[0] == si and not find_years(s[_ft_year[1]:n['end'] + 40]) and re.match(r"^\s*,\s*(?:against|with|while)\b", re.sub(r"^\s*(?:crore|cr|lakh|million|billion)\b\.?", "", s[_ft_year[1]:n['start']])):
                    year = _ft_year[2]
                if year is None and sec_relp: relp = True
                other_y = [y for a_, b_, y in find_years(s) if 2000 < y < 2035]
                if re.match(r"^[^.;,\d]{0,25}?\b(?:in|for|during)\s+(?:the\s+|that\s+)?(?:year (?:that|which) followed|following year|next year|subsequent year|year (?:right |immediately |just )?after (?:it|that|this))|^\s*a year later|^\s*(?:in\s+)?the (?:following|next|subsequent) year\b", aft, re.I):
                    py = [y for a_, b_, y in find_years(s[:n['start']])]
                    _ay = [(a_, y_) for a_, b_, y_ in find_years(s) if a_ > n['end'] and 2000 < y_ < 2035]
                    _base_after = bool(_ay) and re.search(r"(?:against|compared with|versus|over|than)\b[^.;]{0,30}$", s[n['end']:_ay[0][0]], re.I)
                    if re.match(r"^[^.;,\d]{0,25}?\b(?:in|for|during)\s+that\s+", aft, re.I) and not py and last_fact_year is not None and not _base_after:
                        year = last_fact_year     # 'in that following year' refers back to the year just discussed
                    elif py: year = py[-1] + 1
                    elif other_y: year = min(other_y) + 1
                elif re.match(r"^[^.;,\d]{0,25}?\b(?:in|for|during)\s+(?:the\s+)?(?:preceding|previous|prior) year|^\s*a year earlier|^\s*(?:in )?the year before", aft, re.I):
                    if other_y: year = min(other_y) - 1
                elif re.search(r"(?:the year before|a year earlier|the previous year|the preceding year)(?: that)?,?\s+when\b[^.]*$", n['pre'], re.I):
                    py = [y for a_, b_, y in find_years(s[:n['start']])]
                    if py: year = py[-1] - 1
                if year is None and re.search(r"\bthe year between\b(?!\s+(?:FY|fiscal|20\d\d))", s[:n['start']], re.I) and last_between:
                    year = last_between
                mb = re.search(r"year between\s+(?:FY\s?|fiscal\s)?(20\d\d)", s, re.I)
                if mb and re.search(r"year between", s[:n['start']], re.I):
                    yb = [y for a_, b_, y in find_years(s[mb.start():mb.start() + 60])]
                    if yb: year = yb[0] + 1
                if year is None:
                    # relative phrases
                    bb = n['before'][-100:]
                    if re.search(r"most recent year|latest (?:completed )?year|latest year|latest period", s[:n['start']], re.I) and not find_years(s): year = 'LATEST'
                    elif re.search(r"(?:that|the) same (?:following )?(?:year|period)|\bthat (?:following|next|subsequent) year", s[:n['start']] + n['after'][:35], re.I) and last_fact_year: year = last_fact_year
                    elif REL_FOLLOW.search(s[:n["start"]] + n["after"][:35]) and (running_year or max_year): year = (running_year or max_year) + 1
                    elif re.search(r"(?:that|the) same year|that year|same period", bb + ' ' + n['after'][:30], re.I) and (last_fact_year or running_year):
                        year = running_year if (prev_seg_explicit and running_year) else last_fact_year
                        if last_fact_relp and not prev_seg_explicit: relp = True
                    elif REL_PREV.search(n['pre'] + n['after'][:30]) and not re.search(r"(?:over|than|compared with|against)\s+(?:the\s+)?(?:" + REL_PREV.pattern + ")", n['pre'] + n['after'][:30], re.I) and running_year:
                        relp = True
                        if re.search(r"(?:that|this|the same)\s+(?:" + REL_PREV.pattern + ")", n['pre'] + n['after'][:30], re.I):
                            year = running_year
                        else:
                            nxt = next_explicit[si] if si < len(next_explicit) else None
                            year = (nxt - 1) if nxt else running_year - 1
                            relp_alt = running_year - 1
                            if last_prev_ref is not None and re.search(r"\bthe (?:preceding|previous|prior) year\b", n['pre'] + n['after'][:30], re.I):
                                # 'the preceding year' already pinned down earlier ('the year immediately before FY24')
                                relp_alt = year; year = last_prev_ref
                    elif info['qa_year'] and s.startswith(('A:',)) or (info['qa_year'] and not yrs_here): year = info['qa_year'] if info['qa_year'] else running_year
                    else:
                        year = seg_last_year if seg_last_year is not None else running_year
                        if (seg_last_year is not None and last_fact_relp) or (seg_last_year is None and running_relp): relp = True
                    if year is None:
                        ys = [y for _, _, y in find_years(sec)]
                        if ys: year = ys[-1]
            if DBG: print('   DBG', round(n['value']/1e7,3) if n['money'] else n['value'], metric, year, 'orig' if orig else '', 'rev_inh' if revised_inherit else '', '|', n['pre'][-50:])
            if orig:
                last_orig_metric = metric; last_orig_year = year; last_orig_relp = relp
                continue
            if revised_inherit and not n['is_row'] and last_orig_year is not None and (nearest_year(n, s) is None or nearest_year(n, s) == last_orig_year):
                year = last_orig_year
            if year is None and orig: continue
            if year is None:
                if metric in ('rev', 'opex', 'opprof', 'oploss', 'opex_pct') and not orig:
                    orphans.append((metric, n['value']))
                continue
            if revised_inherit and last_orig_relp: relp = True
            facts.append((year, metric, n['value'], ('row' if n['is_row'] else 'txt') + ('_relp' if relp else '') + (('@%d' % relp_alt) if (relp and relp_alt is not None and relp_alt != year) else '')))
            _expl = (nearest_year(n, s) is not None and not relp) if not n['is_row'] else True
            seg_fact_idx.append((len(facts) - 1, _expl))
            if _row_prev and isinstance(year, int):
                cand_map[len(facts) - 1] = [year - 1, year]
            if not _expl and isinstance(year, int):
                cset = {year}
                for c_ in (running_year, (running_year or 0) - 1, (running_year or 0) + 1, (max_year or 0) + 1, last_fact_year,
                           (next_explicit[si] - 1) if si < len(next_explicit) and next_explicit[si] else None, relp_alt):
                    if isinstance(c_, int) and 2000 < c_ < 2035: cset.add(c_)
                cand_map[len(facts) - 1] = sorted(cset)
            seg_last_metric = metric
            _seg_metric_hold[0] = metric
            if not (not n['is_row'] and re.search(r"\b(?:up|down|rising|falling|climbing)? ?from\s*$|\bagainst\s*$|compared with\s*$", n['pre'][-25:], re.I) and last_fact_year is not None):
                last_fact_year = year   # a base figure ('..., up from Rs X in FY22') does not become 'that year'

            last_fact_relp = relp
        if any('_relp' in facts[i][3] for i, _ in seg_fact_idx):
            for i, explicit in seg_fact_idx:
                y_, m_, v_, k_ = facts[i]
                if not explicit and '_relp' not in k_:
                    facts[i] = (y_, m_, v_, k_ + '_relp')
        # update running year after processing segment
        _raw = [y_ for _, _, y_ in find_years(s) if 2000 < y_ < 2035]
        _adj = seg_years(s, skip_base=False)
        if not sg['is_row'] and len(_raw) == len(_adj) and any(a_ == r_ - 1 for a_, r_ in zip(_adj, _raw)) and REL_PREV.search(s):
            last_prev_ref = [a_ for a_, r_ in zip(_adj, _raw) if a_ == r_ - 1][0]
        ys = seg_years(s)
        prev_seg_explicit = bool(ys) and not sg['is_row']
        if ys: running_relp = False
        if not ys and not sg['is_row'] and isinstance(last_fact_year, int) and seg_nums and any(True for _ in seg_nums):
            running_year = last_fact_year
            running_relp = last_fact_relp
        if ys and not re.search(r"founded|established|guid|forecast", s, re.I):
            running_year = ys[-1]
        ysrow = ys if not sg['is_row'] else [y for _, _, y in find_years(s)]
        if ysrow and not re.search(r"founded|established|guid|forecast|outlook", s, re.I):
            max_year = max([max_year or 0] + ysrow)
        if not sg['is_row'] and REL_FOLLOW.search(s) and not ys and running_year and not re.match(r"^(?:-\s*)?The following year[^.]{0,3}[,:]", s):
            running_year = running_year + 1
    extract.orphans = orphans
    extract.cand_map = cand_map
    return facts, main, rivals

def seg_years(s, skip_base=True):
    out = []
    for a, b, y in find_years(s):
        if not (2000 < y < 2035): continue
        pre = s[max(0, a - 40):a]
        if skip_base and re.search(r"(?:over|compared with|compared to|against|versus|vs\.?|than|from|(?:%|per\s?cent|percent|rise|growth|gain|fall|decline)\s+on)\s+(?:the\s+)?(?:year ended March\s)?$", s[max(0, a - 25):a], re.I) and not re.search(r"\bto\b", s[b:b+40]):
            continue
        # '..., up from Rs 232 crore in FY 2021-22': the base year of a comparison is not the year being discussed
        if skip_base and re.search(r"\b(?:up|down|rising|falling)\s+from\s+(?:Rs\.?|INR|₹)?\s*[\d.,]+\s*(?:crores?|cr|lakhs?|million|billion|bn|mn)?\.?\s*(?:in|for)\s+(?:the\s+)?$", s[max(0, a - 70):a], re.I) and not re.search(r"\bto\b", s[b:b+40]):
            continue
        if re.search(r"(?:year|period) (?:earlier|before) than\s+(?:the\s+)?(?:FY\s?|fiscal\s)?$|(?:a year|just|immediately|right|one year|year) (?:before|preceding)\s+(?:the\s+)?$|preceding\s+(?:the\s+)?$", pre, re.I): y -= 1
        elif AFTER_PRE.search(pre): y += 1
        out.append(y)
    return out

def nearest_year(n, s):
    yrs = [(a, b, y) for a, b, y in find_years(s) if 2000 < y < 2035]
    nb = [(a, b, y) for a, b, y in yrs if re.match(r"^,?\s*when\b", s[b:b + 10], re.I) or not (re.search(r"(?:over|compared with|compared to|against|versus|vs\.?|(?<!earlier )(?<!later )(?<!before )(?<!after )than|from the level (?:of|in)|over the level (?:of|reached in|in))\s+(?:in\s+|for\s+)?(?:the\s+)?(?:FY\s?|fiscal\s|year ended March\s)?$", s[max(0, a - 35):a], re.I)
                                             or (re.search(r"\bfrom\s+(?:the\s+)?(?:FY\s?|fiscal\s|year ended March\s)?$", s[max(0, a - 25):a], re.I) and not re.search(r"^\W*(?:\w+\W+){0,3}to\b", s[b:b + 40])))]
    yrs = nb
    if not yrs: return None
    others = [(o['start'], o['end']) for o in n.get('_seg_nums', []) if o['start'] != n['start']]
    def blocked(a, b):
        lo, hi = (b, n['start']) if b <= n['start'] else (n['end'], a)
        return any(lo <= os_ and oe <= hi for os_, oe in others)
    cands = [(a, b, y) for a, b, y in yrs if not blocked(a, b) and not (a >= n['end'] and re.search(r",\s*(?:while|whereas|but)\b|;|,\s*and (?:the|its|their)\b", s[n['end']:a]))]
    if not cands:
        distinct = set(y for _, _, y in yrs)
        after_ok = not re.search(r"(?:up|down|rose|fell|increas\w*|decreas\w*|grew|climb\w*) from\b", s[n['end']:yrs[0][0]]) if yrs[0][0] >= n['end'] else True
        if re.search(r"\bthen\b", n['pre'][-40:]) and yrs[0][0] >= n['end']: after_ok = False
        if len(distinct) == 1 and (yrs[0][1] <= n['start'] or (after_ok and not REL_FOLLOW.search(s) and not REL_PREV.search(s))):
            a, b, y = yrs[0]
            if re.search(r"(?:year|period) (?:earlier|before) than\s+(?:the\s+)?(?:FY\s?|fiscal\s)?$|(?:a year|just|immediately|right|one year|year) (?:before|preceding)\s+(?:the\s+)?$|preceding\s+(?:the\s+)?$", s[max(0, a - 40):a], re.I): y -= 1
            elif AFTER_PRE.search(s[max(0, a - 30):a]): y += 1
            if REL_FOLLOW.search(s[b:n['start']]): y += 1
            return y
        return None
    if any(b <= n['start'] for a, b, y in cands):
        cands = [(a, b, y) for a, b, y in cands if b <= n['start'] or not re.search(r"[,;]", s[n['end']:a])] or cands
    def dist(t):
        a, b, _ = t
        if b <= n['start']:
            gap = s[b:n['start']]
            pen = 6.0 if re.search(r"\band\b|,|\bto\b", gap) else 1.0
            return (n['start'] - b) * pen
        return 0.7 * (a - n['end'])
    a, b, y = min(cands, key=dist)
    if b <= n['start'] and REL_FOLLOW.search(s[b:n['start']]):
        return y + 1
    if AFTER_PRE.search(s[max(0, a - 30):a]):
        return y + 1
    if re.search(r"(?:year|period) (?:earlier|before) than\s+(?:the\s+)?(?:FY\s?|fiscal\s)?$|(?:a year|just|immediately|right|one year|year) (?:before|preceding)\s+(?:the\s+)?$|preceding\s+(?:the\s+)?$", s[max(0, a - 40):a], re.I):
        return y - 1
    # 'from X in 2022 to Y in 2023' / 'X before the period under review'
    if re.search(r"(?:a )?year before\s*$|preceding year[^.]*$", s[:n['start']][-40:], re.I) and b > n['start'] and not re.search(r"\bto\s*(?:Rs\.?|INR|₹)?\s*$", s[:n['start']]):
        return y - 1
    return y

def explicit_max_year(text):
    from numparse import normalise
    from textutil import split_segments
    best = None
    for sg in split_segments(normalise(text)):
        st = sg['text']
        if re.search(r"guid|forecast|outlook|founded|established|incorporated|registered", st, re.I): continue
        for a, b, y in find_years(st):
            if 2000 < y < 2035 and not re.search(r"(?:year|period) (?:after|following)\s+(?:the\s+)?$", st[max(0, a - 30):a], re.I):
                best = y if best is None else max(best, y)
    return best

def compute(facts):
    by = {}
    for y, m, v, k in facts:
        by.setdefault(y, {}).setdefault(m, []).append(v)
    years = sorted(by)
    if not years: return {}, [], {}, {}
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
    return prof, last3, by, rev

def features(text):
    facts, main, rivals = extract(text)
    ex = [y for y, m, v, k in facts if y not in ('LATEST', 'FOLLOW')]
    if any(y == 'FOLLOW' for y, m, v, k in facts) and ex:
        exp = explicit_max_year(text)
        base = exp if exp is not None else max(ex)
        known = {(m, round(v, -3)): y for y, m, v, k in facts if y not in ('LATEST', 'FOLLOW')}
        facts = [((known.get((m, round(v, -3)), base + 1)) if y == 'FOLLOW' else y, m, v, k) for y, m, v, k in facts]
    facts = [f for f in facts if f[0] != 'FOLLOW']
    ex = [y for y, m, v, k in facts if y != 'LATEST']
    if any(y == 'LATEST' for y, m, v, k in facts):
        mx = max(ex) if ex else None
        L = (mx + 1) if mx is not None else None
        facts = [((L if y == 'LATEST' else y), m, v, k + ('_latest' if y == 'LATEST' else '')) for y, m, v, k in facts if not (y == 'LATEST' and L is None)]
    CORE = ('rev', 'opex', 'opprof', 'oploss', 'opex_pct', 'growth', 'growth_neg')
    ints = [y for y, m, v, k in facts if isinstance(y, int) and m in CORE]
    if ints and any('_relp' in k for y, m, v, k in facts):
        ymax_ = max(ints)
        firm = {}
        for y, m, v, k in facts:
            if '_relp' not in k and m in CORE: firm.setdefault(y, set()).add(m)
        def has_profit(ms):
            return bool(ms) and ('opprof' in ms or 'oploss' in ms or (('rev' in ms or 'growth' in ms or 'growth_neg' in ms) and ('opex' in ms or 'opex_pct' in ms)))
        empty = [y for y in (ymax_ - 2, ymax_ - 1) if not firm.get(y)]
        newf = []
        for y, m, v, k in facts:
            if '_relp' in k and m in CORE:
                alt = int(k.split('@')[1]) if '@' in k else None
                if len(empty) == 1 and not has_profit(firm.get(empty[0])):
                    y = empty[0]
                elif alt is not None and has_profit(firm.get(y)) and not has_profit(firm.get(alt)) and ymax_ - 2 <= alt <= ymax_:
                    y = alt
            newf.append((y, m, v, k))
        facts = newf
    cand_map = dict(getattr(extract, 'cand_map', {}))
    for idx_, f_ in enumerate(facts):
        # 'that latest year' may be the latest year already named in the report, or the one after it
        if '_latest' in f_[3] and isinstance(f_[0], int) and idx_ not in cand_map:
            cand_map[idx_] = [f_[0] - 1, f_[0]]
    orph = list(getattr(extract, 'orphans', []))
    base_facts = list(facts)
    # orphans join the search as facts with every plausible year as candidate
    ex_years = [y for y, m, v, k in base_facts if isinstance(y, int)]
    if ex_years and orph:
        lo, hi = min(ex_years), max(ex_years)
        for m, v in orph:
            for mm in (('rev', 'opex', 'opprof') if m == '?' else (m,)):
                cand_map[len(base_facts)] = [None] + list(range(lo, hi + 2))
                base_facts.append((None, mm, v, 'orphan'))
    def assemble(fs):
        return [f for f in fs if f[0] is not None]
    def score(fs):
        prof, last3, by, rev = compute(assemble(fs))
        filled = sum(prof.get(y) is not None for y in last3)
        conflicts = 0
        for y, d in by.items():
            for m, vals in d.items():
                u = []
                for v in vals:
                    if not any(abs(v - w) <= 0.01 * max(abs(w), 1) for w in u): u.append(v)
                conflicts += len(u) - 1
        dev = sum(1 for idx, f in enumerate(fs) if idx in cand_map and f[0] != (facts[idx][0] if idx < len(facts) else None))
        placed = [f for f in fs if f[3] == 'orphan' and f[0] is not None]
        dup = len(placed) - len(set(f[2] for f in placed))
        implaus = 0
        for y, d in by.items():
            r_ = (d.get('rev') or [None])[-1]; o_ = (d.get('opex') or [None])[-1]
            if r_ and o_ and not (0.3 * r_ < o_ < 1.5 * r_): implaus += 1
        return 3 * filled - 1.0 * conflicts - 0.3 * dev - 3 * dup - 2 * implaus
    def descend(order):
        cur = list(base_facts)
        best = score(cur)
        for _ in range(3):
            improved = False
            for idx in order:
                cands = cand_map[idx]
                y0, m0, v0, k0 = cur[idx]
                for c in cands:
                    if c == y0: continue
                    trial = list(cur); trial[idx] = (c, m0, v0, k0)
                    sc = score(trial)
                    if sc > best + 1e-9:
                        best, cur, improved = sc, trial, True
                        y0 = c
            if not improved: break
        return best, cur
    # coordinate descent can stop in a local optimum; also try the reverse order and keep the better assignment
    order = list(cand_map)
    b1, c1 = descend(order)
    b2, c2 = descend(order[::-1]) if len(order) > 1 else (b1, c1)
    cur = c2 if b2 > b1 + 1e-9 else c1
    facts = assemble(cur)
    prof, last3, by, rev = compute(facts)
    if not last3: return dict(profits=None, years=None, partial=None), facts
    p = [prof.get(y) for y in last3]
    if any(v is None for v in p):
        # 'the most recent j periods': a report may skip a calendar year, so fall back to the
        # three most recent periods for which the report gives an operating result
        rep = sorted(y for y in prof if prof[y] is not None)[-3:]
        if len(rep) == 3:
            last3 = rep; p = [prof[y] for y in rep]
    return dict(profits=p if all(v is not None for v in p) else None, partial=p, years=last3, rev=rev, prof=prof), facts
