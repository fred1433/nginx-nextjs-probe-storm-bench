#!/bin/sh
# Plays docs/rollout.md on a throwaway nginx container: an "existing" server proxying to an app, then the
# shield in observe mode, then block, then both ways back, with the exact commands of the document.
# The app is a stand-in inside the same container (port 3000) that answers 200 to everything.
# usage: ./tools/test_rollout.sh      (needs Docker; prints PASS/FAIL per check, exit 1 on any failure)
set -eu
cd "$(dirname "$0")/.."
docker run --rm -i -v "$PWD/nginx:/src:ro" nginx:1.31.10 sh -s <<'IN'
set -eu
apt-get -qq update >/dev/null 2>&1 && apt-get -qq install -y rsync curl >/dev/null 2>&1
fail=0
check() { if [ "$2" = "$3" ]; then echo "PASS $1 ($2)"; else echo "FAIL $1: got $2, expected $3"; fail=1; fi; }
code() { curl -s -o /dev/null -w '%{http_code}' -H "Host: $1" "http://127.0.0.1$2" || true; }

# the "existing" configuration: one client domain proxied to the app
mkdir -p /var/www/acme/.well-known/acme-challenge && echo tok > /var/www/acme/.well-known/acme-challenge/t1
cat > /etc/nginx/nginx.conf <<'EOF'
worker_processes 1;
events {}
http {
    upstream next { server 127.0.0.1:3000; }
    server { listen 127.0.0.1:3000; location / { return 200 "app\n"; } }
    server {
        listen 80;
        server_name client-a.test;
        location / {
            proxy_pass http://next;
        }
    }
}
EOF
nginx
check "before: probe reaches the app" "$(code client-a.test /.git/config)" 200

# 0. keep a copy (docs/rollout.md, step 0)
cp -a /etc/nginx /etc/nginx.before-storm

# 1. pieces in place, observe mode
mkdir -p /etc/nginx/njs /etc/nginx/storm
cp /src/njs/storm.js /etc/nginx/njs/storm.js
cp /src/common/probe-signatures.conf /etc/nginx/storm/probe-signatures.conf
printf 'map $host $tenant {\n    hostnames;\n    default "";\n    client-a.test a;\n}\n' > /etc/nginx/storm/tenants.conf
cp /src/common/crawlers.googlebot.conf /etc/nginx/storm/crawlers.googlebot.conf
cat > /etc/nginx/storm/mode.conf <<'EOF'
set $storm_mode      observe;   # observe | block
set $storm_sig_limit 2;         # probe-signature hits within 10 minutes
set $storm_404_limit 30;        # not-found answers within 60 seconds
EOF
cat > /etc/nginx/nginx.conf <<'EOF'
load_module modules/ngx_http_js_module.so;
worker_processes 1;
events {}
http {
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
    upstream next { server 127.0.0.1:3000; }
    server { listen 127.0.0.1:3000; location / { return 200 "app\n"; } }
    server {
        listen 80 default_server;
        server_name _;
        include /etc/nginx/storm/mode.conf;
        location ^~ /.well-known/acme-challenge/ { root /var/www/acme; }
        location / {
            if ($storm_mode = block) { return 444; }
            proxy_pass http://next;
        }
    }
    server {
        listen 80;
        server_name client-a.test;
        include /etc/nginx/storm/mode.conf;
        if ($storm_refused) { return 444; }
        set $storm_mark $storm_probe;
        location / {
            if ($sig_refused) { return 444; }
            js_header_filter storm.count404;
            proxy_pass http://next;
        }
    }
}
EOF
nginx -t 2>&1 | tail -1
nginx -s reload; sleep 1
check "observe: probe still answered" "$(code client-a.test /.git/config)" 200
check "observe: unknown host still answered" "$(code other.invalid /)" 200

# 2. block
sed -i 's/^set \$storm_mode .*/set $storm_mode      block;     # observe | block/' /etc/nginx/storm/mode.conf
nginx -t 2>&1 | tail -1
nginx -s reload; sleep 1
check "block: probe closed (444, no answer)" "$(code client-a.test /.git/config)" 000
check "block: unknown host closed" "$(code other.invalid /)" 000
check "block: ACME challenge on an unknown host still served" "$(code new-client.invalid /.well-known/acme-challenge/t1)" 200
check "block: the address that probed is now refused on a real page" "$(code client-a.test /)" 000

# 3a. back to observe
sed -i 's/^set \$storm_mode .*/set $storm_mode      observe;   # observe | block/' /etc/nginx/storm/mode.conf
nginx -t 2>&1 | tail -1
nginx -s reload; sleep 1
check "observe again: the banned address is answered" "$(code client-a.test /)" 200
check "observe again: probe answered" "$(code client-a.test /.git/config)" 200

# 3b. remove everything
rsync -a --delete /etc/nginx.before-storm/ /etc/nginx/
nginx -t 2>&1 | tail -1
nginx -s reload; sleep 1
check "restored: no storm files left" "$(ls /etc/nginx/storm 2>/dev/null | wc -l)" 0
check "restored: probe reaches the app as before" "$(code client-a.test /.git/config)" 200
exit $fail
IN
