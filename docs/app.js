(() => {
  const qEl = document.getElementById('q');
  const repoButtons = [...document.querySelectorAll('.repo-tab')];
  let activeRepo = 'all';
  const subEl = document.getElementById('sub');
  const statusEl = document.getElementById('status');
  const listEl = document.getElementById('list');
  const emptyEl = document.getElementById('empty');
  const toastEl = document.getElementById('toast');

  let packages = [];
  let packageNames = new Set();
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

  function setRepo(repo, runSearch = false) {
    const valid = new Set(['all', 'vimusl', 'v1-extra', 'v1-extra2', 'v1-multilib']);
    activeRepo = valid.has(repo) ? repo : 'all';
    for (const btn of repoButtons) {
      const on = btn.dataset.repo === activeRepo;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-pressed', String(on));
    }
    if (runSearch) search();
  }

  function parseQuery(raw) {
    // Split multiple package queries on whitespace/commas/semicolons.  Quoted
    // phrases stay together so multi-word description searches still work.
    const terms = [];
    let current = '';
    let quote = null;
    let explicit = false;
    for (const ch of raw.trim().toLowerCase()) {
      if (quote) {
        if (ch === quote) quote = null;
        else current += ch;
      } else if (ch === '"' || ch === "'") {
        quote = ch;
      } else if (/[\s,;]/.test(ch)) {
        if (ch === ',' || ch === ';') explicit = true;
        if (current) { terms.push(current); current = ''; }
      } else {
        current += ch;
      }
    }
    if (current) terms.push(current);
    return { terms: [...new Set(terms)], explicit };
  }

  function packageScore(name, desc, term) {
    if (name === term) return 0;
    if (name.startsWith(term)) return 1;
    if (name.includes(term)) return 2;
    // Quoted multi-word terms (which still contain a space here) may search
    // descriptions; single-token package lookups stay name-based to avoid
    // pulling in unrelated packages whose descriptions mention the name.
    if (term.includes(' ') && `${name} ${desc}`.includes(term)) return 3;
    return -1;
  }

  function search() {
    const parsed = parseQuery(qEl.value);
    const terms = parsed.terms;
    const repoFilter = activeRepo;
    // Multiple space/comma-separated package names act as an OR lookup (show
    // all requested packages).  If the tokens aren't package-name-like, keep
    // the original multi-word AND search so description searches still work.
    const multiLookup = terms.length > 1 && (parsed.explicit ||
      terms.every((t) => packages.some((p) => p._name.startsWith(t))));

    const scored = [];
    for (const pkg of packages) {
      if (repoFilter !== 'all' && pkg.repo !== repoFilter) continue;
      const name = pkg._name;
      const desc = pkg._desc;
      const hay = pkg._hay;
      let score = -1;
      if (multiLookup) {
        for (const term of terms) {
          // If the term is an exact package name, return just that package;
          // otherwise fall back to prefix/substring matching.
          const s = packageNames.has(term)
            ? (name === term ? 0 : -1)
            : packageScore(name, desc, term);
          if (s >= 0 && (score < 0 || s < score)) score = s;
        }
        if (score < 0) continue;
      } else {
        if (!terms.every((t) => hay.includes(t))) continue;
        score = 3;
        if (terms.length === 1) {
          if (name === terms[0]) score = 0;
          else if (name.startsWith(terms[0])) score = 1;
          else if (name.includes(terms[0])) score = 2;
        } else if (terms.every((t) => name.includes(t))) {
          score = 1;
        } else if (name.includes(terms[0])) {
          score = 2;
        }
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
      const suffix = (multiLookup && terms.length > 1) ? ` for ${terms.length} searches` : '';
      statusEl.textContent = `${scored.length.toLocaleString()} matching package${scored.length === 1 ? '' : 's'}${suffix}`;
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
  for (const btn of repoButtons) {
    btn.addEventListener('click', () => setRepo(btn.dataset.repo, true));
  }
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
  if (params.get('repo')) setRepo(params.get('repo'));

  fetch('./packages.json', { cache: 'no-store' })
    .then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then((data) => {
      packages = (data.packages || []).map((p) => {
        const name = (p.name || '').toLowerCase();
        const desc = (p.desc || '').toLowerCase();
        return { ...p, _name: name, _desc: desc, _hay: `${name} ${desc}` };
      });
      packageNames = new Set(packages.map((p) => p._name));
      counts = data.counts || { total: packages.length, core: 0, extra: 0, extra2: 0, multilib: 0 };
      generated = data.generated || '';
      subEl.textContent = `${counts.total.toLocaleString()} packages` +
        (generated ? ` · updated ${generated}` : '');
      document.title = `vimusl packages (${counts.total.toLocaleString()})`;
      search();
    })
    .catch((err) => {
      subEl.textContent = 'Could not load package index';
      statusEl.textContent = String(err.message || err);
    });
})();
