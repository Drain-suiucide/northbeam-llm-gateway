function addSchema(section, label, value) {
  const panel = document.createElement('details');
  const summary = document.createElement('summary');
  summary.textContent = label;
  const code = document.createElement('pre');
  code.textContent = JSON.stringify(value, null, 2);
  panel.append(summary, code);
  document.getElementById(section).append(panel);
}
async function loadDocs() {
  const response = await fetch('/openapi.json');
  if (!response.ok) throw Error();
  const schema = await response.json();
  for (const [path, methods] of Object.entries(schema.paths)) {
    for (const [verb, endpoint] of Object.entries(methods)) {
      addSchema('paths', verb.toUpperCase() + ' ' + path, endpoint);
    }
  }
  for (const [name, type] of Object.entries(schema.components.schemas)) {
    addSchema('schemas', name, type);
  }
}
loadDocs().catch(() => document.getElementById('paths').append('Could not load the schema.'));
