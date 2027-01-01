/* Completion evidence is kept independently of the currently selected controls. */
const extensionResults = {
  async returnOriginal(item, tabs) {
    if (!item?.url || item.tabId == null || !['http:', 'https:'].includes(new URL(item.url).protocol))
      throw new Error('No original website is available.');
    const tab = await tabs.get(item.tabId);
    if (tab.url === item.url) {
      // Updating an unchanged URL need not navigate; reload the remote document.
      await tabs.reload(item.tabId, {bypassCache:true});
    } else {
      await tabs.update(item.tabId, {url:item.url});
    }
  },
  sourceUrl(tab, view) {
    return tab?.id === view?.tabId && tab?.url === view?.viewUrl ? view.url : tab?.url || '';
  },
  viewChange(tabId, change, view) {
    return tabId === view?.tabId && (!change.url || change.url === view.viewUrl);
  },
  evidence(data) {
    return {requestId:data.id, measurements:data.measurements || null,
      reportUrl:data.report_url || null,
      ...(data.configuration ? {config:data.configuration} : {})};
  },
  paint(item, locale, element) {
    const measurements = item?.measurements;
    element('completionScores').hidden = !measurements;
    if (!measurements) return;
    const format = value => typeof value === 'number' && Number.isFinite(value)
      ? new Intl.NumberFormat(locale === 'es' ? 'es-MX' : locale, {maximumFractionDigits:2}).format(value) : '—';
    // Without targets a run improves within its limits: there is no column to compare with.
    const targets = Object.values(measurements.targets || {}).some(value => value != null);
    element('completionScores').classList?.toggle('no-targets', !targets);
    // IBM status (0-100) is the IBM criterion; violations are shown for reference.
    for (const metric of ['axe', 'ibm', 'ibm_score', 'lighthouse']) {
      const id = metric === 'ibm_score' ? 'ibmScore' : metric;
      const cell = element(`${id}Original`);
      if (!cell) continue;
      const percent = value => metric === 'ibm_score' && format(value) !== '—' ? `${format(value)}%` : format(value);
      cell.textContent = percent(measurements.original?.[metric]);
      element(`${id}Final`).textContent = percent(measurements.final?.[metric]);
      const target = measurements.targets?.[metric];
      element(`${id}Target`).textContent = target == null ? '—'
        : `${metric === 'axe' || metric === 'ibm' ? '≤' : '≥'} ${percent(target)}`;
    }
    // Older runs have no IBM measurement: hide the rows instead of showing dashes.
    for (const [row, metric] of [['ibmRow', 'ibm'], ['ibmScoreRow', 'ibm_score']]) {
      const node = element(row);
      if (node) node.hidden = measurements.original?.[metric] == null && measurements.final?.[metric] == null;
    }
    const report = element('completionReport');
    // Only link back to the configured local application, not arbitrary HTML.
    let safe = false;
    try { safe = new URL(item.reportUrl).origin === new URL((globalThis.PLATFORM || 'http://localhost')).origin; } catch (_) {}
    report.hidden = !safe;
    if (safe) report.href = item.reportUrl;
  },
  async restore(item, requestId, fetcher, api) {
    if (item.measurements || !requestId) return item;
    const response = await fetcher(`${api}/requests/${requestId}`);
    if (!response.ok) return item;
    const data = await response.json();
    if (data.url !== item.url || data.status !== item.status || !data.measurements) return item;
    return {...item, ...this.evidence(data)};
  }
};
