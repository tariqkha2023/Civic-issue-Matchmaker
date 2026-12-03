import React, { useEffect, useRef, useState } from 'react';
import { api } from '../api';

export default function Messages({ administrator = false, onError, onChanged }) {
  const [requests, setRequests] = useState([]), [selected, setSelected] = useState(null), [thread, setThread] = useState(null);
  const [subject, setSubject] = useState(''), [body, setBody] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const [archives, setArchives] = useState([]), [archive, setArchive] = useState(null);
  const selection = useRef(0);
  const fail = e => { setError(e.message); if (e.status === 401) onError(e); };
  const load = async () => setRequests(await api('/support'));
  useEffect(() => { Promise.all([load(), api('/messages/conversations').then(setArchives)]).catch(fail); return () => { selection.current++; }; }, []);
  const open = async id => {
    const version = ++selection.current;
    setSelected(id); setThread(null); setBody(''); setError('');
    if (id === null) return;
    try { const data = await api(`/support/${id}`); if (version === selection.current) { setThread(data); await load(); onChanged?.(); } } catch (e) { if (version === selection.current) fail(e); }
  };
  const send = async event => {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const result = await api(selected === null ? '/support' : `/support/${selected}/replies`, { method: 'POST', body: selected === null ? { subject, body } : { body } });
      setSubject(''); await load(); await open(result.id);
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const resolve = async () => {
    setBusy(true); setError('');
    try { await api(`/support/${selected}/status`, { method: 'PUT', body: { status: thread.status === 'resolved' ? 'open' : 'resolved' } }); await load(); await open(selected); }
    catch (e) { fail(e); } finally { setBusy(false); }
  };
  return <><section className="pageHead"><div><h1>{administrator ? 'Support inbox' : 'Contact Support'}</h1><p>Civic Issue Matchmaker Support</p></div></section>
    <section className="pageBody discovery">
      {error && <p className="msg error" role="alert">{error}</p>}
      <section className="panel"><h2>{administrator ? 'Support requests' : 'Your support conversations'}</h2>
        {!requests.length && <p className="muted">No support requests yet.</p>}
        <ul>{requests.map(r => <li key={r.id}><button className="btn ghost" disabled={busy} onClick={() => open(r.id)} aria-current={selected === r.id ? 'true' : undefined}>{r.subject} · {r.status}{r.unread ? ' · Unread' : ''}</button></li>)}</ul>
        <button className="btn secondary" disabled={busy} onClick={() => open(null)}>New support request</button>
      </section>
      {selected !== null && !thread ? <p role="status">Loading conversation…</p> : <section className="panel">
        <h2>{thread ? thread.subject : 'New support request'}</h2>
        {thread && <><p>Status: {thread.status}</p><ol className="historyList">{thread.messages.map(m => <li key={m.id}><strong>{m.sender}</strong><p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{m.body}</p><time>{new Date(m.created_at * 1000).toLocaleString()}</time></li>)}</ol>
          {administrator && <button className="btn secondary" disabled={busy} onClick={resolve}>{thread.status === 'resolved' ? 'Reopen request' : 'Mark resolved'}</button>}</>}
        <form className="form" onSubmit={send}>
          {selected === null && <label>Subject<input required maxLength={160} value={subject} disabled={busy} onChange={e => setSubject(e.target.value)}/></label>}
          <label>{thread ? 'Reply' : 'Message'}<textarea required maxLength={2000} rows={5} value={body} disabled={busy} onChange={e => setBody(e.target.value)}/></label>
          <button className="btn primary" disabled={busy || !body.trim() || (selected === null && !subject.trim())}>{busy ? 'Sending…' : 'Send'}</button>
        </form>
      </section>}
      {!!archives.length && <details className="panel"><summary>Archived direct messages (read only)</summary><ul>{archives.map(a => <li key={a.user_id}><button className="btn ghost" onClick={() => api(`/messages/${a.user_id}`).then(setArchive).catch(fail)}>{a.name}</button></li>)}</ul>
        {archive && <><h3>{archive.user.name}</h3>{archive.messages.map(m => <p key={m.id} style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}><strong>{m.mine ? 'You' : archive.user.name}: </strong>{m.body}</p>)}</>}
      </details>}
    </section></>;
}
