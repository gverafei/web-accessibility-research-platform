const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;
const fs = require("fs");
const { pageRejection } = require('./acquisition_quality');
const { explore, awaitBusyRegions, signals: explorationSignals } = require('./lazy_exploration');

const AXE_PROFILES = {
  wcag20a: ["wcag2a"],
  wcag20aa: ["wcag2a", "wcag2aa"],
  wcag21a: ["wcag2a", "wcag21a"],
  wcag21aa: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"],
  wcag22a: ["wcag2a", "wcag21a", "wcag22a"],
  wcag22aa: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22a", "wcag22aa"]
};

function positiveInteger(name, fallback) {
  const value = Number.parseInt(process.env[name] || "", 10);
  return Number.isFinite(value) && value >= 0 ? value : fallback;
}

function loadPolicy(overrides = {}) {
  const configuredInteger = (key, envName, fallback) => {
    const value = Number.parseInt(overrides[key] ?? process.env[envName] ?? "", 10);
    return Number.isFinite(value) && value >= 0 ? value : fallback;
  };
  return {
    page_load_timeout_ms: configuredInteger("page_load_timeout_ms", "PAGE_LOAD_TIMEOUT_MS", 60000),
    axe_hard_timeout_ms: configuredInteger("axe_hard_timeout_ms", "AXE_HARD_TIMEOUT_MS", 360000),
    network_idle_timeout_ms: configuredInteger("network_idle_timeout_ms", "NETWORK_IDLE_TIMEOUT_MS", 15000),
    page_settle_delay_ms: configuredInteger("page_settle_delay_ms", "PAGE_SETTLE_DELAY_MS", 2000),
    dom_stability_window_ms: configuredInteger("dom_stability_window_ms", "DOM_STABILITY_WINDOW_MS", 1500),
    dom_stability_timeout_ms: configuredInteger("dom_stability_timeout_ms", "DOM_STABILITY_TIMEOUT_MS", 10000),
    lazy_load_scroll: true, // Always on; reported with the measurement conditions.
    interaction_activation: true,
    scroll_step_px: configuredInteger("scroll_step_px", "SCROLL_STEP_PX", 700),
    scroll_delay_ms: configuredInteger("scroll_delay_ms", "SCROLL_DELAY_MS", 400),
    max_scroll_steps: configuredInteger("max_scroll_steps", "MAX_SCROLL_STEPS", 30)
  };
}

const MOVED_MARKERS = ["we have moved", "site has moved", "moved permanently"];
const SECURITY_MARKERS = [
  "security verification", "verify you are human", "checking your browser",
  "just a moment", "attention required", "captcha", "access denied"
];

function isMovedNotice(text) {
  const normalized = String(text || "").toLowerCase();
  return MOVED_MARKERS.some(marker => normalized.includes(marker));
}

// Frozen sources receive the native resource package as a published page (only with FROZEN_SOURCES=1).
function isFrozenSource(url) {
  try { const u = new URL(url); return process.env.FROZEN_SOURCES === '1' && u.host === 'dataset-server:8080' && /^\/frozen-sources\/\d{3}-[a-z0-9-]+\.html$/.test(u.pathname); }
  catch { return false; }
}
// SoftwareX saved only the HTML of each original. Served from
// dataset-server, its resources become cross-origin (CORS-restricted stylesheets
// are blocked) and relative URLs without <base> resolve to dataset-server. The
// frozen document is therefore served at the URL SoftwareX captured it from,
// restoring its original origin; every other request behaves as before. No CORS
// grant is manufactured.
const FROZEN_ORIGIN_VERSION='softwarex-original-origin-v1';
async function frozenOrigin(url){
  if(!isFrozenSource(url))return null;
  const local=new URL(url),manifest=await (await fetch(new URL('origins.json',local))).json();
  const origin=manifest?.origins?.[local.pathname.split('/').pop()];
  if(manifest?.version!=='frozen-sources-origins-v1'||typeof origin!=='string')throw new Error('Frozen SoftwareX origin is unavailable');
  const target=new URL(origin);if(!['http:','https:'].includes(target.protocol)||target.username||target.password)throw new Error('Invalid frozen SoftwareX origin');
  const response=await fetch(local);if(!response.ok)throw new Error('Frozen SoftwareX copy is unavailable');
  return {origin:target.href,document:Buffer.from(await response.arrayBuffer()),version:FROZEN_ORIGIN_VERSION};
}
function isLocalDatasetUrl(url) {
  try {
    return new URL(url).hostname.toLowerCase() === "dataset-server";
  } catch {
    return false;
  }
}

// A challenge page has little else to say. A homepage with a login form that asks for a captcha,
// or with the words in its news, is a page to evaluate.
const CHALLENGE_TEXT_LIMIT = 1500;
function isSecurityChallenge(url, title, body) {
  // Uploaded HTML is already the research artifact. Words such as
  // "verification" or "access denied" may legitimately occur in its page
  // content and do not represent a publisher blocking acquisition.
  if (isLocalDatasetUrl(url)) return false;
  const words = String(body || "").trim();
  const normalized = `${title || ""}\n${words.length < CHALLENGE_TEXT_LIMIT ? words : ""}`.toLowerCase();
  let path = "";
  try {
    const parsed = new URL(url);
    path = `${parsed.pathname} ${parsed.search}`.toLowerCase();
  } catch {}
  const challengePath = ["verify", "verification", "captcha", "challenge", "blocked"]
    .some(marker => path.includes(marker));
  return challengePath || SECURITY_MARKERS.some(marker => normalized.includes(marker));
}

function acquisitionRejection(metrics, pageTitle = "") {
  const domNodes = Number(metrics?.dom_nodes || 0);
  const visibleTextLength = Number(metrics?.visible_text_length || 0);
  const sameDomainLinks = Number(metrics?.same_domain_links || 0);
  if (domNodes < 10) {
    return "Acquisition excluded: the rendered page contained fewer than 10 HTML elements.";
  }
  if (!String(pageTitle || "").trim() && domNodes <= 20 && visibleTextLength < 80) {
    return "Acquisition excluded: the publisher returned a blank or minimal response.";
  }
  if (sameDomainLinks > 5000) {
    return "Acquisition excluded: the page contained more than 5,000 same-domain links.";
  }
  return null;
}

async function settleLazyResources(page, policy) {
  await require('./network_watch').watch(page).quiet({
    quietMs: 500, limitMs: Math.min(10000, policy.network_idle_timeout_ms)
  });
  await page.evaluate(async () => {
    const images = [...document.images].filter(image => image.currentSrc || image.src);
    const decoded = Promise.all(images.map(async image => {
      try {
        if (!image.complete) {
          await new Promise(resolve => {
            image.addEventListener("load", resolve, { once: true });
            image.addEventListener("error", resolve, { once: true });
          });
        }
        if (image.decode) await image.decode().catch(() => {});
      } catch {}
    }));
    await Promise.race([decoded, new Promise(resolve => setTimeout(resolve, 8000))]);
  });
}

/** Waits until the document stops changing. With `contentOnly`, animations do not count: they rewrite
 * styles for as long as the page is open (docker.com, about 290 times a second, always used the whole limit). */
async function waitForDomStability(page, policy, {contentOnly = false} = {}) {
  const startedAt = Date.now();
  let stableSince = Date.now();
  let previousSignature = null;

  while (Date.now() - startedAt < policy.dom_stability_timeout_ms) {
    const signature = await page.evaluate(contentOnly => {
      const elements = document.querySelectorAll("*");
      if (!contentOnly) return `${elements.length}:${document.documentElement.outerHTML.length}`;
      const styling = new Set(["style", "class", "transform", "d"]);
      let length = document.documentElement.textContent.length;
      for (const element of elements) for (const { name, value } of element.attributes) {
        if (!styling.has(name)) length += name.length + value.length;
      }
      return `${elements.length}:${length}`;
    }, contentOnly);
    if (signature === previousSignature) {
      if (Date.now() - stableSince >= policy.dom_stability_window_ms) {
        return { stable: true, wait_ms: Date.now() - startedAt };
      }
    } else {
      previousSignature = signature;
      stableSince = Date.now();
    }
    await page.waitForTimeout(Math.min(250, policy.dom_stability_window_ms || 250));
  }
  return { stable: false, wait_ms: Date.now() - startedAt };
}

async function extractHtmlMetrics(page) {
  return await page.evaluate(() => {
    const URL = window.__a11yHarnessURL || window.URL;
    const getLang = () => document.documentElement.getAttribute("lang") || "";
    const currentHost = location.hostname.replace(/^www\./, "").toLowerCase();
    const links = [...document.querySelectorAll("a[href]")];
    const sameDomainLinks = links.filter(link => {
      try { return new URL(link.href, location.href).hostname.replace(/^www\./, "").toLowerCase() === currentHost; }
      catch { return false; }
    }).length;
    const ariaAttributes = [...document.querySelectorAll("*")].reduce((total, element) =>
      total + [...element.attributes].filter(attribute => attribute.name.startsWith("aria-")).length, 0);
    const skipLinks = links.filter(link => {
      const href = link.getAttribute("href") || "";
      return href.startsWith("#") && href.length > 1;
    });

    return {
      html_size: document.documentElement.outerHTML.length,
      dom_nodes: document.querySelectorAll("*").length,
      images: document.querySelectorAll("img").length,
      images_without_alt: document.querySelectorAll("img:not([alt])").length,
      links: links.length,
      same_domain_links: sameDomainLinks,
      buttons: document.querySelectorAll("button").length,
      forms: document.querySelectorAll("form").length,
      inputs: document.querySelectorAll("input, select, textarea").length,
      headings: document.querySelectorAll("h1, h2, h3, h4, h5, h6").length,
      h1_count: document.querySelectorAll("h1").length,
      language_declared: getLang(),
      visible_text_length: (document.body?.innerText || "").trim().length,
      aria_attributes: ariaAttributes,
      uses_aria: ariaAttributes > 0 || document.querySelector("[role]") !== null,
      skip_links: skipLinks.length,
      broken_skip_links: skipLinks.filter(link => {
        const id = decodeURIComponent((link.getAttribute("href") || "").slice(1));
        return id && !document.getElementById(id) && !document.querySelector(`[name="${CSS.escape(id)}"]`);
      }).length,
      ambiguous_links: links.filter(link => {
        const imageAlt = [...link.querySelectorAll("img")].map(image => image.alt || "").join(" ");
        const text = `${link.innerText || ""} ${link.getAttribute("aria-label") || ""} ${imageAlt}`
          .trim().replace(/\s+/g, " ").toLowerCase();
        const exact = new Set(["here", "more", "more...", "details", "more details", "link",
          "this page", "continue", "continue reading", "read more", "button"]);
        return text.includes("click here") || text.includes("click") || exact.has(text);
      }).length,
      doctype: document.doctype ? `<!DOCTYPE ${document.doctype.name}>` : "",
      valid_html5_doctype: Boolean(document.doctype && document.doctype.name.toLowerCase() === "html"),
      has_main_landmark: document.querySelector("main, [role='main']") !== null,
      has_nav_landmark: document.querySelector("nav, [role='navigation']") !== null,
      has_header_landmark: document.querySelector("header, [role='banner']") !== null,
      has_footer_landmark: document.querySelector("footer, [role='contentinfo']") !== null
    };
  });
}

function summarizeAxeResults(results, standard, includeBestPractices, tags) {
  const countNodes = entries => entries.reduce((total, entry) => total + entry.nodes.length, 0);
  const nodesByImpact = (entries, impact) => countNodes(entries.filter(entry => entry.impact === impact));
  const rulesByImpact = (entries, impact) => entries.filter(entry => entry.impact === impact).length;
  const bestPracticeViolations = results.violations.filter(entry =>
    Array.isArray(entry.tags) && entry.tags.includes("best-practice")
  );
  const wcagViolations = results.violations.filter(entry => !bestPracticeViolations.includes(entry));
  const bestPracticeIncomplete = results.incomplete.filter(entry =>
    Array.isArray(entry.tags) && entry.tags.includes("best-practice")
  );
  const wcagIncomplete = results.incomplete.filter(entry => !bestPracticeIncomplete.includes(entry));

  return {
    violations: countNodes(results.violations),
    critical: nodesByImpact(results.violations, "critical"),
    serious: nodesByImpact(results.violations, "serious"),
    moderate: nodesByImpact(results.violations, "moderate"),
    minor: nodesByImpact(results.violations, "minor"),
    failed_rules: results.violations.length,
    critical_rules: rulesByImpact(results.violations, "critical"),
    serious_rules: rulesByImpact(results.violations, "serious"),
    moderate_rules: rulesByImpact(results.violations, "moderate"),
    minor_rules: rulesByImpact(results.violations, "minor"),
    needs_review: countNodes(results.incomplete),
    needs_review_rules: results.incomplete.length,
    best_practice_issues: countNodes(bestPracticeViolations),
    best_practice_rules: bestPracticeViolations.length,
    wcag_violations: countNodes(wcagViolations),
    wcag_critical: nodesByImpact(wcagViolations, "critical"),
    wcag_serious: nodesByImpact(wcagViolations, "serious"),
    wcag_moderate: nodesByImpact(wcagViolations, "moderate"),
    wcag_minor: nodesByImpact(wcagViolations, "minor"),
    wcag_failed_rules: wcagViolations.length,
    wcag_needs_review: countNodes(wcagIncomplete),
    standard,
    include_best_practices: includeBestPractices,
    tags
  };
}

const LOAD_EVENT_WAIT_MS = 10000;
async function runAxe(url, screenshotPath = null, options = {}) {
  const policy = loadPolicy(options.runtimeConfig || {});
  const standard = Object.hasOwn(AXE_PROFILES, options.standard) ? options.standard : "wcag22aa";
  const includeBestPractices = options.includeBestPractices === true;
  let chrome;
  if(options.lighthouseSnapshot){
    chrome=await require('chrome-launcher').launch({chromePath:'/usr/bin/chromium',chromeFlags:['--headless','--no-sandbox','--disable-dev-shm-usage',...require('./desktop_profile').launchArgs()]});
    if(process.send)process.send({type:'browser_pid',pid:chrome.pid});
  }
  const browser = chrome ? await chromium.connectOverCDP('http://127.0.0.1:'+chrome.port) : await chromium.launch({
    headless: true,
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox", "--disable-dev-shm-usage", ...require('./desktop_profile').launchArgs()]
  });

  const context = await browser.newContext({
    ...require('./desktop_profile').contextOptions()
  });
  const page = await context.newPage();
  const networkWatch = require('./network_watch').watch(page);
  await require('./media_source_observation').install(page);
  await require('./native_media_pause').install(page);
  await require('./observed_mse_buffers').install(page);
  await require('./observed_worker_media').install(page);
  await require('./measurement_state').install(page);
  const resourceCollector=require('./native_resources').collect(page);
  await resourceCollector.ready;
  let hardTimedOut = false;
  const hardTimeout = setTimeout(() => {
    hardTimedOut = true;
    // Most Playwright operations reject when their browser is closed. A
    // whole-page limit prevents one hostile or pathological page from holding
    // the single-URL worker for the HTTP client's 15-minute timeout.
    browser.close().catch(() => {});
  }, policy.axe_hard_timeout_ms);

  try {
    const readHtmlResponse = async response => {
      try {
        if (!response) return null;
        // Some otherwise valid home pages omit or misdeclare Content-Type.
        // Playwright has already committed this response as the main document,
        // so retain any non-empty textual body and validate it against the
        // rendered HTML document below instead of trusting the header alone.
        const body = await response.text();
        if (body && body.trim()) return body;
      } catch {
        // A navigation can complete even when Chromium cannot retain its body.
      }
      return response ? await mainDocumentResponses.read(response.url()) : null;
    };
    // Retain a bounded main-document network buffer. Heavy dynamic pages can
    // otherwise evict the original body before Playwright reads it. Never
    // fabricate a response from the rendered DOM or a second HTTP request.
    const network = await context.newCDPSession(page);
    const mainDocumentResponses = require('./main_document_response').collect(network);
    await network.send('Network.enable', {
      maxTotalBufferSize: 200 * 1024 * 1024,
      maxResourceBufferSize: 100 * 1024 * 1024
    });
    const frozen = await frozenOrigin(url);
    if (frozen) {
      let served = false;
      await page.route(target => target.href === frozen.origin, async route => {
        const request = route.request();
        if (!served && request.isNavigationRequest() && request.frame() === page.mainFrame()) {
          served = true;
          return route.fulfill({status: 200, contentType: 'text/html; charset=utf-8', body: frozen.document});
        }
        return route.fallback();
      });
    }
    const clock = require('./stage_clock').start();
    const moves = require('./moved_page').follow(page);
    let navigationResponse = await page.goto(frozen ? frozen.origin : url, {
      waitUntil: "domcontentloaded",
      timeout: policy.page_load_timeout_ms
    });
    // Read the main-document body before scrolling, stabilization and Axe can
    // evict it from Chromium's network cache. The rendered DOM is stored later.
    let responseHtml = await readHtmlResponse(navigationResponse);
    clock.lap('navigation');

    const stabilizePage = async () => {
      const { quiet: networkIdleReached } = await networkWatch.quiet({
        quietMs: 1000, limitMs: policy.network_idle_timeout_ms
      });
      // What a page prepares when it finishes loading belongs to its evidence. Some never finish.
      await page.waitForLoadState('load', {timeout: LOAD_EVENT_WAIT_MS}).catch(() => {});
      clock.lap('network_quiet');
      const exploration = await explore(page, policy);
      clock.lap('exploration');
      await settleLazyResources(page, policy);
      clock.lap('lazy_resources');
      const busyRegions = await awaitBusyRegions(page);
      clock.lap('busy_regions');
      const domStability = await waitForDomStability(page, policy, {contentOnly: true});
      await page.waitForTimeout(policy.page_settle_delay_ms);
      clock.lap('dom_stability');
      return { networkIdleReached, exploration, busyRegions, domStability };
    };

    const settlePage = () => moves.settle(stabilizePage, async response => {
      navigationResponse = response;
      responseHtml = await readHtmlResponse(response);
    });
    let stabilization = await settlePage();
    let pageTitle = await page.title().catch(() => "");
    let bodyText = await page.locator("body").innerText({ timeout: 5000 }).catch(() => "");
    let reviewText = `${pageTitle}\n${bodyText.slice(0, 4000)}`.toLowerCase();
    const localDataset = isLocalDatasetUrl(url);
    if (!localDataset && isMovedNotice(reviewText)) {
      const relocationUrl = await page.locator("a[href]").evaluateAll((links, currentUrl) => {
        const URL = window.__a11yHarnessURL || window.URL;
        const currentHost = new URL(currentUrl).hostname.replace(/^www\./, "");
        const candidates = links.map(link => {
          try {
            const target = new URL(link.href, currentUrl);
            const targetHost = target.hostname.replace(/^www\./, "");
            return { href: target.href, external: targetHost !== currentHost, text: (link.textContent || "").trim() };
          } catch { return null; }
        }).filter(Boolean).filter(item => item.href.startsWith("http"));
        return (candidates.find(item => item.external && !/privacy|terms|contact/i.test(item.text)) || candidates.find(item => item.external))?.href || null;
      }, page.url()).catch(() => null);
      if (relocationUrl) {
        navigationResponse = await page.goto(relocationUrl, {
          waitUntil: "domcontentloaded",
          timeout: policy.page_load_timeout_ms
        });
        responseHtml = await readHtmlResponse(navigationResponse);
        stabilization = await settlePage();
        pageTitle = await page.title().catch(() => "");
        bodyText = await page.locator("body").innerText({ timeout: 5000 }).catch(() => "");
        reviewText = `${pageTitle}\n${bodyText.slice(0, 4000)}`.toLowerCase();
      }
    }

    // With keep_blocked_pages (off by default) a block, an error or an empty page is captured like any
    // other and returned as evidence without audits. Pages outside the study's scope are never kept.
    const keepBlocked = options.qualityPolicy?.keep_blocked_pages === true;
    let blocked = null;
    if (!localDataset && isSecurityChallenge(page.url(), pageTitle, bodyText)) {
      blocked = "Acquisition blocked by a security challenge; the publisher page was not evaluated.";
      if (!keepBlocked) throw new Error(blocked);
    }
    if (!localDataset) {
      const observed = {url: page.url(), title: pageTitle, body: bodyText, httpStatus: navigationResponse?.status() || 200};
      const rejection = pageRejection(observed, options.qualityPolicy);
      if (rejection && !(keepBlocked && rejection === pageRejection(observed))) throw new Error(rejection);
      blocked ??= rejection;
    }

    const capturedUrl = page.url();
    const acquisitionSignals = [];
    if (!responseHtml) acquisitionSignals.push('original_response_missing');
    const requestedHost = new URL(url).hostname.replace(/^www\./, "");
    const capturedHost = new URL(capturedUrl).hostname.replace(/^www\./, "");
    if (requestedHost !== capturedHost && !frozen) acquisitionSignals.push("cross_domain_redirect");

    let screenshotMode = null;
    let nativeReference = null;
    if(screenshotPath && (!localDataset || isFrozenSource(url))){
      nativeReference=await require('./native_reference').capture(page,resourceCollector,screenshotPath,policy,clock);
      screenshotMode='desktop_viewport_segments';
    }else if(screenshotPath){
      await require('./frozen_media').settle(page);
      await require('./desktop_capture').prepare(page);
      await require('./desktop_capture').capture(page,screenshotPath);
      screenshotMode='desktop_viewport_segments';
    }

    // Materialize CSS-in-JS rules into the rendered snapshot (cssom_snapshot.js).
    const cssom = nativeReference ? await require('./cssom_snapshot').materialize(page, nativeReference.html) : null;
    const html = nativeReference ? cssom.html : await page.content();
    const resourceQuality = await page.evaluate(() => ({
      images_total: document.images.length,
      broken_image_urls: [...document.images].filter(image => image.complete && image.naturalWidth === 0 && (image.currentSrc || image.src)).map(image => image.currentSrc || image.src),
      pending_image_urls: [...document.images].filter(image => !image.complete).map(image => image.currentSrc || image.src),
      scroll_height: document.documentElement.scrollHeight,
      iframe_count: document.querySelectorAll('iframe').length
    }));
    const htmlMetrics = await extractHtmlMetrics(page);
    if(screenshotPath && (!localDataset || isFrozenSource(url))){
      const {resources,visible,mse_buffer_reference,worker_media_reference,native_control_reference}=nativeReference;
      fs.writeFileSync(screenshotPath+'.resources.json',JSON.stringify({schema:'a11yharness/1',...resources,
       requested_url:url,captured_url:capturedUrl,...(frozen?{frozen_origin:{version:frozen.version,origin:frozen.origin}}:{}),network:responseHtml||'',rendered:html,visible,mse_buffer_reference,worker_media_reference,native_control_reference,
       scope:'Native acquisition resource package; immutable response and rendered evidence',
       screenshot_path:screenshotPath,desktop_profile:require('./desktop_profile').VERSION,
       reference_version:nativeReference.version,media_pause:nativeReference.media_pause,video_frames:nativeReference.video_frames,measurement_state:nativeReference.measurement_state,
       carousel_state:nativeReference.carousel_state,cssom_snapshot:cssom.evidence,attribute_drift:nativeReference.attribute_drift,resource_stability:nativeReference.resource_stability,segment_preparation:nativeReference.segment_preparation}));
    }
    const rejection = localDataset ? null : acquisitionRejection(htmlMetrics, pageTitle);
    if (rejection && !keepBlocked) throw new Error(rejection);
    blocked ??= rejection;
    if (blocked) return {
      blocked, html, response_html: responseHtml, screenshot_path: screenshotMode ? screenshotPath : null, screenshot_mode: screenshotMode,
      acquisition: {captured_url: capturedUrl, page_title: pageTitle, signals: [...acquisitionSignals, 'blocked_page']}
    };
    clock.lap('document_evidence');
    const tags = [...AXE_PROFILES[standard]];
    if (!tags.includes("best-practice")) tags.push("best-practice");
    const nativePhase = nativeReference ? await require('./phase_evidence').observe(page,'native_before_axe') : null;
    const scrollState=require('./audit_scroll_state');await scrollState.capture(page);
    let results,scrollRestoration;
    try{results = await new AxeBuilder({ page, axeSource: require('./axe_name_guard').source() }).withTags(tags).analyze();}
    finally{scrollRestoration=await scrollState.restore(page);}
    if(nativeReference && await page.content()!==html){
      const after=await require('./phase_evidence').observe(page,'native_after_axe');
      // Axe's injected executable scripts are not visible page content. Apply
      // the common DOM/origin/geometry/paint/native-state contract rather than
      // rejecting a page for the auditor's own script serialization alone.
      if(!require('./phase_evidence').equivalent(nativePhase,after)){
        fs.writeFileSync(screenshotPath+'.instability.json',JSON.stringify(require('./phase_evidence').summarize([nativePhase,after])));
        throw new Error('Native reference changed during Axe measurement');
      }
    }

    await require('./failure_styles').enrich(page, results);
    clock.lap('axe');

    const summary = summarizeAxeResults(results, standard, includeBestPractices, tags);
    if(nativeReference)nativeReference.measurement_state.audit_scroll_restoration=scrollRestoration;
    const lighthouseResult=options.lighthouseSnapshot ? await require('./native_lighthouse_snapshot').snapshot(page,chrome.port) : null;
    if(nativePhase&&lighthouseResult){
      const after=await require('./phase_evidence').observe(page,'native_after_lighthouse');
      if(!require('./phase_evidence').equivalent(nativePhase,after)){
        fs.writeFileSync(screenshotPath+'.instability.json',JSON.stringify(require('./phase_evidence').summarize([nativePhase,after])));
        throw new Error('Native reference changed during Lighthouse snapshot');
      }
    }
    clock.lap('lighthouse');
    // Comparator only, in the same document and after every phase check; never rejects.
    const ibm = await require('./ibm_equal_access').measure(page, standard);
    await require('./failure_styles').enrichIbm(page, ibm.raw);
    clock.lap('ibm');
    if (summary.violations === 0) acquisitionSignals.push("zero_axe_issues");
    if (!screenshotMode) acquisitionSignals.push("screenshot_missing");
    acquisitionSignals.push(...explorationSignals(stabilization.exploration, stabilization.busyRegions));

    return {
      summary,
      ibm,
      lighthouse_result:lighthouseResult,
      html,
      response_html: responseHtml,
      html_metrics: htmlMetrics,
      load_metadata: {
        policy,
        network_idle_reached: stabilization.networkIdleReached,
        scroll_steps: stabilization.exploration.steps,
        exploration: stabilization.exploration,
        busy_regions: stabilization.busyRegions,
        dom_stable: stabilization.domStability.stable,
        dom_stability_wait_ms: stabilization.domStability.wait_ms,
        resource_quality: resourceQuality,
        stage_seconds: clock.seconds,
        audit_scroll_restoration:scrollRestoration
      },
      screenshot_path: screenshotMode ? screenshotPath : null,
      screenshot_mode: screenshotMode,
      acquisition: {
        captured_url: capturedUrl,
        page_title: pageTitle,
        lighthouse_mode:lighthouseResult?'snapshot':'separate_navigation',
        signals: acquisitionSignals
      },
      raw: results
    };

  } catch (error) {
    if (hardTimedOut) {
      throw new Error(`Axe hard timeout after ${policy.axe_hard_timeout_ms} ms`, { cause: error });
    }
    throw error;
  } finally {
    clearTimeout(hardTimeout);
    await context.close().catch(() => {});
    await browser.close().catch(() => {});
    if(chrome){try{await chrome.kill();}catch{}}
  }
}

module.exports = {
  AXE_PROFILES, acquisitionRejection, isLocalDatasetUrl, isMovedNotice, isSecurityChallenge,
  loadPolicy, runAxe, settleLazyResources, summarizeAxeResults, waitForDomStability
};
