import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { recordVoice, replyAudioUrl } from './audio';
import './style.css';

const emptyDraft = { instrument: '', units: '', purchase_date: '', total_cost: '' };
const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });

async function api(path, token, data) {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  const options = { headers };
  if (data !== undefined) {
    headers['Content-Type'] = 'application/json';
    options.method = 'POST';
    options.body = JSON.stringify(data);
  }
  const response = await fetch(`/api/${path}`, options);
  const result = await response.json();
  if (!response.ok) {
    const detail = typeof result.detail === 'string' ? result.detail : 'Check the details and try again.';
    throw new Error(detail);
  }
  return result;
}

function SignIn({ apiKey, onSignIn }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function signIn(event) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError('');
    try {
      const response = await fetch(`https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=${encodeURIComponent(apiKey)}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...values, returnSecureToken: true }),
      });
      const result = await response.json();
      if (!response.ok || !result.idToken) throw new Error('Sign-in failed. Check your demo credentials.');
      onSignIn(result.idToken);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="panel sign-in">
    <h1>Sign in to FinVoice</h1>
    <form onSubmit={signIn}>
      <label>Email<input name="email" type="email" autoComplete="username" required /></label>
      <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
      <button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      {error && <p role="alert">{error}</p>}
    </form>
  </section>;
}

function HoldingDetails({ holding }) {
  return <dl>
    <div><dt>Instrument</dt><dd>{holding.name}</dd></div>
    <div><dt>Units</dt><dd>{holding.units}</dd></div>
    <div><dt>Purchase date</dt><dd>{holding.purchase_date}</dd></div>
    <div><dt>Total paid</dt><dd>{rupees.format(holding.cost_paise / 100)}</dd></div>
  </dl>;
}

function Workspace({ config, token }) {
  const [draft, setDraft] = useState(emptyDraft);
  const [holdings, setHoldings] = useState([]);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [language, setLanguage] = useState('en-IN');
  const [recording, setRecording] = useState(false);
  const [reply, setReply] = useState(null);
  const [unclassifiedAmount, setUnclassifiedAmount] = useState('');
  const stopRecording = useRef(null);
  const timeout = useRef(null);
  const mounted = useRef(true);

  useEffect(() => {
    let active = true;
    api('holdings', token).then(items => { if (active) setHoldings(items); })
      .catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [token]);

  useEffect(() => () => {
    mounted.current = false;
    window.clearTimeout(timeout.current);
    stopRecording.current?.().catch(() => {});
  }, []);

  useEffect(() => () => { if (reply?.audio) URL.revokeObjectURL(reply.audio); }, [reply]);

  function change(event) {
    const { name, value } = event.target;
    setDraft(previous => ({ ...previous, [name]: value }));
    if (name === 'total_cost') setUnclassifiedAmount('');
    setPreview(null);
    setStatus('');
  }

  async function stopAndSend() {
    const stop = stopRecording.current;
    if (!stop) return;
    stopRecording.current = null;
    window.clearTimeout(timeout.current);
    setRecording(false);
    setBusy(true);
    try {
      const audio = await stop();
      const result = await api('voice', token, {
        language, audio, draft: { ...draft, unclassified_amount: unclassifiedAmount },
        last_reply: reply?.text?.slice(0, 600) ?? '',
      });
      const { unclassified_amount, ...fields } = result.fields;
      if (unclassified_amount && !fields.total_cost) fields.total_cost = '';
      setDraft(previous => ({ ...previous, ...fields }));
      if (fields.total_cost || unclassified_amount === 'clear') setUnclassifiedAmount('');
      else if (unclassified_amount) setUnclassifiedAmount(unclassified_amount);
      setReply({ text: result.reply, audio: result.audio && replyAudioUrl(result.audio) });
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  async function startRecording() {
    setError('');
    setStatus('');
    setPreview(null);
    setBusy(true);
    try {
      const stop = await recordVoice();
      if (!mounted.current) {
        await stop();
        return;
      }
      stopRecording.current = stop;
      setRecording(true);
      timeout.current = window.setTimeout(stopAndSend, 20_000);
    } catch (failure) {
      setError(failure.message || 'Microphone unavailable. You can enter the details manually.');
    } finally {
      setBusy(false);
    }
  }

  async function prepare(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setStatus('');
    try {
      setPreview(await api('drafts', token, draft));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true);
    setError('');
    try {
      const saved = await api(`drafts/${preview.id}/confirm`, token, {});
      setHoldings(previous => [saved, ...previous.filter(holding => holding.id !== saved.id)]);
      setDraft(emptyDraft);
      setUnclassifiedAmount('');
      setPreview(null);
      setReply(null);
      setStatus('Holding added to your portfolio.');
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="workspace">
    <section className="panel">
      <h1>Add a bond holding</h1>
      <p className="intro">Record a bond purchase you’ve already made.</p>
      {config.voice ? <div className="voice">
        <div className="field">
          <label htmlFor="voice-language">Voice language</label>
          <select id="voice-language" value={language} disabled={busy || recording} onChange={event => setLanguage(event.target.value)}>
            {Object.entries(config.languages).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select>
        </div>
        <button type="button" className="secondary" disabled={busy} onClick={recording ? stopAndSend : startRecording}>
          {recording ? 'Stop and send' : 'Speak purchase details'}
        </button>
        {recording && <p role="status">Recording. Speak for up to 20 seconds.</p>}
        {reply && <div className="assistant" aria-live="polite">
          {reply.text && <p>{reply.text}</p>}
          {reply.audio && <audio controls autoPlay src={reply.audio} aria-label="FinVoice voice reply" />}
        </div>}
      </div> : <p className="local">Local demo · Enter a purchase manually to test review and confirmation.</p>}
      <form onSubmit={prepare}>
        <fieldset disabled={busy || recording}>
          <div className="field">
            <label htmlFor="bond-instrument">Bond</label>
            <select id="bond-instrument" name="instrument" value={draft.instrument} onChange={change} required>
              <option value="">Choose a demo bond</option>
              {Object.entries(config.catalog).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
            </select>
          </div>
          <div className="fields">
            <label>Units<input name="units" type="number" min="1" max="1000000" step="1" value={draft.units} onChange={change} required /></label>
            <label>Purchase date<input name="purchase_date" type="date" value={draft.purchase_date} onChange={change} required /></label>
          </div>
          <label>Total amount paid (₹)<input name="total_cost" type="number" min="0.01" step="0.01" value={draft.total_cost} onChange={change} required /></label>
          <button disabled={Boolean(preview)} type="submit">Review holding</button>
        </fieldset>
      </form>
      {busy && <p role="status">Working…</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {status && <p role="status">{status}</p>}
      {preview && <section className="review" aria-label="Holding confirmation">
        <h2>Confirm this holding</h2>
        <HoldingDetails holding={preview} />
        <button type="button" onClick={confirm} disabled={busy}>Confirm and save</button>
      </section>}
    </section>
    <section className="panel holdings">
      <h2>Your bond holdings</h2>
      {holdings.length === 0 ? <p className="intro">Confirmed purchases will appear here.</p> : holdings.map(holding =>
        <article key={holding.id}><HoldingDetails holding={holding} /></article>)}
    </section>
  </div>;
}

function App() {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState('');
  const [token, setToken] = useState('');
  useEffect(() => { api('config').then(setConfig).catch(failure => setError(failure.message)); }, []);

  return <>
    <header><div><span className="brand">FinVoice</span>{token && <button className="plain" onClick={() => setToken('')}>Sign out</button>}</div></header>
    <main>
      {error ? <p role="alert">Couldn’t load FinVoice. {error}</p> : !config ? <p role="status">Loading FinVoice…</p>
        : config.mode === 'gcp' && !token ? <SignIn apiKey={config.firebase_key} onSignIn={setToken} />
          : <Workspace config={config} token={token} />}
    </main>
  </>;
}

createRoot(document.getElementById('root')).render(<App />);
