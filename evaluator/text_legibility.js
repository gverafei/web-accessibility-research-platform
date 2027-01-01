'use strict';
// Contrast of recolored text against the pixels actually painted behind it.
// IBM computes the background from CSS colors and ignores gradients and images, so it reported a
// legible white "EN" on purple as 1.05; the repair made it near-black, the count improved and no
// safeguard noticed (hostinger.com #160). The added repair style sheet is switched off and on in
// the same frozen document, so carousels or banners cannot cause a difference.
const jpeg = require('jpeg-js');
const VERSION = 'rendered-text-legibility-v6';
const REPAIR_STYLE = 'style[data-warp-repair="true"]';
const MAX_ELEMENTS = 60, PER_GROUP = 3, MIN_LOSS = 0.3;

const luminance = rgb => {
  const [r, g, b] = rgb.map(value => {
    const channel = value / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
};

// Median contrast between the text color and the background, both as painted. `ink` is the same
// clip with the text's line filled with the text color, so opacity and any translucent layer above
// the page change both alike (saojoaofarmacias.com.br: prices under a dimmed modal backdrop were
// compared as undimmed text on a dimmed background, and a sound repair was rejected).
function contrast(back, ink) {
  const values = [], pixels = back.width * back.height, step = Math.max(1, Math.floor(pixels / 4000));
  const at = (image, index) => [...image.data.subarray(index * 4, index * 4 + 3)];
  for (let index = 0; index < pixels; index += step) values.push([ratio(at(ink, index), at(back, index)), at(ink, index), at(back, index)]);
  values.sort((a, b) => a[0] - b[0]);
  const [value, text, behind] = values[Math.floor(values.length / 2)];
  return {value: round(value), text, behind};
}
const round = value => Math.round(value * 100) / 100;

// The requirement applies to the page, not to the page seen through a modal backdrop. The line is
// painted white and black: what they lose on the way to the screen is the layer above, and it is
// removed from the measured colors. An element with its own opacity is left as painted.
async function uncovered(page, index, measured, hold) {
  if (measured.some(item => item.faded)) return null;
  const tones = [];
  for (const tone of ['#fff', '#000']) tones.push(await measure(page, index, tone, hold));
  if (tones.some(item => !item)) return null;
  const [white, black] = tones.map(item => item.colors.text);
  const passed = white.map((value, channel) => (value - black[channel]) / 255);
  if (Math.min(...passed) > 0.97 || Math.min(...passed) < 0.1) return null;
  const clear = rgb => rgb.map((value, channel) => Math.min(255, Math.max(0, (value - black[channel]) / passed[channel])));
  return measured.map(item => round(ratio(clear(item.colors.text), clear(item.colors.behind))));
}

// Elements with their own text and everything that decides their color, in document order.
function inventory(page) {
  return page.evaluate(() => {
    const state = window.__harnessLegibility;
    return state.elements.map(element => {
      const chain = []; let opacity = 1;
      const own = getComputedStyle(element);
      for (let node = element; node; node = node.parentElement) {
        const style = getComputedStyle(node);
        opacity *= Number(style.opacity);
        chain.push(style.backgroundColor + '|' + style.backgroundImage);
      }
      return {fill: own.webkitTextFillColor, opacity, backgrounds: chain.join('>')};
    });
  });
}

// A text is painted when hiding its glyphs changes the image. Hit testing is not used: a
// transparent link stretched over a card receives the click but covers nothing.
const painted = (shown, hidden) => {
  for (let index = 0; index < shown.data.length; index += 1) if (Math.abs(shown.data[index] - hidden.data[index]) > 12) return true;
  return false;
};

// `hold` leaves the page where it is: the state under test is the one the page has after scrolling.
async function measure(page, index, tone = null, hold = false) {
  const box = await page.evaluate(([index, tone, hold]) => {
    const element = window.__harnessLegibility.elements[index], style = getComputedStyle(element);
    if (!element.checkVisibility({checkVisibilityCSS: true}) || style.webkitBackgroundClip === 'text') return null;
    if (!hold) element.scrollIntoView({block: 'center', inline: 'nearest', behavior: 'instant'});
    const range = document.createRange();
    const node = [...element.childNodes].find(child => child.nodeType === 3 && child.data.trim());
    range.selectNodeContents(node);
    const rect = [...range.getClientRects()].find(item => item.width >= 2 && item.height >= 2);
    if (!rect) return null;
    const x = Math.max(0, rect.left), y = Math.max(0, rect.top);
    const width = Math.min(innerWidth, rect.right) - x, height = Math.min(innerHeight, rect.bottom) - y;
    if (width < 2 || height < 2) return null;
    // A highlight paints the line without changing the document.
    window.__harnessLegibility.ink.replaceSync(`::highlight(harness-ink){background-color:${tone || style.webkitTextFillColor}!important;color:transparent!important}`);
    window.__harnessLegibility.range = range;
    let faded = false;
    for (let parent = element; parent; parent = parent.parentElement) faded ||= Number(getComputedStyle(parent).opacity) < 1;
    const size = parseFloat(style.fontSize), large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    return {clip: {x, y, width: Math.min(width, 600), height: Math.min(height, 200)}, faded, css: style.webkitTextFillColor, required: large ? 3 : 4.5};
  }, [index, tone, hold]);
  if (!box) return null;
  const take = async () => jpeg.decode(await page.screenshot({type: 'jpeg', quality: 100, clip: box.clip, caret: 'initial'}), {useTArray: true});
  const shown = await take();
  // The fill color hides the glyphs without changing currentColor (icons, borders).
  await page.evaluate(() => { window.__harnessLegibility.hide.disabled = false; });
  try {
    const hidden = await take();
    await page.evaluate(() => CSS.highlights.set('harness-ink', new Highlight(window.__harnessLegibility.range)));
    const ink = await take();
    const colors = contrast(hidden, ink);
    return {painted: painted(shown, hidden), color: box.css, required: box.required, contrast: colors.value, colors, faded: box.faded};
  } finally {
    await page.evaluate(() => { CSS.highlights.delete('harness-ink'); window.__harnessLegibility.hide.disabled = true; });
  }
}

const repair = (page, enabled) => page.evaluate(([selector, enabled]) => {
  for (const style of document.querySelectorAll(selector)) style.disabled = !enabled;
}, [REPAIR_STYLE, enabled]);

const blank = () => ({version: VERSION, status: 'not_applicable', changed: 0, sampled: 0, measured: 0, worse: []});

// Elements to compare: every one with its own text or, with `hold`, those of a fixed or sticky
// container that are in the window now.
const prepare = (page, hold) => page.evaluate(hold => {
  const hide = new CSSStyleSheet();
  hide.replaceSync('*,*::before,*::after{-webkit-text-fill-color:transparent!important;text-decoration-color:transparent!important}');
  hide.disabled = true;
  // Switching a sheet would start the page's own color transitions, and the probe would read a
  // color halfway (sat.services: a menu phone number measured at 23 % opacity).
  const still = new CSSStyleSheet();
  still.replaceSync('*,*::before,*::after{transition:none!important}');
  const ink = new CSSStyleSheet();
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, still, hide, ink];
  const pinned = element => {
    for (let node = element; node; node = node.parentElement) if (['fixed', 'sticky'].includes(getComputedStyle(node).position)) return true;
    return false;
  };
  const inWindow = element => {
    const box = element.getBoundingClientRect();
    return box.width && box.height && box.bottom > 0 && box.right > 0 && box.top < innerHeight && box.left < innerWidth;
  };
  const elements = [...document.body.querySelectorAll('*')].filter(element =>
    !['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'OPTION'].includes(element.tagName) &&
    [...element.childNodes].some(node => node.nodeType === 3 && node.data.trim()) &&
    (!hold || (inWindow(element) && pinned(element))));
  window.__harnessLegibility = {still, hide, ink, elements};
}, hold);

const clean = page => page.evaluate(() => {
  const state = window.__harnessLegibility;
  if (state) document.adoptedStyleSheets = [...document.adoptedStyleSheets].filter(sheet => ![state.still, state.hide, state.ink].includes(sheet));
  delete window.__harnessLegibility;
});

// Every text whose colors depend on the repair sheet, measured without it and with it.
async function compare(page, result, timeoutMs, hold) {
  const deadline = Date.now() + timeoutMs;
  const after = await inventory(page);
  await repair(page, false);
  const before = await inventory(page), groups = new Map(), chosen = [];
  after.forEach((item, index) => {
    const key = JSON.stringify([before[index], item]);
    if (JSON.stringify(before[index]) === JSON.stringify(item)) return;
    result.changed += 1;
    groups.set(key, (groups.get(key) || 0) + 1);
    if (groups.get(key) <= PER_GROUP && chosen.length < MAX_ELEMENTS) chosen.push(index);
  });
  result.status = 'completed'; result.sampled = chosen.length;
  // Each state is measured in one pass: the sheet is switched only twice.
  const original = new Map();
  for (const index of chosen) {
    if (Date.now() > deadline - timeoutMs / 2) { result.status = 'partial'; break; }
    original.set(index, await measure(page, index, null, hold));
  }
  await repair(page, true);
  for (const [index, first] of original) {
    if (Date.now() > deadline) { result.status = 'partial'; break; }
    const second = first && await measure(page, index, null, hold);
    // Seen in neither state: another element covers it. Near-invisible text counts once repaired.
    if (!second || !(first.painted || second.painted)) continue;
    result.measured += 1;
    if (second.contrast < second.required && first.contrast - second.contrast >= MIN_LOSS) {
      const clear = await uncovered(page, index, [first, second], hold);
      if (clear) [first.contrast, second.contrast] = clear;
      if (second.contrast >= second.required || first.contrast - second.contrast < MIN_LOSS) continue;
      result.worse.push({...await page.evaluate(index => {
        const element = window.__harnessLegibility.elements[index];
        return {html: document.implementation.createHTMLDocument('').importNode(element, false).outerHTML.slice(0, 300), text: element.textContent.trim().slice(0, 80)};
      }, index), required: second.required,
      ...(second.faded ? {faded: true} : {}), background: `rgb(${second.colors.behind.join(', ')})`,
      before: {color: first.color, contrast: first.contrast}, after: {color: second.color, contrast: second.contrast},
      ...(hold ? {scrolled: true, states: await states(page, index)} : {})});
    }
  }
}

async function probe(page, {timeoutMs = 20000} = {}) {
  const result = blank();
  if (!await page.locator(REPAIR_STYLE).count()) return result;
  const scroll = require('./audit_scroll_state');
  if (timeoutMs < 1000) return {...result, status: 'skipped', error: 'No instrument time remaining'};
  await scroll.capture(page);
  try {
    await prepare(page, false);
    await compare(page, result, timeoutMs, false);
  } catch (error) {
    result.status = 'failed'; result.error = error.message.slice(0, 300);
  } finally {
    await repair(page, true);
    await clean(page);
    await scroll.restore(page);
  }
  return result;
}

// Opening tags of the ancestors that the page changed when it scrolled, so that a repair can tell
// the two states apart (header.top against header.sticky).
const states = (page, index) => page.evaluate(index => {
  const found = [];
  for (let node = window.__harnessLegibility.elements[index]; node; node = node.parentElement) {
    const now = node.cloneNode(false).outerHTML.slice(0, 300), top = window.__harnessTopTags?.get(node);
    if (top && top !== now) found.push({top, scrolled: now});
  }
  return found.slice(0, 3);
}, index);

// A header may change its background once the page scrolls: docker.com's menu was repaired to white
// for a transparent header over a dark hero and became white on white further down, where no
// checker looks. This runs while the page's scripts are alive, before the document is frozen. The
// page goes down and then a little up, because some headers hide on the way down.
async function probeScrolled(page, {timeoutMs = 8000, settleMs = 700} = {}) {
  const result = blank();
  if (!await page.locator(REPAIR_STYLE).count()) return result;
  const go = async y => { await page.evaluate(y => scrollTo({top: y, behavior: 'instant'}), y); await page.waitForTimeout(settleMs); };
  try {
    await go(0);
    const room = await page.evaluate(() => {
      window.__harnessTopTags = new WeakMap([...document.querySelectorAll('*')].map(node => [node, node.cloneNode(false).outerHTML.slice(0, 300)]));
      return document.documentElement.scrollHeight - innerHeight;
    });
    if (room < 200) return result;
    const down = Math.min(room, Math.round(1.5 * await page.evaluate(() => innerHeight)) + 300);
    await go(down);
    await go(Math.max(150, down - 300));
    await prepare(page, true);
    await compare(page, result, timeoutMs, true);
  } catch (error) {
    result.status = 'failed'; result.error = error.message.slice(0, 300);
  } finally {
    await repair(page, true).catch(() => {});
    await clean(page).catch(() => {});
    await page.evaluate(() => { delete window.__harnessTopTags; scrollTo({top: 0, behavior: 'instant'}); }).catch(() => {});
  }
  return result;
}

// One list for the safeguard: a text already reported at rest is not repeated.
function merge(rest, scrolled) {
  const known = new Set(rest.worse.map(item => item.html + item.text));
  const {worse, ...summary} = scrolled;
  return {...rest, worse: [...rest.worse, ...worse.filter(item => !known.has(item.html + item.text))], scrolled: {...summary, worse: worse.length}};
}

module.exports = {VERSION, probe, probeScrolled, merge, contrast};
