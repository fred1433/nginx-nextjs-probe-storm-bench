import { currentTenant } from '../lib/tenant';

export async function generateMetadata() {
  const t = await currentTenant();
  return { title: t ? t.name : 'Unknown site' };
}

export default async function RootLayout({ children }) {
  const t = await currentTenant();
  return (
    <html lang="en">
      <body style={{ fontFamily: 'system-ui, sans-serif', margin: 0 }}>
        <header style={{ background: t ? t.color : '#555', color: '#fff', padding: '14px 24px', display: 'flex', gap: 12, alignItems: 'center' }}>
          {t && <img src={t.logo} alt="" width="28" height="28" />}
          <a href="/" style={{ color: '#fff', fontWeight: 700, textDecoration: 'none' }}>{t ? t.name : 'Unknown site'}</a>
        </header>
        <main style={{ maxWidth: 720, margin: '24px auto', padding: '0 24px' }}>{children}</main>
      </body>
    </html>
  );
}
