import React, { useEffect, useRef, useState } from 'react';
import { TradeHistory } from './trade';
import { GoalDashboard, InstrumentComparison } from './investment-plan';

export const buckets = {
  government_bond: 'Government bonds',
  corporate_bond: 'Corporate bonds',
  equity: 'Equity',
  commodity: 'Commodities',
  mutual_fund: 'Mutual funds',
};

const profileFields = {
  age: 'Age', horizon: 'Time horizon', liquidity: 'Liquidity needs', cash_access: 'Access to goal savings', experience: 'Investing experience',
  willingness: 'Willingness to take losses', capacity: 'Capacity to absorb losses',
};

export const workflowTitles = {
  goal: 'Goal details', profile: 'Investor profile', target: 'Target allocation', trade: 'Trade ticket',
  portfolio_review: 'Portfolio review', goals: 'Goals', compare_goal: 'Compare options',
  personalized_plan: 'Personalized plan',
  allocation: 'Allocation and drift', trade_history: 'Trade history',
};

const workflowPaths = {
  goal: 'plan/goals', profile: 'plan/profile', target: 'plan/targets',
};

export const emptyTask = (kind, record, scope = 'recorded') => {
  const fields = {};
  if (kind === 'goal') Object.assign(fields, {
    name: record?.name ?? '', target_date: record?.target_date ?? '',
    target_amount: record ? record.target_paise / 100 : '', earmarked_amount: (record?.earmarked_paise ?? 0) / 100,
    contribution_amount: (record?.contribution_paise ?? 0) / 100, cadence: record?.cadence ?? 'monthly',
    priority: record?.priority ?? 'normal', risk_tolerance: record?.risk_tolerance ?? '',
    cash_access: record?.cash_access ?? '', instrument_option: record?.instrument_option ?? '',
  });
  if (kind === 'profile') for (const field of Object.keys(profileFields)) fields[field] = record?.[field] ?? '';
  if (kind === 'target') Object.assign(fields, {
    ...Object.fromEntries(Object.keys(buckets).map(key => [key, (record?.weights?.[key] ?? 0) / 100])),
    band: (record?.band_bps ?? 500) / 100, scope,
  });
  return { kind, key: record?.id, revision: record?.revision ?? 0, fields };
};

function hundredths(value) {
  const amount = String(value || '0');
  if (!/^\d+(?:\.\d{1,2})?$/.test(amount)) throw new Error('Use numbers with up to two decimal places.');
  const [whole, fraction = ''] = amount.split('.');
  return Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
}

function payloadFor(task) {
  const { fields, kind, revision } = task;
  if (kind === 'goal') {
    const { name, target_date, target_amount, earmarked_amount, contribution_amount, cadence, priority,
      risk_tolerance, cash_access, instrument_option } = fields;
    return { revision, name, target_date, cadence, priority, risk_tolerance, cash_access, instrument_option,
      target_paise: hundredths(target_amount),
      earmarked_paise: hundredths(earmarked_amount), contribution_paise: hundredths(contribution_amount) };
  }
  if (kind === 'profile') return {
    revision, ...Object.fromEntries(Object.keys(profileFields).map(key => [key, fields[key] || ''])),
    age: fields.age === '' || fields.age == null ? null : Number(fields.age),
  };
  if (kind === 'target') {
    const scope = 'recorded';
    const weights = Object.fromEntries(Object.keys(buckets).map(key => [key, hundredths(fields[key])]));
    const band = hundredths(fields.band);
    if (Object.values(weights).reduce((sum, weight) => sum + weight, 0) !== 10_000 || band < 1 || band > 10_000) {
      throw new Error('Use all asset categories and make the target total 100%.');
    }
    return { revision, weights, scope, band_bps: band };
  }
}

function goalDateInYears(years) {
  const local = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Kolkata' }).format(new Date());
  const [year, month, day] = local.split('-').map(Number);
  const targetYear = year + years;
  const lastDay = new Date(Date.UTC(targetYear, month, 0)).getUTCDate();
  return new Date(Date.UTC(targetYear, month - 1, Math.min(day, lastDay))).toISOString().slice(0, 10);
}

function GoalsComparison({ comparison, locale }) {
  const { t, number, formatCost } = locale;
  return <div className="workflow-comparison">
    <p className="muted">{t('Zero growth. Contributions begin one period from today.')}</p>
    <dl className="workflow-metrics">
      <div><dt>{t('Contributions remaining')}</dt><dd>{number(comparison.periods)}</dd></div>
      <div><dt>{t('Needed per contribution')}</dt><dd>{comparison.needed_paise == null ? '—' : formatCost(comparison.needed_paise)}</dd></div>
      <div><dt>{t('Projected at current contribution')}</dt><dd>{formatCost(comparison.projected_paise)}</dd></div>
      <div><dt>{t('Projected with 10% more')}</dt><dd>{formatCost(comparison.higher_projected_paise)}</dd></div>
      <div><dt>{t(comparison.gap_paise > 0 ? 'Projected gap' : 'Projected surplus')}</dt><dd>{formatCost(Math.abs(comparison.gap_paise))}</dd></div>
      <div><dt>{t(comparison.higher_gap_paise > 0 ? 'Gap with 10% more' : 'Surplus with 10% more')}</dt><dd>{formatCost(Math.abs(comparison.higher_gap_paise))}</dd></div>
    </dl>
    <p className="muted">{t('A closer deadline increases the need for readily available funds. Market exposure can add uncertainty to the amount available on that date.')}</p>
  </div>;
}

export function WorkspaceReport({ workflow, report, locale, actions }) {
  const { t, formatDate, percent, number, formatCost } = locale;
  if (report.error) return <p className="error" role="alert">{t(report.error)}</p>;
  if (workflow === 'personalized_plan') {
    const [goal] = report.goals;
    return <div className="workflow-grid plan-voice-result">
      <GoalDashboard goal={goal} locale={locale} instruments={report.instruments} />
      <InstrumentComparison instruments={report.instruments} goal={goal} locale={locale} />
    </div>;
  }
  if (workflow === 'goals' || workflow === 'compare_goal') return <>
    {report.hypothetical && <p className="muted">{t('What-if contribution preview')}</p>}
    <GoalsList goals={report.goals} locale={locale} showComparison={Boolean(report.hypothetical)} />
  </>;
  if (workflow === 'allocation') return <>
    {Object.values(report).map(item => <Allocation key={item.snapshot.basis} report={item} locale={locale} />)}
  </>;
  if (workflow === 'trade_history') return <TradeHistory trades={report.trades} locale={locale} />;
  const { snapshot, findings } = report;
  const text = {
    empty: 'Record a purchase to start a portfolio review.',
    partial: 'Some holdings lack a usable mark. Portfolio-wide weights are pending.',
    stale: 'The latest simulated mark is more than seven days old.',
    zero: 'An allocation requires a positive portfolio value.',
    complete: snapshot.bonds_at_cost ? 'Allocation uses recorded purchase costs for bonds.' : 'All recorded holdings have a usable simulated mark.',
  };
  return <article className="analysis-card policy-review">
    <p className="muted">{t(snapshot.basis)} · {snapshot.as_of ? formatDate(snapshot.as_of) : '—'} ·
      {' '}{t('{priced} of {total} holdings valued', { priced: number(snapshot.priced_holdings), total: number(snapshot.holdings) })}</p>
    <ul className="analysis-points">
      {findings.map(finding => <li key={finding.rule.id}>
        <strong>{t(finding.rule.title)}</strong>{' '}
        {finding.rule.id === 'IPS-01' && t(text[finding.status])}
        {finding.rule.id === 'IPS-02' && t('{category} is {weight} of the priced portfolio.', {
          category: t(buckets[finding.bucket]), weight: percent(finding.weight_bps / 10_000),
        })}
        {finding.rule.id === 'IPS-02' && finding.status === 'review' && <> {t('The weight meets the 60% demo review threshold.')}</>}
        {finding.rule.id === 'IPS-03' && (finding.missing.length
          ? t('Missing inputs · {fields}', { fields: finding.missing.map(field => t(profileFields[field] || 'Goals')).join(', ') })
          : t('Goals and investor profile inputs are recorded.'))}
        {finding.rule.id === 'IPS-04' && t(finding.status === 'missing' ? 'No target mix is saved.' : 'A target mix is saved. See the allocation tab for drift.')}
      </li>)}
    </ul>
    {snapshot.excluded.length > 0 && <p>{t('Unpriced holdings')} · {snapshot.excluded.join(', ')}</p>}
    <details>
      <summary>{t('Policy sources')} · {report.policy_version}</summary>
      <ul className="analysis-points">{findings.map(({ rule }) => <li key={rule.id}>
        <strong>{rule.id} · {t(rule.title)}</strong>
        <p>{t(rule.text)}</p>
        <a href={rule.url} target="_blank" rel="noreferrer">{rule.source}</a>
      </li>)}</ul>
    </details>
    {actions}
  </article>;
}

export function WorkflowForm({ task, locale, request, change, onSaved, onCancel, investmentOptions = [] }) {
  const { t, number } = locale;
  const { fields, kind } = task;
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const latest = useRef(task);
  latest.current = task;
  const readback = preview?.task.fields === fields ? preview : null;

  function input(key, label, type = 'text', props = {}) {
    return <label key={key}>{t(label)}<input type={type} value={fields[key] ?? ''} onChange={event => change(key, event.target.value)} {...props} /></label>;
  }

  function select(key, label, choices, optional = false) {
    return <label key={key}>{t(label)}<select value={fields[key] ?? ''} onChange={event => change(key, event.target.value)} required={!optional}>
      {(optional || !fields[key]) && <option value="">{t(optional ? 'Unanswered' : 'Choose an option')}</option>}
      {Object.entries(choices).map(([value, name]) => <option key={value} value={value}>{t(name)}</option>)}
    </select></label>;
  }

  async function prepare(event) {
    event.preventDefault();
    setError('');
    setBusy(true);
    try {
      const values = payloadFor(task);
      const detail = kind === 'goal' ? await request('plan/goal-comparison', values, 'POST') : null;
      if (latest.current.fields === fields) {
        setPreview({ task, values, detail });
      }
    } catch (failure) {
      if (latest.current.fields === fields) setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!readback || busy) return;
    setBusy(true);
    setError('');
    try {
      const path = kind === 'goal' && task.key ? `plan/goals/${task.key}` : workflowPaths[kind];
      const method = kind === 'goal' && !task.key ? 'POST' : 'PUT';
      const saved = await request(path, readback.values, method);
      onSaved(task, saved);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  const scopedBuckets = Object.keys(buckets);
  const targetTotal = scopedBuckets.reduce((sum, key) => sum + Number(fields[key] || 0), 0);

  return <form className="workflow-form" onSubmit={prepare}>
    <fieldset disabled={busy || Boolean(readback)}>
      <div className="workflow-fields">
        {kind === 'goal' && <>
          {input('name', 'Goal name', 'text', { required: true, maxLength: 100 })}
          {input('target_amount', 'Target amount (₹)', 'number', { required: true, min: 0.01, step: 0.01 })}
          {input('target_date', 'Target date', 'date', { required: true })}
          <div className="section-actions goal-horizons" role="group" aria-label={t('Time horizon')}>
            {[1, 3, 5, 10].map(years => <button className="secondary" type="button" key={years}
              onClick={() => change('target_date', goalDateInYears(years))}>
              {t(years === 1 ? '1 year' : '{count} years', { count: number(years) })}
            </button>)}
          </div>
          {input('earmarked_amount', 'Already earmarked (₹)', 'number', { min: 0, step: 0.01 })}
          {input('contribution_amount', 'Contribution (₹)', 'number', { min: 0, step: 0.01 })}
          {select('cadence', 'Contribution frequency', { monthly: 'Monthly', weekly: 'Weekly' })}
          {select('risk_tolerance', 'Risk tolerance for this goal', { low: 'Low', medium: 'Medium', high: 'High' }, true)}
          {select('cash_access', 'When you need the money', { early: 'May need it early', at_goal: 'At the goal date' }, true)}
          {select('instrument_option', 'Return scenario', Object.fromEntries(investmentOptions.map(item => [item.id, item.name])), true)}
        </>}
        {kind === 'profile' && <>
          {input('age', profileFields.age, 'number', { min: 18, max: 120, step: 1 })}
          {['willingness', 'capacity'].map(key => select(key, profileFields[key], { low: 'Low', medium: 'Medium', high: 'High' }, true))}
        </>}
        {kind === 'target' && <>
          <p>{t('Recorded portfolio')}</p>
          {scopedBuckets.map(key => input(key, t(buckets[key]) + ' (%)', 'number', { min: 0, max: 100, step: 0.01 }))}
          {input('band', 'Drift band (percentage points)', 'number', { required: true, min: 0.01, max: 100, step: 0.01 })}
          <p role="status">{t('Remaining to allocate')} · {number(100 - targetTotal)}%</p>
        </>}
      </div>
    </fieldset>
    {kind === 'profile' && fields.willingness && fields.capacity && fields.willingness !== fields.capacity
      && <p>{t('Review the difference between willingness and capacity before saving.')}</p>}
    {readback && <div className="analysis-card">
      {kind === 'goal' ? <GoalsComparison comparison={readback.detail} locale={locale} />
        : <p>{t(kind === 'target' ? 'Confirm this allocation and drift band.' : 'Confirm these investor profile details.')}</p>}
    </div>}
    {error && <p className="error" role="alert">{t(error)}</p>}
    <div className="section-actions">
      {readback ? <>
        <button type="button" onClick={save} disabled={busy}>{t('Confirm and save')}</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => { setPreview(null); setError(''); }}>{t('Edit')}</button>
      </> : <button type="submit" disabled={busy}>{t('Preview')}</button>}
      <button type="button" className="secondary" disabled={busy} onClick={onCancel}>{t('Cancel')}</button>
    </div>
  </form>;
}

function GoalsList({ goals, locale, editGoal, showComparison = false }) {
  const { t, formatDate, formatCost } = locale;
  if (!goals.length) return <p className="muted">{t('No goals saved.')}</p>;
  return <div className="workflow-grid">{goals.map(goal => <article className="analysis-card" key={goal.id}>
    <h3>{goal.name}</h3>
    <p>{formatCost(goal.earmarked_paise)} / {formatCost(goal.target_paise)} · {formatDate(goal.target_date)}</p>
    <progress max={goal.target_paise} value={Math.min(goal.earmarked_paise, goal.target_paise)} aria-label={t('Goal progress')} />
    {goal.comparison && <details open={showComparison || undefined}><summary>{t('Compare options')}</summary>
      {showComparison && <p>{t('Contribution (₹)')} · {formatCost(goal.contribution_paise)}</p>}
      <GoalsComparison comparison={goal.comparison} locale={locale} /></details>}
    {editGoal && <button className="secondary" type="button" onClick={() => editGoal(goal)}>{t('Edit goal')}</button>}
  </article>)}</div>;
}

const allocationStatus = {
  no_target: 'No target mix is saved.',
  partial: 'Some holdings lack a usable mark. Portfolio-wide weights are pending.',
  stale: 'The latest simulated mark is more than seven days old.',
  empty: 'An allocation requires a positive portfolio value.',
};

export function Allocation({ report, locale, acknowledge }) {
  const { t, formatDate, percent, number } = locale;
  const { snapshot, target, rows, alerts, status } = report;
  return <div className="workflow-allocation">
    <p className="muted">{t(snapshot.basis)} · {snapshot.as_of ? formatDate(snapshot.as_of) : '—'} ·
      {' '}{t('{priced} of {total} holdings valued', { priced: number(snapshot.priced_holdings), total: number(snapshot.holdings) })}</p>
    {status !== 'ready' && <p>{t(allocationStatus[status])}</p>}
    {!!snapshot.excluded.length && <p>{t('Unpriced holdings')} · {snapshot.excluded.join(', ')}</p>}
    {target && <p>{t('Drift band (percentage points)')} · {number(target.band_bps / 100)}</p>}
    {!!rows.length && <div className="table-wrap"><table>
      <thead><tr><th scope="col">{t('Asset type')}</th><th scope="col">{t('Actual')}</th>
        <th scope="col">{t('Target')}</th><th scope="col">{t('Drift (pp)')}</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.bucket}>
        <th scope="row">{t(buckets[row.bucket])}</th>
        <td>{row.actual_bps == null ? '—' : <>{percent(row.actual_bps / 10_000)}
          <progress max={10_000} value={row.actual_bps} aria-label={t('Actual')} /></>}</td>
        <td>{percent(row.target_bps / 10_000)}<progress max={10_000} value={row.target_bps} aria-label={t('Target')} /></td>
        <td>{row.drift_bps == null || status !== 'ready' ? '—' : `${row.drift_bps > 0 ? '+' : ''}${number(row.drift_bps / 100)}`}</td>
      </tr>)}</tbody>
    </table></div>}
    {!!alerts?.length && <ul className="analysis-points">
      {alerts.map(alert => <li key={alert.id}>
        <strong>{t(buckets[alert.bucket])}</strong> · {t('Outside target band')} · {formatDate(alert.as_of)}
        {acknowledge && !alert.read && <button className="secondary" type="button" onClick={() => acknowledge(alert.id)}>{t('Mark as read')}</button>}
      </li>)}
    </ul>}
  </div>;
}

export function PlanWorkspace({ plan, reports, locale, open, acknowledge }) {
  const { t, formatDate, number } = locale;
  const [selected, setSelected] = useState('');
  const priority = { high: 0, normal: 1, low: 2 };
  const goals = [...plan.goals].sort((left, right) => priority[left.priority] - priority[right.priority]
    || left.target_date.localeCompare(right.target_date));
  const goal = goals.find(item => item.id === selected) || goals[0];
  const profile = plan.profile;
  const ceiling = goal?.guidance?.risk_limit;
  const profileLabels = {
    low: 'Low', medium: 'Medium', high: 'High', limited: 'Limited', some: 'Some', experienced: 'Experienced',
    early: 'May need it early', at_goal: 'At the goal date',
  };
  return <div className="workflow-grid investment-plan">
    <div className="plan-summary-grid">
      <section className="panel workflow-panel plan-goals">
        <div className="workflow-heading"><h2>{t('Your goals')}</h2>
          <button type="button" onClick={() => open(emptyTask('goal'))}>{t('Add a goal')}</button></div>
        {goals.length > 1 && <div className="section-actions" role="group" aria-label={t('Choose a goal')}>
          {goals.map(item => <button className="secondary" key={item.id} aria-pressed={goal.id === item.id}
            onClick={() => setSelected(item.id)} type="button">{item.name}</button>)}
        </div>}
        {goal ? <GoalDashboard key={goal.id} goal={goal} locale={locale} instruments={plan.instruments} edit={() => open(emptyTask('goal', goal))}
          comparison={<GoalsComparison comparison={goal.comparison} locale={locale} />} />
          : <p className="muted">{t('Add a goal amount and date to see a funding plan.')}</p>}
      </section>
      <section className="panel workflow-panel plan-profile">
        <div className="workflow-heading"><h2>{t('Investor profile')}</h2>
          <button className="secondary" type="button" onClick={() => open(emptyTask('profile', profile))}>{t('Edit')}</button></div>
        <dl className="plan-profile-metrics">
          <div><dt>{t('Age')}</dt><dd>{profile?.age == null ? '—' : number(profile.age)}</dd></div>
          <div><dt>{t('Risk limit')}</dt><dd>{ceiling ? t(profileLabels[ceiling]) : '—'}</dd></div>
        </dl>
        <dl className="plan-profile-details">
          <div><dt>{t(goal?.risk_tolerance ? 'Risk tolerance for this goal' : profileFields.willingness)}</dt>
            <dd>{t(profileLabels[goal?.risk_tolerance || profile?.willingness] || '—')}</dd></div>
          <div><dt>{t(profileFields.capacity)}</dt><dd>{t(profileLabels[profile?.capacity] || '—')}</dd></div>
        </dl>
        {profile?.updated_on && <p className="muted">{t('Updated')} · {formatDate(profile.updated_on)}</p>}
        <p className="plan-note">{goal?.guidance?.risk_conflict
          ? t('Your willingness and capacity differ. The plan uses the lower limit.')
          : !profile?.willingness || !profile?.capacity
            ? t('Add your willingness and capacity to refine the instrument comparison.')
            : t('The risk limit uses willingness and capacity. Age informs eligibility and the goal timeline.')}</p>
      </section>
    </div>
    <section className="panel workflow-panel">
      <div className="workflow-heading"><h2>{t('Compare instruments')}</h2>
        {goal && <p className="muted">{goal.name} · {formatDate(goal.target_date)}</p>}</div>
      <InstrumentComparison instruments={plan.instruments} goal={goal} locale={locale} />
    </section>
    {goal?.alignment && <section className="panel workflow-panel">
      <h2>{t('Portfolio alignment')}</h2>
      <p className="plan-note"><strong>{t({
        empty: 'Record holdings to check alignment.', profile_needed: 'Set a risk tolerance and loss capacity to check alignment.',
        aligned: 'Assessed holdings are within the goal’s risk and timing filters.',
        partial: 'Some holdings could not be assessed.', review: 'Some holdings exceed this goal’s risk or timing filters.',
      }[goal.alignment.status])}</strong></p>
      {goal.alignment.outside.length > 0 && <p>{t('Review holdings')} · {goal.alignment.outside.join(', ')}</p>}
      {goal.alignment.unknown.length > 0 && <p>{t('Unassessed holdings')} · {goal.alignment.unknown.join(', ')}</p>}
      <p className="muted">{t('This checks your recorded holdings. Goal progress uses the money you have set aside.')}</p>
    </section>}
    <section className="panel workflow-panel">
      <div className="workflow-heading"><h2>{t('Target allocation')}</h2>
        <button className="secondary" type="button" disabled={!reports} onClick={() => open(emptyTask('target', reports.recorded.target))}>{t('Edit target')}</button></div>
      {reports && <Allocation report={reports.recorded} locale={locale} acknowledge={acknowledge} />}
    </section>
  </div>;
}

export function useWorkspaceData(request, page, holdings, refresh) {
  const [data, setData] = useState({});
  useEffect(() => {
    let active = true;
    const jobs = [
      ['plan', 'plan'],
      ['reports', 'plan/allocation', {}],
      ...(page === '/trade' ? [['trade', 'trade']] : []),
    ];
    for (const [key, path, body] of jobs) {
      request(path, body, body === undefined ? 'GET' : 'POST').then(result => {
        if (active) setData(previous => ({ ...previous, [key]: result, [key + 'Error']: '' }));
      }).catch(failure => {
        if (active) setData(previous => ({ ...previous, [key + 'Error']: failure.message }));
      });
    }
    return () => { active = false; };
  }, [request, page, holdings, refresh]);
  return data;
}
