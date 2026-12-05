import React, { useEffect, useRef } from 'react';
import { issueSummary } from '../issueSummary';

export default function DiscoverIssue({ task: t, profile, expanded, busy, open, action, explanation, setExplanation }) {
  const heading = useRef(null);
  useEffect(() => { if (expanded) heading.current?.focus(); }, [expanded]);
  const meta = t.metadata;
  const review = t.reviewed_context;
  const questions = review ? t.clarifications?.questions || [] : [];
  const summary = review?.summary;
  const profileSkills = new Set((profile?.skills || []).map(s => s.toLowerCase()));
  const matched = meta.skills.filter(s => profileSkills.has(s.toLowerCase()));
  const limited = t.coverage == null || t.coverage < 100 || new Set(meta.skills).size < 2;
  const suggestions = (meta.research_evidence || []).filter(e => inferredSkill(e.skill));
  function inferredSkill(skill) { return meta.skills.includes(skill) && meta.skill_weights?.[skill] === 0.5; }
  const excerpt = issueSummary(t.description);
  const inferred = meta.skills.filter(s => meta.skill_weights?.[s] === 0.5);
  const causes = meta.civic_causes || [];
  const causeLabels = { source: 'Issue-specific civic cause', project: 'Project civic cause', ai_inferred: 'AI-suggested civic cause', legacy: 'Previously recorded civic cause' };
  return <article className="panel taskCard discoverIssue">
    <div className="taskHeader"><span className="eyebrow">{t.repository} · {t.upstream?.number ? `GitHub #${t.upstream.number}` : 'Archived local record'}</span><span className="issueState">{t.status || 'State unknown'}</span></div>
    <h2 ref={heading} tabIndex={expanded ? -1 : undefined}>{expanded ? summary || t.title : <button className="titleButton" disabled={busy === t.id} onClick={() => open(t)}>{summary || t.title}</button>}</h2>
    {summary && <p className="originalTitle">Original title: {t.title}</p>}
    {!summary && <p className="issueExcerpt">{excerpt || (t.description ? 'No readable prose excerpt. Expand the original issue text for details.' : 'No description supplied.')}</p>}
    <section className="issueInterpretation" aria-label="Task overview">
      {review ? <>
        <p className="muted">{review.kind === 'ai_research' ? 'AI-researched context' : 'Saved researched context'}</p>
        {review.background?.trim() && <div className="projectContext"><h3>What this project does</h3><p>{review.background}</p></div>}
        {review.purpose && <><h3>Motivation</h3><p>{review.purpose}</p></>}
        {review.work && <><h3>Work described</h3><p>{review.work}</p></>}
      </> : <p><strong>AI-researched context:</strong> Not available</p>}
    </section>
    {t.search_match && <p className="searchReason">{({source: 'Found in original posting', interpreted: 'Found in task description or reviewed metadata', suggested_skill: 'Suggested skill match', suggested_cause: 'AI-suggested civic cause match', inferred_concept: 'Found through AI-inferred related terminology; this is not a confirmed skill requirement.', background: 'Related through project background'})[t.search_match]}{t.search_related_wording ? ' · related wording' : ''}</p>}
    {review && inferred.length > 0 && <section className="suggestedSkills" aria-label="Suggested skills"><h3>Suggested skills</h3><p className="muted">Research suggestions, not confirmed requirements.</p><div className="tags">{inferred.map(s => <span key={s}>{s}</span>)}</div>{suggestions.length > 0 && <details><summary>Why these skills are suggested</summary>{suggestions.map(e => <div key={e.skill}><h4>{e.skill}</h4><p>{e.rationale}</p>{e.quote && <blockquote>{e.quote}</blockquote>}</div>)}</details>}</section>}
    {!!t.source_skills?.length && <section className="recordedSkills"><h3>Recorded skills</h3><p>{t.source_skills.join(', ')}</p></section>}
    {questions.length > 0 && <section className="interpretationUncertainty"><h3>What still needs clarification</h3><ul>{questions.map((question,i) => <li key={i}>{question}</li>)}</ul></section>}
    <dl className="issueFacts">{causes.length ? Object.entries(causeLabels).map(([origin, label]) => {
      const names = causes.filter(c => c.origin === origin).map(c => c.name);
      return names.length > 0 && <div key={origin}><dt>{label}</dt><dd>{names.join(', ')}</dd></div>;
    }) : <div><dt>Civic cause</dt><dd>{meta.topics.join(', ') || 'Unknown'}</dd></div>}</dl>
    {!!t.labels.length && <section><h3>Original GitHub post labels</h3><div className="tags">{t.labels.map(label => <span key={label}>{label}</span>)}</div></section>}
    <p className="assignmentNote">{t.upstream?.assignees?.length ? 'Assigned on GitHub: ' + t.upstream.assignees.join(', ') : 'No GitHub assignee recorded'}</p>
    <section className="matchOverview" aria-label="Your match">
      <strong>{t.score == null ? 'Not enough information to score' : `Your match: ${t.score}/100`}</strong>
      {t.score != null && <>
        <p>Matching skills: {matched.join(', ') || 'No matching skills identified'}</p>
        <p>Civic interests: {t.matching_interests?.join(', ') || 'No matching interests identified'}</p>
        {limited && <p>Limited information available for this match.</p>}
      </>}
      <p>Your match is based on your listed skills and civic interests compared with available issue information.</p>
      <details className="matchBasis"><summary>How matching works</summary><p>Your match score is based primarily on technical skills (80%) and civic interests (20%). AI-suggested skills and civic causes are included when available, but carry less weight than information recorded by the original source. Missing information is not counted against you.</p></details>
    </section>
    {t.source_error && <p className="msg error">{t.source_error} Showing the previous snapshot.</p>}
    {(!t.source_enabled || t.upstream?.available === false) && <p className="msg info">Source disabled or issue unavailable. Your history is preserved.</p>}
    <div className="taskActions">
      {t.url && <a className="btn primary" href={t.url} target="_blank" rel="noopener noreferrer">View original issue on GitHub</a>}
      <button className="btn secondary" disabled={busy === t.id || (!t.saved && t.status !== 'open')} onClick={() => action(t,'save')}>{t.saved ? 'Unsave issue' : 'Save issue'}</button>
      <button className="btn secondary" disabled={busy === t.id || (!t.tracking && (t.status !== 'open' || !t.source_enabled || t.upstream?.available === false))} onClick={() => action(t, t.tracking ? 'viewContribution' : 'track')}>{t.tracking ? 'View contribution' : 'Start contribution'}</button>
    </div>
    {review && <details><summary>Research sources</summary>
      {review.citations && <section><h3>Research evidence</h3>{['summary', 'background', 'motivation', 'work'].filter(key => review.citations[key]).map(key => <div key={key}><h4>{({summary: 'Task summary', background: 'Project background', motivation: 'Motivation', work: 'Work described'})[key]}</h4>{review.citations[key].citations.map((citation,i) => <blockquote key={i}>{citation.quote} <a href={citation.source} target="_blank" rel="noopener noreferrer">Source</a></blockquote>)}</div>)}</section>}
      <ul>{[...new Set(review.sources || [])].filter(url => url?.startsWith('https://')).map(url => <li key={url}><a href={url} target="_blank" rel="noopener noreferrer">{url}</a></li>)}</ul>
    </details>}
    <details><summary>Original issue text (Markdown)</summary><pre className="originalIssue">{t.description || 'No description supplied.'}</pre></details>
    {expanded && <section className="feedbackBox"><h3>Was this recommendation relevant?</h3><label>Feedback explanation (optional)<textarea value={explanation} maxLength={1000} onChange={e => setExplanation(e.target.value)}/></label><div className="taskActions"><button className="btn secondary" disabled={busy === t.id} onClick={() => action(t,'feedback',true)}>Relevant</button><button className="btn secondary" disabled={busy === t.id} onClick={() => action(t,'feedback',false)}>Not relevant</button></div>{t.feedback && <p className="muted">Your current rating: {t.feedback.relevant ? 'Relevant' : 'Not relevant'}. {t.feedback.explanation}</p>}</section>}
  </article>;
}
