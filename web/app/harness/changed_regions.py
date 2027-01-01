"""Regions where a candidate paints differently from the original replay.

The interface verification judges whole 1920 x 1080 views. Damage the size of an icon is lost at that scale: it admitted
minhngoc.net.vn #356, whose status icons covered five lottery names, and a menu whose text faded to red
on red. This finds where the candidate differs, so the verifier can look there enlarged.

Both pages are stitched from their recorded segments. Each candidate tile is aligned with the original by
the vertical offset that best matches a band around it (layouts shift), and it is changed when its edges
(text, icons, borders) differ from the original's beyond a few pixels, in either direction: a covering adds
edges, a faded text loses them. Bands that every segment repeats at the same height are fixed elements (a
sticky header over scrolled content) and are left out. Only Pillow is used; no model is called.
"""
import io

from PIL import Image, ImageChops, ImageFilter, ImageStat

VERSION = 'changed-regions-v3'
COARSE, FINE = 4, 2          # downscale factors for alignment and for the edge comparison
TILE = 96                    # full pixels
SEARCH = 480                 # vertical alignment range, full pixels
THRESHOLD = 0.25             # share of edge pixels without a counterpart nearby
# A solid icon over dense text adds no edges (its outline lies among the letters'): the share of a
# quarter tile whose intensity changed by more than DARKER also counts, scaled so PIXELS equals THRESHOLD.
DARKER, PIXELS = 64, 0.06
MIN_EDGES = 30               # a tile with fewer edge pixels (a gradient, a blank) is not judged
MARGIN = 64                  # context around a region in its crop
MAX_REGIONS = 12
MAX_SIDE = 640               # longest side of a crop before enlarging; larger regions are cut to it


def _stitch(views):
    """The page as the views show it. A view is image bytes, stacked below the previous one, or
    (bytes, y) placed at its recorded scroll position: the last view of a page is usually clamped to
    the bottom and repeats part of the previous one, and stacking it would show that part twice with a
    seam that looks like overlapping text. Only the rows below what earlier views painted are used.
    Returns the image and, per view, (canvas top, frame, first row of the frame shown)."""
    placed, bottom = [], 0
    for view in views:
        data, y = view if isinstance(view, tuple) else (view, None)
        frame = Image.open(io.BytesIO(data)).convert('RGB')
        top = bottom if y is None else int(y)
        skip = max(0, min(frame.height, bottom - top))
        placed.append((top, frame, skip))
        bottom = max(bottom, top + frame.height)
    out = Image.new('RGB', (max(f.width for _, f, _ in placed), bottom), 'white')
    for top, frame, skip in placed:
        out.paste(frame.crop((0, skip, frame.width, frame.height)), (0, top + skip))
    return out, placed


def _edges(gray):
    found = gray.filter(ImageFilter.FIND_EDGES).point(lambda v: 255 if v > 40 else 0)
    return found, found.filter(ImageFilter.MaxFilter(5))


def _count(image):
    return ImageStat.Stat(image).sum[0] / 255


def _mismatch(a, a_wide, b, b_wide, minimum):
    """Largest share, in either direction, of edge pixels with no edge of the other side nearby."""
    worst = 0.0
    for own, other in ((a, b_wide), (b, a_wide)):
        total = _count(own)
        if total >= minimum:
            worst = max(worst, _count(ImageChops.subtract(own, other)) / total)
    return worst


def _painted(own, other):
    """Share of pixels whose intensity changed strongly."""
    changed = ImageChops.difference(own, other).point(lambda v: 255 if v > DARKER else 0)
    return _count(changed) / (own.width * own.height)


def _fixed_rows(placed):
    """Canvas rows of a bar that every view paints alike at its top or bottom (a sticky header or
    footer over scrolled content), at most a quarter of the view tall, where that view is shown."""
    if len(placed) < 3:
        return set()
    height = min(f.height for _, f, _ in placed)
    grays = [f.convert('L') for _, f, _ in placed]

    def alike(row):
        strips = [g.crop((0, row, g.width, row + 8)).resize((480, 2)) for g in grays]
        return all(ImageStat.Stat(ImageChops.difference(strips[0], s)).mean[0] < 3 for s in strips[1:]), \
            ImageStat.Stat(strips[0]).stddev[0] > 4

    rows = set()
    for edge in (range(0, height // 4, 8), range(height - 8, height - height // 4, -8)):
        run, busy = [], False
        for row in edge:
            same, content = alike(row)
            if not same:
                break
            run.append(row)
            busy = busy or content
        if run and busy:
            for top, frame, skip in placed:
                rows.update(top + r + k for r in run for k in range(8) if r + k >= skip and r + k < frame.height)
    return rows


def _beside_bars(rows):
    """Rows within a tile below a fixed bar: what it hides there depends on how far the page scrolled."""
    near = set(rows)
    for row in rows:
        if row + 1 not in rows:
            near.update(range(row + 1, row + 1 + TILE))
    return near


def _masked(edges, rows, scale):
    if not rows:
        return edges
    out = edges.copy()
    for y in {r // scale for r in rows}:
        if y < out.height:
            out.paste(0, (0, y, out.width, y + 1))
    return out


def find(reference_views, target_views, other_reference_views=None):
    """Changed regions of the target, most changed first: target box, matched reference box and score.
    Views are image bytes or (bytes, recorded scroll y). With a second replay of the reference, what
    changes between the two replays (carousels, animations, live data) is dynamic, and a target tile
    matched to a dynamic area of the reference, or beside one, is left out."""
    tiles, reference, target = _changed_tiles(reference_views, target_views)
    if other_reference_views:
        # The first replay plays the target: its dynamic tiles come in its own coordinates.
        dynamic, _, _ = _changed_tiles(other_reference_views, reference_views)
        tiles = [c for c in tiles if not any(abs(d['x'] - c['x']) <= TILE and abs(d['y'] - y) <= TILE
                                             for d in dynamic for y in [c['reference_y']] + c['neighbour_ys'])]
    return _regions(tiles), reference, target


def _changed_tiles(reference_views, target_views):
    reference, reference_placed = _stitch(reference_views)
    target, target_placed = _stitch(target_views)
    fixed_target, fixed_reference = _fixed_rows(target_placed), _fixed_rows(reference_placed)
    gray_r, gray_t = reference.convert('L'), target.convert('L')

    def scaled(gray, factor, fixed):
        small = gray.resize((gray.width // factor, gray.height // factor), Image.BILINEAR)
        edges, wide = _edges(small)
        return small, _masked(edges, fixed, factor), _masked(wide, fixed, factor)

    _, coarse_r, coarse_rw = scaled(gray_r, COARSE, fixed_reference)
    small_t, coarse_t, coarse_tw = scaled(gray_t, COARSE, fixed_target)
    plain_r, fine_r, fine_rw = scaled(gray_r, FINE, fixed_reference)
    plain_t, fine_t, fine_tw = scaled(gray_t, FINE, fixed_target)
    t, search, step = TILE // COARSE, SEARCH // COARSE, COARSE // FINE
    k = TILE // FINE
    beside = _beside_bars(fixed_target)
    tiles, above = [], {}
    for ty in range(0, coarse_t.height - t + 1, t):
        offset = 0  # the offset of the previous tile of the row is tried first
        for tx in range(0, min(coarse_t.width, coarse_r.width) - t + 1, t):
            box = (tx * step, ty * step, tx * step + k, ty * step + k)
            if (ty * COARSE + TILE // 2) in beside:
                continue
            if _count(fine_t.crop(box)) < MIN_EDGES and _count(fine_r.crop(box)) < MIN_EDGES:
                continue

            def score(y):
                """Smallest, over a few pixels of jitter, of the worst quarter of the tile: an icon on a
                name changes a quarter of a tile full of text more than the whole tile."""
                fy, h = y * step, k // 2
                best = 9.0
                for dx in (-2, 0, 2):
                    for dy in range(-4, 5, 2):
                        worst = 0.0
                        for qx in (0, h):
                            for qy in (0, h):
                                own = (box[0] + qx, box[1] + qy, box[0] + qx + h, box[1] + qy + h)
                                other = (own[0] + dx, fy + qy + dy, own[2] + dx, fy + qy + dy + h)
                                worst = max(worst, _mismatch(fine_t.crop(own), fine_tw.crop(own), fine_r.crop(other),
                                                             fine_rw.crop(other), MIN_EDGES / 2),
                                            _painted(plain_t.crop(own), plain_r.crop(other)) * THRESHOLD / PIXELS)
                        best = min(best, worst)
                return best

            def fits(o):
                return 0 <= ty + o and ty + o + t <= coarse_r.height

            known = [o for o in (offset, above.get(tx)) if o is not None]
            matched = next((o for o in known if fits(o) and score(ty + o) <= THRESHOLD), None)
            if matched is not None:
                above[tx] = offset = matched
                continue
            # Align by a band five tiles tall around the tile (one tile of repeated rows is ambiguous),
            # cut where it would leave either page.
            c0, c1 = max(0, ty - 2 * t), min(coarse_t.height, ty + 3 * t)

            def band(dy, scale):
                top, bottom = max(c0, -dy), min(c1, coarse_r.height - dy)
                if top > ty or bottom < ty + t:
                    return None
                return (tx * scale, top * scale, (tx + t) * scale, bottom * scale), \
                       (tx * scale, (top + dy) * scale, (tx + t) * scale, (bottom + dy) * scale)

            ranked = []
            for dy in range(-search, search + 1):
                boxes = band(dy, 1)
                if boxes:
                    own, other = boxes
                    ranked.append((_mismatch(coarse_t.crop(own), coarse_tw.crop(own), coarse_r.crop(other),
                                             coarse_rw.crop(other), 8), dy))
            if not ranked:
                continue
            # Rows that repeat every few pixels match at several offsets when coarse: the best few, and
            # the offsets of the neighbours, are compared by the band at the fine scale.
            # Ties are common (a list of rows matches at every row), so every offset close to the best,
            # nearest first, goes to the fine comparison; sorting by offset alone favoured the farthest.
            lowest = min(value for value, _ in ranked)
            close = sorted((dy for value, dy in ranked if value <= lowest + 0.1), key=abs)[:24]
            choices = set(close) | {o for o in known if fits(o)}

            def band_score(dy):
                boxes = band(dy, step)
                if not boxes:
                    return 9.0
                own, other = boxes
                return _mismatch(fine_t.crop(own), fine_tw.crop(own), fine_r.crop(other), fine_rw.crop(other),
                                 MIN_EDGES) + abs(dy) * 1e-4
            scores = {dy: band_score(dy) for dy in choices}
            offset = min(scores, key=scores.get)
            # A changed tile disturbs its own band; the neighbours' offset wins when it is nearly as good.
            steady = [o for o in known if o in scores and scores[o] <= scores[offset] + 0.1]
            if steady:
                offset = steady[0]
            above[tx] = offset
            at = ty + offset
            value = score(at)
            if value > THRESHOLD:
                # Where the neighbours place it too: a tile that changed entirely (a new carousel slide)
                # may match some other part of the reference.
                tiles.append({'x': tx * COARSE, 'y': ty * COARSE, 'reference_y': at * COARSE, 'score': round(value, 3),
                              'neighbour_ys': sorted({(ty + o) * COARSE for o in known})})
    return tiles, reference, target


def _regions(tiles):
    """Adjacent changed tiles with a similar offset form one region."""
    left = sorted(tiles, key=lambda c: (c['y'], c['x']))
    regions = []
    while left:
        group, queue = [], [left.pop(0)]
        while queue:
            tile = queue.pop()
            group.append(tile)
            near = [o for o in left if abs(o['x'] - tile['x']) <= TILE and abs(o['y'] - tile['y']) <= TILE
                    and abs((o['reference_y'] - o['y']) - (tile['reference_y'] - tile['y'])) <= TILE]
            for o in near:
                left.remove(o)
            queue += near
        x0, y0 = min(c['x'] for c in group), min(c['y'] for c in group)
        x1, y1 = max(c['x'] for c in group) + TILE, max(c['y'] for c in group) + TILE
        shift = sorted(c['reference_y'] - c['y'] for c in group)[len(group) // 2]
        regions.append({'box': [x0, y0, min(x1, x0 + MAX_SIDE), min(y1, y0 + MAX_SIDE)], 'reference_shift': shift,
                        'tiles': len(group), 'score': max(c['score'] for c in group)})
    regions.sort(key=lambda r: (-r['score'] * r['tiles'] ** .5, r['box'][1]))
    return regions[:MAX_REGIONS]


def crops(region, reference, target, scale=2):
    """JPEG bytes of the reference and target crops of a region, with context, enlarged."""
    x0, y0, x1, y1 = region['box']
    out = []
    for image, shift in ((reference, region['reference_shift']), (target, 0)):
        box = (max(0, x0 - MARGIN), max(0, y0 + shift - MARGIN),
               min(image.width, x1 + MARGIN), min(image.height, y1 + shift + MARGIN))
        crop = image.crop(box)
        crop = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS)
        buffer = io.BytesIO()
        crop.save(buffer, 'JPEG', quality=88)
        out.append(buffer.getvalue())
    return out
