import React, { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { startVoiceSession } from './audio';
import { AnalysisCard } from './analysis';
import { createLocale, english, languages } from './localization';
import { MarketPanel } from './market';
import './style.css';

const emptyDraft = {
  category: '', instrument: '', commodity_type: '', quantity_unit: '',
  units: '', purchase_date: '', total_cost: '', unit_price: '',
};
const LocaleContext = createContext(null);
const useLocale = () => useContext(LocaleContext);
const pages = { '/': 'Overview', '/holdings': 'Holdings', '/market-analysis': 'Market analysis' };

function currentPage() {
  const path = window.location.pathname.replace(/\/$/, '') || '/';
  return Object.hasOwn(pages, path) ? path : '/';
}

function PageLink({ href, navigate, className, current, children }) {
  return <a href={href} className={className} aria-current={current ? 'page' : undefined} onClick={event => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(href);
  }}>{children}</a>;
}

function savedLanguage() {
  try {
    const language = localStorage.getItem('finvoice.language');
    if (Object.hasOwn(languages, language)) return language;
  } catch {
    // The selector still works when browser storage is disabled.
  }
  return english;
}

async function api(path, token, data, method = 'POST', language = english) {
  const headers = { 'X-FinVoice-Language': language };
  if (token) headers.Authorization = 'Bearer ' + token;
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
  const { t, errorText } = useLocale();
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
    <h1>{t('Sign in to FinVoice')}</h1>
    <form onSubmit={signIn}>
      <label>{t('Email')}<input name="email" type="email" autoComplete="username" required /></label>
      <label>{t('Password')}<input name="password" type="password" autoComplete="current-password" required /></label>
      <button disabled={busy}>{t(busy ? 'Signing in…' : 'Sign in')}</button>
      {error && <p role="alert">{errorText(error)}</p>}
    </form>
  </section>;
}

const categories = [
  { id: 'government_bond', name: 'Government bonds', color: '#6139b4', icon: 'bank' },
  { id: 'corporate_bond', name: 'Corporate bonds', color: '#9764d5', icon: 'bank' },
  { id: 'equity', name: 'Equity', color: '#5374c0', icon: 'trend' },
  { id: 'commodity', name: 'Commodities', color: '#a7641c', icon: 'commodity' },
  { id: 'mutual_fund', name: 'Mutual funds', color: '#a34285', icon: 'trend' },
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

function PortfolioSummary({ holdings, loading }) {
  const { t, formatCost, formatDate, number, percent } = useLocale();
  const position = holdings.reduce((total, holding) => total + holding.cost_paise, 0);
  const valued = holdings.filter(holding => holding.valuation?.value_paise != null);
  const marketValue = valued.reduce((total, holding) => total + holding.valuation.value_paise, 0);
  const gain = valued.reduce((total, holding) => total + holding.valuation.gain_paise, 0);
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
        <h2 id="summary-title">{t('Portfolio summary')}</h2>
        <p className="muted">{t('Based on recorded purchase costs')}</p>
      </div>
      <span className="summary-icon"><Icon name="trend" /></span>
    </div>
    <div className="position">
      <span>{t('Total invested')}</span>
      <strong>{loading ? '…' : formatCost(position)}</strong>
      <span>{loading ? t('Loading holdings…')
        : t(holdings.length === 1 ? '{count} holding' : '{count} holdings', { count: number(holdings.length) })}</span>
    </div>
    {!loading && holdings.length > 0 && <div className="summary-market">
      <dl className="market-marks">
        <div><dt>{t('Estimated market value')}</dt><dd>{valued.length ? formatCost(marketValue) : '—'}</dd></div>
        <div><dt>{t('Estimated price P&L')}</dt><dd>{valued.length ? formatCost(gain) : '—'}</dd></div>
      </dl>
      <p className="muted">{valued.length
        ? t('Demo prices as of {date} · {priced} of {total} holdings valued', {
          date: formatDate(valued[0].valuation.date), priced: number(valued.length), total: number(holdings.length),
        })
        : t('No holdings have a usable demo price.')}</p>
    </div>}
    <div className="allocation">
      <div className="donut" aria-hidden="true" style={wedges.length ? {
        background: wedges.length === 1 ? wedges[0].split(' ')[0] : `conic-gradient(${wedges.join(', ')})`,
      } : undefined}>
        <div><strong>{loading ? '—' : number(wedges.length)}</strong><span>{t('Categories')}</span></div>
      </div>
      <ul className="legend" aria-label={t('Asset allocation by purchase cost')}>
        {allocation.map(({ id, cost, name, color }) => <li key={id}>
          <i style={{ background: color }} aria-hidden="true" />
          <span>{t(name)}</span>
          <strong>{loading ? '—' : percent(position ? cost / position : 0)}</strong>
        </li>)}
      </ul>
    </div>
  </section>;
}

function Holdings({ holdings, loading, editHolding, compact, actions, navigate }) {
  const { t, formatCost, formatQuantity, formatDate, number, instrumentName } = useLocale();
  const [filter, setFilter] = useState('All holdings');
  const shown = compact || filter === 'All holdings' ? categories
    : categories.filter(category => groups.find(group => group.name === filter)?.categories.includes(category.id));
  return <section className="panel holdings" aria-labelledby="holdings-title">
    <div className="holdings-heading">
      <div><h2 id="holdings-title">{t('Holdings')}</h2>
        {compact && <p className="muted">{t('Top 3 per category by purchase cost')}</p>}</div>
      {actions && <div className="section-actions">{actions}</div>}
    </div>
    {!compact && <div className="filters" role="group" aria-label={t('Filter holdings')}>
        {['All holdings', ...groups.map(group => group.name)].map(name => <button type="button" key={name}
          aria-pressed={filter === name} onClick={() => setFilter(name)}>{t(name)}</button>)}
      </div>}
    {loading ? <p className="empty-group">{t('Loading holdings…')}</p> : shown.map(({ id, name, color, icon }) => {
        const items = holdings.filter(holding => holding.category === id);
        return <section className="holding-group" key={id} aria-label={t(name)}>
          <h3><span style={{ color }}><Icon name={icon} size={18} /></span>{t(name)}<small>{number(items.length)}</small></h3>
          {items.length === 0 ? <p className="empty-group">{t('No positions recorded.')}</p>
            : compact ? <ul className="holding-preview-list">
              {items.sort((left, right) => right.cost_paise - left.cost_paise).slice(0, 3).map(holding => <li key={holding.id}>
                <button type="button" onClick={() => editHolding(holding)}>{instrumentName(holding)}</button>
                <span>{formatCost(holding.cost_paise)}</span>
              </li>)}
            </ul> : <div className="table-wrap"><table aria-label={t(name)}>
            <thead><tr><th scope="col">{t('Instrument')}</th><th scope="col">{t('Quantity')}</th><th scope="col">{t('Purchase date')}</th><th scope="col">{t('Total paid')}</th><th scope="col">{t('Demo value')}</th></tr></thead>
            <tbody>{items.map(holding => <tr key={holding.id}>
              <th scope="row">
                {instrumentName(holding)}<small>{holding.valuation?.instrument_id || holding.instrument || t('Instrument match pending')}</small>
                <button className="holding-details-button" type="button" aria-label={t('Details for {name}', { name: instrumentName(holding) })}
                  onClick={() => editHolding(holding)}>{t('Details')}</button>
              </th>
              <td>{formatQuantity(holding)}</td>
              <td><time dateTime={holding.purchase_date}>{formatDate(holding.purchase_date)}</time></td>
              <td>{formatCost(holding.cost_paise)}</td>
              <td>{holding.valuation?.value_paise != null ? formatCost(holding.valuation.value_paise) : '—'}</td>
            </tr>)}</tbody>
          </table></div>}
        </section>;
      })}
    {compact && <PageLink className="section-link" href="/holdings" navigate={navigate}>{t('View all holdings')} <Icon name="arrow" size={15} /></PageLink>}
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
  const { t } = useLocale();
  return <div className="detail-fields">{fields.map(field => {
    const { label, type, choices } = config.detail_schema[field];
    return <label key={field}>{t(label)}
      {choices ? <select name={field} value={values[field] ?? ''} onChange={change}>
        <option value="">{t('Choose if known')}</option>
        {Object.entries(choices).map(([value, caption]) => <option key={value} value={value}>{t(caption)}</option>)}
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

function purchaseDetailKeys(config, category, commodityType) {
  return detailKeys(config, category, commodityType).filter(field => !['isin', 'ticker', 'exchange'].includes(field));
}

function InstrumentPicker({ instruments, selected, selectInstrument }) {
  const { t } = useLocale();
  const id = useId();
  const input = useRef(null);
  const [search, setSearch] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const query = search.trim().toLowerCase();
  const matches = instruments.filter(item => [item.name, item.symbol, item.isin]
    .some(value => value?.toLowerCase().includes(query)));
  const activeId = open && active >= 0 && matches[active] ? `${id}-${matches[active].id}` : undefined;

  useEffect(() => {
    input.current.setCustomValidity(!selected && search ? t('Choose a catalogue instrument') : '');
  }, [search, selected, t]);
  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView({ block: 'nearest' });
  }, [activeId]);

  function pick(item) {
    selectInstrument(item.id);
    setSearch('');
    setActive(-1);
    setOpen(false);
  }

  function navigateOptions(event) {
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      setOpen(false);
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      setOpen(true);
      setActive(previous => event.key === 'ArrowDown' ? Math.min(matches.length - 1, previous + 1)
        : previous < 0 ? matches.length - 1 : Math.max(0, previous - 1));
    } else if (event.key === 'Enter' && open) {
      event.preventDefault();
      if (matches[active]) pick(matches[active]);
    }
  }

  return <div className="instrument-picker">
    <label htmlFor={`${id}-input`}>{t('Instrument')}</label>
    <input ref={input} id={`${id}-input`} role="combobox" aria-autocomplete="list" aria-expanded={open}
      aria-controls={`${id}-options`} aria-activedescendant={activeId} autoComplete="off" required
      placeholder={t('Search by name, symbol or ISIN')} value={selected?.name ?? search}
      onFocus={() => setOpen(true)} onClick={() => setOpen(true)} onBlur={() => { setOpen(false); setActive(-1); }}
      onChange={event => {
        setSearch(event.target.value);
        if (selected) selectInstrument('');
        setOpen(true);
        setActive(0);
      }} onKeyDown={navigateOptions} />
    <div className="instrument-suggestions" hidden={!open}>
      <ul id={`${id}-options`} role="listbox" aria-label={t('Catalogue instruments')}>
        {matches.map((item, index) => <li key={item.id} id={`${id}-${item.id}`} role="option"
          aria-selected={index === active} onMouseDown={event => event.preventDefault()} onClick={() => pick(item)}>
          <strong>{item.name}</strong><small>{[item.symbol, item.isin].filter(Boolean).join(' · ')}</small>
        </li>)}
      </ul>
      {!matches.length && <p role="status">{t('No catalogue matches.')}</p>}
    </div>
  </div>;
}

function PurchaseForm({ config, draft, preview, change, selectInstrument, prepare, confirm, disabled, manual }) {
  const { t, formatCost } = useLocale();
  const category = draft.category;
  const commodity = category === 'commodity';
  const activeInstrument = config.purchase_instruments.find(item => item.id === draft.instrument);
  const types = [...new Set(config.purchase_instruments.map(item => item.category))];
  const instruments = config.purchase_instruments.filter(item => item.category === category);
  const quantityLabel = {
    government_bond: 'Bonds', corporate_bond: 'Bonds', equity: 'Shares',
  }[category] || 'Quantity';
  const priceUnit = t(draft.quantity_unit || {
    government_bond: 'bond', corporate_bond: 'bond', equity: 'share',
  }[category] || 'unit');
  const totalPaise = (scaledQuantity(draft.units) * scaledQuantity(draft.unit_price) + 5_000_000_000n) / 10_000_000_000n;
  return <form className="purchase-form" onSubmit={prepare}>
    {!manual && <h3>{t('Purchase details')}</h3>}
    <fieldset disabled={disabled}>
      <label>{t('Asset type')}
        <select name="category" value={category} onChange={change} required>
          <option value="">{t('Choose an asset type')}</option>
          {types.map(id => <option key={id} value={id}>{t(config.asset_types[id])}</option>)}
        </select>
      </label>
      {category && <InstrumentPicker key={category} instruments={instruments} selected={activeInstrument} selectInstrument={selectInstrument} />}
      {commodity && activeInstrument && <label>{t('Quantity unit')}
          <select name="quantity_unit" value={draft.quantity_unit} onChange={change} required>
            <option value="">{t('Choose a unit')}</option>
            {activeInstrument.quantity_units.map(unit => <option key={unit} value={unit}>{t(unit)}</option>)}
          </select>
      </label>}
      <div className="fields">
        <label>{t(quantityLabel)}<input name="units" type="number" min={commodity ? '0.000001' : '1'}
          max="1000000" step={commodity ? '0.000001' : '1'} value={draft.units} onChange={change} required /></label>
        <label>{t('Purchase date')}<input name="purchase_date" type="date" value={draft.purchase_date} onChange={change} required /></label>
      </div>
      <p className="muted" id="price-help">{t('Enter the total paid or the actual price paid per {unit}.', { unit: priceUnit })}</p>
      <div className="fields purchase-prices" aria-describedby="price-help">
        <label>{t('Price per {unit} (₹)', { unit: priceUnit })}
          <input name="unit_price" type="number" min="0.000001" step="0.000001" value={draft.unit_price} onChange={change} />
        </label>
        <label>{t('Total amount paid (₹)')}
          <input name="total_cost" type="number" min="0.01" step="0.01" value={draft.total_cost} onChange={change} required={!draft.unit_price} />
        </label>
      </div>
      {totalPaise > 0 && totalPaise <= 999_999_999_999n && <p className="purchase-total">
        <span>{t('Calculated total')}</span><output>{formatCost(preview?.cost_paise ?? Number(totalPaise))}</output>
      </p>}
      {category && <details className="optional-details" open={preview && Object.keys(preview.details).length ? true : undefined}>
        <summary>{t('Optional details')}</summary>
        <DetailFields config={config} fields={purchaseDetailKeys(config, category, draft.commodity_type)}
          values={preview ? { ...preview.details, ...preview.display } : draft} change={change} />
      </details>}
    </fieldset>
    <div className="dialog-actions">
      {preview ? <button key="confirm" type="button" disabled={disabled} onClick={confirm}><Icon name="check" size={17} /> {t('Confirm and save')}</button>
        : <button key="review" type="submit" disabled={disabled}>{t('Review purchase')} <Icon name="arrow" size={16} /></button>}
    </div>
  </form>;
}

function VoiceControl({ available, voiceState, busy, toggle, waveform }) {
  const { t } = useLocale();
  const statusId = useId();
  const active = Boolean(voiceState);
  const status = {
    connecting: 'Connecting microphone…',
    listening: 'Mic is on. You can speak at any time.',
    speaking: 'FinVoice is speaking…',
    checking: 'Checking your request…',
  }[voiceState] || 'Tap to speak';
  return <div className="voice-control">
    <button type="button" className={`mic-button ${voiceState}`} disabled={busy || !available}
      aria-label={t(active ? 'Turn mic off' : 'Start voice chat')} aria-describedby={statusId} onClick={toggle}>
      <Icon name={active ? 'stop' : 'mic'} size={38} />
    </button>
    {available && <div ref={waveform} className="voice-waveform" aria-hidden="true">
      {Array.from({ length: 11 }, (_, index) => <i key={index} />)}
    </div>}
    <span id={statusId} className="mic-label" role="status">{t(available ? status : 'Voice recording is available in Google Cloud mode.')}</span>
  </div>;
}

function PurchaseReview({ preview }) {
  const { t, formatCost, formatUnitCost, formatQuantity, formatDate, instrumentName } = useLocale();
  return <div className="chat-message purchase-review">
    <dl className="preview-summary">
      <div><dt>{t('Quantity')}</dt><dd>{formatQuantity(preview)}</dd></div>
      <div><dt>{t('Purchase date')}</dt><dd><time dateTime={preview.purchase_date}>{formatDate(preview.purchase_date)}</time></dd></div>
      {preview.unit_price && <div><dt>{t('Total paid')}</dt>
        <dd>{formatQuantity(preview)} × {formatUnitCost(preview.unit_price)} = {formatCost(preview.cost_paise)}</dd></div>}
    </dl>
    <p>{t('Confirming will add {cost} to your recorded investment in {name}.', {
      cost: formatCost(preview.cost_paise), name: instrumentName(preview),
    })}</p>
    {preview.display_unavailable && <p className="muted">{t('Some text is shown in its saved language.')}</p>}
  </div>;
}

function ManualPurchaseDialog({ onDismiss, busy, preview, error, form }) {
  const { t } = useLocale();
  const dialog = useRef(null);
  const title = useRef(null);
  useEffect(() => {
    dialog.current.showModal();
    title.current.focus();
  }, []);
  useEffect(() => { if (preview) title.current.focus(); }, [preview]);

  return <dialog ref={dialog} className="purchase-dialog manual-entry-dialog" aria-labelledby="manual-entry-title"
    onCancel={event => { event.preventDefault(); if (!busy) onDismiss(); }}>
    <div className="dialog-header">
      <div><span className="brand-icon"><Icon name="plus" size={19} /></span>
        <h2 ref={title} id="manual-entry-title" tabIndex={-1}>{t(preview ? 'Confirm purchase' : 'Add a purchase')}</h2></div>
      <button className="icon-button" type="button" aria-label={t('Close purchase')} disabled={busy} onClick={onDismiss}><Icon name="close" /></button>
    </div>
    <div className="manual-entry-body">
      {preview && <PurchaseReview preview={preview} />}
      {form}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  </dialog>;
}

function PurchaseDialog({
  open, listeningOnly, voiceMode, onDismiss, busy, preview, messages, showTranscript, setShowTranscript,
  error, voice, voiceAvailable, form, purchaseOpen, purchaseMinimized, togglePurchase, intent, partial,
  awaitingReply, report, reportMinimized, toggleReport, notice,
}) {
  const locale = useLocale();
  const { t, language } = locale;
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
    if (open && chat.current) chat.current.scrollTop = chat.current.scrollHeight;
  }, [open, messages, showTranscript, preview, partial, awaitingReply, report, notice]);

  const dialogClass = ['purchase-dialog', voiceMode && 'voice-mode', listeningOnly && 'voice-listening'].filter(Boolean).join(' ');
  return <dialog ref={dialog} className={dialogClass} aria-labelledby="purchase-title" onCancel={event => {
    event.preventDefault();
    if (!busy) onDismiss();
  }}>
    <div className="dialog-header" hidden={listeningOnly}>
      <div><span className="brand-icon"><Icon name="logo" size={19} /></span><h2 id="purchase-title" ref={title} tabIndex={-1}>{t(preview ? 'Confirm purchase' : intent === 'purchase' ? 'Add a purchase' : 'FinVoice chat')}</h2></div>
      <button className="icon-button" type="button" aria-label={t('Close purchase')} disabled={busy} onClick={onDismiss}><Icon name="close" /></button>
    </div>
    <div className="voice-dialog-body">
      <section className="purchase-chat voice-conversation" aria-label={t('FinVoice chat')} hidden={listeningOnly}>
        <div className={preview ? 'chat-messages has-preview' : 'chat-messages'} ref={chat} aria-live="polite">
          {!visibleMessages.length && !preview && !awaitingReply && !partial.input && !partial.reply && <p className="chat-message">{t(voiceAvailable
            ? 'Ask about your portfolio or markets, or tell me what you bought.' : 'Enter your purchase details, then review them before saving.')}</p>}
          {visibleMessages.map(({ input, reply, inputLanguage }, index) => <React.Fragment key={index}>
              {input && <p className="chat-message voice-user"><strong>{t('You')}</strong> <span lang={inputLanguage}>{input}</span></p>}
              {reply && <p className="chat-message"><strong>FinVoice</strong> {reply}</p>}
            </React.Fragment>)}
          {showTranscript && partial.input && <p className="chat-message voice-user" aria-live="off"><strong>{t('You')}</strong> <span lang={partial.input_language}>{partial.input}</span></p>}
          {awaitingReply && <p className="chat-message voice-loading" role="status">
            <span className="voice-loading-dots" aria-hidden="true"><i /><i /><i /></span>{t('Checking your request…')}
          </p>}
          {showTranscript && partial.reply && <p className="chat-message" aria-live="off"><strong>FinVoice</strong> {partial.reply}</p>}
          {notice && <p className="chat-message" role="status">{notice}</p>}
          {preview && <PurchaseReview preview={preview} />}
        </div>
        {voiceAvailable && messages.length > 0 && <div className="voice-transcript-control" lang={language}>
          <button className="secondary" type="button" onClick={() => setShowTranscript(!showTranscript)}>
            {t(showTranscript ? 'Hide transcript' : 'Show transcript')}
          </button>
        </div>}
        {busy && <p className="muted" role="status">{t('Working…')}</p>}
      </section>
      {purchaseOpen && <section className="voice-purchase-sheet" aria-label={t('Purchase details')}>
        <div className="voice-sheet-header">
          <button type="button" className="secondary" aria-expanded={!purchaseMinimized}
            aria-controls="voice-purchase-form" onClick={togglePurchase}>{t(purchaseMinimized ? 'Restore purchase form' : 'Minimize purchase form')}</button>
        </div>
        <div id="voice-purchase-form" hidden={purchaseMinimized}>{form}</div>
      </section>}
      {!listeningOnly && report && <section className="voice-purchase-sheet voice-result-sheet" aria-label={t('Analysis details')}>
        <div className="voice-sheet-header voice-result-header">
          <strong>{t('Analysis details')}</strong>
          <button type="button" className="secondary" aria-expanded={!reportMinimized} aria-controls="voice-analysis-result"
            onClick={toggleReport}>{t(reportMinimized ? 'Show details' : 'Minimize details')}</button>
        </div>
        <div id="voice-analysis-result" hidden={reportMinimized}><AnalysisCard report={report} locale={locale} /></div>
      </section>}
      {error && <p className="error dialog-error" role="alert">{error}</p>}
      <div className="voice-toolbar">{voice}</div>
    </div>
  </dialog>;
}

function HoldingDetailsDialog({ config, holding, token, dismiss, onSave }) {
  const { t, language, errorText, instrumentName } = useLocale();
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
      onSave(await api(`holdings/${holding.id}/details`, token, changes, 'PATCH', language));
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
      <h2 id="holding-details-title">{t('Details for {name}', { name: instrumentName(holding) })}</h2>
      <button className="icon-button" type="button" aria-label={t('Close holding details')} onClick={dismiss} disabled={busy}>
        <Icon name="close" />
      </button>
    </div>
    <form className="holding-details-form" onSubmit={save}>
      <p className="muted">{t(config.identifier_help[holding.category])}</p>
      {holding.display_unavailable && <p className="muted">{t('Some text is shown in its saved language.')}</p>}
      {!config.voice && language !== english && <p className="muted">{t('Enter custom names and text in English in local mode.')}</p>}
      <fieldset disabled={busy}>
        <DetailFields config={config} fields={detailKeys(config, holding.category, holding.commodity_type)}
          values={{ ...holding.details, ...holding.display, ...changes }} change={change} />
      </fieldset>
      {error && <p className="error" role="alert">{errorText(error)}</p>}
      <div className="dialog-actions">
        <button disabled={busy || !Object.keys(changes).length}>{t('Save details')}</button>
      </div>
    </form>
  </dialog>;
}

function Workspace({ config, token, page, navigate }) {
  const locale = useLocale();
  const { t, language, errorText, instrumentName } = locale;
  const [draft, setDraft] = useState(emptyDraft);
  const [holdings, setHoldings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [holdingsError, setHoldingsError] = useState('');
  const [market, setMarket] = useState(null);
  const [marketError, setMarketError] = useState(false);
  const [preview, setPreview] = useState(null);
  const [editingHolding, setEditingHolding] = useState(null);
  const [open, setOpen] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState(null);
  const [voiceState, setVoiceState] = useState('');
  const [showTranscript, setShowTranscript] = useState(true);
  const [messages, setMessages] = useState([]);
  const [partial, setPartial] = useState({});
  const [awaitingReply, setAwaitingReply] = useState(false);
  const [report, setReport] = useState(null);
  const [reportMinimized, setReportMinimized] = useState(false);
  const [intent, setIntent] = useState('');
  const [purchaseOpen, setPurchaseOpen] = useState(false);
  const [purchaseMinimized, setPurchaseMinimized] = useState(false);
  const draftRef = useRef(emptyDraft);
  const voiceSession = useRef(null);
  const confirming = useRef(false);
  const currentIntent = useRef('');
  const panelWaveform = useRef(null);
  const dialogWaveform = useRef(null);
  const micSamples = useRef(Array(11).fill(0));
  const getMarket = useCallback((instrument = '') => api(`market${instrument ? `/${encodeURIComponent(instrument)}` : ''}`, token), [token]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setHoldings([]);
    setHoldingsError('');
    api('holdings', token, undefined, 'GET', language).then(items => {
      if (active) setHoldings(previous => [...previous, ...items.filter(item => !previous.some(saved => saved.id === item.id))]);
    }).catch(failure => { if (active) setHoldingsError(failure.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token, language]);

  useEffect(() => () => voiceSession.current?.stop(), []);

  useEffect(() => {
    let active = true;
    setMarketError(false);
    getMarket().then(data => { if (active) setMarket(data); })
      .catch(() => { if (active) setMarketError(true); });
    return () => { active = false; };
  }, [getMarket]);

  function drawMicLevel(level) {
    micSamples.current.shift();
    micSamples.current.push(Math.min(1, level * 6));
    for (const waveform of [panelWaveform.current, dialogWaveform.current]) {
      if (!waveform) continue;
      micSamples.current.forEach((sample, index) => {
        const shape = 1 - Math.abs(index - 5) * 0.11;
        waveform.children[index].style.setProperty('--level', 0.12 + sample * shape * 0.88);
      });
    }
  }

  function endVoice() {
    voiceSession.current?.stop();
    voiceSession.current = null;
    micSamples.current.fill(0);
    drawMicLevel(0);
    setVoiceState('');
    setPartial({});
    setAwaitingReply(false);
  }

  function changeIntent(next) {
    if (currentIntent.current === next) return;
    currentIntent.current = next;
    setIntent(next);
    if (next === 'purchase') {
      setPurchaseOpen(true);
      setPurchaseMinimized(false);
    } else if (next) {
      setPurchaseMinimized(true);
    }
  }

  function openManual() {
    setError('');
    setManualOpen(true);
  }

  function replaceDraft(next, sync = false) {
    draftRef.current = next;
    setDraft(next);
    if (sync) voiceSession.current?.updateDraft(next);
  }

  function changePurchaseField(name, value) {
    const priceField = name === 'total_cost' || name === 'unit_price';
    const updated = { ...draftRef.current, [name]: value };
    if (priceField) {
      if (value) updated[name === 'total_cost' ? 'unit_price' : 'total_cost'] = '';
      updated.unclassified_amount = '';
    }
    if (name === 'category' || name === 'instrument') {
      if (name === 'category') updated.instrument = '';
      const item = config.purchase_instruments.find(instrument => instrument.id === updated.instrument);
      updated.commodity_type = item?.category === 'commodity' ? 'physical' : '';
      updated.quantity_unit = item?.quantity_unit ?? '';
      for (const field of Object.keys(config.detail_schema)) {
        if (!config.common_details.includes(field)) delete updated[field];
      }
    }
    replaceDraft(updated, true);
    setPreview(null);
    setError('');
  }

  function beginVoice() {
    if (!config.voice || voiceSession.current) return;
    setError('');
    setStatus(null);
    setVoiceState('connecting');

    let inputLanguage = language;
    let pendingReport = null;
    voiceSession.current = startVoiceSession({
      token, language, draft: draftRef.current, show_transcript: showTranscript,
    }, event => {
      switch (event.type) {
        case 'ready':
          setVoiceState('listening');
          break;
        case 'speaking':
          setAwaitingReply(false);
          setVoiceState('speaking');
          break;
        case 'interrupted':
          pendingReport = null;
          setAwaitingReply(false);
          setVoiceState('listening');
          setPartial({});
          break;
        case 'utterance':
          pendingReport = null;
          setOpen(true);
          setReport(null);
          if (event.input) setPartial(event);
          setAwaitingReply(true);
          setVoiceState('checking');
          break;
        case 'intent':
          if (event.intent !== 'purchase' || !confirming.current) changeIntent(event.intent);
          break;
        case 'analysis':
          if (event.news.status !== 'loading') pendingReport = event;
          break;
        case 'partial':
          if (event.reply) setAwaitingReply(false);
          setPartial(event);
          break;
        case 'language':
          inputLanguage = event.language;
          break;
        case 'fields': {
          if (confirming.current) break;
          const previous = draftRef.current;
          if (!Object.entries(event.fields).some(([field, value]) => (previous[field] ?? '') !== value)) break;
          replaceDraft({ ...previous, ...event.fields });
          setPreview(null);
          setError('');
          break;
        }
        case 'preference':
          setShowTranscript(event.show);
          break;
        case 'turn':
          setAwaitingReply(false);
          setVoiceState('listening');
          setPartial({});
          if (pendingReport) {
            setReport(pendingReport);
            setReportMinimized(false);
            pendingReport = null;
          }
          if (event.input || event.reply) {
            setOpen(true);
            const message = {
              input: event.input, reply: event.reply, inputLanguage: event.input_language || inputLanguage,
            };
            setMessages(previous => [...previous, message]);
          }
          break;
        case 'closed':
          endVoice();
          setError(event.message);
          break;
      }
    }, drawMicLevel);
  }

  async function reviewPurchase(values) {
    const purchase = Object.fromEntries(Object.keys(emptyDraft).filter(key => values[key]).map(key => [key, values[key]]));
    const details = Object.fromEntries(purchaseDetailKeys(config, values.category, values.commodity_type)
      .filter(key => values[key]).map(key => [key, values[key]]));
    return api('drafts', token, { ...purchase, details }, 'POST', language);
  }

  async function prepare(event) {
    event.preventDefault();
    if (preview || busy) return;
    const submittedDraft = draftRef.current;
    setBusy(true);
    setError('');
    setStatus(null);
    try {
      const reviewed = await reviewPurchase(submittedDraft);
      if (draftRef.current === submittedDraft) setPreview(reviewed);
    } catch (failure) {
      if (draftRef.current === submittedDraft) setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  function dismiss() {
    endVoice();
    setOpen(false);
    setManualOpen(false);
    replaceDraft(emptyDraft);
    setPreview(null);
    setShowTranscript(true);
    setMessages([]);
    setReport(null);
    setReportMinimized(false);
    setPurchaseOpen(false);
    setPurchaseMinimized(false);
    changeIntent('');
    setError('');
  }

  function recordMarketPurchase(instrument) {
    const commodity = instrument.category === 'commodity';
    replaceDraft({
      ...emptyDraft,
      category: instrument.category,
      instrument: instrument.id,
      commodity_type: commodity ? 'physical' : '',
      quantity_unit: commodity ? instrument.quantity_unit : '',
    });
    openManual();
    setError('');
  }

  async function confirm() {
    if (!preview || busy || confirming.current) return;
    confirming.current = true;
    setBusy(true);
    setError('');
    try {
      const saved = await api(`drafts/${preview.id}/confirm`, token, {}, 'POST', language);
      setHoldings(previous => [saved, ...previous.filter(holding => holding.id !== saved.id)]);
      if (voiceSession.current) {
        replaceDraft(emptyDraft, true);
        setPreview(null);
        setPurchaseOpen(false);
        if (currentIntent.current === 'purchase') changeIntent('');
      } else {
        dismiss();
      }
      setStatus({ key: '{name} added to your portfolio.', holdingId: saved.id });
    } catch (failure) {
      voiceSession.current?.updateDraft(draftRef.current);
      setError(failure.message);
    } finally {
      confirming.current = false;
      setBusy(false);
    }
  }

  const toggleVoice = voiceState ? endVoice : beginVoice;
  const statusHolding = status && holdings.find(holding => holding.id === status.holdingId);
  const notice = statusHolding && t(status.key, { name: instrumentName(statusHolding) });
  const overview = page === '/';
  const holdingsPage = page === '/holdings';
  const sectionMic = label => <button type="button" className="section-mic secondary" aria-label={t(label)}
    disabled={!config.voice || busy || Boolean(voiceState)} onClick={beginVoice}>
    <Icon name="mic" size={16} />{t('Ask FinVoice')}
  </button>;
  const manualButton = <button type="button" className="manual-button" disabled={busy || Boolean(voiceState)} onClick={openManual}>
    <Icon name="plus" size={16} />{t('Enter manually')}
  </button>;
  const purchaseForm = <PurchaseForm config={config} draft={draft} preview={preview} manual={manualOpen}
    change={event => changePurchaseField(event.target.name, event.target.value)}
    selectInstrument={value => changePurchaseField('instrument', value)} prepare={prepare} confirm={confirm} disabled={busy} />;

  return <div className="workspace">
    <div className="page-heading"><h1>{t(overview ? 'Your portfolio' : pages[page])}</h1>
      {overview && <p>{t('Track your holdings and record new purchases.')}</p>}</div>
    {overview && <div className="overview">
      <PortfolioSummary holdings={holdings} loading={loading} />
      <section className="voice-panel" aria-labelledby="voice-title">
        <h2 id="voice-title">{t('FinVoice chat')}</h2>
        {config.voice && <p>{t('Ask about your portfolio or markets, or tell me what you bought.')}</p>}
        <VoiceControl available={config.voice} voiceState={voiceState} busy={busy} toggle={toggleVoice} waveform={panelWaveform} />
        <div className="voice-options">{manualButton}</div>
      </section>
    </div>}
    {!open && !manualOpen && error && <p className="error" role="alert">{errorText(error)}</p>}
    {(overview || holdingsPage) && holdingsError && <p className="error" role="alert">{t('Couldn’t load holdings.')} {errorText(holdingsError)}</p>}
    {!open && !manualOpen && notice && <p className="success" role="status"><Icon name="check" size={18} />{notice}</p>}
    {(overview || holdingsPage) && holdings.some(holding => holding.display_unavailable) && <p className="muted">{t('Some text is shown in its saved language.')}</p>}
    <div className={overview ? 'dashboard-columns' : 'page-content'}>
      {(overview || holdingsPage) && <Holdings holdings={holdings} loading={loading} editHolding={setEditingHolding}
        compact={overview} navigate={navigate} actions={holdingsPage && <>{sectionMic('Ask about holdings')}{manualButton}</>} />}
      {!holdingsPage && (market ? <MarketPanel catalogue={market} getMarket={getMarket} onRecord={recordMarketPurchase}
        assetTypes={config.asset_types} locale={locale} action={!overview && sectionMic('Ask about markets')}
        pageLink={overview && <PageLink className="section-link" href="/market-analysis" navigate={navigate}>{t('Open market analysis')} <Icon name="arrow" size={15} /></PageLink>} />
        : <section className="panel market-panel" aria-label={t('Demo market data')}>
          <p role={marketError ? 'alert' : 'status'}>{t(marketError ? 'Couldn’t load market data.' : 'Loading market data…')}</p>
        </section>)}
    </div>
    {editingHolding && <HoldingDetailsDialog config={config} holding={editingHolding} token={token}
      dismiss={() => setEditingHolding(null)} onSave={saved => {
        setHoldings(previous => previous.map(holding => holding.id === saved.id ? saved : holding));
        setEditingHolding(null);
        setStatus({ key: 'Details saved for {name}.', holdingId: saved.id });
      }} />}
    {manualOpen ? <ManualPurchaseDialog onDismiss={dismiss} busy={busy} preview={preview} error={errorText(error)} form={purchaseForm} />
      : <PurchaseDialog open={open || Boolean(voiceState)} listeningOnly={!open} voiceMode={Boolean(voiceState)}
      onDismiss={dismiss} busy={busy} preview={preview}
      messages={messages} partial={partial} intent={intent} purchaseOpen={purchaseOpen} purchaseMinimized={purchaseMinimized}
      awaitingReply={awaitingReply} report={report} reportMinimized={reportMinimized} toggleReport={() => setReportMinimized(value => !value)} notice={notice}
      togglePurchase={() => setPurchaseMinimized(value => !value)}
      showTranscript={showTranscript}
      setShowTranscript={setShowTranscript} error={errorText(error)}
      voiceAvailable={config.voice}
      voice={<VoiceControl available={config.voice} voiceState={voiceState} busy={busy && !voiceState} toggle={toggleVoice} waveform={dialogWaveform} />}
      form={purchaseForm} />}
  </div>;
}

function App() {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState('');
  const [token, setToken] = useState('');
  const [language, setLanguage] = useState(savedLanguage);
  const [page, setPage] = useState(currentPage);
  const locale = useMemo(() => createLocale(language), [language]);
  const { t, errorText } = locale;
  useEffect(() => { api('config').then(setConfig).catch(failure => setError(failure.message)); }, []);
  useEffect(() => {
    const sync = () => setPage(currentPage());
    window.addEventListener('popstate', sync);
    return () => window.removeEventListener('popstate', sync);
  }, []);
  useEffect(() => {
    document.documentElement.lang = language;
    document.title = `FinVoice · ${t(page === '/' ? 'Your portfolio' : pages[page])}`;
    try {
      localStorage.setItem('finvoice.language', language);
    } catch {
      // This language still applies for the current session.
    }
  }, [language, page, t]);

  function navigate(path) {
    if (path === page) return;
    window.history.pushState(null, '', path);
    setPage(path);
    window.scrollTo(0, 0);
  }

  return <LocaleContext.Provider value={locale}>
    <header><div className="header-inner">
      <PageLink className="brand" href="/" navigate={navigate}><span className="brand-icon"><Icon name="logo" size={21} /></span>FinVoice</PageLink>
      <nav className="app-nav" aria-label={t('Main navigation')}>
        {Object.entries(pages).map(([path, label]) => <PageLink key={path} href={path} navigate={navigate}
          current={path === page}>{t(label)}</PageLink>)}
      </nav>
      <div className="header-actions">
        <select aria-label={t('App language')} value={language} onChange={event => setLanguage(event.target.value)}>
          {Object.entries(languages).map(([code, name]) => <option key={code} value={code} lang={code}>{name}</option>)}
        </select>
        {token && <button className="secondary" onClick={() => setToken('')}>{t('Sign out')}</button>}
      </div>
    </div></header>
    <main>
      {error ? <p role="alert">{t('Couldn’t load FinVoice.')} {errorText(error)}</p> : !config ? <p role="status">{t('Loading FinVoice…')}</p>
        : config.mode === 'gcp' && !token ? <SignIn apiKey={config.firebase_key} onSignIn={setToken} />
          : <Workspace key={token} config={config} token={token} page={page} navigate={navigate} />}
    </main>
  </LocaleContext.Provider>;
}

createRoot(document.getElementById('root')).render(<App />);
