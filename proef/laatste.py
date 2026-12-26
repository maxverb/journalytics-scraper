"""Laatste controle met de echte code (taalmodel.beoordeel). Print alleen aantallen."""
import json, sys, time, os, base64, requests, collections
sys.path.insert(0, '.')
import taalmodel
deel, delen, waar = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
taken = json.load(open(sys.argv[1]))[deel::delen]; b = time.time(); uit = []; c = collections.Counter()
for n, x in enumerate(taken):
    if time.time() - b > 4000: break
    try: o, e = taalmodel.beoordeel(x['kop'], x['kandidaten'], x.get('begin'))
    except taalmodel.ModelFout as f: o, e = 'fout ' + str(f), None
    uit.append({'id': x['id'], 'oordeel': o, 'eigen': e}); c[o] += 1
    if n % 10 == 0: print(f'UIT {n + 1} van {len(taken)}, {time.time() - b:.0f}s', flush=True)
print(f'UIT klaar: {len(uit)} van {len(taken)} in {time.time() - b:.0f}s', dict(c))
for p in range(15):
    r = requests.put(f"https://api.github.com/repos/{os.environ['DOEL']}/contents/{waar}/deel{deel}.json", headers={'Authorization': 'Bearer ' + os.environ['SLEUTEL']},
        json={'message': f'Uitkomst deel {deel}', 'branch': 'matching-proef', 'content': base64.b64encode(json.dumps(uit).encode()).decode()})
    if r.ok: print('UIT bewaard'); break
    time.sleep(3 + deel)
