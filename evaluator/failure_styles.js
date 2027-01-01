'use strict';

// Diagnostic reads only. Detector findings, scores, DOM and scroll stay intact.
// Each locator is {css}, {xpath} or null.
function collect(page, locators) {
  return page.evaluate(locators => locators.map(locator => {
    if (!locator) return null;
    let element;
    try {
      element = locator.css ? document.querySelector(locator.css)
        : document.evaluate(locator.xpath, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
    } catch { return null; }
    if (!element || element.nodeType !== 1) return null;
    const styles = target => {
      const css = getComputedStyle(target);
      return {color: css.color, background: css.backgroundColor, opacity: css.opacity,
        display: css.display, visibility: css.visibility, font_size: css.fontSize};
    };
    const ancestors = [];
    for (let parent = element.parentElement; parent && ancestors.length < 6;
      parent = parent.parentElement) {
      ancestors.push({element: parent.tagName.toLowerCase(), id: parent.id,
        ...styles(parent)});
    }
    return {computed_style: styles(element), ancestor_styles: ancestors};
  }), locators);
}

async function enrich(page, results) {
  const nodes = (results.violations || []).flatMap(violation =>
    (violation.nodes || []).slice(0, 12));
  let evidence;
  try {
    evidence = await collect(page, nodes.map(node => Array.isArray(node.target) &&
      node.target.length === 1 && typeof node.target[0] === 'string' ? {css: node.target[0]} : null));
  } catch (error) {
    results.failure_style_diagnostic = {status: 'unavailable', reason: error.message};
    return results;
  }
  nodes.forEach((node, index) => {
    if (evidence[index]) Object.assign(node, evidence[index]);
  });
  return results;
}

// IBM reports only the contrast ratio. Without the colors the repair
// model declined every contrast repair (hostinger.com, 10 of 16 findings). The same reads as
// for Axe are added to the stored items; verdicts, counts and messages stay unchanged.
const IBM_STYLE_RULES = new Set(['text_contrast_sufficient']);
const IBM_STYLE_LIMIT = 48;
async function enrichIbm(page, items) {
  const nodes = (items || []).filter(item => IBM_STYLE_RULES.has(item.ruleId) && item.value?.[1] === 'FAIL'
    && typeof item.path?.dom === 'string').slice(0, IBM_STYLE_LIMIT);
  if (!nodes.length) return items;
  try {
    const evidence = await collect(page, nodes.map(item => ({xpath: item.path.dom})));
    nodes.forEach((item, index) => { if (evidence[index]) Object.assign(item, evidence[index]); });
  } catch { /* diagnostic evidence only: the findings stay as measured */ }
  return items;
}

module.exports = {enrich, enrichIbm};
