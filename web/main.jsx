import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { startVoiceSession } from './audio';
import './style.css';

const emptyDraft = {
  category: '', instrument: '', name: '', commodity_type: '', quantity_unit: '',
  units: '', purchase_date: '', total_cost: '', unit_price: '',
};
const transcriptLabels = {
  'en-IN': ['Show the transcript in English?', 'Yes', 'No', 'You'],
  'hi-IN': ['ट्रांसक्रिप्ट हिंदी में दिखाएँ?', 'हाँ', 'नहीं', 'आप'],
  'ta-IN': ['உரையாடல் உரையைத் தமிழில் காட்டவா?', 'ஆம்', 'இல்லை', 'நீங்கள்'],
  kn: ['ಲಿಪ್ಯಂತರವನ್ನು ಕನ್ನಡದಲ್ಲಿ ತೋರಿಸಬೇಕೇ?', 'ಹೌದು', 'ಇಲ್ಲ', 'ನೀವು'],
  'mr-IN': ['संभाषणाचा मजकूर मराठीत दाखवू का?', 'हो', 'नाही', 'तुम्ही'],
};

const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const unitRupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 6 });
const quantities = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 6 });
const percent = new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 1 });

async function api(path, token, data, method = 'POST') {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  const options = { headers };
  if (data !== undefined) {
    headers['Content-Type'] = 'application/json';
    options.method = method;
    options.body = JSON.stringify(data);
  }
  const response = await fetch(`/api/${path}`, options);
  const result = await response.json();
  if (!response.ok) {
    const detail = typeof result.detail === 'string' ? result.detail
      : result.detail?.[0]?.msg?.replace(/^Value error, /, '') || 'Check the details and try again.';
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

const categories = [
  { id: 'government_bond', name: 'Government bonds', color: '#116247', icon: 'bank' },
  { id: 'corporate_bond', name: 'Corporate bonds', color: '#75a98e', icon: 'bank' },
  { id: 'equity', name: 'Equity', color: '#b7cc72', icon: 'trend' },
  { id: 'commodity', name: 'Commodities', color: '#dfae58', icon: 'commodity' },
  { id: 'mutual_fund', name: 'Mutual funds', color: '#9b81b2', icon: 'trend' },
];

const groups = [
  { name: 'Bonds', categories: ['government_bond', 'corporate_bond'] },
  { name: 'Equity', categories: ['equity'] },
  { name: 'Commodities', categories: ['commodity'] },
  { name: 'Mutual funds', categories: ['mutual_fund'] },
];

const icons = {
  logo: <><path d="M3 11h3l2-5 4 12 3-9 2 2h4" /><path d="M3 16h1m16 0h1" /></>,
  mic: <><rect x="9" y="3" width="6" height="12" rx="3" /><path d="M5 11v1a7 7 0 0 0 14 0v-1m-7 8v3m-3 0h6" /></>,
  stop: <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />,
  bank: <><path d="m3 9 9-5 9 5H3Zm2 11h14M7 10v7m5-7v7m5-7v7" /></>,
  trend: <path d="m3 17 6-6 4 4 7-8m-5 0h5v5" />,
  commodity: <><path d="m12 3 8 5v8l-8 5-8-5V8l8-5Zm-8 5 8 5 8-5m-8 5v8" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  arrow: <path d="M5 12h14m-6-6 6 6-6 6" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  check: <path d="m5 12 4 4L19 6" />,
};

function Icon({ name, size = 20 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{icons[name]}</svg>;
}

function formatCost(paise) {
  return rupees.format(paise / 100);
}

function formatQuantity(holding) {
  return [quantities.format(holding.units), holding.quantity_unit].filter(Boolean).join(' ');
}

function PortfolioSummary({ holdings, loading }) {
  const position = holdings.reduce((total, holding) => total + holding.cost_paise, 0);
  const allocation = categories.map(category => ({
    ...category,
    cost: holdings.reduce((total, holding) => holding.category === category.id ? total + holding.cost_paise : total, 0),
  }));
  let before = 0;
  const wedges = allocation.filter(({ cost }) => cost > 0).map(({ cost, color }) => {
    const start = before;
    before += cost;
    return `${color} ${start / position * 100}% ${before / position * 100}%`;
  });

  return <section className="panel portfolio-summary" aria-labelledby="summary-title">
    <div className="summary-heading">
      <div>
        <h2 id="summary-title">Portfolio summary</h2>
        <p className="muted">Based on recorded purchase costs</p>
      </div>
      <span className="summary-icon"><Icon name="trend" /></span>
    </div>
    <div className="position">
      <span>Total invested</span>
      <strong>{loading ? '…' : formatCost(position)}</strong>
      <span>{loading ? 'Loading holdings…' : `${holdings.length} ${holdings.length === 1 ? 'holding' : 'holdings'}`}</span>
    </div>
    <div className="allocation">
      <div className="donut" aria-hidden="true" style={wedges.length ? {
        background: wedges.length === 1 ? wedges[0].split(' ')[0] : `conic-gradient(${wedges.join(', ')})`,
      } : undefined}>
        <div><strong>{loading ? '—' : wedges.length}</strong><span>Categories</span></div>
      </div>
      <ul className="legend" aria-label="Asset allocation by purchase cost">
        {allocation.map(({ id, cost, name, color }) => <li key={id}>
          <i style={{ background: color }} aria-hidden="true" />
          <span>{name}</span>
          <strong>{loading ? '—' : percent.format(position ? cost / position : 0)}</strong>
        </li>)}
      </ul>
    </div>
  </section>;
}

function Holdings({ holdings, loading, editHolding }) {
  const [filter, setFilter] = useState('All holdings');
  const selected = filter === 'All holdings' ? groups : groups.filter(group => group.name === filter);
  return <section className="panel holdings" aria-labelledby="holdings-title">
    <div className="holdings-heading">
      <h2 id="holdings-title">Holdings</h2>
      <div className="filters" role="group" aria-label="Filter holdings">
        {['All holdings', ...groups.map(group => group.name)].map(name => <button type="button" key={name}
          aria-pressed={filter === name} onClick={() => setFilter(name)}>{name}</button>)}
      </div>
    </div>
    {loading ? <p className="empty-group">Loading holdings…</p> : selected.flatMap(group => categories
      .filter(category => group.categories.includes(category.id))
      .map(({ id, name, color, icon }) => {
        const items = holdings.filter(holding => holding.category === id);
        return <section className="holding-group" key={id} aria-label={name}>
          <h3><span style={{ color }}><Icon name={icon} size={18} /></span>{name}<small>{items.length}</small></h3>
          {items.length ? <div className="table-wrap"><table aria-label={name}>
            <thead><tr><th scope="col">Instrument</th><th scope="col">Quantity</th><th scope="col">Purchase date</th><th scope="col">Total paid</th></tr></thead>
            <tbody>{items.map(holding => <tr key={holding.id}>
              <th scope="row">
                {holding.name}<small>{holding.instrument || 'Instrument match pending'}</small>
                <button className="holding-details-button" type="button" aria-label={`Details for ${holding.name}`}
                  onClick={() => editHolding(holding)}>Details</button>
              </th>
              <td>{formatQuantity(holding)}</td>
              <td>{holding.purchase_date}</td><td>{formatCost(holding.cost_paise)}</td>
            </tr>)}</tbody>
          </table></div> : <p className="empty-group">No positions recorded.</p>}
        </section>;
      }))}
  </section>;
}

function detailKeys(config, category, commodityType) {
  return [
    ...(config.detail_fields[category] ?? []),
    ...(config.commodity_details[commodityType] ?? []),
    ...config.common_details,
  ];
}

function DetailFields({ config, fields, values, change }) {
  return <div className="detail-fields">{fields.map(field => {
    const { label, type, choices } = config.detail_schema[field];
    return <label key={field}>{label}
      {choices ? <select name={field} value={values[field] ?? ''} onChange={change}>
        <option value="">Choose if known</option>
        {Object.entries(choices).map(([value, caption]) => <option key={value} value={value}>{caption}</option>)}
      </select> : <input name={field} type={type} step={type === 'number' ? 'any' : undefined}
        maxLength={type === 'text' ? 160 : undefined} value={values[field] ?? ''} onChange={change} />}
    </label>;
  })}</div>;
}

function scaledQuantity(value) {
  if (!/^(?:\d+(?:\.\d{0,6})?|\.\d{1,6})$/.test(value)) return 0n;
  const [whole, fraction = ''] = value.split('.');
  return BigInt((whole || '0') + fraction.padEnd(6, '0'));
}

function PurchaseForm({ config, draft, preview, change, prepare, confirm, disabled }) {
  const category = draft.category;
  const commodity = category === 'commodity';
  const fractional = category === 'mutual_fund' || (commodity && draft.commodity_type !== 'futures');
  const quantityLabel = {
    government_bond: 'Bonds', corporate_bond: 'Bonds', equity: 'Shares', mutual_fund: 'Fund units',
  }[category] || 'Quantity';
  const priceUnit = draft.quantity_unit || {
    government_bond: 'bond', corporate_bond: 'bond', equity: 'share',
  }[category] || 'unit';
  const totalPaise = (scaledQuantity(draft.units) * scaledQuantity(draft.unit_price) + 5_000_000_000n) / 10_000_000_000n;
  const nameLabel = {
    government_bond: 'Issuer or bond description', corporate_bond: 'Issuer or bond name',
    equity: 'Company or security name', commodity: 'Commodity name', mutual_fund: 'Fund or scheme name',
  }[category];
  return <form className="purchase-form" onSubmit={prepare}>
    <h3>Purchase details</h3>
    <fieldset disabled={disabled}>
      <label>Asset type
        <select name="category" value={category} onChange={change} required>
          <option value="">Choose an asset type</option>
          {Object.entries(config.asset_types).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      {nameLabel && <label>{nameLabel}
        <input name="name" value={draft.instrument ? config.catalog[draft.instrument] : draft.name}
          onChange={change} maxLength={120} required />
      </label>}
      {commodity && <div className="fields">
        <label>Holding type
          <select name="commodity_type" value={draft.commodity_type} onChange={change} required>
            <option value="">Choose a type</option>
            <option value="physical">Physical</option><option value="etf">ETF</option><option value="futures">Futures</option>
          </select>
        </label>
        <label>Quantity unit
          <select name="quantity_unit" value={draft.quantity_unit} onChange={change} required>
            <option value="">Choose a unit</option>
            {(config.commodity_units[draft.commodity_type] ?? []).map(unit => <option key={unit}>{unit}</option>)}
          </select>
        </label>
      </div>}
      <div className="fields">
        <label>{quantityLabel}<input name="units" type="number" min={fractional ? '0.000001' : '1'}
          max="1000000" step={fractional ? '0.000001' : '1'} value={draft.units} onChange={change} required /></label>
        <label>Purchase date<input name="purchase_date" type="date" value={draft.purchase_date} onChange={change} required /></label>
      </div>
      <p className="muted" id="price-help">Enter the total paid or the actual price paid per {priceUnit}.</p>
      <div className="fields purchase-prices" aria-describedby="price-help">
        <label>Price per {priceUnit} (₹)
          <input name="unit_price" type="number" min="0.000001" step="0.000001" value={draft.unit_price} onChange={change} />
        </label>
        <label>Total amount paid (₹)
          <input name="total_cost" type="number" min="0.01" step="0.01" value={draft.total_cost} onChange={change} required={!draft.unit_price} />
        </label>
      </div>
      {totalPaise > 0 && totalPaise <= 999_999_999_999n && <p className="purchase-total">
        <span>Calculated total</span><output>{formatCost(preview?.cost_paise ?? Number(totalPaise))}</output>
      </p>}
      {category && <details className="optional-details" open={preview && Object.keys(preview.details).length ? true : undefined}>
        <summary>Optional details</summary>
        <p className="muted">{config.identifier_help[category]}</p>
        <DetailFields config={config} fields={detailKeys(config, category, draft.commodity_type)} values={draft} change={change} />
      </details>}
    </fieldset>
    <div className="dialog-actions">
      {preview ? <button key="confirm" type="button" disabled={disabled} onClick={confirm}><Icon name="check" size={17} /> Confirm and save</button>
        : <button key="review" type="submit" disabled={disabled}>Review purchase <Icon name="arrow" size={16} /></button>}
    </div>
  </form>;
}

function PurchaseDialog({
  open, onDismiss, busy, voiceState, preview, messages, transcriptLanguage, showTranscript, setShowTranscript,
  error, voice, form,
}) {
  const labels = transcriptLabels[transcriptLanguage];
  const visibleMessages = showTranscript ? messages : [];
  const dialog = useRef(null);
  const title = useRef(null);
  const chat = useRef(null);
  useEffect(() => {
    if (open && !dialog.current.open) {
      dialog.current.showModal();
      title.current.focus();
    } else if (!open && dialog.current.open) {
      dialog.current.close();
    }
  }, [open]);
  useEffect(() => {
    if (preview) title.current.focus();
  }, [preview]);
  useEffect(() => {
    if (open) chat.current.scrollTop = chat.current.scrollHeight;
  }, [open, messages, showTranscript, preview]);

  return <dialog ref={dialog} className="purchase-dialog" aria-labelledby="purchase-title" onCancel={event => {
    event.preventDefault();
    if (!busy) onDismiss();
  }}>
    <div className="dialog-header">
      <div><span className="brand-icon"><Icon name="logo" size={19} /></span><h2 id="purchase-title" ref={title} tabIndex={-1}>{preview ? 'Confirm purchase' : 'Add a purchase'}</h2></div>
      <button className="icon-button" type="button" aria-label="Close purchase" disabled={busy} onClick={onDismiss}><Icon name="close" /></button>
    </div>
    <div className="dialog-body">
      <section className="purchase-chat" aria-label="Purchase chat">
        <h3>FinVoice chat</h3>
        <div className="chat-messages" ref={chat} aria-live="polite">
          {!visibleMessages.length && !preview && <p className="chat-message">{voice
            ? 'Tell me what you bought, when, how many, and the price.' : 'Enter your purchase details, then review them before saving.'}</p>}
          {visibleMessages.map(({ input, reply, inputLanguage, replyLanguage }, index) => {
            const investor = (transcriptLabels[inputLanguage] ?? transcriptLabels['en-IN'])[3];
            return <React.Fragment key={index}>
              {input && <p className="chat-message" lang={inputLanguage}><strong>{investor}</strong> {input}</p>}
              {reply && <p className="chat-message" lang={replyLanguage}><strong>FinVoice</strong> {reply}</p>}
            </React.Fragment>;
          })}
          {preview && <p className="chat-message">
            {preview.unit_price && <><strong>{formatQuantity(preview)} × {unitRupees.format(preview.unit_price)} = {formatCost(preview.cost_paise)}</strong><br /></>}
            Confirming will add <strong>{formatCost(preview.cost_paise)}</strong> to your recorded investment in {preview.name}.
          </p>}
        </div>
        {voice && <div className="chat-controls">{voice}</div>}
        {voiceState && <p className="muted" role="status">{voiceState === 'connecting'
          ? 'Connecting microphone…' : 'Mic is on. You can speak at any time.'}</p>}
        {labels && <fieldset className="transcript-choice" lang={transcriptLanguage}>
          <legend>{labels[0]}</legend>
          <div>
            <button className="secondary" type="button" aria-pressed={showTranscript === true}
              onClick={() => setShowTranscript(true)}>{labels[1]}</button>
            <button className="secondary" type="button" aria-pressed={showTranscript === false}
              onClick={() => setShowTranscript(false)}>{labels[2]}</button>
          </div>
        </fieldset>}
        {busy && <p className="muted" role="status">Working…</p>}
      </section>
      {form}
      {error && <p className="error dialog-error" role="alert">{error}</p>}
    </div>
  </dialog>;
}

function HoldingDetailsDialog({ config, holding, token, dismiss, onSave }) {
  const dialog = useRef(null);
  const [changes, setChanges] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { dialog.current.showModal(); }, []);

  function change(event) {
    const { name, value } = event.target;
    setChanges(previous => ({ ...previous, [name]: value }));
    setError('');
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      onSave(await api(`holdings/${holding.id}/details`, token, changes, 'PATCH'));
    } catch (failure) {
      setError(failure.message);
      setBusy(false);
    }
  }

  return <dialog className="purchase-dialog holding-details-dialog" ref={dialog}
    aria-labelledby="holding-details-title" onCancel={event => {
      event.preventDefault();
      if (!busy) dismiss();
    }}>
    <div className="dialog-header">
      <h2 id="holding-details-title">Details for {holding.name}</h2>
      <button className="icon-button" type="button" aria-label="Close holding details" onClick={dismiss} disabled={busy}>
        <Icon name="close" />
      </button>
    </div>
    <form className="holding-details-form" onSubmit={save}>
      <p className="muted">{config.identifier_help[holding.category]}</p>
      <fieldset disabled={busy}>
        <DetailFields config={config} fields={detailKeys(config, holding.category, holding.commodity_type)}
          values={{ ...holding.details, ...changes }} change={change} />
      </fieldset>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="dialog-actions">
        <button disabled={busy || !Object.keys(changes).length}>Save details</button>
      </div>
    </form>
  </dialog>;
}

function Workspace({ config, token }) {
  const [draft, setDraft] = useState(emptyDraft);
  const [holdings, setHoldings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [holdingsError, setHoldingsError] = useState('');
  const [preview, setPreview] = useState(null);
  const [editingHolding, setEditingHolding] = useState(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [language, setLanguage] = useState('auto');
  const [voiceState, setVoiceState] = useState('');
  const [spokenLanguage, setSpokenLanguage] = useState(null);
  const [showTranscript, setShowTranscript] = useState(null);
  const [messages, setMessages] = useState([]);
  const [unclassifiedAmount, setUnclassifiedAmount] = useState('');
  const stopVoice = useRef(null);

  useEffect(() => {
    let active = true;
    api('holdings', token).then(items => {
      if (active) setHoldings(previous => [...previous, ...items.filter(item => !previous.some(saved => saved.id === item.id))]);
    }).catch(failure => { if (active) setHoldingsError(failure.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  useEffect(() => () => stopVoice.current?.(), []);

  function endVoice() {
    stopVoice.current?.();
    stopVoice.current = null;
    setVoiceState('');
  }

  function change(event) {
    endVoice();
    const { name, value } = event.target;
    const priceField = name === 'total_cost' || name === 'unit_price';
    setDraft(previous => {
      const updated = { ...previous, [name]: value };
      if (priceField && value) updated[name === 'total_cost' ? 'unit_price' : 'total_cost'] = '';
      if (name === 'name') updated.instrument = '';
      if (name === 'category') {
        updated.instrument = '';
        updated.name = '';
        updated.commodity_type = '';
        updated.quantity_unit = '';
        for (const field of Object.keys(config.detail_schema)) {
          if (!config.common_details.includes(field)) delete updated[field];
        }
      } else if (name === 'commodity_type') {
        updated.quantity_unit = config.commodity_units[value]?.length === 1 ? config.commodity_units[value][0] : '';
        for (const field of config.commodity_details[previous.commodity_type] ?? []) delete updated[field];
      }
      return updated;
    });
    if (priceField) setUnclassifiedAmount('');
    setPreview(null);
    setError('');
  }

  function beginVoice() {
    setOpen(true);
    if (!config.voice || stopVoice.current) return;
    setPreview(null);
    setError('');
    setStatus('');
    setVoiceState('connecting');

    let detected = spokenLanguage;
    stopVoice.current = startVoiceSession({
      token, language, draft: { ...draft, unclassified_amount: unclassifiedAmount }, show_transcript: showTranscript,
    }, event => {
      switch (event.type) {
        case 'ready':
          setVoiceState('listening');
          break;
        case 'language':
          detected = event.language;
          setSpokenLanguage(detected);
          break;
        case 'fields': {
          const { unclassified_amount, ...fields } = event.fields;
          setDraft(previous => ({ ...previous, ...fields }));
          if (unclassified_amount !== undefined) setUnclassifiedAmount(unclassified_amount);
          break;
        }
        case 'preference':
          setShowTranscript(event.show);
          break;
        case 'turn':
          if (event.input || event.reply) {
            const message = {
              input: event.input, reply: event.reply,
              inputLanguage: detected, replyLanguage: language === 'auto' ? detected : language,
            };
            setMessages(previous => [...previous, message]);
          }
          break;
        case 'closed':
          endVoice();
          setError(event.message);
          break;
      }
    });
  }

  async function reviewPurchase(values) {
    const purchase = Object.fromEntries(Object.keys(emptyDraft).filter(key => values[key]).map(key => [key, values[key]]));
    const details = Object.fromEntries(detailKeys(config, values.category, values.commodity_type)
      .filter(key => values[key]).map(key => [key, values[key]]));
    setPreview(await api('drafts', token, { ...purchase, details }));
  }

  async function prepare(event) {
    event.preventDefault();
    if (preview) return;
    endVoice();
    setBusy(true);
    setError('');
    setStatus('');
    try {
      await reviewPurchase(draft);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function dismiss() {
    endVoice();
    setOpen(false);
    setDraft(emptyDraft);
    setUnclassifiedAmount('');
    setPreview(null);
    setSpokenLanguage(null);
    setShowTranscript(null);
    setMessages([]);
    setError('');
  }

  async function confirm() {
    setBusy(true);
    setError('');
    try {
      const saved = await api(`drafts/${preview.id}/confirm`, token, {});
      setHoldings(previous => [saved, ...previous.filter(holding => holding.id !== saved.id)]);
      dismiss();
      setStatus(`${saved.name} added to your portfolio.`);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  const toggleVoice = voiceState ? endVoice : beginVoice;
  const voiceButton = config.voice && <button type="button" disabled={busy} onClick={toggleVoice}>
    <Icon name={voiceState ? 'stop' : 'mic'} size={18} />{voiceState ? 'Turn mic off' : 'Start voice chat'}
  </button>;

  return <div className="workspace">
    <div className="page-heading"><h1>Your portfolio</h1><p>Track your holdings and record new purchases.</p></div>
    <div className="overview">
      <PortfolioSummary holdings={holdings} loading={loading} />
      <section className="voice-panel" aria-labelledby="voice-title">
        <h2 id="voice-title">Add by voice</h2>
        <p>{config.voice ? 'Say what you bought, how many units, when, and what you paid.' : 'Voice recording is available in Google Cloud mode.'}</p>
        <button type="button" className={`mic-button ${voiceState ? 'recording' : ''}`} disabled={busy}
          aria-label={voiceState ? 'Turn mic off' : config.voice ? 'Start voice chat' : 'Open manual purchase entry'} onClick={toggleVoice}>
          <Icon name={voiceState ? 'stop' : 'mic'} size={38} />
        </button>
        <span className="mic-label" role="status">{voiceState === 'connecting' ? 'Connecting…'
          : voiceState ? 'Mic on' : config.voice ? 'Tap to speak' : 'Local demo'}</span>
        <div className="voice-options">
          {config.voice && <select aria-label="Voice language" value={language} disabled={busy || Boolean(voiceState)} onChange={event => setLanguage(event.target.value)}>
            <option value="auto">Detect language</option>
            {Object.entries(config.languages).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select>}
          <button className="manual-button" type="button" disabled={busy || Boolean(voiceState)} onClick={() => setOpen(true)}><Icon name="plus" size={16} /> Enter manually</button>
        </div>
      </section>
    </div>
    {!open && error && <p className="error" role="alert">{error}</p>}
    {holdingsError && <p className="error" role="alert">Couldn’t load holdings. {holdingsError}</p>}
    {status && <p className="success" role="status"><Icon name="check" size={18} />{status}</p>}
    <Holdings holdings={holdings} loading={loading} editHolding={setEditingHolding} />
    {editingHolding && <HoldingDetailsDialog config={config} holding={editingHolding} token={token}
      dismiss={() => setEditingHolding(null)} onSave={saved => {
        setHoldings(previous => previous.map(holding => holding.id === saved.id ? saved : holding));
        setEditingHolding(null);
        setStatus(`Details saved for ${saved.name}.`);
      }} />}
    <PurchaseDialog open={open} onDismiss={dismiss} busy={busy} voiceState={voiceState} preview={preview}
      messages={messages} transcriptLanguage={spokenLanguage && (language === 'auto' ? spokenLanguage : language)}
      showTranscript={showTranscript}
      setShowTranscript={setShowTranscript} error={error} voice={voiceButton}
      form={<PurchaseForm config={config} draft={draft} preview={preview} change={change} prepare={prepare}
        confirm={confirm} disabled={busy} />} />
  </div>;
}

function App() {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState('');
  const [token, setToken] = useState('');
  useEffect(() => { api('config').then(setConfig).catch(failure => setError(failure.message)); }, []);

  return <>
    <header><div className="header-inner">
      <span className="brand"><span className="brand-icon"><Icon name="logo" size={21} /></span>FinVoice</span>
      {token && <button className="secondary" onClick={() => setToken('')}>Sign out</button>}
    </div></header>
    <main>
      {error ? <p role="alert">Couldn’t load FinVoice. {error}</p> : !config ? <p role="status">Loading FinVoice…</p>
        : config.mode === 'gcp' && !token ? <SignIn apiKey={config.firebase_key} onSignIn={setToken} />
          : <Workspace config={config} token={token} />}
    </main>
  </>;
}

createRoot(document.getElementById('root')).render(<App />);
