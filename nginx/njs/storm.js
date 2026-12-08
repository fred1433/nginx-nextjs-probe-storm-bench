// Address memory for the probe storm shield. Shared dictionaries live in shared memory, so all workers
// see the same scores; nothing is written to disk and no lookup leaves the machine.
//   storm_sig  probe-signature hits per address (entry lives 600 s from its first hit)
//   storm_404  not-found answers per address    (entry lives 60 s from its first hit)
//   storm_ban  refused addresses                 (entry lives 600 s)

function ip(r) { return r.variables.remote_addr; }
function exempt(r) { return r.variables.crawler === '1'; }
function limit(r, name, dflt) { const v = Number(r.variables[name]); return v > 0 ? v : dflt; }

function ban(r, why) {
    const bans = ngx.shared.storm_ban;
    if (!bans.has(ip(r))) {
        bans.set(ip(r), why);
        r.warn(`storm: ${ip(r)} scored past the ${why} limit`);
    }
}

// js_set $storm_probe: referenced once per request; scores the address when the URI matched a probe signature.
function probeHit(r) {
    if (!r.variables.probe_sig || exempt(r)) return '';
    const n = ngx.shared.storm_sig.incr(ip(r), 1, 0);
    if (n >= limit(r, 'storm_sig_limit', 2)) ban(r, 'signature');
    return '';
}

// js_header_filter: every answer that goes back to the client passes here, Next.js answers included.
function count404(r) {
    if (r.status !== 404 || exempt(r)) return;
    const n = ngx.shared.storm_404.incr(ip(r), 1, 0);
    if (n >= limit(r, 'storm_404_limit', 30)) ban(r, 'not-found');
}

// js_set $storm_state (logged): crawler, banned or clear.
function state(r) {
    if (exempt(r)) return 'crawler';
    return ngx.shared.storm_ban.has(ip(r)) ? 'banned' : 'clear';
}

// js_set $storm_refused: "1" when the request is refused because its address is banned (block mode only).
function refused(r) {
    if (r.variables.storm_mode !== 'block' || exempt(r)) return '';
    return ngx.shared.storm_ban.has(ip(r)) ? '1' : '';
}

export default { probeHit, count404, state, refused };
