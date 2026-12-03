import React, { useEffect, useRef } from 'react';

function PortfolioTrend({ points, formatDate, t }) {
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
      ctx.strokeStyle = '#176246';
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
    <figcaption>{t('Value of holdings priced at both dates')}</figcaption>
    <canvas ref={canvas} className="market-chart" aria-hidden="true" />
    <div className="market-chart-dates"><span>{formatDate(points[0].date)}</span><span>{formatDate(points.at(-1).date)}</span></div>
  </figure>;
}

function PortfolioAnalysis({ data, locale }) {
  const { t, formatDate, formatCost, number, percent } = locale;
  const coverage = t('{priced} of {total} holdings valued', { priced: number(data.priced_holdings), total: number(data.holdings) });
  const maxMovement = Math.max(1, ...data.contributors.map(item => Math.abs(item.change_paise)));
  const signedCost = amount => amount > 0 ? `+${formatCost(amount)}` : formatCost(amount);
  return <>
    {data.as_of && <p className="muted">{t('Simulated prices as of {date}', { date: formatDate(data.as_of) })} · {coverage}</p>}
    <ul className="analysis-points">
      {data.value_paise != null ? <>
        <li>{t('Estimated market value')} <strong>{formatCost(data.value_paise)}</strong></li>
        <li>{t('Estimated price P&L')} <strong>{signedCost(data.price_pl_paise)}</strong></li>
      </> : <li>{t('No holdings have a usable demo price.')}</li>}
      {data.change_paise != null && <li>{t('Price change for comparable holdings')} <strong>{signedCost(data.change_paise)}
        {data.change_bps != null && ` (${percent(data.change_bps / 10_000)})`}</strong></li>}
      {data.value_paise != null && data.change_paise == null && <li>{t('No holdings have prices at both ends of this period.')}</li>}
    </ul>
    {data.trend.length > 1 && <PortfolioTrend points={data.trend} {...{ t, formatDate }} />}
    {data.contributors.length > 0 && <ul className="analysis-movers" aria-label={t('Biggest price contributors')}>
      {data.contributors.map(item => <li key={item.id}>
        <span>{item.name}</span><strong>{signedCost(item.change_paise)}</strong>
        <div className="analysis-bar" aria-hidden="true"><div className={item.change_paise < 0 ? 'negative' : ''}
          style={{ width: `${Math.abs(item.change_paise) / maxMovement * 100}%` }} /></div>
      </li>)}
    </ul>}
  </>;
}

export function AnalysisCard({ report, locale }) {
  const { t } = locale;
  const { intent, portfolio, news } = report;
  const heading = {
    portfolio_update: 'Portfolio update',
    portfolio_movers: 'Portfolio movers',
    market_news: 'Market brief',
  }[intent];
  return <article className="analysis-card">
    <h3>{t(heading)}</h3>
    {portfolio && <PortfolioAnalysis data={portfolio} locale={locale} />}
    {news.status === 'loading' && <p className="muted" role="status">{t('Checking recent news…')}</p>}
    {news.status === 'unavailable' && <p className="muted">{t('No sourced news is available for this request.')}</p>}
    {news.items.length > 0 && <>
      {portfolio && <h4>{t('Related public news')}</h4>}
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
