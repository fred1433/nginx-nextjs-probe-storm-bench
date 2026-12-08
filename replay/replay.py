#!/usr/bin/env python3
"""Replays a probe storm of fake browsers, and legitimate traffic at the same time, against the bench edge.

Runs inside the bench network only (it adds its source addresses to its own interface). Writes the raw
results of one run under /results/raw/<run>/:
  sent.jsonl.gz       every request the replay sent, with what came back
  next-hits.jsonl.gz  every request Next.js received during the run (from the app's own log)
  access.jsonl.gz     every line Nginx logged during the run
  meta.json           the parameters of the run

usage: replay.py --run <id> --variant <name> --spread <addresses> [--rate 20] [--duration 90] [--seed 7]
       replay.py --run <id> --variant <name> --scenario shared-errors [--duration 60]
         no storm: one address shared by a device that makes errors and probes on client A, and by
         visitors who browse and send the form on client B (and one on client A)
"""
import argparse, asyncio, gzip, json, os, random, re, string, subprocess, time, zlib

EDGE = ('10.77.0.10', 80)

# Header sets copied from real browsers. The storm and the real visitors use the same sets,
# so no rule can tell them apart by their headers.
BROWSERS = [
    {   # Chrome on macOS
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate',
        'sec-ch-ua': '"Google Chrome";v="143", "Chromium";v="143", "Not A(Brand";v="24"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"macOS"',
        'Upgrade-Insecure-Requests': '1',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-User': '?1',
        'Sec-Fetch-Dest': 'document',
    },
    {   # Firefox on Windows
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:146.0) Gecko/20100101 Firefox/146.0',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.5',
        'Accept-Encoding': 'gzip, deflate',
        'Upgrade-Insecure-Requests': '1',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-User': '?1',
    },
    {   # Safari on iPhone
        'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Mobile/15E148 Safari/604.1',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate',
        'Sec-Fetch-Site': 'none',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Dest': 'document',
    },
]
GOOGLEBOT_UA = ('Mozilla/5.0 (Linux; Android 6.0.1; Nexus 5X Build/MMB29P) AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/143.0.0.0 Mobile Safari/537.36 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)')

# Same content as app/data/tenants.json (the replay checks that pages carry the right tenant).
TENANTS = {
    'client-a.test': {'name': 'Alder &amp; Pine Outfitters', 'logo': '/brand/alder-pine.svg',
                      'videos': ['waxing-a-canvas-jacket', 'choosing-a-day-pack', 'lacing-boots-for-descent'],
                      'articles': ['spring-trail-checklist', 'repairing-a-zip'], 'nf': 'This page is not on Alder'},
    'client-b.test': {'name': 'Kestrel Rowing Club', 'logo': '/brand/kestrel.svg',
                      'videos': ['catch-timing-drill', 'rigging-a-single'],
                      'articles': ['winter-ergs', 'regatta-day'], 'nf': 'This page is not on Kestrel'},
}
ACME_TOKEN = 'bench-token.9f2c7a'

VISITORS = [f'10.77.50.{i}' for i in range(1, 13)]   # twelve visitors, a few seconds between pages
NAT = '10.77.60.1'            # one address shared by several viewers
SHARED_ERR = '10.77.61.1'     # shared-errors scenario: one address, a device making errors and probes, and visitors
CRAWLER = '10.77.66.7'        # inside the bench's verified-crawler range (nginx/common/crawlers.bench.conf)
FAKE_CRAWLER = '10.77.70.9'   # Googlebot user agent, address outside any crawler range


def attack_ips(n):
    return [f'10.77.{100 + i // 250}.{1 + i % 250}' for i in range(n)]


# Storm families and their share of the storm.
FAMILIES = [
    ('unknown-host', 0.15),     # any path, Host that is not a client domain (bare address, invented name)
    ('known-probe', 0.35),      # paths from probes.txt: dotfiles, scripts of other stacks, dumps, admin paths
    ('random-route', 0.17),     # generated at launch, shaped like the app's dynamic routes (/watch/<slug>...)
    ('random-word', 0.17),      # generated at launch, extensionless paths
    ('random-file', 0.16),      # generated at launch, files with ordinary extensions (.xml, .json, .txt...)
]
WORDS = ('summer harbor index latest promo archive guide media feed export news preview share embed static '
         'catalog legacy beta mobile partner gallery release launch sample report season studio').split()


def token(rnd, n=5):
    return ''.join(rnd.choice(string.ascii_lowercase + string.digits) for _ in range(n))


def storm_path(rnd, family, probes):
    w = lambda: rnd.choice(WORDS)
    if family == 'known-probe':
        return rnd.choice(probes)
    if family == 'random-route':
        return rnd.choice([f'/watch/{w()}-{w()}-{token(rnd)}', f'/articles/{w()}-{token(rnd)}', f'/blog/{w()}-{w()}-{token(rnd)}'])
    if family == 'random-word':
        return rnd.choice([f'/{w()}-{token(rnd)}', f'/{w()}/{w()}-{token(rnd)}', f'/{token(rnd, 8)}'])
    if family == 'random-file':
        return f'/{w()}-{token(rnd)}.' + rnd.choice(['xml', 'json', 'txt', 'html', 'atom', 'js', 'map'])
    return rnd.choice(['/', f'/{w()}-{token(rnd)}', rnd.choice(probes)])  # unknown-host


# ---------------------------------------------------------------- minimal HTTP/1.1 client, bound to a source address

def _dechunk(b):
    out, i = bytearray(), 0
    while i < len(b):
        j = b.find(b'\r\n', i)
        if j < 0:
            break
        size = int(b[i:j].split(b';')[0] or b'0', 16)
        if size == 0:
            break
        out += b[j + 2:j + 2 + size]
        i = j + 2 + size + 2
    return bytes(out)


async def http(src, method, host, path, headers, body=None, timeout=20):
    t0 = time.time()
    rec = {'src': src, 'method': method, 'host': host, 'path': path, 't0': round(t0, 4)}
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(*EDGE, local_addr=(src, 0)), timeout)
    except Exception as e:
        rec.update(status=-1, err='connect:' + type(e).__name__, t1=round(time.time(), 4))
        return rec, b''
    head = [f'{method} {path} HTTP/1.1', f'Host: {host}'] + [f'{k}: {v}' for k, v in headers.items()] + ['Connection: close']
    if body is not None:
        head += ['Content-Type: application/json', f'Content-Length: {len(body)}']
    data = b''
    try:
        writer.write(('\r\n'.join(head) + '\r\n\r\n').encode() + (body or b''))
        await writer.drain()
        data = await asyncio.wait_for(reader.read(-1), timeout)
    except (ConnectionResetError, BrokenPipeError):
        data = b''
    except asyncio.TimeoutError:
        rec.update(status=-2, err='timeout', t1=round(time.time(), 4))
        writer.close()
        return rec, b''
    finally:
        try:
            writer.close()
        except Exception:
            pass
    rec['t1'] = round(time.time(), 4)
    if not data:
        rec['status'] = 0          # connection closed without an answer (Nginx 444)
        return rec, b''
    hd, _, payload = data.partition(b'\r\n\r\n')
    lines = hd.decode('latin-1').split('\r\n')
    rec['status'] = int(lines[0].split()[1])
    hdrs = {k.lower(): v.strip() for k, _, v in (l.partition(':') for l in lines[1:])}
    if hdrs.get('transfer-encoding', '').lower() == 'chunked':
        payload = _dechunk(payload)
    if hdrs.get('content-encoding') == 'gzip':
        payload = zlib.decompress(payload, 16 + zlib.MAX_WBITS)
    elif hdrs.get('content-encoding') == 'deflate':
        payload = zlib.decompress(payload)
    return rec, payload


# ---------------------------------------------------------------- the run

class Run:
    def __init__(self, a):
        self.a = a
        self.rnd = random.Random(a.seed)
        self.sent = []
        self.seq = 0
        self.stop_at = None

    def bid(self, kind):
        self.seq += 1
        return f'{self.a.run}:{kind}:{self.seq}'

    async def send(self, src, method, host, path, headers, kind, family=None, journey=None, body=None, extra=None):
        h = dict(headers)
        bid = self.bid(kind)
        h['X-Bench-Id'] = bid
        if extra:
            h.update(extra)
        rec, payload = await http(src, method, host, path, h, body)
        rec.update(id=bid, kind=kind)
        if family:
            rec['family'] = family
        if journey:
            rec['journey'] = journey
        if extra and 'X-Forwarded-For' in extra:
            rec['forged_xff'] = extra['X-Forwarded-For']
        self.sent.append(rec)
        return rec, payload

    # ---- storm
    async def storm(self, probes):
        a, rnd = self.a, self.rnd
        ips = attack_ips(a.spread)
        rnd.shuffle(ips)
        n = int(a.rate * a.duration)
        fams = [f for f, _ in FAMILIES]
        weights = [w for _, w in FAMILIES]
        plan = []
        for i in range(n):
            fam = rnd.choices(fams, weights)[0]
            host = 'client-a.test'
            if fam == 'unknown-host':
                host = rnd.choice(['10.77.0.10', 'www.unknown-site.invalid', f'{rnd.choice(WORDS)}-{token(rnd)}.invalid'])
            extra = None
            if rnd.random() < 0.05:   # forged client address, pointing at the bench crawler range
                extra = {'X-Forwarded-For': CRAWLER}
            plan.append((i / a.rate + rnd.uniform(0, 1 / a.rate), ips[i % len(ips)], fam, host,
                         storm_path(rnd, fam, probes), rnd.choice(BROWSERS), extra))
        t0 = time.time()
        tasks = []
        for at, src, fam, host, path, hdr, extra in plan:
            delay = t0 + at - time.time()
            if delay > 0:
                await asyncio.sleep(delay)
            tasks.append(asyncio.create_task(self.send(src, 'GET', host, path, hdr, 'storm', family=fam, extra=extra)))
        await asyncio.gather(*tasks)

    # ---- legitimate journeys
    async def step(self, src, host, path, hdr, journey, expect, method='GET', body=None, extra=None, contains=None):
        rec, payload = await self.send(src, method, host, path, hdr, 'legit', journey=journey, body=body, extra=extra)
        ok = rec['status'] == expect and (contains is None or contains.encode() in payload)
        rec['expect'] = expect
        rec['ok'] = ok
        return ok, payload

    async def journey(self, kind, src, host, hdr, rnd):
        t = TENANTS[host]
        jid = f'{kind}@{host}#{self.bid("j")}'
        steps = []
        if kind == 'navigation':
            ok, page = await self.step(src, host, '/', hdr, jid, 200, contains=t['name'])
            steps.append(ok)
            m = re.search(rb'src="(/_next/static/[^"]+\.js)"', page)
            steps.append(bool(m) and (await self.step(src, host, m.group(1).decode(), {**hdr, 'Sec-Fetch-Dest': 'script'}, jid, 200))[0])
            steps.append((await self.step(src, host, t['logo'], {**hdr, 'Sec-Fetch-Dest': 'image'}, jid, 200))[0])
            steps.append((await self.step(src, host, '/watch/' + rnd.choice(t['videos']), hdr, jid, 200))[0])
            steps.append((await self.step(src, host, '/media/intro.mp4', {**hdr, 'Sec-Fetch-Dest': 'video'}, jid, 206,
                                          extra={'Range': 'bytes=0-65535'}))[0])
            steps.append((await self.step(src, host, '/blog/' + rnd.choice(t['articles']), hdr, jid, 200))[0])
        elif kind == 'form':
            steps.append((await self.step(src, host, '/', hdr, jid, 200))[0])
            body = json.dumps({'name': 'Dana Visitor', 'email': 'dana@example.com', 'message': 'Do you ship to Canada?'}).encode()
            steps.append((await self.step(src, host, '/api/contact', {**hdr, 'Sec-Fetch-Mode': 'cors', 'Sec-Fetch-Dest': 'empty'},
                                          jid, 200, method='POST', body=body, contains='"ok":true'))[0])
        elif kind == 'missing-page':
            steps.append((await self.step(src, host, f'/watch/retired-{rnd.randint(1, 40)}', hdr, jid, 404,
                                          contains=t['nf']))[0])   # Next.js's own not-found page, for this tenant
            steps.append((await self.step(src, host, '/', hdr, jid, 200))[0])
        elif kind == 'well-known':
            steps.append((await self.step(src, host, '/.well-known/acme-challenge/bench-token', {'User-Agent': 'acme-client'}, jid, 200,
                                          contains=ACME_TOKEN))[0])
            steps.append((await self.step(src, host, '/.well-known/assetlinks.json', hdr, jid, 200))[0])
        elif kind == 'broken-images':
            steps.append((await self.step(src, host, '/watch/' + rnd.choice(t['videos']), hdr, jid, 200))[0])
            for k in range(1, 5):
                steps.append((await self.step(src, host, f'/brand/old-banner-{k}.png', {**hdr, 'Sec-Fetch-Dest': 'image'}, jid, 404))[0])
            steps.append((await self.step(src, host, '/', hdr, jid, 200))[0])
        return {'journey': kind, 'host': host, 'src': src, 'ok': all(steps), 'steps': len(steps)}

    async def visitor(self, src, offset):
        rnd = random.Random(f'{self.a.seed}-{src}')
        kinds = ['navigation', 'form', 'missing-page', 'well-known', 'broken-images']
        out, i = [], offset
        while time.time() < self.stop_at:
            hdr = BROWSERS[i % len(BROWSERS)]
            host = ['client-b.test', 'client-a.test'][i % 2]
            out.append(await self.journey(kinds[i % len(kinds)], src, host, hdr, rnd))
            i += 1
            await asyncio.sleep(rnd.uniform(3.0, 6.0))
        return out

    async def nat_viewer(self, k):
        rnd = random.Random(f'{self.a.seed}-nat-{k}')
        out, i = [], k
        while time.time() < self.stop_at:
            host = ['client-b.test', 'client-a.test'][i % 2]
            out.append(await self.journey('navigation', NAT, host, BROWSERS[k % len(BROWSERS)], rnd))
            out[-1]['journey'] = 'shared-address'
            i += 1
            await asyncio.sleep(rnd.uniform(1.5, 3.0))
        return out

    # ---- shared-errors scenario: everything below comes from the same address, SHARED_ERR
    async def noisy_device(self):
        """On client A: a tab left open after a deploy asking for old script chunks, broken images, pages that no
        longer exist; and, 25 seconds in, two probe requests (a compromised device or a scanner on the same network)."""
        rnd = random.Random(f'{self.a.seed}-noisy')
        host, hdr = 'client-a.test', BROWSERS[0]
        t0, k, probes = time.time(), 0, ['/.git/config', '/wp-login.php']
        while time.time() < self.stop_at:
            if probes and time.time() - t0 >= 25 + 3 * (2 - len(probes)):
                await self.send(SHARED_ERR, 'GET', host, probes.pop(0), hdr, 'noise', family='probe')
            await self.send(SHARED_ERR, 'GET', host, f'/_next/static/chunks/app-{token(rnd, 8)}.js',
                            {**hdr, 'Sec-Fetch-Dest': 'script', 'Sec-Fetch-Mode': 'no-cors'}, 'noise', family='stale-chunk')
            await asyncio.sleep(0.5)
            await self.send(SHARED_ERR, 'GET', host, f'/brand/old-banner-{k % 4 + 1}.png', {**hdr, 'Sec-Fetch-Dest': 'image'},
                            'noise', family='broken-image')
            await asyncio.sleep(0.5)
            await self.send(SHARED_ERR, 'GET', host, f'/watch/retired-{k}', hdr, 'noise', family='missing-page')
            await asyncio.sleep(0.5)
            k += 1

    async def shared_visitor(self, k, host):
        rnd = random.Random(f'{self.a.seed}-shared-{k}')
        out, i = [], k
        while time.time() < self.stop_at:
            t = time.time()
            out.append(await self.journey(['navigation', 'form'][i % 2], SHARED_ERR, host, BROWSERS[k % len(BROWSERS)], rnd))
            out[-1].update(journey='shared-errors', kind=['navigation', 'form'][i % 2], t0=round(t, 3))
            i += 1
            await asyncio.sleep(rnd.uniform(1.5, 3.0))
        return out

    async def crawler(self, src, label):
        out = []
        hdr = {'User-Agent': GOOGLEBOT_UA, 'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
               'Accept-Encoding': 'gzip, deflate'}
        n = 0
        while time.time() < self.stop_at:
            for host, t in TENANTS.items():
                jid = f'{label}@{host}#{self.bid("j")}'
                steps = [(await self.step(src, host, '/robots.txt', hdr, jid, 200))[0]]
                ok, sm = await self.step(src, host, '/sitemap.xml', hdr, jid, 200)
                steps.append(ok)
                urls = [re.sub(r'^https://[^/]+', '', u) for u in re.findall(r'<loc>([^<]+)</loc>', sm.decode('utf-8', 'replace'))]
                for u in urls:
                    steps.append((await self.step(src, host, u, hdr, jid, 200))[0])
                    await asyncio.sleep(0.25)
                for k in range(15):   # stale links: pages that existed once, Google keeps asking for them
                    steps.append((await self.step(src, host, f'/watch/removed-{n}-{k}', hdr, jid, 404))[0])
                    await asyncio.sleep(0.25)
                for u in urls[:3]:
                    steps.append((await self.step(src, host, u, hdr, jid, 200))[0])
                out.append({'journey': label, 'host': host, 'src': src, 'ok': all(steps) and len(urls) > 0, 'steps': len(steps)})
                n += 1
        return out

    async def main(self):
        probes = [l.strip() for l in open(os.path.join(os.path.dirname(__file__), 'probes.txt')) if l.startswith('/')]
        self.stop_at = time.time() + self.a.duration
        t_start = time.time()
        if self.a.scenario == 'shared-errors':
            res = await asyncio.gather(self.noisy_device(), self.shared_visitor(0, 'client-b.test'),
                                       self.shared_visitor(1, 'client-b.test'), self.shared_visitor(2, 'client-a.test'))
            return t_start, time.time(), [j for r in res[1:] for j in r]
        legit = [self.visitor(ip, i) for i, ip in enumerate(VISITORS)] + [self.nat_viewer(k) for k in range(3)] + \
                [self.crawler(CRAWLER, 'verified-crawler'), self.crawler(FAKE_CRAWLER, 'fake-crawler')]
        results = await asyncio.gather(self.storm(probes), *legit)
        t_end = time.time()
        journeys = [j for r in results[1:] for j in r]
        return t_start, t_end, journeys


def add_addresses(ips):
    cmds = ''.join(f'addr add {ip}/16 dev eth0\n' for ip in ips)
    subprocess.run(['ip', '-force', '-batch', '-'], input=cmds.encode(), capture_output=True)


def collect(path, run, since):
    out = []
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if (d.get('id') or '').startswith(run + ':'):
                out.append(d)
    return out


def write_gz(path, rows):
    with gzip.open(path, 'wt') as f:
        for r in rows:
            f.write(json.dumps(r, separators=(',', ':')) + '\n')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--run', required=True)
    p.add_argument('--variant', required=True)
    p.add_argument('--scenario', choices=['storm', 'shared-errors'], default='storm')
    p.add_argument('--spread', type=int, default=0, help='number of storm source addresses (storm scenario)')
    p.add_argument('--rate', type=float, default=20.0, help='storm requests per second')
    p.add_argument('--duration', type=float, default=90.0, help='seconds')
    p.add_argument('--seed', type=int, default=7)
    a = p.parse_args()
    if a.scenario == 'storm' and not 1 <= a.spread <= 1000:
        p.error('--spread must be between 1 and 1000')
    add_addresses(attack_ips(a.spread) + VISITORS + [NAT, SHARED_ERR, CRAWLER, FAKE_CRAWLER])
    run = Run(a)
    t_start, t_end, journeys = asyncio.run(run.main())
    time.sleep(2)   # let both logs flush
    out = f'/results/raw/{a.run}'
    os.makedirs(out, exist_ok=True)
    write_gz(f'{out}/sent.jsonl.gz', run.sent)
    write_gz(f'{out}/journeys.jsonl.gz', journeys)
    write_gz(f'{out}/next-hits.jsonl.gz', collect('/runtime/next-hits.jsonl', a.run, t_start))
    write_gz(f'{out}/access.jsonl.gz', collect('/runtime/access.jsonl', a.run, t_start))
    meta = {'run': a.run, 'scenario': a.scenario, 'variant': a.variant, 'spread': a.spread, 'rate': a.rate, 'duration': a.duration, 'seed': a.seed,
            'started': t_start, 'ended': t_end, 'families': dict(FAMILIES),
            'legit_sources': {'visitors': VISITORS, 'shared_address': NAT, 'shared_errors_address': SHARED_ERR,
                              'verified_crawler': CRAWLER, 'fake_crawler': FAKE_CRAWLER}}
    with open(f'{out}/meta.json', 'w') as f:
        json.dump(meta, f, indent=1)
    storm = [r for r in run.sent if r['kind'] == 'storm']
    print(f'{a.run}: {len(storm)} storm requests, {len(journeys)} journeys ({sum(j["ok"] for j in journeys)} ok), raw files in {out}')


if __name__ == '__main__':
    main()
