"""Событийная модель. Единица модельного времени — секунда."""
import argparse
import math
import random
from dataclasses import dataclass, asdict
import simpy

MEANS = (0.04, 0.20, 0.06, 0.03)
CAP = (4, 3, 2, 1)


@dataclass
class Config:
    architecture: str = 'sync'
    scenario: str = 'A'
    seed: int = 1
    rate: float = 9
    warmup: int = 120
    horizon: int = 720
    timeout: float = 2
    capacity: int = 300
    gateway: int = 60
    series: str = 'main'


def erlang(rate, mean, c):
    a = rate * mean
    rho = a / c
    if rho >= 1:
        raise ValueError('Нет стационарного режима')
    tail = a**c / math.factorial(c) / (1 - rho)
    p = tail / (sum(a**k / math.factorial(k) for k in range(c)) + tail)
    return rho, p * rho / (1 - rho)


def workload(cfg):
    arrivals = random.Random(cfg.seed)
    service = random.Random(100000 + cfg.seed)
    spans = [(0, cfg.horizon, cfg.rate)]
    if cfg.scenario == 'B':
        spans = [(0, 240, cfg.rate), (240, 360, 20), (360, cfg.horizon, cfg.rate)]
    for start, end, rate in spans:
        t = start
        while True:
            t += arrivals.expovariate(rate)
            if t >= end:
                break
            yield t, [service.expovariate(1 / m) for m in MEANS]


class Meter(simpy.Resource):
    """Интегралы между соседними изменениями состояния."""
    def __init__(self, env, capacity, cfg):
        super().__init__(env, capacity)
        self.cfg = cfg
        self.last = cfg.warmup
        self.busy_area = self.queue_area = self.maximum = 0

    def record(self):
        stop = min(self._env.now, self.cfg.horizon)
        if stop > self.last:
            dt = stop - self.last
            self.busy_area += dt * self.count
            self.queue_area += dt * len(self.queue)
            self.maximum = max(self.maximum, len(self.queue))
            self.last = stop

    def request(self):
        # Resource помещает запрос в очередь до вызова _trigger_put.
        self.record()
        return super().request()

    def release(self, request):
        self.record()
        return super().release(request)

    def _trigger_get(self, event):
        self.record()
        super()._trigger_get(event)

    def _trigger_put(self, event):
        self.record()
        super()._trigger_put(event)


def percentile(values):
    if not values:
        return float('nan')
    v = sorted(values)
    i = .95 * (len(v) - 1)
    return v[int(i)] + (i % 1) * (v[math.ceil(i)] - v[int(i)])


def run(cfg, inputs=None, trace=None, orders=None):
    env = simpy.Environment()
    broker = cfg.architecture == 'broker'
    ref = cfg.series == 'reference'
    gate = Meter(env, cfg.gateway, cfg)
    nodes = [Meter(env, c, cfg) for c in CAP]
    cohort = []

    def handle(t, times):
        row = dict(arrival=t, response=None, completion=None, outcome='', retries=0)
        if t >= cfg.warmup:
            cohort.append(row)

        def reject(reason):
            row.update(response=env.now, completion=env.now, outcome=reason)

        g = gate.request()
        try:
            if ref:
                yield g
            else:
                yield g | env.timeout(3)
            if not g.triggered:
                gate.record()
                g.cancel()
                return reject('gateway')
            for i, resource in enumerate(nodes):
                if broker and i == 1:
                    yield env.timeout(.005)
                    if resource.count + len(resource.queue) >= resource.capacity + cfg.capacity:
                        return reject('overflow')
                for attempt in range(2):
                    request = resource.request()
                    if broker and i == 1:
                        row['response'] = env.now
                        gate.release(g)
                        g = None
                    if ref or (broker and i >= 1):
                        yield request
                    else:
                        yield request | env.timeout(cfg.timeout)
                    if request.triggered:
                        break
                    resource.record()
                    request.cancel()
                    if attempt:
                        return reject('timeout')
                    row['retries'] += 1
                    yield env.timeout(.1)
                slow = i == 1 and cfg.scenario == 'C' and 240 <= env.now < 360
                yield env.timeout(times[i] * (3 if slow else 1))
                resource.release(request)
            if row['response'] is None:
                row['response'] = env.now
            row.update(completion=env.now, outcome='success')
        finally:
            if g is not None and g.triggered:
                gate.release(g)

    def generate():
        for t, times in (workload(cfg) if inputs is None else inputs):
            yield env.timeout(t - env.now)
            env.process(handle(t, times))

    def monitor():
        yield env.timeout(cfg.warmup)
        while env.now <= cfg.horizon:
            trace.append(dict(time=env.now, queue=len(nodes[1].queue),
                              rejected=sum(r['outcome'] not in ('', 'success') for r in cohort)))
            yield env.timeout(1)

    env.process(generate())
    if trace is not None:
        env.process(monitor())
    env.run(until=cfg.horizon)
    stats = asdict(cfg)
    for i, r in enumerate(nodes + [gate]):
        r.record()
        duration = cfg.horizon - cfg.warmup
        stats[f'util{i}'] = 100 * r.busy_area / (r.capacity * duration)
        stats[f'q{i}'] = r.queue_area / duration
        assert 0 <= stats[f'util{i}'] <= 100.000001 and stats[f'q{i}'] >= 0
    stats.update(maxq=nodes[1].maximum, n=len(cohort),
                 done=sum(r['outcome'] == 'success' for r in cohort),
                 pending=sum(r['response'] is None for r in cohort),
                 accepted=sum(r['response'] is not None and not r['outcome'] for r in cohort),
                 lost=sum(r['outcome'] not in ('', 'success') for r in cohort))
    assert sum(stats[k] for k in ('done','pending','accepted','lost')) == len(cohort)
    env.run()
    if orders is not None:
        orders.extend(cohort)
    ok = [r for r in cohort if r['outcome'] == 'success']
    assert all(r['outcome'] and r['completion'] >= r['response'] >= r['arrival'] for r in cohort)
    if broker:
        assert stats['maxq'] <= cfg.capacity
    full = [r['completion'] - r['arrival'] for r in ok]
    stats.update(success=len(ok), loss=100*(len(cohort)-len(ok))/len(cohort),
                 retries=100*sum(r['retries'] for r in cohort)/len(cohort),
                 response_p95=percentile([r['response']-r['arrival'] for r in ok]),
                 completion_p95=percentile(full), mean=sum(full)/len(full) if full else float('nan'))
    return stats


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--architecture', choices=['sync','broker'], default='sync')
    parser.add_argument('--scenario', choices=list('ABC'), default='A')
    parser.add_argument('--seed', type=int, default=1)
    print(run(Config(**vars(parser.parse_args()))))

