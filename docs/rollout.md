# Rolling the shield out: observe, then block, and how to go back

The bench files are written for the bench (two fake client domains, one Docker network). On a real server the
same directives go into your existing configuration. Nothing here needs another module than the one shipped
with the official nginx packages (`ngx_http_js_module`, njs 0.9.7 or later for the per-entry expiry used by the counters).

## 0. Before anything: keep a copy

```sh
sudo cp -a /etc/nginx /etc/nginx.before-storm
```

## 1. Put the pieces in place, in observe mode

Files to copy from this repository:

| from | to | what it is |
|---|---|---|
| `nginx/njs/storm.js` | `/etc/nginx/njs/storm.js` | the address memory (scores, bans) |
| `nginx/common/probe-signatures.conf` | `/etc/nginx/storm/probe-signatures.conf` | probe families; read every line against your routes and your `public/` folder |
| `nginx/common/tenants.conf` | `/etc/nginx/storm/tenants.conf` | generate it from your list of client domains |
| `nginx/common/crawlers.googlebot.conf` | `/etc/nginx/storm/crawlers.googlebot.conf` | regenerate daily: `python3 tools/update_googlebot_geo.py /etc/nginx/storm/crawlers.googlebot.conf` |

Create `/etc/nginx/storm/mode.conf` with the switch and the two limits:

```nginx
set $storm_mode      observe;   # observe | block
set $storm_sig_limit 2;         # probe-signature hits within 10 minutes
set $storm_404_limit 30;        # not-found answers within 60 seconds
```

In `nginx.conf`, main context (top of the file):

```nginx
load_module modules/ngx_http_js_module.so;
```

In the `http {}` block (see `nginx/shield-njs.conf` for the same lines in context):

```nginx
js_path   /etc/nginx/njs;
js_import storm from storm.js;
js_shared_dict_zone zone=storm_sig:2m timeout=600s type=number evict;
js_shared_dict_zone zone=storm_404:4m timeout=60s  type=number evict;
js_shared_dict_zone zone=storm_ban:2m timeout=600s evict;
js_set $storm_state   storm.state nocache;
js_set $storm_refused storm.refused;
js_set $storm_probe   storm.probeHit;

geo $crawler {
    default 0;
    include /etc/nginx/storm/crawlers.googlebot.conf;
}
include /etc/nginx/storm/tenants.conf;
include /etc/nginx/storm/probe-signatures.conf;

map "$storm_mode:$probe_sig" $sig_refused {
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
    location ^~ /.well-known/acme-challenge/ { root /var/www/acme; }   # your ACME webroot
    location / {
        if ($storm_mode = block) { return 444; }
        proxy_pass http://next;                                         # observe: as today
    }
}
```

If your client domains are served by one catch-all server (`server_name _;` or a default server that proxies
everything to Next.js), the same rule goes inside it, at server level, using the generated `$tenant` map:

```nginx
# http {} level
map "$storm_mode:$tenant:$uri" $host_refused {
    default                                  "";
    "~^block::/\.well-known/acme-challenge/" "";   # a new client domain still gets its certificate
    "~^block::"                              1;    # block mode and a Host that is not in tenants.conf
}

# catch-all server, server level, after include /etc/nginx/storm/mode.conf;
if ($host_refused) { return 444; }
```

(Tested on nginx 1.31.10: a known client domain is answered; an unknown Host gets 444 except on
`/.well-known/acme-challenge/`, which is still served.)

In each server that serves client domains, at server level, before your existing rules:

```nginx
include /etc/nginx/storm/mode.conf;
if ($storm_refused) { return 444; }
set $storm_mark $storm_probe;
```

and in the `location` that proxies to Next.js:

```nginx
if ($sig_refused) { return 444; }
js_header_filter storm.count404;
```

Then:

```sh
sudo nginx -t && sudo nginx -s reload
```

In observe mode nothing is refused. The access log says what would have been:

```sh
# addresses that would have been refused, most active first
jq -r 'select(.state=="banned") | .ip' access.jsonl | sort | uniq -c | sort -rn | head -30
# probe families seen
jq -r 'select(.sig!="") | .sig' access.jsonl | sort | uniq -c
# real visitors caught? look for would-be refusals on paths your app serves
jq -r 'select(.state=="banned" and .status==200) | "\(.ip) \(.uri)"' access.jsonl | head -50
# do the storm's not-found requests carry browser fetch metadata (Sec-Fetch-Site)?
jq -r 'select(.status==404) | (.sfs != "")' access.jsonl | sort | uniq -c
```

Things to look for before switching: a known shared address (an office, a partner's server, a monitoring
service) among the would-be refusals; a `sig` on a path your app really serves (delete that line of
`probe-signatures.conf`); a verified crawler listed with `"state":"banned"` (it cannot be: crawlers are
never scored, so that would mean the `geo` file is stale).

## 2. Block

```sh
sudo sed -i 's/^set \$storm_mode .*/set $storm_mode      block;     # observe | block/' /etc/nginx/storm/mode.conf
sudo nginx -t && sudo nginx -s reload
```

## 3. Going back

Stop refusing, keep scoring and logging (takes effect at the reload, bans stop applying at once):

```sh
sudo sed -i 's/^set \$storm_mode .*/set $storm_mode      observe;   # observe | block/' /etc/nginx/storm/mode.conf
sudo nginx -t && sudo nginx -s reload
```

Remove everything and return to the configuration you had:

```sh
sudo rsync -a --delete /etc/nginx.before-storm/ /etc/nginx/
sudo nginx -t && sudo nginx -s reload
```
