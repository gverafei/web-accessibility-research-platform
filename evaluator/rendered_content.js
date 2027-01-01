'use strict';
// What the page paints, apart from what its document contains.
// A candidate of sat.services kept every text, link and image in the document while its sections
// were shown at half their size, its icons were transparent and a whole section was missing; every
// safeguard passed. Each text, image and icon is recorded once, in its best visible occurrence, with
// the scale its transforms give it (not its font size: a redesign may choose another one).
// minhngoc.net.vn #285 and #356: links made inline-block shrank the block inside them, so the status
// icon that its background draws at the right edge landed on the text. Every text is also recorded
// with the share of it that a picture the size of an icon covers (an image, an SVG or a background
// image that does not repeat); a defect is a covering that no replay of the original has.
// v3 (review of 21 Dec 2026): a background is an icon by the size it paints, not by the box left after
// clipping; pictures and texts are clipped by ancestors that hide overflow; invisible pictures and hidden
// backgrounds are skipped (and never fetched); background-position keywords, edge offsets and calc() are
// read; truncated lists and undecoded images are reported so the comparison can leave them out.
const VERSION = 'rendered-content-v3';

async function observe() {
  // Offset of a background inside its room, from a computed background-position-x or -y:
  // "0px", "50%", "right 10px", "calc(100% - 10px)" or a keyword. null when it cannot be read.
  const place = (value, room, size) => {
    const edge = {left: 0, top: 0, center: 50, right: 100, bottom: 100};
    const text = String(value || '0%').split(',')[0].trim();
    let percent = 0, pixels = 0;
    const parts = text.split(/\s+/);
    if (parts.length === 2 && parts[0] in edge) {
      const offset = parseFloat(parts[1]);
      if (!Number.isFinite(offset) || !/(px|%)$/.test(parts[1])) return null;
      const sign = edge[parts[0]] === 100 ? -1 : 1;
      percent = edge[parts[0]];
      if (parts[1].endsWith('%')) percent += sign * offset; else pixels = sign * offset;
    } else if (parts.length === 1 && text in edge) percent = edge[text];
    else {
      const body = /^calc\((.*)\)$/.exec(text)?.[1] ?? text;
      const terms = body.replace(/\s*([+-])\s*/g, ' $1').trim().split(/\s+/);
      for (const term of terms) {
        const number = parseFloat(term);
        if (!Number.isFinite(number)) return null;
        if (term.endsWith('%')) percent += number; else if (term.endsWith('px') || number === 0) pixels += number; else return null;
      }
    }
    return (room - size) * percent / 100 + pixels;
  };
  const LIMIT = 4000, MIN_IMAGE = 24, MIN_ICON = 8, ICON = 128, MIN_COVER = 0.05, ROW = 200, PAIRS = 1000;
  const states = new Map();
  const factor = value => { const n = parseFloat(value); return Number.isFinite(n) ? n : 1; };
  const state = element => {
    if (!element) return {scale: 1, opacity: 1, shown: true};
    if (states.has(element)) return states.get(element);
    const parent = state(element.parentElement), css = getComputedStyle(element);
    let scale = 1;
    if (css.transform !== 'none') {
      const matrix = new DOMMatrix(css.transform);
      // Area factor: a rotation keeps the size. The size of a 3D effect is not judged.
      scale = matrix.is2D ? Math.sqrt(Math.abs(matrix.a * matrix.d - matrix.b * matrix.c)) : 1;
    }
    if (css.scale && css.scale !== 'none') scale *= Math.min(...css.scale.split(' ').map(factor));
    const value = {scale: parent.scale * scale, opacity: parent.opacity * factor(css.opacity), shown: parent.shown && css.display !== 'none'};
    states.set(element, value);
    return value;
  };
  const found = new Map();
  const add = (kind, key, size, element, area) => {
    if (!key) return;
    const id = kind + '|' + key, {scale, opacity, shown} = state(element);
    const visible = shown && area > 0 && getComputedStyle(element).visibility === 'visible' && opacity > 0 && scale > 0;
    const item = {kind, key, size, visible, scale: visible ? Math.round(scale * 100) / 100 : 0, opacity: visible ? Math.round(opacity * 100) / 100 : 0};
    const known = found.get(id);
    if (!known) { if (found.size < LIMIT) found.set(id, item); return; }
    known.visible = known.visible || item.visible;
    known.scale = Math.max(known.scale, item.scale);
    known.opacity = Math.max(known.opacity, item.opacity);
  };
  const extent = element => { const box = element.getBoundingClientRect(); return box.width * box.height; };
  // Pictures the size of an icon, with the box where each one is painted.
  const pictures = [], backgrounds = [], unmeasured = new Set();
  let capped = false;
  const small = box => box.width > 0 && box.height > 0 && box.width <= ICON && box.height <= ICON;
  // The part of the viewport where an element can paint: ancestors that hide overflow clip it.
  const clips = new Map();
  const clipOf = element => {
    if (!element || element === document.documentElement) return {left: -Infinity, top: -Infinity, right: Infinity, bottom: Infinity};
    if (clips.has(element)) return clips.get(element);
    const outer = clipOf(element.parentElement), css = getComputedStyle(element);
    let clip = outer;
    if (css.overflowX !== 'visible' || css.overflowY !== 'visible') {
      const box = element.getBoundingClientRect();
      clip = {left: css.overflowX !== 'visible' ? Math.max(outer.left, box.left) : outer.left,
              right: css.overflowX !== 'visible' ? Math.min(outer.right, box.right) : outer.right,
              top: css.overflowY !== 'visible' ? Math.max(outer.top, box.top) : outer.top,
              bottom: css.overflowY !== 'visible' ? Math.min(outer.bottom, box.bottom) : outer.bottom};
    }
    clips.set(element, clip);
    return clip;
  };
  const within = (box, clip) => {
    const left = Math.max(box.left, clip.left), top = Math.max(box.top, clip.top);
    const right = Math.min(box.right, clip.right), bottom = Math.min(box.bottom, clip.bottom);
    return {left, top, right, bottom, width: right - left, height: bottom - top};
  };
  // size: the box the picture paints before any clipping; only icon-sized pictures are kept.
  const picture = (key, box, element, size = box) => {
    if (!key || !small(size)) return;
    if (pictures.length >= LIMIT) { capped = true; return; }
    const painted = within(box, clipOf(element.parentElement));
    if (painted.width > 0 && painted.height > 0) pictures.push({key, box: painted});
  };
  const paints = element => state(element).shown && state(element).opacity > 0 && getComputedStyle(element).visibility === 'visible';
  if (document.body) {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), range = document.createRange();
    for (let node; (node = walker.nextNode());) {
      const parent = node.parentElement, text = node.textContent.replace(/\s+/g, ' ').trim();
      // Counters and clocks change between two replays of the same page.
      if (!/\p{L}{2}/u.test(text) || !parent || parent.closest('script,style,noscript,template')) continue;
      range.selectNodeContents(node);
      const box = range.getBoundingClientRect();
      // Text for screen readers only is clipped to one pixel; it was never painted.
      const own = parent.getBoundingClientRect(), hiddenText = own.width <= 1 && own.height <= 1;
      add('text', text.slice(0, 80), Math.min(text.length, 2000), parent, hiddenText ? 0 : box.width * box.height);
    }
    for (const element of document.body.querySelectorAll('*')) {
      if (element.localName === 'img') {
        const box = element.getBoundingClientRect(), large = box.width >= MIN_IMAGE && box.height >= MIN_IMAGE;
        const address = element.currentSrc || element.src || '';
        if (paints(element)) picture('image:' + address.split('#')[0].slice(-120), box, element);
        if (large || !box.width) add('image', address.startsWith('data:') ? address.slice(0, 40) + address.length + address.slice(-40) : address.split('#')[0].slice(-200), 1, element, extent(element));
      } else if (element.localName === 'svg' && !element.parentElement?.closest('svg')) {
        const use = element.querySelector('use');
        const shape = element.querySelector('path')?.getAttribute('d') || use?.getAttribute('href') || use?.getAttribute('xlink:href') || '';
        if (extent(element) >= MIN_ICON ** 2 || !extent(element)) add('icon', shape && shape.slice(0, 60) + shape.length, 1, element, extent(element));
        if (shape && paints(element)) picture('icon:' + shape.slice(0, 60) + shape.length, element.getBoundingClientRect(), element);
      }
      const css = getComputedStyle(element), layer = /^url\(["']?([^"')]+)/.exec(css.backgroundImage);
      // Hidden elements are left out before their images are requested: the capture never fetched them.
      if (layer && css.backgroundRepeat.split(',')[0].trim() === 'no-repeat' && paints(element)) {
        if (backgrounds.length < LIMIT) backgrounds.push({element, address: layer[1], css}); else capped = true;
      }
      for (const side of ['::before', '::after']) {
        // Icon fonts draw a character of the private use area.
        const content = getComputedStyle(element, side).content;
        if (/[\u{e000}-\u{f8ff}\u{f0000}-\u{10fffd}]/u.test(content)) add('icon', side + content.codePointAt(1).toString(16), 1, element, extent(element));
      }
      if (element.childElementCount === 0 && /^[\s\u{e000}-\u{f8ff}]+$/u.test(element.textContent) && element.textContent.trim())
        add('icon', 'glyph' + element.textContent.trim().codePointAt(0).toString(16), 1, element, extent(element));
    }
  }
  // The painted box of a background image: its own size (or the declared one) at its position in the padding box.
  const sizes = new Map(), addresses = [...new Set(backgrounds.map(b => b.address))];
  if (addresses.length > 300) capped = true;
  await Promise.all(addresses.slice(0, 300).map(address => {
    const image = new Image(); image.src = address;
    return Promise.race([image.decode().then(() => sizes.set(address, [image.naturalWidth, image.naturalHeight]), () => {}),
                         new Promise(done => setTimeout(done, 1500))]);
  }));
  for (const {element, address, css} of backgrounds) {
    const natural = sizes.get(address), name = 'background:' + address.split('#')[0].slice(-120);
    // An image that did not decode in time is unknown here, and the comparison leaves it out.
    if (!natural) { unmeasured.add(name); continue; }
    const outer = element.getBoundingClientRect(), px = name => parseFloat(css[name]) || 0;
    const area = {x: outer.left + px('borderLeftWidth'), y: outer.top + px('borderTopWidth'),
                  width: outer.width - px('borderLeftWidth') - px('borderRightWidth'), height: outer.height - px('borderTopWidth') - px('borderBottomWidth')};
    const declared = css.backgroundSize.split(',')[0].trim().split(/\s+/);
    if (!/^(auto|[\d.]+px)$/.test(declared[0]) || (declared[1] && !/^(auto|[\d.]+px)$/.test(declared[1]))) continue;
    let [width, height] = natural;
    if (declared[0] !== 'auto') { const w = parseFloat(declared[0]); height = declared[1] && declared[1] !== 'auto' ? parseFloat(declared[1]) : height * w / width; width = w; }
    else if (declared[1] && declared[1] !== 'auto') { const h = parseFloat(declared[1]); width = width * h / height; height = h; }
    const left = place(css.backgroundPositionX, area.width, width), top = place(css.backgroundPositionY, area.height, height);
    if (left === null || top === null) { unmeasured.add(name); continue; }
    const painted = {left: area.x + left, top: area.y + top, right: area.x + left + width, bottom: area.y + top + height, width, height};
    // What falls outside the element is not painted.
    const box = within(painted, {left: area.x, top: area.y, right: area.x + area.width, bottom: area.y + area.height});
    picture(name, box, element, painted);
  }
  const rows = new Map();
  for (const item of pictures) for (let row = Math.floor(item.box.top / ROW); row <= Math.floor(item.box.bottom / ROW); row++) {
    if (!rows.has(row)) rows.set(row, []); rows.get(row).push(item);
  }
  const covered = new Map();
  if (document.body && pictures.length) {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), range = document.createRange();
    for (let node; (node = walker.nextNode());) {
      const parent = node.parentElement, text = node.textContent.replace(/\s+/g, ' ').trim();
      if (!/\p{L}{2}/u.test(text) || !parent || parent.closest('script,style,noscript,template,svg')) continue;
      const key = text.slice(0, 80);
      if (!found.get('text|' + key)?.visible) continue;
      range.selectNodeContents(node);
      const clip = clipOf(parent);
      const lines = [...range.getClientRects()].map(line => within(line, clip)).filter(line => line.width > 0 && line.height > 0);
      const total = lines.reduce((sum, line) => sum + line.width * line.height, 0);
      if (!total) continue;
      const shares = new Map();
      for (const line of lines) for (let row = Math.floor(line.top / ROW); row <= Math.floor(line.bottom / ROW); row++)
        for (const item of rows.get(row) || []) {
          const width = Math.min(line.right, item.box.right) - Math.max(line.left, item.box.left);
          const height = Math.min(line.bottom, item.box.bottom) - Math.max(line.top, item.box.top);
          // A picture reached from two rows is counted once per line.
          if (width > 0 && height > 0 && Math.floor(Math.max(line.top, item.box.top) / ROW) === row)
            shares.set(item.key, (shares.get(item.key) || 0) + width * height / total);
        }
      for (const [picture, share] of shares) {
        if (share < MIN_COVER) continue;
        const id = key + '\u0000' + picture, known = covered.get(id);
        if (known) known.share = Math.max(known.share, share);
        else if (covered.size < PAIRS) covered.set(id, {text: key, picture, share});
        else capped = true;
      }
    }
  }
  return {items: [...found.values()], truncated: found.size >= LIMIT,
          covered: [...covered.values()].map(item => ({...item, share: Math.round(Math.min(item.share, 1) * 100) / 100})),
          covered_truncated: capped, unmeasured: [...unmeasured]};
}

// The evidence only supports a safeguard: a page that cannot be inspected is recorded as such.
async function record(page) {
  try { return {version: VERSION, status: 'completed', ...await page.evaluate(observe)}; }
  catch (error) { return {version: VERSION, status: 'failed', error: String(error.message).slice(0, 300), items: []}; }
}
module.exports = {VERSION, record};
