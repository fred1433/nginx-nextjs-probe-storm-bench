# Probe storm bench: keeping fake-browser probes away from Next.js, in Nginx

**Local Nginx + Next.js lab. Synthetic traffic.** Nothing in this repository was run against a real site.

A white-label Next.js app (two fake client domains, `client-a.test` and `client-b.test`) sits behind Nginx.
A replay client sends a storm of requests that copy real browser headers, from 10, 100 or 400 real source
addresses, while visitors, a shared address and a crawler use both sites. Each Nginx configuration gets the
same storm, and the bench counts what Next.js itself received.

Every number below is recounted from the raw logs in `results/raw/` by `tools/summarize.py`;
the full tables are in [`results/summary.md`](results/summary.md).

<!-- results -->
### Storm requests that reached Next.js

| configuration | addresses | seconds | storm sent | reached Next.js | unknown host | known probes | random paths | legit journeys ok |
|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | 1800 | 1800 | 275/275 | 605/605 | 920/920 | 369/369 |
| baseline | 100 | 90 | 1800 | 1800 | 277/277 | 603/603 | 920/920 | 369/369 |
| baseline | 400 | 90 | 1800 | 1800 | 272/272 | 605/605 | 923/923 | 366/366 |
| shield | 10 | 90 | 1800 | 920 | 0/275 | 0/605 | 920/920 | 367/367 |
| shield | 100 | 90 | 1800 | 920 | 0/277 | 0/603 | 920/920 | 366/366 |
| shield | 400 | 90 | 1800 | 923 | 0/272 | 0/605 | 923/923 | 358/358 |
| shield-njs | 10 | 90 | 1800 | 31 | 0/275 | 0/605 | 31/920 | 366/366 |
| shield-njs | 100 | 90 | 1800 | 293 | 0/277 | 0/603 | 293/920 | 365/365 |
| shield-njs | 400 | 90 | 1800 | 798 | 0/272 | 0/605 | 798/923 | 367/367 |
| shield-njs | 400 | 300 | 6000 | 1156 | 0/895 | 0/2033 | 1156/3072 | 1214/1214 |
| observe | 100 | 90 | 1800 | 1800 | 277/277 | 603/603 | 920/920 | 360/360 |

### Legitimate journeys (ok / run), during the storm

| configuration | addresses | seconds | navigation | form | missing-page | well-known | broken-images | shared-address | verified-crawler |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 114/114 | 16/16 |
| baseline | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 114/114 | 16/16 |
| baseline | 400 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 111/111 | 16/16 |
| shield | 10 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 112/112 | 16/16 |
| shield | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 111/111 | 16/16 |
| shield | 400 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 47/47 | 106/106 | 14/14 |
| shield-njs | 10 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 111/111 | 16/16 |
| shield-njs | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 110/110 | 16/16 |
| shield-njs | 400 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 112/112 | 16/16 |
| shield-njs | 400 | 300 | 158/158 | 157/157 | 157/157 | 159/159 | 156/156 | 375/375 | 52/52 |
| observe | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 47/47 | 108/108 | 14/14 |
<!-- /results -->

## The rule, in request order

1. **Hosts that are not client domains** are answered by a `default_server` with `444` (connection closed,
   no answer), except `/.well-known/acme-challenge/`, so a client domain being set up still gets its certificate.
   The list of client domains is a `map` generated from the platform's own list (`nginx/common/tenants.conf`).
2. **Probe signatures** are closed with `444` before `proxy_pass`: any path segment that starts with a dot
   (except `/.well-known/`), scripts of other stacks (`.php`, `.asp`, `.jsp`...), dumps, backups, keys and server
   configuration files, archives at the root, admin paths of other products. Families, not lists of paths:
   [`nginx/common/probe-signatures.conf`](nginx/common/probe-signatures.conf).
3. **Address memory** (njs, shipped with the official nginx packages): a per-address score in shared memory.
   An address is refused for 10 minutes once it has hit 2 probe signatures within 10 minutes, or received
   30 not-found answers within 60 seconds. Verified crawlers are never scored. [`nginx/njs/storm.js`](nginx/njs/storm.js).

The reference ("before") configuration is not a bare proxy: it has a per-address rate limit
(10 requests per second, bursts of 20) and a deny list of tool user agents. Both stay in every configuration.

## Why this rule

A not-found answer from Next.js has already cost what the storm is after: the request went through the
proxy, the app looked up the client by its Host, and rendered a not-found page. `limit_req` cannot help
there: it limits requests by key, it does not see the 404 that Next.js will produce. So the first two
rules decide before `proxy_pass`, on what the request is (its Host, the shape of its path), which does not
depend on how many addresses the storm uses.

njs was added only after a measure showed a gap: with Nginx rules alone, the random paths of the storm
(paths that could be real pages) still reach Next.js at every spread (`shield` rows below). The address
memory closes part of that gap when the storm comes from few addresses; spread over 400 addresses, within a
90-second run, it does little (`shield-njs` rows). It needs each address to come back: in the 300-second run at
400 addresses, the memory fills up as the storm goes on (`results/summary.json`, `per_second`). That residue is
reported, not hidden.

## What it lets through, on purpose

No allowlist of routes. Dynamic routes, rewrites, files in `public/`, `/_next/`, `/api/` and `/.well-known/`
all pass, and the bench checks each of them during every storm:

| scenario (journeys run during each storm) | what is checked |
|---|---|
| navigation | home page, a `/_next/static/` script, a logo from `public/`, a dynamic route `/watch/<slug>`, a video in `public/` with a `Range` request (206), a rewrite `/blog/<slug>` to `/articles/<slug>` |
| form | `POST /api/contact`, JSON answer |
| missing page | a real missing page gets Next.js's own not-found page, for the right client |
| well-known | the ACME challenge token, and `/.well-known/assetlinks.json` from `public/` |
| broken images | a page with four broken image links (four 404s), then the home page |
| shared address | three viewers behind one address browsing both sites |
| verified crawler | Googlebot user agent from the bench's crawler range: `robots.txt`, sitemap, every page, 15 stale links (404) per site, pages again |

Two checks that must be refused, or must not change anything:

- **fake crawler**: same crawl with a Googlebot user agent, from an address outside the crawler ranges; it is
  scored like anyone else, so its stale-link 404s get it refused.
- **forged `X-Forwarded-For`**: 5% of storm requests claim an address inside the crawler range; Nginx keeps
  the real source address and gives no crawler exemption (`set_real_ip_from` trusts one load balancer address only).

Googlebot verification: per request, Nginx only reads a `geo` built from the ranges Google publishes
(`tools/update_googlebot_geo.py`, run daily from cron), so no DNS lookup runs on the request path.
`tools/verify_crawler.py` does the two-step DNS check Google documents (reverse name under `googlebot.com`
or `google.com`, then forward lookup back to the same address) for checks out of the request path; its
offline tests (`python3 tools/verify_crawler.py --test`) reject a user agent with no reverse name, a reverse
name outside Google, a forged reverse name whose forward lookup disagrees, and two look-alike domains.

## Hypotheses to check on your platform

- **Every line of `probe-signatures.conf`** against your real routes and your `public/` folder (archives at
  the root, a route that ends in `.json`...). Delete any line that matches something you serve.
- **Do the storm's addresses mix probe signatures and random paths?** In the bench they do; that is what lets
  the address memory refuse an address after two signatures. Observe mode logs both (`sig`, `state`).
- **Shared addresses** (offices, mobile carriers, a partner's server): 30 not-found answers within a minute from
  one address is the second trigger. Observe mode shows who would have crossed it.
- **A load balancer in front of Nginx?** Trust its address only in `set_real_ip_from`.
- **HTTPS default server**: add `ssl_reject_handshake on;` so unknown names do not even get a certificate.
- **The cost of a not-found page in Next.js.** For random paths that cannot be decided at the edge, the
  remaining lever is in the app: a not-found page that does no database work, and a proxy/middleware that
  does not run the client lookup for paths with file extensions. The bench does not measure CPU, only requests.
- **Browser fetch metadata.** The storm here copies `Sec-Fetch-*` headers like real browsers do, so no rule
  relies on them. Observe mode logs `Sec-Fetch-Site` (`sfs`), to see whether your storm carries it.

## Observe, then block, and going back

[`docs/rollout.md`](docs/rollout.md): the exact directives for an existing server, observe mode first
(scores and logs, refuses nothing), the one-line switch to block, and the two ways back (stop refusing with
one line, or restore the saved configuration). `./tools/test_rollout.sh` plays every command of that document
on a throwaway nginx container and checks the result of each step.

## Run the bench

Needs Docker with Compose. Everything stays on this machine; the only published port is `127.0.0.1:8080`.

```sh
./run_bench.sh                       # every configuration x 10, 100, 400 addresses, plus observe mode (about 35 minutes)
./run_bench.sh shield-njs 100 30     # one run: configuration, addresses, seconds (results/raw/shield-njs-100-30s/)
./run_bench.sh shield-njs 400 300    # the 300-second run at 400 addresses
python3 tools/summarize.py results   # recount results/summary.json and results/summary.md from results/raw/
python3 tools/verify_crawler.py --test
./tools/test_rollout.sh
```

Configurations: `baseline` (reference), `shield` (rules 1 and 2), `shield-njs` (rules 1, 2 and 3),
`observe` (`shield-njs` refusing nothing).

How the bench counts:

- **Storm**: 20 requests per second for 90 seconds (1,800 requests), five families drawn at random:
  unknown hosts (15%), known probes from `replay/probes.txt` (35%), and three kinds of random paths generated
  at launch and absent from every rule: shaped like the app's routes (17%), extensionless words (17%),
  files with ordinary extensions (16%). Requests rotate over the storm's addresses, and use the same three
  browser header sets as the visitors.
- **Addresses**: real source addresses on the Docker network (`ip addr add` inside the replay container),
  not a header. Nginx sees them as `$remote_addr`.
- **Next.js count**: `app/proxy.js` appends every request Next.js receives to a log. The replay tags each
  request with `x-bench-id` only to match the two logs; no Nginx rule reads it.
- **App**: a stand-in (`app/`), Next.js 16 built with `next build` and served by `next start`, looking up the
  client by Host on every request. Versions and container limits: `results/versions.json`.

## Layout

```
app/                Next.js stand-in (two clients, dynamic routes, rewrite, API route, not-found page, proxy.js counter)
nginx/              baseline.conf, shield.conf, shield-njs.conf, observe.conf; common/ (shared pieces); njs/storm.js
replay/             replay.py (storm + legitimate traffic), probes.txt
results/raw/        per run: sent.jsonl.gz, next-hits.jsonl.gz, access.jsonl.gz, journeys.jsonl.gz, meta.json
results/            summary.json, summary.md, versions.json, verifier-tests.json, rollout-test.txt
tools/              summarize.py, verify_crawler.py, update_googlebot_geo.py, record_versions.sh, test_rollout.sh
docs/rollout.md     observe, block, roll back
```

Bench and notes by Frederic de Lavenne de Choulot (The AI Pipe). MIT licence.
