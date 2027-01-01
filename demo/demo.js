// A deliberately offline simulation. No API credentials, model calls or storage.
const demoModels = ['llama3.2:3b','llama3.1:8b'];
let demoRules = {answer:'auto',classify:'auto',extract:'auto',summarize:'auto',
  brief_limit:600,long_limit:1200,detect_complexity:true,fallback:true};
const demoCache = new Map();
const demoRows = [];
function demoAnswer(task, text) {
  const subject = /ship|delivery|parcel|order|достав/i.test(text) ? 'Order tracking' :
    /bill|refund|payment|invoice|оплат/i.test(text) ? 'Billing' :
    /password|login|account|парол/i.test(text) ? 'Account access' : 'General inquiry';
  if (task === 'classify') return subject + ' · ' + (subject === 'Order tracking' ? 'Forward to the shipping team.' : 'Forward to customer support.');
  if (task === 'extract') return 'Detected references · ' + (text.match(/#?\d{2,}|<EMAIL>|<PHONE>/g)?.join(', ') || 'None');
  if (task === 'summarize') return 'Preview · ' + text.split(/[.!?]/)[0].slice(0,120);
  return 'Example response · ' + (subject === 'Order tracking' ? 'Check the tracking link in your shipping confirmation.' :
    'This interactive example shows how the gateway selects a model. Run Northbeam with Ollama for a generated answer.');
}
function simulate(body, index, at) {
  const text = body.prompt.replace(/[\w.+-]+@[\w.-]+/g,'<EMAIL>').replace(/\+?\d[\d ()-]{7,}/g,'<PHONE>');
  const task = body.task;
  const preferred = body.model === 'auto' ? demoRules[task] : body.model;
  const limit = ['answer','extract'].includes(task) ? demoRules.brief_limit : demoRules.long_limit;
  const complex = text.length >= limit || (demoRules.detect_complexity &&
    (/compare|analy[sz]|code|debug|сравн|анализ|напиши код|пошагов/i.test(text) || (text.match(/\?/g)||[]).length > 1));
  let model = preferred === 'auto' ? demoModels[Number(complex)] : preferred;
  const key = JSON.stringify([model, body.project,task,text,body.contains_pii]);
  const fallback = !!body.simulate_provider_failure;
  if (fallback && (!demoRules.fallback || body.model !== 'auto')) throw Error('Simulated failure. Enable Auto and fallback to retry.');
  const hit = !fallback && demoCache.has(key);
  let reason = preferred !== 'auto' ? 'Selected model preference.' : complex ? 'Complex or long request.' : 'Short routine request.';
  if (fallback) {
    reason = model + ' failed. Trying the other model.';
    model = demoModels.find(m => m !== model);
  }
  if (hit) reason = 'Exact cache hit. No generation.';
  const large = model === demoModels[1];
  const answer = demoAnswer(task,text);
  const output = Math.ceil(answer.length / 4) + (index % 8);
  const duration = Math.round(output * 1e9 / ((large ? 12 : 26) + index % 5));
  const first = (large ? 650 : 240) + index % 120 + (fallback ? 800 : 0);
  const usage = hit ? null : {input_tokens:Math.ceil(text.length/4)+18,output_tokens:output,
    first_token_ms:first,generation_ns:duration};
  const trace = ['inspect:' + task, text !== body.prompt || body.contains_pii ? 'privacy:protected' : 'privacy:clear',
    hit ? 'cache:hit' : fallback ? 'fallback:retry' : 'route:direct','source:' + model];
  const row = {at:at.toISOString(), project:body.project,task,model,hit:+hit,fallback:+fallback,
    id:'sample-' + index, reason,trace,region:'DEMO',usage,latency:hit ? 2 : Math.round(first + duration/1e6),
    cost:hit ? 0 : +(output * (large ? 0.0007 : 0.0002)).toFixed(4)};
  const result = {answer,model,usage,trace,route_reason:reason,provider_region:'DEMO',redacted_prompt:text,
    estimated_cost_cents:row.cost,latency_ms:row.latency,cache_hit:hit,fallback_used:fallback};
  return {row,result,key};
}
function remember({row,key}) {
  if (!row.fallback) demoCache.set(key,true);
  demoRows.unshift(row);
}
for (let i=0;i<36;i++) {
  const age = Math.floor((35-i)/6);
  const date = new Date(Date.now() - age*86400000 - (35-i)%6*180000);
  remember(simulate({project:['shipping','accounts','billing'][i%3],task:['classify','answer','summarize','extract'][i%4],
    model:'auto',prompt:i%5===0 ? 'Check payment' : (i%2 ? 'Compare shipping methods ' : 'Track order ') + i,
    simulate_provider_failure:i%9===1},i,date));
}
async function demoFetch(path, options={}) {
  const json = x => Response.json(x);
  if (path === '/v1/routing') {
    if (options.body) demoRules = JSON.parse(options.body);
    return json(demoRules);
  }
  if (path === '/v1/local-models') return json(demoModels);
  if (path === '/v1/history') return json(demoRows);
  if (path === '/v1/dashboard') {
    const rows = demoRows.filter(r => r.at.slice(0,10) === new Date().toISOString().slice(0,10));
    return json({requests_today:rows.length,cost_today_cents:rows.reduce((n,r)=>n+r.cost,0),
      cache_hit_rate:rows.filter(r=>r.hit).length/(rows.length||1)});
  }
  if (path !== '/v1/chat/stream') throw Error('Unknown demo operation');
  const sample = simulate(JSON.parse(options.body), demoRows.length, new Date());
  const {result} = sample;
  return new Response(new ReadableStream({
    async start(controller) {
      const emit = obj => controller.enqueue(new TextEncoder().encode(JSON.stringify(obj)+'\n'));
      emit({model:result.model,reason:result.route_reason,fallback:result.fallback_used});
      for (const delta of result.cache_hit ? [] : result.answer.match(/.{1,5}/gs) || []) {
        await new Promise(resolve=>setTimeout(resolve,65));
        if (options.signal.aborted) {controller.error(options.signal.reason);return;}
        emit({delta});
      }
      remember(sample);
      emit({result});
      controller.close();
    }
  }));
}
