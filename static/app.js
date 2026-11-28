const el = id => document.getElementById(id);
const q = value => String(value ?? '').replace(/[&<>"']/g, character => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[character]));
const money = value => new Intl.NumberFormat('en-IN', {
  style:'currency', currency:'INR', maximumFractionDigits:2, minimumFractionDigits:0
}).format(value);
const icon = name => '<i data-lucide="' + name + '"></i>';
const icons = () => window.lucide?.createIcons();
const badge = status => '<span class="badge ' + q(status.toLowerCase()) + '">' + q(status) + '</span>';
const errorPanel = error => '<div class="panel error">' + q(error.message) + '</div>';
let toastTimer;
function toast(message) {
  el('toast').textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el('toast').textContent = ''; }, 3500);
}
async function api(path, method = 'GET', data) {
  const options = {method, cache:'no-store'};
  if (data !== undefined) {
    options.headers = {'Content-Type':'application/json'};
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok) {
    const detail = payload.detail;
    throw new Error(Array.isArray(detail) ? detail.map(item => item.loc.slice(1).join('.') + ' — ' + item.msg).join(' / ') : detail || 'Request failed.');
  }
  return payload;
}
async function run(button, callback, errorNode) {
  if (button) button.disabled = true;
  if (errorNode) errorNode.textContent = '';
  try { await callback(); }
  catch (error) {
    if (errorNode) errorNode.textContent = error.message;
    else toast(error.message);
  } finally { if (button) button.disabled = false; }
}
async function copy(value) {
  if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(value);
  else throw new Error('Select the link and copy it manually.');
  toast('Link copied');
}
const pages = {overview:'Overview', claims:'Recovery Claims', clients:'Clients', reports:'Reports', integration:'Claude Integration'};
const states = ['Draft','Ready','Sent','Acknowledged','Disputed','Recovered'];
const filters = {search:'',status:'',offset:0};
let renderVersion = 0;
let pollInProgress = false;
let overviewSnapshot = {};
const limit = 25;
function hero(title, subtitle, action = '') {
  return '<section class="hero"><div><h1>' + q(title) + '</h1><p>' + q(subtitle) + '</p></div>' + action + '</section>';
}
function table(claims) {
  if (!claims.length) return '<p class="muted">No claims match this view.</p>';
  return '<div class="overflow"><table><thead><tr><th>Expense</th><th>Client</th><th>Amount</th><th>Status</th><th>Source</th><th>Due date</th></tr></thead><tbody>' +
    claims.map(claim => '<tr><td><button class="link" data-claim="' + q(claim.id) + '">' + q(claim.expense_title) + '</button></td><td>' + q(claim.client_name) + '</td><td><strong>' + money(claim.amount) + '</strong></td><td>' + badge(claim.status) + '</td><td>' + q(claim.source) + '</td><td>' + q(claim.due_date || '—') + '</td></tr>').join('') + '</tbody></table></div>';
}
function metrics(data, showOverdue = false) {
  const items = [
    ['Total recoverable',money(data.total),'Reviewed eligible claims','wallet'],
    ['Outstanding',money(data.outstanding),'Awaiting payment','clock-3'],
    ['Recovered',money(data.recovered),'Payment recorded','circle-check'],
    ['Recovery rate',data.recovery_rate + '%','Share of confirmed value recovered','trending-up']
  ];
  if (showOverdue) items.push(['Overdue claims',data.overdue_count,money(data.overdue_amount) + ' past due','triangle-alert']);
  return '<div class="cards' + (showOverdue ? ' cards-five' : '') + '">' + items.map(([label,value,hint,glyph]) =>
    '<article class="metric" data-metric="' + glyph + '"><span>' + icon(glyph) + q(label) + '</span><strong>' + q(value) + '</strong><small>' + q(hint) + '</small></article>').join('') + '</div>';
}
function clientCards(data, recent) {
  const cards = data.clients.map(client => {
    const sample = recent.find(claim => claim.client_name === client.client_name && claim.status !== 'Draft');
    const progress = Math.round(100 * Number(client.recovered) / Number(client.total));
    const status = Number(client.outstanding) ? 'Active' : 'Settled';
    const initials = client.client_name.split(/\s+/).slice(0,2).map(word => word[0]).join('').toUpperCase();
    return '<article class="client-card"><div class="client-top"><span class="client-icon">' + q(initials) + '</span><div class="client-name">' +
      '<button class="link" data-client="' + q(client.client_name) + '">' + q(client.client_name) + '</button>' +
      (sample ? '<small>' + q(sample.project_name) + '</small>' : '') + '</div>' + badge(status) +
      '<div class="client-total"><strong>' + money(client.total) + '</strong><small>Confirmed</small></div></div>' +
      '<div class="track" role="progressbar" aria-label="Recovered for ' + q(client.client_name) + '" aria-valuenow="' + progress + '"><span style="width:' + progress + '%"></span></div>' +
      '<div class="client-balances"><span>' + money(client.recovered) + ' recovered</span><span>' + money(client.outstanding) + ' outstanding</span></div>' +
      (sample ? '<div class="clause-note">' + icon('file-text') + '<button class="link" data-claim="' + q(sample.id) + '">' + q(sample.contract_clause) + ' · ' + q(sample.contract_excerpt) + '</button></div>' : '') + '</article>';
  });
  return '<section class="panel breakdown"><div class="section-head"><div><h2>Recovery breakdown by client</h2><p>Confirmed balances across your clients</p></div><a class="button" href="#clients">View clients ' + icon('arrow-up-right') + '</a></div>' +
    '<div class="client-grid">' + (cards.join('') || '<p class="muted">No reviewed claims yet.</p>') + '</div></section>';
}
function timestamp(value) {
  const date = new Date(/[zZ]$|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z');
  return Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat('en-IN', {
    day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'
  }).format(date);
}
function activityList(claims, isMcp = false) {
  if (!claims.length) return '<p class="feed-empty">' + (isMcp ? 'Claude-created claims will appear here after the connector saves a draft.' : 'Claim updates will appear here.') + '</p>';
  return '<ul class="activity-list">' + claims.map(claim => {
    const time = isMcp ? claim.created_at : claim.updated_at;
    return '<li><span class="activity-icon">' + icon(isMcp ? 'plug' : 'receipt-text') + '</span><div>' +
      '<button class="link" data-claim="' + q(claim.id) + '">' + q(claim.expense_title) + '</button><small>' +
      q(claim.client_name) + ' · ' + q(timestamp(time)) + '</small></div>' + (isMcp ? '' : badge(claim.status)) + '</li>';
  }).join('') + '</ul>';
}
function overviewActivity(recent) {
  const mcp = recent.filter(claim => claim.source === 'Claude MCP').slice(0, 3);
  const updates = [...recent].sort((a,b) => b.updated_at.localeCompare(a.updated_at)).slice(0,4);
  return '<section class="panel monitor"><div class="section-head"><div><h2>Claude MCP activity</h2><p>Drafts created by the connector</p></div><span class="badge polling"><b></b> Polling</span></div>' +
    activityList(mcp,true) + '<a class="monitor-link" href="#integration">Connector setup ' + icon('arrow-up-right') + '</a></section>' +
    '<section class="panel monitor"><div class="section-head"><div><h2>Latest claim updates</h2><p>Current status of recently updated claims</p></div>' +
    icon('activity') + '</div>' + activityList(updates) + '</section>';
}
const sandboxPanel = '<section class="panel sandbox-context"><div class="context-heading">' + icon('shield-check') +
  '<div><h2>Sandbox test kit</h2><p>Fictional contract and receipts for a Claude test run.</p></div></div><div class="sandbox-links">' +
  '<a href="/demo/contract.txt" download>' + icon('file-text') + 'Contract</a><a href="/demo/receipts.txt" download>' + icon('receipt-text') + 'Receipts</a></div></section>';
function overviewSections(data,recent) {
  return {
    'overview-metrics': metrics(data,true),
    'overview-clients': clientCards(data,recent),
    'overview-recent': table(recent.slice(0,5)),
    'overview-activity': overviewActivity(recent)
  };
}
function breakdown(data) {
  return '<div class="panel"><h2>Recovery breakdown by client</h2>' +
    (data.clients.map(client => '<div class="row"><strong>' + q(client.client_name) + '</strong><span>' + money(client.recovered) + ' of ' + money(client.total) + ' recovered</span></div>' +
      '<div class="track" aria-hidden="true"><span style="width:' + (100 * Number(client.recovered) / Number(client.total)) + '%"></span></div>').join('') || '<p class="muted">No reviewed claims yet.</p>') + '</div>';
}
function overdue(data) {
  return '<article class="panel"><h2>Overdue claims</h2><div class="overdue">' + data.overdue_count + '</div><p class="muted">' + money(data.overdue_amount) + ' past due</p></article>';
}
async function pageHtml(page) {
  if (page === 'integration') {
    const config = await api('/api/config');
    const endpoint = (config.public_base_url || location.origin).replace(/\/$/, '') + '/mcp';
    return hero('Claude Integration','Turn fictional contract and receipt evidence into claims for review.') +
      '<div class="stack"><section class="panel"><h2>Streamable HTTP endpoint</h2><div class="actions"><code>' + q(endpoint) +
      '</code><button data-copy="' + q(endpoint) + '">' + icon('copy') + 'Copy URL</button></div><p>Claude requires a publicly reachable HTTPS deployment.</p></section>' +
      '<section class="panel"><h2>Connect Claude</h2><ol><li>Open Claude and go to Customize → Connectors. Add a custom connector.</li><li>Name it RecoverFlow and paste the deployed MCP URL.</li><li>Enable RecoverFlow in a conversation and attach the fictional contract and receipts.</li><li>Run the example prompt, then open Recovery Claims to review the drafts.</li></ol>' +
      '<p><a href="/demo/contract.txt" download>Download demo contract</a> · <a href="/demo/receipts.txt" download>Download demo receipts</a></p></section>' +
      '<section class="panel"><h2>Available tools</h2><dl><dt>Create</dt><dd><code>create_recovery_claim</code></dd><dt>List</dt><dd><code>list_recovery_claims</code></dd><dt>Inspect</dt><dd><code>get_recovery_claim</code></dd><dt>Summarize</dt><dd><code>get_recovery_summary</code></dd></dl></section>' +
      '<section class="panel"><h2>Example prompts</h2><pre>Using the attached fictional contract and receipts, identify reimbursable INR expenses. Quote the supporting clause and explain each decision. Create one RecoverFlow draft per eligible expense. Explain the excluded expenses in chat.</pre><pre>Use RecoverFlow to summarize outstanding and overdue claims by client.</pre></section>' +
      '<section class="panel"><h2>Zero direct AI API costs</h2><p>Claude reads the attachments in your Claude account. RecoverFlow receives structured claim data over MCP and runs without an AI model, AI API or AI API key. Your Claude plan and hosting costs apply separately.</p></section></div>';
  }
  if (page === 'claims') {
    const query = new URLSearchParams({limit:String(limit + 1),offset:String(filters.offset)});
    if (filters.search) query.set('search',filters.search);
    if (filters.status) query.set('status',filters.status);
    const claims = await api('/api/claims?' + query);
    return hero('Recovery Claims','Review receipts, contract evidence and client responses.') +
      '<section class="panel"><form id="filters" class="filters"><input name="search" aria-label="Search claims" maxlength="150" placeholder="Search claims…" value="' + q(filters.search) +
      '"><select name="status" aria-label="Filter by status"><option value="">All statuses</option>' +
      states.map(state => '<option' + (filters.status === state ? ' selected' : '') + '>' + state + '</option>').join('') +
      '</select><button>Apply filters</button><button type="button" data-clear>Clear</button></form>' + table(claims.slice(0,limit)) +
      '<div class="pager"><button data-page="-1"' + (!filters.offset ? ' disabled' : '') + '>Previous</button><small>Page ' +
      (filters.offset / limit + 1) + '</small><button data-page="1"' + (claims.length <= limit ? ' disabled' : '') + '>Next</button></div></section>';
  }
  if (page === 'overview') {
    const [data, recent] = await Promise.all([api('/api/summary'),api('/api/claims?limit=100')]);
    const sections = overviewSections(data,recent);
    return hero('Recovery overview','Monitor reimbursements from contract review through payment.') +
      '<div class="overview-controls"><a class="view-chip selected" href="#overview">' + icon('layout-dashboard') + 'All activity</a>' +
      '<button class="view-chip" data-overview-status="Draft">' + icon('clipboard-list') + 'Review queue</button>' +
      '<button class="view-chip" data-overview-status="Recovered">' + icon('circle-check') + 'Recovered claims</button></div>' +
      '<div id="overview-metrics">' + sections['overview-metrics'] + '</div><div class="operations-grid"><div class="operations-main">' +
      '<div id="overview-clients">' + sections['overview-clients'] + '</div><section class="panel recent-panel"><div class="section-head"><div><h2>Recent claims</h2><p>Newest claims across the workspace</p></div>' +
      '<a class="button" href="#claims">View all ' + icon('arrow-right') + '</a></div><div id="overview-recent">' + sections['overview-recent'] +
      '</div></section></div><aside class="operations-rail" aria-label="Operational monitoring"><div id="overview-activity">' +
      sections['overview-activity'] + '</div>' + sandboxPanel + '</aside></div>';
  }
  const data = await api('/api/summary');
  if (page === 'reports') return hero('Reports','Track confirmed recovery and overdue exposure.') + metrics(data) + '<div class="split">' + breakdown(data) + overdue(data) + '</div>';
  return hero('Clients','Confirmed recovery balances by client.') + '<section class="panel overflow"><table><thead><tr><th>Client</th><th>Confirmed</th><th>Outstanding</th><th>Recovered</th></tr></thead><tbody>' +
    (data.clients.map(client => '<tr><td><button class="link" data-client="' + q(client.client_name) + '">' + q(client.client_name) + '</button></td><td>' + money(client.total) + '</td><td>' + money(client.outstanding) + '</td><td>' + money(client.recovered) + '</td></tr>').join('') || '<tr><td colspan="4">No confirmed claims yet.</td></tr>') + '</tbody></table></section>';
}
async function refreshHealth() {
  const status = el('service-status');
  let label = 'App health · Unavailable';
  try {
    if ((await api('/health')).status === 'ok') label = 'App health · Healthy';
  } catch {
    // The health chip stays unavailable until the next successful check.
  }
  status.classList.toggle('healthy', label.endsWith('Healthy'));
  status.replaceChildren(document.createElement('b'),document.createTextNode(label));
}
async function refreshOverview() {
  if (pollInProgress || document.hidden) return;
  pollInProgress = true;
  const version = renderVersion;
  try {
    await refreshHealth();
    if (!el('overview-activity')) return;
    const [data, recent] = await Promise.all([api('/api/summary'),api('/api/claims?limit=100')]);
    if (version !== renderVersion) return;
    let changed = false;
    for (const [id, html] of Object.entries(overviewSections(data,recent))) {
      const section = el(id);
      if (overviewSnapshot[id] === html || section.contains(document.activeElement)) continue;
      section.innerHTML = html;
      overviewSnapshot[id] = html;
      changed = true;
    }
    if (changed) icons();
    el('overview-activity').querySelector('.polling').innerHTML = '<b></b> Auto-refresh';
  } catch {
    const indicator = el('overview-activity')?.querySelector('.polling');
    if (indicator) indicator.textContent = 'Refresh paused';
  } finally {
    pollInProgress = false;
  }
}
async function render() {
  const version = ++renderVersion;
  const route = location.hash.slice(1);
  const page = Object.hasOwn(pages,route) ? route : 'overview';
  el('crumb').textContent = pages[page];
  document.querySelectorAll('nav a').forEach(link => {
    const active = link.hash === '#' + page;
    link.classList.toggle('active',active);
    if (active) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  });
  el('content').innerHTML = '<div class="panel">Loading ' + q(pages[page].toLowerCase()) + '…</div>';
  let html;
  try { html = await pageHtml(page); }
  catch (error) { html = errorPanel(error); }
  if (version === renderVersion) {
    el('content').innerHTML = html;
    overviewSnapshot = {};
    icons();
  }
}
const fields = [
  ['client_name','Client name'],['project_name','Project name'],['expense_title','Expense title'],
  ['merchant','Merchant'],['amount','Amount (INR)','number'],['category','Category'],
  ['expense_date','Expense date','date'],['due_date','Due date','date'],['contract_clause','Contract clause'],
  ['receipt_reference','Receipt reference'],['contract_excerpt','Supporting contract excerpt','textarea'],
  ['justification','Recovery justification','textarea'],['eligibility','Eligibility assessment','select']
];
function details(claim, includeInternal) {
  const visible = fields.filter(([key]) => includeInternal || !['eligibility','receipt_reference'].includes(key));
  const pairs = visible.map(([key,label]) => [label, key === 'amount' ? money(claim.amount) : claim[key]]);
  pairs.push(['Claim ID',claim.id], ['Client response',claim.response_decision], ['Client comment',claim.response_comment]);
  if (includeInternal) pairs.push(['Source',claim.source],['Created',claim.created_at],['Updated',claim.updated_at]);
  return '<dl>' + pairs.map(([label,value]) => '<dt>' + q(label) + '</dt><dd>' + q(value || '—') + '</dd>').join('') + '</dl>';
}
function showDialog(title, body) {
  el('dialog').innerHTML = '<div class="spread"><h2 id="dialog-title">' + q(title) + '</h2><button aria-label="Close" data-close>Close</button></div>' + body;
  el('dialog').setAttribute('aria-labelledby','dialog-title');
  if (!el('dialog').open) el('dialog').showModal();
}
function showClaim(claim) {
  const actions = [];
  if (claim.status !== 'Recovered') actions.push('<button data-edit>Edit claim</button>');
  if (claim.status === 'Draft' && claim.eligibility === 'Eligible') actions.push('<button class="primary" data-action="ready">Mark as ready</button>');
  if (claim.status === 'Ready') actions.push('<button class="primary" data-action="share">Create client link</button>');
  if (claim.share_path) actions.push('<a class="button" target="_blank" rel="noreferrer" href="' + q(claim.share_path) + '">Open client page</a><button data-copy="' + q(location.origin + claim.share_path) + '">Copy client link</button>');
  if (['Sent','Acknowledged','Disputed'].includes(claim.status)) actions.push('<button class="primary" data-action="recover">Mark as recovered</button>');
  showDialog(claim.expense_title, badge(claim.status) + details(claim,true) +
    (claim.share_path ? '<p><code>' + q(location.origin + claim.share_path) + '</code></p>' : '') +
    '<p id="dialog-error" class="error" role="alert"></p><div class="actions">' + actions.join('') + '</div>');
  const edit = el('dialog').querySelector('[data-edit]');
  if (edit) edit.onclick = () => showForm(claim);
  el('dialog').querySelectorAll('[data-action]').forEach(button => {
    button.onclick = () => run(button, async () => {
      const updated = await api('/api/claims/' + encodeURIComponent(claim.id) + '/' + button.dataset.action,'POST');
      showClaim(updated);
      toast('Claim updated');
      await render();
    },el('dialog-error'));
  });
}
function showForm(claim = {}) {
  const inputs = fields.map(([key,label,type]) => {
    const value = q(claim[key]);
    let input;
    if (type === 'textarea') input = '<textarea name="' + key + '" rows="3" maxlength="6000" required>' + value + '</textarea>';
    else if (type === 'select') input = '<select name="' + key + '">' + ['Needs review','Eligible','Ineligible'].map(option => '<option' + (claim[key] === option ? ' selected' : '') + '>' + option + '</option>').join('') + '</select>';
    else input = '<input type="' + (type || 'text') + '" name="' + key + '" value="' + value + '"' +
      (key === 'due_date' ? '' : ' required') + (type === 'number' ? ' step="0.01" min="0.01" max="9999999999.99"' :
        (!type ? ' maxlength="' + (['contract_clause','receipt_reference'].includes(key) ? 250 : 150) + '"' : '')) + '>';
    return '<label class="' + (type === 'textarea' ? 'wide' : '') + '">' + label + input + '</label>';
  }).join('');
  showDialog(claim.id ? 'Edit claim' : 'New claim', '<form id="claim-form">' +
    (claim.id && claim.status !== 'Draft' ? '<p class="muted">Saving changes returns this claim to Draft and revokes its current client link and response.</p>' : '') +
    '<div class="form">' + inputs + '</div><p id="dialog-error" class="error" role="alert"></p><button class="primary">Save claim</button></form>');
  el('claim-form').onsubmit = event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    data.due_date ||= null;
    run(event.submitter, async () => {
      const saved = await api(claim.id ? '/api/claims/' + encodeURIComponent(claim.id) : '/api/claims',claim.id ? 'PUT' : 'POST',data);
      showClaim(saved);
      toast('Claim saved');
      await render();
    },el('dialog-error'));
  };
}
async function portal() {
  const path = '/api/shared/' + encodeURIComponent(location.pathname.split('/').pop());
  const claim = await api(path);
  const waiting = claim.status === 'Sent';
  el('portal').innerHTML = '<div class="brand"><span class="mark">↗</span>RecoverFlow</div><div class="panel stack"><span class="demo">Public demo · Fictional data</span><h1>' +
    q(claim.expense_title) + '</h1><div>' + badge(claim.status) + '</div>' + details(claim,false) +
    (waiting ? '<form id="response"><label>Comment (optional)<textarea name="comment" rows="4" maxlength="3000"></textarea></label>' +
      '<p>Acknowledging confirms receipt of the claim. Payment is tracked separately.</p><p id="response-error" class="error" role="alert"></p>' +
      '<div class="actions"><button class="primary" value="Acknowledged">Acknowledge</button><button value="Disputed">Dispute</button></div></form>' :
      '<p>' + (claim.status === 'Recovered' ? 'Payment has been recorded.' : 'Your response has been recorded.') + '</p>') + '</div>';
  if (waiting) {
    el('response').onsubmit = event => {
      event.preventDefault();
      const comment = new FormData(event.currentTarget).get('comment');
      const button = event.submitter;
      run(button, async () => {
        await api(path,'POST',{decision:button.value,comment});
        await portal();
        toast('Response recorded');
      },el('response-error'));
    };
  }
}
if (el('portal')) portal().catch(error => { el('portal').innerHTML = errorPanel(error); });
else {
  document.addEventListener('click',event => {
    const target = event.target.closest('button');
    if (!target) return;
    if (target.hasAttribute('data-new')) showForm();
    if (target.hasAttribute('data-close')) el('dialog').close();
    if (target.dataset.claim) run(target,async () => showClaim(await api('/api/claims/' + encodeURIComponent(target.dataset.claim))));
    if (target.dataset.copy) run(target,() => copy(target.dataset.copy),el('dialog-error'));
    if (target.dataset.page) { filters.offset += Number(target.dataset.page) * limit; render(); }
    if (target.hasAttribute('data-clear')) { Object.assign(filters,{search:'',status:'',offset:0}); render(); }
    if (target.dataset.overviewStatus) {
      Object.assign(filters,{search:'',status:target.dataset.overviewStatus,offset:0});
      location.hash = 'claims';
    }
    if (target.dataset.client) {
      Object.assign(filters,{search:target.dataset.client,status:'',offset:0});
      location.hash = 'claims';
    }
  });
  document.addEventListener('submit',event => {
    if (event.target.id !== 'filters') return;
    event.preventDefault();
    Object.assign(filters,Object.fromEntries(new FormData(event.target)),{offset:0});
    render();
  });
  window.addEventListener('hashchange',render);
  render();
  refreshHealth();
  setInterval(refreshOverview,10000);
}
