// ── auth.js — signing in and out, and remembering who is signed in ─────────────
import { authApi, signedIn, USER_KEY } from './api.js';

const SIGN_OUT_KEY = 'campussphere_signout';   // set while the server hasn't confirmed a sign-out yet

// Versions before December 2026 kept the token here, where any script on the page could read it.
try { localStorage.removeItem('campussphere_token'); } catch { /* storage is off */ }

function remember(user) {
  const known = { ...user, avatar: user.name.split(' ').map((w) => w[0]).join('').slice(0, 2).toUpperCase() };
  localStorage.setItem(USER_KEY, JSON.stringify(known));
  return known;
}

/** The person signed in last time, shown at once while the server confirms it */
export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

/** True when someone was signed in here (a guest has nothing to wait for) */
export const hasStoredSession = signedIn;

let signingOut = Promise.resolve();

/** Sign out: this page forgets the person at once, and the server removes the cookie. Only the server can, so if
 *  it can't be reached now, the next visit tries again. */
export function signOut() {
  localStorage.removeItem(USER_KEY);
  localStorage.setItem(SIGN_OUT_KEY, '1');
  signingOut = authApi.logout().then(() => localStorage.removeItem(SIGN_OUT_KEY)).catch(() => {});
  return signingOut;
}

async function finishSignIn() {
  localStorage.removeItem(SIGN_OUT_KEY);
  return remember(await authApi.me());
}

/**
 * First step: email or roll number, and password.
 * Returns { user } when signed in, or { ticket } when the account also needs its authenticator-app code.
 */
export async function attemptLogin(email, password) {
  await signingOut;
  const reply = await authApi.login(email, password);
  if (reply.second_step) return { ticket: reply.login_ticket };
  return { user: await finishSignIn() };
}

/** Second step: the code from the app (or a recovery code). Returns the user. */
export async function attemptCode(ticket, code) {
  await authApi.loginCode(ticket, code);
  return finishSignIn();
}

/** Confirm with the server who is signed in. Returns the user, or null. */
export async function validateSession() {
  if (localStorage.getItem(SIGN_OUT_KEY)) await signOut();
  if (!signedIn()) return null;
  try {
    return remember(await authApi.me());
  } catch {
    // A finished session has already been forgotten (see request() in api.js). Anything else, such as the
    // free server still waking up, is no reason to sign the person out.
    return getStoredUser();
  }
}

/** Role display helpers */
export const roleColors = {
  admin:   { bg: 'rgba(239,68,68,0.12)',   text: '#ef4444',  border: 'rgba(239,68,68,0.25)'   },
  faculty: { bg: 'rgba(245,158,11,0.12)',  text: '#F59E0B',  border: 'rgba(245,158,11,0.25)'  },
  student: { bg: 'rgba(0,229,255,0.12)',   text: '#00E5FF',  border: 'rgba(0,229,255,0.25)'   },
  staff:   { bg: 'rgba(123,97,255,0.12)',  text: '#7B61FF',  border: 'rgba(123,97,255,0.25)'  },
};
