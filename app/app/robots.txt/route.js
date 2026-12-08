import { currentTenant } from '../../lib/tenant';

export async function GET() {
  const t = await currentTenant();
  if (!t) return new Response('Not found', { status: 404 });
  return new Response(`User-agent: *\nAllow: /\nSitemap: https://${t.host}/sitemap.xml\n`, { headers: { 'content-type': 'text/plain' } });
}
