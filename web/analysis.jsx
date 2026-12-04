import React, { useEffect, useRef } from 'react';
import { marketSource } from './localization';

export function AnalysisTrend({ points, formatDate, caption }) {
  const canvas = useRef(null);
  useEffect(() => {
    const node = canvas.current;
    if (!node) return;
    const render = () => {
      const width = node.clientWidth;
      const height = node.clientHeight;
      const scale = window.devicePixelRatio || 1;
      node.width = width * scale;
      node.height = height * scale;
      const ctx = node.getContext('2d');
      const values = points.map(point => point.value_paise);
      const min = Math.min(...values);
      const span = Math.max(...values) - min || 1;
      ctx.scale(scale, scale);
      ctx.strokeStyle = '#6139b4';
      ctx.lineWidth = 2;
      ctx.lineJoin = 'round';
      ctx.beginPath();
      values.forEach((value, index) => {
        const x = 10 + index / (values.length - 1) * (width - 20);
        const y = height - 12 - (value - min) / span * (height - 24);
        if (index === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
    };
    const observer = new ResizeObserver(render);
    observer.observe(node);
    return () => observer.disconnect();
  }, [points]);

  return <figure className="voice-trend">
    <figcaption>{caption}</figcaption>
    <canvas ref={canvas} className="market-chart" aria-hidden="true" />
    <div className="market-chart-dates"><span>{formatDate(points[0].date)}</span><span>{formatDate(points.at(-1).date)}</span></div>
  </figure>;
}

function PortfolioAnalysis({ data, locale }) {
  const { t, formatDate, formatCost, number, percent } = locale;
  const priceHoldings = data.holdings - (data.bond_holdings || 0);
  const coverage = t('{priced} of {total} holdings valued', { priced: number(data.priced_holdings), total: number(priceHoldings) });
  const maxMovement = Math.max(1, ...data.contributors.map(item => Math.abs(item.change_paise)));
  const signedCost = amount => amount > 0 ? `+${formatCost(amount)}` : formatCost(amount);
  return <>
    {data.as_of && priceHoldings > 0 && <p className="muted">{t('Valuation date')} · {formatDate(data.as_of)} · {coverage}
      {data.sources?.length > 0 && <> · {data.sources.map(source => t(marketSource[source])).join(', ')}</>}
    </p>}
    <ul className="analysis-points">
      {data.value_paise != null ? <>
        <li>{t('Estimated market value')} <strong>{formatCost(data.value_paise)}</strong></li>
        <li>{t('Estimated price P&L')} <strong>{signedCost(data.price_pl_paise)}</strong></li>
      </> : !data.bond_holdings && <li>{t('No holdings have a usable demo price.')}</li>}
      {data.change_paise != null && <li>{t('Price change for comparable holdings')} <strong>{signedCost(data.change_paise)}
        {data.change_bps != null && ` (${percent(data.change_bps / 10_000)})`}</strong></li>}
      {data.value_paise != null && data.change_paise == null && <li>{t('No holdings have prices at both ends of this period.')}</li>}
    </ul>
    {data.bond_income?.length > 0 && <section>
      <h3>{t('Bond income')}</h3>
      <ul className="analysis-points">{data.bond_income.map((income, index) => <li key={`${income.instrument}-${index}`}>
        <strong>{income.name || income.instrument}</strong>
        {income.coupon_rate != null && <> · {number(income.coupon_rate)}%</>}
        {income.annual_paise != null && <> · {t('Estimated annual bond interest')} {formatCost(income.annual_paise)}</>}
      </li>)}</ul>
    </section>}
    {data.trend.length > 1 && <AnalysisTrend points={data.trend} formatDate={formatDate}
      caption={t('Value of holdings priced at both dates')} />}
    {data.contributors.length > 0 && <ul className="analysis-movers" aria-label={t('Biggest price contributors')}>
      {data.contributors.map(item => <li key={item.id}>
        <span>{item.name}</span><strong>{signedCost(item.change_paise)}</strong>
        <div className="analysis-bar" aria-hidden="true"><div className={item.change_paise < 0 ? 'negative' : ''}
          style={{ width: `${Math.abs(item.change_paise) / maxMovement * 100}%` }} /></div>
      </li>)}
    </ul>}
  </>;
}

function InstrumentAnalysis({ item, locale }) {
  const { t, number, formatDate, formatCost } = locale;
  const mark = item.trend?.at(-1);
  return <>
    <p className="muted">{[item.venue, item.symbol, item.isin, item.sector].filter(Boolean).join(' · ')}</p>
    {item.coupon_rate != null && <ul className="analysis-points">
      <li>{t('Annual coupon (%)')} <strong>{number(item.coupon_rate)}%</strong></li>
      <li>{t('Annual interest per ₹100 of face value')} <strong>{formatCost(Math.round(item.coupon_rate * 100))}</strong></li>
      {item.coupon_frequency && <li>{t('Payments per year')} <strong>{number(item.coupon_frequency)}</strong></li>}
      <li>{t(item.maturity_date ? 'Maturity date' : 'Maturity year')} <strong>
        {item.maturity_date ? formatDate(item.maturity_date) : String(item.maturity_year)}</strong></li>
    </ul>}
    {mark && <p className="muted">{t(marketSource[mark.source] || 'Simulated mark')} · {formatDate(mark.date)} ·
      {' '}<strong>{formatCost(mark.value_paise)}</strong> · {t(item.quote_unit === 'share' ? 'per share' : item.quote_unit)}</p>}
    {item.trend?.length > 1 && <AnalysisTrend points={item.trend} formatDate={formatDate} caption={t('Price history')} />}
  </>;
}

export function AnalysisCard({ report, locale }) {
  if (report.intent === 'market_briefing') return <MarketBriefing report={report} locale={locale} />;
  const { t } = locale;
  const { intent, portfolio, instrument, news } = report;
  const heading = {
    portfolio_update: 'Portfolio update',
    portfolio_movers: 'Portfolio movers',
    market_news: 'Market brief',
  }[intent];
  return <article className="analysis-card">
    <h3>{instrument?.name || t(heading)}</h3>
    {portfolio && <PortfolioAnalysis data={portfolio} locale={locale} />}
    {instrument && <InstrumentAnalysis item={instrument} locale={locale} />}
    {news.status === 'loading' && <p className="muted" role="status">{t('Checking recent news…')}</p>}
    {news.status === 'unavailable' && <p className="muted">{t('No sourced news is available for this request.')}</p>}
    {news.items.length > 0 && <>
      {(portfolio || instrument) && <h4>{t('Related public news')}</h4>}
      <ul className="analysis-points">
        {news.items.map(item => <li key={item.text}>{item.text}
          <span className="analysis-sources">{item.sources.map(source => <a key={source.url} href={source.url}
            target="_blank" rel="noreferrer">{source.title}</a>)}</span>
        </li>)}
      </ul>
    </>}
    {news.queries.length > 0 && <div className="analysis-sources">
      {news.queries.map(query => <a key={query} href={`https://www.google.com/search?q=${encodeURIComponent(query)}`}
        target="_blank" rel="noreferrer">{query}</a>)}
    </div>}
  </article>;
}

function BriefingHeadlines({ title, feed, locale }) {
  const { t } = locale;
  return <section className="briefing-news">
    <h3>{t(title)}</h3>
    {feed.status === 'loading' ? <p className="muted" role="status">{t('Checking recent news…')}</p>
      : feed.items.length ? <ul>{feed.items.map(item => <li key={item.text}>
      <p>{item.text}</p><span className="analysis-sources">
        {item.sources.map(source => <a key={source.url} href={source.url} target="_blank" rel="noreferrer">{source.title}</a>)}
      </span>
    </li>)}</ul> : <p className="muted">{t(feed.status === 'none' ? 'Record holdings to see related news.' : 'No sourced news is available for this request.')}</p>}
  </section>;
}

export function MarketBriefing({ report, locale }) {
  const { t, formatDate, number, percent } = locale;
  const closes = report.benchmark || [];
  const last = closes.at(-1);
  const change = closes.length > 1 ? last.value_paise / closes[0].value_paise - 1 : null;
  return <article className="market-briefing">
    <header className="briefing-heading">
      <h2>{t('Market briefing')}</h2>
      <p>{t('Portfolio performance, index movements and cited headlines')}</p>
    </header>
    <div className="briefing-content">
      <section className="briefing-performance">
        <h3>{t('Portfolio performance')}</h3>
        <PortfolioAnalysis data={report.portfolio} locale={locale} />
      </section>
      <section className="briefing-index">
        <div className="workflow-heading"><h3>Nifty 50</h3>
          <a href="https://www.niftyindices.com/reports/historical-data" className="section-link" target="_blank" rel="noreferrer">{t('NSE Indices')}</a>
        </div>
        {last && <dl className="workflow-metrics">
          <div><dt>{t('Latest index close')} · {formatDate(last.date)}</dt><dd>{number(last.value_paise / 100)}</dd></div>
          {change != null && <div><dt>{t('Change across chart')}</dt><dd>{change > 0 ? '+' : ''}{percent(change)}</dd></div>}
        </dl>}
        {closes.length > 1 ? <AnalysisTrend points={closes} formatDate={formatDate} caption={t('Nifty 50 daily closes')} />
          : <p className="muted">{t('More daily closes are needed to display the index chart.')}</p>}
      </section>
      <BriefingHeadlines title="Market news" feed={report.news} locale={locale} />
      <BriefingHeadlines title="News about your holdings" feed={report.portfolio_news} locale={locale} />
    </div>
  </article>;
}
