/* Household budget client: sheets, mark-paid, toasts, and the due-date alert/sound engine. */
const $ = s => document.querySelector(s);
const usd = n => '$' + Math.round(n).toLocaleString('en-US');

/* ---------- toast + reload that keeps scroll position ---------- */
let toastT;
function toast(m) { const e = $('#toast'); e.textContent = m; e.classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => e.classList.remove('on'), 4000); }
function after(msg) { if (msg) sessionStorage.toast = msg; sessionStorage.scroll = $('#main').scrollTop; location.reload(); }
if (sessionStorage.toast) { toast(sessionStorage.toast); sessionStorage.removeItem('toast'); }
if (sessionStorage.scroll) { $('#main').scrollTop = +sessionStorage.scroll; sessionStorage.removeItem('scroll'); }

/* ---------- sheets ---------- */
function showSheet(html) {
  const sh = $('#sheet'); sh.innerHTML = html; $('#scrim').classList.add('on');
  sh.querySelectorAll('script').forEach(o => { const n = document.createElement('script'); n.textContent = o.textContent; o.replaceWith(n); });   // scripts set via innerHTML do not run by themselves
  wireForms();
}
function closeSheet() { $('#scrim').classList.remove('on'); }
async function openSheet(url) { const r = await fetch(url); showSheet(await r.text()); }
$('#scrim').addEventListener('click', e => { if (e.target.id === 'scrim') closeSheet(); });
function wireForms() {
  document.querySelectorAll('#sheet form[data-action]').forEach(f => f.addEventListener('submit', async e => {
    e.preventDefault();
    const r = await fetch(f.dataset.action, { method: 'POST', body: new FormData(f) });
    if (r.ok) after(f.dataset.msg || 'Saved');
    else { let m = 'Could not save'; try { m = (await r.json()).error || m; } catch (_) {} toast(m); }
  }));
}
async function post(url, body, msg) {
  const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body: body || '' });
  if (r.ok) after(msg); else toast('Something went wrong, nothing was changed');
}
async function setting(k, v) { await post('/settings', k + '=' + encodeURIComponent(v), 'Setting saved'); }

/* ---------- mark paid ---------- */
async function togglePaid(id, paid) {
  const r = await fetch('/api/obligations/' + id + '/paid', { method: 'POST', body: JSON.stringify({ paid }) });
  if (!r.ok) return toast('Could not save, try again');
  const j = await r.json();
  if (paid && j.prompt) {
    const p = j.prompt;
    showSheet(`<h3>Payment recorded</h3><div class="sub2">${p.name.replace(/</g, '&lt;')} &middot; ${usd(p.amount / 100)}</div>
      <div class="fld"><label>What is the new balance? (optional)</label><input id="nb" value="${Math.round(p.estimate)}" inputmode="decimal"></div>
      <div class="effect">Estimated from the payment and APR. Type the number from the statement if you have it. This keeps Balances and the projection accurate.</div>
      <div class="acts"><button class="btn ghost big" onclick="after('Marked paid')">Skip</button><button class="btn big" onclick="saveBal(${p.account_id})">Save balance</button></div>`);
  } else after(paid ? 'Marked paid' : 'Marked unpaid');
}
async function saveBal(aid) {
  await fetch('/api/accounts/' + aid + '/balance', { method: 'POST', body: JSON.stringify({ balance: $('#nb').value }) });
  after('Marked paid and balance updated');
}

/* ---------- remove flows ---------- */
function esc(s) { return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
function askRemove(id, repeats, name, cents) {
  showSheet(`<h3>Remove ${esc(name)}?</h3><div class="sub2">${usd(cents / 100)}</div>
   <div class="effect">It comes off this month's total. Past months are never changed.</div>
   <div class="acts" style="flex-direction:column">
    <button class="btn danger big" onclick="post('/obligations/${id}/delete','stop=0','Removed')">Remove from this month only</button>
    ${repeats ? `<button class="btn danger big" onclick="post('/obligations/${id}/delete','stop=1','Removed and stopped repeating')">Remove and stop repeating every month</button>` : ''}
    <button class="btn ghost big" onclick="closeSheet()">Keep it</button></div>`);
}
function askRemoveIncome(id, repeats, name, cents) {
  showSheet(`<h3>Remove ${esc(name)}?</h3><div class="sub2">${usd(cents / 100)}</div>
   <div class="effect">It comes off this month's income. Other months are not changed. If it came from a pay schedule it will not come back.</div>
   <div class="acts" style="flex-direction:column">
    <button class="btn danger big" onclick="post('/income/${id}/delete','stop=0','Removed')">Remove from this month only</button>
    ${repeats ? `<button class="btn danger big" onclick="post('/income/${id}/delete','stop=1','Removed and stopped repeating')">Remove and stop repeating every month</button>` : ''}
    <button class="btn ghost big" onclick="closeSheet()">Keep it</button></div>`);
}
function askRemoveSchedule(id, name) {
  showSheet(`<h3>Remove the ${esc(name)} schedule?</h3><div class="effect">Paychecks you have not confirmed yet disappear. Paychecks you already confirmed stay.</div>
   <div class="acts"><button class="btn ghost big" onclick="closeSheet()">Keep it</button><button class="btn danger big" onclick="post('/schedules/${id}/delete','','Schedule removed')">Remove</button></div>`);
}
function askRemoveAccount(id, name) {
  showSheet(`<h3>Remove ${esc(name)}?</h3><div class="effect">It disappears from Balances and the projection. Past payments stay in History.</div>
   <div class="acts"><button class="btn ghost big" onclick="closeSheet()">Keep it</button><button class="btn danger big" onclick="post('/accounts/${id}/delete','','Account removed')">Remove</button></div>`);
}

/* ---------- sounds (synthesised, no audio files) ---------- */
let AC = null;
function ctx() {
  if (!AC) { AC = new (window.AudioContext || window.webkitAudioContext)(); AC.onstatechange = updatePill; }
  if (AC.state !== 'running') AC.resume().then(updatePill).catch(() => {});
  return AC;
}
function tone(freq, t0, dur, vol, type) {
  const c = ctx(), o = c.createOscillator(), g = c.createGain();
  o.type = type || 'sine'; o.frequency.value = freq;
  g.gain.setValueAtTime(0.0001, c.currentTime + t0);
  g.gain.exponentialRampToValueAtTime(vol, c.currentTime + t0 + 0.02);
  g.gain.exponentialRampToValueAtTime(0.0001, c.currentTime + t0 + dur);
  o.connect(g).connect(c.destination); o.start(c.currentTime + t0); o.stop(c.currentTime + t0 + dur + 0.05);
}
const SOUNDS = {
  yellow() { tone(659.25, 0, 0.5, 0.25); tone(880, 0.22, 0.8, 0.25); },                          // soft rising two-note chime
  red() { for (let i = 0; i < 3; i++) { tone(988, i * 0.32, 0.2, 0.35, 'triangle'); tone(740, i * 0.32 + 0.14, 0.18, 0.35, 'triangle'); } }  // urgent triple double-beep
};
function updatePill() {
  const p = $('#soundpill'); if (!p) return;
  const live = AC && AC.state === 'running';
  p.className = 'sound ' + (CB.sound ? (live ? 'live' : 'wait') : '');
  p.innerHTML = 'Sound alerts: <b>' + (!CB.sound ? 'off' : live ? 'on' : 'tap to enable') + '</b>';
}
['pointerdown', 'touchstart', 'keydown'].forEach(ev => document.addEventListener(ev, () => { if (CB.sound) ctx(); }, { passive: true }));
if (CB.sound) { try { ctx(); } catch (_) {} }          // a page reload starts suspended; resume now if the browser allows
setInterval(updatePill, 4000);

/* ---------- alert engine: runs on every page, fed by CB.due (unpaid, tracked due dates) ---------- */
function localISO(d) { return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
function inQuiet(now) {
  const [qs, qe] = CB.quiet.map(t => { const [h, m] = t.split(':').map(Number); return h * 60 + m; });
  const m = now.getHours() * 60 + now.getMinutes();
  return qs <= qe ? (m >= qs && m < qe) : (m >= qs || m < qe);
}
function tick() {
  const now = new Date(), todayISO = CB.fixed ? CB.today : localISO(now);
  if (!CB.fixed && todayISO !== CB.today) return location.reload();   // day rolled over
  let red = 0, yellow = 0;
  CB.due.forEach(due => {
    const d = Math.round((new Date(due + 'T00:00') - new Date(todayISO + 'T00:00')) / 86400000);
    if (d <= 0) red++; else if (d <= CB.lead) yellow++;
  });
  if (!CB.sound || !AC || AC.state !== 'running' || inQuiet(now)) return;
  const key = k => 'alert_' + k;
  if (red) {
    const last = +(localStorage[key('red')] || 0);
    if (Date.now() - last >= CB.repeat * 60000) { SOUNDS.red(); localStorage[key('red')] = Date.now(); }
  } else if (yellow && localStorage[key('yellow')] !== todayISO) {
    SOUNDS.yellow(); localStorage[key('yellow')] = todayISO;
  }
}
async function refreshDue() { try { const j = await (await fetch('/api/due')).json(); CB.due = j.due; } catch (_) {} }
setInterval(refreshDue, 300000);                     // pick up changes made on another device
setInterval(tick, 30000); setTimeout(tick, 1500); updatePill();

/* ---------- Company mode entry ---------- */
async function enterCompany() {
  const r = await fetch('/company/on', { method: 'POST' });
  const j = await r.json();
  if (j.ok) location = '/company'; else toast(j.error || 'Could not start Company mode');
}

// Hard refresh: forget anything saved on this device (service workers, caches), re-download the page's files, then reload.
async function hardRefresh(btn) {
  if (btn) { btn.disabled = true; btn.textContent = 'Refreshing...'; }
  try { const regs = await navigator.serviceWorker.getRegistrations(); await Promise.all(regs.map(function (r) { return r.unregister(); })); } catch (e) {}
  try { const keys = await caches.keys(); await Promise.all(keys.map(function (k) { return caches.delete(k); })); } catch (e) {}
  const urls = Array.prototype.map.call(document.querySelectorAll('link[href],script[src]'), function (e) { return e.href || e.src; })
    .concat(['/sw.js', '/manifest.webmanifest']);
  await Promise.all(urls.map(function (u) { return fetch(u, { cache: 'reload' }).catch(function () {}); }));
  location.reload();
}

// Register the install-only service worker (helps Chrome offer "Install"; it caches nothing).
if ('serviceWorker' in navigator) { navigator.serviceWorker.register('/sw.js').catch(function () {}); }
