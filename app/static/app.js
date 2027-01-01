const $ = selector => document.querySelector(selector);
const engine = $('#engine');
engine.onchange = () => {
  const local = engine.value !== 'demo';
  if (local) $('#failure').checked = false;
  $('#failure').disabled = local;
  $('#failure').parentElement.hidden = local;
};

async function detectModels() {
  const demo = new Option('Simulation / automatic routing', 'demo');
  try {
    const response = await fetch('/v1/local-models');
    if (!response.ok) throw Error();
    const models = await response.json();
    const auto = models.length ? [new Option('Auto / local Ollama', 'auto')] : [];
    engine.replaceChildren(...auto, ...models.map(m => new Option('Ollama / ' + m + ' (local)', m)), demo);
  } catch {
    engine.replaceChildren(demo);
  }
  engine.selectedIndex = 0;
  engine.onchange();
  engine.disabled = false;
  $('#send').disabled = false;
}
detectModels();

async function refresh() {
  try {
    const response = await fetch('/v1/dashboard');
    if (!response.ok) throw Error();
    const s = await response.json();
    $('#req').textContent = s.requests_today;
    $('#cost').textContent = s.cost_today_cents.toFixed(4) + '¢';
    $('#cache').textContent = Math.round(s.cache_hit_rate * 100) + '%';
  } catch {
    for (const id of ['req','cost','cache']) $('#' + id).textContent = '—';
  }
}

$('form').onsubmit = async event => {
  event.preventDefault();
  const button = $('#send');
  button.disabled = true;
  engine.disabled = true;
  button.textContent = 'Routing…';
  $('#extra').hidden = true;
  for (const item of document.querySelectorAll('.result dd')) item.textContent = '—';
  $('#decision').textContent = 'Routing…';
  $('#answer').textContent = '';
  const task = $('#task').value;
  if (engine.value !== 'demo') {
    $('#decision').textContent = 'Generating locally...';
    $('#answer').textContent = engine.value === 'auto'
      ? 'Selecting a local model and generating the answer.'
      : 'Ollama may take a moment to load ' + engine.value + '.';
  }
  try {
    const response = await fetch('/v1/chat/completions', {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({
        model: engine.value, project: $('#project').value, user_id: 'demo-user', task,
        prompt: $('#prompt').value, contains_pii: $('#pii').checked || null,
        quality_floor: ['classify','summarize'].includes(task) ? 0.78 : 0.9,
        simulate_provider_failure: $('#failure').checked
      })
    });
    const data = await response.json();
    if (!response.ok) {
      $('#decision').textContent = 'Request declined';
      $('#answer').textContent = typeof data.detail === 'string' ? data.detail : 'Check the project name and prompt.';
      return;
    }
    $('#decision').textContent = data.cache_hit ? 'Exact cache hit' :
      data.fallback_used ? 'Fallback activated' : 'Request routed';
    $('#answer').textContent = data.answer;
    $('#model').textContent = data.model;
    $('#region').textContent = data.provider_region;
    $('#reason').textContent = data.route_reason;
    $('#cost-result').textContent = data.estimated_cost_cents.toFixed(4) + '¢';
    $('#latency').textContent = data.latency_ms + ' ms';
    $('#redacted').textContent = data.redacted_prompt;
    $('#trace-list').replaceChildren(...data.trace.map(message => {
      const item = document.createElement('li');
      item.textContent = message;
      return item;
    }));
    $('#extra').hidden = false;
    refresh();
    if (!$('#activity').hidden) loadHistory();
  } catch {
    $('#decision').textContent = 'Gateway unavailable';
    $('#answer').textContent = 'Check the connection before retrying.';
  } finally {
    button.disabled = false;
    engine.disabled = false;
    button.textContent = 'Route request';
  }
};

$('#check').onclick = async function () {
  this.disabled = true;
  const output = $('#outcome');
  output.textContent = 'Waiting for local endpoints…';
  try {
    const response = await fetch('/v1/transport-check', {method: 'POST'});
    const result = await response.json();
    output.textContent = response.ok
      ? [result.state, result.detail, 'Attempts: ' + result.attempts,
         result.state === 'outcome_unknown' ? 'Processing possible. No replay.' : ''].join(' ')
      : result.detail;
  } catch {
    output.textContent = 'Check unavailable. Verify endpoint logs before retrying.';
  } finally {
    this.disabled = false;
  }
};
