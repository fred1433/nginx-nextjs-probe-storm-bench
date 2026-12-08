// Application-side counter: every request that reaches Next.js is appended to a log.
// This is how the bench counts what the Nginx rules did NOT stop. Nginx never reads x-bench-id;
// the replay client sets it only so that each logged hit can be matched to the request that caused it.
import { NextResponse } from 'next/server';
import { appendFileSync } from 'node:fs';

const LOG = process.env.HITS_LOG || '/data/next-hits.jsonl';

export function proxy(request) {
  const line = {
    t: Date.now() / 1000,
    host: request.headers.get('host'),
    method: request.method,
    path: request.nextUrl.pathname,
    ip: request.headers.get('x-real-ip'),
    xff: request.headers.get('x-forwarded-for'),   // what Next.js receives: Nginx must send the real address
    id: request.headers.get('x-bench-id'),
  };
  try { appendFileSync(LOG, JSON.stringify(line) + '\n'); } catch { /* the bench still serves if the log is missing */ }
  return NextResponse.next();
}

// No matcher: the proxy runs on every request, static files and public/ included.
