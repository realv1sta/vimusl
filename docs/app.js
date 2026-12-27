(() => {
  const qEl = document.getElementById('q');
  const repoEl = document.getElementById('repo');
  const subEl = document.getElementById('sub');
  const statusEl = document.getElementById('status');
  const listEl = document.getElementById('list');
  const emptyEl = document.getElementById('empty');
  const toastEl = document.getElementById('toast');

  let packages = [];
  let counts = { total: 0, core: 0, extra: 0, extra2: 0, multilib: 0 };
  let generated = '';
  let toastTimer = null;

  const repoLabel = (repo) => (repo === 'v1-extra' ? 'extra' : repo === 'v1-extra2' ? 'extra2' : repo === 'v1-multilib' ? 'multilib' : 'core');

  function toast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove('show'), 1600);
  }

  function copyInstall(pkg) {
    const cmd = `sudo pacman -S ${pkg.name}`;
    const done = () => toast(`Copied: ${cmd}`);
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(cmd).then(done).catch(() => fallbackCopy(cmd, done));
    } else {
      fallbackCopy(cmd, done);
    }
  }

  function fallbackCopy(text, done) {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    try { document.execCommand('copy'); done(); } catch (_) { /* ignore */ }
    document.body.removeChild(area);
  }

  function search() {
    const raw = qEl.value.trim().toLowerCase();
    const terms = raw.split(/\s+/).filter(Boolean);
    const repoFilter = repoEl.value;

    const scored = [];
    for (const pkg of packages) {
      if (repoFilter !== 'all' && pkg.repo !== repoFilter) continue;
      const name = pkg.name.toLowerCase();
      const desc = (pkg.desc || '').toLowerCase();
      const hay = `${name} ${desc}`;
      if (!terms.every((t) => hay.includes(t))) continue;

      let score = 3;
      if (terms.length === 1) {
        if (name === terms[0]) score = 0;
        else if (name.startsWith(terms[0])) score = 1;
        else if (name.includes(terms[0])) score = 2;
      } else if (terms.every((t) => name.includes(t))) {
        score = 1;
      } else if (name.includes(terms[0])) {
        score = 2;
      }
      scored.push([score, pkg]);
    }

    scored.sort((a, b) => a[0] - b[0] || a[1].name.localeCompare(b[1].name, undefined, { numeric: true }));

    const frag = document.createDocumentFragment();
    for (const [, pkg] of scored) {
      const li = document.createElement('li');
      li.className = 'pkg';
      li.tabIndex = 0;
      li.title = `Click to copy: sudo pacman -S ${pkg.name}`;
      li.addEventListener('click', () => copyInstall(pkg));
      li.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); copyInstall(pkg); }
      });

      const name = document.createElement('span');
      name.className = 'name';
      name.textContent = pkg.name;

      const version = document.createElement('span');
      version.className = 'version';
      version.textContent = pkg.version;

      const badge = document.createElement('span');
      badge.className = 'badge' + (pkg.repo === 'v1-extra' ? ' extra' : pkg.repo === 'v1-extra2' ? ' extra2' : pkg.repo === 'v1-multilib' ? ' multilib' : '');
      badge.textContent = repoLabel(pkg.repo);
      badge.title = pkg.repo;

      const desc = document.createElement('span');
      desc.className = 'desc';
      desc.textContent = pkg.desc || '';

      li.append(name, version, badge, desc);
      frag.appendChild(li);
    }

    listEl.replaceChildren(frag);
    emptyEl.hidden = scored.length !== 0;
    if (terms.length || repoFilter !== 'all') {
      statusEl.textContent = `${scored.length.toLocaleString()} matching package${scored.length === 1 ? '' : 's'}`;
    } else {
      statusEl.textContent = `${counts.total.toLocaleString()} packages · ${counts.core.toLocaleString()} core · ${counts.extra.toLocaleString()} extra · ${(counts.extra2 || 0).toLocaleString()} extra2 · ${(counts.multilib || 0).toLocaleString()} multilib`;
    }
    const params = new URLSearchParams();
    if (qEl.value.trim()) params.set('q', qEl.value.trim());
    if (repoFilter !== 'all') params.set('repo', repoFilter);
    const qs = params.toString();
    history.replaceState(null, '', qs ? `?${qs}` : location.pathname);
  }

  qEl.addEventListener('input', search);
  repoEl.addEventListener('change', search);
  document.addEventListener('keydown', (e) => {
    if (e.key === '/' && document.activeElement !== qEl && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      qEl.focus();
      qEl.select();
    } else if (e.key === 'Escape' && document.activeElement === qEl) {
      qEl.value = '';
      search();
    }
  });

  const params = new URLSearchParams(location.search);
  if (params.get('q')) qEl.value = params.get('q');
  if (params.get('repo')) repoEl.value = params.get('repo');

  fetch('./packages.json', { cache: 'no-store' })
    .then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then((data) => {
      packages = data.packages || [];
      counts = data.counts || { total: packages.length, core: 0, extra: 0, extra2: 0, multilib: 0 };
      generated = data.generated || '';
      subEl.textContent = `${counts.total.toLocaleString()} packages in the vimusl musl repository` +
        (generated ? ` · updated ${generated}` : '');
      document.title = `vimusl package search (${counts.total.toLocaleString()} packages)`;
      search();
    })
    .catch((err) => {
      subEl.textContent = 'Could not load package index';
      statusEl.textContent = String(err.message || err);
    });
})();
