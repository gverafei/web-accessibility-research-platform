importScripts('platform.js', 'results.js', 'injection.js');

/* One side panel per tab (like WAVE): the panel belongs to the tab whose icon was
   clicked, switching tabs shows that tab's own panel, and each tab keeps its own
   run under the storage key `tab:<id>`, so several tabs can be remediated at once. */
const API = `${(globalThis.PLATFORM || 'http://localhost')}/api/browser-extension`;
const TERMINAL = new Set(['accepted', 'completed_with_warnings', 'failed', 'stopped']);
const tabKey = tabId => `tab:${tabId}`;
const checking = new Set();

chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({openPanelOnActionClick: false});
});

chrome.action?.onClicked.addListener(tab => {
  if (tab?.id == null) return;
  // Both calls are issued inside the click gesture; open() needs that gesture.
  chrome.sidePanel.setOptions({tabId: tab.id, path: `sidepanel.html?tab=${tab.id}`, enabled: true});
  chrome.sidePanel.open({tabId: tab.id});
});

chrome.tabs?.onRemoved?.addListener(tabId => chrome.storage.local.remove(tabKey(tabId)));

async function patchTab(tabId, patch) {
  const key = tabKey(tabId);
  const current = (await chrome.storage.local.get({[key]: {}}))[key] || {};
  const next = {...current, ...patch};
  for (const [name, value] of Object.entries(next)) if (value === undefined) delete next[name];
  await chrome.storage.local.set({[key]: next});
}

async function finishRequest(tabId) {
  if (checking.has(tabId)) return;
  checking.add(tabId);
  try {
    const key = tabKey(tabId);
    const stored = await chrome.storage.local.get({[key]: {}, locale: 'es'});
    const state = stored[key] || {};
    const locale = stored.locale;
    const requestId = state.activeRequestId;
    if (!requestId) return;
    const response = await fetch(`${API}/requests/${requestId}`, {headers: {'Accept-Language': locale}});
    const data = await response.json();
    if (!response.ok || !TERMINAL.has(data.status)) return;
    let viewUrl = null;
    let message = data.message || (locale === 'es' ? 'La remediación terminó.' : 'The remediation finished.');
    if (data.candidate_url) {
      try {
        const target = await chrome.tabs.get(tabId);
        if (new URL(target.url).origin !== new URL(state.runUrl).origin) {
          throw new Error('The original tab changed origin; reopen the source page before applying its candidate.');
        }
        const candidateUrl = new URL(data.candidate_url);
        if (candidateUrl.href !== `${API}/requests/${requestId}/candidate`) {
          throw new Error('No safe local candidate URL is available.');
        }
        const candidate = await fetch(candidateUrl.href);
        if (!candidate.ok) throw new Error(`Candidate HTTP ${candidate.status}`);
        const html = await candidate.text();
        await patchTab(tabId, {candidateView: {tabId, url: state.runUrl, viewUrl: target.url, mode: 'direct'}});
        await chrome.scripting.executeScript({target: {tabId}, world: 'MAIN', func: extensionInjection.applyCandidate, args: [html, state.runUrl]});
        viewUrl = target.url;
        message = locale === 'es'
          ? 'El candidato guardado se aplicó directamente en la pestaña original, conservando su dirección y origen. El sitio remoto no se modificó.'
          : 'The stored candidate was applied directly to the original tab, keeping its address and origin. The remote website was not modified.';
        if (data.status === 'completed_with_warnings') message += locale === 'es' ? ' Terminó con advertencias; consulta el reporte.' : ' It finished with warnings; see the report.';
      } catch (error) {
        message = locale === 'es' ? `La remediación terminó, pero no se pudo aplicar: ${error.message}` : `The remediation finished, but could not be applied: ${error.message}`;
      }
    }
    if (state.runReused) message = (locale === 'es' ? 'Resultado guardado recuperado. ' : 'Stored result recovered. ') + message;
    const completion = {url: state.runUrl, tabId, viewUrl, message, status: data.status, config: state.runConfig, reused: state.runReused,
      ...extensionResults.evidence(data), finishedAt: Date.now()};
    await patchTab(tabId, {lastCompletion: completion, completedRequestId: requestId,
      activeRequestId: undefined, runUrl: undefined, runReused: undefined});
    chrome.notifications.create(`a11y-${tabId}-${completion.finishedAt}`, {type: 'basic', iconUrl: 'icons/a11yresearch-128.png',
      title: locale === 'es' ? 'Remediación terminada' : 'Remediation finished', message});
  } catch (_) {
    // The next alarm retries transient local-backend or browser failures.
  } finally {
    checking.delete(tabId);
  }
}

async function trackActiveRequests() {
  const all = await chrome.storage.local.get(null);
  const tabs = Object.entries(all || {})
    .filter(([key, value]) => key.startsWith('tab:') && value?.activeRequestId)
    .map(([key]) => Number(key.slice(4)));
  if (!tabs.length) { await chrome.alarms.clear('a11y-remediation-poll'); return; }
  await chrome.alarms.create('a11y-remediation-poll', {periodInMinutes: .5});
  await Promise.all(tabs.map(finishRequest));
}

chrome.runtime.onMessage.addListener(message => {
  if (message?.type === 'TRACK_REMEDIATION') trackActiveRequests();
  if (message?.type === 'FINISH_REMEDIATION') finishRequest(message.tabId);
});
chrome.alarms.onAlarm.addListener(alarm => { if (alarm.name === 'a11y-remediation-poll') trackActiveRequests(); });
chrome.runtime.onStartup.addListener(trackActiveRequests);
trackActiveRequests();
