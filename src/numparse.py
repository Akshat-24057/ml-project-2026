"""Deterministic text normalisation: number words -> digits, and money/percent parsing."""
import re

UNITS = {'zero':0,'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,
         'ten':10,'eleven':11,'twelve':12,'thirteen':13,'fourteen':14,'fifteen':15,'sixteen':16,
         'seventeen':17,'eighteen':18,'nineteen':19}
TENS = {'twenty':20,'thirty':30,'forty':40,'fifty':50,'sixty':60,'seventy':70,'eighty':80,'ninety':90}
SCALES = {'hundred':100,'thousand':1000}
NUMW = set(UNITS)|set(TENS)|set(SCALES)
_word_re = re.compile(r"\b(?:(?:%s)(?:[\s-]+(?:and[\s-]+)?(?=(?:%s)\b))?)+\b" % (
    '|'.join(sorted(NUMW, key=len, reverse=True)), '|'.join(sorted(NUMW, key=len, reverse=True))), re.I)

def _words_to_int(s):
    toks = [w for w in re.split(r"[\s-]+", s.lower()) if w and w != 'and']
    total, cur = 0, 0
    for w in toks:
        if w in UNITS: cur += UNITS[w]
        elif w in TENS: cur += TENS[w]
        elif w == 'hundred': cur = max(cur, 1) * 100
        elif w == 'thousand': total += max(cur, 1) * 1000; cur = 0
    return total + cur

def words_to_digits(text):
    def rep(m):
        s = m.group(0)
        # 'one' alone is often a pronoun ('the one', 'one year'): keep conversion, harmless for features
        return str(_words_to_int(s))
    return _word_re.sub(rep, text)

SCALE = {'crore':1e7,'cr':1e7,'crores':1e7,'lakh':1e5,'lakhs':1e5,'lac':1e5,'million':1e6,'mn':1e6,
         'billion':1e9,'bn':1e9,'thousand':1e3}

NUM = r"\d(?:[\d,]*\d)?(?:\.\d+)?|\.\d+"
MONEY_RE = re.compile(
    r"(?P<cur>(?<![A-Za-z])(?:R[sS]\.?|INR|₹)\s*)?(?P<num>%s)\s*(?P<scale>crores?|cr\b\.?|lakhs?|lac\b|million|mn\b|billion|bn\b|thousand)?(?P<rup>\s*rupees)?"
    r"(?P<pct>\s*(?:%%|per\s*cent|percent))?" % NUM, re.I)

def to_float(s):
    return float(s.replace(',', ''))

def extract_numbers(text):
    """Return list of dicts: value (scaled to rupees if money), raw, start, end, money(bool), pct(bool), scaled(bool)."""
    out = []
    for m in MONEY_RE.finditer(text):
        raw = m.group('num')
        if raw in ('.', ','): continue
        try: v = to_float(raw)
        except ValueError: continue
        sc = m.group('scale')
        money = bool(m.group('cur')) or bool(m.group('rup'))
        mult = 1.0
        if sc:
            key = sc.lower().rstrip('.').strip()
            mult = SCALE.get(key, 1.0)
        out.append(dict(value=v*mult, base=v, raw=m.group(0).strip(), start=m.start(), end=m.end(),
                        money=money or (sc is not None and sc.lower().startswith(('cr','lakh','lac')) ),
                        pct=bool(m.group('pct')), scale=sc))
    return out

_num_thousand = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s+thousand\b", re.I)

def normalise(text):
    t = _num_thousand.sub(lambda m: ('%g' % (float(m.group(1).replace(',', '')) * 1000)), text)
    t = words_to_digits(t)
    t = re.sub(r"(\d[\d,]*(?:\.\d+)?) 1000\b", lambda m: ('%g' % (float(m.group(1).replace(',', '')) * 1000)), t)
    return t
