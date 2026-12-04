import React, { useEffect, useRef, useState } from 'react';
import { marketSource } from './localization';

const scenarioNames = {
  baseline: 'Baseline',
  risk_on: 'Risk-on',
  risk_off: 'Risk-off',
};

function PriceChart({ series, scenario, formatCost, formatUnitCost, formatDate, t }) {
  const canvas = useRef(null);
  const history = series.history;
  const forward = series.scenarios[scenario];
  const firstObserved = history.findIndex(point => point.source);
  const latest = history.at(-1);
  const displayMark = point => point.nav ? formatUnitCost(point.nav) : formatCost(point.close_paise);

  useEffect(() => {
    const node = canvas.current;
    if (!node) return;
    function draw() {
      const width = node.clientWidth;
      const height = node.clientHeight;
      const scale = window.devicePixelRatio || 1;
      node.width = width * scale;
      node.height = height * scale;
      const ctx = node.getContext('2d');
      ctx.scale(scale, scale);
      const values = [...history, ...forward].map(point => point.close_paise);
      const min = Math.min(...values);
      const range = Math.max(...values) - min || 1;
      const x = index => 8 + index / (values.length - 1) * (width - 16);
      const y = value => height - 12 - (value - min) / range * (height - 24);
      const boundary = x(history.length - 1);
      ctx.fillStyle = '#eee7ff';
      ctx.fillRect(boundary, 0, width - boundary, height);
      ctx.strokeStyle = '#d6c6f1';
      ctx.beginPath();
      ctx.moveTo(boundary, 0);
      ctx.lineTo(boundary, height);
      ctx.stroke();
      ctx.lineWidth = 2;
      ctx.lineJoin = 'round';
      function line(points, offset, color) {
        ctx.beginPath();
        ctx.strokeStyle = color;
        points.forEach((point, index) => {
          const pointX = x(index + offset);
          const pointY = y(point.close_paise);
          if (index === 0) ctx.moveTo(pointX, pointY);
          else ctx.lineTo(pointX, pointY);
        });
        ctx.stroke();
      }
      if (firstObserved > 0) {
        line(history.slice(0, firstObserved), 0, '#5525a0');
        line(history.slice(firstObserved), firstObserved, '#176253');
        if (firstObserved === history.length - 1) {
          ctx.fillStyle = '#176253';
          ctx.beginPath();
          ctx.arc(x(firstObserved), y(latest.close_paise), 3, 0, Math.PI * 2);
          ctx.fill();
        }
      } else {
        line(history, 0, firstObserved === 0 ? '#176253' : '#5525a0');
      }
      ctx.setLineDash([4, 3]);
      line([history.at(-1), ...forward], history.length - 1, '#8241b8');
    }
    const observer = new ResizeObserver(draw);
    observer.observe(node);
    return () => observer.disconnect();
  }, [history, forward, firstObserved, latest.close_paise]);

  return <>
    <canvas className="market-chart" ref={canvas} aria-hidden="true" />
    <div className="market-chart-dates">
      <time>{formatDate(history[0].date)}</time>
      <time>{formatDate(forward.at(-1).date)}</time>
    </div>
    <dl className="market-marks">
      <div><dt>{t('First history mark')}</dt><dd>{displayMark(history[0])}</dd></div>
      <div><dt>{t(marketSource[latest.source] || 'Last history mark')} · {formatDate(latest.date)}</dt><dd>{displayMark(latest)}</dd></div>
      <div><dt>{t('Final scenario mark')}</dt><dd>{formatCost(forward.at(-1).close_paise)}</dd></div>
    </dl>
  </>;
}

export function MarketPanel({ catalogue, getMarket, onRecord, assetTypes, locale, action, pageLink, onTrade }) {
  const { t, formatCost, formatUnitCost, formatDate, number } = locale;
  const [category, setCategory] = useState('equity');
  const [selection, setSelection] = useState('RELIANCE');
  const [scenario, setScenario] = useState('baseline');
  const [result, setResult] = useState({});
  const [downloadError, setDownloadError] = useState(false);
  const instruments = catalogue.instruments.filter(item => item.category === category);
  const instrument = instruments.find(item => item.id === selection) || instruments[0];
  const isBond = category === 'government_bond' || category === 'corporate_bond';
  const refresh = catalogue.metadata.refresh;
  const checkedAt = refresh?.checked_at;

  useEffect(() => {
    if (isBond) return;
    let active = true;
    getMarket(instrument.id).then(series => {
      if (active) setResult({ id: instrument.id, series });
    }).catch(() => {
      if (active) setResult({ id: instrument.id, error: true });
    });
    return () => { active = false; };
  }, [getMarket, instrument.id, checkedAt, isBond]);

  const displayed = result.id === instrument.id ? result : {};
  const quoteUnit = {
    share: 'per share',
    '₹100 face value': 'per ₹100 face value',
  }[instrument.quote_unit] || instrument.quote_unit;

  async function downloadDataset() {
    setDownloadError(false);
    try {
      const dataset = await getMarket('dataset');
      const url = URL.createObjectURL(new Blob([JSON.stringify(dataset)], { type: 'application/json' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'finvoice-demo-market.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      setDownloadError(true);
    }
  }

  return <section className="panel market-panel" aria-labelledby="demo-market">
    <div className="market-heading">
      <div>
        <h2 id="demo-market">{t('Demo market data')}</h2>
        <p className="muted">{t('{count} instruments · Simulated scenarios', { count: number(catalogue.instruments.length) })}</p>
        {checkedAt && <p className="muted">{Object.entries(refresh.feeds).map(([source, feed]) =>
          `${t(marketSource[source])} · ${feed.last_available ? formatDate(feed.last_available) : t('Unavailable')}`
        ).join(' · ')}</p>}
      </div>
      <div className="section-actions">{action}
        <button type="button" className="manual-button" onClick={downloadDataset}>{t('Download dataset')}</button>
      </div>
    </div>
    {downloadError && <p className="error" role="alert">{t('Couldn’t download market data.')}</p>}
    <div className={isBond ? 'market-controls market-controls--bond' : 'market-controls'}>
      <label>{t('Asset type')}
        <select value={category} onChange={event => setCategory(event.target.value)}>
          {Object.entries(assetTypes).map(([key, name]) => (
            <option key={key} value={key}>{t(name)}</option>
          ))}
        </select>
      </label>
      <label>{t('Instrument')}
        <select value={instrument.id} onChange={event => setSelection(event.target.value)}>
          {instruments.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
      {!isBond && <label>{t('Scenario')}
        <select value={scenario} onChange={event => setScenario(event.target.value)}>
          {Object.entries(scenarioNames).map(([key, name]) => <option key={key} value={key}>{t(name)}</option>)}
        </select>
      </label>}
    </div>
    <div className="market-heading market-instrument">
      <div>
        <h3>{instrument.name}</h3>
        <p className="muted">{[instrument.venue, instrument.symbol, instrument.isin, instrument.sector].filter(Boolean).join(' · ')}</p>
        <p className="muted">{!isBond && <>{t('INR quote unit')} · {t(quoteUnit)} · </>}<a href={catalogue.metadata.references[instrument.reference]}>{t('Instrument reference')}</a></p>
      </div>
      <div className="section-actions">
        <button type="button" className="manual-button" onClick={() => onRecord(instrument)}>{t('Record purchase')}</button>
        {onTrade && instrument.category !== 'mutual_fund' && <button type="button" className="secondary"
          onClick={() => onTrade(instrument)}>{t('Trade')}</button>}
      </div>
    </div>
    {isBond ? <dl className="market-marks">
      <div><dt>{t('Annual coupon (%)')}</dt><dd>{number(instrument.coupon_rate)}%</dd></div>
      <div><dt>{t('Annual interest per ₹100 of face value')}</dt><dd>{formatCost(Math.round(instrument.coupon_rate * 100))}</dd></div>
      {instrument.coupon_frequency && <div><dt>{t('Payments per year')}</dt><dd>{number(instrument.coupon_frequency)}</dd></div>}
      <div><dt>{t(instrument.maturity_date ? 'Maturity date' : 'Maturity year')}</dt>
        <dd>{instrument.maturity_date ? formatDate(instrument.maturity_date) : String(instrument.maturity_year)}</dd></div>
      {displayed.series && <div><dt>{t('Simulated annual yield')}</dt>
        <dd>{number(displayed.series.history.at(-1).yield_bps / 100)}%</dd></div>}
    </dl> : displayed.series ? <PriceChart series={displayed.series} scenario={scenario} {...{ formatCost, formatUnitCost, formatDate, t }} />
      : <p className="muted" role="status">{t(displayed.error ? 'Couldn’t load market data.' : 'Loading market data…')}</p>}
    {pageLink}
  </section>;
}
