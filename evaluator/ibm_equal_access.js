/* IBM Equal Access Accessibility Checker (accessibility-checker-engine, Apache-2.0):
   a second, independent violation count next to Axe. It runs in the same measured
   document, after Axe and the Lighthouse snapshot, by evaluating ace.js as a script
   (no <script> element is inserted, so the DOM stays unchanged). It never rejects an
   acquisition or a candidate: a failure is recorded and the page keeps its Axe and
   Lighthouse measurements. It is a comparator only; acceptance gates do not read it. */
const fs = require('node:fs');
const path = require('node:path');

const ENGINE_DIR = path.dirname(require.resolve('accessibility-checker-engine/package.json'));
const ENGINE_VERSION = require('accessibility-checker-engine/package.json').version;
const TIMEOUT_MS = 90000;
let engineSource = null;

// Same WCAG version and level as Axe: the WCAG_2_x rule set (never IBM_Accessibility),
// and for a level-A standard only rules mapped to level-A success criteria are counted.
function rulesetFor(standard = 'wcag22aa') {
  const version = /^wcag(2)(\d)/.exec(standard);
  return version ? `WCAG_${version[1]}_${version[2]}` : 'WCAG_2_2';
}
function levelsFor(standard = 'wcag22aa') {
  return /aa$/.test(standard || 'wcag22aa') ? ['A', 'AA'] : ['A'];
}
const inLevel = (item, levels) => !item.wcag?.length || item.wcag.some(entry => levels.includes(entry.split(' ').pop()));

// Categories as the IBM Accessibility Checker extension shows them:
// Violations = VIOLATION/FAIL (the main count, like Axe violations);
// Needs review = VIOLATION/POTENTIAL or MANUAL; Recommendations = any RECOMMENDATION
// that did not pass (IBM's counterpart of Axe best practices). Only violations are counted.
const isViolation = item => item.value?.[0] === 'VIOLATION' && item.value?.[1] === 'FAIL';
const needsReview = item => item.value?.[0] === 'VIOLATION' && ['POTENTIAL', 'MANUAL'].includes(item.value?.[1]);
const isRecommendation = item => item.value?.[0] === 'RECOMMENDATION' && item.value?.[1] !== 'PASS';

function summarize(results, ruleset, levels = ['A', 'AA'], elements = null) {
  results = results.filter(item => inLevel(item, levels));
  const fails = results.filter(isViolation);
  return {
    violations: fails.length,
    failed_rules: new Set(fails.map(item => item.ruleId)).size,
    needs_review: results.filter(needsReview).length,
    recommendations: results.filter(isRecommendation).length,
    // "Current status": percentage of checked elements with no violation or item to review.
    elements_checked: elements?.checked ?? null,
    elements_with_issues: elements?.withIssues ?? null,
    score: elements?.checked ? Math.round(100 * (elements.checked - elements.withIssues) / elements.checked) : null,
    ruleset,
    levels,
    engine: 'accessibility-checker-engine',
    engine_version: ENGINE_VERSION
  };
}

async function measure(page, standard, {timeoutMs = TIMEOUT_MS} = {}) {
  engineSource ??= fs.readFileSync(path.join(ENGINE_DIR, 'ace.js'), 'utf8');
  const ruleset = rulesetFor(standard);
  const levels = levelsFor(standard);
  if (timeoutMs <= 0)
    return {summary: {error: 'IBM Equal Access skipped: no instrument time remaining', ruleset, engine_version: ENGINE_VERSION}, raw: null};
  let timer;
  const work = (async () => {
    await page.evaluate(engineSource);
    return page.evaluate(async ({id, wanted}) => {
      const checker = new ace.Checker();
      // Success criteria (number and level) of each rule in this WCAG rule set.
      const criteria = {};
      for (const checkpoint of (checker.guidelines || []).find(set => set.id === id)?.checkpoints || [])
        for (const rule of checkpoint.rules || []) (criteria[rule.id] ??= []).push(`${checkpoint.num} ${checkpoint.wcagLevel}`);
      const report = await checker.check(document, [id]);
      const levelOf = rule => (criteria[rule] || []).map(entry => entry.split(' ').pop());
      const inScope = item => !levelOf(item.ruleId).length || levelOf(item.ruleId).some(level => wanted.includes(level));
      const scoped = report.results.filter(inScope);
      // Element totals for the score come from every checked element, passes included.
      const checked = new Set(scoped.map(item => item.path?.dom).filter(Boolean));
      const withIssues = new Set(scoped.filter(item => item.value?.[0] === 'VIOLATION' && item.value?.[1] !== 'PASS')
        .map(item => item.path?.dom).filter(Boolean));
      // Keep only what is counted or reviewed; passes are not stored.
      return {elements: {checked: checked.size, withIssues: withIssues.size},
        items: scoped.filter(item => item.value?.[1] !== 'PASS').map(item => ({
          ruleId: item.ruleId, reasonId: item.reasonId, value: item.value, wcag: criteria[item.ruleId] || [],
          path: item.path, message: item.message, snippet: item.snippet
        }))};
    }, {id: ruleset, wanted: levels});
  })();
  const timeout = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`IBM Equal Access timeout after ${timeoutMs} ms`)), timeoutMs); });
  try {
    const {items, elements} = await Promise.race([work, timeout]);
    return {summary: summarize(items, ruleset, levels, elements), raw: items};
  } catch (error) {
    return {summary: {error: String(error?.message || error).slice(0, 500), ruleset, engine_version: ENGINE_VERSION}, raw: null};
  } finally {
    clearTimeout(timer);
  }
}

module.exports = {ENGINE_VERSION, isViolation, levelsFor, measure, needsReview, rulesetFor, summarize};
