import { currentTenant } from '../lib/tenant';
import { notFound } from 'next/navigation';
import ContactForm from './contact-form';

export default async function Home() {
  const t = await currentTenant();
  if (!t) notFound();
  return (
    <>
      <h1>{t.name}</h1>
      <h2>Videos</h2>
      <ul>{Object.entries(t.videos).map(([s, title]) => <li key={s}><a href={`/watch/${s}`}>{title}</a></li>)}</ul>
      <h2>Articles</h2>
      <ul>{Object.entries(t.articles).map(([s, title]) => <li key={s}><a href={`/blog/${s}`}>{title}</a></li>)}</ul>
      <ContactForm />
    </>
  );
}
