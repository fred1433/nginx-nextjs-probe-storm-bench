'use client';
import { useState } from 'react';

export default function ContactForm() {
  const [state, setState] = useState('');
  async function send(e) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const r = await fetch('/api/contact', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(Object.fromEntries(f)) });
    setState(r.ok ? 'Message sent.' : 'The message was not sent.');
  }
  return (
    <form onSubmit={send}>
      <h2>Write to us</h2>
      <input name="name" placeholder="Name" required /> <input name="email" type="email" placeholder="Email" required />
      <br /><textarea name="message" required />
      <br /><button>Send message</button> <span>{state}</span>
    </form>
  );
}
