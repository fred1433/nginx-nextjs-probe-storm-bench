import { currentTenant } from '../../../lib/tenant';
import { notFound } from 'next/navigation';

export default async function Article({ params }) {
  const { slug } = await params;
  const t = await currentTenant();
  const title = t && t.articles[slug];
  if (!title) notFound();
  return (<><h1>{title}</h1><p>Article body for {t.name}.</p></>);
}
