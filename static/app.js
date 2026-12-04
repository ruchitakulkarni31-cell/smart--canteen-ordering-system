// Shared helpers
const csrf = document.querySelector('meta[name="csrf-token"]').content;

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
}

async function post(url, data = {}) {
  const fd = new FormData();
  Object.entries(data).forEach(([k, v]) => fd.append(k, v));
  const r = await fetch(url, {method: 'POST', headers: {'X-CSRF-Token': csrf}, body: fd});
  try { return await r.json(); } catch (e) { return {ok: false, error: 'Server error'}; }
}

let toastTimer;
function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg; t.classList.remove('hidden');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.add('hidden'), 2500);
}

// Notification bell (students only)
(function () {
  const btn = document.getElementById('bellBtn');
  if (!btn) return;
  const count = document.getElementById('bellCount'), list = document.getElementById('bellList');
  let lastUnread = null;
  async function load() {
    try {
      const r = await fetch('/api/notifications'); if (!r.ok) return;
      const d = await r.json();
      count.textContent = d.unread; count.classList.toggle('hidden', d.unread === 0);
      if (lastUnread !== null && d.unread > lastUnread && d.items.length) toast('🔔 ' + d.items[0].message);
      lastUnread = d.unread;
      list.innerHTML = d.items.map(n => `<div class="n ${n.is_read ? '' : 'unread'}">${esc(n.message)}<small>${esc(n.time)}</small></div>`).join('')
        || '<div class="n">No notifications yet</div>';
    } catch (e) {}
  }
  btn.addEventListener('click', async e => {
    e.stopPropagation();
    list.classList.toggle('hidden');
    if (!list.classList.contains('hidden')) { await post('/api/notifications/read'); count.classList.add('hidden'); lastUnread = 0; }
  });
  document.addEventListener('click', e => { if (!e.target.closest('.bell')) list.classList.add('hidden'); });
  load(); setInterval(load, 6000);
})();
