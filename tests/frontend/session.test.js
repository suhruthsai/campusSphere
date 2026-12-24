// Signing in and out, without a screen: what is kept in the browser and what is sent to the server.
import { describe, expect, it, vi } from 'vitest';
import { ME, allStorage, fakeServer } from './fakeServer.js';

const auth = () => import('../../src/utils/auth.js');
const api = () => import('../../src/utils/api.js');

describe('signing in', () => {
  it('keeps who is signed in, but never a token', async () => {
    const server = fakeServer({ 'POST /auth/login': { access_token: null, token_type: 'cookie', second_step: false }, 'GET /auth/me': ME });
    const { user } = await (await auth()).attemptLogin('asha@example.com', 'pw');
    expect(user).toMatchObject({ name: 'Asha Rao', avatar: 'AR' });
    expect(allStorage()).not.toMatch(/token"|eyJ|"pw"/);
    for (const c of server.calls) {
      expect(c.headers['X-CampusSphere']).toBe('web');
      expect(c.headers.Authorization).toBeUndefined();
      expect(c.url.startsWith('/api/v1/')).toBe(true);        // same address, so the cookie goes along
    }
  });

  it('removes the token older versions left behind', async () => {
    localStorage.setItem('campussphere_token', 'eyJ.old.token');
    await auth();
    expect(localStorage.getItem('campussphere_token')).toBeNull();
  });

  it('an account with a second step is not signed in after the password', async () => {
    fakeServer({ 'POST /auth/login': { second_step: true, login_ticket: 'T1' } });
    const a = await auth();
    expect(await a.attemptLogin('asha@example.com', 'pw')).toEqual({ ticket: 'T1' });
    expect(a.getStoredUser()).toBeNull();
  });

  it('shows the server’s reason when the password is wrong', async () => {
    fakeServer({ 'POST /auth/login': [401, { detail: 'Invalid email / roll number or password.' }] });
    await expect((await auth()).attemptLogin('a@b.c', 'x')).rejects.toThrow('Invalid email / roll number or password.');
  });
});

describe('coming back later', () => {
  it('a visitor asks the server nothing', async () => {
    const server = fakeServer({});
    expect(await (await auth()).validateSession()).toBeNull();
    expect(server.calls).toHaveLength(0);
  });

  it('an ended session is forgotten', async () => {
    localStorage.setItem('campussphere_user', JSON.stringify(ME));
    fakeServer({ 'GET /auth/me': [401, { detail: 'Invalid or expired token' }] });
    expect(await (await auth()).validateSession()).toBeNull();
    expect(localStorage.getItem('campussphere_user')).toBeNull();
  });

  it('a sleeping server signs nobody out', async () => {
    vi.useFakeTimers();
    localStorage.setItem('campussphere_user', JSON.stringify(ME));
    const server = fakeServer({ 'GET /auth/me': 'offline' });
    const pending = (await auth()).validateSession();
    await vi.advanceTimersByTimeAsync(3000);
    expect(await pending).toMatchObject({ id: 'u1' });
    expect(server.calls).toHaveLength(2);                     // one quiet retry
  });

  it('a role changed on the server replaces the remembered one', async () => {
    localStorage.setItem('campussphere_user', JSON.stringify({ ...ME, role: 'admin' }));
    fakeServer({ 'GET /auth/me': ME });
    expect((await (await auth()).validateSession()).role).toBe('student');
  });
});

describe('signing out', () => {
  it('forgets the person at once and tells the server', async () => {
    localStorage.setItem('campussphere_user', JSON.stringify(ME));
    const server = fakeServer({ 'POST /auth/logout': { message: 'Signed out.' } });
    const done = (await auth()).signOut();
    expect(localStorage.getItem('campussphere_user')).toBeNull();
    await done;
    expect(server.to('/auth/logout')).toHaveLength(1);
    expect(localStorage.length).toBe(0);
  });

  it('without a connection, tries again on the next visit', async () => {
    const server = fakeServer({ 'POST /auth/logout': 'offline' });
    const a = await auth();
    await a.signOut();
    server.routes['POST /auth/logout'] = { message: 'Signed out.' };
    expect(await a.validateSession()).toBeNull();
    expect(server.to('/auth/logout')).toHaveLength(2);
    expect(localStorage.length).toBe(0);
  });
});

describe('talking to the server', () => {
  it('a change is never sent twice when the connection drops', async () => {
    const server = fakeServer({ 'POST /substitutions/': 'offline' });
    await expect((await api()).substitutionsApi.create({})).rejects.toThrow("Can't reach the CampusSphere server");
    expect(server.calls).toHaveLength(1);
  });

  it('turns a list of form errors into one sentence', async () => {
    fakeServer({ 'POST /auth/register': [422, { detail: [{ msg: 'Name is short' }, { msg: 'Email is wrong' }] }] });
    await expect((await api()).authApi.register({})).rejects.toThrow('Name is short; Email is wrong');
  });

  it('live updates use a one-minute ticket, never in the address', async () => {
    localStorage.setItem('campussphere_user', JSON.stringify(ME));
    fakeServer({ 'POST /auth/live-ticket': { ticket: 'LIVE-1' } });
    const sockets = [];
    vi.stubGlobal('WebSocket', class {
      constructor(url) { this.url = url; this.on = {}; this.sent = []; sockets.push(this); }
      addEventListener(name, fn) { this.on[name] = fn; }
      send(x) { this.sent.push(x); }
      close() { this.closed = true; }
    });
    const heard = [];
    const stop = (await api()).listenLive('/ws/timetable', (e) => heard.push(e.data));
    await vi.waitFor(() => expect(sockets).toHaveLength(1));
    sockets[0].on.open();
    sockets[0].on.message({ data: 'news' });
    expect(sockets[0].url).not.toContain('LIVE-1');
    expect(sockets[0].sent).toEqual(['{"ticket":"LIVE-1"}']);
    expect(heard).toEqual(['news']);
    stop();
    expect(sockets[0].closed).toBe(true);
  });

  it('a visitor opens no live connection', async () => {
    const server = fakeServer({});
    (await api()).listenLive('/ws/timetable', () => {})();
    expect(server.calls).toHaveLength(0);
  });
});
