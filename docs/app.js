(() => {
  const qEl = document.getElementById('q');
  const countEl = document.getElementById('count');
  const listEl = document.getElementById('list');
  let packages = [];

  function render() {
    const terms = qEl.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const results = packages.filter((pkg) => {
      const hay = `${pkg.name} ${pkg.desc || ''} ${pkg.repo}`.toLowerCase();
      return terms.every((term) => hay.includes(term));
    });

    listEl.replaceChildren();
    for (const pkg of results) {
      const li = document.createElement('li');

      const name = document.createElement('span');
      name.className = 'name';
      name.textContent = pkg.name;

      const version = document.createElement('span');
      version.className = 'version';
      version.textContent = pkg.version;

      const desc = document.createElement('span');
      desc.className = 'desc';
      desc.textContent = pkg.desc || '';

      li.append(name, version, desc);
      listEl.appendChild(li);
    }

    countEl.textContent = terms.length
      ? `${results.length.toLocaleString()} of ${packages.length.toLocaleString()} packages`
      : `${packages.length.toLocaleString()} packages`;
  }

  qEl.addEventListener('input', render);

  fetch('./packages.json', { cache: 'no-store' })
    .then((r) => r.json())
    .then((data) => {
      packages = data.packages || [];
      render();
    })
    .catch(() => {
      countEl.textContent = 'Could not load packages.';
    });
})();
