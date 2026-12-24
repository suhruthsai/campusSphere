// The screens people sign in with, used the way a person would: typing and clicking.
import { describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ME, fakeServer } from './fakeServer.js';

/** Load the app's modules fresh for each test, and draw `make(modules)` inside the router and sign-in provider. */
async function draw(make, at = '/') {
  const [{ MemoryRouter, Route, Routes }, { AuthProvider }] = await Promise.all([import('react-router-dom'), import('../../src/context/AuthContext.jsx')]);
  const ui = await make({ Route, Routes });
  return render(<MemoryRouter initialEntries={[at]}><AuthProvider>{ui}</AuthProvider></MemoryRouter>);
}
const signedInAs = (user) => localStorage.setItem('campussphere_user', JSON.stringify(user));

describe('the login form', () => {
  const open = async (onSuccess) => {
    const { default: LoginCard } = await import('../../src/components/auth/LoginCard.jsx');
    await draw(() => <LoginCard onSuccess={onSuccess} />);
    const me = userEvent.setup();
    await me.type(screen.getByLabelText(/roll number/i), 'asha@example.com');
    await me.type(screen.getByLabelText('Password'), 'secret-pw');
    await me.click(screen.getByRole('button', { name: /sign in/i }));
    return me;
  };

  it('signs in with a password', async () => {
    const server = fakeServer({ 'POST /auth/login': { second_step: false }, 'GET /auth/me': ME });
    const onSuccess = vi.fn();
    await open(onSuccess);
    await waitFor(() => expect(onSuccess).toHaveBeenCalledOnce());
    expect(server.to('/auth/login')[0].body).toEqual({ email: 'asha@example.com', password: 'secret-pw' });
  });

  it('shows why a login failed, and lets the person try again', async () => {
    fakeServer({ 'POST /auth/login': [401, { detail: 'Invalid email / roll number or password.' }] });
    const onSuccess = vi.fn();
    await open(onSuccess);
    expect((await screen.findByRole('alert')).textContent).toBe('Invalid email / roll number or password.');
    expect(screen.getByRole('button', { name: /sign in/i }).disabled).toBe(false);
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it('asks for the app code when the account has a second step', async () => {
    const server = fakeServer({
      'POST /auth/login': { second_step: true, login_ticket: 'T1' }, 'GET /auth/me': ME,
      'POST /auth/login/code': (b) => (b.code === '123456' ? { token_type: 'cookie' } : [400, { detail: 'That code is wrong.' }]),
    });
    const onSuccess = vi.fn();
    const me = await open(onSuccess);
    const box = await screen.findByLabelText(/authenticator app/i);
    expect(onSuccess).not.toHaveBeenCalled();
    await me.type(box, '000000{Enter}');
    expect((await screen.findByRole('alert')).textContent).toBe('That code is wrong.');
    await me.type(screen.getByLabelText(/authenticator app/i), '123456{Enter}');
    await waitFor(() => expect(onSuccess).toHaveBeenCalledOnce());
    expect(server.to('/auth/login/code').map((c) => c.body)).toEqual([{ login_ticket: 'T1', code: '000000' }, { login_ticket: 'T1', code: '123456' }]);
  });
});

describe('pages that need a login', () => {
  const visit = async (at, props = {}) => {
    const { default: ProtectedRoute } = await import('../../src/components/layout/ProtectedRoute.jsx');
    await draw(({ Route, Routes }) => (
      <Routes>
        <Route path="/login" element={<p>login page</p>} />
        <Route path="/account" element={<ProtectedRoute><p>my account</p></ProtectedRoute>} />
        <Route path="/" element={<p>campus</p>} />
        <Route path="/admin" element={<ProtectedRoute allowedRoles={['admin']} {...props}><p>admin page</p></ProtectedRoute>} />
      </Routes>
    ), at);
  };

  it('sends a visitor to the login page', async () => {
    fakeServer({});
    await visit('/admin');
    expect(await screen.findByText('login page')).toBeTruthy();
  });

  it('sends a student away from an admin page', async () => {
    signedInAs(ME);
    fakeServer({ 'GET /auth/me': ME });
    await visit('/admin');
    expect(await screen.findByText('campus')).toBeTruthy();
    expect(screen.queryByText('admin page')).toBeNull();
  });

  it('a student who edits the remembered role to admin is put right by the server', async () => {
    signedInAs({ ...ME, role: 'admin' });
    fakeServer({ 'GET /auth/me': ME });
    await visit('/admin');
    await waitFor(() => expect(screen.queryByText('admin page')).toBeNull());
    expect(screen.getByText('campus')).toBeTruthy();
  });

  it('lets an admin in', async () => {
    signedInAs({ ...ME, role: 'admin' });
    fakeServer({ 'GET /auth/me': { ...ME, role: 'admin' } });
    await visit('/admin');
    expect(await screen.findByText('admin page')).toBeTruthy();
  });

  it('a temporary password must be changed first', async () => {
    const newcomer = { ...ME, role: 'admin', must_change_password: true };
    signedInAs(newcomer);
    fakeServer({ 'GET /auth/me': newcomer });
    await visit('/admin');
    expect(await screen.findByText('my account')).toBeTruthy();
  });
});

describe('turning on the second step', () => {
  it('password, QR code, first code, then recovery codes shown once', async () => {
    const codes = ['aaaaa-11111', 'bbbbb-22222'];
    fakeServer({
      'POST /auth/second-step/setup': (b) => (b.password === 'pw' ? { secret: 'ABCDEF', qr_svg: '<svg xmlns="http://www.w3.org/2000/svg"/>' } : [400, { detail: 'Password is incorrect.' }]),
      'POST /auth/second-step/enable': { recovery_codes: codes },
    });
    const { default: SecondStep } = await import('../../src/components/auth/SecondStep.jsx');
    const onChange = vi.fn(async () => {});
    const { rerender } = render(<SecondStep on={false} onChange={onChange} />);
    const me = userEvent.setup();
    await me.type(screen.getByLabelText('Your password'), 'no{Enter}');
    expect((await screen.findByRole('alert')).textContent).toBe('Password is incorrect.');
    await me.clear(screen.getByLabelText('Your password'));
    await me.type(screen.getByLabelText('Your password'), 'pw{Enter}');
    expect((await screen.findByAltText(/QR code/)).src).toMatch(/^data:image\/svg/);     // drawn here, not by an outside site
    expect(screen.getByText('ABCDEF')).toBeTruthy();
    await me.type(screen.getByLabelText(/6-digit code/), '123456{Enter}');
    expect(await screen.findByText(codes[0])).toBeTruthy();
    expect(onChange).toHaveBeenCalledOnce();
    rerender(<SecondStep on onChange={onChange} />);
    await me.click(screen.getByRole('button', { name: /saved them/ }));
    expect(screen.queryByText(codes[0])).toBeNull();
    expect(screen.getByRole('button', { name: 'Turn it off' })).toBeTruthy();
  });
});
