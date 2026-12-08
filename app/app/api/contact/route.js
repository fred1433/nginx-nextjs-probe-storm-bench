export async function POST(request) {
  let body;
  try { body = await request.json(); } catch { return Response.json({ ok: false, error: 'Send JSON.' }, { status: 400 }); }
  const ok = body && body.name && body.email && String(body.email).includes('@') && body.message;
  if (!ok) return Response.json({ ok: false, error: 'Name, email and message are required.' }, { status: 422 });
  return Response.json({ ok: true });
}
