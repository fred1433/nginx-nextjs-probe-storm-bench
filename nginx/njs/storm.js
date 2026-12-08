// Address memory for the probe storm shield (rule 3). Shared dictionaries live in shared memory, so all workers
// see the same scores; nothing is written to disk and no lookup leaves the machine.
//
// Switches, set in each server (docs/rollout.md, mode.conf):
//   $storm_memory       off | observe | block   observe: score and log, refuse nothing; block: refuse remembered addresses
//   $storm_404_trigger  on | off                 whether not-found answers alone can get an address refused
// Limits, optional (default in brackets): $storm_sig_limit [2] probe-signature hits within $storm_sig_window [600]
// seconds; $storm_404_limit [30] not-found answers to page requests within $storm_404_window [60] seconds.
//
// Keys. One score per client domain and per address ("client-a.test|203.0.113.7"): an address scored on one client
// is not refused on another. An IPv6 address is scored by its /64, since one machine can change address inside it.
// Counters are keyed by time slot too (floor(now / window)): each window starts from zero, whether or not the
// entries of the previous window have been purged yet.
//   storm_sig  probe-signature hits      storm_404  not-found answers to page requests      storm_ban  remembered keys

const ACME = '/.well-known/acme-challenge/';

function num(r, name, dflt) { const v = Number(r.variables[name]); return v > 0 ? v : dflt; }
function exempt(r) { return r.variables.crawler === '1'; }
function memory(r) { const m = r.variables.storm_memory; return m === 'observe' || m === 'block' ? m : 'off'; }

// 2001:db8:1:2:aaaa::7 -> 2001:db8:1:2::/64
function v6net(a) {
    let parts;
    const i = a.indexOf('::');
    if (i >= 0) {
        const head = i > 0 ? a.slice(0, i).split(':') : [];
        const tail = a.slice(i + 2) ? a.slice(i + 2).split(':') : [];
        parts = head.slice();
        for (let k = head.length + tail.length; k < 8; k++) parts.push('0');
        parts = parts.concat(tail);
    } else {
        parts = a.split(':');
    }
    return parts.slice(0, 4).map(p => parseInt(p, 16).toString(16)).join(':') + '::/64';
}

function addr(r) {
    const a = r.variables.remote_addr;
    if (a.indexOf(':') < 0) return a;
    if (a.indexOf('.') >= 0) return a.slice(a.lastIndexOf(':') + 1);   // ::ffff:192.0.2.1
    return v6net(a);
}
function who(r) { return r.variables.host + '|' + addr(r); }
function slot(r, name, dflt) { return Math.floor(Date.now() / (num(r, name, dflt) * 1000)); }

function ban(r, why) {
    const bans = ngx.shared.storm_ban;
    const k = who(r);
    const cur = bans.get(k);
    if (cur === why || cur === 'signature') return;
    bans.set(k, why);
    r.warn(`storm: ${k} scored past the ${why} limit`);
}

// js_set $storm_probe: referenced once per request; scores the key when the URI matched a probe signature.
function probeHit(r) {
    if (!r.variables.probe_sig || exempt(r) || memory(r) === 'off') return '';
    const n = ngx.shared.storm_sig.incr(who(r) + '|' + slot(r, 'storm_sig_window', 600), 1, 0);
    if (n >= num(r, 'storm_sig_limit', 2)) ban(r, 'signature');
    return '';
}

// A page request: GET or HEAD, not under /_next/, no file extension in its last segment, and not a browser
// sub-resource (a Sec-Fetch-Dest other than "document" is an image, a script, a font...).
// Stale chunks after a deploy and broken images are not counted.
function isPage(r) {
    if (r.method !== 'GET' && r.method !== 'HEAD') return false;
    const u = r.uri;
    if (u.startsWith('/_next/')) return false;
    if (/\.[A-Za-z0-9]+$/.test(u.slice(u.lastIndexOf('/') + 1))) return false;
    const dest = r.headersIn['Sec-Fetch-Dest'];
    return !dest || dest === 'document';
}

// js_header_filter: every answer that goes back to the client passes here, Next.js answers included.
function count404(r) {
    if (r.status !== 404 || exempt(r) || memory(r) === 'off' || !isPage(r)) return;
    const n = ngx.shared.storm_404.incr(who(r) + '|' + slot(r, 'storm_404_window', 60), 1, 0);
    if (n >= num(r, 'storm_404_limit', 30)) ban(r, 'not-found');
}

// js_set $storm_state (logged): crawler, clear, or banned-<reason> (what the memory decided, applied or not).
function state(r) {
    if (exempt(r)) return 'crawler';
    if (memory(r) === 'off') return '';
    const why = ngx.shared.storm_ban.get(who(r));
    return why ? 'banned-' + why : 'clear';
}

// js_set $storm_refused: "1" when the request is refused because its key is remembered. Only with
// $storm_memory = block; a not-found ban applies only with $storm_404_trigger = on; certificate challenges
// (HTTP-01) are never refused here, so a remembered address still reaches the ACME location.
function refused(r) {
    if (memory(r) !== 'block' || exempt(r)) return '';
    if (r.uri.startsWith(ACME)) return '';
    const why = ngx.shared.storm_ban.get(who(r));
    if (!why || (why === 'not-found' && r.variables.storm_404_trigger !== 'on')) return '';
    return '1';
}

export default { probeHit, count404, state, refused };
