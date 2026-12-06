import React, { useEffect, useRef, useState } from 'react';
import { priceTotalPaise } from './amounts';

const brokers = [
  ['Groww', 'https://groww.in/stocks'],
  ['Angel One', 'https://www.angelone.in/trade/'],
  ['Zerodha Kite', 'https://kite.zerodha.com/'],
  ['ICICI Direct', 'https://secure.icicidirect.com/customer/login'],
  ['Upstox', 'https://login.upstox.com/'],
];
const retailDirect = 'https://rbiretaildirect.org.in/';
const groups = {
  equity: 'Stocks', etf: 'Commodity ETFs', government_bond: 'Government bonds',
  corporate_bond: 'Corporate bonds', commodity: 'Physical commodities',
};
const groupOf = item => item?.commodity_type === 'etf' ? 'etf' : item?.category;
const todayIndia = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata', dateStyle: 'short' }).format(new Date());
export const tradeFields = () => ({ side: 'buy', category: '', instrument: '', quantity: '', quantity_unit: '',
  unit_price: '', total_amount: '', trade_date: todayIndia(), face_value: '' });

export function withTradeUnitPrice(fields, unitPrice) {
  const paise = priceTotalPaise(fields.quantity, unitPrice);
  const total = paise > 0n && paise <= 999_999_999_999n
    ? `${paise / 100n}.${String(paise % 100n).padStart(2, '0')}` : '';
  return { ...fields, unit_price: unitPrice, total_amount: total };
}

function VenueLinks({ item, locale }) {
  const { t } = locale;
  if (item.category === 'government_bond') return <div className="section-actions">
    <a className="trade-link" href={retailDirect} target="_blank" rel="noreferrer">RBI Retail Direct ↗</a>
  </div>;
  if (item.category === 'corporate_bond') return <>
    <p className="muted">{t('Corporate bonds trade through eligible brokers or bond platforms.')}</p>
    <div className="section-actions">
      <a className="trade-link" href="https://www.icicidirect.com/bonds/exchange-traded-bonds-ncds"
        target="_blank" rel="noreferrer">ICICI Direct ↗</a>
      <a className="trade-link" href="https://www.nseindia.com/all-reports-debt"
        target="_blank" rel="noreferrer">{t('NSE debt market')} ↗</a>
    </div>
  </>;
  return <>
    <div className="trade-platforms">{brokers.map(([name, url]) => <a className="trade-link" key={name}
      href={url} target="_blank" rel="noreferrer">{name} ↗</a>)}</div>
    <p className="muted">{t('Five largest brokers by NSE active clients, October 2026.')} <a
      href="https://brofin.live/top-stock-brokers-in-india/" target="_blank" rel="noreferrer">{t('Ranking source')} ↗</a></p>
  </>;
}

function PlatformDialog({ item, saved, dismiss, locale }) {
  const { t, instrumentName } = locale;
  const dialog = useRef(null);
  useEffect(() => { dialog.current.showModal(); }, []);
  return <dialog className="purchase-dialog trade-platform-dialog" ref={dialog} aria-label={t('Trading platforms')}
    onCancel={event => { event.preventDefault(); dismiss(); }}>
    <div className="dialog-header"><h2>{t('Trading platforms')}</h2>
      <button className="secondary" type="button" onClick={dismiss}>{t('Done')}</button></div>
    <div className="trade-platform-body">
      <h3>{instrumentName(item)}</h3>
      {saved && <p className="success" role="status">{t('Trade recorded in your portfolio.')}</p>}
      <VenueLinks item={item} locale={locale} />
    </div>
  </dialog>;
}

export function TradeForm({ catalogue, holdings, locale, request, draft: fields, onChange: setFields, onSaved, onCancel, voiceAction }) {
  const { t, errorText, formatCost, formatDate, number, instrumentName } = locale;
  const [preview, setPreview] = useState(null);
  const [platform, setPlatform] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(null);
  const item = catalogue.find(entry => entry.id === fields.instrument);
  const group = fields.category || groupOf(item) || 'equity';
  const physical = group === 'commodity';
  const bond = group === 'government_bond' || group === 'corporate_bond';
  const hasVenue = item && !physical;
  const buying = fields.side !== 'sell';
  const priceUnit = t(fields.quantity_unit || (bond ? 'bond' : group === 'equity' ? 'share' : 'unit'));
  const current = preview?.fields === fields ? preview : null;
  const eligible = holdings.filter(holding => (holding.valuation?.instrument_id || holding.instrument) === item?.id
    && (!physical || holding.quantity_unit === fields.quantity_unit) && holding.purchase_date <= fields.trade_date);
  const units = eligible.reduce((total, holding) => total + Number(holding.units), 0);

  function edit(event) {
    const { name, value } = event.target;
    const clear = name === 'category' ? { instrument: '', quantity_unit: '', face_value: '' }
      : name === 'instrument' ? { quantity_unit: '', face_value: '' } : name === 'side' ? { face_value: '' } : {};
    let next = { ...fields, ...clear, [name]: value };
    if (name === 'unit_price' || (name === 'quantity' && fields.unit_price)) {
      next = withTradeUnitPrice(next, next.unit_price);
    } else if (name === 'total_amount') {
      next.unit_price = '';
    } else if ((name === 'category' || name === 'instrument' || name === 'quantity_unit') && fields.unit_price) {
      next = withTradeUnitPrice(next, '');
    }
    setFields(next);
    setError('');
    setSaved(null);
  }

  function review(event) {
    event.preventDefault();
    if (!item || busy) return;
    setError('');
    setSaved(null);
    setPreview({ id: crypto.randomUUID(), fields, ticket: { side: fields.side, instrument: item.id,
      trade_date: fields.trade_date, quantity: fields.quantity, total_amount: fields.total_amount,
      quantity_unit: physical ? fields.quantity_unit : null, face_value: buying && bond ? fields.face_value || null : null } });
  }

  async function confirm() {
    if (!current || busy) return;
    setBusy(true);
    setError('');
    try {
      const trade = await request(`trade/${current.id}`, current.ticket, 'PUT');
      setSaved(fields);
      setPreview(null);
      if (hasVenue) setPlatform({ item, saved: true });
      onSaved(trade, fields);
      if (!onCancel) setFields({ ...fields, quantity: '', unit_price: '', total_amount: '' });
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="trade-form">
    {voiceAction && <div className="section-actions">{voiceAction}</div>}
    <form onSubmit={review}>
      <fieldset disabled={busy || Boolean(current)}>
        <div className="trade-side" role="group" aria-label={t('Side')}>
          {['buy', 'sell'].map(side => <button type="button" key={side} name="side" value={side}
            aria-pressed={fields.side === side} onClick={edit}>{t(side === 'buy' ? 'Buy' : 'Sell')}</button>)}
        </div>
        <div className="fields"><label>{t('Asset type')}
          <select name="category" value={group} onChange={edit}>
            {Object.entries(groups).map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
          </select></label>
          <label>{t('Instrument')}<select name="instrument" value={fields.instrument} onChange={edit} required>
            <option value="">{t('Choose an instrument')}</option>
            {catalogue.filter(entry => groupOf(entry) === group).map(entry => <option key={entry.id} value={entry.id}>
              {entry.symbol ? `${entry.symbol} · ` : ''}{instrumentName(entry)}</option>)}
          </select></label></div>
        {item && <div className="trade-instrument">
          <div><strong>{instrumentName(item)}</strong>
            {bond && <small>{t('Annual coupon (%)')} · {number(item.coupon_rate)}%</small>}
            {(!buying || units > 0) && <small>{t('Units held on the trade date')} · {number(units)}</small>}
          </div>
          {item.category === 'government_bond' ? <a className="trade-link" href={retailDirect} target="_blank"
            rel="noreferrer">RBI Retail Direct ↗</a> : hasVenue && <button className="secondary" type="button"
            onClick={() => setPlatform({ item })}>{t('Trading platforms')}</button>}
        </div>}
        <div className="fields">
          <label>{t('Quantity')}<input name="quantity" type="number" min={physical ? '0.000001' : '1'}
            step={physical ? '0.000001' : '1'} max="1000000" value={fields.quantity} onChange={edit} required /></label>
          {physical && item && <label>{t('Quantity unit')}<select name="quantity_unit" value={fields.quantity_unit} onChange={edit} required>
            <option value="">{t('Choose a unit')}</option>
            {item.quantity_units.map(unit => <option key={unit} value={unit}>{t(unit)}</option>)}
          </select></label>}
          <label>{t('Trade date')}<input name="trade_date" type="date" value={fields.trade_date}
            max={todayIndia()} onChange={edit} required /></label>
          <label>{t('Price per {unit} (₹)', { unit: priceUnit })}
            <input name="unit_price" type="number" min="0.000001" step="0.000001"
              value={fields.unit_price} onChange={edit} /></label>
          <label>{t(buying ? 'Total paid including fees (₹)' : 'Net proceeds after fees (₹)')}
            <input name="total_amount" type="number" min="0.01" step="0.01" max="9999999999.99"
              value={fields.total_amount} onChange={edit} required /></label>
          {buying && bond && item && !item.face_value && <label>{t('Face value per bond (₹)')}
            <input name="face_value" type="number" min="0.01" step="0.01" value={fields.face_value} onChange={edit} /></label>}
        </div>
      </fieldset>
      {error && <p className="error" role="alert">{errorText(error)}</p>}
      {saved && (!onCancel || saved === fields) && <p className="success" role="status">{t('Trade recorded in your portfolio.')}</p>}
      {current ? <section className="trade-readback">
        <h3>{t(buying ? 'Review buy' : 'Review sell')} · {item.symbol || item.id}</h3>
        <p>{number(Number(fields.quantity))} {fields.quantity_unit} · {formatDate(fields.trade_date)} · {formatCost(Math.round(Number(fields.total_amount) * 100))}</p>
        <div className="section-actions"><button type="button" onClick={confirm} disabled={busy}>{t('Confirm portfolio update')}</button>
          <button type="button" className="secondary" onClick={() => setPreview(null)} disabled={busy}>{t('Edit')}</button></div>
      </section> : <div className="section-actions">
        <button type="submit" disabled={busy || Boolean(onCancel && saved === fields)}>{t(buying ? 'Review buy' : 'Review sell')}</button>
        {onCancel && <button type="button" className="secondary" onClick={onCancel} disabled={busy}>{t('Done')}</button>}
      </div>}
    </form>
    {platform && <PlatformDialog {...platform} locale={locale} dismiss={() => setPlatform(null)} />}
  </div>;
}

export function TradeHistory({ trades, locale }) {
  const { t, formatDate, formatCost, number } = locale;
  return trades.length ? <div className="table-wrap"><table className="trade-table">
    <thead><tr>{['Trade date', 'Side', 'Instrument', 'Quantity', 'Amount'].map(label => <th key={label} scope="col">{t(label)}</th>)}</tr></thead>
    <tbody>{trades.map(trade => <tr key={trade.id}>
      <td>{formatDate(trade.trade_date)}</td><td><span className={`trade-direction ${trade.side}`}>{t(trade.side === 'buy' ? 'Buy' : 'Sell')}</span></td>
      <th scope="row">{trade.name}</th><td>{number(Number(trade.quantity))} {trade.quantity_unit}</td>
      <td>{formatCost(trade.total_paise)}</td>
    </tr>)}</tbody>
  </table></div> : <p className="muted">{t('No trades recorded yet.')}</p>;
}
