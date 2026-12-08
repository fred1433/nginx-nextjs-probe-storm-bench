import { currentTenant } from '../../../lib/tenant';
import { notFound } from 'next/navigation';

export default async function Watch({ params }) {
  const { slug } = await params;
  const t = await currentTenant();
  const title = t && t.videos[slug];
  if (!title) notFound();
  return (
    <>
      <h1>{title}</h1>
      <video src="/media/intro.mp4" controls width="640" preload="metadata" />
    </>
  );
}
