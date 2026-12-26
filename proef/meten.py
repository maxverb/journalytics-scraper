"""Laat het model de testkoppen beoordelen. Print alleen aantallen: het logboek is openbaar."""
import json, re, sys, time, urllib.request, pathlib, base64, os
P = json.loads((pathlib.Path(__file__).parent / 'vragen.json').read_text())
deel, delen = int(sys.argv[2]), int(sys.argv[3])
taken = json.load(open(sys.argv[1]))[deel::delen]
MET_INTRO = P['zelfde'].replace('Twee nieuwskoppen, A van een concurrent en B van een regionale omroep.', 'Een nieuwskop A van een concurrent, en een kop B van een regionale omroep met het begin van dat artikel.').replace('maar de koppen bewijzen het niet', 'maar de tekst bewijst het niet').replace('De koppen zijn', 'De teksten zijn')
def vraag(s, u, n, denk=False, slot=0):
    d = {'messages': [{'role': 'system', 'content': s}, {'role': 'user', 'content': u}], 'temperature': 0, 'max_tokens': n,
         'cache_prompt': True, 'id_slot': slot, 'chat_template_kwargs': {'enable_thinking': denk}}
    r = json.load(urllib.request.urlopen(urllib.request.Request('http://localhost:8080/v1/chat/completions', json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=900))
    return r['choices'][0]['message'].get('content') or ''
def zelfde(x, k, intro, denk):
    b = k['titel'] + (f"\nBegin van B: {k['intro'][:320]}" if intro else '')
    m = re.findall(r'"antwoord":\s*"(\w+)"', vraag(MET_INTRO if intro else P['zelfde'], f"A: {x['kop']}\nB: {b}", 2500 if denk else 60, denk, 2 if intro else 1))
    return m[-1] if m else 'leeg'
def kies(x, intro):
    l = '\n'.join(f"{i}. {k['titel']}" + (f" ({k['intro'][:160]})" if intro and k['intro'] else '') for i, k in enumerate(x['kandidaten'], 1))
    m = re.findall(r'"nummer":\s*"?(\d+)', vraag(P['kiezen'], f"Concurrent: {x['kop']}\n\n{l}", 100))
    return int(m[-1]) if m and int(m[-1]) <= len(x['kandidaten']) else -1
begin = time.time(); uit = []
for n, x in enumerate(taken):
    if time.time() - begin > 5400: break
    r = {'id': x['id'], 'set': x['set']}
    heeft = any(k['intro'] for k in x['kandidaten'])
    if x.get('vast'): r['kies'] = r['kies_intro'] = 1
    else:
        r['kies'] = kies(x, False); r['kies_intro'] = kies(x, True) if heeft else r['kies']
    r['paren'] = {}
    for nr in {r['kies'], r['kies_intro']} - {0, -1}:
        k = x['kandidaten'][nr - 1]; p = {}
        for intro in ([False, True] if k['intro'] else [False]):
            a = zelfde(x, k, intro, False); p['intro' if intro else 'kop'] = a
            if a != 'nee': p['intro_denk' if intro else 'kop_denk'] = zelfde(x, k, intro, True)
        r['paren'][str(nr)] = p
    uit.append(r)
    if n % 20 == 0: print(f'UIT {n + 1} van {len(taken)}, {time.time() - begin:.0f}s', flush=True)
print(f'UIT klaar: {len(uit)} van {len(taken)} in {time.time() - begin:.0f}s')
d = {'message': f'Uitkomst deel {deel}', 'branch': 'matching-proef', 'content': base64.b64encode(json.dumps(uit).encode()).decode()}
for poging in range(8):
    try:
        urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{os.environ['DOEL']}/contents/{sys.argv[4]}/deel{deel}.json", json.dumps(d).encode(), {'Authorization': 'Bearer ' + os.environ['SLEUTEL']}, method='PUT')); print('UIT bewaard'); break
    except Exception as e: print(type(e).__name__, getattr(e, 'code', '')); time.sleep(5 + deel)
