let records = [];
let offset = 0;
let version = 0;
const size = 10;
const cents = n => n.toFixed(4) + '¢';
const route = r => r.hit ? 'Cache' : r.fallback ? 'Fallback' : 'Direct';
const dateLabel = iso => new Date(iso).toLocaleDateString('en-GB', {
  day: 'numeric', month: 'short', timeZone: 'UTC'
});

function node(tag, text = '') {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function options(selector, key, label) {
  const select = $(selector);
  const old = select.value;
  const values = [...new Set(records.map(r => r[key]))].sort();
  select.replaceChildren(new Option(label, ''), ...values.map(v => new Option(v, v)));
  if (values.includes(old)) select.value = old;
}

async function loadHistory() {
  const current = ++version;
  $('#reload').disabled = true;
  $('#notice').textContent = 'Loading requests…';
  $('#report').hidden = true;
  try {
    const response = await fetch('/v1/history', {cache: 'no-store'});
    if (!response.ok) throw Error();
    const data = await response.json();
    if (version !== current) return;
    records = data;
    options('#projects', 'project', 'All projects');
    options('#models', 'model', 'All models');
    render();
  } catch {
    if (current === version) {
      records = [];
      $('#notice').textContent = 'History unavailable. Refresh to try again.';
    }
  } finally {
    if (current === version) $('#reload').disabled = false;
  }
}

function render(start = 0) {
  offset = start;
  const days = Number($('#days').value);
  const now = new Date();
  const dates = Array.from({length: days}, (_, i) =>
    new Date(now.getTime() - (days - i - 1) * 86400000).toISOString().slice(0, 10));
  const project = $('#projects').value;
  const model = $('#models').value;
  const path = $('#routes').value;
  const rows = records.filter(r => r.at >= dates[0] && (!project || r.project === project)
    && (!model || r.model === model) && (!path || route(r) === path));
  const n = rows.length;
  $('#report').hidden = !n;
  $('#notice').textContent = '';
  if (!n) {
    if (records.length) {
      $('#notice').textContent = 'No requests match these filters.';
    } else {
      const link = node('a', 'Send a test request');
      link.href = '#router';
      $('#notice').append('No requests in the last 30 days. ', link, ' to start tracking usage.');
    }
    return;
  }
  const sum = key => rows.reduce((acc, r) => acc + r[key], 0);
  const metrics = [
    ['Requests', n], ['Estimated cost', cents(sum('cost'))],
    ['Avg. latency', Math.round(sum('latency') / n) + ' ms'],
    ['Cache hits', sum('hit') + ' / ' + n + ' · ' + Math.round(sum('hit') * 100 / n) + '%'],
    ['Fallbacks', sum('fallback')]
  ];
  $('#totals').replaceChildren(...metrics.map(([label, value]) => {
    const item = node('div', label);
    item.append(node('b', value));
    return item;
  }));
  const usage = rows.map(r => r.usage).filter(Boolean);
  const total = key => usage.reduce((n,u) => n + u[key], 0);
  const first = usage.filter(u => u.first_token_ms != null);
  const timed = usage.filter(u => u.generation_ns > 0);
  const throughput = speed({output_tokens:timed.reduce((n,u) => n + u.output_tokens,0),
    generation_ns:total('generation_ns')});
  const stats = [['Measured requests', usage.length + ' / ' + n],
    ['Input tokens', usage.length ? total('input_tokens').toLocaleString() : '—'],
    ['Output tokens', usage.length ? total('output_tokens').toLocaleString() : '—'],
    ['Generation rate', throughput],
    ['Avg. first token', first.length ? Math.round(total('first_token_ms') / first.length) + ' ms' : '—']];
  $('#tokenStats').replaceChildren(...stats.map(([label,value]) => {
    const item = node('div',label);
    item.append(node('b',value));
    return item;
  }));
  plot(rows, dates);
  $('#prev').disabled = start === 0;
  $('#next').disabled = start + size >= n;
  $('#page').textContent = (start + 1) + '–' + Math.min(n, start + size) + ' of ' + n;
  $('#rows').replaceChildren(...rows.slice(start, start + size).map(entry));
}

function plot(rows, dates) {
  const hourly = dates.length === 1;
  const bins = Array(hourly ? 24 : dates.length).fill(0);
  const models = new Map();
  for (const r of rows) {
    const i = hourly ? Number(r.at.slice(11, 13)) : dates.indexOf(r.at.slice(0, 10));
    bins[i] += r.cost;
    models.set(r.model, (models.get(r.model) || 0) + 1);
  }
  const peak = Math.max(...bins);
  const label = i => hourly ? String(i).padStart(2, '0') + ':00' : dateLabel(dates[i]);
  const describe = i => label(i) + ' · ' + cents(bins[i]);
  const range = $('#range');
  range.textContent = label(0) + ' – ' + label(bins.length - 1) + '   /   Peak ' + describe(bins.indexOf(peak));
  $('#bars').replaceChildren(...bins.map((value, i) => {
    const bar = node('div');
    bar.tabIndex = 0;
    bar.setAttribute('role', 'img');
    bar.setAttribute('aria-label', describe(i));
    bar.dataset.tip = describe(i);
    bar.style.setProperty('--level', (peak ? value / peak * 100 : 0) + '%');
    return bar;
  }));
  $('#mix').replaceChildren(...[...models].sort((a,b) => b[1]-a[1]).map(([name,count]) => {
    const line = node('div', name);
    const track = node('i');
    track.style.setProperty('--level', count / rows.length * 100 + '%');
    line.append(track, node('span', count + ' · ' + Math.round(count / rows.length * 100) + '%'));
    return line;
  }));
}

function entry(r) {
  const detail = node('details');
  const summary = node('summary');
  const values = [dateLabel(r.at) + ' ' + r.at.slice(11,19), r.project, r.task, r.model,
    route(r), r.latency + ' ms', cents(r.cost)];
  summary.append(...values.map(v => node('span', v)));
  const body = node('div');
  const trace = node('ol');
  trace.append(...r.trace.map(step => node('li', step)));
  body.append(node('b', r.region + ' · ' + r.reason), trace, node('code', 'ID ' + r.id));
  if (r.usage) body.prepend(node('p', r.usage.input_tokens + ' in / ' + r.usage.output_tokens +
    ' out · ' + speed(r.usage) + ' · First token ' + firstToken(r.usage)));
  detail.append(summary, body);
  return detail;
}

$('.filters').onchange = () => render();
$('#reload').onclick = loadHistory;
$('#reset').onclick = () => {
  for (const select of document.querySelectorAll('.filters select')) select.value = '';
  $('#days').value = '7';
  render();
};
$('#prev').onclick = () => render(offset - size);
$('#next').onclick = () => render(offset + size);

function navigate() {
  const activity = location.hash === '#activity';
  const settings = location.hash === '#routing';
  $('#routing').hidden = !settings;
  $('#router').hidden = activity || settings;
  $('#activity').hidden = !activity;
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === (settings ? '#routing' : activity ? '#activity' : '#router')) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
  window.scrollTo(0, 0);
  if (settings) loadRules();
  else if (activity) loadHistory();
  else refresh();
}
window.addEventListener('hashchange', navigate);
navigate();
