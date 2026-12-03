import React, { useEffect, useState } from 'react';
import { api } from '../api';

function Review({ item, act, busy }) {
  const [reason, setReason] = useState('inaccurate'), [note, setNote] = useState('');
  const control = item.control;
  return <article className="panel taskCard"><h3>#{item.id} · {item.title}</h3><a href={item.url} target="_blank" rel="noreferrer">Original GitHub issue</a>
    <p>{control ? `Research status: ${control.state}` : 'No research flag'}</p>
    {control && <p>{control.reason}{control.note ? `: ${control.note}` : ''}</p>}
    <details><summary>Source description</summary><p style={{ whiteSpace: 'pre-wrap' }}>{item.description}</p></details>
    <label>Flag reason<select value={reason} onChange={e => setReason(e.target.value)} disabled={busy}>{['inaccurate', 'misleading', 'unsupported', 'outdated'].map(r => <option key={r}>{r}</option>)}</select></label>
    <label>Optional note<textarea maxLength={2000} value={note} onChange={e => setNote(e.target.value)} disabled={busy}/></label>
    <div className="taskActions"><button className="btn secondary" disabled={busy} onClick={() => act(item.id, 'flag', { reason, note })}>Flag and hide AI interpretation</button>
      {control && control.state !== 'restored' && <button className="btn secondary" disabled={busy} onClick={() => act(item.id, 'request')}>Request re-research</button>}</div>
    {item.can_restore && <details><summary>Review new validated interpretation</summary><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(item.candidate, null, 2)}</pre><button className="btn primary" disabled={busy} onClick={() => act(item.id, 'restore', { candidate_token: item.candidate_token })}>Approve restoration</button></details>}
  </article>;
}

export default function ResearchQuality({ onError }) {
  const [q, setQ] = useState(''), [items, setItems] = useState([]), [busy, setBusy] = useState(false), [error, setError] = useState(''), [message, setMessage] = useState('');
  const fail = e => { setError(e.message); if (e.status === 401) onError(e); };
  const load = async () => setItems(await api(`/admin/research-quality?q=${encodeURIComponent(q)}`));
  useEffect(() => { load().catch(fail); }, []);
  const act = async (id, action, body) => { setBusy(true); setError(''); setMessage(''); try { await api(`/admin/research-quality/${id}/${action}`, { method: 'POST', body }); await load(); setMessage(action === 'request' ? 'Re-research requested. An explicit research run is required; no AI call was made.' : action === 'restore' ? 'Validated interpretation restored.' : 'AI interpretation hidden from discovery and matching.'); } catch (e) { fail(e); } finally { setBusy(false); } };
  return <section><h2>Research quality</h2><p className="muted">Flag inaccurate AI interpretations, request re-research, and review replacements before restoring them.</p>
    <form className="taskActions" onSubmit={async e => { e.preventDefault(); setBusy(true); setError(''); try { await load(); } catch (e) { fail(e); } finally { setBusy(false); } }}><label>Issue ID or title<input value={q} onChange={e => setQ(e.target.value)}/></label><button className="btn secondary" disabled={busy}>Find issues</button></form>
    {error && <p className="msg error" role="alert">{error}</p>}{message && <p className="msg success" role="status">{message}</p>}
    {!items.length && <p className="muted">No matching issues. Leave the search empty to see flagged issues.</p>}
    {items.map(item => <Review key={item.id} item={item} act={act} busy={busy}/>)}</section>;
}
