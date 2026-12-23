from pathlib import Path
from statistics import mean, stdev
from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict
import json
import csv
from model import Config, run

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'результаты'
OUT.mkdir(exist_ok=True)


def plan():
    for arch in ['sync','broker']:
        for scenario in 'ABC':
            for seed in range(1,31):
                yield Config(arch,scenario,seed)
        for rate in [6,9,12,14,16,18,20]:
            for seed in range(101,111):
                yield Config(arch,'A',seed,rate,600,1800,series='rate')
    for seed in range(201,211):
        for timeout in [.5,1,2,4]:
            yield Config('sync','B',seed,timeout=timeout,series='timeout')
        for k in [50,150,300,600,1000]:
            yield Config('broker','B',seed,capacity=k,series='capacity')
    for seed in range(301,311):
        yield Config(seed=seed,warmup=500,horizon=5000,series='reference')


def save_csv(file, rows):
    with (OUT / file).open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def simulate(c):
    if c.seed != 1:
        return run(c)
    orders, trace = [], []
    result = run(c,trace=trace,orders=orders)
    for prefix,data in [('trace',trace),('orders',orders)]:
        save_csv(f'{prefix}_{c.scenario}_{c.architecture}.csv',data)
    return result


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        series = r['series']
        value = r.get(series,r['scenario'])
        groups[f"{series}_{value}_{r['architecture']}"].append(r)
    for s in 'ABC':
        for x,y in zip(groups[f'main_{s}_sync'],groups[f'main_{s}_broker']):
            assert x['seed']==y['seed'] and x['n']==y['n']
            groups[f'delta_{s}'].append({k:y[k]-x[k] for k in ('loss','response_p95','completion_p95')})
    result = {}
    for key, group in groups.items():
        n = len(group)
        t = {10:2.262157,30:2.04523}[n]
        result[key] = {}
        for k,v in group[0].items():
            if isinstance(v,(float,int)):
                data = [row[k] for row in group]
                result[key][k] = [mean(data), t*stdev(data)/n**.5]
    return result


if __name__ == '__main__':
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(simulate,plan()))
    assert len(rows)==420
    save_csv('runs.csv',rows)
    for name,obj in [('runs',rows),('summary',summarize(rows))]:
        (OUT / (name+'.json')).write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf8')
    from figures import draw
    draw()

