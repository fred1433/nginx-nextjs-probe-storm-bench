#!/usr/bin/env python3
"""Reads the raw results of every run (results/raw/<run>/) and writes results/summary.json and results/summary.md.
Every number the demo page shows comes from summary.json, and every number in summary.json is counted here
from the raw files, so anyone can recount them.

usage: python3 tools/summarize.py [results_dir]
"""
import collections, gzip, json, os, statistics, sys

FAMILIES = ['unknown-host', 'known-probe', 'random-route', 'random-word', 'random-file']
RANDOM = ['random-route', 'random-word', 'random-file']
LEGIT = ['navigation', 'form', 'missing-page', 'well-known', 'broken-images', 'shared-address', 'verified-crawler']
VARIANTS = ['baseline', 'shield', 'shield-njs', 'observe']


def rows(path):
    if not os.path.exists(path):
        return []
    with gzip.open(path, 'rt') as f:
        return [json.loads(l) for l in f if l.strip()]


def summarize_run(d):
    meta = json.load(open(os.path.join(d, 'meta.json')))
    sent = rows(os.path.join(d, 'sent.jsonl.gz'))
    hits = rows(os.path.join(d, 'next-hits.jsonl.gz'))
    access = rows(os.path.join(d, 'access.jsonl.gz'))
    journeys = rows(os.path.join(d, 'journeys.jsonl.gz'))
    reached = {h['id'] for h in hits}
    t0 = meta['started']

    storm = [s for s in sent if s['kind'] == 'storm']
    fam = {}
    for f in FAMILIES:
        ss = [s for s in storm if s['family'] == f]
        st = collections.Counter(s['status'] for s in ss)
        fam[f] = {'sent': len(ss), 'reached_next': sum(s['id'] in reached for s in ss),
                  'answers': {('closed' if k == 0 else str(k)): v for k, v in sorted(st.items())}}
    total = {'sent': len(storm), 'reached_next': sum(s['id'] in reached for s in storm)}
    known = {'sent': sum(fam[f]['sent'] for f in ('unknown-host', 'known-probe')),
             'reached_next': sum(fam[f]['reached_next'] for f in ('unknown-host', 'known-probe'))}
    rand = {'sent': sum(fam[f]['sent'] for f in RANDOM), 'reached_next': sum(fam[f]['reached_next'] for f in RANDOM)}

    # per second: storm requests sent, and storm requests Next.js received
    dur = int(meta['duration'])
    sent_ps, next_ps = [0] * dur, [0] * dur
    storm_ids = {s['id'] for s in storm}
    for s in storm:
        k = int(s['t0'] - t0)
        if 0 <= k < dur:
            sent_ps[k] += 1
    for h in hits:
        if h['id'] in storm_ids:
            k = int(h['t'] - t0)
            if 0 <= k < dur:
                next_ps[k] += 1

    # every storm request in the order it was sent: r = reached Next.js, c = closed by Nginx for what it asked
    # (unknown host or probe signature), m = refused because its address was remembered (njs)
    def fate(s):
        if s['id'] in reached:
            return 'r'
        return 'm' if (by_id_all.get(s['id']) or {}).get('refused') == '1' else 'c'
    by_id_all = {a['id']: a for a in access}
    sequence = ''.join(fate(s) for s in sorted(storm, key=lambda s: s['t0']))

    # legitimate journeys
    legit = {}
    for j in LEGIT:
        js = [x for x in journeys if x['journey'] == j]
        legit[j] = {'run': len(js), 'ok': sum(x['ok'] for x in js),
                    'by_host': {h: {'run': sum(x['host'] == h for x in js), 'ok': sum(x['ok'] and x['host'] == h for x in js)}
                                for h in ('client-a.test', 'client-b.test')}}
    legit_total = {'run': sum(v['run'] for v in legit.values()), 'ok': sum(v['ok'] for v in legit.values())}
    failed_steps = collections.Counter(
        f"{s['journey'].split('@')[0]} {s['path'] if not s['path'].startswith('/_next/') else '/_next/static/...'} -> {s['status']} (expected {s['expect']})"
        for s in sent if s['kind'] == 'legit' and not s.get('ok') and not s['journey'].startswith('fake-crawler'))

    # the fake crawler (Googlebot user agent, address outside the crawler ranges)
    fk = sorted((s for s in sent if s['kind'] == 'legit' and s['journey'].startswith('fake-crawler')), key=lambda s: s['t0'])
    first_refused = next((i for i, s in enumerate(fk) if s['status'] == 0), None)
    fake = {'requests': len(fk), 'refused_after_requests': first_refused,
            'refused_after_seconds': round(fk[first_refused]['t0'] - fk[0]['t0'], 1) if first_refused is not None else None}

    # forged X-Forwarded-For: the address Nginx logged must be the real source, and no crawler exemption
    by_id = {a['id']: a for a in access}
    forged = [s for s in storm if s.get('forged_xff')]
    logged = [by_id[s['id']] for s in forged if s['id'] in by_id]
    xff = {'sent': len(forged), 'logged': len(logged),
           'kept_real_address': sum(a['ip'] == s['src'] for s, a in ((s, by_id[s['id']]) for s in forged if s['id'] in by_id)),
           'given_crawler_exemption': sum(a['crawler'] == '1' for a in logged)}

    # time from an address's first storm request to the first request refused because the address is banned
    ban = None
    if meta['variant'] in ('shield-njs', 'observe'):
        first = {}
        for s in sorted(storm, key=lambda s: s['t0']):
            first.setdefault(s['src'], s['t0'])
        refused = {}
        for a in sorted(access, key=lambda a: a['t']):
            if a['ip'] in first and ((a['refused'] == '1') or (meta['variant'] == 'observe' and a['state'] == 'banned')):
                refused.setdefault(a['ip'], a['t'])
        delays = sorted(refused[ip] - first[ip] for ip in refused)
        ban = {'addresses': len(first), 'banned': len(refused),
               'median_seconds': round(statistics.median(delays), 1) if delays else None,
               'p90_seconds': round(delays[int(0.9 * (len(delays) - 1))], 1) if delays else None}
        if meta['variant'] == 'observe':
            ban['note'] = 'observe mode refuses nothing: "banned" here means "would have been refused"'
            ban['would_refuse_signatures'] = sum(1 for a in access if a['sig'] and a['id'] in storm_ids)

    return {'run': meta['run'], 'variant': meta['variant'], 'spread': meta['spread'], 'rate': meta['rate'],
            'duration': meta['duration'], 'storm': total, 'known_families': known, 'random_families': rand,
            'families': fam, 'sequence': sequence, 'per_second': {'storm_sent': sent_ps, 'storm_reached_next': next_ps},
            'legit': legit, 'legit_total': legit_total, 'legit_failed_steps': dict(failed_steps.most_common()),
            'fake_crawler': fake, 'forged_xff': xff, 'ban': ban,
            'legit_requests': {'sent': sum(s['kind'] == 'legit' and not s['journey'].startswith('fake-crawler') for s in sent),
                               'refused_or_limited': sum(s['kind'] == 'legit' and not s['journey'].startswith('fake-crawler')
                                                         and s['status'] in (0, 429, 403, 444) for s in sent)}}


def main():
    res = sys.argv[1] if len(sys.argv) > 1 else 'results'
    raw = os.path.join(res, 'raw')
    runs = []
    for name in sorted(os.listdir(raw)):
        if os.path.exists(os.path.join(raw, name, 'meta.json')):
            runs.append(summarize_run(os.path.join(raw, name)))
    runs.sort(key=lambda r: (VARIANTS.index(r['variant']) if r['variant'] in VARIANTS else 9, r['spread']))
    extra = {}
    vp = os.path.join(res, 'versions.json')
    if os.path.exists(vp):
        extra['versions'] = json.load(open(vp))
    vc = os.path.join(res, 'verifier-tests.json')
    if os.path.exists(vc):
        extra['verifier_tests'] = json.load(open(vc))
    json.dump({'runs': runs, **extra}, open(os.path.join(res, 'summary.json'), 'w'), indent=1)

    L = ['# Results', '', 'Counted by tools/summarize.py from results/raw/. Local Nginx + Next.js lab. Synthetic traffic.', '',
         '## Storm requests that reached Next.js', '',
         '| configuration | addresses | seconds | storm sent | reached Next.js | unknown host | known probes | random paths | legit journeys ok |',
         '|---|---|---|---|---|---|---|---|---|']
    for r in runs:
        f = r['families']
        rp = sum(f[x]['reached_next'] for x in RANDOM)
        rs = sum(f[x]['sent'] for x in RANDOM)
        L.append(f"| {r['variant']} | {r['spread']} | {int(r['duration'])} | {r['storm']['sent']} | {r['storm']['reached_next']} | "
                 f"{f['unknown-host']['reached_next']}/{f['unknown-host']['sent']} | {f['known-probe']['reached_next']}/{f['known-probe']['sent']} | "
                 f"{rp}/{rs} | {r['legit_total']['ok']}/{r['legit_total']['run']} |")
    L += ['', '## Random paths, by kind (reached Next.js / sent)', '',
          '| configuration | addresses | seconds | shaped like app routes | extensionless words | files (.xml .json .txt ...) |', '|---|---|---|---|---|---|']
    for r in runs:
        f = r['families']
        L.append(f"| {r['variant']} | {r['spread']} | {int(r['duration'])} | " + ' | '.join(f"{f[x]['reached_next']}/{f[x]['sent']}" for x in RANDOM) + ' |')
    L += ['', '## Legitimate journeys (ok / run), during the storm', '',
          '| configuration | addresses | seconds | ' + ' | '.join(LEGIT) + ' |', '|---|---|---|' + '---|' * len(LEGIT)]
    for r in runs:
        L.append(f"| {r['variant']} | {r['spread']} | {int(r['duration'])} | " + ' | '.join(f"{r['legit'][j]['ok']}/{r['legit'][j]['run']}" for j in LEGIT) + ' |')
    L += ['', '## Address memory (njs): time to refusal, fake crawler, forged X-Forwarded-For', '',
          '| configuration | addresses | seconds | banned / storm addresses | median s to refusal | p90 s | fake crawler refused after | forged XFF kept real address | forged XFF given crawler exemption |',
          '|---|---|---|---|---|---|---|---|---|']
    for r in runs:
        b, fk, x = r['ban'] or {}, r['fake_crawler'], r['forged_xff']
        fkt = f"{fk['refused_after_requests']} requests ({fk['refused_after_seconds']} s)" if fk['refused_after_requests'] is not None else 'never refused'
        L.append(f"| {r['variant']} | {r['spread']} | {int(r['duration'])} | {b.get('banned', '-')}/{b.get('addresses', '-')} | {b.get('median_seconds', '-')} | {b.get('p90_seconds', '-')} | "
                 f"{fkt} | {x['kept_real_address']}/{x['logged']} | {x['given_crawler_exemption']} |")
    bad = [(r['run'], r['legit_failed_steps']) for r in runs if r['legit_failed_steps']]
    L += ['', '## Failed legitimate steps', '']
    L += [f"- {run}: " + '; '.join(f'{k} x{v}' for k, v in steps.items()) for run, steps in bad] or ['- none']
    open(os.path.join(res, 'summary.md'), 'w').write('\n'.join(L) + '\n')

    # the README carries the first and third tables, between markers, so its numbers come from the same count
    readme = os.path.join(res, '..', 'README.md')
    if os.path.exists(readme):
        txt = open(readme).read()
        a, b = '<!-- results -->', '<!-- /results -->'
        if a in txt and b in txt:
            first = L[L.index('## Storm requests that reached Next.js'):L.index('## Random paths, by kind (reached Next.js / sent)')]
            legit = L[L.index('## Legitimate journeys (ok / run), during the storm'):L.index('## Address memory (njs): time to refusal, fake crawler, forged X-Forwarded-For')]
            block = '\n'.join(['', '#' + first[0]] + first[1:] + ['#' + legit[0]] + legit[1:])
            txt = txt[:txt.index(a) + len(a)] + block + txt[txt.index(b):]
            open(readme, 'w').write(txt)
    print(f'{len(runs)} runs summarized -> {res}/summary.json, {res}/summary.md')


if __name__ == '__main__':
    main()
