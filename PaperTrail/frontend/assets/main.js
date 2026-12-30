import { mountPaperScene } from './scene.js';

const $ = (selector, root = document) => root.querySelector(selector);
const state = { papers: [], busy: false };

function escapeHTML(value = '') {
  return String(value).replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[character]));
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  let data;
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status}).`);
  return data;
}

function toast(message, kind = 'info') {
  const node = $('#toast');
  node.textContent = message;
  node.dataset.kind = kind;
  node.classList.add('visible');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.remove('visible'), 3400);
}

async function loadLibrary() {
  const list = $('#paper-list');
  list.innerHTML = '<p class="loading">Loading local collection…</p>';
  try {
    state.papers = await api('/api/papers');
    $('#library-count').textContent = `${state.papers.length} indexed paper${state.papers.length === 1 ? '' : 's'}`;
    if (!state.papers.length) {
      list.innerHTML = '<div class="empty-library"><span>NO SOURCES YET</span><p>Add two papers to begin a grounded comparison.</p></div>';
      return;
    }
    list.innerHTML = state.papers.map((paper, index) => `<article class="paper-row"><span class="paper-number">${String(index + 1).padStart(2, '0')}</span><div class="paper-copy"><h3>${escapeHTML(paper.title || paper.filename)}</h3><p>${escapeHTML(paper.filename || 'Source document')} · ${Number(paper.page_count || 0)} pages · ${Number(paper.chunk_count || 0)} passages</p></div><button class="remove-paper" type="button" data-remove-paper="${escapeHTML(paper.id)}" aria-label="Remove ${escapeHTML(paper.title || paper.filename)}">Remove</button></article>`).join('');
  } catch (error) {
    list.innerHTML = `<div class="empty-library error-state"><span>LIBRARY UNAVAILABLE</span><p>${escapeHTML(error.message)} Check that the local API is running, then refresh.</p></div>`;
  }
}

async function loadRuns() {
  const target = $('#run-list');
  target.innerHTML = '<p class="loading">Loading recent runs…</p>';
  try {
    const runs = await api('/api/runs');
    target.innerHTML = runs.length ? runs.map(run => `<article class="run-row"><span class="run-date">${escapeHTML(run.created_at || 'Recent')}</span><p>${escapeHTML(run.question || 'Untitled question')}</p><span class="run-meta">${Number(run.tool_calls || 0)} calls · ${(Number(run.latency_ms || 0) / 1000).toFixed(1)} sec</span></article>`).join('') : '<p class="empty-library">No saved runs yet.</p>';
  } catch (error) {
    target.innerHTML = `<p class="error-inline">Recent runs unavailable: ${escapeHTML(error.message)}</p>`;
  }
}

function renderCoverage(result) {
  const items = result.evidence_coverage || [];
  if (!items.length) return '';
  return `<section class="coverage-block"><div class="block-head"><span>Evidence coverage</span><span>${(result.evidence_gaps || []).length ? `${result.evidence_gaps.length} GAP(S)` : 'COMPLETE'}</span></div>${items.map(item => {
    const source = (result.sources || []).findIndex(row => row.paper_id === item.paper_id);
    return `<div class="coverage-row"><b>${item.covered ? '✓' : '—'}</b><span>${escapeHTML(item.title)}<small>${escapeHTML(item.section)} · ${item.covered ? `${item.chunk_ids.length} passage(s)` : 'evidence not found'}</small></span>${source >= 0 ? `<a href="#evidence-${source + 1}" aria-label="Open ${escapeHTML(item.title)} evidence">↗</a>` : ''}</div>`;
  }).join('')}</section>`;
}

function renderWinner(scorecard) {
  if (!scorecard) return '';
  const dimensions = [
    ['question_fit', 'Question fit'],
    ['method_rigor', 'Method rigor'],
    ['evidence_strength', 'Evidence strength'],
    ['transparency_and_limitations', 'Transparency / limits'],
  ];
  const decision = scorecard.status === 'winner_selected'
    ? `Recommended · ${escapeHTML(scorecard.winner_title)}`
    : scorecard.status === 'no_clear_winner' ? 'No clear winner in the available evidence' : 'Not enough cited evidence to choose';
  return `<section class="winner-block"><div class="block-head"><span>Weighted comparison</span><span>${decision}</span></div><p class="rubric-line">Fit 30% <i>·</i> method 25% <i>·</i> evidence 25% <i>·</i> transparency / limitations 20%</p><div class="score-grid"><div class="score-head"><span>Paper</span>${dimensions.map(([key, label]) => `<span>${label}<small>${Number(scorecard.weights?.[key] || 0)}%</small></span>`).join('')}<span>Weighted</span></div>${(scorecard.papers || []).map(paper => `<div class="score-row"><b>${escapeHTML(paper.title)}<small>${Number(paper.weight_covered || 0)}% weight supported</small></b>${dimensions.map(([key]) => { const item = paper.scores?.[key] || {}; const citations = (item.citations || []).map(number => `<a href="#evidence-${Number(number)}">[${Number(number)}]</a>`).join(' '); return `<span>${item.score == null ? '—' : `${Number(item.score).toFixed(1)} / 10`}<small>${citations || 'No cited score'}</small></span>`; }).join('')}<strong>${paper.weighted_score == null ? '—' : `${Number(paper.weighted_score).toFixed(2)} / 10`}</strong></div>`).join('')}</div><p class="decision-rule">A winner needs ≥75% of rubric weight supported for each paper and a lead of at least 0.5 points.</p></section>`;
}

function renderEvidence(sources = []) {
  if (!sources.length) return '<div class="empty-evidence">No passages were returned. Try a more specific question or add the missing paper.</div>';
  return sources.map((source, index) => {
    const location = source.page ? `p. ${escapeHTML(source.page)}` : 'page unavailable';
    const signals = [
      source.dense_score != null ? `VECTOR ${Number(source.dense_score).toFixed(2)}` : '',
      source.keyword_score != null ? 'LEXICAL' : '',
      source.rrf_score != null ? `RRF ${Number(source.rrf_score).toFixed(4)}` : '',
      source.score != null ? `FUSED ${Number(source.score).toFixed(2)}` : '',
    ].filter(Boolean);
    const sourceLink = source.source_url || source.url;
    return `<article class="evidence-card" id="evidence-${index + 1}"><div class="evidence-index">[${index + 1}]</div><div class="evidence-main"><h4>${escapeHTML(source.title || 'Untitled paper')}</h4><p>${escapeHTML(source.section || 'Paper text')} · ${location} · ${escapeHTML(source.filename || '')}</p><div class="signal-list">${signals.map(signal => `<span>${escapeHTML(signal)}</span>`).join('')}</div><blockquote>${escapeHTML((source.text || '').slice(0, 1000))}${(source.text || '').length > 1000 ? '…' : ''}</blockquote>${sourceLink ? `<a class="source-link" href="${escapeHTML(sourceLink)}" target="_blank" rel="noreferrer">Open source ↗</a>` : ''}<small>Paper ${escapeHTML(source.paper_id || 'external')} · Chunk ${escapeHTML(source.chunk_id || 'n/a')}</small></div></article>`;
  }).join('');
}

function renderTrace(trace = []) {
  if (!trace.length) return '';
  return `<details class="trace-block"><summary>Route trace <span>${trace.filter(step => step.kind === 'tool').length} retrieval step(s)</span></summary>${trace.map((step, index) => `<div class="trace-row"><span>${String(index + 1).padStart(2, '0')}</span><div><b>${escapeHTML(step.tool || step.kind || 'agent step')}</b><small>${escapeHTML(step.reason || step.query || '')}</small></div><i>${Number(step.result_count || 0)} results${step.latency_ms ? ` · ${Number(step.latency_ms)} ms` : ''}</i></div>`).join('')}</details>`;
}

function renderAnswer(result) {
  const answer = $('#answer-area');
  const provider = ({ lyzr: 'LYZR SYNTHESIS', gemini: 'GEMINI SYNTHESIS', gemini_fallback: 'GEMINI FALLBACK', evidence_only: 'EVIDENCE ONLY' })[result.synthesis_provider] || 'GROUNDED SYNTHESIS';
  answer.innerHTML = `<div class="result-meta"><span>${escapeHTML(provider)}</span><span>${Number(result.tool_calls || 0)} retrieval calls · ${(Number(result.latency_ms || 0) / 1000).toFixed(1)} sec</span></div>${renderCoverage(result)}${renderWinner(result.winner_scorecard)}<section class="answer-copy"><div class="block-head"><span>Answer</span><span>${(result.sources || []).length} SOURCE(S)</span></div><p>${escapeHTML(result.answer || 'No answer text returned.')}</p></section><section class="evidence-section"><div class="block-head"><span>Retrieved passages</span><span>HYBRID RRF</span></div>${renderEvidence(result.sources || [])}</section>${renderTrace(result.trace || [])}`;
}

function renderEvaluation(result) {
  const target = $('#evaluation-results');
  const summary = result.summary || {};
  target.innerHTML = `<div class="evaluation-summary"><b>${Number(result.count || 0)} questions completed</b><span>Baseline ${(Number(summary.baseline_mean_latency_ms || 0) / 1000).toFixed(1)} sec · Agent ${(Number(summary.agent_mean_latency_ms || 0) / 1000).toFixed(1)} sec</span></div>${(result.results || []).map((row, index) => {
    const card = row.agent?.winner_scorecard;
    const recommendation = card?.winner_title ? ` · Weighted recommendation: ${escapeHTML(card.winner_title)}` : '';
    return `<article class="evaluation-row"><span class="eyebrow">QUESTION ${String(index + 1).padStart(2, '0')} · ${escapeHTML(row.category || 'uncategorized')}</span><h3>${escapeHTML(row.question)}</h3><p class="eval-recommendation">${card ? `${escapeHTML(card.status.replaceAll('_', ' '))}${recommendation}` : 'See agent output for the evidence-backed comparison.'}</p><div class="comparison-columns"><section><span class="eyebrow">BASELINE · ${(row.baseline?.sources || []).length} sources</span><p>${escapeHTML((row.baseline?.answer || '').slice(0, 900))}</p></section><section><span class="eyebrow">AGENT · ${(row.agent?.sources || []).length} sources</span><p>${escapeHTML((row.agent?.answer || '').slice(0, 900))}</p></section></div></article>`;
  }).join('')}`;
}

async function evaluateQuestions(event) {
  event.preventDefault();
  const questions = $('#evaluation-questions').value.split(/\r?\n/).map(question => question.trim()).filter(Boolean).slice(0, 30);
  const target = $('#evaluation-results');
  if (!questions.length) {
    target.innerHTML = '<p class="error-inline">Add at least one question.</p>';
    return;
  }
  const button = $('#evaluation-button');
  button.disabled = true;
  button.textContent = `Running ${questions.length} comparison(s)…`;
  target.innerHTML = '<div class="loading-state"><span class="spinner"></span><p>Running baseline and agent for each question…</p></div>';
  try {
    const result = await api('/api/evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ questions: questions.map(question => ({ question, category: '', expected_answer: '' })) }),
    });
    renderEvaluation(result);
    await loadRuns();
  } catch (error) {
    target.innerHTML = `<p class="error-inline">Evaluation failed: ${escapeHTML(error.message)}</p>`;
  } finally {
    button.disabled = false;
    button.textContent = 'Compare baseline and agent ↗';
  }
}

async function askQuestion(event) {
  event.preventDefault();
  if (state.busy) return;
  const question = $('#question').value.trim();
  if (question.length < 4) return;
  state.busy = true;
  const button = $('#ask-button');
  button.disabled = true;
  button.innerHTML = '<span class="spinner"></span> Searching papers…';
  $('#run-state').textContent = 'SEARCHING';
  $('#answer-area').innerHTML = '<div class="loading-state"><span class="spinner"></span><p>Retrieving passages and checking paper coverage…</p></div>';
  try {
    const result = await api('/api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }) });
    renderAnswer(result);
    $('#run-state').textContent = 'COMPLETE';
  } catch (error) {
    $('#run-state').textContent = 'ERROR';
    $('#answer-area').innerHTML = `<div class="error-state"><span>REQUEST FAILED</span><p>${escapeHTML(error.message)}</p><small>Check the local API and indexed paper library, then try again.</small></div>`;
  } finally {
    state.busy = false;
    button.disabled = false;
    button.innerHTML = 'Run evidence search <span aria-hidden="true">↗</span>';
  }
}

async function uploadFiles(files) {
  const status = $('#upload-status');
  for (const file of files) {
    status.textContent = `Indexing ${file.name}…`;
    const form = new FormData();
    form.append('file', file);
    try {
      const paper = await api('/api/papers', { method: 'POST', body: form });
      status.textContent = `Indexed ${paper.title || file.name} · ${paper.chunk_count} passages`;
      await loadLibrary();
      toast(`Added ${paper.title || file.name} to the library.`, 'success');
    } catch (error) {
      status.textContent = `${file.name}: ${error.message}`;
      toast(error.message, 'error');
    }
  }
}

async function checkHealth() {
  const indicator = $('#service-state');
  try {
    const health = await api('/api/health');
    indicator.textContent = health.retrieval_stack_ready ? 'LOCAL API · READY' : 'API READY · DEPENDENCY MISSING';
    $('.service-state').dataset.ready = String(Boolean(health.retrieval_stack_ready));
  } catch {
    indicator.textContent = 'LOCAL API · OFFLINE';
    $('.service-state').dataset.ready = 'false';
  }
}

$('#ask-form').addEventListener('submit', askQuestion);
$('#question').addEventListener('input', event => { $('#question-count').textContent = `${event.target.value.length} / 2000`; });
document.querySelectorAll('[data-prompt]').forEach(button => button.addEventListener('click', () => {
  $('#question').value = button.dataset.prompt;
  $('#question-count').textContent = `${button.dataset.prompt.length} / 2000`;
  $('#question').focus();
}));
$('#paper-files').addEventListener('change', event => {
  const files = [...(event.target.files || [])];
  if (files.length) uploadFiles(files);
  event.target.value = '';
});
$('#refresh-library').addEventListener('click', loadLibrary);
$('#refresh-runs').addEventListener('click', loadRuns);
$('#evaluation-form').addEventListener('submit', evaluateQuestions);
$('#paper-list').addEventListener('click', async event => {
  const button = event.target.closest('[data-remove-paper]');
  if (!button) return;
  button.disabled = true;
  try {
    await api(`/api/papers/${encodeURIComponent(button.dataset.removePaper)}`, { method: 'DELETE' });
    await loadLibrary();
    toast('Paper removed from the local index.', 'success');
  } catch (error) {
    button.disabled = false;
    toast(error.message, 'error');
  }
});

checkHealth();
loadLibrary();
loadRuns();
mountPaperScene($('#paper-scene'));
