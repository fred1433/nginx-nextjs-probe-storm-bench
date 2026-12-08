#!/usr/bin/env python3
"""Builds nginx/common/crawlers.googlebot.conf (lines for a `geo $crawler` block) from the address ranges
Google publishes for Googlebot. Run it from cron (daily is plenty), then `nginx -t && nginx -s reload`.
Nginx then knows a verified Googlebot address in memory, with no DNS lookup per request.

usage: python3 tools/update_googlebot_geo.py [output_file]
"""
import json, sys, urllib.request, datetime

URL = 'https://developers.google.com/static/search/apis/ipranges/googlebot.json'
out = sys.argv[1] if len(sys.argv) > 1 else 'nginx/common/crawlers.googlebot.conf'
with urllib.request.urlopen(URL, timeout=30) as r:
    data = json.load(r)
prefixes = [p.get('ipv4Prefix') or p.get('ipv6Prefix') for p in data['prefixes']]
prefixes = [p for p in prefixes if p]
if len(prefixes) < 10:
    sys.exit(f'only {len(prefixes)} prefixes in {URL}: file left unchanged')
lines = [f'# Googlebot ranges from {URL}', f'# source creationTime: {data.get("creationTime")}, written {datetime.date.today()}',
         '# include this file inside: geo $crawler { default 0; include .../crawlers.googlebot.conf; }']
lines += [f'{p} 1;' for p in prefixes]
open(out, 'w').write('\n'.join(lines) + '\n')
print(f'{len(prefixes)} ranges -> {out}')
