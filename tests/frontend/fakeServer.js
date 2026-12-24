// A stand-in for the backend: give it { 'POST /auth/login': reply }, and it answers and remembers every call.
// A reply is the JSON to return, [status, json], 'offline' (no connection), or a function of the request body.
import { vi } from 'vitest';

export const ME = { id: 'u1', name: 'Asha Rao', email: 'asha@example.com', role: 'student', department: 'IT', must_change_password: false, totp_enabled: false };

export function fakeServer(routes) {
  const calls = [];
  vi.stubGlobal('fetch', vi.fn(async (url, options = {}) => {
    const method = (options.method || 'GET').toUpperCase();
    const path = String(url).replace('/api/v1', '');
    const body = typeof options.body === 'string' ? JSON.parse(options.body) : options.body;
    calls.push({ method, path, url: String(url), headers: options.headers || {}, body, options });
    let reply = routes[`${method} ${path}`];
    if (typeof reply === 'function') reply = reply(body);
    if (reply === 'offline') throw new TypeError('Failed to fetch');
    const [status, json] = Array.isArray(reply) && typeof reply[0] === 'number' ? reply : [reply === undefined ? 404 : 200, reply ?? { detail: 'Not found' }];
    return new Response(JSON.stringify(json), { status, headers: { 'Content-Type': 'application/json' } });
  }));
  return { calls, routes, to: (path) => calls.filter((c) => c.path === path) };
}

export const allStorage = () => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage });
