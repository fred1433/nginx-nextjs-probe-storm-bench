#!/usr/bin/env python3
"""Checks that an address claiming to be Googlebot belongs to Google, the way Google documents it:
  1. reverse DNS of the address gives a name under googlebot.com or google.com;
  2. forward DNS of that name gives back the same address.
Both steps must pass. Meant to run OUT of the request path (over yesterday's log, for example), keeping its
verdicts; the per-request check in Nginx is the `geo $crawler` built from the published ranges.

usage: python3 tools/verify_crawler.py <address> [<address> ...]     live check with the system resolver
       python3 tools/verify_crawler.py --test [results/verifier-tests.json]   offline tests with a stub resolver
"""
import json, socket, sys

SUFFIXES = ('.googlebot.com', '.google.com')


class SystemResolver:
    def reverse(self, ip):
        try:
            return socket.gethostbyaddr(ip)[0]
        except OSError:
            return None

    def forward(self, name):
        try:
            return {ai[4][0] for ai in socket.getaddrinfo(name, None)}
        except OSError:
            return set()


def verify(ip, resolver):
    name = resolver.reverse(ip)
    if not name:
        return False, 'no reverse DNS name'
    name = name.rstrip('.').lower()
    if not name.endswith(SUFFIXES):
        return False, f'reverse name {name} is not under googlebot.com or google.com'
    addrs = resolver.forward(name)
    if ip not in addrs:
        return False, f'forward lookup of {name} does not return {ip}'
    return True, f'{ip} -> {name} -> {ip}'


class StubResolver:
    def __init__(self, ptr, a):
        self.ptr, self.a = ptr, a

    def reverse(self, ip):
        return self.ptr.get(ip)

    def forward(self, name):
        return set(self.a.get(name, []))


CASES = [
    # (label, address, reverse table, forward table, expected)
    ('genuine Googlebot', '66.249.66.1', {'66.249.66.1': 'crawl-66-249-66-1.googlebot.com'},
     {'crawl-66-249-66-1.googlebot.com': ['66.249.66.1']}, True),
    ('Googlebot user agent, address with no reverse name', '203.0.113.9', {}, {}, False),
    ('reverse name outside Google', '203.0.113.10', {'203.0.113.10': 'host-10.example.net'},
     {'host-10.example.net': ['203.0.113.10']}, False),
    ('reverse name forged to look like Google, forward lookup disagrees', '203.0.113.11',
     {'203.0.113.11': 'crawl-66-249-66-1.googlebot.com'}, {'crawl-66-249-66-1.googlebot.com': ['66.249.66.1']}, False),
    ('look-alike domain (googlebot.com.example.net)', '203.0.113.12',
     {'203.0.113.12': 'crawl.googlebot.com.example.net'}, {'crawl.googlebot.com.example.net': ['203.0.113.12']}, False),
    ('look-alike domain (fakegooglebot.com)', '203.0.113.13',
     {'203.0.113.13': 'crawl.fakegooglebot.com'}, {'crawl.fakegooglebot.com': ['203.0.113.13']}, False),
]


def run_tests(out=None):
    results = []
    for label, ip, ptr, a, expected in CASES:
        got, why = verify(ip, StubResolver(ptr, a))
        results.append({'case': label, 'address': ip, 'accepted': got, 'expected': expected, 'pass': got == expected, 'why': why})
        print(('PASS' if got == expected else 'FAIL'), label, '->', 'accepted' if got else 'rejected', f'({why})')
    if out:
        json.dump({'cases': results, 'passed': sum(r['pass'] for r in results), 'total': len(results)}, open(out, 'w'), indent=1)
    return all(r['pass'] for r in results)


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    if args[0] == '--test':
        sys.exit(0 if run_tests(args[1] if len(args) > 1 else None) else 1)
    r = SystemResolver()
    for ip in args:
        ok, why = verify(ip, r)
        print(('verified' if ok else 'NOT verified') + ':', why)
