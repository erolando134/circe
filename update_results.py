#!/usr/bin/env python3
"""Robot de CIRCE: lee los últimos resultados y los agrega a results.json.
Reglas de seguridad: nunca borra ni cambia un resultado ya guardado; descarta todo lo que no sea válido;
si una fuente falla o cambia de formato, termina con error (GitHub te avisa) y deja el archivo intacto.
Uso:  python3 update_results.py            (actualiza results.json)
      python3 update_results.py --dry-run  (muestra lo que leyó, sin escribir)
      python3 update_results.py --file P3.html --game FL:p3   (prueba con un archivo local)"""
import re, sys, json, os, html, time, argparse, datetime, urllib.request
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'results.json')
BASE = 'https://www.lottery.net/'
PATHS = [('FL', 'p3', 'florida/pick-3/numbers'), ('FL', 'p4', 'florida/pick-4/numbers'),
         ('GA', 'p3', 'georgia/cash-3/numbers'), ('GA', 'p4', 'georgia/cash-4/numbers')]
HOSTS = ['https://www.lottery.net/', 'https://www.lottery.net/amp/', 'https://lottery.net/', 'https://lottery.net/amp/']
SOURCES = [(st, g, [h + path for h in HOSTS]) for st, g, path in PATHS]   # varias direcciones por juego
SESS = {'FL': {'midday': 'M', 'evening': 'E'}, 'GA': {'midday': 'M', 'evening': 'E', 'night': 'N'}}
MONTHS = {m: i + 1 for i, m in enumerate('January February March April May June July August September October November December'.split())}
DATE_RE = re.compile(r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+(' + '|'.join(MONTHS) + r')\s+(\d{1,2}),?\s+(\d{4})')
NAME_RE = re.compile(r'\b(Midday|Evening|Night)\b', re.I)
TIME_RE = re.compile(r'\b\d{1,2}:\d{2}\s*(?:[AaPp]\.?[Mm]\.?)?')   # horas como "1:30 PM": no son cifras del número

class Txt(HTMLParser):
    def __init__(s): super().__init__(); s.t = []; s.skip = 0
    def handle_starttag(s, tag, a):
        if tag in ('script', 'style'): s.skip += 1
        s.t.append(' ')
    def handle_endtag(s, tag):
        if tag in ('script', 'style') and s.skip: s.skip -= 1
        s.t.append(' ')
    def handle_data(s, d):
        if not s.skip: s.t.append(d)

def to_text(h):
    p = Txt(); p.feed(h)
    return re.sub(r'\s+', ' ', html.unescape(' '.join(p.t)))

def parse(text, st, n):
    """Devuelve {(fecha, sorteo): 'cifras'} con n cifras (3 o 4). Ignora cifras extra (p. ej. Fireball)."""
    out = {}
    ds = list(DATE_RE.finditer(text))
    for i, m in enumerate(ds):
        seg = text[m.end(): ds[i + 1].start() if i + 1 < len(ds) else len(text)]
        date = '%04d-%02d-%02d' % (int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)))
        names = list(NAME_RE.finditer(seg))
        for j, nm in enumerate(names):
            se = SESS[st].get(nm.group(1).lower())
            part = seg[nm.end(): names[j + 1].start() if j + 1 < len(names) else len(seg)]
            digs = re.findall(r'(?<![\d.])\d(?![\d.])', TIME_RE.sub(' ', part))[:n]
            if se and len(digs) == n:
                out.setdefault((date, se), ''.join(digs))
    return out

def valid_date(s):
    try: datetime.date.fromisoformat(s); return True
    except ValueError: return False

def fetch(urls):
    last = None
    for u in (urls if isinstance(urls, list) else [urls]):
        try:
            h = fetch1(u)
            if 'Midday' in h or 'Evening' in h: return h
            last = ValueError('respuesta sin resultados: ' + u)
        except Exception as e:
            last = e; print('   no respondió', u, '-', e)
    raise last

def fetch1(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36', 'Accept': 'text/html,*/*'})
    err = None
    for i in range(2):   # la página a veces no contesta: se reintenta
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            err = e; time.sleep(3 * (i + 1))
    raise err

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--file'); ap.add_argument('--game'); a = ap.parse_args()
    today = datetime.datetime.now(ZoneInfo('America/New_York')).date().isoformat()
    found, failed = {}, []
    srcs = [(a.game.split(':')[0], a.game.split(':')[1], a.file)] if a.file else SOURCES
    for st, g, url in srcs:
        n = 3 if g == 'p3' else 4
        try:
            h = open(url, encoding='utf-8').read() if a.file else fetch(url)
            txt = to_text(h)
            rows = parse(txt, st, n)
            if not rows:
                i = txt.find('Midday'); print('MUESTRA DEL TEXTO (para ajustar el lector):', txt[max(0, i - 200): i + 400] if i >= 0 else txt[:600])
            if not rows: raise ValueError('no se reconoció ningún resultado (¿cambió el formato?)')
            print('%s %s: %d resultados leídos (más reciente: %s)' % (st, g, len(rows), max(k[0] for k in rows)))
            for k in sorted(rows, reverse=True)[:3]: print('   muestra:', k, rows[k])
            for (d, se), v in rows.items():
                if not valid_date(d) or d > today: continue
                found.setdefault((st, d, se), {})[g] = v
        except Exception as e:
            failed.append('%s %s: %s' % (st, g, e)); print('FALLO', st, g, '-', e)
    try: cur = json.load(open(OUT, encoding='utf-8')) if os.path.exists(OUT) else {}
    except Exception as e: sys.exit('results.json actual no se pudo leer; no se toca: %s' % e)
    draws = cur.get('draws', []) if isinstance(cur.get('draws'), list) else []
    idx = {(d['st'], d['date'], d['se']): d for d in draws if isinstance(d, dict)}
    added = conflicts = 0
    for k, v in sorted(found.items()):
        old = idx.get(k)
        if old is None:
            idx[k] = {'st': k[0], 'date': k[1], 'se': k[2], 'p3': v.get('p3'), 'p4': v.get('p4')}; added += 1
        else:
            for g in ('p3', 'p4'):
                if g in v:
                    if old.get(g) in (None, ''): old[g] = v[g]; added += 1
                    elif old[g] != v[g]: conflicts += 1; print('CONFLICTO (se conserva lo guardado)', k, g, old[g], v[g])
    print('nuevos: %d · conflictos: %d · fuentes con fallo: %d' % (added, conflicts, len(failed)))
    if added and not a.dry_run:
        new = {'updated': today, 'draws': sorted(idx.values(), key=lambda d: (d['date'], d['st'], d['se']))}
        tmp = OUT + '.tmp'; json.dump(new, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0); os.replace(tmp, OUT)
    if failed and len(failed) == len(srcs): sys.exit('TODAS las fuentes fallaron: ' + ' | '.join(failed))
    if failed: print('Aviso: fallaron algunas fuentes:', ' | '.join(failed))

if __name__ == '__main__': main()
