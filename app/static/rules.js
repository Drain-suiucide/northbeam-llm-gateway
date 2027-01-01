const rules = $('#rules');
const statusLine = $('#ruleStatus');
$('#baseUrl').textContent = location.origin + '/v1';
for (const select of rules.querySelectorAll('select')) {
  select.append(new Option('Auto', 'auto'), new Option('Llama 3.2 / 3B', 'llama3.2:3b'),
    new Option('Llama 3.1 / 8B', 'llama3.1:8b'));
}

function setRules(values) {
  for (const [key, value] of Object.entries(values)) {
    const field = rules.elements.namedItem(key);
    if (field.type === 'checkbox') field.checked = value;
    else field.value = value;
  }
}

function lockRules(locked) {
  for (const el of rules.querySelectorAll('fieldset,button')) el.disabled = locked;
}

let ruleRequest = 0;
async function loadRules() {
  const request = ++ruleRequest;
  lockRules(true);
  statusLine.textContent = 'Loading settings…';
  try {
    const response = await fetch('/v1/routing', {cache:'no-store'});
    if (response.status === 401) {
      statusLine.textContent = 'Pair your browser below to manage settings.';
      return;
    }
    if (!response.ok) throw Error();
    const values = await response.json();
    if (request !== ruleRequest) return;
    setRules(values);
    statusLine.textContent = '';
    lockRules(false);
  } catch {
    statusLine.textContent = 'Unable to load settings. Reload to try again.';
  }
  try {
    const models = await fetch('/v1/local-models').then(r => r.json());
    $('#installed').textContent = models.length ? 'Installed locally · ' + models.join(', ') : 'No supported local models detected.';
  } catch {
    $('#installed').textContent = 'Unable to check installed models.';
  }
}

rules.oninput = () => { statusLine.textContent = 'Unsaved changes'; };
$('#defaults').onclick = () => {
  setRules({classify:'auto', extract:'auto', answer:'auto', summarize:'auto',
    brief_limit:600, long_limit:1200, detect_complexity:true, fallback:true});
  statusLine.textContent = 'Save to apply the defaults.';
};
rules.onsubmit = async event => {
  event.preventDefault();
  const values = {};
  for (const el of rules.querySelectorAll('[name]')) {
    values[el.name] = el.type === 'checkbox' ? el.checked :
      el.type === 'number' ? el.valueAsNumber : el.value;
  }
  const request = ++ruleRequest;
  lockRules(true);
  statusLine.textContent = 'Saving…';
  try {
    const response = await fetch('/v1/routing', {method:'PUT',
      headers:{'Content-Type':'application/json'}, body:JSON.stringify(values)});
    if (!response.ok) throw Error();
    if (request === ruleRequest) statusLine.textContent = 'Saved for new Auto requests.';
  } catch {
    statusLine.textContent = 'Could not save settings. Try again.';
  } finally {
    if (request === ruleRequest) lockRules(false);
  }
};
