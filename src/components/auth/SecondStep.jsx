// SecondStep.jsx — turn authenticator-app codes on or off for my own account (shown under My account).
// Steps: password -> scan the QR code -> type the first code -> save the recovery codes.
import { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { btnPrimary, inputCls, labelCls } from '../services/requestUi.jsx';
import { authApi } from '../../utils/api.js';

/**
 * @param {boolean} on — whether the second step is on for this account
 * @param {() => Promise} onChange — reload the account after it changes
 */
export default function SecondStep({ on, onChange }) {
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [setup, setSetup] = useState(null);         // { secret, qr_svg } while setting up
  const [recovery, setRecovery] = useState(null);   // shown once, right after turning it on
  const [msg, setMsg] = useState(null);             // { ok, text }
  const [busy, setBusy] = useState(false);

  const run = (work) => async (e) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await work();
    } catch (err) {
      setMsg({ ok: false, text: err.message });
    } finally {
      setCode('');
      setBusy(false);
    }
  };

  const start = run(async () => {
    setSetup(await authApi.secondStep.setup(password));
    setPassword('');
  });

  const enable = run(async () => {
    const { recovery_codes: codes } = await authApi.secondStep.enable(code);
    setRecovery(codes);
    setSetup(null);
    await onChange();
  });

  const disable = run(async () => {
    await authApi.secondStep.disable(password, code);
    setPassword('');
    setRecovery(null);
    await onChange();
    setMsg({ ok: true, text: 'The second step is off. You sign in with your password only.' });
  });

  const passwordField = (
    <div>
      <label className={labelCls} htmlFor="second-step-password">Your password</label>
      <input id="second-step-password" type="password" className={inputCls} required autoComplete="current-password"
        value={password} onChange={(e) => setPassword(e.target.value)} />
    </div>
  );
  const codeField = (
    <div>
      <label className={labelCls} htmlFor="second-step-code">6-digit code from the app</label>
      <input id="second-step-code" type="text" className={inputCls} required minLength={6} maxLength={12} autoComplete="one-time-code"
        value={code} onChange={(e) => setCode(e.target.value)} />
    </div>
  );

  return (
    <section className="glass max-w-xl space-y-4 rounded-2xl p-5">
      <h2 className="section-title flex items-center gap-2">
        <ShieldCheck size={16} className="text-cyan-300" /> Second login step
        <span className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${on ? 'bg-emerald-500/15 text-emerald-300' : 'bg-slate-500/15 text-slate-400'}`}>{on ? 'On' : 'Off'}</span>
      </h2>
      <p className="text-xs text-slate-400">
        After your password, you also enter a 6-digit code from an app on your phone, such as Google Authenticator.
        Someone who learns your password still can&apos;t sign in.
      </p>

      {recovery && (
        <div className="space-y-2 rounded-xl border border-amber-400/30 bg-amber-400/10 p-4 text-sm text-amber-200">
          <p>Save these recovery codes now. They are shown only once. Each one signs you in once if you lose your phone.</p>
          <ul className="grid grid-cols-2 gap-1 font-mono text-[13px]" aria-label="Recovery codes">
            {recovery.map((c) => <li key={c}>{c}</li>)}
          </ul>
          <button type="button" className="text-xs font-semibold underline" onClick={() => setRecovery(null)}>I have saved them</button>
        </div>
      )}

      {!on && !setup && (
        <form onSubmit={start} className="space-y-4">
          {passwordField}
          <button className={btnPrimary} disabled={busy}>{busy ? 'Please wait…' : 'Set it up'}</button>
        </form>
      )}

      {!on && setup && (
        <form onSubmit={enable} className="space-y-4">
          <p className="text-sm text-slate-300">1. Scan this with your authenticator app.</p>
          <img alt="QR code for your authenticator app" className="h-48 w-48 rounded-lg bg-white"
            src={`data:image/svg+xml,${encodeURIComponent(setup.qr_svg)}`} />
          <p className="text-xs text-slate-400">Can&apos;t scan it? Type this key into the app: <span className="break-all font-mono text-slate-200">{setup.secret}</span></p>
          <p className="text-sm text-slate-300">2. Enter the code the app shows.</p>
          {codeField}
          <button className={btnPrimary} disabled={busy}>{busy ? 'Checking…' : 'Turn it on'}</button>
        </form>
      )}

      {on && !recovery && (
        <form onSubmit={disable} className="space-y-4">
          <p className="text-xs text-slate-400">To turn it off, enter your password and a current code.</p>
          <div className="grid gap-3 sm:grid-cols-2">{passwordField}{codeField}</div>
          <button className={btnPrimary} disabled={busy}>{busy ? 'Please wait…' : 'Turn it off'}</button>
        </form>
      )}

      {msg && <p role={msg.ok ? 'status' : 'alert'} className={`text-sm ${msg.ok ? 'text-emerald-300' : 'text-rose-300'}`}>{msg.text}</p>}
    </section>
  );
}
