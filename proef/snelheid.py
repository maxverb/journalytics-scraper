"""Snelheid van het model, met verzonnen koppen."""
import json, re, time, urllib.request
import pathlib
P = json.loads((pathlib.Path(__file__).parent / 'vragen.json').read_text())
def vraag(s, u, n, denk=False):
    d = {'messages': [{'role': 'system', 'content': s}, {'role': 'user', 'content': u}], 'temperature': 0, 'max_tokens': n,
         'cache_prompt': True, 'chat_template_kwargs': {'enable_thinking': denk}}
    t = time.time()
    r = json.load(urllib.request.urlopen(urllib.request.Request('http://localhost:8080/v1/chat/completions', json.dumps(d).encode(), {'Content-Type': 'application/json'}), timeout=900))
    m = r['timings']
    print(f"{time.time()-t:.1f}s prompt {m['prompt_n']} ({m['prompt_per_second']:.0f}/s) uit {m['predicted_n']} ({m['predicted_per_second']:.1f}/s) {r['choices'][0]['message'].get('content')!r}", flush=True)
k = ['Brand verwoest schuur in Lutjebroek', 'Gemeente Lutjebroek stopt met betaald parkeren', 'Drie gewonden bij botsing op de dijk', 'Zwembad De Plons blijft toch open', 'Raad wil opheldering over nieuwe brug', 'Burgemeester neemt afscheid na twaalf jaar']
for kop in ('Vuur legt opstal in de as aan Dorpsweg Lutjebroek', 'De Plons gered: gemeente trekt portemonnee', 'Voetballer tekent bij derdedivisionist'):
    vraag(P['kiezen'], f'Concurrent: {kop}\n\n' + '\n'.join(f'{i}. {x}' for i, x in enumerate(k, 1)), 100)
vraag(P['zelfde'], f'A: Vuur legt opstal in de as aan Dorpsweg Lutjebroek\nB: {k[0]}', 60)
vraag(P['zelfde'], f'A: De Plons gered: gemeente trekt portemonnee\nB: {k[3]}', 60)
vraag(P['zelfde'], f'A: De Plons gered: gemeente trekt portemonnee\nB: {k[3]}', 2500, True)
