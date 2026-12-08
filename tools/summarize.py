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
    by_id_acc = {a['id']: a for a in access}
    first_scored = next((i for i, s in enumerate(fk) if (by_id_acc.get(s['id']) or {}).get('state', '').startswith('banned')), None)
    fake = {'requests': len(fk), 'refused_after_requests': first_refused,
            'refused_after_seconds': round(fk[first_refused]['t0'] - fk[0]['t0'], 1) if first_refused is not None else None,
            'marked_after_requests': first_scored,
            'marked_reason': (by_id_acc[fk[first_scored]['id']]['state'][len('banned-'):] if first_scored is not None else None)}

    # forged X-Forwarded-For: the address Nginx logged must be the real source, and no crawler exemption
    by_id = {a['id']: a for a in access}
    forged = [s for s in storm if s.get('forged_xff')]
    logged = [by_id[s['id']] for s in forged if s['id'] in by_id]
    hit_by_id = {h['id']: h for h in hits}
    forged_hits = [(s, hit_by_id[s['id']]) for s in forged if s['id'] in hit_by_id]
    xff = {'sent': len(forged), 'logged': len(logged),
           'kept_real_address': sum(a['ip'] == s['src'] for s, a in ((s, by_id[s['id']]) for s in forged if s['id'] in by_id)),
           'given_crawler_exemption': sum(a['crawler'] == '1' for a in logged),
           'reached_next': len(forged_hits),
           'next_received_real_address': sum((h.get('xff') or '').split(',')[0].strip() == s['src'] for s, h in forged_hits)}

    # time from an address's first storm request to the first request refused because the address is banned
    # shield-njs refuses (refused = 1 in the log); shield and observe only mark (state = banned-<reason>)
    ban = None
    if meta['variant'] in ('shield', 'shield-njs', 'observe'):
        refusing = meta['variant'] == 'shield-njs'
        first = {}
        for s in sorted(storm, key=lambda s: s['t0']):
            first.setdefault(s['src'], s['t0'])
        refused, reason = {}, {}
        for a in sorted(access, key=lambda a: a['t']):
            if a['ip'] in first and a.get('host') == 'client-a.test' and a['state'].startswith('banned'):
                reason.setdefault(a['ip'], a['state'][len('banned-'):])
            if a['ip'] in first and ((refusing and a['refused'] == '1') or (not refusing and a['state'].startswith('banned'))):
                refused.setdefault(a['ip'], a['t'])
        delays = sorted(refused[ip] - first[ip] for ip in refused)
        ban = {'addresses': len(first), 'banned': len(refused), 'refusing': refusing,
               'by_reason': dict(collections.Counter(reason[ip] for ip in refused if ip in reason)),
               'median_seconds': round(statistics.median(delays), 1) if delays else None,
               'p90_seconds': round(delays[int(0.9 * (len(delays) - 1))], 1) if delays else None}
        if not refusing:
            ban['note'] = 'the address memory only observes here: "banned" means "would have been refused"'
        if meta['variant'] == 'observe':
            marked = [a for a in access if a['id'] in storm_ids]
            ban['marked_unknown_host'] = sum(1 for a in marked if a['host'] not in ('client-a.test', 'client-b.test'))
            ban['marked_probe_path_on_client_domain'] = sum(1 for a in marked if a['sig'] and a['host'] in ('client-a.test', 'client-b.test'))
            ban['marked_probe_path_any_host'] = sum(1 for a in marked if a['sig'])

    return {'run': meta['run'], 'variant': meta['variant'], 'spread': meta['spread'], 'rate': meta['rate'],
            'duration': meta['duration'], 'storm': total, 'known_families': known, 'random_families': rand,
            'families': fam, 'sequence': sequence, 'per_second': {'storm_sent': sent_ps, 'storm_reached_next': next_ps},
            'legit': legit, 'legit_total': legit_total, 'legit_failed_steps': dict(failed_steps.most_common()),
            'fake_crawler': fake, 'forged_xff': xff, 'ban': ban,
            'legit_requests': {'sent': sum(s['kind'] == 'legit' and not s['journey'].startswith('fake-crawler') for s in sent),
                               'refused_or_limited': sum(s['kind'] == 'legit' and not s['journey'].startswith('fake-crawler')
                                                         and s['status'] in (0, 429, 403, 444) for s in sent)}}


def summarize_shared(d):
    """The shared-errors scenario: one address, a device that makes errors and probes on client A, visitors on A and B."""
    meta = json.load(open(os.path.join(d, 'meta.json')))
    sent = rows(os.path.join(d, 'sent.jsonl.gz'))
    access = rows(os.path.join(d, 'access.jsonl.gz'))
    journeys = rows(os.path.join(d, 'journeys.jsonl.gz'))
    t0 = meta['started']
    noise = [s for s in sent if s['kind'] == 'noise']
    by_fam = {}
    for f in ('stale-chunk', 'broken-image', 'missing-page', 'probe'):
        ss = [s for s in noise if s['family'] == f]
        by_fam[f] = {'sent': len(ss), 'answers': {('closed' if k == 0 else str(k)): v
                                                  for k, v in sorted(collections.Counter(s['status'] for s in ss).items())}}
    hosts = {}
    for h in ('client-a.test', 'client-b.test'):
        js = sorted((j for j in journeys if j['host'] == h), key=lambda j: j['t0'])
        bad = [j for j in js if not j['ok']]
        steps = [s for s in sent if s['kind'] == 'legit' and s['host'] == h]
        hosts[h] = {'run': len(js), 'ok': sum(j['ok'] for j in js),
                    'first_failed_after_seconds': round(bad[0]['t0'] - t0, 1) if bad else None,
                    'requests': len(steps), 'requests_refused': sum(s['status'] == 0 for s in steps)}
    marks = sorted((a for a in access if a['state'].startswith('banned')), key=lambda a: a['t'])
    by_host_mark = {}
    for a in marks:
        by_host_mark.setdefault(a['host'], {'after_seconds': round(a['t'] - t0, 1), 'reason': a['state'][len('banned-'):]})
    probes = sorted((s for s in noise if s['family'] == 'probe'), key=lambda s: s['t0'])
    return {'run': meta['run'], 'scenario': 'shared-errors', 'variant': meta['variant'], 'duration': meta['duration'],
            'address': meta['legit_sources']['shared_errors_address'],
            'noise': {'sent': len(noise), 'not_found': sum(s['status'] == 404 for s in noise),
                      'page_not_found': by_fam['missing-page']['answers'].get('404', 0),
                      'probes_at_seconds': [round(s['t0'] - t0, 1) for s in probes], 'families': by_fam},
            'visitors': hosts, 'memory_marked': by_host_mark}


def main():
    res = sys.argv[1] if len(sys.argv) > 1 else 'results'
    raw = os.path.join(res, 'raw')
    runs, shared = [], []
    for name in sorted(os.listdir(raw)):
        mp = os.path.join(raw, name, 'meta.json')
        if not os.path.exists(mp):
            continue
        if json.load(open(mp)).get('scenario') == 'shared-errors':
            shared.append(summarize_shared(os.path.join(raw, name)))
        else:
            runs.append(summarize_run(os.path.join(raw, name)))
    shared.sort(key=lambda r: VARIANTS.index(r['variant']) if r['variant'] in VARIANTS else 9)
    runs.sort(key=lambda r: (VARIANTS.index(r['variant']) if r['variant'] in VARIANTS else 9, r['spread']))
    extra = {}
    vp = os.path.join(res, 'versions.json')
    if os.path.exists(vp):
        extra['versions'] = json.load(open(vp))
    vc = os.path.join(res, 'verifier-tests.json')
    if os.path.exists(vc):
        extra['verifier_tests'] = json.load(open(vc))
    json.dump({'runs': runs, 'shared_errors': shared, **extra}, open(os.path.join(res, 'summary.json'), 'w'), indent=1)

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
          'shield and observe only mark addresses (would be refused); shield-njs refuses them.', '',
          '| configuration | addresses | seconds | storm addresses marked or refused | median s | p90 s | fake crawler refused after | fake crawler marked after | forged XFF kept real address | forged XFF given crawler exemption | forged XFF that reached Next.js with the real address |',
          '|---|---|---|---|---|---|---|---|---|---|---|']
    for r in runs:
        b, fk, x = r['ban'] or {}, r['fake_crawler'], r['forged_xff']
        fkt = f"{fk['refused_after_requests']} requests ({fk['refused_after_seconds']} s)" if fk['refused_after_requests'] is not None else 'never refused'
        fkm = f"{fk['marked_after_requests']} requests ({fk['marked_reason']})" if fk['marked_after_requests'] is not None else 'never marked'
        L.append(f"| {r['variant']} | {r['spread']} | {int(r['duration'])} | {b.get('banned', '-')}/{b.get('addresses', '-')} | {b.get('median_seconds', '-')} | {b.get('p90_seconds', '-')} | "
                 f"{fkt} | {fkm} | {x['kept_real_address']}/{x['logged']} | {x['given_crawler_exemption']} | {x['next_received_real_address']}/{x['reached_next']} |")
    L += ['', '## Shared address with errors (no storm)', '',
          'One address: a device making errors and two probes on client-a.test, visitors browsing and sending the form on both clients.', '',
          '| configuration | seconds | device requests | not-found answers | of them page requests | probes at (s) | journeys ok on client-b.test | journeys ok on client-a.test | client-a.test visitor requests refused | memory marked the address on |',
          '|---|---|---|---|---|---|---|---|---|---|']
    for r in shared:
        v, nz = r['visitors'], r['noise']
        mk = '; '.join(f"{h} after {m['after_seconds']} s ({m['reason']})" for h, m in r['memory_marked'].items()) or 'nothing'
        L.append(f"| {r['variant']} | {int(r['duration'])} | {nz['sent']} | {nz['not_found']} | {nz['page_not_found']} | {', '.join(map(str, nz['probes_at_seconds']))} | "
                 f"{v['client-b.test']['ok']}/{v['client-b.test']['run']} | {v['client-a.test']['ok']}/{v['client-a.test']['run']} | "
                 f"{v['client-a.test']['requests_refused']}/{v['client-a.test']['requests']} | {mk} |")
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
            shared_t = L[L.index('## Shared address with errors (no storm)'):L.index('## Failed legitimate steps')]
            block = '\n'.join(['', '#' + first[0]] + first[1:] + ['#' + legit[0]] + legit[1:] + ['#' + shared_t[0]] + shared_t[1:] + [''])
            txt = txt[:txt.index(a) + len(a)] + block + txt[txt.index(b):]
            open(readme, 'w').write(txt)
    print(f'{len(runs)} runs summarized -> {res}/summary.json, {res}/summary.md')


if __name__ == '__main__':
    main()
