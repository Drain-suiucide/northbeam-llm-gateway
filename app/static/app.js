const $ = selector => document.querySelector(selector);
const speed = u => u?.generation_ns > 0 ? (u.output_tokens * 1e9 / u.generation_ns).toFixed(1) + ' tok/s' : '—';
const firstToken = u => u?.first_token_ms == null ? '—' : u.first_token_ms + ' ms';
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
    if (response.status === 401) {
      engine.replaceChildren(new Option('Pair browser in Settings', ''));
      $('#decision').textContent = 'Owner access required';
      $('#answer').textContent = 'Open Settings and pair this browser to continue.';
      return;
    }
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

const stopButton = $('#stop');
let active;
stopButton.onclick = () => active?.abort();

async function readStream(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  const answer = $('#answer');
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) throw Error('Connection interrupted.');
      const lines = (buffer + value).split('\n');
      buffer = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.error) throw Error(event.error);
        if (event.result) return event.result;
        if (event.model) {
          if (event.fallback) $('#decision').textContent = 'Switching to ' + event.model;
          $('#model').textContent = event.model;
          $('#reason').textContent = event.reason;
          $('#region').textContent = 'LOCAL';
        }
        if (event.delta) answer.append(event.delta);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

$('form').onsubmit = async event => {
  event.preventDefault();
  if (active) return;
  const controller = new AbortController();
  active = controller;
  const local = engine.value !== 'demo';
  const button = $('#send');
  const focused = document.activeElement === button;
  button.disabled = true;
  engine.disabled = true;
  button.hidden = local;
  stopButton.hidden = !local;
  if (local && focused) stopButton.focus({preventScroll: true});
  if (!local) button.textContent = 'Routing...';
  $('#extra').hidden = true;
  for (const item of document.querySelectorAll('.result dd')) item.textContent = '—';
  $('#decision').textContent = 'Routing…';
  $('#answer').textContent = '';
  const task = $('#task').value;
  if (local) $('#decision').textContent = 'Generating locally...';
  try {
    const response = await fetch(local ? '/v1/chat/stream' : '/v1/chat/completions', {
      signal: controller.signal,
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify({
        model: engine.value, project: $('#project').value, user_id: 'demo-user', task,
        prompt: $('#prompt').value, contains_pii: $('#pii').checked || null,
        quality_floor: ['classify','summarize'].includes(task) ? 0.78 : 0.9,
        simulate_provider_failure: $('#failure').checked
      })
    });
    if (!response.ok) {
      const data = await response.json();
      $('#decision').textContent = 'Request declined';
      $('#answer').textContent = typeof data.detail === 'string' ? data.detail : 'Check the project name and prompt.';
      return;
    }
    const data = local ? await readStream(response) : await response.json();
    $('#decision').textContent = data.cache_hit ? 'Exact cache hit' :
      data.fallback_used ? 'Routed via fallback' : 'Request routed';
    $('#answer').textContent = data.answer;
    $('#model').textContent = data.model;
    $('#region').textContent = data.provider_region;
    $('#reason').textContent = data.route_reason;
    $('#cost-result').textContent = data.estimated_cost_cents.toFixed(4) + '¢';
    $('#tokens').textContent = data.usage ? data.usage.input_tokens + ' / ' + data.usage.output_tokens : '—';
    $('#rate').textContent = speed(data.usage);
    $('#first').textContent = firstToken(data.usage);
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
  } catch (error) {
    const stopped = controller.signal.aborted;
    $('#decision').textContent = stopped ? 'Generation stopped' : 'Request interrupted';
    const answer = $('#answer');
    if (!answer.textContent) {
      answer.textContent = stopped ? 'Stopped before the first word.' : error.message;
    } else if (!stopped) {
      answer.append('\n\n' + error.message);
    }
  } finally {
    active = null;
    const restoreFocus = document.activeElement === stopButton;
    stopButton.hidden = true;
    button.hidden = false;
    button.disabled = false;
    if (restoreFocus) button.focus({preventScroll: true});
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
