import { test, expect } from './fixtures.js';

for (const existing of [false, true]) {
  test(`profile keeps optional preferences and hides retired fields (${existing ? 'saved' : 'missing'} difficulty)`, async ({ page }, info) => {
    let profile = {name: 'Profile Tester', skills: ['python'], interests: ['accessibility'], repositories: [], ...(existing ? {difficulty: 'Advanced', level: 'Intermediate', hours: 7.5} : {})};
    let submitted;
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      if (path === '/api/me/profile') {
        submitted = route.request().postDataJSON();
        profile = submitted;
        return route.fulfill({json: {id: 1, roles: ['contributor'], profile}});
      }
      return route.fulfill({json: ({'/api/me': {id: 1, roles: ['contributor'], profile}, '/api/me/unread': {notifications: 0, messages: 0}})[path] ?? {}});
    });
    await page.goto('/#/profile');
    await expect(page.getByLabel('Experience level', {exact: true})).toHaveCount(0);
    await expect(page.getByLabel('Weekly availability (hours)', {exact: true})).toHaveCount(0);
    const difficulty = page.getByRole('combobox', {name: 'Preferred difficulty (optional)', exact: true});
    await expect(difficulty).toHaveValue(existing ? 'Advanced' : '');
    await expect(difficulty.locator('option')).toHaveText(['Any difficulty', 'Beginner', 'Intermediate', 'Advanced']);
    await page.getByLabel('Display name', {exact: true}).fill('Updated Tester');
    await page.getByRole('button', {name: 'Save profile', exact: true}).click();
    await expect(page.getByRole('status')).toContainText('Profile saved');
    expect(submitted.difficulty).toBe(existing ? 'Advanced' : null);
    if (existing) {
      expect(submitted.level).toBe('Intermediate');
      expect(submitted.hours).toBe(7.5);
    }
    await page.reload();
    await expect(difficulty).toHaveValue(existing ? 'Advanced' : '');
    await difficulty.selectOption('Intermediate');
    await page.getByRole('button', {name: 'Save profile', exact: true}).click();
    await expect(page.getByRole('status')).toContainText('Profile saved');
    expect(submitted.difficulty).toBe('Intermediate');
    await difficulty.selectOption('');
    await page.getByRole('button', {name: 'Save profile', exact: true}).click();
    await expect(page.getByRole('status')).toContainText('Profile saved');
    expect(submitted.difficulty).toBeNull();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(info.project.use.viewport.width);
  });
}

// Offline API fixtures: these tests never need a database or an AI service.
test('basic interpretation is ignored and original issues have a concise research status', async ({ page }, info) => {
  const quote = 'The map cannot be used with a keyboard. Fix focus movement.';
  const original = {
    id: 901, title: 'Map controls', description: `## Problem\n${quote}`,
    repository: 'civic/maps', project: { name: 'Community maps', mission: 'Public geographic information.' },
    status: 'open', url: 'https://github.com/civic/maps/issues/1',
    upstream: { number: 1, assignees: [] }, source_enabled: true,
    metadata: { skills: [], topics: [], difficulty: null, effort: null },
    labels: [], explanations: [], score: null,
  };
  const enhanced = {
    ...original, id: 902, title: 'Interpreted map controls', search_match: 'source', clarifications: { questions: ['The affected component is not specified.'], review_notes: ['This review did not inspect the screenshot.'] },
    metadata: { ...original.metadata, interpretation: {
      summary: { text: 'Make the map usable without a mouse.', source_quote: quote },
      objective: { text: 'Let people navigate using keys.', source_quote: quote },
      activities: [{ text: 'Repair focus movement.', source_quote: 'Fix focus movement.' }],
      concepts: [{ text: 'accessible navigation', basis: 'inferred', source_quote: quote }],
      uncertainties: ['The affected component is not specified.'],
    } },
  };
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    const responses = {
      '/api/me': { id: 1, roles: ['contributor'], profile: { name: 'Test Contributor' } },
      '/api/me/unread': { notifications: 0, messages: 0 },
      '/api/projects': [],
      '/api/recommendations': { items: [enhanced, original, { ...original, id: 903, title: 'Missing description', description: '' }], total: 3 },
      '/api/tasks/902': enhanced,
    };
    return route.fulfill({ json: responses[path] ?? {} });
  });
  await page.goto('/#/home');
  await expect(page.getByLabel('Maximum estimated hours', { exact: true })).toHaveCount(0);
  await expect(page.getByLabel('Experience level', { exact: true })).toHaveCount(0);
  const ai = page.locator('article').filter({ has: page.getByRole('heading', { name: 'Interpreted map controls', exact: true }) });
  const plain = page.locator('article').filter({ has: page.getByRole('heading', { name: 'Map controls', exact: true }) });
  const missing = page.locator('article').filter({ has: page.getByRole('heading', { name: 'Missing description', exact: true }) });
  for (const card of [ai, plain, missing]) {
    await expect(card.getByText('AI-researched context: Not available', { exact: true })).toBeVisible();
    await expect(card.getByRole('region', { name: 'Task overview' }).getByRole('heading')).toHaveCount(0);
    await expect(card.getByRole('heading', { name: 'Suggested skills', exact: true })).toHaveCount(0);
    await expect(card.getByRole('heading', { name: 'What still needs clarification' })).toHaveCount(0);
  }
  await expect(page.getByText('Public geographic information.', { exact: true })).toHaveCount(0);
  await expect(page.getByText('Make the map usable without a mouse.', { exact: true })).toHaveCount(0);
  await expect(page.getByText('Let people navigate using keys.', { exact: true })).toHaveCount(0);
  await expect(plain.locator('.issueExcerpt')).toHaveText(`Problem ${quote}`);
  await expect(missing.locator('.issueExcerpt')).toHaveText('No description supplied.');
  await expect(plain.getByText('Not enough information to score', { exact: true })).toBeVisible();
  await expect(ai.getByRole('heading', { name: 'Interpretation evidence' })).toHaveCount(0);
  await expect(ai.getByText('This review did not inspect the screenshot.', { exact: true })).toHaveCount(0);
  const details = ai.locator('summary').filter({ hasText: 'Original issue text' });
  await details.focus();
  await page.keyboard.press('Enter');
  await expect(ai.locator('pre')).toHaveText(original.description);
  await expect(ai.getByRole('link', { name: 'View original issue on GitHub' })).toHaveAttribute('href', original.url);
  await ai.getByRole('button', { name: 'Interpreted map controls', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Interpreted map controls', exact: true })).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(info.project.use.viewport.width);
  expect(errors).toEqual([]);
});

test('main discovery combines saved context, suggested skills and the signed-in profile', async ({ page }) => {
  const item = {
    id: 91, title: 'Clarify selected map features', description: 'Please mention that the point is part of something.',
    repository: 'openstreetmap/iD', project: { name: 'OpenStreetMap iD' },
    status: 'open', url: 'https://github.com/openstreetmap/iD/issues/8695',
    upstream: { number: 8695 }, source_enabled: true, labels: [], explanations: [], score: 100,
    search_match: 'suggested_skill', metadata: { skills: ['frontend development'], topics: ['open mapping'], skill_weights: { 'frontend development': 0.5 }, research_evidence: [{ skill: 'frontend development', rationale: 'Changes the feature display.', quote: 'mention that the point is part of something' }] },
    reviewed_context: { summary: 'Explain how a point belongs to a map feature.', project: 'A community map editor.', background: 'Nodes can belong to larger mapped objects.', purpose: 'Avoid accidental deletions.', work: 'Clarify the selected feature display.', uncertainty: 'The wording needs confirmation.', sources: ['https://wiki.openstreetmap.org/wiki/Elements'], project_url: 'https://github.com/openstreetmap/iD', provenance: 'Saved public research.' },
  };
  await page.route('**/api/**', route => {
    const url = new URL(route.request().url());
    const responses = {
      '/api/me': { id: 1, roles: ['contributor'], profile: { name: 'Tester', skills: ['frontend development'], interests: ['open mapping'] } },
      '/api/me/unread': { notifications: 0, messages: 0 },
      '/api/projects': [],
      '/api/recommendations': { items: url.searchParams.get('include_suggested') === 'false' && url.searchParams.get('q') ? [] : [item], total: url.searchParams.get('include_suggested') === 'false' && url.searchParams.get('q') ? 0 : 1 },
      '/api/tasks/91': item,
    };
    return route.fulfill({ json: responses[url.pathname] ?? {} });
  });
  await page.goto('/#/home');
  await expect(page.getByRole('region', { name: 'Your matching profile' })).toContainText('frontend development');
  await expect(page.getByText('Nodes can belong to larger mapped objects.', { exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Task overview' }).getByRole('heading')).toHaveText(['What this project does', 'Motivation', 'Work described']);
  await expect(page.getByText(item.reviewed_context.purpose, { exact: true })).toBeVisible();
  await expect(page.getByText(item.reviewed_context.work, { exact: true })).toBeVisible();
  await expect(page.getByText('Matching skills: frontend development', { exact: true })).toBeVisible();
  await page.getByText('Why these skills are suggested', { exact: true }).click();
  await expect(page.getByText('Changes the feature display.', { exact: true })).toBeVisible();
  await page.getByLabel('Search', { exact: true }).fill('frontend');
  await expect(page.getByText('1 matching issues', { exact: true })).toBeVisible();
  const filtered = page.waitForResponse(r => r.url().includes('/api/recommendations?') && new URL(r.url()).searchParams.get('include_suggested') === 'false');
  await page.getByLabel('Include suggested skills, civic causes, and inferred concepts in search').uncheck();
  await filtered;
  await expect(page.getByRole('heading', { name: 'No issues found' })).toBeVisible();
  await page.getByLabel('Include suggested skills, civic causes, and inferred concepts in search').check();
  await expect(page.getByRole('heading', { name: item.reviewed_context.summary, exact: true })).toBeVisible();
  await page.getByRole('button', { name: item.reviewed_context.summary, exact: true }).click();
  await expect(page.getByRole('heading', { name: item.reviewed_context.summary, exact: true })).toBeFocused();
  await expect(page.getByText(item.reviewed_context.background, { exact: true })).toBeVisible();
});

test('researched background and citations appear in the actual Discover card', async ({ page }, info) => {
  const source = 'https://github.com/civic/transit#readme';
  const item = {
    id: 905, title: 'Improve transit routing', description: 'Fix keyboard navigation through the controls.',
    repository: 'civic/transit', project: { name: 'Transit planner' }, status: 'open',
    url: 'https://github.com/civic/transit/issues/5', source_enabled: true,
    metadata: { skills: ['accessibility'], topics: ['transportation', 'accessibility'], skill_weights: { accessibility: 0.5 }, civic_causes: [
      {name: 'transportation', origin: 'project', active: true, weight: 1},
      {name: 'accessibility', origin: 'ai_inferred', active: true, weight: 0.5, explanation: 'Keyboard navigation supports people who cannot use a mouse.', citations: [{source: 'https://github.com/civic/transit/issues/5', quote: 'Fix keyboard navigation through the controls.'}]},
    ] },
    matching_interests: ['accessibility'], labels: [], explanations: ['Civic interests: 5 of 20 points; matched accessibility. Each distinct cause counts once; source/project/curator causes carry weight 1, AI suggestions 0.5.'], score: 85,
    reviewed_context: {
      kind: 'ai_research', summary: 'Make the controls work with a keyboard.',
      background: 'Residents use this software to find accessible bus journeys.',
      purpose: '', work: 'Fix keyboard navigation.', sources: [source],
      provenance: 'Cached AI interpretation of collected public sources; not a human review.',
      generated_at: 1794844800,
      citations: { background: { text: 'Residents use this software to find accessible bus journeys.', citations: [{ source, quote: 'A journey planner for residents.' }] } },
    },
  };
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    return route.fulfill({ json: ({
      '/api/me': { id: 1, roles: ['contributor'], profile: { name: 'Tester', skills: ['accessibility'] } },
      '/api/me/unread': { notifications: 0, messages: 0 },
      '/api/projects': [], '/api/recommendations': { items: [item], total: 1 },
    })[path] ?? {} });
  });
  await page.goto('/#/home');
  await expect(page.getByText(item.reviewed_context.background, { exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Task overview' }).getByRole('heading')).toHaveText(['What this project does', 'Work described']);
  await expect(page.getByRole('heading', { name: 'Research evidence' })).not.toBeVisible();
  await expect(page.locator('.issueFacts')).toContainText('Project civic cause');
  await expect(page.locator('.issueFacts')).toContainText('AI-suggested civic cause');
  await expect(page.getByText('Your match: 85/100', {exact: true})).toBeVisible();
  await expect(page.getByText('Civic cause sources and evidence', {exact: true})).toHaveCount(0);
  const scoring = page.getByRole('region', {name: 'Your match', exact: true});
  await scoring.getByText('How matching works', {exact: true}).click();
  await expect(scoring.getByText('Your match score is based primarily on technical skills (80%) and civic interests (20%). AI-suggested skills and civic causes are included when available, but carry less weight than information recorded by the original source. Missing information is not counted against you.', {exact: true})).toBeVisible();
  await expect(scoring.getByText('Civic interests: accessibility', {exact: true})).toBeVisible();
  await expect(scoring.getByText('Limited information available for this match.', {exact: true})).toBeVisible();
  await expect(scoring.getByText(/of 20 points|half the weight|80\/20/)).toHaveCount(0);
  await page.getByText('Research sources', { exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Research evidence' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Source', exact: true })).toHaveAttribute('href', source);
  await expect(page.getByText(/not a human review|Evidence availability:|Last successful source update:/)).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(info.project.use.viewport.width);
});

test('research tabs preserve search, reset pagination and support keyboard navigation', async ({ page }) => {
  const requests = [];
  const original = { title: 'Map controls', description: 'Improve navigation.', repository: 'civic/maps', project: {}, status: 'open', source_enabled: true, metadata: { skills: [], topics: [] }, labels: [], explanations: [], score: null };
  await page.route('**/api/**', route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/api/recommendations') {
      requests.push(Object.fromEntries(url.searchParams));
      const researched = url.searchParams.get('researched_only') === 'true';
      const current = Number(url.searchParams.get('page'));
      const items = Array.from({length: researched ? 2 : 25}, (_,i) => ({...original, id: i + 1, ...(researched ? {reviewed_context: {summary: 'A readable map task', background: 'A shared map edited by volunteers.', sources: []}} : {})}));
      return route.fulfill({json: {items: items.slice((current-1)*12, current*12), total: items.length}});
    }
    return route.fulfill({json: ({'/api/me': {id: 1, roles: ['contributor'], profile: {name: 'Tester'}}, '/api/me/unread': {notifications: 0, messages: 0}, '/api/projects': []})[url.pathname] ?? {}});
  });
  await page.goto('/#/home');
  await expect(page.getByRole('tab', {name: 'All results', exact: true})).toHaveAttribute('aria-selected', 'true');
  await page.getByLabel('Search', {exact: true}).fill('map');
  await expect.poll(() => requests.at(-1)?.q).toBe('map');
  await page.getByRole('button', {name: 'Next', exact: true}).click();
  await expect(page.getByText('Page 2 of 3', {exact: true})).toBeVisible();
  await page.getByRole('tab', {name: 'Researched results', exact: true}).click();
  await expect(page.getByText('2 matching issues', {exact: true})).toBeVisible();
  expect(requests.at(-1)).toMatchObject({researched_only: 'true', page: '1', q: 'map'});
  await expect(page.getByLabel('Search', {exact: true})).toHaveValue('map');
  await expect(page.getByRole('tabpanel', {name: 'Researched results', exact: true})).toBeVisible();
  await expect(page.getByRole('heading', {name: 'A readable map task', exact: true})).toHaveCount(2);
  await page.getByRole('tab', {name: 'Researched results', exact: true}).focus();
  await page.keyboard.press('ArrowLeft');
  await expect(page.getByRole('tab', {name: 'All results', exact: true})).toBeFocused();
  await expect(page.getByText('25 matching issues', {exact: true})).toBeVisible();
  expect(requests.at(-1)).toMatchObject({researched_only: 'false', page: '1', q: 'map'});
});

test('match information warning reflects evidence and empty research fields stay hidden', async ({ page }) => {
  const base = { repository: 'civic/docs', status: 'open', source_enabled: true, description: 'Improve instructions.', labels: ['documentation'], source_skills: ['documentation'], project: {mission: 'Generic configured mission'}, score: 100, coverage: 100, matching_interests: [], metadata: {skills: ['documentation'], topics: ['education']}, explanations: [] };
  const items = [
    {...base, id: 991, title: 'Single skill', url: 'https://github.com/civic/docs/issues/991'},
    {...base, id: 992, title: 'Multiple skills', url: 'https://github.com/civic/docs/issues/992', metadata: {...base.metadata, skills: ['documentation', 'python']}, reviewed_context: {kind: 'ai_research', background: '', project: 'Generic research project field', work: 'Improve installation instructions.', sources: []}},
    {...base, id: 993, title: 'Incomplete evidence', url: 'https://github.com/civic/docs/issues/993', coverage: 60, metadata: {...base.metadata, skills: ['documentation', 'python']}},
  ];
  await page.route('**/api/**', route => route.fulfill({json: ({
    '/api/me': {id: 1, roles: ['volunteer'], profile: {name: 'Tester', skills: ['documentation', 'python']}},
    '/api/me/unread': {notifications: 0, messages: 0}, '/api/projects': [],
    '/api/recommendations': {items, total: items.length},
  })[new URL(route.request().url()).pathname] ?? {}}));
  await page.goto('/#/home');
  for (const item of items) {
    const card = page.locator('article').filter({has: page.getByRole('heading', {name: item.title, exact: true})});
    await expect(card.getByText('Your match: 100/100', {exact: true})).toBeVisible();
    await expect(card.getByRole('heading', {name: 'Original GitHub post labels', exact: true})).toBeVisible();
    await expect(card.getByText('Limited information available for this match.', {exact: true})).toHaveCount(item.id === 992 ? 0 : 1);
    await expect(card.getByRole('link', {name: 'View original issue on GitHub'})).toHaveAttribute('href', item.url);
    await expect(card.getByRole('heading', {name: 'What this project does'})).toHaveCount(0);
  }
  await expect(page.getByText(/Generic configured mission|Generic research project field/)).toHaveCount(0);
  await expect(page.getByText('Improve installation instructions.', {exact: true})).toBeVisible();
});

test('legacy Submitted contributions appear as In progress without rewriting history', async ({ page }) => {
  let item = {id: 77, task_id: 88, repository: 'civic/maps', title: 'Legacy contribution', url: 'https://github.com/civic/maps/issues/88', state: 'submitted', source_state: 'open', note: 'Existing notes', evidence: 'https://github.com/civic/maps/pull/9', updated_at: 1, events: [{state: 'submitted', time: 1, note: 'Historical notes'}]};
  const updates=[];
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/me/contributions/77' && route.request().method() === 'PUT') {
      const update = route.request().postDataJSON(); updates.push(update);
      item = {...item, ...update, updated_at: item.updated_at + 1};
      return route.fulfill({json: item});
    }
    return route.fulfill({json: ({
      '/api/me': {id: 1, roles: ['volunteer'], profile: {name: 'Tester'}},
      '/api/me/unread': {notifications: 0, messages: 0},
      '/api/me/contributions': [item],
    })[path] ?? {}});
  });
  await page.goto('/#/participation');
  const filter = page.getByRole('combobox', {name: 'Contribution status'});
  await expect(filter.locator('option')).toHaveText(['All', 'Interested', 'In progress', 'Completed']);
  await filter.selectOption('in_progress');
  const card = page.locator('article');
  await expect(card.getByRole('heading', {name: 'Legacy contribution'})).toBeVisible();
  await expect(card.getByRole('button', {name: 'Mark as submitted'})).toHaveCount(0);
  await expect(card.getByRole('button', {name: 'Remove from list'})).toBeVisible();
  await card.locator('summary').filter({hasText: /^Notes$/}).click();
  await expect(card.getByLabel('Notes', {exact: true})).toHaveValue('Existing notes');
  await card.getByLabel('Notes', {exact: true}).fill('Updated notes');
  await card.getByRole('button', {name: 'Save notes'}).click();
  await expect(page.getByText('Changes saved.', {exact: true})).toBeVisible();
  expect(updates[0].state).toBeUndefined();
  expect(item.state).toBe('submitted');
  expect(item.evidence).toBe('https://github.com/civic/maps/pull/9');
  await card.locator('summary').filter({hasText: 'Activity history'}).click();
  await expect(card.getByText('Historical notes', {exact: true})).toBeVisible();
  await expect(card.getByText('Submitted', {exact: true})).toHaveCount(0);
  await filter.selectOption('completed');
  await expect(card).toHaveCount(0);
});
