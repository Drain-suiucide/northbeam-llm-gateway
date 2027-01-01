const keyStatus = $('#keyStatus');
function clearSecret() {
  $('#secret input').value = '';
  $('#secret').hidden = true;
}

async function listKeys() {
  try {
    const response = await fetch('/v1/keys', {cache:'no-store'});
    $('#pairing').hidden = response.status !== 401;
    $('#owner').hidden = !response.ok;
    if (response.status === 401) return;
    if (!response.ok) throw Error();
    const keys = await response.json();
    $('#keyList').replaceChildren(...keys.map(key => {
      const row = document.createElement('div');
      const name = document.createElement('span');
      name.textContent = key.name + ' · ' + key.created.slice(0,10);
      const revoke = document.createElement('button');
      revoke.textContent = 'Revoke';
      revoke.onclick = async () => {
        if (!confirm('Revoke access for ' + key.name + '?')) return;
        try {
          const result = await fetch('/v1/keys/' + key.id, {method:'DELETE'});
          if (!result.ok) throw Error();
          clearSecret();
          keyStatus.textContent = 'Key revoked.';
          await listKeys();
        } catch { keyStatus.textContent = 'Could not revoke key.'; }
      };
      row.append(name, revoke);
      return row;
    }));
  } catch { keyStatus.textContent = 'Could not load API keys.'; }
}

for (const form of [$('#issue'), $('#pair')]) {
  form.onsubmit = async e => {
    e.preventDefault();
    const pair = form.id === 'pair';
    const value = form.querySelector('input').value.trim();
    const button = form.querySelector('button');
    if (!value) return;
    button.disabled = true;
    try {
      const response = await fetch(pair ? '/access/pair' : '/v1/keys', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify(pair ? {code:value} : {name:value})
      });
      if (!response.ok) throw Error();
      form.reset();
      if (pair) {
        location.reload();
        return;
      }
      $('#secret input').value = (await response.json()).key;
      $('#secret').hidden = false;
      keyStatus.textContent = '';
      await listKeys();
    } catch { keyStatus.textContent = pair ? 'Invalid or expired code.' : 'Unable to create key.'; }
    finally {button.disabled = false;}
  };
}
$('#hideKey').onclick = clearSecret;
$('#copyKey').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('#secret input').value);
    keyStatus.textContent = 'Copied.';
  } catch { $('#secret input').select(); }
};
function accessView() {
  clearSecret();
  if (location.hash === '#routing') listKeys();
}
window.addEventListener('hashchange', accessView);
window.addEventListener('pagehide', clearSecret);
accessView();
if (location.hash.startsWith('#pair=')) {
  const code = location.hash.slice(6);
  history.replaceState(null, '', '#routing');
  fetch('/access/pair', {method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({code})}).then(response => {
      if (!response.ok) throw Error();
      location.reload();
    }).catch(() => {
      keyStatus.textContent = 'Pairing expired. Request a fresh code.';
      listKeys();
    });
}
