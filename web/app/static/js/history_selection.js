/* Selection stays on the same records in table/cards, filtering and live updates. */
(function (root) {
  function init(env = root) {
    env.document.querySelectorAll('form[data-history-selection]').forEach(form => {
      const table = env.document.querySelector(form.dataset.historySelection);
      if (!table) return;
      const all = form.querySelector('[data-history-select-all]');
      const button = form.querySelector('[data-history-export]');
      const bulk = form.querySelector('[data-history-bulk]');
      const count = form.querySelector('[data-history-selection-count]');
      const serverPaged = Boolean(table.closest?.('#remediationCatalogPanel'));
      const selectedIds = new Set();
      const eligible = () => [...table.querySelectorAll('input[data-history-select]')].filter(input => !input.disabled);
      const visible = () => eligible().filter(input => !input.closest('[data-history-entry]').hidden);
      function update() {
        table.querySelectorAll('input[data-history-select]').forEach(input => {
          const entry = input.closest('[data-history-entry]');
          entry.dataset.historySelectable = String(!input.disabled);
          entry.dataset.historySelected = String(!input.disabled && input.checked);
        });
        const inputs = eligible(), shown = visible();
        if (serverPaged) inputs.forEach(input => {
          if (input.checked) selectedIds.add(input.value);
          else selectedIds.delete(input.value);
        });
        const selected = serverPaged ? selectedIds.size : inputs.filter(input => input.checked).length;
        const visibleSelected = shown.filter(input => input.checked).length;
        all.disabled = shown.length === 0;
        all.checked = shown.length > 0 && shown.length === visibleSelected;
        all.indeterminate = visibleSelected > 0 && visibleSelected < shown.length;
        if (button) button.disabled = selected === 0;
        if (bulk) {
          bulk.hidden = selected === 0;
          if (!selected) env.bootstrap?.Dropdown.getInstance(bulk.querySelector('[data-bs-toggle]'))?.hide();
        }
        if (count) {
          count.hidden = selected === 0;
          count.textContent = selected ? (bulk ? String(selected) : `(${selected})`) : '';
        }
      }
      all.addEventListener('change', () => {
        visible().forEach(input => { input.checked = all.checked; });
        update();
      });
      table.addEventListener('change', update);
      table.addEventListener('click', event => {
        if (event.defaultPrevented || (event.button != null && event.button !== 0)) return;
        if (event.target.closest('a, button, input, select, textarea, label, summary, [contenteditable], [role="button"], [role="link"]')) return;
        if (env.getSelection?.()?.toString()) return;
        const entry = event.target.closest('[data-history-entry]');
        const input = entry?.querySelector('input[data-history-select]');
        if (!input || input.disabled || entry.hidden) return;
        input.checked = !input.checked;
        update();
      });
      table.addEventListener('history:filtered', update);
      table.addEventListener('history:changed', () => {
        if (serverPaged) eligible().forEach(input => { input.checked = selectedIds.has(input.value); });
        update();
      });
      // Bulk menu items carry their own action; deletions list what goes with them.
      const selectedEntries = () => eligible().filter(input => input.checked).map(input => input.closest('[data-history-entry]'));
      form.addEventListener('submit', async event => {
        update();
        const submitter = event.submitter;
        if (bulk && submitter?.closest('[data-history-bulk]')) {
          if (!eligible().some(input => input.checked) && !(serverPaged && selectedIds.size)) { event.preventDefault(); return; }
          form.toggleAttribute('data-busy-download', submitter.hasAttribute('data-bulk-download'));
          if (submitter.dataset.bulkConfirm && form.dataset.bulkConfirmed !== 'true') {
            event.preventDefault();
            const entries = selectedEntries();
            const items = [];
            entries.forEach(entry => {
              items.push(entry.dataset.bulkLabel || '');
              (entry.dataset.bulkDependents ? JSON.parse(entry.dataset.bulkDependents) : []).forEach(item => items.push('↳ ' + item));
            });
            const message = submitter.dataset.bulkConfirm.replace('%(count)s', entries.length);
            const dependents = entries.some(entry => entry.dataset.bulkDependents && entry.dataset.bulkDependents !== '[]');
            const accepted = await env.warpConfirm(message + (dependents && submitter.dataset.bulkCascade ? '\n\n' + submitter.dataset.bulkCascade : ''), {
              danger: true, confirmLabel: submitter.dataset.bulkConfirmLabel, items: items.filter(Boolean),
            });
            if (!accepted) return;
            form.dataset.bulkConfirmed = 'true';
            form.requestSubmit(submitter);
            delete form.dataset.bulkConfirmed;
            return;
          }
        } else if (button?.disabled) event.preventDefault();
        if (serverPaged) {
          form.querySelectorAll('[data-paged-selection]').forEach(input => input.remove());
          const rendered = new Set(eligible().filter(input => input.checked).map(input => input.value));
          selectedIds.forEach(value => {
            if (rendered.has(value)) return;
            const input = env.document.createElement('input');
            input.type = 'hidden';
            input.name = 'run_ids';
            input.value = value;
            input.dataset.pagedSelection = '';
            form.append(input);
          });
        }
      });
      update();
    });
  }
  if (typeof module === 'object' && module.exports) module.exports = {init};
  else init(root);
})(typeof window === 'object' ? window : globalThis);
