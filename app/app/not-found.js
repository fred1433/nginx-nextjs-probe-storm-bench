import { currentTenant } from '../lib/tenant';

// The not-found page is rendered by the server for each tenant: this is the work a probe storm makes Next.js do.
export default async function NotFound() {
  const t = await currentTenant();
  return (
    <>
      <h1>Page not found</h1>
      <p data-tenant={t ? t.id : 'none'}>{t ? `This page is not on ${t.name}.` : 'This site is not configured.'}</p>
      <p><a href="/">Back to the home page</a></p>
    </>
  );
}
