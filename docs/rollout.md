# Rolling the rules out: observe, block what is static, decide on the memory later

The bench files are written for the bench (two fictional client domains, one Docker network). On a real server the
same directives go into your existing configuration. Nothing here needs another module than the one in the
official nginx packages: njs is an official Nginx module (`ngx_http_js_module`, tested with njs 1.0.2).

Each rule has its own switch, in one file:

| switch | values | what it does | what I recommend at first |
|---|---|---|---|
| `$storm_static` | `observe`, `block` | (a) rule 1, hosts that are not client domains, and rule 2, recognizable probe paths | `block`, after checking your domains and routes in observe mode |
| `$storm_generic` | `off`, `on` | the generic probe patterns of rule 2 (archives, backups, ordinary extensions) | `off`; turn on after checking each pattern against your routes and `public/` |
| `$storm_memory` | `off`, `observe`, `block` | (b) rule 3, a score per client domain and per address; (c) `block` refuses the remembered ones | `observe` |
| `$storm_404_trigger` | `off`, `on` | (d) whether not-found answers to page requests alone can get an address refused | `off` |

(c) and (d) are decisions to take later, on your own logs: observe mode writes what the memory would have done.

## 0. Before anything: keep a copy

```sh
sudo cp -a /etc/nginx /etc/nginx.before-storm
```

## 1. Put the pieces in place, everything in observe mode

Files to copy from this repository:

| from | to | what it is |
|---|---|---|
| `nginx/njs/storm.js` | `/etc/nginx/njs/storm.js` | the address memory (scores, bans) |
| `nginx/common/probe-signatures.conf` | `/etc/nginx/storm/probe-signatures.conf` | recognizable probe paths; read every line against your routes and your `public/` folder |
| `nginx/common/proxy-next.conf` | `/etc/nginx/storm/proxy-next.conf` | proxy settings; at least its `X-Forwarded-For` line, if you keep your own |
| `nginx/common/tenants.conf` | `/etc/nginx/storm/tenants.conf` | generate it from your registered client domains |
| `nginx/common/crawlers.verified.conf` | `/etc/nginx/storm/crawlers.verified.conf` | regenerate daily: `python3 tools/update_crawler_geo.py /etc/nginx/storm/crawlers.verified.conf` |

Create `/etc/nginx/storm/mode.conf` (one switch per line, so that the `sed` commands below can change it):

```nginx
set $storm_static observe;
set $storm_generic off;
set $storm_memory observe;
set $storm_404_trigger off;
set $storm_sig_limit 2;
set $storm_sig_window 600;
set $storm_404_limit 30;
set $storm_404_window 60;
```

`$storm_sig_limit` probe-signature hits within `$storm_sig_window` seconds, or `$storm_404_limit` not-found answers
to page requests within `$storm_404_window` seconds, make the memory remember a key (client domain and address)
for 10 minutes. Each window counts from zero: the counters are keyed by time slot.

In `nginx.conf`, main context (top of the file):

```nginx
load_module modules/ngx_http_js_module.so;
```

In the `http {}` block (see `nginx/common/storm-http.conf` for the same lines in the bench):

```nginx
js_path   /etc/nginx/njs;
js_import storm from storm.js;
js_shared_dict_zone zone=storm_sig:2m timeout=1200s type=number evict;
js_shared_dict_zone zone=storm_404:4m timeout=120s  type=number evict;
js_shared_dict_zone zone=storm_ban:2m timeout=600s  evict;
js_set $storm_state   storm.state nocache;
js_set $storm_refused storm.refused;
js_set $storm_probe   storm.probeHit;

geo $crawler {
    default 0;
    include /etc/nginx/storm/crawlers.verified.conf;
}
include /etc/nginx/storm/tenants.conf;
include /etc/nginx/storm/probe-signatures.conf;

map "$storm_static:$probe_sig" $sig_refused {
    default     "";
    "~^block:." 1;
}

# add $probe_sig, $storm_state, $storm_refused and $http_sec_fetch_site to your log format
# (nginx/common/log.conf is the bench's JSON format)
```

If a load balancer sits in front of Nginx, trust its address only (never a whole private range you do not control):

```nginx
set_real_ip_from <load balancer address>;
real_ip_header   X-Forwarded-For;
```

A default server for hosts that are not client domains (HTTP shown; for HTTPS add `ssl_reject_handshake on;`
in a `listen 443 ssl default_server;` block):

```nginx
server {
    listen 80 default_server;
    server_name _;
    include /etc/nginx/storm/mode.conf;
    location ^~ /.well-known/acme-challenge/ { root /var/www/acme; }   # your ACME webroot: HTTP-01 challenge access kept
    location / {
        if ($storm_static = block) { return 444; }
        include /etc/nginx/storm/proxy-next.conf;                       # observe: as today
    }
}
```

If your client domains are served by one catch-all server (`server_name _;` or a default server that proxies
everything to Next.js), rule 1 goes inside it, at server level, using the generated `$tenant` map:

```nginx
# http {} level
map "$storm_static:$tenant:$uri" $host_refused {
    default                                  "";
    "~^block::/\.well-known/acme-challenge/" "";   # a new client domain still gets its HTTP-01 challenge
    "~^block::"                              1;    # block mode and a Host that is not in tenants.conf
}

# catch-all server, server level, after include /etc/nginx/storm/mode.conf;
if ($host_refused) { return 444; }
```

In each server that serves client domains, at server level, before your existing rules:

```nginx
include /etc/nginx/storm/mode.conf;
if ($storm_refused) { return 444; }    # never true for /.well-known/acme-challenge/ (storm.js)
set $storm_mark $storm_probe;
location ^~ /.well-known/acme-challenge/ { root /var/www/acme; }
```

and in the `location` that proxies to Next.js:

```nginx
if ($sig_refused) { return 444; }
js_header_filter storm.count404;
include /etc/nginx/storm/proxy-next.conf;
```

Then:

```sh
sudo nginx -t && sudo nginx -s reload
```

The new rules log their decisions without blocking. Your existing rate limits and user agent rules keep
applying as before. The access log says what would have been refused:

```sh
# keys the memory would refuse, most active first, with the reason (signature or not-found)
jq -r 'select(.state|startswith("banned")) | "\(.host) \(.ip) \(.state)"' access.jsonl | sort | uniq -c | sort -rn | head -30
# probe families seen
jq -r 'select(.sig!="") | .sig' access.jsonl | sort | uniq -c
# hosts that are not client domains (compare with tenants.conf)
jq -r '.host' access.jsonl | sort | uniq -c | sort -rn | head -30
# real visitors caught? look for would-be refusals on paths your app serves
jq -r 'select((.state|startswith("banned")) and .status==200) | "\(.host) \(.ip) \(.uri)"' access.jsonl | head -50
# do the storm's not-found requests carry browser fetch metadata (Sec-Fetch-Site)?
jq -r 'select(.status==404) | (.sfs != "")' access.jsonl | sort | uniq -c
```

Things to look for: a `sig` on a path your app really serves (delete that line of `probe-signatures.conf`); a
known shared address (an office, a partner's server, a monitoring service, a CDN in front of a client domain)
among the would-be refusals; a verified crawler listed as `banned` (it cannot be: crawlers are never scored, so
that would mean the `geo` file is stale).

Observe mode fills the memory: the keys it marks are real entries. If you later switch the memory to `block`,
the keys already remembered (for up to 10 minutes) are refused at once.

## 2. Block what is static: unknown hosts and recognizable probe paths

```sh
sudo sed -i 's/^set \$storm_static .*/set $storm_static block;/' /etc/nginx/storm/mode.conf
sudo nginx -t && sudo nginx -s reload
```

Generic patterns, once each of their lines has been checked against your routes and `public/`:

```sh
sudo sed -i 's/^set \$storm_generic .*/set $storm_generic on;/' /etc/nginx/storm/mode.conf
sudo nginx -t && sudo nginx -s reload
```

## 3. Later, if your logs support it: the memory

Refuse remembered keys (probe signatures only):

```sh
sudo sed -i 's/^set \$storm_memory .*/set $storm_memory block;/' /etc/nginx/storm/mode.conf
sudo nginx -t && sudo nginx -s reload
```

Let not-found answers alone get a key refused:

```sh
sudo sed -i 's/^set \$storm_404_trigger .*/set $storm_404_trigger on;/' /etc/nginx/storm/mode.conf
sudo nginx -t && sudo nginx -s reload
```

## 4. Going back

Stop refusing, keep scoring and logging (takes effect at the reload; remembered keys stop applying at once):

```sh
sudo sed -i 's/^set \$storm_memory .*/set $storm_memory observe;/' /etc/nginx/storm/mode.conf
sudo sed -i 's/^set \$storm_static .*/set $storm_static observe;/' /etc/nginx/storm/mode.conf
sudo nginx -t && sudo nginx -s reload
```

Remove everything and return to the configuration you had:

```sh
sudo rsync -a --delete /etc/nginx.before-storm/ /etc/nginx/
sudo nginx -t && sudo nginx -s reload
```

`./tools/test_rollout.sh` plays these steps on a throwaway nginx container and checks each one (results in
`results/rollout-test.txt`).
