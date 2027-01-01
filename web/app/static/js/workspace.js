(() => {
  const language = document.querySelector('[data-language-switch]');
  if (language) {
    language.addEventListener('click', () => {
      const destination = new URL(language.href, window.location.href);
      const location = window.location;
      destination.searchParams.set('next', location.pathname + location.search + location.hash);
      language.href = destination.href;
    });
  }

  const shell = document.querySelector('.app-shell');
  const dockToggle = document.getElementById('dockToggle');
  const mobileToggle = document.getElementById('sidebarMobileToggle');
  if (shell && dockToggle) {
    const setCollapsed = collapsed => {
      shell.classList.toggle('sidebar-collapsed', collapsed);
      dockToggle.setAttribute('aria-expanded', String(!collapsed));
      const label = collapsed ? dockToggle.dataset.showLabel : dockToggle.dataset.hideLabel;
      dockToggle.setAttribute('aria-label', label);
      dockToggle.title = `${label} · Ctrl/⌘+Shift+M`;
      try { window.localStorage.setItem('harness.sidebar.collapsed', String(collapsed)); } catch (_) {}
    };
    let collapsed = false;
    try { collapsed = window.localStorage.getItem('harness.sidebar.collapsed') === 'true'; } catch (_) {}
    setCollapsed(collapsed);
    requestAnimationFrame(() => shell.classList.add('sidebar-ready'));
    dockToggle.addEventListener('click', () => setCollapsed(!shell.classList.contains('sidebar-collapsed')));
    document.addEventListener('keydown', event => {
      if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.key.toLowerCase() === 'm') {
        event.preventDefault();
        setCollapsed(!shell.classList.contains('sidebar-collapsed'));
        dockToggle.focus();
      }
    });
  }
  if (shell && mobileToggle) {
    const setOpen = open => { shell.classList.toggle('sidebar-mobile-open', open); mobileToggle.setAttribute('aria-expanded', String(open)); };
    mobileToggle.addEventListener('click', () => setOpen(!shell.classList.contains('sidebar-mobile-open')));
    document.addEventListener('click', event => {
      if (shell.classList.contains('sidebar-mobile-open') && !event.target.closest('#appSidebar, #sidebarMobileToggle')) setOpen(false);
    });
    document.addEventListener('keydown', event => { if (event.key === 'Escape') setOpen(false); });
  }

  const button = document.getElementById('commandMenuButton');
  const menu = document.getElementById('commandMenu');
  if (menu && button) {
    const open = () => menu.showModal();
    button.addEventListener('click', open);
    menu.querySelector('[data-command-close]').addEventListener('click', () => menu.close());
    menu.addEventListener('click', event => { if (event.target === menu) menu.close(); });
    menu.addEventListener('close', () => button.focus());
    document.addEventListener('keydown', event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault(); if (menu.open) menu.close(); else open();
      }
    });
  }
  // Colored selectors: radios drive the card color, the visible detail and the position.
  const tierCard = (card, name, onChange) => {
    if (!card) return;
    const radios = [...card.querySelectorAll(`input[name="${name}"]`)];
    const paint = () => {
      const index = radios.findIndex(radio => radio.checked);
      if (index < 0) return;
      card.style.setProperty('--tier-color', radios[index].dataset.color);
      card.style.setProperty('--tier-fraction', radios.length > 1 ? String(index / (radios.length - 1)) : '0');
      onChange(radios[index], index, radios.length);
    };
    radios.forEach(radio => radio.addEventListener('change', paint));
    paint();
  };
  tierCard(document.getElementById('modelCard'), 'selected_model', (radio, index, total) => {
    document.querySelectorAll('[data-model-option]').forEach(item => { item.hidden = item.dataset.modelOption !== radio.value; });
    const position = document.getElementById('modelPosition');
    if (position) position.value = `${index + 1} / ${total}`;
  });
  tierCard(document.getElementById('policyCard'), 'strategy', radio => {
    document.querySelectorAll('[data-policy-detail]').forEach(item => { item.hidden = item.dataset.policyDetail !== radio.value; });
    // Under P5 the decision model picks the worker from all
    // enabled models; the dots stay visible as that pool, the chosen one is only
    // the required reference (catalogue default) and is restored afterwards.
    const modelCard = document.getElementById('modelCard');
    const notice = modelCard?.querySelector('[data-adaptive-model]');
    if (modelCard && notice) {
      const adaptive = radio.value === 'P5';
      const models = [...modelCard.querySelectorAll('input[name="selected_model"]')];
      if (adaptive && !modelCard.classList.contains('is-adaptive')) {
        modelCard.dataset.previousModel = models.find(item => item.checked)?.value || '';
        const fallback = models.find(item => item.dataset.default === 'true') || models[0];
        if (fallback && !fallback.checked) { fallback.checked = true; fallback.dispatchEvent(new Event('change', {bubbles: true})); }
      } else if (!adaptive && modelCard.classList.contains('is-adaptive')) {
        const previous = models.find(item => item.value === modelCard.dataset.previousModel);
        if (previous && !previous.checked) { previous.checked = true; previous.dispatchEvent(new Event('change', {bubbles: true})); }
      }
      modelCard.classList.toggle('is-adaptive', adaptive);
      modelCard.querySelector('.tier-stops').inert = adaptive;
      notice.hidden = !adaptive;
      const decider = document.querySelector('select[name="harness_decision_model"]');
      const showDecider = () => { const target = notice.querySelector('[data-adaptive-decision]'); if (target) target.textContent = decider?.selectedOptions[0]?.textContent.trim() || '—'; };
      showDecider();
      if (decider && !decider.dataset.adaptiveBound) { decider.dataset.adaptiveBound = '1'; decider.addEventListener('change', showDecider); }
    }
  });
  // Cost estimate: batch ceiling and the actual mean of earlier runs.
  const estimate = document.getElementById('costEstimate');
  const launch = document.getElementById('launchForm');
  if (estimate && launch) {
    let history = {};
    try { history = JSON.parse(estimate.dataset.costHistory || '{}'); } catch { history = {}; }
    const fill = (text, values) => text.replace(/\{(\w+)\}/g, (_, key) => values[key]);
    const update = () => {
      const urls = new Set(launch.elements.urls.value.split(/\n/).map(line => line.trim()).filter(Boolean));
      const budget = Number(launch.elements.max_cost_usd.value);
      const policy = launch.querySelector('input[name="strategy"]:checked')?.value;
      const model = launch.querySelector('input[name="selected_model"]:checked')?.value;
      if (!urls.size || !(budget > 0)) { estimate.hidden = true; return; }
      const total = (urls.size * budget).toFixed(urls.size * budget < 1 ? 3 : 2);
      const lines = [fill(urls.size === 1 ? estimate.dataset.ceilingOne : estimate.dataset.ceilingMany, {total, count: urls.size})];
      const past = history[policy]?.[model];
      lines.push(past ? fill(estimate.dataset.history, {cost: past.cost.toFixed(3), minutes: (past.seconds / 60).toFixed(1), runs: past.runs})
                      : estimate.dataset.noHistory);
      estimate.textContent = lines.join(' ');
      estimate.hidden = false;
    };
    launch.addEventListener('input', update);
    launch.addEventListener('change', update);
    update();
  }
  const progress = document.querySelector('[data-submission-status]');
  if (progress) {
    const message = progress.querySelector('[data-submission-message]');
    const poll = async () => {
      try {
        const response = await fetch(progress.dataset.submissionStatus, {
          headers: {Accept: 'application/json'}, cache: 'no-store',
          signal: window.AbortSignal?.timeout(12000),
        });
        if (!response.ok) throw new Error('Status unavailable');
        const state = await response.json();
        if (state.destination) {
          const destination = new URL(state.destination, window.location.href);
          if (destination.origin !== window.location.origin) throw new Error('Invalid report destination');
          window.location.replace(destination.href);
          return;
        }
        if (message.textContent !== state.message) message.textContent = state.message;
        progress.dataset.status = state.status;
        if (state.phase) {
          progress.dataset.phase = state.phase;
          progress.querySelectorAll('[data-preparation-step]').forEach(step => {
            if (step.dataset.preparationStep === state.phase) step.setAttribute('aria-current', 'step');
            else step.removeAttribute('aria-current');
          });
        }
        if (state.status === 'failed') {
          progress.setAttribute('role', 'alert');
          progress.setAttribute('aria-busy', 'false');
          const submit = document.querySelector('#launchForm button[type="submit"]');
          if (submit) submit.disabled = false;
          return;
        }
        setTimeout(poll, 2000);
      } catch (_) {
        message.textContent = progress.dataset.connectionMessage;
        setTimeout(poll, 5000);
      }
    };
    if (progress.dataset.status !== 'failed') poll();
  }
})();
