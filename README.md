# Probe storm bench: keeping fake-browser probes away from Next.js, in Nginx

**Local Nginx + Next.js lab. Synthetic traffic.** Nothing in this repository was run against a real site.

A white-label Next.js app (two fictional client domains, `client-a.test` and `client-b.test`) sits behind Nginx.
A replay client sends a storm of requests that copy real browser headers, from 10, 100 or 400 real source
addresses, while visitors, a shared address and a crawler use both sites. Each Nginx configuration gets the
same storm, and the bench counts what Next.js itself received. A second scenario, with no storm, puts a device
that makes errors and probes behind the same address as real visitors.

Every number below is recounted from the raw logs in `results/raw/` by `tools/summarize.py`;
the full tables are in [`results/summary.md`](results/summary.md).

<!-- results -->
### Storm requests that reached Next.js

| configuration | addresses | seconds | storm sent | reached Next.js | unknown host | known probes | random paths | legit journeys ok |
|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | 1800 | 1800 | 275/275 | 605/605 | 920/920 | 359/359 |
| baseline | 100 | 90 | 1800 | 1800 | 277/277 | 603/603 | 920/920 | 365/365 |
| baseline | 400 | 90 | 1800 | 1800 | 272/272 | 605/605 | 923/923 | 333/333 |
| shield | 10 | 90 | 1800 | 920 | 0/275 | 0/605 | 920/920 | 362/362 |
| shield | 100 | 90 | 1800 | 920 | 0/277 | 0/603 | 920/920 | 368/368 |
| shield | 400 | 90 | 1800 | 923 | 0/272 | 0/605 | 923/923 | 370/370 |
| shield-njs | 10 | 90 | 1800 | 31 | 0/275 | 0/605 | 31/920 | 370/370 |
| shield-njs | 100 | 90 | 1800 | 293 | 0/277 | 0/603 | 293/920 | 361/361 |
| shield-njs | 400 | 90 | 1800 | 861 | 0/272 | 0/605 | 861/923 | 366/366 |
| shield-njs | 400 | 300 | 6000 | 1156 | 0/895 | 0/2033 | 1156/3072 | 1218/1218 |
| observe | 100 | 90 | 1800 | 1800 | 277/277 | 603/603 | 920/920 | 361/361 |

### Legitimate journeys (ok / run), during the storm

| configuration | addresses | seconds | navigation | form | missing-page | well-known | broken-images | shared-address | verified-crawler |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | 47/47 | 49/49 | 47/47 | 47/47 | 47/47 | 108/108 | 14/14 |
| baseline | 100 | 90 | 47/47 | 49/49 | 47/47 | 47/47 | 48/48 | 111/111 | 16/16 |
| baseline | 400 | 90 | 43/43 | 46/46 | 45/45 | 44/44 | 44/44 | 97/97 | 14/14 |
| shield | 10 | 90 | 47/47 | 48/48 | 47/47 | 47/47 | 47/47 | 110/110 | 16/16 |
| shield | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 113/113 | 16/16 |
| shield | 400 | 90 | 47/47 | 49/49 | 48/48 | 48/48 | 48/48 | 114/114 | 16/16 |
| shield-njs | 10 | 90 | 47/47 | 49/49 | 48/48 | 48/48 | 48/48 | 114/114 | 16/16 |
| shield-njs | 100 | 90 | 47/47 | 47/47 | 48/48 | 47/47 | 48/48 | 108/108 | 16/16 |
| shield-njs | 400 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 111/111 | 16/16 |
| shield-njs | 400 | 300 | 158/158 | 158/158 | 157/157 | 158/158 | 157/157 | 378/378 | 52/52 |
| observe | 100 | 90 | 47/47 | 48/48 | 48/48 | 47/47 | 48/48 | 109/109 | 14/14 |

### Shared address with errors (no storm)

One address: a device making errors and two probes on client-a.test, visitors browsing and sending the form on both clients.

| configuration | seconds | device requests | not-found answers | of them page requests | probes at (s) | journeys ok on client-b.test | journeys ok on client-a.test | client-a.test visitor requests refused | memory marked the address on |
|---|---|---|---|---|---|---|---|---|---|
| shield | 60 | 119 | 117 | 39 | 26.5, 28.0 | 53/53 | 25/25 | 0/102 | client-a.test after 28.0 s (signature) |
| shield-njs | 60 | 122 | 57 | 19 | 26.2, 29.3 | 52/52 | 12/25 | 47/95 | client-a.test after 29.3 s (signature) |

<!-- /results -->

## The rules, in request order

1. **Hosts that are not client domains** are answered by a `default_server` with `444` (connection closed,
   no answer), except `/.well-known/acme-challenge/`: HTTP-01 challenge access kept. The lab uses two fictional
   client domains. In production, generate the allowed domains from the application's registered domains. In the
   bench the client server lists them in `server_name`; the `$tenant` map of `nginx/common/tenants.conf` is what
   the catch-all variant of [`docs/rollout.md`](docs/rollout.md) uses.
2. **Recognizable probe paths** are closed with `444` before `proxy_pass`. Enable each pattern only after
   checking the application's routes and public files. Core patterns: path segments that start with a dot
   (except `/.well-known/`), scripts of other stacks (`.php`, `.asp`, `.jsp`...), database dumps and private keys,
   admin paths of other products. Generic patterns, behind their own switch: archives at the root (a compressed
   sitemap is never one), backups, logs and configuration files, `.do`, `.action`, `.pl`. Families, not lists of
   paths: [`nginx/common/probe-signatures.conf`](nginx/common/probe-signatures.conf).
3. **Address memory** (njs is an official Nginx module): a score per client domain and per address (an IPv6
   address counts as its /64), in shared memory. A key is remembered for 10 minutes once it has hit 2 probe
   signatures within 10 minutes, or received 30 not-found answers to page requests within 60 seconds. Page
   requests only: not `/_next/`, not files with an extension, not images or scripts (`Sec-Fetch-Dest`). Each window
   counts from zero (counters keyed by time slot). Verified crawlers are never scored; certificate challenges are
   never refused. [`nginx/njs/storm.js`](nginx/njs/storm.js).

Each rule has its own switch (`docs/rollout.md`). The bench's configurations:

| configuration | rules 1 and 2 | generic patterns | address memory | not-found trigger |
|---|---|---|---|---|
| `baseline` | (reference setup) | | | |
| `shield` | block | on | observe | off |
| `shield-njs` | block | on | block | on |
| `observe` | observe | on | observe | off |

The reference setup ("before") is not a bare proxy: it has a per-address rate limit (10 requests per second,
bursts of 20) and a deny list of tool user agents. Both stay in every configuration.

## What I recommend switching on first

(a) Rules 1 and 2 in block mode, once observe mode has shown that no client domain and no real route is caught.
(b) The address memory in observe mode. (c) Refusing remembered addresses and (d) the not-found trigger: decided
later, on your own logs.

Why, from the tables above: rules 1 and 2 keep every recognizable probe away from Next.js at every spread, and
they do not depend on addresses. The memory removes many of the remaining random paths when a storm comes from
few addresses, and few of them at 400 addresses within 90 seconds (`shield` against `shield-njs` rows). And it
can refuse a real visitor: in the shared-address scenario, visitors of client A behind the address of a device
that probed are refused once the memory refuses (`shield-njs` row). One score per client domain keeps visitors of
client B served from that address; it does not solve sharing inside one client.

## Why the rules decide before `proxy_pass`

A not-found answer from Next.js has already cost what the storm is after: the request went through the
proxy, the app looked up the client by its Host, and rendered a not-found page. `limit_req` cannot help
there: it limits requests by key, it does not see the 404 that Next.js will produce. So the first two
rules decide before `proxy_pass`, on what the request is (its Host, the shape of its path), which does not
depend on how many addresses the storm uses.

What is left after them is random paths that could be real pages. Nginx cannot tell them from real pages
without a list of every route, and such a list breaks dynamic routes and rewrites. The address memory catches
them once their address has done something recognizable; the 300-second run at 400 addresses shows how it fills
up as the storm goes on (`results/summary.json`, `per_second`). That residue is reported, not hidden.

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

These are scripted HTTP journeys, checked on status codes and content, not real browsers. They also pass behind
the reference setup: the bench shows fewer requests reaching Next.js with journeys kept, not an outage
reproduced and repaired. The Next.js stand-in measures neither CPU nor latency.

Shared address with errors (`./run_bench.sh shared <configuration>`, no storm): from one address, a device on
client A asks for old script chunks, broken images and pages that no longer exist, and about 26 seconds in, two probe
paths; two visitors browse and send the form on client B, one on client A.

Two checks that must not get anything:

- **fake crawler**: the verified crawler's crawl with a Googlebot user agent, from an address outside the
  crawler ranges. A Googlebot user agent outside the permitted ranges receives no exemption: it is scored like
  anyone else, and its stale-link 404s mark it. That is not a sign of malice; a link checker would do the same.
- **forged `X-Forwarded-For`**: 5% of storm requests claim an address inside the crawler range. Nginx keeps the
  real source address (`set_real_ip_from` trusts one load balancer address only), gives no crawler exemption, and
  sends Next.js the real address in `X-Forwarded-For` (`nginx/common/proxy-next.conf`); `app/proxy.js` logs what
  Next.js received.

Crawler verification: per request, Nginx only reads a `geo` built from the ranges Google (Googlebot and its
special-case crawlers), Bing and Apple publish (`tools/update_crawler_geo.py`, run daily from cron), so no DNS
lookup runs on the request path. `tools/verify_crawler.py` does the two-step DNS check Google documents (reverse
name under `googlebot.com` or `google.com`, then forward lookup back to the same address) for checks out of the
request path; its offline tests (`python3 tools/verify_crawler.py --test`) reject a user agent with no reverse
name, a reverse name outside Google, a forged reverse name whose forward lookup disagrees, and two look-alike domains.

## Hypotheses to check on your platform

- **Every line of `probe-signatures.conf`** against your real routes and your `public/` folder (archives at
  the root, a route that ends in `.json`...). Delete any line that matches something you serve.
- **Do the storm's addresses mix probe signatures and random paths?** In the bench they do; that is what lets
  the address memory remember an address after two signatures. Observe mode logs both (`sig`, `state`).
- **Shared addresses** (offices, mobile carriers, a partner's server): one device that probes, or 30 not-found
  pages within a minute, marks the address for everyone behind it on that client domain. Observe mode shows
  who would have been refused, with the reason.
- **A CDN in front of a client domain.** In white label, a client may proxy its own domain through a CDN; every
  visitor of that domain then arrives from the CDN's addresses, and the memory would score its edge, shared by
  all of them. Either restore the visitor address for those ranges only, or never score them:

  ```nginx
  # 1. restore the visitor address, from the CDN's published ranges only (one header per server block)
  set_real_ip_from <each range the CDN publishes>;
  real_ip_header   <the CDN's client address header>;

  # 2. or never score those ranges: add them to the geo the memory already reads
  geo $crawler {
      default 0;
      include /etc/nginx/storm/crawlers.verified.conf;
      include /etc/nginx/storm/cdn-ranges.conf;   # "<range> 1;" lines, generated like crawlers.verified.conf
  }
  ```
- **Other crawlers.** Googlebot, Google's special-case crawlers, Bingbot and Applebot are exempted by their
  published ranges. Anything else (your own SEO audits, link checkers, social fetchers) is scored like anyone:
  add its addresses to the `geo`, or keep the not-found trigger off.
- **IPv6**: one machine can change its address inside its /64 at every request, so the memory scores the /64.
- **A load balancer in front of Nginx?** Trust its address only in `set_real_ip_from`. With several proxies,
  define the chain of trust explicitly; the bench exercises one hop.
- **HTTPS default server**: add `ssl_reject_handshake on;` so unknown names do not even get a certificate. The
  bench validates HTTP only.
- **The cost of a not-found page in Next.js.** For random paths that cannot be decided at the edge, the
  remaining lever is in the app: a not-found page that does no database work, and a proxy/middleware that
  does not run the client lookup for paths with file extensions. The bench does not measure CPU, only requests.
- **Counting windows** are fixed slots: a burst split across two slots can reach up to twice the limit before
  a key is remembered. Zones declared with `evict` drop their oldest entries when full.
- **Browser fetch metadata.** The storm here copies `Sec-Fetch-*` headers like real browsers do. The not-found
  trigger skips requests whose `Sec-Fetch-Dest` is not `document`: a storm can send that header to avoid it;
  signatures still apply. Observe mode logs `Sec-Fetch-Site` (`sfs`), to see whether your storm carries it.

## Observe, then block, and going back

[`docs/rollout.md`](docs/rollout.md): the exact directives for an existing server, everything in observe mode
first (the new rules log their decisions without blocking), the static rules to block, the memory later, and
the two ways back (stop refusing with one line, or restore the saved configuration).
`./tools/test_rollout.sh` plays those commands on a throwaway nginx container and checks the result of each step,
including the guards: certificate challenges served to a remembered address, `X-Forwarded-For` sent to the app,
the counting window, page-only not-found counting, one score per client domain, IPv6 /64, the compressed
sitemap, and each switch on its own ([`results/rollout-test.txt`](results/rollout-test.txt)).

## Run the bench

Needs Docker with Compose. Everything stays on this machine; the only published port is `127.0.0.1:8080`.

```sh
./run_bench.sh                       # every configuration x 10, 100, 400 addresses, observe mode, shared-address scenario (about 40 minutes)
./run_bench.sh shield-njs 100 30     # one storm run: configuration, addresses, seconds (results/raw/shield-njs-100-30s/)
./run_bench.sh shield-njs 400 300    # the 300-second run at 400 addresses
./run_bench.sh shared shield         # the shared-address scenario, no storm (results/raw/shared-errors-shield/)
python3 tools/summarize.py results   # recount results/summary.json and results/summary.md from results/raw/
python3 tools/verify_crawler.py --test
./tools/test_rollout.sh
```

How the bench counts:

- **Storm**: 20 requests per second for 90 seconds (1,800 requests), five families drawn at random:
  unknown hosts (15%), known probes from `replay/probes.txt` (35%), and three kinds of random paths generated
  at launch and absent from every rule: shaped like the app's routes (17%), extensionless words (17%),
  files with ordinary extensions (16%). Requests rotate over the storm's addresses, and use the same three
  browser header sets as the visitors.
- **Addresses**: real source addresses on the Docker network (`ip addr add` inside the replay container),
  not a header. Nginx sees them as `$remote_addr`.
- **Next.js count**: `app/proxy.js` appends every request Next.js receives to a log, with the
  `X-Forwarded-For` it received. The replay tags each request with `x-bench-id` only to match the two logs;
  no Nginx rule reads it.
- **App**: a stand-in (`app/`), Next.js 16 built with `next build` and served by `next start`, looking up the
  client by Host on every request. Versions and container limits: `results/versions.json`.

## Layout

```
app/                Next.js stand-in (two clients, dynamic routes, rewrite, API route, not-found page, proxy.js counter)
nginx/              baseline.conf, shield.conf, shield-njs.conf, observe.conf; common/ (shared pieces); njs/storm.js
replay/             replay.py (storm, legitimate traffic, shared-address scenario), probes.txt
results/raw/        per run: sent.jsonl.gz, next-hits.jsonl.gz, access.jsonl.gz, journeys.jsonl.gz, meta.json
results/            summary.json, summary.md, versions.json, verifier-tests.json, rollout-test.txt
tools/              summarize.py, verify_crawler.py, update_crawler_geo.py, record_versions.sh, test_rollout.sh
docs/rollout.md     observe, block, decide on the memory, roll back
```

Bench and notes by Frederic de Lavenne de Choulot (The AI Pipe). MIT license.
