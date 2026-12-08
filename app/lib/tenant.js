// Tenant lookup by Host, as a white-label platform does on every request.
// The bench keeps tenants in a JSON file; a real platform would ask its database.
import { headers } from 'next/headers';
import tenants from '../data/tenants.json';

export async function currentTenant() {
  const h = await headers();
  const host = (h.get('host') || '').split(':')[0].toLowerCase();
  return tenants[host] ? { ...tenants[host], host } : null;
}
