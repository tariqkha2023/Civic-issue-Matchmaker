import React, { useEffect, useRef, useState } from 'react';
import { api } from '../api';
const labels = { interested: 'Interested', in_progress: 'In progress', completed: 'Completed' };

const visibleState = state => state === 'submitted' ? 'in_progress' : state;

function Activity({ item, onUpdate, onArchive, busy, selected }) {
  const heading = useRef(null);
  const [evidence, setEvidence] = useState(item.evidence), [note, setNote] = useState(item.note);
  useEffect(() => { if (selected) { heading.current?.focus(); heading.current?.scrollIntoView({ block: 'nearest' }); } }, [selected]);
  const actions = {
    interested: [['in_progress', 'Start work']],
    in_progress: [['completed', 'Mark complete']],
    completed: [],
  }[visibleState(item.state)] || [];
  const changes = { evidence, note, expected_version: item.updated_at };
  return <article className="panel taskCard" id={`contribution-${item.id}`}>
    <span className="eyebrow">{item.repository}</span><h2 ref={heading} tabIndex={selected ? -1 : undefined}>{item.title}</h2>
    <div className="tags"><span>{labels[visibleState(item.state)]}</span><span>GitHub: {item.source_state === 'open' ? 'Open' : item.source_state === 'closed' ? 'Closed' : 'Unknown'}</span></div>
    {item.url && <p><a href={item.url} target="_blank" rel="noopener noreferrer">View on GitHub</a></p>}
    {item.state === 'completed' && <p className="muted">Completion is self-reported.</p>}
    <details><summary>Notes</summary><label htmlFor={`notes-${item.id}`}>Notes</label><textarea id={`notes-${item.id}`} value={note} maxLength={1000} onChange={e => setNote(e.target.value)}/><button className="btn secondary" disabled={busy} onClick={() => onUpdate(item, changes)}>Save notes</button></details>
    {item.state !== 'interested' && <details><summary>GitHub contribution link</summary><label htmlFor={`link-${item.id}`}>GitHub contribution link</label><input id={`link-${item.id}`} value={evidence} maxLength={2000} placeholder="https://github.com/owner/repo/pull/123" onChange={e => setEvidence(e.target.value)}/><button className="btn secondary" disabled={busy} onClick={() => onUpdate(item, changes)}>Save link</button></details>}
    <div className="taskActions">{actions.map(([state, label]) => <button key={state} className="btn secondary" disabled={busy} onClick={() => onUpdate(item, { ...changes, state })}>{label}</button>)}<button className="btn ghost" disabled={busy} onClick={() => onArchive(item)}>Remove from list</button></div>
    <details><summary>Activity history</summary><ol className="historyList">{item.events.map((event, i) => <li key={i}><strong>{event.action === 'details_updated' ? 'Notes or link updated' : event.action === 'archived' ? 'Removed from list' : event.state === 'withdrawn' ? 'Removed from list' : labels[visibleState(event.state)] || event.state}</strong> · {new Date(event.time * 1000).toLocaleString()}<span>{event.note || (event.action === 'archived' ? '' : event.basis)}</span></li>)}</ol></details>
  </article>;
}

export default function Participation({ onError, selectedTask }) {
  const [items, setItems] = useState(null), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('all'), [message, setMessage] = useState('');
  const load = () => api('/me/contributions').then(setItems);
  const fail = e => { setError(e.message); if (e.status === 401) onError(e); };
  useEffect(() => { load().catch(fail); }, []);
  const change = async (item, body, archive = false) => {
    setBusy(true); setError(''); setMessage('');
    try {
      await api(`/me/contributions/${item.id}${archive ? '/archive' : ''}`, { method: archive ? 'POST' : 'PUT', body });
      await load(); setMessage(archive ? 'Removed from list.' : body.state ? 'Contribution updated.' : 'Changes saved.');
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const visible = (items || []).filter(item => !item.archived_at && item.state !== 'withdrawn' && (status === 'all' || visibleState(item.state) === status));
  return <><section className="pageHead"><div><h1>My contributions</h1><p>Keep track of your planned, active and completed contributions.</p></div></section>
    <section className="pageBody discovery">
      <p className="muted">Contributions are managed on GitHub. This page is for personal tracking.</p>
      <label htmlFor="contribution-status">Contribution status</label><select id="contribution-status" value={status} onChange={e => setStatus(e.target.value)}><option value="all">All</option>{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
      {error && <p className="msg error" role="alert">{error}</p>}{message && <p className="msg success" role="status">{message}</p>}
      {!items ? <p role="status">Loading contributions…</p> : !visible.length ? <p className="panel">{items.length ? 'No contributions with this status.' : 'Start a contribution from Discover or Saved issues.'}</p> : visible.map(item => <Activity key={item.id + ':' + item.updated_at} item={item} selected={item.task_id === selectedTask} onUpdate={change} onArchive={item => change(item, { expected_version: item.updated_at }, true)} busy={busy}/>)}
    </section></>;
}
