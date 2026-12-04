import React, { useState } from 'react';

const riskLabels = { low: 'Low', medium: 'Medium', high: 'High' };
const fundingLabels = {
  funded: 'Target set aside', on_track: 'On track at current contribution',
  shortfall: 'Projected shortfall', due: 'No scheduled contributions left',
};
const groups = {
  bank: 'Bank deposits', government: 'Treasury bills', post: 'Post Office savings', fund: 'Mutual funds',
};
const accessLabels = { on_demand: 'On demand', conditional: 'Check access terms', restricted: 'Restricted access' };
const optionStatus = {
  compare: 'Within your comparison filters', too_long: 'Term exceeds goal horizon',
  check_age: 'Check age eligibility', risk_limit: 'Above your risk limit', check_access: 'Review early access',
  profile_needed: 'Complete your risk profile', goal_ended: 'Goal deadline has passed',
};

export function GoalDashboard({ goal, locale, edit, comparison, instruments = [] }) {
  const { t, formatDate, formatCost, number, percent } = locale;
  const { guidance, cadence } = goal;
  const [example, setExample] = useState('');
  const option = example || guidance?.selected_option;
  const instrument = instruments.find(item => item.id === option);
  const estimate = guidance?.projections?.[option];
  const projection = estimate?.base || goal.comparison;
  const progress = Math.min(1, goal.earmarked_paise / goal.target_paise);
  const fundingStatus = projection?.gap_paise > 0 ? goal.comparison.periods ? 'shortfall' : 'due'
    : guidance?.status === 'funded' ? 'funded' : 'on_track';
  const extra = estimate?.base.extra_paise ?? guidance?.extra_per_period_paise;
  const contributionLabel = cadence === 'weekly' ? 'Needed per week' : 'Needed per month';
  const extraLabel = cadence === 'weekly' ? 'Extra needed each week' : 'Extra needed each month';
  return <div className="goal-dashboard">
    <div className="workflow-heading">
      <div><h3>{goal.name}</h3><p className="muted">{t('Target date')} · {formatDate(goal.target_date)}
        {guidance?.age_at_goal != null && <> · {t('Approximate age at goal')} {number(guidance.age_at_goal)}</>}
      </p></div>
      {edit && <button type="button" className="secondary" onClick={edit}>{t('Edit goal')}</button>}
    </div>
    <div className="plan-progress">
      <span>{t('Goal progress')} <strong>{percent(progress)}</strong></span>
      <progress max={1} value={progress} aria-label={t('Goal progress')} />
      <span className="muted">{formatCost(goal.earmarked_paise)} / {formatCost(goal.target_paise)}</span>
    </div>
    {projection && <>
      {estimate && <label className="plan-return-selector">{t('Return scenario')}
        <select value={option} onChange={event => setExample(event.target.value)}>
          {instruments.map(item => <option key={item.id} value={item.id}>{t(item.name)}</option>)}
        </select>
      </label>}
      <dl className="plan-metrics">
        <div className="plan-metric-main"><dt>{t(contributionLabel)}</dt>
          <dd>{projection.needed_paise == null ? '—' : formatCost(projection.needed_paise)}</dd></div>
        <div><dt>{t(cadence === 'weekly' ? 'Planned per week' : 'Planned per month')}</dt>
          <dd>{formatCost(goal.contribution_paise)}</dd></div>
        <div><dt>{t('Projected savings')}</dt><dd>{formatCost(projection.projected_paise)}</dd></div>
        <div className={projection.gap_paise > 0 ? 'plan-metric-gap' : undefined}>
          <dt>{t(projection.gap_paise > 0 ? 'Projected gap' : 'Projected surplus')}</dt>
          <dd>{formatCost(Math.abs(projection.gap_paise))}</dd></div>
      </dl>
      <p className="plan-note">
        {fundingStatus && <strong>{t(fundingLabels[fundingStatus])}. </strong>}
        {extra > 0 && <>{t(extraLabel)} <strong>{formatCost(extra)}</strong> · </>}
        {instrument ? <>{t('Illustrative annual return')} <strong>{percent(estimate.base.return_bps / 10_000)}</strong>
          {' · '}{t('Lower-return scenario')} <strong>{formatCost(estimate.lower.projected_paise)}</strong>
          {' ('}{percent(estimate.lower.return_bps / 10_000)}{')'}
        </> : t('Zero growth. Contributions begin one period from today.')}
      </p>
      {instrument && guidance.options[option] !== 'compare' && <p className="plan-note">
        {t(optionStatus[guidance.options[option]])}
      </p>}
    </>}
    {comparison && <details><summary>{t('Compare contribution scenarios')}</summary>{comparison}</details>}
  </div>;
}

export function InstrumentComparison({ instruments, goal, locale }) {
  const { t, percent, formatCost } = locale;
  const [group, setGroup] = useState('all');
  const [withinFilters, setWithinFilters] = useState(false);
  const options = goal?.guidance?.options;
  const shown = instruments.filter(item => (group === 'all' || item.group === group)
    && (!withinFilters || !options || options[item.id] === 'compare'));
  return <div className="plan-options">
    {options && <p className="muted">{t('Filters use your deadline, risk limits, access needs and age-linked eligibility.')}</p>}
    <div className="plan-filters">
      <div className="section-actions" role="group" aria-label={t('Instrument category')}>
        {Object.entries({ all: 'All instruments', ...groups }).map(([key, label]) =>
          <button className="secondary" type="button" key={key} aria-pressed={group === key}
            onClick={() => setGroup(key)}>{t(label)}</button>)}
      </div>
      {options && <label className="plan-filter-check"><input type="checkbox" checked={withinFilters}
        onChange={event => setWithinFilters(event.target.checked)} />{t('Within my filters only')}</label>}
    </div>
    {!shown.length && <p className="muted" role="status">{t('No instruments match these filters.')}</p>}
    <div className="instrument-grid">
      {shown.map(item => {
        const status = options?.[item.id];
        const projection = goal?.guidance?.projections?.[item.id];
        return <article key={item.id} className="instrument-card">
          <div>
            <h3>{t(item.name)}</h3>
            {status && <p className={status === 'compare' ? 'instrument-match' : 'instrument-caution'}>{t(optionStatus[status])}</p>}
          </div>
          <dl className="instrument-facts">
            <div><dt>{t('Term or horizon')}</dt><dd>{t(item.term)}</dd></div>
            <div><dt>{t('Access')}</dt><dd>{t(accessLabels[item.access])}</dd></div>
            <div><dt>{t('Planning risk')}</dt><dd>{t(riskLabels[item.risk])}</dd></div>
            <div><dt>{t('Annual return assumption')}</dt><dd>{percent(item.return_bps / 10_000)}</dd></div>
            {projection && <div><dt>{t('Projected savings')}</dt><dd>{formatCost(projection.base.projected_paise)}</dd></div>}
            {projection && <div><dt>{t(goal.cadence === 'weekly' ? 'Needed per week' : 'Needed per month')}</dt>
              <dd>{projection.base.needed_paise == null ? '—' : formatCost(projection.base.needed_paise)}</dd></div>}
          </dl>
          <p>{t(item.detail)}</p>
          <a href={item.source} className="section-link" target="_blank" rel="noreferrer">{t('Official details')}</a>
        </article>;
      })}
    </div>
    <p className="muted plan-method">{t('Return assumptions are illustrative annual averages before taxes and charges. Projections compound end-of-period contributions and assume reinvestment at the same rate.')}</p>
  </div>;
}
