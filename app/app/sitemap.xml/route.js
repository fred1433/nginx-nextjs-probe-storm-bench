import { currentTenant } from '../../lib/tenant';

export async function GET() {
  const t = await currentTenant();
  if (!t) return new Response('Not found', { status: 404 });
  const urls = ['/', ...Object.keys(t.videos).map((s) => `/watch/${s}`), ...Object.keys(t.articles).map((s) => `/blog/${s}`)];
  const xml = `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map((u) => `  <url><loc>https://${t.host}${u}</loc></url>`).join('\n')}\n</urlset>\n`;
  return new Response(xml, { headers: { 'content-type': 'application/xml' } });
}
