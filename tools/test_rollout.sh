#!/bin/sh
# Plays docs/rollout.md on a throwaway nginx container: an "existing" server proxying to an app, then the rules in
# observe mode, then the static rules in block mode with the address memory observing, then the memory
# refusing, then both ways back, with the commands of the document. Along the way it checks each guard of the
# rules: certificate challenges, X-Forwarded-For, the counting window, page-only not-found counting, one score per
# client domain, IPv6 /64, the compressed sitemap, and that each switch works on its own.
# The app is a stand-in inside the same container (port 3000): 200 for everything, 404 under /missing/, /_next/
# and /img/, and it echoes the X-Forwarded-For it received. Requests come from several loopback addresses
# (127.0.0.x); 127.0.0.9 plays a trusted load balancer.
# usage: ./tools/test_rollout.sh      (needs Docker; prints PASS/FAIL per check, exit 1 on any failure)
#        NGINX_DIR=/path/to/a/copy/of/nginx ./tools/test_rollout.sh   (runs the same checks on a modified copy)
set -eu
cd "$(dirname "$0")/.."
NGINX_DIR=${NGINX_DIR:-$PWD/nginx}
docker run --rm -i -v "$NGINX_DIR:/src:ro" nginx:1.31.10 sh -s <<'IN'
set -eu
apt-get -qq update >/dev/null 2>&1 && apt-get -qq install -y rsync curl >/dev/null 2>&1
fail=0
check() { if [ "$2" = "$3" ]; then echo "PASS $1 ($2)"; else echo "FAIL $1: got $2, expected $3"; fail=1; fi; }
# code <source address> <host> <path> [curl options]: HTTP status, 000 when the connection is closed unanswered (444)
code() { s=$1; h=$2; p=$3; shift 3; curl -s -o /dev/null -w '%{http_code}' --interface "$s" -H "Host: $h" "$@" "http://127.0.0.1$p" || true; }
body() { s=$1; h=$2; p=$3; shift 3; curl -s --interface "$s" -H "Host: $h" "$@" "http://127.0.0.1$p" || true; }
reload() { nginx -t 2>&1 | tail -1; nginx -s reload 2>/dev/null; sleep 1; }
switch() { sed -i "s/^set \$$1 .*/set \$$1 $2;/" /etc/nginx/storm/mode.conf; }
# n page 404s (or other paths) in a row from one address
many() { s=$1; n=$2; pre=$3; shift 3; i=0; while [ $i -lt "$n" ]; do code "$s" client-a.test "$pre$i" "$@" >/dev/null; i=$((i+1)); done; }
# sleep until a new 5-second counting slot has just started
slot_start() { now=$(date +%s.%N); sleep "$(echo "$now" | awk '{s=$1; r=5-(s%5); print r+0.2}')"; }

APP='server { listen 127.0.0.1:3000;
        location / { return 200 "app xff=$http_x_forwarded_for\n"; }
        location ~ ^/(missing|_next|img)/ { return 404 "not found\n"; } }'
TOKEN="token-$(head -c 6 /dev/urandom | od -An -tx1 | tr -d ' \n')"
mkdir -p /var/www/acme/.well-known/acme-challenge && echo "$TOKEN" > /var/www/acme/.well-known/acme-challenge/t1

# the "existing" configuration: two client domains proxied to the app
cat > /etc/nginx/nginx.conf <<EOF
worker_processes 1;
error_log /var/log/nginx/test-error.log;
events {}
http {
    access_log off;
    upstream next { server 127.0.0.1:3000; keepalive 4; }
    $APP
    server {
        listen 80;
        server_name client-a.test client-b.test;
        location / {
            proxy_pass http://next;
        }
    }
}
EOF
nginx
check "before: probe reaches the app" "$(code 127.0.0.1 client-a.test /.git/config)" 200

# 0. keep a copy (docs/rollout.md, step 0)
cp -a /etc/nginx /etc/nginx.before-storm

# 1. pieces in place, everything in observe mode
mkdir -p /etc/nginx/njs /etc/nginx/storm
cp /src/njs/storm.js /etc/nginx/njs/storm.js
cp /src/common/probe-signatures.conf /etc/nginx/storm/probe-signatures.conf
cp /src/common/proxy-next.conf /etc/nginx/storm/proxy-next.conf
printf 'map $host $tenant {\n    hostnames;\n    default "";\n    client-a.test a;\n    client-b.test b;\n}\n' > /etc/nginx/storm/tenants.conf
cp /src/common/crawlers.verified.conf /etc/nginx/storm/crawlers.verified.conf
cat > /etc/nginx/storm/mode.conf <<'EOF'
set $storm_static observe;
set $storm_generic off;
set $storm_memory observe;
set $storm_404_trigger off;
set $storm_sig_limit 2;
set $storm_sig_window 600;
set $storm_404_limit 30;
set $storm_404_window 60;
EOF
cat > /etc/nginx/nginx.conf <<EOF
load_module modules/ngx_http_js_module.so;
worker_processes 1;
error_log /var/log/nginx/test-error.log;
events {}
http {
    js_path   /etc/nginx/njs;
    js_import storm from storm.js;
    js_shared_dict_zone zone=storm_sig:2m timeout=1200s type=number evict;
    js_shared_dict_zone zone=storm_404:4m timeout=120s  type=number evict;
    js_shared_dict_zone zone=storm_ban:2m timeout=600s  evict;
    js_set \$storm_state   storm.state nocache;
    js_set \$storm_refused storm.refused;
    js_set \$storm_probe   storm.probeHit;
    geo \$crawler {
        default 0;
        include /etc/nginx/storm/crawlers.verified.conf;
    }
    include /etc/nginx/storm/tenants.conf;
    include /etc/nginx/storm/probe-signatures.conf;
    map "\$storm_static:\$probe_sig" \$sig_refused {
        default     "";
        "~^block:." 1;
    }
    set_real_ip_from 127.0.0.9;
    real_ip_header   X-Forwarded-For;
    log_format storm '\$remote_addr \$host \$uri \$status sig=\$probe_sig state=\$storm_state refused=\$storm_refused';
    access_log /var/log/nginx/storm.log storm;
    upstream next { server 127.0.0.1:3000; keepalive 4; }
    $APP
    server {
        listen 80 default_server;
        server_name _;
        include /etc/nginx/storm/mode.conf;
        location ^~ /.well-known/acme-challenge/ { root /var/www/acme; }
        location / {
            if (\$storm_static = block) { return 444; }
            include /etc/nginx/storm/proxy-next.conf;
        }
    }
    server {
        listen 80;
        server_name client-a.test client-b.test;
        include /etc/nginx/storm/mode.conf;
        if (\$storm_refused) { return 444; }
        set \$storm_mark \$storm_probe;
        location ^~ /.well-known/acme-challenge/ { root /var/www/acme; }
        location / {
            if (\$sig_refused) { return 444; }
            js_header_filter storm.count404;
            include /etc/nginx/storm/proxy-next.conf;
        }
    }
}
EOF
reload
check "ACME before any ban, known domain: token served" "$(body 127.0.0.1 client-a.test /.well-known/acme-challenge/t1)" "$TOKEN"
check "ACME before any ban, unknown domain: token served" "$(body 127.0.0.1 new-client.invalid /.well-known/acme-challenge/t1)" "$TOKEN"
check "observe: probe still answered" "$(code 127.0.0.1 client-a.test /.git/config)" 200
check "observe: second probe still answered" "$(code 127.0.0.1 client-a.test /wp-login.php)" 200
check "observe: unknown host still answered" "$(code 127.0.0.1 other.invalid /)" 200
check "observe: the probing address is still answered on a real page" "$(code 127.0.0.1 client-a.test /)" 200
check "observe: the log marks the probe and the would-be refusal" \
  "$(grep -c '127.0.0.1 client-a.test / 200 sig= state=banned-signature refused=$' /var/log/nginx/storm.log)" 1

# 2. static rules to block (after checking routes), address memory still observing
switch storm_static block
reload
check "static block: probe closed (444, no answer)" "$(code 127.0.0.1 client-a.test /.git/config)" 000
check "static block: unknown host closed" "$(code 127.0.0.1 other.invalid /)" 000
check "static block: ACME on an unknown host still served, right token" "$(body 127.0.0.1 new-client.invalid /.well-known/acme-challenge/t1)" "$TOKEN"
check "static block, memory observing: the probing address is answered" "$(code 127.0.0.1 client-a.test /)" 200
check "generic patterns off: a root archive reaches the app" "$(code 127.0.0.2 client-a.test /press-kit.zip)" 200
switch storm_generic on
reload
check "generic patterns on: a root archive is closed" "$(code 127.0.0.2 client-a.test /backup.zip)" 000
check "generic patterns on: a compressed sitemap reaches the app" "$(code 127.0.0.3 client-a.test /sitemap.xml.gz)" 200
check "generic patterns on: a compressed sitemap index reaches the app" "$(code 127.0.0.3 client-a.test /sitemap-index.xml.gz)" 200
check "forged X-Forwarded-For: Next.js receives the real address" \
  "$(body 127.0.0.1 client-b.test /hello -H 'X-Forwarded-For: 66.249.66.1')" "app xff=127.0.0.1"
check "trusted load balancer: Next.js receives the client address it gave" \
  "$(body 127.0.0.9 client-b.test /hello -H 'X-Forwarded-For: 198.51.100.4')" "app xff=198.51.100.4"

# 3. the memory refuses. Keys scored in observe mode apply at once (127.0.0.1 probed twice on client-a.test).
switch storm_memory block
reload
check "memory block: the address scored while observing is refused at once" "$(code 127.0.0.1 client-a.test /)" 000
check "memory block: same address, other client domain, answered" "$(code 127.0.0.1 client-b.test /)" 200
check "ACME after the ban, known domain, banned address: token served" "$(body 127.0.0.1 client-a.test /.well-known/acme-challenge/t1)" "$TOKEN"
check "ACME after the ban, unknown domain, banned address: token served" "$(body 127.0.0.1 new-client.invalid /.well-known/acme-challenge/t1)" "$TOKEN"
check "ACME after the ban, known domain, missing token: local 404" "$(code 127.0.0.1 client-a.test /.well-known/acme-challenge/none)" 404

# not-found answers: only page requests count, and the trigger has its own switch
many 127.0.0.4 40 /_next/static/chunks/old-
many 127.0.0.4 40 /img/old- -H 'Sec-Fetch-Dest: image'
many 127.0.0.4 40 /missing/logo-old- -H 'Sec-Fetch-Dest: image'
check "80 not-found chunks and images plus 40 image requests: not counted, address answered" "$(code 127.0.0.4 client-a.test /)" 200
check "... and not marked" "$(grep -c '^127.0.0.4 .*state=banned' /var/log/nginx/storm.log || true)" 0
many 127.0.0.5 35 /missing/page-
check "35 page not-found answers, 404 trigger off: address answered" "$(code 127.0.0.5 client-a.test /)" 200
switch storm_404_trigger on
reload
check "404 trigger on: the same address is refused" "$(code 127.0.0.5 client-a.test /)" 000
check "404 trigger on: same address, other client domain, answered" "$(code 127.0.0.5 client-b.test /)" 200

# the counting window: 20 not-found pages, a new window, 11 more: under 30 in each window, never refused
switch storm_404_window 5
reload
slot_start
many 127.0.0.6 20 /missing/w1-
slot_start
many 127.0.0.6 11 /missing/w2-
check "window: 20 then 11 not-found pages in two windows, not refused" "$(code 127.0.0.6 client-a.test /)" 200
slot_start
many 127.0.0.7 30 /missing/w3-
check "window: 30 not-found pages in one window, refused" "$(code 127.0.0.7 client-a.test /)" 000

# IPv6: one score per /64 (addresses given by the trusted load balancer)
code 127.0.0.9 client-a.test /.git/config -H 'X-Forwarded-For: 2001:db8:1:2::5' >/dev/null
code 127.0.0.9 client-a.test /wp-login.php -H 'X-Forwarded-For: 2001:db8:1:2:ffff:0:0:6' >/dev/null
check "IPv6: another address of the same /64 is refused" "$(code 127.0.0.9 client-a.test / -H 'X-Forwarded-For: 2001:db8:1:2::77')" 000
check "IPv6: an address of another /64 is answered" "$(code 127.0.0.9 client-a.test / -H 'X-Forwarded-For: 2001:db8:1:3::5')" 200

# 4a. back to observe: stop refusing, keep scoring and logging
switch storm_memory observe
switch storm_static observe
reload
check "observe again: the banned address is answered" "$(code 127.0.0.1 client-a.test /)" 200
check "observe again: probe answered" "$(code 127.0.0.1 client-a.test /.git/config)" 200

# 4b. remove everything
rsync -a --delete /etc/nginx.before-storm/ /etc/nginx/
reload
check "restored: no storm files left" "$(ls /etc/nginx/storm 2>/dev/null | wc -l)" 0
check "restored: probe reaches the app as before" "$(code 127.0.0.1 client-a.test /.git/config)" 200
exit $fail
IN
