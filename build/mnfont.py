"""Add Mongolian Cyrillic Ө ө Ү ү to a font (TTF / OTF-CFF / WOFF).

Ө/ө: copy of О/о (Cyrillic, else Latin O/o) plus a horizontal bar.
Ү:   copy of Latin Y.
ү:   copy of 'y' when the font's lowercase is caps-like, otherwise 'v' plus a
     straight descender stem.
"""
import io
import zipfile

from fontTools.ttLib import TTFont
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.reverseContourPen import ReverseContourPen
import math

TARGETS = {
    0x04E8: "uni04E8",  # Ө
    0x04E9: "uni04E9",  # ө
    0x04AE: "uni04AE",  # Ү
    0x04AF: "uni04AF",  # ү
}


class FlattenPen(BasePen):
    """Collects contours as polygons (curves sampled)."""

    def __init__(self, glyphSet=None, steps=16):
        super().__init__(glyphSet)
        self.contours, self.cur, self.steps = [], None, steps

    def _moveTo(self, p):
        self.cur = [p]
        self.contours.append(self.cur)

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]
        for i in range(1, self.steps + 1):
            t = i / self.steps
            u = 1 - t
            self.cur.append((
                u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
            ))

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur[-1]
        for i in range(1, self.steps + 1):
            t = i / self.steps
            u = 1 - t
            self.cur.append((
                u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1],
            ))

    def _closePath(self):
        pass

    _endPath = _closePath


def _polys(gs, name):
    p = FlattenPen(gs)
    gs[name].draw(p)
    return [c for c in p.contours if len(c) > 2]


def _area(poly):
    a = 0.0
    for i in range(len(poly)):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % len(poly)]
        a += x0 * y1 - x1 * y0
    return a / 2


def _hits(polys, axis, v):
    """Coordinates where the line (x=v if axis=='x' else y=v) crosses edges."""
    out = []
    for poly in polys:
        for i in range(len(poly)):
            a, b = poly[i], poly[(i + 1) % len(poly)]
            if axis == "y":
                (x0, y0), (x1, y1) = a, b
            else:
                (y0, x0), (y1, x1) = a, b
            if (y0 <= v < y1) or (y1 <= v < y0):
                out.append(x0 + (v - y0) * (x1 - x0) / (y1 - y0))
    return sorted(out)


def _bbox(polys):
    xs = [p[0] for c in polys for p in c]
    ys = [p[1] for c in polys for p in c]
    return min(xs), min(ys), max(xs), max(ys)


def _outer_sign(polys):
    big = max(polys, key=lambda c: abs(_area(c)))
    return 1 if _area(big) > 0 else -1


def _rect(pen, x0, y0, x1, y1, sign):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]  # counter-clockwise
    if sign < 0:
        pts.reverse()
    pts = [(round(x), round(y)) for x, y in pts]
    pen.moveTo(pts[0])
    for p in pts[1:]:
        pen.lineTo(p)
    pen.closePath()


def _find(cmap, *chars):
    for ch in chars:
        if ord(ch) in cmap:
            return cmap[ord(ch)]
    return None


def _stem_width(gs, cmap):
    for ch in "lIi|":
        n = _find(cmap, ch)
        if not n:
            continue
        polys = _polys(gs, n)
        if not polys:
            continue
        x0, y0, x1, y1 = _bbox(polys)
        h = _hits(polys, "y", (y0 + y1) / 2)
        if len(h) >= 2:
            return h[1] - h[0]
    return None


def analyze(font):
    """Default parameters + info about what the font has."""
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    info = {"has": {hex(c): c in cmap for c in TARGETS}}
    os2 = font["OS/2"] if "OS/2" in font else None
    cap = getattr(os2, "sCapHeight", 0) or 0
    xh = getattr(os2, "sxHeight", 0) or 0
    yn, Yn = _find(cmap, "y"), _find(cmap, "Y")
    capslike = False
    if yn and Yn:
        if gs[yn].width == gs[Yn].width:
            a, b = RecordingPen(), RecordingPen()
            gs[yn].draw(a)
            gs[Yn].draw(b)
            capslike = a.value == b.value
        if not capslike and cap and xh:
            capslike = xh >= 0.9 * cap
    if not capslike:  # no usable OS/2 metrics: compare drawn heights of x and X
        try:
            xn, Xn = _find(cmap, "x"), _find(cmap, "X")
            if xn and Xn:
                bx, bX = BoundsPen(gs), BoundsPen(gs)
                gs[xn].draw(bx)
                gs[Xn].draw(bX)
                if bx.bounds and bX.bounds and bX.bounds[3] > bX.bounds[1]:
                    capslike = (bx.bounds[3] - bx.bounds[1]) >= 0.9 * (bX.bounds[3] - bX.bounds[1])
        except Exception:
            pass
    info["capslike"] = capslike
    return info


class CubicContours(BasePen):
    """Records contours as segment lists, quadratics converted to cubics."""

    def __init__(self, glyphSet=None):
        super().__init__(glyphSet)
        self.contours = []

    def _moveTo(self, p):
        self.start = p
        self.cur = p
        self.segs = []
        self.contours.append({"start": p, "segs": self.segs})

    def _lineTo(self, p):
        self.segs.append(("l", self.cur, p))
        self.cur = p

    def _curveToOne(self, p1, p2, p3):
        self.segs.append(("c", self.cur, p1, p2, p3))
        self.cur = p3

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur
        c1 = (p0[0] + 2 / 3 * (p1[0] - p0[0]), p0[1] + 2 / 3 * (p1[1] - p0[1]))
        c2 = (p2[0] + 2 / 3 * (p1[0] - p2[0]), p2[1] + 2 / 3 * (p1[1] - p2[1]))
        self._curveToOne(c1, c2, p2)

    def _closePath(self):
        if self.cur != self.start:
            self.segs.append(("l", self.cur, self.start))
        self.cur = self.start

    _endPath = _closePath


def _seg_pt(s, t):
    if s[0] == "l":
        (x0, y0), (x1, y1) = s[1], s[2]
        return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    p0, p1, p2, p3 = s[1:]
    u = 1 - t
    return tuple(u**3 * p0[i] + 3 * u * u * t * p1[i] + 3 * u * t * t * p2[i] + t**3 * p3[i] for i in (0, 1))


def _seg_split(s, t):
    if s[0] == "l":
        m = _seg_pt(s, t)
        return ("l", s[1], m), ("l", m, s[2])
    p0, p1, p2, p3 = s[1:]
    lerp = lambda a, b: (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    a, b_, c = lerp(p0, p1), lerp(p1, p2), lerp(p2, p3)
    d, e = lerp(a, b_), lerp(b_, c)
    f = lerp(d, e)
    return ("c", p0, a, d, f), ("c", f, e, c, p3)


def _seg_roots(s, c):
    """Parameters t in (0,1) where the segment crosses y=c."""
    if s[0] == "l":
        y0, y1 = s[1][1], s[2][1]
        if (y0 - c) * (y1 - c) < 0:
            return [(c - y0) / (y1 - y0)]
        return []
    ys = [p[1] for p in s[1:]]
    if min(ys) >= c or max(ys) <= c:
        return []
    out, n = [], 48
    f = lambda t: _seg_pt(s, t)[1] - c
    prev_t, prev = 0.0, f(0.0)
    for i in range(1, n + 1):
        t = i / n
        v = f(t)
        if prev == 0 and 0 < prev_t < 1:
            out.append(prev_t)
        elif prev * v < 0:
            lo, hi = prev_t, t
            for _ in range(40):
                mid = (lo + hi) / 2
                if (f(lo) < 0) == (f(mid) < 0):
                    lo = mid
                else:
                    hi = mid
            out.append((lo + hi) / 2)
        prev_t, prev = t, v
    return out


def _split_at_line(segs, c):
    pieces = []
    for s in segs:
        ts = _seg_roots(s, c)
        rest, base = s, 0.0
        for t in ts:
            local = (t - base) / (1 - base)
            first, rest = _seg_split(rest, local)
            pieces.append(first)
            base = t
        pieces.append(rest)
    return pieces


def _clip_half(contour, c, keep_above):
    """Clip a closed contour to y>=c (keep_above) or y<=c. Straight edge on y=c."""
    pieces = _split_at_line(contour["segs"], c)
    inside = [((_seg_pt(p, 0.5)[1] >= c) if keep_above else (_seg_pt(p, 0.5)[1] <= c)) for p in pieces]
    if all(inside):
        return [pieces]
    if not any(inside):
        return []
    n = len(pieces)
    start = next(i for i in range(n) if inside[i] and not inside[i - 1])
    out, cur = [], None
    for k in range(n):
        i = (start + k) % n
        if inside[i]:
            p = pieces[i]
            if cur is None:
                cur = []
            elif cur and cur[-1][-1] != p[1]:
                cur.append(("l", cur[-1][-1], p[1]))
            cur.append(p)
    if cur and cur[-1][-1] != cur[0][1]:
        cur.append(("l", cur[-1][-1], cur[0][1]))
    return [cur] if cur else []


def _emit(pen, segs):
    r = lambda p: (round(p[0]), round(p[1]))
    pts = []
    pen.moveTo(r(segs[0][1]))
    last = r(segs[0][1])
    for s in segs:
        if s[0] == "l":
            q = r(s[2])
            if q != last:
                pen.lineTo(q)
                last = q
        else:
            pen.curveTo(r(s[2]), r(s[3]), r(s[4]))
            last = r(s[4])
    pen.closePath()


def _flat(segs, steps=16):
    pts = [segs[0][1]]
    for s in segs:
        if s[0] == "l":
            pts.append(s[2])
        else:
            pts.extend(_seg_pt(s, i / steps) for i in range(1, steps + 1))
    return pts


def _inside(poly, x, y):
    c = False
    for i in range(len(poly)):
        (x0, y0), (x1, y1) = poly[i - 1], poly[i]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            c = not c
    return c


def _bar_glyph(font, src, thick_pct, offset_pct, pen):
    """O + bar, drawn without overlapping contours: the counter is split in two."""
    gs = font.getGlyphSet()
    cc = CubicContours(gs)
    gs[src].draw(cc)
    contours = [c for c in cc.contours if c["segs"]]
    if not contours:
        return
    polys = [_flat(c["segs"]) for c in contours]
    areas = [_area(p) for p in polys]
    oi = max(range(len(polys)), key=lambda i: abs(areas[i]))
    outer = 1 if areas[oi] > 0 else -1
    x0, y0, x1, y1 = _bbox([polys[oi]])
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # counter = the most deeply nested opposite-direction contour (plain O:
    # the hole; outline/3D designs: the innermost hole; texture specks are
    # too small or not nested deeper than the real counter)
    big = [i for i in range(len(polys)) if abs(areas[i]) >= abs(areas[oi]) * 0.01]
    def depth(i):
        px, py = polys[i][0]
        return sum(1 for j in big if j != i and abs(areas[j]) > abs(areas[i]) and _inside(polys[j], px, py))
    # either direction: some outline/3D designs draw the counter dark
    cands = [i for i in big if i != oi and abs(areas[i]) >= abs(areas[oi]) * 0.03]
    # a real counter lies inside another contour; same-direction pieces that
    # sit side by side (letters built from separate chunks) are not counters
    cands = [i for i in cands if depth(i) >= 1]
    ci = max(cands, key=lambda i: (depth(i), abs(areas[i]))) if cands else None
    if ci is not None:
        cxa, cya, cxb, cyb = _bbox([polys[ci]])
        cx = (cxa + cxb) / 2
        ch = _hits([polys[ci]], "x", cx)
        if len(ch) < 2:
            ci = None
    if ci is not None:
        inner_lo, inner_hi = ch[0], ch[-1]
        allh = _hits([polys[i] for i in big], "x", cx)
        above = [y for y in allh if y > inner_hi + 0.5]
        top_stroke = (min(above) - inner_hi) if above else (y1 - inner_hi)
        gap = None
    else:
        # counter formed by the gap between separate pieces
        same = [polys[i] for i in big if (areas[i] > 0) == (outer > 0)]
        gx0, gy0, gx1, gy1 = _bbox(same)
        gcx, gcy = (gx0 + gx1) / 2, (gy0 + gy1) / 2

        def runs(axis, v):
            iv = []
            for p in same:
                h = _hits([p], axis, v)
                iv += [(h[i], h[i + 1]) for i in range(0, len(h) - 1, 2)]
            iv.sort()
            out = []
            for a_, b_ in iv:
                if out and a_ <= out[-1][1]:
                    out[-1] = (out[-1][0], max(out[-1][1], b_))
                else:
                    out.append((a_, b_))
            return out

        def gap_at(rr, v):
            for k in range(len(rr) - 1):
                if rr[k][1] <= v <= rr[k + 1][0]:
                    return rr[k][1], rr[k + 1][0], rr[k + 1][1] - rr[k + 1][0]
            return None

        vg = gap_at(runs("x", gcx), gcy)
        if not vg:
            for c in contours:
                _emit(pen, c["segs"])
            return
        inner_lo, inner_hi, top_stroke = vg
        gap = (gx1 - gx0)
    counter_h = inner_hi - inner_lo
    t = min(top_stroke, counter_h * 0.4) * thick_pct / 100.0
    t = max(4, min(t, counter_h * 0.8))
    mid = (inner_lo + inner_hi) / 2 + counter_h * offset_pct / 100.0
    lo, hi = mid - t / 2, mid + t / 2
    for i, c in enumerate(contours):
        if i != ci:
            _emit(pen, c["segs"])
    if ci is None:
        hg = gap_at(runs("y", mid), gcx)
        if hg:
            d = gap * 0.02
            _rect(pen, hg[0] - d, lo, hg[1] + d, hi, outer)
        return
    for part in _clip_half(contours[ci], hi, True) + _clip_half(contours[ci], lo, False):
        if len(part) >= 2:
            _emit(pen, part)


def _stem_glyph(font, src, depth_pct, pen, fork=False):
    # fork: False (ү descender), "v" (squeeze V), "x" (upper half of X)
    """'v' + straight stem merged into the outline.
    fork=False: stem goes below the baseline (Cyrillic ү).
    fork=True:  the V is squeezed into the upper part and the stem stands on
                the baseline (a straight Y / Ү)."""
    gs = font.getGlyphSet()
    cmap = font.getBestCmap()
    cc = CubicContours(gs)
    gs[src].draw(cc)
    contours = [c for c in cc.contours if c["segs"]]
    if not contours:
        return
    sl = _slant(font)
    if sl:  # work upright, re-slant on output
        dk = lambda p: (p[0] - sl * p[1], p[1])
        for ct in contours:
            ct["segs"] = [(sg[0],) + tuple(dk(p) for p in sg[1:]) for sg in ct["segs"]]
        pen = TransformPen(pen, (1, 0, sl, 1, 0, 0))
    polys = [_flat(c["segs"]) for c in contours]
    x0, y0, x1, y1 = _bbox(polys)
    sw = _stem_width(gs, cmap) or (x1 - x0) * 0.15
    if fork == "x":
        H = y1 - y0
        areas0 = [_area(p) for p in polys]
        oi0 = max(range(len(polys)), key=lambda i: abs(areas0[i]))
        band = []
        for k in range(0, 81):
            y = y0 + H * (0.25 + 0.5 * k / 80)
            h = _hits([polys[oi0]], "y", y)
            if len(h) == 2:
                band.append((h[1] - h[0], y))
        if band:
            ys = [y for _, y in band]
            c = (min(ys) + max(ys)) / 2
        else:
            c = y0 + H * 0.5
        c = c + H * (depth_pct - 100) / 100.0 * 0.3
        newc = []
        for ct in contours:
            for part in _clip_half(ct, c, True):
                if len(part) >= 2:
                    newc.append({"start": part[0][1], "segs": part})
        contours = newc
        desc = y0
        polys = [_flat(ct["segs"]) for ct in contours]
        x0, y0, x1, y1 = _bbox(polys)
    elif fork:
        H = y1 - y0
        yk = y1 - H * 0.12           # keep the top (serifs) untouched
        c = y0 + H * (depth_pct / 100.0) * 0.42
        k = (yk - c) / (yk - y0)
        fy = lambda y: y if y >= yk else c + (y - y0) * k
        mp = lambda p: (p[0], fy(p[1]))
        for ct in contours:
            ct["segs"] = [(sg[0],) + tuple(mp(p) for p in sg[1:]) for sg in ct["segs"]]
        desc = y0
        polys = [_flat(ct["segs"]) for ct in contours]
        x0, y0, x1, y1 = _bbox(polys)
    else:
        pn = _find(cmap, "p", "q")
        upm = font["head"].unitsPerEm
        desc = _bbox(_polys(gs, pn))[1] if pn else None
        if desc is None or desc > -0.08 * upm:   # font without real descenders
            desc = -0.2 * upm
        desc = y0 + (desc - y0) * depth_pct / 100.0
    # cut the outline where it is about one stem wide, then hang the stem
    # from that flat edge (no overlapping contours)
    areas = [_area(p) for p in polys]
    oi = max(range(len(polys)), key=lambda i: abs(areas[i]))
    H = y1 - y0
    cut = y0
    for k in range(0, 121):
        y = y0 + 0.5 + H * 0.6 * k / 120
        h = _hits([polys[oi]], "y", y)
        if len(h) == 2 and h[1] - h[0] >= sw * 0.95:
            cut = y
            break
        if len(h) > 2:
            break
        cut = y
    if cut > y0 + 1:
        parts = []
        for i, ct in enumerate(contours):
            for part in _clip_half(ct, cut, True):
                if len(part) >= 2:
                    parts.append((i == oi, part))
    else:
        cut = y0
        parts = [(i == oi, ct["segs"]) for i, ct in enumerate(contours)]
    done = False
    for is_outer, part in parts:
        if not is_outer or done:
            continue
        best = None
        for si, sg in enumerate(part):
            if sg[0] == "l" and abs(sg[1][1] - cut) < 1 and abs(sg[2][1] - cut) < 1:
                L = abs(sg[2][0] - sg[1][0])
                if best is None or L > best[1]:
                    best = (si, L)
        if best is None:
            continue
        si, width = best
        a_, b_ = part[si][1], part[si][2]
        w = min(width, max(sw * 0.95, width * 0.6)) if width >= sw * 0.95 else sw * 0.95
        m_ = (a_[0] + b_[0]) / 2
        d = 1 if b_[0] > a_[0] else -1
        p1, p2 = (m_ - d * w / 2, a_[1]), (m_ + d * w / 2, b_[1])
        part[si:si + 1] = [("l", a_, p1), ("l", p1, (p1[0], desc)), ("l", (p1[0], desc), (p2[0], desc)),
                           ("l", (p2[0], desc), p2), ("l", p2, b_)]
        done = True
    for _, part in parts:
        _emit(pen, part)
    if not done:  # last resort: separate stem rectangle
        cx_ = (x0 + x1) / 2
        _rect(pen, cx_ - sw / 2, desc, cx_ + sw / 2, cut + sw * 0.3, 1 if areas[oi] > 0 else -1)




def _slant(font):
    """Horizontal shift per unit of height (positive = leaning right)."""
    cache = getattr(font, "_mn_slant", None)
    if cache is not None:
        return cache
    s = 0.0
    try:
        ang = font["post"].italicAngle
        if abs(ang) > 1:
            s = math.tan(math.radians(-ang))
    except Exception:
        pass
    if not s:  # H's outer stem edges are the most reliable (some fonts draw an odd I)
        gs = font.getGlyphSet()
        cmap = font.getBestCmap()
        n = _find(cmap, "H")
        polys = _polys(gs, n) if n else None
        if polys:
            x0, y0, x1, y1 = _bbox(polys)
            ya, yb = y0 + (y1 - y0) * 0.2, y0 + (y1 - y0) * 0.8
            ha, hb = _hits(polys, "y", ya), _hits(polys, "y", yb)
            if len(ha) >= 4 and len(hb) >= 4:
                el = (hb[0] - ha[0]) / (yb - ya)
                er = (hb[-1] - ha[-1]) / (yb - ya)
                if abs(el - er) < 0.04:
                    est = (el + er) / 2
                    if math.tan(math.radians(3)) < abs(est) < math.tan(math.radians(25)):
                        s = est
                    elif abs(est) <= math.tan(math.radians(3)):
                        s = None  # upright: don't let I say otherwise
    if s is None:
        s = 0.0
    elif not s:
        gs = font.getGlyphSet()
        cmap = font.getBestCmap()
        for ch in "I":
            n = _find(cmap, ch)
            if not n:
                continue
            polys = _polys(gs, n)
            if not polys:
                continue
            x0, y0, x1, y1 = _bbox(polys)
            ya, yb = y0 + (y1 - y0) * 0.25, y0 + (y1 - y0) * 0.75
            ha, hb = _hits(polys, "y", ya), _hits(polys, "y", yb)
            if len(ha) >= 2 and len(hb) >= 2:
                ma, mb = (ha[0] + ha[-1]) / 2, (hb[0] + hb[-1]) / 2
                est = (mb - ma) / (yb - ya)
                if math.tan(math.radians(3)) < abs(est) < math.tan(math.radians(25)):
                    s = est
                break
    font._mn_slant = s
    return s


def _contours_of(font, name, slant):
    gs = font.getGlyphSet()
    cc = CubicContours(gs)
    gs[name].draw(cc)
    cs = [c for c in cc.contours if c["segs"]]
    if slant:
        dk = lambda p: (p[0] - slant * p[1], p[1])
        for ct in cs:
            ct["segs"] = [(sg[0],) + tuple(dk(p) for p in sg[1:]) for sg in ct["segs"]]
    return cs


def _outer_run(polys, oi, y):
    h = _hits([polys[oi]], "y", y)
    return (h[0], h[-1]) if len(h) >= 2 else None, len(h)


def _compose_fork(font, top_src, stem_src, depth_pct, pen, mode):
    """Ү assembled from real glyph parts: upper part of V (mode 'v', squeezed
    upward) or X (mode 'x'), lower part of I. Keeps outline/shadow/texture
    styling because nothing is drawn from scratch. Returns False if it
    could not be done."""
    sl = _slant(font)
    top = _contours_of(font, top_src, sl)
    stem = _contours_of(font, stem_src, sl)
    if not top or not stem:
        return False
    tp = [_flat(c["segs"]) for c in top]
    ta = [_area(p) for p in tp]
    toi = max(range(len(tp)), key=lambda i: abs(ta[i]))
    x0, y0, x1, y1 = _bbox(tp)
    H = y1 - y0
    sp = [_flat(c["segs"]) for c in stem]
    sa = [_area(p) for p in sp]
    soi = max(range(len(sp)), key=lambda i: abs(sa[i]))
    sx0, sy0, sx1, sy1 = _bbox(sp)
    srun, _ = _outer_run(sp, soi, (sy0 + sy1) / 2)
    if not srun:
        return False
    sw = srun[1] - srun[0]
    if mode == "v":
        yk = y1 - H * 0.12
        c = y0 + H * (depth_pct / 100.0) * 0.42
        k = (yk - c) / (yk - y0)
        fy = lambda y: y if y >= yk else c + (y - y0) * k
        for ct in top:
            ct["segs"] = [(sg[0],) + tuple((p[0], fy(p[1])) for p in sg[1:]) for sg in ct["segs"]]
        tp = [_flat(c["segs"]) for c in top]
        bx0, by0, bx1, by1 = _bbox(tp)
        cut = None
        for kk in range(0, 121):
            y = by0 + 0.5 + (by1 - by0) * 0.6 * kk / 120
            run, n = _outer_run(tp, toi, y)
            if n > 2:
                break
            if n == 2:
                cut = y
                if run[1] - run[0] >= sw * 0.95:
                    break
        if cut is None:  # ragged/notched tip: take the outer extent near the bottom
            cut = by0 + (by1 - by0) * 0.04
    else:
        band = []
        for kk in range(0, 81):
            y = y0 + H * (0.25 + 0.5 * kk / 80)
            run, n = _outer_run(tp, toi, y)
            if n == 2:
                band.append(y)
        cut = (min(band) + max(band)) / 2 if band else y0 + H * 0.5
        cut += H * (depth_pct - 100) / 100.0 * 0.3
    run, n = _outer_run(tp, toi, cut)
    if not run or cut <= sy0 + 1 or cut >= sy1 - 1:
        return False
    if run[1] - run[0] > sw * 1.6:  # extent spans two prongs: centre an I-wide neck
        m_ = (run[0] + run[1]) / 2
        run = (m_ - sw / 2, m_ + sw / 2)
    # neck narrower than the I: slim the I down to fit
    neck = run[1] - run[0]
    kx = max(0.4, neck / sw) if neck < sw * 0.9 else 1.0
    # centre the stem on the letter's own axis: whole-glyph bounding boxes of
    # V/X and I carry the same shadow/extrusion, so their centres line up
    scx = (sx0 + sx1) / 2
    tcx = (x0 + x1) / 2
    for ct in stem:
        ct["segs"] = [(sg[0],) + tuple((tcx + (p[0] - scx) * kx, p[1]) for p in sg[1:]) for sg in ct["segs"]]
    if sl:
        pen = TransformPen(pen, (1, 0, sl, 1, 0, 0))
    for ct in top:
        for part in _clip_half(ct, cut, True):
            if len(part) >= 2:
                _emit(pen, part)
    for ct in stem:
        for part in _clip_half(ct, cut, False):
            if len(part) >= 2:
                _emit(pen, part)
    return True


# 16x20 silhouettes of Y and Ч from common fonts. Used to spot fonts whose
# "Y" slot holds a Ч-like shape (faux-Cyrillic display fonts).
_TPL_Y = [
    '1111100000011111/0111100000011110/0111110000111110/0011110000111100/0011111001111100/0001111001111000/0001111111111000/0000111111110000/0000111111110000/0000011111100000/0000011111100000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000',
    '1110000000000111/0111000000001110/0011000000001100/0011100000011100/0001110000111000/0000110000110000/0000111001110000/0000011111100000/0000011111100000/0000001111000000/0000000110000000/0000000110000000/0000000110000000/0000000110000000/0000000110000000/0000000110000000/0000000110000000/0000000110000000/0000000110000000/0000000110000000',
    '1111000000001111/0111100000011110/0111100000011110/0011110000111100/0011110000111100/0001111001111000/0001111001111000/0000111111110000/0000111111110000/0000011111100000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000',
    '1111111100011111/1111111100011111/0011110000000100/0011111000001100/0001111000001000/0001111100011000/0000111100010000/0000111110110000/0000011110100000/0000011111100000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000111111110000/0000111111110000',
    '1111111100011111/0011110000000100/0011110000001100/0001111000001100/0001111000011000/0001111000011000/0000111100010000/0000111100110000/0000011110100000/0000011111100000/0000001111100000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000111111110000',
    '1111100000011111/0111100000011110/0111110000111110/0011110000111100/0011111001111100/0001111001111000/0001111111111000/0000111111110000/0000111111110000/0000011111100000/0000011111100000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000/0000001111000000',
]
_TPL_CHE = [
    '1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111111111111111/0111111111111111/0111111111111111/0011111111111111/0000000000011111/0000000000011111/0000000000011111/0000000000011111/0000000000011111/0000000000011111/0000000000011111/0000000000011111',
    '1110000000000111/1110000000000111/1110000000000111/1110000000000111/1110000000000111/1110000000000111/1110000000000111/1110000000000111/0111000000000111/0111110000000111/0011111111111111/0000111111111111/0000000000000111/0000000000000111/0000000000000111/0000000000000111/0000000000000111/0000000000000111/0000000000000111/0000000000000111',
    '1111000000001111/1111000000001111/1111000000001111/1111000000001111/1111000000001111/1111000000001111/1111000000001111/1111000000001111/1111000000001111/1111100000001111/0111111111111111/0111111111111111/0011111111101111/0000000000001111/0000000000001111/0000000000001111/0000000000001111/0000000000001111/0000000000001111/0000000000001111',
    '1111111001111111/1111111001111111/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011110000011100/0011110000011100/0001111111111100/0000011111111100/0000000000011100/0000000000011100/0000000000011100/0000000000011100/0000000000011100/0000000000011100/0000000001111111/0000000001111111',
    '1111111001111111/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011100000011100/0011110000111100/0001111111111100/0001111111011100/0000000000011100/0000000000011100/0000000000011100/0000000000011100/0000000000011100/0000000000011100/0000000001111111',
    '1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111100000011111/1111111111111111/0111111111111111/0111111111111111/0011111111111111/0000000000011111/0000000000011111/0000000000011111/0000000000011111/0000000000011111/0000000000011111/0000000000011111/0000000000011111',
]


def _silhouette(gs, name, slant=0.0, gw=16, gh=20, holes=False):
    polys = _polys(gs, name)
    if not polys:
        return None
    if slant:
        polys = [[(x - slant * y, y) for x, y in p] for p in polys]
    areas = [_area(p) for p in polys]
    o = max(range(len(polys)), key=lambda i: abs(areas[i]))
    sg = areas[o] > 0
    S = [p for p, a in zip(polys, areas) if (a > 0) == sg and abs(a) > abs(areas[o]) * 0.02]
    x0, y0, x1, y1 = _bbox(S)
    if holes:  # even-odd fill of all larger contours (shows counters)
        S = [p for p, a in zip(polys, areas) if abs(a) > abs(areas[o]) * 0.02]
        return _eo_grid(S, x0, y0, x1, y1, gw, gh)
    rows = []
    for r in range(gh):
        y = y1 - (y1 - y0) * (r + 0.5) / gh
        iv = []
        for p in S:
            h = _hits([p], "y", y)
            iv += [(h[i], h[i + 1]) for i in range(0, len(h) - 1, 2)]
        row = ""
        for c in range(gw):
            x = x0 + (x1 - x0) * (c + 0.5) / gw
            row += "1" if any(a <= x <= b for a, b in iv) else "0"
        rows.append(row)
    return rows


def _eo_grid(S, x0, y0, x1, y1, gw, gh):
    rows = []
    for r in range(gh):
        y = y1 - (y1 - y0) * (r + 0.5) / gh
        h = _hits(S, "y", y)
        iv = [(h[i], h[i + 1]) for i in range(0, len(h) - 1, 2)]
        rows.append("".join("1" if any(a <= x0 + (x1 - x0) * (c + 0.5) / gw <= b for a, b in iv) else "0"
                            for c in range(gw)))
    return rows


def _iou(a, b):
    inter = uni = 0
    for r1, r2 in zip(a, b):
        for c1, c2 in zip(r1, r2):
            if c1 == "1" or c2 == "1":
                uni += 1
                if c1 == "1" and c2 == "1":
                    inter += 1
    return inter / uni if uni else 0.0


def _y_vs_che(font, name):
    """(similarity to Y, similarity to Ч) of a glyph's silhouette."""
    g = _silhouette(font.getGlyphSet(), name, _slant(font))
    if not g:
        return 0.0, 0.0
    sy = max(_iou(g, t.split("/")) for t in _TPL_Y)
    sc = max(_iou(g, t.split("/")) for t in _TPL_CHE)
    return sy, sc


def _skew_center(font):
    """Height around which italic glyphs are straightened (half cap height)."""
    c = getattr(font, "_mn_yc", None)
    if c is not None:
        return c
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    yc = 0.0
    for ch in "HIE":
        n = cmap.get(ord(ch))
        if n:
            P = _polys(gs, n)
            if P:
                yc = _bbox(P)[3] / 2
                break
    font._mn_yc = yc
    return yc

def _symmetry(gs, name, slant=0.0):
    """0..1: how mirror-symmetric (left/right) the glyph's filled area is
    (after removing the font's slant)."""
    polys = _polys(gs, name)
    if not polys:
        return 0.0
    if slant:
        polys = [[(x - slant * y, y) for x, y in p] for p in polys]
    x0, y0, x1, y1 = _bbox(polys)
    ax = x0 + x1
    tot = ov = 0.0
    rows = 48
    for k in range(rows):
        y = y0 + (y1 - y0) * (k + 0.5) / rows
        h = _hits(polys, "y", y)
        iv = [(h[i], h[i + 1]) for i in range(0, len(h) - 1, 2)]
        mv = [(ax - b, ax - a) for a, b in iv]
        for a, b in iv:
            tot += b - a
            for c, d in mv:
                ov += max(0.0, min(b, d) - max(a, c))
    return ov / tot if tot else 0.0


def _y_bent(font, name):
    """True when a Y's lower part is not one upright, centred stem (e.g. a Y
    drawn like у, with a tail sweeping left or below the baseline), so it
    cannot stand in for Ү."""
    ch = chr(_rev(font.getBestCmap(), name) or 0x59)
    pieces, _ = _load(font, ch)
    if not pieces:
        return False
    P = _flatP(pieces)
    if not P:
        return False
    x0, y0, x1, y1 = _bbox(P)
    W, top = x1 - x0, y1
    if W <= 0 or top <= 0:
        return False
    if y0 < -0.2 * top:           # tail goes down into the descender
        return True
    cs = []
    for f in (0.14, 0.24, 0.34):
        h = _hits(P, "y", top * f)
        if len(h) < 2:
            return True           # no ink low down: the stem is missing
        lo, hi = h[0], h[-1]
        if f < 0.3 and hi - lo > 0.5 * W:   # two strokes or one long diagonal
            return True
        cs.append((lo + hi) / 2)
    return max(cs) - min(cs) > 0.07 * W


def plan_ue(font, opts=None):
    """Decide how to make Ү and ү. Returns ((kind, src), (kind, src), stats)."""
    opts = opts or {}
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    capslike = analyze(font)["capslike"]
    Y, y, V, v, X, x = (_find(cmap, ch) for ch in "YyVvXx")
    st = {}
    for k, n in zip("Yy", (Y, y)):
        st[k] = _y_vs_che(font, n) if n else (0.0, 0.0)

    def pick(cY, cV, cX, key):
        # a "Y" whose silhouette looks more like Ч than like Y is not usable
        if cY:
            sy, sc = st[key]
            if not (sc > sy + 0.05 and sc >= 0.5) and not (key == "Y" and (cV or cX) and _y_bent(font, cY)):
                return ("copy", cY)
        if cV:
            return ("fork", cV)
        if cX:
            return ("xfork", cX)
        return ("copy", cY) if cY else None

    um = opts.get("uUMode", "auto")
    if um == "fork" and V:
        up = ("fork", V)
    elif um == "xfork" and X:
        up = ("xfork", X)
    elif um == "Y" and Y:
        up = ("copy", Y)
    else:
        up = pick(Y, V, X, "Y")

    lm = opts.get("ueMode", "auto")
    if lm == "auto":
        lo = pick(y, v, x, "y") if capslike else (("stem", v) if v else None)
    elif lm == "y" and y:
        lo = ("copy", y)
    elif lm == "Y" and up:
        lo = up
    elif lm == "vfork" and v:
        lo = ("fork", v)
    elif lm == "xfork" and x:
        lo = ("xfork", x)
    elif v:
        lo = ("stem", v)
    else:
        lo = ("copy", y) if y else None
    return up, lo, st



# Cyrillic letters drawn exactly like a Latin one
LOOKALIKES = {
    0x0410: "A", 0x0412: "B", 0x0415: "E", 0x041A: "K", 0x041C: "M", 0x041D: "H",
    0x041E: "O", 0x0420: "P", 0x0421: "C", 0x0422: "T", 0x0425: "X",
    0x0430: "a", 0x0435: "e", 0x043E: "o", 0x0440: "p", 0x0441: "c", 0x0443: "y", 0x0445: "x",
}



# ---------- manual Cyrillic map (beta) ----------
# Mongolian Cyrillic uppercase letters (Ө Ү are built separately)
MN_UPPER = [0x0410, 0x0411, 0x0412, 0x0413, 0x0414, 0x0415, 0x0401, 0x0416, 0x0417, 0x0418,
            0x0419, 0x041A, 0x041B, 0x041C, 0x041D, 0x041E, 0x041F, 0x0420, 0x0421, 0x0422,
            0x0423, 0x0424, 0x0425, 0x0426, 0x0427, 0x0428, 0x0429, 0x042A, 0x042B, 0x042C,
            0x042D, 0x042E, 0x042F]
# default ideas: (source character, transform[, second source])
MAP_IDEAS = {
    0x0410: ("A", "none"), 0x0412: ("B", "none"), 0x0415: ("E", "none"), 0x041A: ("K", "none"),
    0x041C: ("M", "none"), 0x041D: ("H", "none"), 0x041E: ("O", "none"), 0x0420: ("P", "none"),
    0x0421: ("C", "none"), 0x0422: ("T", "none"), 0x0425: ("X", "none"), 0x0423: ("Y", "none"),
    0x042F: ("R", "mirror"), 0x0418: ("N", "mirror"), 0x0419: ("N", "mirror"), 0x0413: ("L", "flip"),
0x042C: ("P", "flip"), 0x0417: ("3", "none"),
    0x042D: ("C", "mirror"), 0x0401: ("\u00cb", "none"),
}
LOWER_LOOK = {0x0430: "a", 0x0435: "e", 0x043E: "o", 0x0440: "p", 0x0441: "c", 0x0443: "y", 0x0445: "x"}


def map_palette(font):
    """Glyphs the user may pick from: Latin letters, digits, accented E."""
    cmap = font.getBestCmap()
    chars = [chr(c) for c in range(65, 91)] + [chr(c) for c in range(97, 123)] + \
            [chr(c) for c in range(48, 58)] + ["\u00cb", "\u00eb"]
    return [[ch, cmap[ord(ch)]] for ch in chars if ord(ch) in cmap]


# ---------- faux-Cyrillic fonts: Latin slots drawn as Cyrillic letters ----------
def _feat(font, gname):
    """Shape features of a glyph (straightened): bbox, counters, fill grid."""
    gs = font.getGlyphSet()
    polys = _polys(gs, gname)
    if not polys:
        return None
    sl = _slant(font)
    if sl:
        yc = _skew_center(font)
        polys = [[(x - sl * (y - yc), y) for x, y in p] for p in polys]
    areas = [_area(p) for p in polys]
    big = max(abs(a) for a in areas)
    o = max(range(len(polys)), key=lambda i: abs(areas[i]))
    sg = areas[o] > 0
    keep = [i for i in range(len(polys)) if abs(areas[i]) > big * 0.015]
    P = [polys[i] for i in keep]
    x0, y0, x1, y1 = _bbox(P)
    if x1 - x0 <= 0 or y1 - y0 <= 0:
        return None
    cnt = []
    for i in keep:
        if (areas[i] > 0) != sg:
            bx = _bbox([polys[i]])
            cnt.append(((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2))
    GW, GH = 24, 30
    grid = [[c == "1" for c in r] for r in _eo_grid(P, x0, y0, x1, y1, GW, GH)][::-1]  # row 0 = bottom
    return {"b": (x0, y0, x1, y1), "w": x1 - x0, "h": y1 - y0, "cnt": cnt, "g": grid, "GW": GW, "GH": GH}


def _nruns(row):
    n, prev = 0, False
    for v in row:
        if v and not prev:
            n += 1
        prev = v
    return n


_FAUX_TPL = {"h":{"А":"018001800000024002400420042000000810081000001008000820042004000040024002000080010180038003c002c002c004c004e004600c600870083008301ff01038101810182018201c200cf83f018003c003c003c00660066006600c300c300c30181818181ff83ffc300c300c600660066006c003018003c003c003c007c005e005e00de00cf008f008f0187810781ff83078203c203c603cf07ff07f03c003c003c007e0066006600e700c300c301c3818181818381c3ffc3ffc700e700e6006e007e00703c003c007e007e007e007e00e700e700e701c381c381c383ffc3ffc3ffc781e700e700ef00ff00f03c003c007e007e007e00e700e700e701e781c381c381c383ffc3ffc3ffc781e700e700ef00ff00f03c003c007e007e007e00ff00f700e700e781e781c381c383c3c3ffc3ffc7ffe781e700ef00ff00f03c007e007e007e00ff00ff00ff00e701e781e781c383c3c3c3c3ffc3ffc7ffe781e781ef00ff00f03c007e007e007e00ff00ff00ff00e701e781e781e783c3c3c3c3ffc3ffc7ffe781e781ef01ff00f03c007e007e00fe00ff00ff01ff01ff01e781e783e7c3e7c3ffc7ffc7ffe7ffe7fdff81ff81ff80c07e007e007e007e00ff00ff00e701e781e781e781c383c3c3ffc3ffc3ffc781e781e781ef00ff00f07e007e00fe00ff00ff00ff01ff01ef81e781e783e7c3e7c3ffc3ffc7ffe7ffe783e781ef81ff81f1ff81ff83ffc3ffc3ffc3ffc3ffc3e7c7e7e7e7e7e7e7ffe7ffe7ffefffffffffe7ffc3ffc3ffc3f","Б":"fff8fff8fff8f000f000f000f000f000fff8fffcfffef01ff00ff00ff00ff00ff03ffffefffcfff0fffc80008000800080008000800080008000fff0800480028001800180018001800180028004fff0fffcfffce000e000e000e000e000e000ffc0fff8fffee00ee007e007e007e007e00fe01efffcfff0fffcfffce000e000e000e000e000e000ffe0fffce07ee00ee00fe007e007e007e00fe03efffcfff0fffcfffcfffcf000f000f000f000ffe0fff8fffcfffef01ff00ff00ff00ff01ff03efffefffcfff0fffcfffcfffcfffcf800f800f800f800fff8fffcfffefffff83ff81ff81ff83ffffefffefffcfff0fffe1c0e1c061c061c021c001c001c001c001ff01c3c1c0e1c0f1c071c071c071c0f1c0e1c3cfff0fffefffe3c023c023c023c003c003c003fc03ff83c3e3c1e3c1f3c0f3c0f3c1f3c1f3c3efffcfff0fffefffefffef800f800f800f800f800ffe0fffcfffef83ff81ff81ff81ff81ff83efffefffcffe0fffefffefffef800f800f800f800fe00fff8fffcfffef83ff81ff81ff81ff81ff87efffefffcffe0fffefffefffefffef800f800f800f800fff8fffcfffefffff81ff81ff81ff81ffffffffefffcfff0fffefffffffffffffc7ef800ffe0fffcfffefffefffff83ff81ff81ff83ffffffffffffefffcfff0fffffffffffffffefffefe00fe00fffefffffffffffffffffe7ffe7ffe7ffffffffffffffffffffe","В":"ffe0800880048002800280028002800480048030801880068002800180018001800180028004fff0ffe0fff8e03ce00ee00ee00ee00ee01ce0f8ffe0fffce00ee007e007e007e007e00fe01efffcfff0fff0387c381c380e380e380e380c381c38383ff0381c380e38073807380738073807380e383cfff0fff0fff8e03ce01ee00ee00ee00ee01cfff8fff0e07ce00ee00fe007e007e007e00fe03efffcfff0fff0fffc3c3e3c1e3c1e3c1e3c1e3c3c3ff83ff83c3e3c1e3c1f3c1f3c1f3c1f3c1f3c3efffcfff0fff0fffcfffcf03ef01ef01ef01ef03cfffcfff0fffcf01ef00ff00ff00ff00ff01ffffefffcfff0fff0fffcfffcf03ef03ef01ef03ef07efff8fff0fffcf03ef01ff01ff01ff01ff03ffffefffcfff0fff0fffcfffef03ef01ef01ef01ef01ef0fcfff0fffcf03ef01ff00ff00ff01ff03efffefffcfff0fff0fffcfffef07ef01ef01ef01ef01efffcfff8fffcf03ef00ff00ff00ff00ff03ffffefffcfff0fff0fffcfffefffef83ef83ef83ef87efffcfff8fffef83ef81ff81ff81ff81ffffffffefffcfff0fff0fffcfffefffef83ff81ff81ef83efffcfff8fffcfffef81ff81ff81ff83ffffffffefffcfff8fff0fffcfffefffef87ef83ef83ef87cfff8ffe0fffcf87ef83ff83ff83ff87ffffffffefffcfff0fff0fffcfffefffefffef83ef83ef8fefffcfff0fffefffff81ff81ff83ffffffffefffefffc7ff0fffefffffffffffffffffffffffffffffffffff8fffefffffe7ffe7ffe7ffffffffffffffffffffe","Д":"07fc07fc060c060c060c0e0c0c0c0c0c0c0c0c0c1c0c180c180c300cffffffffc003c003c003c00307fc07fc07fc0f1c0e1c0e1c0e1c0e1c1e1c1c1c1c1c3c1c381cffffffffffffe007e007e007e0070ffc08040804080400040004000400040004000410041004000400042004000480018001800180010ffc0ffc0c0c0c0c0c0c0c0c0c0c0c0c0c0c1c0c1c0c180c180c380c700cffffc003c003c003c0030ffc0ffc0e1c0e1c0e1c0e1c0e1c0e1c1c1c1c1c1c1c1c1c1c1c381cffffffffe007e007e007e0070ffc0ffc0ffc0e1c0e1c0e1c0e1c0e1c0e1c0e1c0c1c1c1c1c1c1c1cffffffffffffe007e007e0070ffc0ffc0ffc0ffc0e3c1e3c1e3c1e3c1e3c1e3c1c3c3c3c3c3cfffffffffffff00ff00ff00ff00f0ffe0ffe0ffe0ffe1ffe1f7e1f7e1f7e1f7e1f7e3f7e3f7e3e7e3e7e3e7effffffffffffffffffff1ffc1ffc1ffc1e3c1e3c1e3c1e3c1e3c1e3c1c3c1c3c3c3c3c3cffffffffffffe007e007e007e0071fff060c060c060c040c040c040c040c0c0c080c080c180c100c300cffffc003c003c003800180013ffc3ffc3ffc3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3cfffffffff00ff00ff00ff00f3fff183c183c183c183c183c183c183c183c183c183c183c103c103c303cffffc0038001800180017ffc7ffe7ffe7ffe1e3e1e3e1e3e1e3e1e3e1e3e1e3e1e3e3e3efffffffffffff83ff00ff00f4006","Е":"7ffefffefffefffefffefc00fc00fffcfffefffefffcfc7cfc00fc00fc00ffffffffffffffff7f1efffe180618061802180218001800181018101ff0181018101810180018001801180118031803fffffffefffee000e000e000e000e000e000e000fffefffee000e000e000e000e000e000e000fffffffffffefffefffef000f000f000f000f000fffefffefffef000f000f000f000f000f000ffffffffffffffff800080008000800080008000800080008000800080008000800080008000800080008000ffffffffffff3e033e033e033e003e183e183ff83ff83e183e183e183e003e003e033e033e03ffffffffffffffffe000e000e000e000e000e000fffefffee000e000e000e000e000e000e000e000fffffffffffffffffffff800f800f800f800f800fffcfffcfffcf800f800f800f800f800f800fffffffffffffffffffffffff800f800f800f800f800fffefffefffef800f800f800f800f800f800fffffffffffffffffffffffffffffc00fc00fc00fc00fffefffefffefffefc00fc00fc00fc00fffffffffffffffffffffffffffffffffffefe00fe00fffefffefffefffefffefe00fe00fe00ffffffffffffffffffff","Ж":"0180f18f738e799e399c3dbc1db81db81ff81ff81ff83ffc3bdc3bdc799e718e718ef3cfe3c7e18740020000200400000000100800000810000007e00420081000001008000020040000400200008001418261862184318c1188199809900db00ff00ff01bd81bd81188318c318c2184618641824182c183418261866186318c318c1188199809900db00ff00ff0199819981188318c318c618661866186c1836186718e318c399c19981db80db00ff007e007e007e00ff00ff01db81db8399c399c718e718ee1876186718e318c399c399c1db81db80db00ff01ff81ff81ff83bdc3bdc399c718e718e718ee187e1876186718e718e318c399c399c19981db80ff00ff01ff81db81998399c399c318c718e718e6186e1876187718e718e718e318c399c399c19981ff80ff01ff8399c399c399c318c718e718e6186e187e18773ce73ce2184118811880990099005a00db00ff00ff01ff819981998399c399c318c718efbdffbdff18f718e718e718e399c399c399c19981ff81ff81ff81ffc3ffc399c399c799e718e718ef18ff18ff3cf21842184118811880990099005a005a00ff00ff00990199819981188318c318c21846186e3c7f3cf73ce7bde7bde3bdc3ffc1ff81ff81ff81ff81ff83ffc3ffc3bdc3bdc7bde73ce73cef3cfe3c7f3cffbdffbdf7bde7bde7bde7bde7ffe3ffc3ffc3ffc7ffe7bde7bde7bdefbdffbdffbdff3cff3cf","З":"07e01008200440024002000200020004000801e000180004000200010001800180014002300c0ff007e01ff83ffc7ffe7c7efc3e003e007e03fc03f003fc03fe003f003ff83ffe7f7ffe7ffe1ffc07e007f01ffc3c1e700e700e0006000e000e007c03e003fc000e000700072007e007700e3c1e1ffc07f007f01ffc3ffe7c3e781e780e001e001e01fc01f001fc007e001f100ff00ff80f7c3f3ffe1ffc07f00fe03ff87ffc7c3e781ef00e001e001e03fe03fc03fe003f000f000ff00ff80f7c3e7ffe3ffc0ff00fe03ff87ffe383e001e001e001e003e07fc07f807fc003e001f000f000f701f7c3efffe3ff80fe03fe0787c601e601e001e001e001e003c00780fc0007c001e000f000f000f800fc00fc01ef07c7fe03fe07ffc7ffe707e003e001e003e007c0ff80ff00ffc003e001f001f001f001ff07ffffefffc3fe03fe0fff8f03e000e000e000e000e001e0ff80ff0007c000e0007000700070007800ef03efff83fe03fe0fffcfffef8fe003e003e003e007e1ffc1ff81ffc00fe003f001f001f803ff0fffffefffc3fe03fe0fffcfffef8fe003f003e003e007e1ffc1ff81ffc00fe003f001f001f803ff0fffffefffc3fe03ff07ffc607e603e403e003e003e007c0ff80ff8007c003e001f001f001f001fe03f703e3ffc0ff03ffe3fff3fff3fff3fff001f001f07ff07fe07fe07ff001f003f703ff87efffe7ffc3ff81ff00fc0fffeffffffffffff7fff007f007f0fff0ffe0ff80ffe0fff007f007f007ffffffffffffffffffffe","И":"80018003800580018009801180218001804180818101820180018401880190018001a001c0018001c007c00fc01fc01bc03bc073c073c0e3c0c3c1c3c383c303c703ce03ce03dc03d803f803f003f003e00fe01fe01fe03fe03fe077e067e0e7e1c7e1c7e387e387e707e607ee07fc07fc07f807f807f007e01fe01fe03fe03fe07fe077e0f7e0e7e1e7e1c7e387e387e707ef07ee07fe07fc07fc07f807f807f000f83ff87ff87ff8fff8fff9fff9fffbfffbdfffdfffdeff9fff9fff1ffe1ffe1ffc1ffc1e781ef00ff01ff01ff03ff03ff07ff0fff0eff1cff1cff38ff38ff70fff0ffe0ffc0ffc0ff80ff80ff00ff00ff01ff03ff03ff07ff07ff0fff0eff1eff3cff38ff78ff70fff0ffe0ffe0ffc0ff80ff80ff00ff01ff03ff03ff07ff07ff0fff0eff1eff1cff1cff38ff38ff78ff70fff0ffe0ffe0ffc0ffc0ff80ff01ff03ff03ff07ff07ff0fff0fff1eff1eff3cff3cff78ff78fff0fff0ffe0ffe0ffc0ffc0ff80ff81ff83ff83ff87ff87ff8fff8fff9fffbfffbdffbdfffdfff9fff1fff1ffe1ffe1ffc1ffc1ff81ffc3f300c301c301c303c302c304c304c308c308c310c310c320c360c340c3c0c380c380c300cfc3ffe7ffe7f381c383c383c387c387c38fc38dc399c3b9c3b1c3f1c3e1c3c1c3c1c381c381cfe7ffe7ffe7ffe7ffe7ffe7ffcfffcfffdfffdffffffffffffffffffffbfffbfff3fff3ffe3ffe7ffe7ffe7f","К":"800280048008801080208040808081008200fc0082008100808080408020801080088004800280018002800480088010802080808100820084008c00a200c10080808040802080108008800480028001e00ee01ce038e070e0e0e1c0e380e700ef00ff80f9c0f9c0f0e0e070e070e038e01ce01ce00ee007e00ee01ce038e078e070e0e0e1c0e380e780ff00fb80e1c0e1e0e0e0e070e078e038e01ce01ee00fe01ce038e038e070e0e0e1c0e380e700ee00fe00ff00f380e1c0e0e0e0e0e070e038e01ce00ee00fe01ee03ce078e0f0e1c0e380e700ee00fc00f800fc00ee00e700e380e1c0e0e0e070e038e01ce00ef01ef03cf078f0f0f1f0f1e0f3c0f780ff00ff80ffc0fbc0f1e0f1f0f0f0f078f07cf03cf01ef01ff01ef03cf07cf078f0f0f1f0f1e0f3c0ff80ff80ffc0f3e0f1e0f0f0f0f8f078f07cf03cf01ef01ff01ef03cf07cf0f8f1f0f3e0f7c0f780ff80ffc0ffc0ffe0f9f0f0f0f0f8f078f07cf03ef03ef01ff01ef03ef03cf07cf078f0f0f0f0f1e0ffe0ffc0ffe0f1f0f0f0f0f8f078f07cf03cf03ef01ef01ff03ef03cf078f0f0f1e0f3e0f3c0f780ff00ff80ff80fbc0f3e0f1e0f0f0f078f07cf03cf01ef01ff03ef03cf07cf0f8f1f0f3e0f3c0f7c0ff80ffc0ffe0ffe0fdf0f8f0f0f8f078f07cf03ef03ef01ff03ef03ef07cf078f0f8f1f0f1e0f3e0ffc0ff80ffc0f3e0f1f0f1f0f0f8f078f07cf03ef03ef01ff03ef07cf078f0f0f1e0f3c0f780ff00fe00fc00fe00ff00ff80f7c0f3e0f1f0f0f8f07cf03ef01ff03ef07cf0f8f1f0f1e0f3e0f7c0ff80ff00fe00ff00ff80f7c0f7e0f3e0f1f0f0f8f07cf07ef03ff03ef07ef07cf0f8f1f0f1f0f3e0f7c0f7c0ff80ff80f7c0f7e0f3e0f1f0f1f8f0f8f07cf03ef03ff03ef87ff8fef8fcf9f8f3f0f3e0ffc0ffc0ffe0fff0fff0fcf8f8f8f8fcf87cf87ef83ef83ff81ff83ef83ef87cf8fcf8f8f9f0f9f0fbe0ffe0ffc0ffc0ffe0fbf0f9f0f8f8f8f8f87cf87ef83ef83ff83ef87ef87cf8f8f9f8f9f0fbe0ffe0ffc0ffc0ffe0ffe0fdf0fdf0f8f8f8fcf87cf87ef83ef83ffc3e301830303020304030c031803100330037803d8039c030e030e0307030303038301c301cfc0ffe3e301830103030306030c0308031803380378035c039c030e030e0307030703038301c301cfe0ffe3efe3e381838303860384038c039803b803bc03fc03de039f038f038f83878383c383cfe7ffe7ffe3efe3e38303820386038c039803b003b003f803fc03bc039e039f038f038783878383cfe3ffe1ffe7efe7efe7efe7efefefefcfefcfffcfff8fff8fff8fffcfefcfefefefefefefe7ffe7ffe7ffe7f","Л":"07ff000100010001000108010801080108010801080108010801000100010001100110012001c00107ff07ff06070607060706070607060706070e070e070e070e070e070c071c071c077807f007c00707ff07ff070706070607060706070e070e070e070e070c070c071c071c071c0718073807f007e00707ff07ff07ff070f070f070f0f0f0f0f0f0f0f0f0f0f0e0f0e0f0e0f1e0f1e0f3c0ffc0ff80ff00f0fff0fff0fff0e0f0e0f0e0f1e0f1e0f1e0f1e0f1e0f1c0f1c0f3c0f3c0f3c0ff80ff80ff00fe00f0fff0fff0fff0fff0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f1f0f1f0f3e0ffe0ffc0ff80fe00f0fff0fff1fff1fff1fff1fbf3fbf3f3f3f3f3f3f3f3f7f3f7f3f7e3f7e3ffe3ffe3ffe3ffe3ffc3f1fff060c060c040c040c040c040c040c040c040c040c040c0c0c0c0c080c080c980c980cf00ce07f1fff1fff043c043c043c043c043c043c043c043c043c043c043c043c0c3c0c3c883cc83cf87f707f1fff1fff1fff1f0f1f0f1f0f1f0f1f0f1f0f1f0f1f0f1e0f1e0f1e0f1e0f1e0ffe0ffc0ffc0ff00f1fff1fff1fff1fff1f1f1f1f1f1f1e1f1e1f1e1f1e1f1e1f1e1f3e1f3e1f7c1ffc1ffc1ff81fe01f3fff3fff3fff3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f780ff80ff80ff00fc00f7ffe7fff7fff7fff7fff1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1fff1fff1fff1ffe1ffc06","Н":"800180018001800180018001800180018001ffff8001800180018001800180018001800180018001e007e007e007e007e007e007e007e007ffffffffe007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007ffffffffffffe007e007e007e007e007e007e007e007e007f00ff00ff00ff00ff00ff00ff00ff00ff00ffffffffff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ffffffffffffff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ffffffffffffffffff00ff00ff00ff00ff00ff00ff00ff00ff00ff81ff81ff81ff81ff81ff81ff81ff81ffffffffffffff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ffffffffffffffffff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ffffffffffffffffffffff81ff81ff81ff81ff81ff81ff81ff81efc3f300c300c300c300c300c300c300c300c3ffc300c300c300c300c300c300c300c300c300cfc3ffe7ffe7f381c381c381c381c381c381c3ffc3ffc381c381c381c381c381c381c381c381cfe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffffffffffffffffffffffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7f","О":"07c00ff81ffc3ffc7ffe7c3ef83ff81ff81ff81ff81ff81ff81ffc3f7e7e7ffe3ffc3ff81ff007e007e008102004000040020000800180018001800180018001800180010000400200002004081007e007e00ff01ff83ffc7e7e781ef81ff00ff00ff00ff00ff00ff00ff81f781e7e7e3ffc1ff80ff007e007e00ff01ffc3e7c781e700ef00ff00fe007e007e007e007f00ff00f700e781e3e7c3ffc0ff007e007e01c38300c700e60066006e007e007e007e007e007e007e007e00760066006700e300c1c3807e007e01ff83c3c300c700e6006e007c003c003c003c003c003c003e0076006700e300c3c3c1ff807e007e01ff83c3c381c700e6006e007e007e007c003c003e007e007e0076006700e381c3c3c1ff807e007e01ff83c3c381c781e781ef00ff00ff00ff00ff00ff00ff00ff00f781e781e381c3c3c1ff807e007e01ff83ffc3c3c781e700ef00ff00fe007e007e007e007f00ff00f700e781e3c3c3ffc1ff807e007e01ff83ffc3e7c781e700ef00ff00ff00fe007e007f007f00ff00f700e781e3e7c3ffc1ff807e007e01ff83ffc3ffc7c3e781ef81ff00ff00ff00ff00ff00ff00ff81f781e7c3e3ffc3ffc1ff807e007e01ff83ffc3ffc7ffe7c3ef81ff81ff81ff81ff81ff81ff81ff81f7c3e7ffe3ffc3ffc1ff807e007e01ff83ffc7e7e7c3e781ef81ff81ff81ff81ff81ff81ff81ff81f781e7c3e7e7e3ffc1ff807e07ffefffffffffffffffffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7fffffffffffffffff7ffe","У":"80014000400200002004000010080008081000100420002002000040010000800000010000003c00e0077006700e380c381c1c180c380e3006300760036003c001c001c001800380030046007e007c00e007700e700e300c381c381c1c381c380e700e70066007e007e003c003c00380038007003f003e00f000f81f7c1f7c1e3e3e3e3c1e7c1f780f780ff007e007e007c007c00f800f801f001f003e003e00f00f701e781e383c3c3c3c3c1e781e780ef00ff007e007e007e003c003c0078007800f000f001f00f00f780e781e3c1e3c1c1e3c1e380f780f7007f003f003e001e001c003c003803f803f007f003c00f00f780e781e3c1e3c3c1e3c1e380e780f78077007f003e003e001e001c003c007801f801f001e00f00f781e781e3c3e3c3c1e3c1f780f780ff807f007f003e003e003c003c003c00f803f803f003e00f81f781e781e7c3e3c3c3e7c1e781e781ff80ff00ff007f007e007e003c003c01fc01f801f801e00f81f7c3e7c3e3e3e3e7c3e7c1f781ff80ff80ff007f007f007e003e003c01fc01fc01f801f001e00fc1f380438041c0c1c080c180e1006100720032003e001c001c0018000800180210033003e001c00fc3ffe3ffe3ffe7f7e7e7e7e3f7e3f7c1ffc1ffc1ff80ff80ff807f007f007f007e007e007e007e0fe0ffe0f3c043c0c3e0c1e081e180f100f300fb007a007e003c003c003c00180218021003f001e00","Ф":"0000000003c01008200440020000800180018001800180018001000040022004100803c0000000000180018001801ff83dbc718ee187e187c183c183c183e187e1876186799e3ffc0ff00180018001800180018003c03ffc7ffe799ee187e187e187e187e187e187e187e187718e7ffe1ff80180018001800180018007e01ff83ffc799e718ef18fe187e187e187e187f18f718e799e3ffc1ff807e001800180018001800ff01ffc399c718ee187e187c183c183c183c183e1876186718e3ffc1ff803c001800180018001800ff03ffc7ffe799ef18fe187e187e187e187e187e187718e7ffe3ffc1ff8018001800180038003c007c01ff83ffc3ffe7ffe7bdff3dff3cff3cff39ffbbe7ffe7ffc3ffc1ff007e003c0038003c003c007e01ff83ffc7ffe7bdef3cff3cff3cff3cff3cff3cf7bde7ffe3ffc1ff807e003c003c003c003c00ff03ffc7ffe7ffefbdff3cff3cfe3c7f3c7f3cff3cf7bde7ffe3ffc1ff803c003c003c003c003c00ff03ffc7ffe7ffefbdff3cff3cfe3c7f3cff3cff3cf7bde7ffe3ffc1ff803c003c003c003c003c0fffffffffffffffffffff3cff3cff3cff3cff3cff3cfffffffffffffffff7ffe03c003c003c007e01ff83ffc7ffe7bde73cef3cff3cfe3c7e3c7f3cff3cf73ce7bde3ffc1ff80ff003c003c007e0018001801ff8399c61866186c183c183c183c183c183e1876186718e3dbc0ff00180018007e007e007e003c01ff83ffc7bde73cef3cff3cff3cff3cff3cff3cf73ce7bde3ffc0ff003c007e007e0","Х":"000040022004100800000810042002400000018001800240000004200810100800002004400280016006700e381c18181c380e70066007e003c0018003c007e006600e700c381818381c300c700ee0077006380e381c1c180c380e70077003e003c001c003c007e006600e701c381c18381c300c700ee007780e781e3c3c3c3c1e780e780ff007e007e003c007e007e00ff00e781e781c3c3c3c781e781ef00f781c7c3e7e3e3e7c3e7c1f780ff00ff007e007e00fe00ff01ff81f783e7c3e7c7c3efc3ef81f781f7c3e7c3e3e7c3e7c1f781ff80ff00ff007e003e007e007e00ff00ff81ff83e7c3e7c7c3e7c3ef81f7e3e18081c180c100e200660074003c00380018003c002c006e004600c7008381038301c201cf83ff80f781e3c1c3c3c1e381e780f700ff007e007e007e00ff00ff01ef81e783c7c3c3c783e781ef01ff81e781e3c3c3c3c1e781e780ff00fe007e003c003c007e00ff00ff01e781e783c3c7c3e781ef81ff81f781e3c3c3c3c1e781e780ff00ff007e007e007e007e00ff00ff01e783e7c3c3c7c3e781ef81ff81f781e3c3c3c3c1e781ef80ff007e007e003c003c007e00ff00ff01e781e783c3c7c3e781ef00ff81f7c3e7c3c3e7c1e781ff80ff00ff007e007e007e007e00ff00ff01ef81e783e7c7c3e7c3ef81ffe7ffe7ffe7f7e7e7e7e7e7e3ffc3ffc3ffc1ff83ffc3ffc3ffc7ffe7e7e7e7efe7ffe7ffe7ffc3fff3eff3e3c183e101e301f200f600fc007c007c003c003e007f004f00cf80878187c103cfcfffcff","Ц":"80048004800480048004800480048004800480048004800480048004800480040001000100010001c00cc00cc00cc00cc00cc00cc00cc00cc00cc00cc00cc00cc00cc00cffffffff0003000300030003c01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cffff0003000300030003e038e038e038e038e038e038e038e038e038e038e038e038e038e038ffffffffffff000700070007f038f038f038f038f038f038f038f038f038f038f038f038f038ffffffffffff0007000700070007f03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cffffffff0007000700070007f03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cffffffff000f000f000f000ff03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cffffffffffff0007000700070007f03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cffffffffffff000f000f000f000ff03cf87cf87cf83cf83cf83cf83cf03cf03cf03cf03cf07cffffffffffffffff000f000f000f000ffc3f300c300c300c300c300c300c300c300c300c300c300c300c300cffff00030003000300010001fcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfffffffffffffffffffffe7f383c383c383c383c383c383c383c383c383c383c383c383c383c383cffff0003000100010001","Ч":"701ef81ff81ff81ff81ff81ff81ffc1ffe3f7fff7fff3fff0fff001f001f001f001f001f001f001e8001800180018001800180018001800180014003300d07c100010001000100010001000100010001e007e007e007e007e007e007e007e00770077c073fff0fff00070007000700070007000700070007e007e007e007e007e007e007e007e007e007e007f0077fff3fff0787000700070007000700070007f00ff00ff00ff00ff00ff00ff00ff00ff00ff80f7fff7fff3fef000f000f000f000f000f000f000ff00ff00ff00ff00ff00ff00ff00ff00ff00ff80fffff7fff3fff0fff000f000f000f000f000f000ff00ff00ff00ff00ff00ff00ff00ff00ff80ffc1f7fff3fff0fcf000f000f000f000f000f000f000ff81ff81ff81ff81ff81ff81ff81ff81ffc1f7fff7fff3fff1fdf001f001f001f001f001f001f001ff81ff81ff81ff81ff81ff81ff81ff81ffc3fffff7fff3fdf001f001f001f001f001f001f001f001ff81ff81ff81ff81ff81ff81ff81ff81fffff7fff7fff3fff001f001f001f001f001f001f001f001ffe7f301c301c301c301c301c301c301c301c381c381c1efc0fdc001c001c001c001c001c001c007ffe7ffe7f381c381c381c381c381c381c3c1c3c1c1ffc07fc001c001c001c001c001c001c007f007ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7fffffffffffffffff7fff007f007f007f007f007f007f007f","Ш":"8001800180018001800180018001800180018001800180018001800180018001800180018001ffffc183c183c183c183c183c183c183c183c183c183c183c183c183c183c183c183c183c183ffffffffe187e187e187e187e187e187e187e187e187e187e187e187e187e187e187e187e187ffffffffffffe187e187e187e187e187e187e187e187e187e187e187e187e187e187e187e187ffffffffffffffffe3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7ffffffffffffffffe3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cffffffffffffffffffffff3cf618661866186618661866186618661866186618661866186618661866186618661866186fffff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cffffffffffffff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cfffffffffffffffffffffffffffff718e718e718e718e718e718e718e718e718e718e718e718e718e718e718e718effffffff","Ь":"8000800080008000800080008000800080008038800480028001800180018001800180028004fff0e000e000e000e000e000e000e000e000ffc0fff8fffee00ee007e007e007e007e00fe01efffcfff0e000e000e000e000e000e000e000e000ffe0fffce07ee00ee00fe007e007e007e00fe03efffcfff0f000f000f000f000f000f000f000f000ffe0fffcfffef03ff01ff00ff00ff01ff03efffefffcffe0f000f000f000f000f000f000f000f000fff8fffcfffef01ff00ff00ff00ff00ff03ffffefffcfff0f000f000f000f000f000f000f000fff0fffcfffefffef01ff00ff00ff00ff01ff07ffffefffcfff0f800f800f800f800f800f800f800f800fff0fffcfffef83ff81ff81ff81ff81ff83ffffefffcffe0f800f800f800f800f800f800f800f800fff8fffcfffefffff81ff81ff81ff81ffffffffefffcfff0f800f800f800f800f800f800ffc0fff8fffcfffef87ff83ff81ff81ff83ff87ffffefffcfff8ffe0f800f800fc00fc00f800f800fde0fff8fffefffefffff83ff81ff81ff81ffffffffffffefffcfff0fe00fe00fe00fe00fe00fe00fffefffffffffffffffffe7ffe7ffe7ffe7ffffffffffffffffffffeff00ff003c003c003c003c003c003c003fe03ffc3c3e3c1e3c1f3c1f3c1f3c1f3c1f3c3efffcfff0ff801c001c001c001c001c001c001c001c001ff81c3c1c0e1c071c071c071c071c071c0e1c3cfff0","Э":"07e010102000400400028000000100010001000100010001000100018000000240042000101007e007e01ff03ffc7ffc7ffef83ef81f001f03ff03ff03ff03ff001ff81ff83e7ffe7ffc3ffc1ff007e007e01ff83ffc7c7c781ef01ef00f000f07ff07ff07ff000f000ff00ff01e781e7c7c3ffc1ff807e00fc07ff0f078e03cc03ec01e001f001f001f0fff0fff001f001f001fc01ee03e603c70783ff00fc00fe01ff83ffc7c7e701e700e000f000f03ff03ff03ff000f000f200ff00ef01e7c7c3ffc1ff807e00fe03ff8783c701ce00e000600070007000307ff07ff0003000700074006e00e701c3c7c1ff007e01fc07ff0f078801c000e000e0007000700071fff1fff000700070007000e000e801cf0787ff01fc01fc07ff0fff878fc203e001e001e000f1fff1fff1fff000f000f001f001e603ef8fcfff83ff00fc03f80fff0fff8fffcc07e003e003f001f3fff3fff3fff3fff001f003f003ec07efffcfff8fff03f803fc0f078c01cc00e800e000600070007000707ff0007000700070007000e800e801cc018f0703fc07f80fff0fff8f3fc807e003e003f003f7fff7fff7fff7fff003f003f003e807ef3fcfff8fff07f807ffe7fff7fff7fff7fff003f003f3fff7fff7fff3fff3e3f003f003f003fffffffffffffffff7ffefffeffffffffffff7fff007f007f0fff0fff0fff0fff0fff007f007f007ffffffffffffffffffffe","Я":"03ff0fff1fff1e0f3c0f3c0f3c0f3c0f1f0f1fff07ff07ff0f8f0f0f1f0f1e0f3e0f7c0f780ff80f07ff0f0c1c0c180c380c380c380c180c180c0e0c07fc070c060c0e0c0c0c1c0c1c0c380c380cf07f07ff1801200120014001400140010001200110010c0102010401080108011001200120014001800107ff1fff3c077807700770077007700778073fff0fff03ff07070f070e071c073c0738077007f00707ff1fff3fff3f0f3c0f780f780f780f3c0f3fff1fff1fff07ff07cf0f8f0f0f1f0f3e0f7c0ff80f07ff1fff3fff7e0f7c0f780f780f7c0f3e0f3fff1fff07ff0f8f0f0f1f0f1e0f3e0f7c0f7c0ff80f07ff1fff3fff7fff7c1f7c1f7c1f7c1f3e1f3fff1fff07ff0f9f0f9f1f1f1f1f3e1f7e1f7c1ff81f07ff1fff3fff7fff7f1f7c1f7c1f7c1f7e1f7fff3fff3fff0fff1f9f1f1f3f1f3e1f7e1f7c1ffc1f0fff1fff3c3c3c3c383c383c383c3c3c3c3c1ffc07fc0f3c0f3c0e3c1e3c1e3c3c3c3c3cfe7ffe7f0fff1fff3fff7c0f780f780f780f780f780f3fff1fff0fff0f0f0f0f1e0f1c0f3c0f780f780ff00f0fff3fff38077007600760076007700770073e071fff07ff06070e071c071c07380730077007e0070fff3fff7fff7ffffe1ffc1ff81ff81ffe1f7fff3fff1fff1fff1f1f3f1f7e1f7e1ffc1ffc1f781f7ffffffffffffffffffffe7ffe7ffe7ffe7fffffffff7fff3fff3fff7f7f7f7ffe7ffe7ffe7ffe7f","N":"780ffc1ffe1ffe1fff1fff1fff9fff9fffdffbfffbff79fff9fff8fff8fff87ff87ff83f783f781e8001c001a00180019001880184018001820181018081804180018021801180098001800580038001e003f003f803d803dc03ce03ce03c703c303c383c1c3c0c3c0e3c063c073c03bc01bc01fc00fc00fe007f007f807f807fc07fe07ff07ef07e787e3c7e3c7e1e7e0f7e0ffe07fe03fe01fe01fe00fe007f007f807f807fc07fc07ee07e607e707e387e387e1c7e1c7e0e7e067e077e03fe03fe01fe01fe00ff00ff80ffc0ffc0ffe0ffe0fff0ff70ff78ff3cff1cff1eff0eff0fff07ff07ff03ff01ff01ff00ff807f807fc07fc07fe07ee07ef07e707e787e3c7e3c7e1e7e1e7e0f7e0f7e07fe03fe03fe01fe01ff80ff80ffc0ffc0ffe0fff0fff0fff8ff78ff7cff3eff1eff1fff0fff0fff07ff03ff03ff01ff01ff80ffc0ffc0ffe0ffe0fff0ff70ff78ff38ff38ff1cff1cff1eff0eff0fff07ff07ff03ff03ff01ff80ffc0ffc0ffe0ffe0fff0fff0ff78ff78ff3cff3cff1eff1eff0fff0fff07ff07ff03ff03ff01ff81f3c043c042e042604270423042384218421c420c420e420742074203c203c201c200c200cf804f81ff81f3c043c043e043f042f042f84278427c423e421e421f420f420fc207c203c203cf81cf81cf81ffc1ffc1ffe1ffe1fff1fff1fff9fffdffbdffbdffbfff9fff8fff8fff87ff87ff83ff83ff81ffe3fff3fff3fff3fffbfffbfffbfffffffdffffffffffbfffbfffdfffdfffdfffcfffcfffcfffc7f","R":"ffc030f0303830383018301830183038303030703fc030c030e030603070303030383018301cfe0fffc0fff0e0f0e038e038e038e038e038e078fff0ffc0ffe0e070e038e038e01ce01ce00ee00ee007ffc0fff0fff8f07cf03cf03cf03cf03cf07cfff8fff0ffc0f3e0f1f0f0f0f0f8f07cf03cf03ef01fffc0fff0fff8f0fcf07cf03cf03cf07cf0f8fff8ffc0ffe0f1f0f0f0f0f8f07cf07cf03ef01ef01fffe08018800480048002800280028000800480088030804080208010801080088004800480028001ffe0fff03c783c3c3c3c3c3c3c3c3c383c783ff03fe03cf03cf03c783c783c783c3c3c3cff1fff1fffe0fff0fff8fff8f87cf87cf87cf878f8f8fff0ffe0fff0f9f8f8f8f87cf87cf83cf83ef83ef81fffe0fff8fffcfffef8fef83ef83ef83ef87efffefffcfffcfff0f9f8f8f8f8fcf87cf87ef83ef83ffff0fff8fffcf03ef01ef01ef01ef01ef01efffcfff8fff0f0f0f0f0f078f038f03cf01ef01ef00ffff0fffce01ce00ee006e006e006e00ee00ee07cfff8ffe0e060e070e038e038e01ce00ce00ee007fff0fffcfffefffef83ff81ff81ff81ff83efffefffcfff8fbf0f9f0f9f8f8f8f8fcf87ef83ef83ffff0fffcfffefffef87ff83ff81ff81ff87ffffefffcfff8fff8f8f8f8fcf87ef87ef83ff83ff81efff8fffcfffef03ef01ff00ff00ff01ef03efffcfff8fffcf03ef01ef01ef01ef01ef01ef01ef01ffffefffefffffffffffffe7ffe7ffe7ffe7ffffffffffffefffcfffcfefefefefe7ffe7ffe7ffe7f","U":"781ffc1ffc1ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ffc3fff7f7ffe3ffc1ff80fe0800180018001800180018001800180018001800180018001800180018001800140022004100807e0e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e006700e3c3c1ff807e0e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007700e3c3c1ff807f0f00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00f781e7e7e3ffc1ff807e0f00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff81e7c3e3ffc1ff80fe0f00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff81f7e7e7ffe1ff807e0f81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81f7c3e7ffe3ffc1ff80fe0f81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81f7e7e7ffe3ffc1ff807e0f81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81f7ffe7ffe3ffc0ff0f81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ffc3f7ffe7ffe3ffc1ff807e0fc1f30043004300430043004300430043004300430043004300430043004300c38081c180ff007e0fe1ffe1f3c043c043c043c043c043c043c043c043c043c043c043c043c043c0c3c0c1e180ff007e0fe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7fffffffffffffffff7fff","W":"80018181818100000000000042424242024000000000200424240420000000001008181808100810c183c183c183418243c263c663c66246624622442244366c366c342c1428142814281c381c381818c183c183c18343c243c263c662466246624622442664366c342c342c342c342c1c381c381c381818e007e007f00ff00f700e73ce73ce73ce73ce73ce77ee77ee7e6e3e6c3e6c3e7c3e7c3c3c3c3c3c3ce183e187e18761c663c663c673c673ce734e366c366c366c366c3e6c3c3c1c381c381c381c381c38e187e187e3c763c663c663c673ce73ce324e366c366c366c366c3e6c1e781e381c381c381c381c38e187e3c7e3c763c663c663c663c663c6726e766e366c366c366c366c366c366c3c3c1c381c381c38e187e3c7e3c7e3c763c663c673ce73ce77ee766e766e366c366c3e7c3e7c3e7c3c3c3c3c3c3c1c38e187f3c7f3cff3cff3ce73ce73ce73ee77ee77ee776e3e6c3e6c3e7c3e7c3e7c3e7c1e781e381c38e3c7e3c7e3c7e3c663c673ce73ce77ee77ee77ee76ec366c366c366c3e7c3e7c3e7c3c781c381c38e3c7f3cff3cf73ce73ce73ce73ce73ce77ee77ee3ffc3ffc3e7c3e7c3e7c3e7c3e7c1e781e781c38f00f608260826082208421c431c431c431c4124012681a681a681a280c200c300c300c3008100000f8c7f8c771c271c271e031e439e439e438e43a643a641a781a781e781e781c381c380c300c300c30fbdffbdffbdffbdffbdfffffffffffff7ffe7ffe7ffe7ffe7ffe7ffe7ffe7e7e7e7e7e7e7e7e7e7e","Y":"80014002200400001008081004000420024001800000000000000000000000000000000000000000e0076006700e381c18181c380c300e70066003c003c0018001800180018001800180018001800180e007700e300c381c1c380c300e7007e007e003c00180018001800180018001800180018001800180f00f781e781e3c3c3c3c1c381e780e700ff007e007e003c003c003c003c003c003c003c003c003c0f00f781e781e3c3c3c3c1e781e780ff00ff007e003c003c003c003c003c003c003c003c003c003c0f00f781e781e3c3c3c3c1e781e780ff00ff007e007e003c003c003c003c003c003c003c003c003c0f80cfc1ffc3f7e3e3e7c3f781ff80ff00ff007e007c003c003c003c003c003c003c003c003c003c0f81f781e781e3c3c3c3c1e781e780f700ff007f007e003e003c003c003c003c003c003c003c003c0f81f781e7c3e3c3c3e3c3e7c1e781ff80ff00ff007e007e003c003c003c003c003c003c003c003c0f81f781e7c3e3c3c3e7c1e781ff80ff00ff007e007e003c003c003c003c003c003c003c003c003c0f81f7c3e7c3e3c3c3e7c1e7c1f781ff80ff00ff007e007e003c003c003c003c003c003c003c003c0fc1f3804380c1c081c180c100e1006200720034003c001c0018001800180018001800180018007f0fc3ffe7ffe7ffe7f7e7e7e7e3ffc3ffc3ffc1ff81ff80ff00ff00ff007e007e007e007e007e007e0ff1fff1f3c043e0c1e081f180f100fb007a007e003c003c003c003c003c003c003c003c00ff00ff0"},"s":{"А":"01800180018003c003c007e007e007e00ff00ff00ff01ff81ff820042004000040024002000080010180038003c003c003c007c007e007e00fe00ff00ff00ff01ff01038101810182018201c200cf83f018003c003c003c007c007e007e00fe00ff00ff00ff01ff81ff81ff83078203c203c603cf07ff07f018003c003c003c007e007e007e00ff00ff00ff01ff81ff81ff83ffc300c300c600660066006c00303c003c003c007e007e007e00ff00ff00ff01ff81ff81ff83ffc3ffc3ffc700e700e6006e007e00703c003c007e007e007e007e00ff00ff00ff01ff81ff81ff83ffc3ffc3ffc781e700e700ef00ff00f03c003c007e007e007e00ff00ff00ff00ff81ff81ff81ff83ffc3ffc3ffc7ffe781e700ef00ff00f03c003c007e007e007e00ff00ff00ff01ff81ff81ff81ff83ffc3ffc3ffc781e700e700ef00ff00f03c007e007e007e00ff00ff00ff00ff01ff81ff81ff83ffc3ffc3ffc3ffc7ffe781e781ef00ff00f03c007e007e007e00ff00ff00ff00ff01ff81ff81ff83ffc3ffc3ffc3ffc7ffe781e781ef01ff00f03c007e007e00fe00ff00ff01ff01ff01ff81ff83ffc3ffc3ffc7ffc7ffe7ffe7fdff81ff81ff80c07e007e007e007e00ff00ff00ff01ff81ff81ff81ff83ffc3ffc3ffc3ffc781e781e781ef00ff00f07e007e00fe00ff00ff00ff01ff01ff81ff81ff83ffc3ffc3ffc3ffc7ffe7ffe783e781ef81ff81f1ff81ff83ffc3ffc3ffc3ffc3ffc3ffc7ffe7ffe7ffe7ffe7ffe7ffefffffffffe7ffc3ffc3ffc3f","Б":"fff8fff8fff8f000f000f000f000f000fff8fffcfffefffffffffffffffffffffffffffefffcfff0fffc80008000800080008000800080008000fff0fffcfffefffffffffffffffffffffffefffcfff0fffcfffce000e000e000e000e000e000ffc0fff8fffefffefffffffffffffffffffffffefffcfff0fffcfffce000e000e000e000e000e000ffe0fffcfffefffefffffffffffffffffffffffefffcfff0fffcfffcfffcf000f000f000f000ffe0fff8fffcfffefffffffffffffffffffffffefffefffcfff0fffcfffcfffcfffcf800f800f800f800fff8fffcfffefffffffffffffffffffffffefffefffcfff0fffe1c0e1c061c061c021c001c001c001c001ff01ffc1ffe1fff1fff1fff1fff1fff1ffe1ffcfff0fffefffe3c023c023c023c003c003c003fc03ff83ffe3ffe3fff3fff3fff3fff3fff3ffefffcfff0fffefffefffef800f800f800f800f800ffe0fffcfffefffffffffffffffffffffffefffefffcffe0fffefffefffef800f800f800f800fe00fff8fffcfffefffffffffffffffffffffffefffefffcffe0fffefffefffefffef800f800f800f800fff8fffcfffefffffffffffffffffffffffffffefffcfff0fffefffffffffffffc7ef800ffe0fffcfffefffefffffffffffffffffffffffffffffffefffcfff0fffffffffffffffefffefe00fe00fffefffffffffffffffffffffffffffffffffffffffffffffffe","В":"ffe0fff8fffcfffefffefffefffefffcfff8ffe0fffcfffefffffffffffffffffffffffefffcfff0ffe0fff8fffcfffefffefffefffefffcfffcfff0fff8fffefffefffffffffffffffffffefffcfff0fff03ffc3ffc3ffe3ffe3ffe3ffc3ffc3ff83ff03ffc3ffe3fff3fff3fff3fff3fff3ffe3ffcfff0fff0fff8fffcfffefffefffefffefffcfff8fff0fffcfffefffffffffffffffffffffffefffcfff0fff0fffc3ffe3ffe3ffe3ffe3ffe3ffc3ff83ff83ffe3ffe3fff3fff3fff3fff3fff3ffefffcfff0fff0fffcfffcfffefffefffefffefffcfffcfff0fffcfffefffffffffffffffffffffffefffcfff0fff0fffcfffcfffefffefffefffefffefff8fff0fffcfffefffffffffffffffffffffffefffcfff0fff0fffcfffefffefffefffefffefffcfff8ffe0fffcfffefffffffffffffffffffffffefffcfff0fff0fffcfffefffefffefffefffefffefffcfff0fffcfffefffffffffffffffffffefffefffcfff0fff0fffcfffefffefffefffefffefffefffcfff0fffefffffffffffffffffffffffefffefffc7ff0fff0fffcfffefffefffefffefffefffefffcfff8fffcfffefffffffffffffffffffffffefffcfff0fff0fffcfffefffefffefffefffefffefffcfff8fffefffefffffffffffffffffffffffefffcfff0fff0fffcfffefffefffffffffffefffefffcfff8fffcfffefffffffffffffffffffffffefffcfff8fffefffffffffffffffffffffffffffffffffff8fffefffffffffffffffffffffffffffffffffffe","Д":"07fc07fc07fc07fc07fc0ffc0ffc0ffc0ffc0ffc1ffc1ffc1ffc3ffcffffffffc003c003c003c00307fc07fc07fc0ffc0ffc0ffc0ffc0ffc1ffc1ffc1ffc3ffc3ffcffffffffffffe007e007e007e0070ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc1ffc1ffc1ffcffffffffffffe007e007e0070ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc1ffc1ffc1ffc1ffc3ffc3ffc80018001800180010ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc1ffc1ffc1ffc1ffc3ffc7ffcffffc003c003c003c0030ffc0ffc0ffc0ffc0ffc0ffc0ffc0ffc1ffc1ffc1ffc1ffc1ffc3ffcffffffffe007e007e007e0070ffc0ffc0ffc0ffc0ffc1ffc1ffc1ffc1ffc1ffc1ffc3ffc3ffcfffffffffffff00ff00ff00ff00f0ffe0ffe0ffe0ffe1ffe1ffe1ffe1ffe1ffe1ffe3ffe3ffe3ffe3ffe3ffeffffffffffffffffffff1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc3ffc3ffcffffffffffffe007e007e007e0071fff07fc07fc07fc07fc07fc07fc07fc0ffc0ffc0ffc1ffc1ffc3ffcffffc003c003c003800180013ffc3ffc3ffc3ffc3ffc3ffc3ffc3ffc3ffc3ffc3ffc3ffc3ffc3ffcfffffffff00ff00ff00ff00f3fff1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc1ffc3ffcffffc0038001800180017ffc7ffe7ffe7ffe1ffe1ffe1ffe1ffe1ffe1ffe1ffe1ffe3ffefffffffffffff83ff00ff00f4006","Е":"7ffefffefffefffefffefc00fc00fffcfffefffefffcfc7cfc00fc00fc00ffffffffffffffff7f1efffe180618061802180218001800181018101ff0181018101810180018001801180118031803fffffffefffee000e000e000e000e000e000e000fffefffee000e000e000e000e000e000e000fffffffffffefffefffef000f000f000f000f000fffefffefffef000f000f000f000f000f000ffffffffffffffff800080008000800080008000800080008000800080008000800080008000800080008000ffffffffffff3e033e033e033e003e183e183ff83ff83e183e183e183e003e003e033e033e03ffffffffffffffffe000e000e000e000e000e000fffefffee000e000e000e000e000e000e000e000fffffffffffffffffffff800f800f800f800f800fffcfffcfffcf800f800f800f800f800f800fffffffffffffffffffffffff800f800f800f800f800fffefffefffef800f800f800f800f800f800fffffffffffffffffffffffffffffc00fc00fc00fc00fffefffefffefffefc00fc00fc00fc00fffffffffffffffffffffffffffffffffffefe00fe00fffefffefffefffefffefe00fe00fe00ffffffffffffffffffff","Ж":"0180f18f738e799e399c3dbc1db81db81ff81ff81ff83ffc3bdc3bdc799e718e718ef3cfe3c7e18740020000200400000000100800000810000007e00420081000001008000020040000400200008001418261862184318c1188199809900db00ff00ff01bd81bd81188318c318c2184618641824182c183418261866186318c318c1188199809900db00ff00ff0199819981188318c318c618661866186c1836186718e318c399c19981db80db00ff007e007e007e00ff00ff01db81db8399c399c718e718ee1876186718e318c399c399c1db81db80db00ff01ff81ff81ff83bdc3bdc399c718e718e718ee187e1876186718e718e318c399c399c19981db80ff00ff01ff81db81998399c399c318c718e718e6186e1876187718e718e718e318c399c399c19981ff80ff01ff8399c399c399c318c718e718e6186e187e18773ce73ce2184118811880990099005a00db00ff00ff01ff819981998399c399c318c718efbdffbdff18f718e718e718e399c399c399c19981ff81ff81ff81ffc3ffc399c399c799e718e718ef18ff18ff3cf21842184118811880990099005a005a00ff00ff00990199819981188318c318c21846186e3c7f3cf73ce7bde7bde3bdc3ffc1ff81ff81ff81ff81ff83ffc3ffc3bdc3bdc7bde73ce73cef3cfe3c7f3cffbdffbdf7bde7bde7bde7bde7ffe3ffc3ffc3ffc7ffe7bde7bde7bdefbdffbdffbdff3cff3cf","З":"07e01008200440024002000200020004000801e000180004000200010001800180014002300c0ff007e01ff83ffc7ffe7c7efc3e003e007e03fc03f003fc03fe003f003ff83ffe7f7ffe7ffe1ffc07e007f01ffc3c1e700e700e0006000e000e007c03e003fc000e000700072007e007700e3c1e1ffc07f007f01ffc3ffe7c3e781e780e001e001e01fc01f001fc007e001f100ff00ff80f7c3f3ffe1ffc07f00fe03ff87ffc7c3e781ef00e001e001e03fe03fc03fe003f000f000ff00ff80f7c3e7ffe3ffc0ff00fe03ff87ffe383e001e001e001e003e07fc07f807fc003e001f000f000f701f7c3efffe3ff80fe03fe0787c601e601e001e001e001e003c00780fc0007c001e000f000f000f800fc00fc01ef07c7fe03fe07ffc7ffe707e003e001e003e007c0ff80ff00ffc003e001f001f001f001ff07ffffefffc3fe03fe0fff8f03e000e000e000e000e001e0ff80ff0007c000e0007000700070007800ef03efff83fe03fe0fffcfffef8fe003e003e003e007e1ffc1ff81ffc00fe003f001f001f803ff0fffffefffc3fe03fe0fffcfffef8fe003f003e003e007e1ffc1ff81ffc00fe003f001f001f803ff0fffffefffc3fe03ff07ffc607e603e403e003e003e007c0ff80ff8007c003e001f001f001f001fe03f703e3ffc0ff03ffe3fff3fff3fff3fff001f001f07ff07fe07fe07ff001f003f703ff87efffe7ffc3ff81ff00fc0fffeffffffffffff7fff007f007f0fff0ffe0ff80ffe0fff007f007f007ffffffffffffffffffffe","И":"80018003800580018009801180218001804180818101820180018401880190018001a001c0018001c007c00fc01fc01bc03bc073c073c0e3c0c3c1c3c383c303c703ce03ce03dc03d803f803f003f003e00fe01fe01fe03fe03fe077e067e0e7e1c7e1c7e387e387e707e607ee07fc07fc07f807f807f007e01fe01fe03fe03fe07fe077e0f7e0e7e1e7e1c7e387e387e707ef07ee07fe07fc07fc07f807f807f000f83ff87ff87ff8fff8fff9fff9fffbfffbdfffdfffdeff9fff9fff1ffe1ffe1ffc1ffc1e781ef00ff01ff01ff03ff03ff07ff0fff0eff1cff1cff38ff38ff70fff0ffe0ffc0ffc0ff80ff80ff00ff00ff01ff03ff03ff07ff07ff0fff0eff1eff3cff38ff78ff70fff0ffe0ffe0ffc0ff80ff80ff00ff01ff03ff03ff07ff07ff0fff0eff1eff1cff1cff38ff38ff78ff70fff0ffe0ffe0ffc0ffc0ff80ff01ff03ff03ff07ff07ff0fff0fff1eff1eff3cff3cff78ff78fff0fff0ffe0ffe0ffc0ffc0ff80ff81ff83ff83ff87ff87ff8fff8fff9fffbfffbdffbdfffdfff9fff1fff1ffe1ffe1ffc1ffc1ff81ffc3f300c301c301c303c302c304c304c308c308c310c310c320c360c340c3c0c380c380c300cfc3ffe7ffe7f381c383c383c387c387c38fc38dc399c3b9c3b1c3f1c3e1c3c1c3c1c381c381cfe7ffe7ffe7ffe7ffe7ffe7ffcfffcfffdfffdffffffffffffffffffffbfffbfff3fff3ffe3ffe7ffe7ffe7f","К":"800280048008801080208040808081008200fc0082008100808080408020801080088004800280018002800480088010802080808100820084008c00a200c10080808040802080108008800480028001e00ee01ce038e070e0e0e1c0e380e700ef00ff80f9c0f9c0f0e0e070e070e038e01ce01ce00ee007e00ee01ce038e078e070e0e0e1c0e380e780ff00fb80e1c0e1e0e0e0e070e078e038e01ce01ee00fe01ce038e038e070e0e0e1c0e380e700ee00fe00ff00f380e1c0e0e0e0e0e070e038e01ce00ee00fe01ee03ce078e0f0e1c0e380e700ee00fc00f800fc00ee00e700e380e1c0e0e0e070e038e01ce00ef01ef03cf078f0f0f1f0f1e0f3c0f780ff00ff80ffc0fbc0f1e0f1f0f0f0f078f07cf03cf01ef01ff01ef03cf07cf078f0f0f1f0f1e0f3c0ff80ff80ffc0f3e0f1e0f0f0f0f8f078f07cf03cf01ef01ff01ef03cf07cf0f8f1f0f3e0f7c0f780ff80ffc0ffc0ffe0f9f0f0f0f0f8f078f07cf03ef03ef01ff01ef03ef03cf07cf078f0f0f0f0f1e0ffe0ffc0ffe0f1f0f0f0f0f8f078f07cf03cf03ef01ef01ff03ef03cf078f0f0f1e0f3e0f3c0f780ff00ff80ff80fbc0f3e0f1e0f0f0f078f07cf03cf01ef01ff03ef03cf07cf0f8f1f0f3e0f3c0f7c0ff80ffc0ffe0ffe0fdf0f8f0f0f8f078f07cf03ef03ef01ff03ef03ef07cf078f0f8f1f0f1e0f3e0ffc0ff80ffc0f3e0f1f0f1f0f0f8f078f07cf03ef03ef01ff03ef07cf078f0f0f1e0f3c0f780ff00fe00fc00fe00ff00ff80f7c0f3e0f1f0f0f8f07cf03ef01ff03ef07cf0f8f1f0f1e0f3e0f7c0ff80ff00fe00ff00ff80f7c0f7e0f3e0f1f0f0f8f07cf07ef03ff03ef07ef07cf0f8f1f0f1f0f3e0f7c0f7c0ff80ff80f7c0f7e0f3e0f1f0f1f8f0f8f07cf03ef03ff03ef87ff8fef8fcf9f8f3f0f3e0ffc0ffc0ffe0fff0fff0fcf8f8f8f8fcf87cf87ef83ef83ff81ff83ef83ef87cf8fcf8f8f9f0f9f0fbe0ffe0ffc0ffc0ffe0fbf0f9f0f8f8f8f8f87cf87ef83ef83ff83ef87ef87cf8f8f9f8f9f0fbe0ffe0ffc0ffc0ffe0ffe0fdf0fdf0f8f8f8fcf87cf87ef83ef83ffc3e301830303020304030c031803100330037803d8039c030e030e0307030303038301c301cfc0ffe3e301830103030306030c0308031803380378035c039c030e030e0307030703038301c301cfe0ffe3efe3e381838303860384038c039803b803bc03fc03de039f038f038f83878383c383cfe7ffe7ffe3efe3e38303820386038c039803b003b003f803fc03bc039e039f038f038783878383cfe3ffe1ffe7efe7efe7efe7efefefefcfefcfffcfff8fff8fff8fffcfefcfefefefefefefe7ffe7ffe7ffe7f","Л":"07ff000100010001000108010801080108010801080108010801000100010001100110012001c00107ff07ff06070607060706070607060706070e070e070e070e070e070c071c071c077807f007c00707ff07ff070706070607060706070e070e070e070e070c070c071c071c071c0718073807f007e00707ff07ff07ff070f070f070f0f0f0f0f0f0f0f0f0f0f0e0f0e0f0e0f1e0f1e0f3c0ffc0ff80ff00f0fff0fff0fff0e0f0e0f0e0f1e0f1e0f1e0f1e0f1e0f1c0f1c0f3c0f3c0f3c0ff80ff80ff00fe00f0fff0fff0fff0fff0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f1f0f1f0f3e0ffe0ffc0ff80fe00f0fff0fff1fff1fff1fff1fbf3fbf3f3f3f3f3f3f3f3f7f3f7f3f7e3f7e3ffe3ffe3ffe3ffe3ffc3f1fff060c060c040c040c040c040c040c040c040c040c040c0c0c0c0c080c080c980c980cf00ce07f1fff1fff043c043c043c043c043c043c043c043c043c043c043c043c0c3c0c3c883cc83cf87f707f1fff1fff1fff1f0f1f0f1f0f1f0f1f0f1f0f1f0f1f0f1e0f1e0f1e0f1e0f1e0ffe0ffc0ffc0ff00f1fff1fff1fff1fff1f1f1f1f1f1f1e1f1e1f1e1f1e1f1e1f1e1f3e1f3e1f7c1ffc1ffc1ff81fe01f3fff3fff3fff3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f3c0f780ff80ff80ff00fc00f7ffe7fff7fff7fff7fff1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1fff1fff1fff1ffe1ffc06","Н":"800180018001800180018001800180018001ffff8001800180018001800180018001800180018001e007e007e007e007e007e007e007e007ffffffffe007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007ffffffffffffe007e007e007e007e007e007e007e007e007f00ff00ff00ff00ff00ff00ff00ff00ff00ffffffffff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ffffffffffffff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ffffffffffffffffff00ff00ff00ff00ff00ff00ff00ff00ff00ff81ff81ff81ff81ff81ff81ff81ff81ffffffffffffff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ffffffffffffffffff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ffffffffffffffffffffff81ff81ff81ff81ff81ff81ff81ff81efc3f300c300c300c300c300c300c300c300c3ffc300c300c300c300c300c300c300c300c300cfc3ffe7ffe7f381c381c381c381c381c381c3ffc3ffc381c381c381c381c381c381c381c381cfe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffffffffffffffffffffffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7f","О":"07c00ff81ffc3ffc7ffe7ffeffffffffffffffffffffffffffffffff7ffe7ffe3ffc3ff81ff007e007e00ff01ff83ffc7ffe7ffeffffffffffffffffffffffffffffffff7ffe7ffe3ffc1ff80ff007e007e00ff01ffc3ffc7ffe7ffeffffffffffffffffffffffffffffffff7ffe7ffe3ffc3ffc0ff007e007e00ff03ffc3ffc7ffe7ffeffffffffffffffffffffffffffffffff7ffe7ffe3ffc3ffc0ff007e007e01ff83ffc3ffc7ffe7ffeffffffffffffffffffffffffffffffff7ffe7ffe3ffc3ffc1ff807e007e01ff83ffc7ffe7ffe7ffeffffffffffffffffffffffffffffffff7ffe7ffe7ffe3ffc1ff807e07ffeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7ffe","У":"80014000400200002004000010080008081000100420002002000040010000800000010000003c00e0077006700e380c381c1c180c380e3006300760036003c001c001c001800380030046007e007c00e007700e700e300c381c381c1c381c380e700e70066007e007e003c003c00380038007003f003e00f000f81f7c1f7c1e3e3e3e3c1e7c1f780f780ff007e007e007c007c00f800f801f001f003e003e00f00f701e781e383c3c3c3c3c1e781e780ef00ff007e007e007e003c003c0078007800f000f001f00f00f780e781e3c1e3c1c1e3c1e380f780f7007f003f003e001e001c003c003803f803f007f003c00f00f780e781e3c1e3c3c1e3c1e380e780f78077007f003e003e001e001c003c007801f801f001e00f00f781e781e3c3e3c3c1e3c1f780f780ff807f007f003e003e003c003c003c00f803f803f003e00f81f781e781e7c3e3c3c3e7c1e781e781ff80ff00ff007f007e007e003c003c01fc01f801f801e00f81f7c3e7c3e3e3e3e7c3e7c1f781ff80ff80ff007f007f007e003e003c01fc01fc01f801f001e00fc1f380438041c0c1c080c180e1006100720032003e001c001c0018000800180210033003e001c00fc3ffe3ffe3ffe7f7e7e7e7e3f7e3f7c1ffc1ffc1ff80ff80ff807f007f007f007e007e007e007e0fe0ffe0f3c043c0c3e0c1e081e180f100f300fb007a007e003c003c003c00180218021003f001e00","Ф":"0000000003c01ff83ffc7ffe7ffeffffffffffffffffffffffff7ffe7ffe3ffc1ff803c0000000000180018001801ff83ffc7ffeffffffffffffffffffffffffffff7ffe7ffe3ffc0ff00180018001800180018003c03ffc7ffe7ffeffffffffffffffffffffffffffffffff7ffe7ffe1ff80180018001800180018007e01ff83ffc7ffe7ffeffffffffffffffffffffffff7ffe7ffe3ffc1ff807e001800180018001800ff01ffc3ffc7ffeffffffffffffffffffffffffffff7ffe7ffe3ffc1ff803c001800180018001800ff03ffc7ffe7ffeffffffffffffffffffffffffffff7ffe7ffe3ffc1ff8018001800180038003c007c01ff83ffc3ffe7ffe7ffffffffffffffffffffffe7ffe7ffc3ffc1ff007e003c0038003c003c007e01ff83ffc7ffe7ffeffffffffffffffffffffffff7ffe7ffe3ffc1ff807e003c003c003c003c00ff03ffc7ffe7ffeffffffffffffffffffffffffffff7ffe7ffe3ffc1ff803c003c003c003c003c0ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7ffe03c003c003c007e01ff83ffc7ffe7ffe7ffeffffffffffffffffffffffff7ffe7ffe3ffc1ff80ff003c003c007e0018001801ff83ffc7ffe7ffeffffffffffffffffffffffff7ffe7ffe3ffc0ff00180018007e007e007e003c01ff83ffc7ffe7ffeffffffffffffffffffffffff7ffe7ffe3ffc0ff003c007e007e0","Х":"000040022004100800000810042002400000018001800240000004200810100800002004400280016006700e381c18181c380e70066007e003c0018003c007e006600e700c381818381c300c700ee0077006380e381c1c180c380e70077003e003c001c003c007e006600e701c381c18381c300c700ee007780e781e3c3c3c3c1e780e780ff007e007e003c007e007e00ff00e781e781c3c3c3c781e781ef00f781c7c3e7e3e3e7c3e7c1f780ff00ff007e007e00fe00ff01ff81f783e7c3e7c7c3efc3ef81f781f7c3e7c3e3e7c3e7c1f781ff80ff00ff007e003e007e007e00ff00ff81ff83e7c3e7c7c3e7c3ef81f7e3e18081c180c100e200660074003c00380018003c002c006e004600c7008381038301c201cf83ff80f781e3c1c3c3c1e381e780f700ff007e007e007e00ff00ff01ef81e783c7c3c3c783e781ef01ff81e781e3c3c3c3c1e781e780ff00fe007e003c003c007e00ff00ff01e781e783c3c7c3e781ef81ff81f781e3c3c3c3c1e781e780ff00ff007e007e007e007e00ff00ff01e783e7c3c3c7c3e781ef81ff81f781e3c3c3c3c1e781ef80ff007e007e003c003c007e00ff00ff01e781e783c3c7c3e781ef00ff81f7c3e7c3c3e7c1e781ff80ff00ff007e007e007e007e00ff00ff01ef81e783e7c7c3e7c3ef81ffe7ffe7ffe7f7e7e7e7e7e7e3ffc3ffc3ffc1ff83ffc3ffc3ffc7ffe7e7e7e7efe7ffe7ffe7ffc3fff3eff3e3c183e101e301f200f600fc007c007c003c003e007f004f00cf80878187c103cfcfffcff","Ц":"80048004800480048004800480048004800480048004800480048004800480040001000100010001c00cc00cc00cc00cc00cc00cc00cc00cc00cc00cc00cc00cc00cc00cffffffff0003000300030003c01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cc01cffff0003000300030003e038e038e038e038e038e038e038e038e038e038e038e038e038e038ffffffffffff000700070007f038f038f038f038f038f038f038f038f038f038f038f038f038ffffffffffff0007000700070007f03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cffffffff0007000700070007f03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cffffffff000f000f000f000ff03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cffffffffffff0007000700070007f03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cf03cffffffffffff000f000f000f000ff03cf87cf87cf83cf83cf83cf83cf03cf03cf03cf03cf07cffffffffffffffff000f000f000f000ffc3f300c300c300c300c300c300c300c300c300c300c300c300c300cffff00030003000300010001fcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfcfffffffffffffffffffffe7f383c383c383c383c383c383c383c383c383c383c383c383c383c383cffff0003000100010001","Ч":"701ef81ff81ff81ff81ff81ff81ffc1ffe3f7fff7fff3fff0fff001f001f001f001f001f001f001e8001800180018001800180018001800180014003300d07c100010001000100010001000100010001e007e007e007e007e007e007e007e00770077c073fff0fff00070007000700070007000700070007e007e007e007e007e007e007e007e007e007e007f0077fff3fff0787000700070007000700070007f00ff00ff00ff00ff00ff00ff00ff00ff00ff80f7fff7fff3fef000f000f000f000f000f000f000ff00ff00ff00ff00ff00ff00ff00ff00ff00ff80fffff7fff3fff0fff000f000f000f000f000f000ff00ff00ff00ff00ff00ff00ff00ff00ff80ffc1f7fff3fff0fcf000f000f000f000f000f000f000ff81ff81ff81ff81ff81ff81ff81ff81ffc1f7fff7fff3fff1fdf001f001f001f001f001f001f001ff81ff81ff81ff81ff81ff81ff81ff81ffc3fffff7fff3fdf001f001f001f001f001f001f001f001ff81ff81ff81ff81ff81ff81ff81ff81fffff7fff7fff3fff001f001f001f001f001f001f001f001ffe7f301c301c301c301c301c301c301c301c381c381c1efc0fdc001c001c001c001c001c001c007ffe7ffe7f381c381c381c381c381c381c3c1c3c1c1ffc07fc001c001c001c001c001c001c007f007ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7fffffffffffffffff7fff007f007f007f007f007f007f007f","Ш":"8001800180018001800180018001800180018001800180018001800180018001800180018001ffffc183c183c183c183c183c183c183c183c183c183c183c183c183c183c183c183c183c183ffffffffe187e187e187e187e187e187e187e187e187e187e187e187e187e187e187e187e187ffffffffffffe187e187e187e187e187e187e187e187e187e187e187e187e187e187e187e187ffffffffffffffffe3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7e3c7ffffffffffffffffe3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cffffffffffffffffffffff3cf618661866186618661866186618661866186618661866186618661866186618661866186fffff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cffffffffffffff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cff3cfffffffffffffffffffffffffffff718e718e718e718e718e718e718e718e718e718e718e718e718e718e718e718effffffff","Ь":"800080008000800080008000800080008000fff8fffcfffefffffffffffffffffffffffefffcfff0e000e000e000e000e000e000e000e000ffc0fff8fffefffefffffffffffffffffffffffefffcfff0e000e000e000e000e000e000e000e000ffe0fffcfffefffefffffffffffffffffffffffefffcfff0f000f000f000f000f000f000f000f000ffe0fffcfffefffffffffffffffffffffffefffefffcffe0f000f000f000f000f000f000f000f000fff8fffcfffefffffffffffffffffffffffffffefffcfff0f000f000f000f000f000f000f000fff0fffcfffefffefffffffffffffffffffffffffffefffcfff0f800f800f800f800f800f800f800f800fff0fffcfffefffffffffffffffffffffffffffefffcffe0f800f800f800f800f800f800f800f800fff8fffcfffefffffffffffffffffffffffffffefffcfff0f800f800f800f800f800f800ffc0fff8fffcfffefffffffffffffffffffffffffffefffcfff8ffe0f800f800fc00fc00f800f800fde0fff8fffefffefffffffffffffffffffffffffffffffefffcfff0fe00fe00fe00fe00fe00fe00fffefffffffffffffffffffffffffffffffffffffffffffffffffffeff00ff003c003c003c003c003c003c003fe03ffc3ffe3ffe3fff3fff3fff3fff3fff3ffefffcfff0ff801c001c001c001c001c001c001c001c001ff81ffc1ffe1fff1fff1fff1fff1fff1ffe1ffcfff0","Э":"07e010102000400400028000000100010001000100010001000100018000000240042000101007e007e01ff03ffc7ffc7ffef83ef81f001f03ff03ff03ff03ff001ff81ff83e7ffe7ffc3ffc1ff007e007e01ff83ffc7c7c781ef01ef00f000f07ff07ff07ff000f000ff00ff01e781e7c7c3ffc1ff807e00fc07ff0f078e03cc03ec01e001f001f001f0fff0fff001f001f001fc01ee03e603c70783ff00fc00fe01ff83ffc7c7e701e700e000f000f03ff03ff03ff000f000f200ff00ef01e7c7c3ffc1ff807e00fe03ff8783c701ce00e000600070007000307ff07ff0003000700074006e00e701c3c7c1ff007e01fc07ff0f078801c000e000e0007000700071fff1fff000700070007000e000e801cf0787ff01fc01fc07ff0fff878fc203e001e001e000f1fff1fff1fff000f000f001f001e603ef8fcfff83ff00fc03f80fff0fff8fffcc07e003e003f001f3fff3fff3fff3fff001f003f003ec07efffcfff8fff03f803fc0f078c01cc00e800e000600070007000707ff0007000700070007000e800e801cc018f0703fc07f80fff0fff8f3fc807e003e003f003f7fff7fff7fff7fff003f003f003e807ef3fcfff8fff07f807ffe7fff7fff7fff7fff003f003f3fff7fff7fff3fff3e3f003f003f003fffffffffffffffff7ffefffeffffffffffff7fff007f007f0fff0fff0fff0fff0fff007f007f007ffffffffffffffffffffe","Я":"03ff0fff1fff1fff3fff3fff3fff3fff1fff1fff07ff07ff0f8f0f0f1f0f1e0f3e0f7c0f780ff80f07ff0ffc1ffc1ffc3ffc3ffc3ffc1ffc1ffc0ffc07fc070c060c0e0c0c0c1c0c1c0c380c380cf07f07ff1fff3fff3fff3fff7fff7fff7fff3fff3fff1fff1fff07ff07cf0f8f0f0f1f0f3e0f7c0ff80f07ff1fff3fff3fff7fff7fff7fff3fff3fff1fff0fff02010401080108011001200120014001800107ff1fff3fff7fff7fff7fff7fff7fff3fff3fff1fff07ff0f8f0f0f1f0f1e0f3e0f7c0f7c0ff80f07ff1fff3fff7fff7fff7fff7fff7fff3fff3fff1fff07ff0f9f0f9f1f1f1f1f3e1f7e1f7c1ff81f07ff1fff3fff7fff7fff7fff7fff7fff7fff3fff0fff03ff07070f070e071c073c0738077007f00707ff1fff3fff7fff7fff7fff7fff7fff7fff7fff3fff3fff0fff1f9f1f1f3f1f3e1f7e1f7c1ffc1f0fff1fff3ffc3ffc3ffc3ffc3ffc3ffc3ffc1ffc07fc0f3c0f3c0e3c1e3c1e3c3c3c3c3cfe7ffe7f0fff1fff3fff7fff7fff7fff7fff7fff7fff3fff1fff0fff0f0f0f0f1e0f1c0f3c0f780f780ff00f0fff3fff3fff7fff7fff7fff7fff7fff7fff3fff1fff07ff06070e071c071c07380730077007e0070fff3fff7fff7fffffffffffffffffffffff7fff3fff1fff1fff1f1f3f1f7e1f7e1ffc1ffc1f781f7fffffffffffffffffffffffffffffffffffffffffff7fff3fff3fff7f7f7f7ffe7ffe7ffe7ffe7f","N":"780ffc1ffe1ffe1fff1fff1fff9fff9fffdffbfffbff79fff9fff8fff8fff87ff87ff83f783f781e8001c001a00180019001880184018001820181018081804180018021801180098001800580038001e003f003f803d803dc03ce03ce03c703c303c383c1c3c0c3c0e3c063c073c03bc01bc01fc00fc00fe007f007f807f807fc07fe07ff07ef07e787e3c7e3c7e1e7e0f7e0ffe07fe03fe01fe01fe00fe007f007f807f807fc07fc07ee07e607e707e387e387e1c7e1c7e0e7e067e077e03fe03fe01fe01fe00ff00ff80ffc0ffc0ffe0ffe0fff0ff70ff78ff3cff1cff1eff0eff0fff07ff07ff03ff01ff01ff00ff807f807fc07fc07fe07ee07ef07e707e787e3c7e3c7e1e7e1e7e0f7e0f7e07fe03fe03fe01fe01ff80ff80ffc0ffc0ffe0fff0fff0fff8ff78ff7cff3eff1eff1fff0fff0fff07ff03ff03ff01ff01ff80ffc0ffc0ffe0ffe0fff0ff70ff78ff38ff38ff1cff1cff1eff0eff0fff07ff07ff03ff03ff01ff80ffc0ffc0ffe0ffe0fff0fff0ff78ff78ff3cff3cff1eff1eff0fff0fff07ff07ff03ff03ff01ff81f3c043c042e042604270423042384218421c420c420e420742074203c203c201c200c200cf804f81ff81f3c043c043e043f042f042f84278427c423e421e421f420f420fc207c203c203cf81cf81cf81ffc1ffc1ffe1ffe1fff1fff1fff9fffdffbdffbdffbfff9fff8fff8fff87ff87ff83ff83ff81ffe3fff3fff3fff3fffbfffbfffbfffffffdffffffffffbfffbfffdfffdfffdfffcfffcfffcfffc7f","R":"ffc03ff03ff83ff83ff83ff83ff83ff83ff03ff03fc030c030e030603070303030383018301cfe0fffc0fff0fff0fff8fff8fff8fff8fff8fff8fff0ffc0ffe0e070e038e038e01ce01ce00ee00ee007ffc0fff0fff8fffcfffcfffcfffcfffcfff8fff8ffc0ffe0f1f0f0f0f0f8f07cf07cf03ef01ef01fffc0fff0fff8fffcfffcfffcfffcfffcfffcfff8fff0ffc0f3e0f1f0f0f0f0f8f07cf03cf03ef01fffe0fff03ff83ffc3ffc3ffc3ffc3ff83ff83ff03fe03cf03cf03c783c783c783c3c3c3cff1fff1fffe0fff0fff8fff8fffcfffcfffcfff8fff8fff0ffe0fff0f9f8f8f8f87cf87cf83cf83ef83ef81fffe0fff8fffcfffcfffefffefffefffcfffcfff8fff0804080208010801080088004800480028001ffe0fff8fffcfffefffefffefffefffefffefffefffcfffcfff0f9f8f8f8f8fcf87cf87ef83ef83ffff0fff8fffcfffefffefffefffefffefffefffcfff8fff0f0f0f0f0f078f038f03cf01ef01ef00ffff0fffcfffcfffefffefffefffefffefffefffcfff8ffe0e060e070e038e038e01ce00ce00ee007fff0fffcfffefffefffffffffffffffffffefffefffcfff8fbf0f9f0f9f8f8f8f8fcf87ef83ef83ffff0fffcfffefffefffffffffffffffffffffffefffcfff8fff8f8f8f8fcf87ef87ef83ff83ff81efff8fffcfffefffefffffffffffffffefffefffcfff8fffcf03ef01ef01ef01ef01ef01ef01ef01ffffefffefffffffffffffffffffffffffffffffffffffffefffcfffcfefefefefe7ffe7ffe7ffe7f","U":"781ffc1ffc1ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ffc3fff7f7ffe3ffc1ff80fe0800180018001800180018001800180018001800180018001800180018001800140022004100807e0e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e006700e3c3c1ff807e0e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007e007700e3c3c1ff807f0f00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00f781e7e7e3ffc1ff807e0f00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff81e7c3e3ffc1ff80fe0f00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff00ff81f7e7e7ffe1ff807e0f81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81f7c3e7ffe3ffc1ff80fe0f81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81f7e7e7ffe3ffc1ff807e0f81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81f7ffe7ffe3ffc0ff0f81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ff81ffc3f7ffe7ffe3ffc1ff807e0fc1f30043004300430043004300430043004300430043004300430043004300c38081c180ff007e0fe1ffe1f3c043c043c043c043c043c043c043c043c043c043c043c043c043c0c3c0c1e180ff007e0fe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7ffe7fffffffffffffffff7fff","W":"80018181818100000000000042424242024000000000200424240420000000001008181808100810c183c183c183418243c263c663c66246624622442244366c366c342c1428142814281c381c381818c183c183c18343c243c263c662466246624622442664366c342c342c342c342c1c381c381c381818e007e007f00ff00f700e73ce73ce73ce73ce73ce77ee77ee7e6e3e6c3e6c3e7c3e7c3c3c3c3c3c3ce183e187e18761c663c663c673c673ce734e366c366c366c366c3e6c3c3c1c381c381c381c381c38e187e187e3c763c663c663c673ce73ce324e366c366c366c366c3e6c1e781e381c381c381c381c38e187e3c7e3c763c663c663c663c663c6726e766e366c366c366c366c366c366c3c3c1c381c381c38e187e3c7e3c7e3c763c663c673ce73ce77ee766e766e366c366c3e7c3e7c3e7c3c3c3c3c3c3c1c38e187f3c7f3cff3cff3ce73ce73ce73ee77ee77ee776e3e6c3e6c3e7c3e7c3e7c3e7c1e781e381c38e3c7e3c7e3c7e3c663c673ce73ce77ee77ee77ee76ec366c366c366c3e7c3e7c3e7c3c781c381c38e3c7f3cff3cf73ce73ce73ce73ce73ce77ee77ee3ffc3ffc3e7c3e7c3e7c3e7c3e7c1e781e781c38f00f608260826082208421c431c431c431c4124012681a681a681a280c200c300c300c3008100000f8c7f8c771c271c271e031e439e439e438e43a643a641a781a781e781e781c381c380c300c300c30fbdffbdffbdffbdffbdfffffffffffff7ffe7ffe7ffe7ffe7ffe7ffe7ffe7e7e7e7e7e7e7e7e7e7e","Y":"80014002200400001008081004000420024001800000000000000000000000000000000000000000e0076006700e381c18181c380c300e70066003c003c0018001800180018001800180018001800180e007700e300c381c1c380c300e7007e007e003c00180018001800180018001800180018001800180f00f781e781e3c3c3c3c1c381e780e700ff007e007e003c003c003c003c003c003c003c003c003c0f00f781e781e3c3c3c3c1e781e780ff00ff007e003c003c003c003c003c003c003c003c003c003c0f00f781e781e3c3c3c3c1e781e780ff00ff007e007e003c003c003c003c003c003c003c003c003c0f80cfc1ffc3f7e3e3e7c3f781ff80ff00ff007e007c003c003c003c003c003c003c003c003c003c0f81f781e781e3c3c3c3c1e781e780f700ff007f007e003e003c003c003c003c003c003c003c003c0f81f781e7c3e3c3c3e3c3e7c1e781ff80ff00ff007e007e003c003c003c003c003c003c003c003c0f81f781e7c3e3c3c3e7c1e781ff80ff00ff007e007e003c003c003c003c003c003c003c003c003c0f81f7c3e7c3e3c3c3e7c1e7c1f781ff80ff00ff007e007e003c003c003c003c003c003c003c003c0fc1f3804380c1c081c180c100e1006200720034003c001c0018001800180018001800180018007f0fc3ffe7ffe7ffe7f7e7e7e7e3ffc3ffc3ffc1ff81ff80ff00ff00ff007e007e007e007e007e007e0ff1fff1f3c043e0c1e081f180f100fb007a007e003c003c003c003c003c003c003c003c00ff00ff0"}}
_FAUX_PAIRS = {"A": "ДЛ", "B": "БЬ", "E": "ЭЗ", "N": "И", "R": "Я", "W": "Ш", "X": "Ж",
               "Y": "Ч", "U": "ЦЧ", "O": "Ф", "H": "И", "K": "Ж"}
_FAUX_OWN = dict(zip("ABCEHKMOPTX", "АВСЕНКМОРТХ"))
_TPL_CACHE = {}


def _tpl(kind, k):
    key = (kind, k)
    if key not in _TPL_CACHE:
        h = _FAUX_TPL[kind].get(k, "")
        _TPL_CACHE[key] = [[format(int(h[i + j:i + j + 4], 16), "016b") for j in range(0, 80, 4)]
                           for i in range(0, len(h), 80)]
    return _TPL_CACHE[key]


def _detect(font, gname, letter):
    """Is this glyph (in the slot of Latin `letter`) drawn as a Cyrillic letter
    that faux-Cyrillic fonts put there? Returns that letter or None."""
    cands = _FAUX_PAIRS.get(letter)
    if not cands:
        return None
    gs = font.getGlyphSet()
    sl = _slant(font)
    s1 = _silhouette(gs, gname, sl, holes=True)
    s0 = _silhouette(gs, gname, sl, holes=False)
    if not s1 or not s0:
        return None

    def score(k):
        a = max((_iou(s1, t) for t in _tpl("h", k)), default=0)
        b = max((_iou(s0, t) for t in _tpl("s", k)), default=0)
        return (a + b) / 2

    own = score(_FAUX_OWN.get(letter, letter))
    best, k = max((score(c), c) for c in cands)
    margin = 0.04
    if k in "ДЦ":  # these stand on feet / a tail below the baseline
        F = _feat(font, gname)
        H = font.getBestCmap().get(ord("H"))
        cap = _bbox(_polys(gs, H))[3] if H and _polys(gs, H) else font["head"].unitsPerEm * 0.7
        if not F or F["b"][1] > -cap * 0.05:
            return None
    if k == "Л":
        F = _feat(font, gname)
        if not F or F["cnt"]:
            return None  # a closed counter: an A, not a Л
        margin = 0.08
    return k if best >= 0.55 and best > own + margin else None


def faux_fix(font):
    """For fonts whose Latin slots hold Cyrillic shapes: a corrected cmap in which
    each Latin letter points only to a glyph that really looks like it, and the
    Cyrillic letters found among the Latin slots. None when nothing is altered."""
    if hasattr(font, "_mn_faux"):
        return font._mn_faux
    font._mn_faux = None
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    caps = analyze(font)["capslike"]
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" + ("abcdefghijklmnopqrstuvwxyz" if caps else "")
    label = {}
    for ch in letters:
        n = cmap.get(ord(ch))
        if not n:
            continue
        lab = _detect(font, n, ch.upper())
        if ch in "Yy" and lab != "Ч":
            sy, sc = _y_vs_che(font, n)
            if sc > sy + 0.05 and sc >= 0.5:
                lab = "Ч"
        label[ch] = lab
    hits = {ch: l for ch, l in label.items() if l}
    st = plan_ue(font)[2]
    sy, sc = st.get("Y", (0, 0))
    faux = sc > sy + 0.05 and sc >= 0.5
    upper = [ch for ch in hits if ch.isupper()]
    lower = [ch for ch in hits if ch.islower()]
    if not hits or (not faux and len(upper) < 2 and len(lower) < 3):
        return None
    v = dict(cmap)
    for ch in letters:
        if ch.isupper():
            lo = ch.lower()
            if hits.get(ch):
                alt = cmap.get(ord(lo)) if caps and lo in label and not hits.get(lo) else None
                if alt:
                    v[ord(ch)] = alt
                else:
                    v.pop(ord(ch), None)
        elif hits.get(ch):
            v.pop(ord(ch), None)
    found = {}
    for ch in letters:  # uppercase slots first
        l = hits.get(ch)
        if l and ord(l) not in cmap and ord(l) not in found:
            found[ord(l)] = cmap[ord(ch)]
    font._mn_faux = (v, found, {ch: l for ch, l in hits.items()})
    return font._mn_faux


def _apply_faux(font):
    """Switch the font to the corrected cmap of faux_fix (if any). Returns the
    Cyrillic letters found among the Latin slots: {cp: glyph}."""
    r = faux_fix(font)
    if not r:
        return {}
    v, found, _ = r
    font._mn_realcmap = font.getBestCmap()
    font.getBestCmap = lambda: v
    font._mn_found = found
    return found


def map_suggest(font):
    """For each Mongolian uppercase letter: whether the font has it, and an idea."""
    cmap = font.getBestCmap()
    faux = False
    try:
        sy, sc = plan_ue(font)[2].get("Y", (0, 0))
        faux = sc > sy + 0.05 and sc >= 0.5
    except Exception:
        pass
    out = []
    for cp in MN_UPPER:
        has = cp in cmap or cp in getattr(font, "_mn_found", {})
        idea = MAP_IDEAS.get(cp)
        sug = None
        real = getattr(font, "_mn_realcmap", None) or {}
        if not has and idea and ord(idea[0]) in cmap and not (faux and idea[0].isalpha()):
            sug = {"src": idea[0], "t": idea[1]}
        elif not has and idea and idea[1] == "none" and len(idea) == 2 and ord(idea[0]) in real \
                and cp not in CONSTRUCT:
            # the only source was set aside as "drawn like Cyrillic" (stylised
            # fonts): its own drawing still beats leaving the letter out
            sug = {"src": idea[0], "t": "none"}
            if len(idea) > 2 and ord(idea[2]) in cmap:
                sug["src2"] = idea[2]
        if not has and not faux and cp in CONSTRUCT and not (idea and idea[1] == "none" and sug):
            sug = {"make": True}
        out.append({"cp": cp, "ch": chr(cp), "has": has, "sug": sug, "can_make": cp in CONSTRUCT})
    return {"letters": out, "faux": faux}


def _compose(m2, m1):
    """Affine m2 after m1 (fontTools order a, b, c, d, e, f)."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a2 * a1 + c2 * b1, b2 * a1 + d2 * b1, a2 * c1 + c2 * d1, b2 * c1 + d2 * d1,
            a2 * e1 + c2 * f1 + e2, b2 * e1 + d2 * f1 + f2)


def _map_glyph(font, src, t, src2, pen):
    gs = font.getGlyphSet()
    w = gs[src].width
    sl = _slant(font)
    polys = _polys(gs, src)
    y0, y1 = (_bbox(polys)[1], _bbox(polys)[3]) if polys else (0, 0)
    mats = {"none": (1, 0, 0, 1, 0, 0), "mirror": (-1, 0, 0, 1, w, 0),
            "flip": (1, 0, 0, -1, 0, y0 + y1), "rot": (-1, 0, 0, -1, w, y0 + y1)}
    m = mats.get(t, mats["none"])
    if sl and t != "none":  # transform upright (around half cap height), then re-slant
        yc = _skew_center(font)
        m = _compose((1, 0, sl, 1, -sl * yc, 0), _compose(m, (1, 0, -sl, 1, sl * yc, 0)))
    if t in ("mirror", "rot") and polys:  # keep the source's left side bearing
        a, b, c, d, e, f = m
        nx0 = min(a * x + c * y + e for p in polys for x, y in p)
        m = (a, b, c, d, e + _bbox(polys)[0] - nx0, f)
    target = ReverseContourPen(pen) if m[0] * m[3] - m[1] * m[2] < 0 else pen
    gs[src].draw(TransformPen(target, m))
    if src2 and src2 in gs:
        gs[src2].draw(TransformPen(pen, (1, 0, 0, 1, w, 0)))
        w += gs[src2].width
    return w


# ---------- glyph construction kit (beta) ----------
def _revsegs(segs):
    out = []
    for sg in reversed(segs):
        if sg[0] == "l":
            out.append(("l", sg[2], sg[1]))
        else:
            out.append(("c", sg[4], sg[3], sg[2], sg[1]))
    return out


def _tx(pieces, m):
    a, b, c, d, e, f = m
    T = lambda p: (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)
    out = [[(sg[0],) + tuple(T(p) for p in sg[1:]) for sg in pc] for pc in pieces]
    if a * d - b * c < 0:
        out = [_revsegs(pc) for pc in out]
    return out


def _swap(pieces):
    return [[(sg[0],) + tuple((p[1], p[0]) for p in sg[1:]) for sg in pc] for pc in pieces]


def _cut(pieces, axis, c, keep_ge):
    src = _swap(pieces) if axis == "x" else pieces
    out = []
    for pc in src:
        if pc:
            out += [r for r in _clip_half({"segs": pc}, c, keep_ge) if r and len(r) >= 2]
    return _swap(out) if axis == "x" else out


def _rectp(x0, y0, x1, y1, sign):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if sign < 0:
        pts.reverse()
    return [("l", pts[i], pts[(i + 1) % 4]) for i in range(4)]


def _flatP(pieces):
    return [_flat(pc) for pc in pieces if pc]


def _hitsP(pieces, axis, v):
    return _hits(_flatP(pieces), axis, v)


def _bboxP(pieces):
    return _bbox(_flatP(pieces))


def _load(font, ch):
    cmap = font.getBestCmap()
    if ord(ch) not in cmap:
        return None, 0
    gs = font.getGlyphSet()
    name = cmap[ord(ch)]
    cc = CubicContours(gs)
    gs[name].draw(cc)
    pieces = [c["segs"] for c in cc.contours if c["segs"]]
    sl = _slant(font)
    if sl:  # work upright, straightened around half cap height
        yc = _skew_center(font)
        pieces = [[(sg[0],) + tuple((p[0] - sl * (p[1] - yc), p[1]) for p in sg[1:]) for sg in pc] for pc in pieces]
    return pieces, gs[name].width


def _runs(h):
    return [(h[i], h[i + 1]) for i in range(0, len(h) - 1, 2)]


def _measure(font):
    H, _ = _load(font, "H")
    I, _ = _load(font, "I")
    ref = H or I
    if not ref:
        return None
    x0, y0, x1, y1 = _bboxP(ref)
    cap = y1
    polys = _flatP(ref)
    sign = 1 if _area(max(polys, key=lambda p: abs(_area(p)))) > 0 else -1
    s = None
    if H:  # H's legs are the most reliable stem (some fonts draw a special I)
        h = _hitsP(H, "y", cap * 0.25)
        if len(h) >= 4:
            s = min(h[1] - h[0], h[-1] - h[-2])
    if not s and I:
        ix0, iy0, ix1, iy1 = _bboxP(I)
        h = _hitsP(I, "y", (iy0 + iy1) / 2)
        if len(h) >= 2:
            s = h[-1] - h[0]
    s = s or cap * 0.15
    bt = None
    if H:
        h = _hitsP(H, "x", (x0 + x1) / 2)
        rr = _runs(h)
        if rr:
            r = min(rr, key=lambda r: abs((r[0] + r[1]) / 2 - cap / 2))
            bt = r[1] - r[0]
    bt = bt or s * 0.85
    return {"cap": cap, "sign": sign, "s": s, "bt": bt, "desc": cap * 0.16, "font": font}


# ---------- parts copied from other letters (never drawn from scratch) ----------
def _part_hbar(font, M, x0, x1, yb, kind="top", ytop=None):
    """A horizontal bar copied from another letter - T's top bar (kind 'top')
    or H's crossbar ('mid') - stretched to run from x0 to x1, its bottom at yb."""
    src = None
    if kind == "top":
        T, _ = _load(font, "T")
        if T:
            tx0, ty0, tx1, ty1 = _bboxP(T)
            # the bar: rows from the top that are mostly ink across the width
            # a bar row is one unbroken run across most of the width (a stub
            # hanging from the bar, beside the stem, breaks it)
            fill = lambda y: max((r[1] - r[0] for r in _runs(_hitsP(T, "y", y))), default=0)
            W = tx1 - tx0
            bar_bot = None
            for k in range(1, 80):
                y = ty1 - (ty1 - ty0) * k / 80
                if fill(y) < W * 0.8:
                    bar_bot = y + (ty1 - ty0) / 160
                    break
            if bar_bot is not None and ty1 - bar_bot < (ty1 - ty0) * 0.4:
                b = _cut(T, "y", bar_bot, True)
                if b and (_bboxP(b)[2] - _bboxP(b)[0]) > W * 0.8:
                    src = b
    if src is None:
        H, _ = _load(font, "H")
        if H:
            hx0, hy0, hx1, hy1 = _bboxP(H)
            hl = _runs(_hitsP(H, "y", hy0 + (hy1 - hy0) * 0.2))
            rr = _runs(_hitsP(H, "x", (hx0 + hx1) / 2))
            if len(hl) >= 2 and rr:
                g = max(range(len(hl) - 1), key=lambda i: hl[i + 1][0] - hl[i][1])
                cb = min(rr, key=lambda r: abs((r[0] + r[1]) / 2 - (hy0 + hy1) / 2))  # the crossbar, not serifs
                b = _cut(_cut(H, "x", hl[g][1], True), "x", hl[g + 1][0], False)
                b = _cut(_cut(b, "y", cb[0] - 0.5, True), "y", cb[1] + 0.5, False) if b else b
                if b:
                    src = b
    if src is None:
        return [_rectp(x0, yb, x1, yb + M["bt"], M["sign"])]
    bx0, by0, bx1, by1 = _bboxP(src)
    dy = (ytop - by1) if ytop is not None else (yb - by0)
    # stretch only the straight middle: the ends (serifs, curls) keep their size
    L = bx1 - bx0
    thick = []
    N = 40
    for k in range(N):
        x = bx0 + L * (k + 0.5) / N
        h = _hitsP(src, "x", x)
        thick.append((h[-1] - h[0]) if len(h) >= 2 else 0.0)
    mid_t = sorted(thick)[N // 2]
    plain = [abs(t - mid_t) <= max(1.0, mid_t * 0.06) for t in thick]
    kl = next((k for k in range(N) if plain[k]), 0)
    kr = next((k for k in range(N) if plain[N - 1 - k]), 0)
    eL, eR = L * kl / N, L * kr / N
    want = x1 - x0
    if (kl or kr) and eL + eR < want * 0.8 and eL < L * 0.35 and eR < L * 0.35:
        cl, cr = bx0 + eL, bx1 - eR
        left = _cut(src, "x", cl, False) if eL else []
        right = _cut(src, "x", cr, True) if eR else []
        mid = _cut(_cut(src, "x", cl, True), "x", cr, False)
        km = (want - eL - eR) / max(1e-6, cr - cl)
        out = _tx(left, (1, 0, 0, 1, x0 - bx0, dy)) if left else []
        out += _tx(mid, (km, 0, 0, 1, x0 + eL - cl * km, dy))
        out += _tx(right, (1, 0, 0, 1, x1 - bx1, dy)) if right else []
        return out
    k = want / max(1e-6, L)
    return _tx(src, (k, 0, 0, 1, x0 - bx0 * k, dy))


def _part_stroke(font, M, h, end="bottom"):
    """A short upright stroke copied from H's left leg - its foot (end
    'bottom', with any serif) or its head ('top') - h tall.
    Returns (pieces, x0, x1, y0, y1)."""
    st = _stem_piece(font, M)
    if not st:
        return None
    leg = st[0]
    lx0, ly0, lx1, ly1 = _bboxP(leg)
    h = min(h, ly1 - ly0)
    pc = _cut(leg, "y", ly0 + h, False) if end == "bottom" else _cut(leg, "y", ly1 - h, True)
    if not pc:
        return None
    x0, y0, x1, y1 = _bboxP(pc)
    return pc, x0, x1, y0, y1


def _place(pc, dx, dy):
    return _tx(pc, (1, 0, 0, 1, dx, dy))


def _part_feet(font, M, bl, br, ybase):
    """Two short feet below ybase, copied from H's leg foot, flush with bl and br."""
    r = _part_stroke(font, M, M["desc"], "bottom")
    if not r:
        fs = M["s"]
        return [_rectp(bl, ybase - M["desc"], bl + fs, ybase, M["sign"]),
                _rectp(br - fs, ybase - M["desc"], br, ybase, M["sign"])]
    pc, x0, x1, y0, y1 = r
    dy = ybase - y1
    return _place(pc, bl - x0, dy) + _place(pc, br - x1, dy)


def _tail(pieces, M, right=True):
    """Small tail below the baseline at the right (or left) bottom corner."""
    x0, y0, x1, y1 = _bboxP(pieces)
    s = M["s"]
    if right:
        tx0, tx1 = x1 - s, x1 + s * 0.25
    else:
        tx0, tx1 = x0 - s * 0.25, x0 + s
    probe = (tx0 + min(tx1, x1)) / 2
    h = _hitsP(pieces, "x", probe)
    top = (h[0] if h else y0) + 1
    font = M.get("font")
    r = _part_stroke(font, M, top - (y0 - M["desc"]), "bottom") if font else None
    if r:  # the foot of H's leg, hanging below the corner
        pc, px0, px1, py0, py1 = r
        return _place(pc, (tx1 - px1) if right else (tx0 - px0), (y0 - M["desc"]) - py0)
    return [_rectp(tx0, y0 - M["desc"], tx1, top, M["sign"])]


def make_che(font, M):          # Ч  ← H without its lower-left leg
    H, w = _load(font, "H")
    if not H:
        return None
    x0, y0, x1, y1 = _bboxP(H)
    rr = _runs(_hitsP(H, "x", (x0 + x1) / 2))
    if not rr:
        return None
    low = min(rr, key=lambda r: abs((r[0] + r[1]) / 2 - M["cap"] / 2))[0]
    top = _cut(H, "y", low, True)
    bottom = _cut(_cut(H, "y", low, False), "x", (x0 + x1) / 2, True)
    return top + bottom, w


def _sha(font, M):              # Ш  ← U split in the middle, a stem added
    U, w = _load(font, "U")
    if not U:
        return None
    x0, y0, x1, y1 = _bboxP(U)
    cx = (x0 + x1) / 2
    hy = _hitsP(U, "x", cx)
    hx = _hitsP(U, "y", (y0 + y1) * 0.6)
    if len(hy) < 2 or len(hx) < 4:
        return None
    bar_top = hy[1]
    cw = hx[2] - hx[1]
    s = M["s"]
    D = cw + s
    left = _cut(U, "x", cx, False)
    right = _tx(_cut(U, "x", cx, True), (1, 0, 0, 1, D, 0))
    # the gap is bridged with U's own bottom, and the middle stem is H's leg
    slab = _cut(_cut(_cut(U, "x", cx - cw / 2, True), "x", cx + cw / 2, False), "y", bar_top, False)
    if slab:
        sx0, _, sx1, _ = _bboxP(slab)
        k = D / max(1e-6, sx1 - sx0)
        fill = _tx(slab, (k, 0, 0, 1, cx - sx0 * k, 0))
    else:
        fill = [_rectp(cx, hy[0], cx + D, bar_top, M["sign"])]
    r = _part_stroke(font, M, y1 - bar_top, "top")
    if r:
        pc, px0, px1, py0, py1 = r
        stem = _place(pc, cx + D / 2 - (px0 + px1) / 2, bar_top - py0)
    else:
        stem = [_rectp(cx + (D - s) / 2, bar_top, cx + (D + s) / 2, y1, M["sign"])]
    return left + right + fill + stem, w + D


def make_sha(font, M):
    return _sha(font, M)


def make_shcha(font, M):        # Щ  ← Ш + tail
    r = _sha(font, M)
    if not r:
        return None
    p, w = r
    return p + _tail(p, M), w + M["s"] * 0.25


def make_tse(font, M):          # Ц  ← U + tail
    U, w = _load(font, "U")
    if not U:
        return None
    return U + _tail(U, M), w + M["s"] * 0.25


def make_zhe(font, M):          # Ж  ← mirrored K arms + stem + K arms
    K, w = _load(font, "K")
    if not K:
        return None
    x0, y0, x1, y1 = _bboxP(K)
    h = _hitsP(K, "y", y0 + (y1 - y0) * 0.92)
    if len(h) < 2:
        return None
    sL, sR = h[0], h[1]
    s = sR - sL
    arms = _cut(K, "x", sR, True)
    stem = _cut(K, "x", sR, False)
    aw = x1 - sR
    lsb = sL
    L = _tx(arms, (-1, 0, 0, 1, lsb + aw + sR, 0))
    S = _tx(stem, (1, 0, 0, 1, lsb + aw - sL, 0))
    R = _tx(arms, (1, 0, 0, 1, lsb + aw + s - sR, 0))
    return L + S + R, int(2 * aw + s + lsb + (w - x1))


def make_ef(font, M):           # Ф  ← O split + stem
    O, w = _load(font, "O")
    if not O:
        return None
    x0, y0, x1, y1 = _bboxP(O)
    cx = (x0 + x1) / 2
    s = M["s"]
    left = _cut(O, "x", cx, False)
    right = _tx(_cut(O, "x", cx, True), (1, 0, 0, 1, s, 0))
    st = _stem_piece(font, M)
    if st:  # H's leg, stretched to the height of O
        leg = st[0]
        lx0, ly0, lx1, ly1 = _bboxP(leg)
        ky = (y1 - y0) / max(1e-6, ly1 - ly0)
        stem = _tx(leg, (1, 0, 0, ky, cx + s / 2 - (lx0 + lx1) / 2, y0 - ly0 * ky))
    else:
        stem = [_rectp(cx, y0, cx + s, y1, M["sign"])]
    return left + right + stem, w + s


def make_yu(font, M):           # Ю  ← I + bar + O
    O, w = _load(font, "O")
    st = _stem_piece(font, M)
    if not O or not st:
        return None
    I = st[0]
    ox0, oy0, ox1, oy1 = _bboxP(O)
    mid = (oy0 + oy1) / 2
    h = _hitsP(O, "y", mid)
    if len(h) < 2:
        return None
    ring = (h[1] - h[0]) if len(h) >= 4 else M["s"]
    cut = h[0] + ring * 0.5
    Oc = _cut(O, "x", cut, True)
    ix0, iy0, ix1, iy1 = _bboxP(I)
    s = ix1 - ix0
    lsb = ix0
    barlen = max(s * 1.4, M["cap"] * 0.12)
    stem = _tx(I, (1, 0, 0, 1, lsb - ix0, 0))
    bx0 = lsb + s
    bx1 = bx0 + barlen
    bar = _part_hbar(font, M, bx0 - 1, bx1 + 1, mid - M["bt"] / 2, "mid")  # H's crossbar
    Om = _tx(Oc, (1, 0, 0, 1, bx1 - cut, 0))
    adv = int(bx1 + (ox1 - cut) + (w - ox1))
    return stem + bar + Om, adv


def make_de(font, M):           # Д  ← top of A stretched + base bar + feet
    A, w = _load(font, "A")
    if not A:
        return None
    x0, y0, x1, y1 = _bboxP(A)
    rr = _runs(_hitsP(A, "x", (x0 + x1) / 2))
    if len(rr) < 2:
        return None
    bar_top = rr[0][1]
    tri = _cut(A, "y", bar_top, True)
    bt = M["bt"]
    k = (y1 - bt) / (y1 - bar_top)
    tri = _tx(tri, (1, 0, 0, k, 0, bt - bar_top * k))
    h = _hitsP(tri, "y", bt + 1)
    if len(h) < 2:
        return None
    ext = M["s"] * 0.3
    bl, br = h[0] - ext, h[-1] + ext
    base = _part_hbar(font, M, bl, br, 0, "top")  # T's top bar, stretched
    feet = _part_feet(font, M, bl, br, 0)
    lsb, rsb = x0, w - x1
    pieces = _tx(tri + base + feet, (1, 0, 0, 1, lsb - bl, 0))
    return pieces, int(lsb + (br - bl) + rsb)


def _soft(font):                # Ь ← P flipped vertically
    P, w = _load(font, "P")
    if not P:
        return None
    x0, y0, x1, y1 = _bboxP(P)
    return _tx(P, (1, 0, 0, -1, 0, y0 + y1)), w


def make_be(font, M):           # Б  ← Ь + top arm of E (or T's top bar)
    r = _soft(font)
    if not r:
        return None
    try:
        got = _be_from_e(font, M, r)
    except Exception:
        got = None
    if got:
        return got
    got = _be_from_bar(font, M, r)
    if got:
        _note(0x0411, ["P", "T"], "P-г урвуулж Ь болгоод, дээр нь T-гийн дээд зураасыг тавьсан.")
    return got


def _be_from_e(font, M, r):
    E, we = _load(font, "E")
    if not E:
        return None
    soft, w = r
    ex0, ey0, ex1, ey1 = _bboxP(E)
    hs = _hitsP(E, "y", ey0 + (ey1 - ey0) * 0.3)
    if len(hs) < 2:
        return None
    eR = hs[1]
    hv = _hitsP(E, "x", eR + M["s"] * 0.5)
    if len(hv) < 2:
        return None
    arm_bot = hv[-2]
    arm = _cut(_cut(E, "y", arm_bot - 0.5, True), "x", eR, True)
    if not arm:
        return None
    sx0, sy0, sx1, sy1 = _bboxP(soft)
    h2 = _hitsP(soft, "y", sy1 - M["bt"] * 0.5)
    if len(h2) < 2:
        return None
    sR = h2[1]
    arm = _tx(arm, (1, 0, 0, 1, sR - eR, sy1 - ey1))
    ax1 = _bboxP(arm)[2]
    if ax1 <= sR + M["s"] * 0.5:
        return None
    return soft + arm, int(max(w, ax1 + (we - ex1)))


def _be_from_bar(font, M, r):
    """Б when E's arm can't be found: Ь with T's top bar (copied, not drawn)
    laid along its top, as wide as E (or Ь)."""
    soft, w = r
    sx0, sy0, sx1, sy1 = _bboxP(soft)
    E, we = _load(font, "E")
    if E:
        ex0, ey0, ex1, ey1 = _bboxP(E)
        x1 = sx0 + (ex1 - ex0)
        rsb = we - ex1
    else:
        x1 = sx1
        rsb = w - sx1
    x1 = max(x1, sx1)
    bar = _part_hbar(font, M, sx0, x1, sy1 - M["bt"], "top", ytop=sy1)
    if not bar:
        return None
    bx1 = _bboxP(bar)[2]
    return soft + bar, int(max(w, bx1 + max(0, rsb)))


def make_hard(font, M):         # Ъ  ← left arm of T + Ь
    r = _soft(font)
    T, wt = _load(font, "T")
    if not r or not T:
        return None
    soft, w = r
    tx0, ty0, tx1, ty1 = _bboxP(T)
    h = _hitsP(T, "y", ty0 + (ty1 - ty0) * 0.4)
    if len(h) < 2:
        return None
    tL = h[0]
    hv = _hitsP(T, "x", tx0 + (tL - tx0) * 0.5)
    if len(hv) < 2:
        return None
    arm = _cut(_cut(T, "y", hv[0] - 0.5, True), "x", tL, False)
    sx0, sy0, sx1, sy1 = _bboxP(soft)
    h2 = _hitsP(soft, "y", sy1 - M["bt"] * 0.5)
    if len(h2) < 2:
        return None
    sL = h2[0]
    arm = _tx(arm, (1, 0, 0, 1, sL - tL, sy1 - ty1))
    ax0 = _bboxP(arm)[0]
    shift = sx0 - ax0
    return _tx(soft + arm, (1, 0, 0, 1, shift, 0)), int(w + shift)


def make_e_rev(font, M):        # Э  ← mirrored C + middle bar
    C, w = _load(font, "C")
    if not C:
        return None
    Cm = _tx(C, (-1, 0, 0, 1, _bboxP(C)[0] + _bboxP(C)[2], 0))  # mirrored in place
    x0, y0, x1, y1 = _bboxP(Cm)
    mid = (y0 + y1) / 2
    h = _hitsP(Cm, "y", mid)
    if len(h) < 2:
        return None
    rL = h[-2] if len(h) >= 2 else x1 - M["s"]
    bx0 = x0 + (x1 - x0) * 0.3
    if rL - bx0 < M["s"] * 0.5:
        return Cm, w
    # H's crossbar, reaching into the stroke; the overlap is merged afterwards
    bar = _part_hbar(font, M, bx0, rL + M["s"] * 0.4, mid - M["bt"] / 2, "mid")
    return Cm + bar, w


def _accent_over(font, base_ch, M, kind):
    base, w = _load(font, base_ch) if len(base_ch) == 1 else (None, 0)
    return base, w


def make_yo(font, M):           # Ё  ← Е + dots
    cmap = font.getBestCmap()
    E, w = _load(font, "E")
    if not E:
        return None
    ex0, ey0, ex1, ey1 = _bboxP(E)
    gap = M["bt"] * 0.6
    dots = None
    if 0x00A8 in cmap:
        d, _ = _load(font, "\u00a8")
        if d:
            dx0, dy0, dx1, dy1 = _bboxP(d)
            dots = _tx(d, (1, 0, 0, 1, (ex0 + ex1) / 2 - (dx0 + dx1) / 2, ey1 + gap - dy0))
    if dots is None:  # the dots of Ë / Ä / Ö / Ü: the pieces above the capital
        for ch in "\u00cb\u00c4\u00d6\u00dc":
            if ord(ch) not in cmap:
                continue
            g, _ = _load(font, ch)
            top = [pc for pc in (g or []) if _bboxP([pc])[1] > M["cap"] * 0.95]
            if len(top) >= 2:
                dx0, dy0, dx1, dy1 = _bboxP(top)
                dots = _tx(top, (1, 0, 0, 1, (ex0 + ex1) / 2 - (dx0 + dx1) / 2, ey1 + gap - dy0))
                break
    if dots is None:
        p, _ = _load(font, ".")
        if not p:  # last resort: two square dots of stem size
            d = M["s"] * 0.9
            cx = (ex0 + ex1) / 2
            off = max(d * 0.8, (ex1 - ex0) * 0.18)
            y = ey1 + gap
            return E + [_rectp(cx - off - d / 2, y, cx - off + d / 2, y + d, M["sign"]),
                        _rectp(cx + off - d / 2, y, cx + off + d / 2, y + d, M["sign"])], w
        px0, py0, px1, py1 = _bboxP(p)
        pw = px1 - px0
        cx = (ex0 + ex1) / 2
        off = max(pw * 0.8, (ex1 - ex0) * 0.18)
        dots = _tx(p, (1, 0, 0, 1, cx - off - pw / 2 - px0, ey1 + gap - py0)) + \
               _tx(p, (1, 0, 0, 1, cx + off - pw / 2 - px0, ey1 + gap - py0))
    return E + dots, w


def make_short_i(font, M):      # Й  ← И + breve (or a short bar)
    N, w = _load(font, "N")
    if not N:
        return None
    x0, y0, x1, y1 = _bboxP(N)
    I = _tx(N, (-1, 0, 0, 1, _bboxP(N)[0] + _bboxP(N)[2], 0))  # mirrored in place
    cmap = font.getBestCmap()
    gap = M["bt"] * 0.6
    cx = (x0 + x1) / 2 if True else 0
    ix0, iy0, ix1, iy1 = _bboxP(I)
    cx = (ix0 + ix1) / 2
    for cp in (0x02D8, 0x0306):
        if cp in cmap:
            b, _ = _load(font, chr(cp))
            if b:
                bx0, by0, bx1, by1 = _bboxP(b)
                return I + _tx(b, (1, 0, 0, 1, cx - (bx0 + bx1) / 2, iy1 + gap - by0)), w
    bw = (ix1 - ix0) * 0.42
    bar = _part_hbar(font, M, cx - bw / 2, cx + bw / 2, iy1 + gap, "mid")  # a piece of H's crossbar
    return I + bar, w



def make_pe(font, M):           # П  ← legs of H + a top bar
    H, w = _load(font, "H")
    if not H:
        return None
    x0, y0, x1, y1 = _bboxP(H)
    rr = _runs(_hitsP(H, "x", (x0 + x1) / 2))
    if not rr:
        return None
    bar = min(rr, key=lambda r: abs((r[0] + r[1]) / 2 - M["cap"] / 2))
    legs = _runs(_hitsP(H, "y", (bar[0] + bar[1]) / 2))
    if len(legs) < 1:
        return None
    hl = _runs(_hitsP(H, "y", y0 + (y1 - y0) * 0.2))
    if len(hl) < 2:
        return None
    lR, rL = hl[0][1], hl[-1][0]
    bt = M["bt"]
    top = y1 - bt
    low = _cut(H, "y", bar[0], False)
    mid = _cut(_cut(H, "y", bar[1], True), "y", top, False)
    band = _cut(_cut(H, "y", bar[0], True), "y", bar[1], False)
    band = _cut(band, "x", lR, False) + _cut(band, "x", rL, True)
    tb = _part_hbar(font, M, hl[0][0], hl[-1][1], top, "top", ytop=y1)  # T's top bar
    return low + mid + band + tb, w


def _stem_piece(font, M):
    """A plain vertical stem in the font's style: H's left leg (falls back to I)."""
    H, _ = _load(font, "H")
    if H:
        x0, y0, x1, y1 = _bboxP(H)
        h = _hitsP(H, "y", M["cap"] * 0.25)
        hb = _hitsP(H, "y", M["cap"] * 0.75)
        if len(h) >= 4 and len(hb) >= 4:
            cut = min(h[1], hb[1]) + 0.5
            leg = _cut(H, "x", cut, False)
            lx0, _, lx1, _ = _bboxP(leg)
            # the cut may slice a serif: make it symmetric around the stem
            return leg, lx0, lx1, x0
    I, _ = _load(font, "I")
    if I:
        x0, y0, x1, y1 = _bboxP(I)
        return I, x0, x1, x0
    return None


def make_yeru(font, M):         # Ы  ← Ь + stem
    r = _soft(font)
    st = _stem_piece(font, M)
    if not r or not st:
        return None
    soft, w = r
    leg, lx0, lx1, lsb = st
    sx0, sy0, sx1, sy1 = _bboxP(soft)
    gap = (w - sx1) + lsb
    leg = _tx(leg, (1, 0, 0, 1, w - lsb + lsb - lx0 + (gap - lsb) * 0.0, 0))
    return soft + leg, int(w + (lx1 - lx0) + lsb)


def make_el(font, M):           # Л  ← right leg of H + top bar + a slanted left leg
    H, w = _load(font, "H")
    if not H:
        return None
    x0, y0, x1, y1 = _bboxP(H)
    hl = _runs(_hitsP(H, "y", y0 + (y1 - y0) * 0.2))
    if len(hl) < 2:
        return None
    # textured fonts break a leg into several runs: split at the widest gap
    g = max(range(len(hl) - 1), key=lambda i: hl[i + 1][0] - hl[i][1])
    (lL, lR), (rL, rR) = (hl[0][0], hl[g][1]), (hl[g + 1][0], hl[-1][1])
    bt = M["bt"]
    top = y1 - bt
    right = _cut(_cut(H, "x", rL - 0.5, True), "y", top, False)
    bar = _part_hbar(font, M, lL, rR, top, "top", ytop=y1)  # T's top bar
    d = (y1 - y0) * (0.3 + max(0.0, _slant(font)))  # italics: the font's slant would hide the leg's
    lw = (lR - lL) * 1.08 * (1 + (d / (y1 - y0)) ** 2) ** 0.5
    pts = [(lL - d, y0), (lL - d + lw, y0), (lL + lw, top), (lL, top)]
    if M["sign"] < 0:
        pts.reverse()
    leg = [[("l", pts[i], pts[(i + 1) % 4]) for i in range(4)]]
    return _tx(right + bar + leg, (1, 0, 0, 1, d, 0)), int(w + d)


def make_de_pe(font, M):        # Д  ← П on a base bar with two feet
    r = make_pe(font, M)
    if not r:
        return None
    p, w = r
    x0, y0, x1, y1 = _bboxP(p)
    s, bt = M["s"], M["bt"]
    body = _cut(p, "y", y0 + bt, True)
    ext = s * 0.7
    bl, br = x0 - ext, x1 + ext
    base = _part_hbar(font, M, bl, br, y0, "top")  # T's top bar, stretched
    feet = _part_feet(font, M, bl, br, y0)  # feet of H's leg
    return _tx(body + base + feet, (1, 0, 0, 1, ext, 0)), int(w + 2 * ext)

def make_el_yt(font, M):        # Л  ← lower part of Y as the leg + T without the right half of its bar
    T, wt = _load(font, "T")
    Y, wy = _load(font, "Y")
    real = getattr(font, "_mn_realcmap", None)
    hidden = False
    if not Y and real and ord("Y") in real:  # a Ч-like Y may still hold the hooked leg we want
        hidden = True
        saved = font.getBestCmap
        font.getBestCmap = lambda: real
        try:
            Y, wy = _load(font, "Y")
        finally:
            font.getBestCmap = saved
    if not T or not Y:
        return None
    tx0, ty0, tx1, ty1 = _bboxP(T)
    bt = M["bt"]
    bar_bot = ty1 - bt
    hb = _hitsP(T, "y", ty1 - bt * 0.5)
    hs = _hitsP(T, "y", ty0 + (bar_bot - ty0) * 0.5)
    if len(hb) < 2 or len(hs) < 2 or (hb[-1] - hb[0]) < (tx1 - tx0) * 0.6:
        return None
    a, b = min(((hs[i], hs[i + 1]) for i in range(0, len(hs) - 1, 2)), key=lambda r: abs((r[0] + r[1]) / 2 - (tx0 + tx1) / 2))
    right = _cut(T, "x", b, False)  # T with the right half of the bar cut off: ꓶ
    if not right:
        return None
    # the leg: Y below its fork (the arms cut off)
    yx0, yy0, yx1, yy1 = _bboxP(Y)
    fork = None
    for k in range(3, 60):
        y = yy1 - (yy1 - yy0) * k / 60
        if len(_hitsP(Y, "y", y)) <= 2:
            fork = y
            break
    if fork is None:
        return None
    cut_y = fork - (fork - yy0) * 0.08
    hf = _hitsP(Y, "y", fork)
    if len(hf) < 2:
        return None
    s0, s1 = hf[0], hf[-1]
    if s1 - s0 > M["s"] * 2.2:
        return None  # not a stem where the arms meet (a crossbar, as in Ч)
    # does the stem run on up to the top (a J/U-shaped Y whose arm hangs off it)?
    ht = _hitsP(Y, "y", yy1 - (yy1 - yy0) * 0.06)
    full = any(abs(ht[i] - s0) < M["s"] * 0.35 and abs(ht[i + 1] - s1) < M["s"] * 0.35 for i in range(0, len(ht) - 1, 2))
    if hidden and not full:
        return None
    leg = _cut(Y, "y", cut_y, False)
    if full:  # keep the whole stem, drop only the arm beside it
        leg = leg + _cut(_cut(_cut(_cut(Y, "y", cut_y, True), "y", bar_bot, False), "x", s0 - 0.5, True), "x", s1 + 0.5, False)
    if not leg:
        return None
    lx0, ly0, lx1, ly1 = _bboxP(leg)
    H = bar_bot - ty0
    top = _hitsP(leg, "y", ly1 - (ly1 - ly0) * 0.03)
    mh = _hitsP(leg, "y", ly0 + (ly1 - ly0) * 0.6)
    if len(top) < 2 or len(mh) < 2:
        return None
    sw = top[1] - top[0]
    # a foot that swings out to the left (a hook) already reads as Л;
    # a symmetric serif foot does not
    hooked = (mh[0] - lx0) > sw * 0.8 and (mh[0] - lx0) > (lx1 - mh[-1]) * 2
    if hooked:  # keep the hook as drawn; carry its stem straight up to the bar
        leg = _tx(leg, (1, 0, 0, 1, 0, ty0 - ly0))
        lt = ly1 - ly0 + ty0
        if lt < bar_bot:  # stretch the straight top of its own stem up to the bar
            d = min((lt - ty0) * 0.2, sw * 2)
            low, cap = _cut(leg, "y", lt - d, False), _cut(leg, "y", lt - d, True)
            k = (bar_bot - (lt - d)) / d
            leg = low + _tx(cap, (1, 0, 0, k, 0, (lt - d) * (1 - k)))
    else:
        if (lx1 - lx0) > sw * 2.6:
            return None  # an ornate Y: leave Л to the H-based builder
        ky = H / (ly1 - ly0)
        leg = _tx(leg, (1, 0, 0, ky, 0, ty0 - ly0 * ky))  # stretch up to the bar
        sh = 0.3 + max(0.0, _slant(font))  # a straight stem would make П: lean it out
        leg = _tx(leg, (1, 0, sh, 1, -sh * bar_bot, 0))
    top = _hitsP(leg, "y", bar_bot - H * 0.03)
    if len(top) < 2:
        return None
    leg = _tx(leg, (1, 0, 0, 1, tx0 - top[0], 0))  # its top under the bar's left end
    pieces = leg + right
    px0 = _bboxP(pieces)[0]
    shift = max(0.0, tx0 - px0)
    if shift:
        pieces = _tx(pieces, (1, 0, 0, 1, shift, 0))
    return pieces, int(b + shift + (wt - tx1))


def make_u(font, M):            # У  ← V pressed into the upper part, right arm runs on to the baseline
    V, w = _load(font, "V")
    if not V:
        return None
    x0, y0, x1, y1 = _bboxP(V)
    H = y1 - y0
    if H <= 0:
        return None
    f = 0.6
    Vs = _tx(V, (1, 0, 0, f, 0, y1 - f * y1))
    vx0, vy0, vx1, vy1 = _bboxP(Vs)
    ymt = None
    for k in range(1, 60):
        yy = vy0 + (vy1 - vy0) * k / 60
        if len(_hitsP(Vs, "y", yy)) >= 4:
            ymt = yy
            break
    if ymt is None:
        return None
    cut = vy0 + (ymt - vy0) * 0.5
    hc = _hitsP(Vs, "y", cut)
    ya, yb = vy0 + (vy1 - vy0) * 0.55, vy0 + (vy1 - vy0) * 0.85
    ha, hb = _hitsP(Vs, "y", ya), _hitsP(Vs, "y", yb)
    if len(hc) < 2 or len(ha) < 4 or len(hb) < 4:
        return None
    b = hc[-1]
    sw = ha[-1] - ha[-2]
    k = ((hb[-1] + hb[-2]) / 2 - (ha[-1] + ha[-2]) / 2) / (yb - ya)  # x change per unit of height
    dx = k * (cut - y0)
    top = _cut(Vs, "y", cut, True)
    pts = [(b - sw - dx, y0), (b - dx, y0), (b, cut), (b - sw, cut)]
    if M["sign"] < 0:
        pts.reverse()
    tail = [("l", pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return top + [tail], w


def make_ze(font, M):           # З  ← B without its stem (when the font has no digit 3)
    B, w = _load(font, "B")
    if not B:
        return None
    x0, y0, x1, y1 = _bboxP(B)
    rights = []
    for f in (0.2, 0.3, 0.7, 0.8):     # through the counters: stem, then bowl
        hs = _hitsP(B, "y", y0 + (y1 - y0) * f)
        if len(hs) >= 4:
            rights.append(hs[1])
    if not rights:
        return None
    cut = max(rights) + 0.5
    if cut >= x0 + (x1 - x0) * 0.6:
        return None
    body = _cut(B, "x", cut, True)
    if not body:
        return None
    bx0 = _bboxP(body)[0]
    body = _tx(body, (1, 0, 0, 1, x0 - bx0, 0))
    return body, int(w - (bx0 - x0))


CONSTRUCT = {
    0x0417: make_ze,
    0x0427: make_che, 0x0428: make_sha, 0x0429: make_shcha, 0x0426: make_tse, 0x0416: make_zhe,
    0x0424: make_ef, 0x042E: make_yu, 0x0414: lambda f, M: make_de_pe(f, M) or make_de(f, M), 0x041B: lambda f, M: make_el_yt(f, M) or make_el(f, M), 0x0411: make_be, 0x042A: make_hard,
    0x042D: make_e_rev, 0x0401: make_yo, 0x0423: make_u, 0x0419: make_short_i, 0x041F: make_pe, 0x042B: make_yeru,
}


# ---------- removing overlaps (union), keeping the original curves ----------
def _lerp(p, q, t):
    return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)


def _seval(sg, t):
    if len(sg) == 2:
        return _lerp(sg[0], sg[1], t)
    a, b, c = _lerp(sg[0], sg[1], t), _lerp(sg[1], sg[2], t), _lerp(sg[2], sg[3], t)
    d, e = _lerp(a, b, t), _lerp(b, c, t)
    return _lerp(d, e, t)


def _ssplit(sg, t):
    if len(sg) == 2:
        m = _lerp(sg[0], sg[1], t)
        return (sg[0], m), (m, sg[1])
    a, b, c = _lerp(sg[0], sg[1], t), _lerp(sg[1], sg[2], t), _lerp(sg[2], sg[3], t)
    d, e = _lerp(a, b, t), _lerp(b, c, t)
    m = _lerp(d, e, t)
    return (sg[0], a, d, m), (m, e, c, sg[3])


def _ssub(sg, t0, t1):
    rev = t0 > t1
    if rev:
        t0, t1 = t1, t0
    r = sg
    if t1 < 1 - 1e-9:
        r = _ssplit(r, t1)[0]
    if t0 > 1e-9:
        r = _ssplit(r, t0 / t1)[1]
    return tuple(reversed(r)) if rev else r


def _union_core(pieces, samples=8, max_segs=400):
    """Merge overlapping contours into one outline (nonzero union). Returns
    new pieces, or the input unchanged when that isn't needed or possible."""
    segs = []
    for ci, pc in enumerate(pieces):
        for si, sg in enumerate(pc or []):
            segs.append((ci, si, (sg[1], sg[2]) if sg[0] == "l" else tuple(sg[1:5])))
    if len(pieces) < 2 or len(segs) > max_segs:
        return pieces
    edges, rings = [], {}
    for ci, si, sg in segs:
        n = 1 if len(sg) == 2 else samples
        for k in range(n):
            t0, t1 = k / n, (k + 1) / n
            a = sg[0] if k == 0 else _seval(sg, t0)
            b = sg[-1] if k == n - 1 else _seval(sg, t1)
            if abs(b[0] - a[0]) + abs(b[1] - a[1]) < 1e-7:
                continue
            edges.append([a, b, ci, si, sg, t0, t1])
            rings.setdefault(ci, []).append(a)
    R = [r for r in rings.values() if len(r) > 2]
    # winding queries go through horizontal bands so each looks at few edges
    redges = []
    for r in R:
        n = len(r)
        for i in range(n):
            redges.append((r[i][0], r[i][1], r[(i + 1) % n][0], r[(i + 1) % n][1]))
    ylo = min(min(e[1], e[3]) for e in redges)
    yhi = max(max(e[1], e[3]) for e in redges)
    NB = 64
    bh = (yhi - ylo) / NB or 1.0
    bands = [[] for _ in range(NB)]
    for e in redges:
        b0 = max(0, min(NB - 1, int((min(e[1], e[3]) - ylo) / bh)))
        b1 = max(0, min(NB - 1, int((max(e[1], e[3]) - ylo) / bh)))
        for b in range(b0, b1 + 1):
            bands[b].append(e)

    def wind(p):
        w = 0
        px, py = p
        if py < ylo or py > yhi:
            return 0
        for ax, ay, bx, by in bands[max(0, min(NB - 1, int((py - ylo) / bh)))]:
            if ay <= py:
                if by > py and (bx - ax) * (py - ay) - (px - ax) * (by - ay) > 0:
                    w += 1
            elif by <= py and (bx - ax) * (py - ay) - (px - ax) * (by - ay) < 0:
                w -= 1
        return w

    # any overlap at all? an edge with filled area on both sides lies inside
    # the union; touching shapes have none of those
    scale = max(1.0, max(max(abs(e[0][0]), abs(e[0][1])) for e in edges))
    eps = max(1e-3, scale * 2e-5)

    def interior(e):
        dx, dy = e[1][0] - e[0][0], e[1][1] - e[0][1]
        l = math.hypot(dx, dy)
        mx, my = (e[0][0] + e[1][0]) / 2, (e[0][1] + e[1][1]) / 2
        nx, ny = -dy / l * eps, dx / l * eps
        return wind((mx + nx, my + ny)) != 0 and wind((mx - nx, my - ny)) != 0

    if not any(interior(e) for e in edges):
        return pieces
    # split edges where they cross or overlap
    E = len(edges)
    bb = [(min(e[0][0], e[1][0]), min(e[0][1], e[1][1]), max(e[0][0], e[1][0]), max(e[0][1], e[1][1])) for e in edges]
    order = sorted(range(E), key=lambda i: bb[i][0])
    cuts = [[] for _ in range(E)]
    for oi in range(E):
        i = order[oi]
        Ai = bb[i]
        for oj in range(oi + 1, E):
            j = order[oj]
            Bj = bb[j]
            if Bj[0] > Ai[2] + 1e-6:
                break
            if Bj[3] < Ai[1] - 1e-6 or Ai[3] < Bj[1] - 1e-6:
                continue
            e, f = edges[i], edges[j]
            rx, ry = e[1][0] - e[0][0], e[1][1] - e[0][1]
            sx, sy = f[1][0] - f[0][0], f[1][1] - f[0][1]
            den = rx * sy - ry * sx
            qx, qy = f[0][0] - e[0][0], f[0][1] - e[0][1]
            lr, ls = math.hypot(rx, ry), math.hypot(sx, sy)
            if abs(den) < 1e-9 * lr * ls:
                if abs(qx * ry - qy * rx) > 1e-6 * lr:
                    continue
                for pnt in (f[0], f[1]):
                    u = ((pnt[0] - e[0][0]) * rx + (pnt[1] - e[0][1]) * ry) / (lr * lr)
                    if 1e-7 < u < 1 - 1e-7:
                        cuts[i].append((u, pnt))
                for pnt in (e[0], e[1]):
                    u = ((pnt[0] - f[0][0]) * sx + (pnt[1] - f[0][1]) * sy) / (ls * ls)
                    if 1e-7 < u < 1 - 1e-7:
                        cuts[j].append((u, pnt))
                continue
            t = (qx * sy - qy * sx) / den
            u = (qx * ry - qy * rx) / den
            if t < -1e-9 or t > 1 + 1e-9 or u < -1e-9 or u > 1 + 1e-9:
                continue
            if t <= 1e-9:
                P = e[0]
            elif t >= 1 - 1e-9:
                P = e[1]
            elif u <= 1e-9:
                P = f[0]
            elif u >= 1 - 1e-9:
                P = f[1]
            else:
                P = (e[0][0] + rx * t, e[0][1] + ry * t)
            if 1e-9 < t < 1 - 1e-9:
                cuts[i].append((t, P))
            if 1e-9 < u < 1 - 1e-9:
                cuts[j].append((u, P))
    split = []
    for i, e in enumerate(edges):
        pa, ua = e[0], 0.0
        for u, pnt in sorted(cuts[i], key=lambda c: c[0]) + [(1.0, e[1])]:
            if u - ua < 1e-9:
                continue
            split.append([pa, pnt, e[2], e[3], e[4], e[5] + (e[6] - e[5]) * ua, e[5] + (e[6] - e[5]) * u])
            pa, ua = pnt, u
    key = lambda q: (round(q[0] * 1e4), round(q[1] * 1e4))
    kept, seen = [], set()
    for e in split:
        dx, dy = e[1][0] - e[0][0], e[1][1] - e[0][1]
        l = math.hypot(dx, dy)
        if l < 1e-9:
            continue
        mx, my = (e[0][0] + e[1][0]) / 2, (e[0][1] + e[1][1]) / 2
        nx, ny = -dy / l * eps, dx / l * eps
        il, ir = wind((mx + nx, my + ny)) != 0, wind((mx - nx, my - ny)) != 0
        if il == ir:
            continue
        if not il:
            e = [e[1], e[0], e[2], e[3], e[4], e[6], e[5]]
        k = (key(e[0]), key(e[1]))
        if k in seen:
            continue
        seen.add(k)
        kept.append(e)
    starts = {}
    for i, e in enumerate(kept):
        starts.setdefault(key(e[0]), []).append(i)
    used = [False] * len(kept)
    out_rings = []
    for st in range(len(kept)):
        if used[st]:
            continue
        ring, i, guard = [], st, 0
        while i is not None and not used[i] and guard < 100000:
            guard += 1
            used[i] = True
            ring.append(kept[i])
            cand = [j for j in starts.get(key(kept[i][1]), []) if not used[j]]
            if not cand:
                break
            if len(cand) == 1:
                i = cand[0]
                continue
            d0 = (kept[i][1][0] - kept[i][0][0], kept[i][1][1] - kept[i][0][1])
            best, ba = None, None
            for j in cand:
                d1 = (kept[j][1][0] - kept[j][0][0], kept[j][1][1] - kept[j][0][1])
                ang = math.atan2(d0[0] * d1[1] - d0[1] * d1[0], d0[0] * d1[0] + d0[1] * d1[1])
                if ba is None or -ang < ba:
                    ba, best = -ang, j
            i = best
        if len(ring) > 2 and key(ring[-1][1]) == key(ring[0][0]):
            out_rings.append(ring)
    if not out_rings:
        return pieces
    result = []
    for ring in out_rings:
        runs = []
        for e in ring:
            if runs and runs[-1][2] == e[2] and runs[-1][3] == e[3] and abs(runs[-1][6] - e[5]) < 1e-7:
                runs[-1][1] = e[1]
                runs[-1][6] = e[6]
            else:
                runs.append(list(e))
        if len(runs) > 1 and runs[0][2] == runs[-1][2] and runs[0][3] == runs[-1][3] and abs(runs[-1][6] - runs[0][5]) < 1e-7:
            runs[-1][1] = runs[0][1]
            runs[-1][6] = runs[0][6]
            runs.pop(0)
        pc = []
        for r in runs:
            a, b, sg = r[0], r[1], r[4]
            if len(sg) == 2:
                pc.append(("l", a, b))
            else:
                sub = _ssub(sg, r[5], r[6])
                pc.append(("c", a, sub[1], sub[2], b))
        pc = [sg for sg in pc if abs(sg[-1][0] - sg[1][0]) + abs(sg[-1][1] - sg[1][1]) > 1e-6 or sg[0] == "c"]
        if len(pc) >= 2:
            result.append(pc)
    return result or pieces


def _piece_rev(pc):
    out = []
    for sg in reversed(pc):
        out.append(("l", sg[2], sg[1]) if sg[0] == "l" else ("c", sg[4], sg[3], sg[2], sg[1]))
    return out


def _union_pieces(pieces, samples=8, max_segs=260):
    """Union with safety checks: contours are first given consistent
    directions (outer one way, holes the other), and the result is used only
    if it covers the same area as the input."""
    try:
        P = [pc for pc in pieces if pc and len(pc) >= 2]
        if len(P) < 2 or sum(len(pc) for pc in P) > max_segs:
            return pieces
        flat = [_flat(pc) for pc in P]
        areas = [_area(f) for f in flat]
        big = max(range(len(P)), key=lambda i: abs(areas[i]))
        sgn = 1 if areas[big] > 0 else -1
        fixed = []
        def probes(poly, area):  # points just inside poly, off any shared edge
            n = len(poly)
            out = []
            for i in range(0, n, max(1, n // 12)):
                a, b = poly[i], poly[(i + 1) % n]
                l = math.hypot(b[0] - a[0], b[1] - a[1])
                if l < 1e-6:
                    continue
                nx, ny = -(b[1] - a[1]) / l, (b[0] - a[0]) / l
                if area < 0:
                    nx, ny = -nx, -ny
                e = min(1.0, l * 0.05)
                out.append(((a[0] + b[0]) / 2 + nx * e, (a[1] + b[1]) / 2 + ny * e))
            return out
        prb = [probes(f, areas[i]) for i, f in enumerate(flat)]

        bbs = [_bbox([f]) for f in flat]

        def contains(j, i):  # most of contour i lies inside contour j
            a, b = bbs[j], bbs[i]
            if b[0] < a[0] - 1 or b[1] < a[1] - 1 or b[2] > a[2] + 1 or b[3] > a[3] + 1:
                return False
            pts = prb[i]
            return bool(pts) and sum(1 for q in pts if _pinside(q, flat[j])) > len(pts) * 0.6
        for i, pc in enumerate(P):
            depth = sum(1 for j in range(len(flat)) if j != i and abs(areas[j]) > abs(areas[i]) and contains(j, i))
            want = sgn if depth % 2 == 0 else -sgn
            fixed.append(pc if (areas[i] > 0) == (want > 0) else _piece_rev(pc))
        # the reference is what the parts look like as drawn (nonzero fill)
        bx0, by0, bx1, by1 = _bbox(flat)
        n = 48
        xs = [bx0 + (bx1 - bx0) * (gx + 0.5) / n for gx in range(n)]
        ys = [by0 + (by1 - by0) * (gy + 0.5) / n for gy in range(n)]

        def row(polys, y):
            cr = []
            for r in polys:
                m = len(r)
                for q in range(m):
                    ax, ay = r[q]
                    bx, by = r[(q + 1) % m]
                    if (ay <= y) != (by <= y):
                        cr.append((ax + (y - ay) * (bx - ax) / (by - ay), 1 if by > ay else -1))
            cr.sort()
            out, w, kk = [], 0, 0
            for x in xs:
                while kk < len(cr) and cr[kk][0] < x:
                    w += cr[kk][1]
                    kk += 1
                out.append(w != 0)
            return out

        ref = [row(flat, y) for y in ys]
        tot = sum(sum(r) for r in ref)

        def same(cand):
            if cand is None:
                return False
            fc = [_flat(pc) for pc in cand]
            diff = sum(sum(1 for a, b in zip(ra, row(fc, y)) if a != b) for ra, y in zip(ref, ys))
            return tot and diff / tot <= 0.02

        for trial in (fixed, P):
            res = _union_core(trial, samples, max_segs)
            if res is trial:
                return pieces  # nothing overlaps
            if same(res):
                return res
        return pieces  # merging didn't reproduce the drawing: keep the parts
    except Exception:
        return pieces


def _windn(p, polys):
    w = 0
    px, py = p
    for r in polys:
        n = len(r)
        for i in range(n):
            ax, ay = r[i]
            bx, by = r[(i + 1) % n]
            if ay <= py:
                if by > py and (bx - ax) * (py - ay) - (px - ax) * (by - ay) > 0:
                    w += 1
            elif by <= py and (bx - ax) * (py - ay) - (px - ax) * (by - ay) < 0:
                w -= 1
    return w


def _interior_point(poly, area):
    """A point just inside a contour (its first point may lie on another
    contour's edge, which makes inside tests unreliable)."""
    n = len(poly)
    best, bl = 0, -1.0
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        l = math.hypot(b[0] - a[0], b[1] - a[1])
        if l > bl:
            best, bl = i, l
    a, b = poly[best], poly[(best + 1) % n]
    if bl <= 0:
        return a
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    nx, ny = -(b[1] - a[1]) / bl, (b[0] - a[0]) / bl  # left of the edge
    if area < 0:
        nx, ny = -nx, -ny
    e = min(1.0, bl * 0.01)
    return (mx + nx * e, my + ny * e)


def _pinside(pt, poly):
    return _windn(pt, [poly]) != 0


def construct(font, cp, pen):
    """Draw a constructed letter into pen; returns its advance width or None."""
    fn = CONSTRUCT.get(cp)
    M = _measure(font)
    if not fn or not M:
        return None
    try:
        r = fn(font, M)
    except Exception:
        return None
    if not r:
        return None
    pieces, w = r
    try:  # one clean outline: overlapping parts merged
        pieces = _union_pieces(pieces)
    except Exception:
        pass
    sl = _slant(font)
    out = TransformPen(pen, (1, 0, sl, 1, -sl * _skew_center(font), 0)) if sl else pen
    # monospaced fonts keep every advance equal: squeeze to the common width
    try:
        if font["post"].isFixedPitch:
            mw = font.getGlyphSet()[font.getBestCmap()[ord("H")]].width
            if w and abs(w - mw) > 1:
                kx = mw / w
                out = TransformPen(out, (kx, 0, 0, 1, 0, 0))
                w = mw
    except Exception:
        pass
    for pc in pieces:
        if pc and len(pc) >= 2:
            _emit(out, pc)
    return int(w)


def _smallcap_scale(font):
    """(kx, ky) to shrink a capital to the font's x-height, or None if caps-only."""
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    if analyze(font)["capslike"]:
        return None
    xn, Hn = cmap.get(ord("x")), cmap.get(ord("H"))
    if not xn or not Hn:
        return None
    px, pH = _polys(gs, xn), _polys(gs, Hn)
    if not px or not pH:
        return None
    xh = _bbox(px)[3]
    cap = _bbox(pH)[3]
    if cap <= 0 or xh >= cap * 0.9:
        return None
    ky = xh / cap
    return min(1.0, ky * 1.12), ky

def cyr_lookalikes(font, st=None):
    """[(codepoint, glyph)] for missing Cyrillic letters that can reuse a Latin
    glyph. Empty for faux-Cyrillic fonts, whose Latin slots hold other shapes."""
    cmap = font.getBestCmap()
    if st is None:
        st = plan_ue(font)[2]
    sy, sc = st.get("Y", (0.0, 0.0))
    if sc > sy + 0.05 and sc >= 0.5:
        return []
    out = []
    caps = analyze(font)["capslike"]
    found = getattr(font, "_mn_found", {})
    for cp, lat in LOOKALIKES.items():
        if cp in found or cp - 0x20 in found:
            continue
        # caps fonts often put stylistic alternates in the lowercase slots
        # (e.g. a Λ-shaped 'a'); a Cyrillic lowercase there should match its capital
        up = LOOKALIKES.get(cp - 0x20) if 0x0430 <= cp <= 0x044F else None
        if caps and up and ord(up) in cmap:
            lat = up
        if cp not in cmap and ord(lat) in cmap:
            if cp == 0x0443 and "y" in st and st["y"][1] > st["y"][0] + 0.05 and st["y"][1] >= 0.5:
                continue
            out.append((cp, cmap[ord(lat)]))
    return out

def _copy(font, src, pen):
    font.getGlyphSet()[src].draw(pen)


def _rename(font, family):
    """New family name, keeping the font's own naming structure: "Poppins
    Light" becomes "Poppins MN Light", so the styles of one family don't
    overwrite each other when installed."""
    name = font["name"]
    old = (name.getDebugName(16) or name.getDebugName(1) or "").strip()
    sub = (name.getDebugName(17) or name.getDebugName(2) or "Regular").strip()
    ps = (family + "-" + sub).replace(" ", "")

    def swap(s):
        return s.replace(old, family, 1) if old and old in s else None

    fam1 = family
    for rec in list(name.names):
        nid = rec.nameID
        try:
            s = rec.toUnicode()
        except Exception:
            continue
        if nid in (1, 16):
            new = swap(s) or family
            if nid == 1:
                fam1 = new
        elif nid == 4:
            new = swap(s) or family + " " + sub
        elif nid == 6:
            new = ps
        elif nid == 3:
            new = s.replace(old, family) if old and old in s else ps
        else:
            continue
        name.setName(new, nid, rec.platformID, rec.platEncID, rec.langID)
    if "CFF " in font:
        cff = font["CFF "].cff
        cff.fontNames = [ps]
        td = cff.topDictIndex[0]
        td.rawDict["FamilyName"] = fam1
        td.FamilyName = fam1
        td.FullName = family + " " + sub
    return ps


# how a letter was actually made when it differs from the usual recipe
# ({code point: [sources, text]}); filled by build(), read by the page
HOW_NOTES = {}


def _note(cp, srcs, text):
    HOW_NOTES[cp] = [list(srcs), text]


def build(data, opts):
    """data: font bytes. opts: dict. Returns (bytes, ext, report)."""
    HOW_NOTES.clear()
    font = TTFont(io.BytesIO(data))
    flavor = font.flavor
    font.flavor = None
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    is_cff = "CFF " in font
    if is_cff and hasattr(font["CFF "].cff.topDictIndex[0], "ROS"):
        raise ValueError("CID-keyed CFF фонт дэмжигдэхгүй.")
    if not is_cff and "glyf" not in font:
        raise ValueError("Энэ фонтын формат дэмжигдэхгүй (glyf эсвэл CFF хүснэгт алга).")
    info = analyze(font)
    found = {} if opts.get("onlyOU") else _apply_faux(font)
    if found or getattr(font, "_mn_faux", None):
        cmap = font.getBestCmap()
    overwrite = opts.get("overwrite", False)

    src_O = _find(cmap, "О", "O")
    src_o = _find(cmap, "о", "o")
    # faux-Cyrillic fonts may put something else (e.g. Ф) in the "o" slot
    if src_o and src_O and src_o != src_O and ord("\u043e") not in cmap:
        so, sO = _silhouette(gs, src_o, holes=True), _silhouette(gs, src_O, holes=True)
        po, pO = _polys(gs, src_o), _polys(gs, src_O)
        same_h = po and pO and (_bbox(po)[3] - _bbox(po)[1]) >= 0.85 * (_bbox(pO)[3] - _bbox(pO)[1])
        if so and sO and same_h and _iou(so, sO) < 0.8:
            src_o = src_O
    src_Y = _find(cmap, "Y")
    report, plan = [], []
    if src_O:
        plan.append((0x04E8, "bar", src_O, opts.get("barU", 85), opts.get("offU", 0)))
    if src_o:
        plan.append((0x04E9, "bar", src_o, opts.get("barL", 85), opts.get("offL", 0)))
    up, lo, st = plan_ue(font, opts)
    if up and up[0] in ("fork", "xfork") and src_Y and opts.get("uUMode", "auto") == "auto" and _y_bent(font, src_Y):
        _note(0x04AE, [chr(_rev(cmap, up[1]) or 86), "I"],
              "Энэ фонтын Y нь у шиг муруй хөлтэй тул Ү-г " + chr(_rev(cmap, up[1]) or 86) + "-д I-ийн шулуун хөлийг нэмж хийлээ.")
    mapped = [] if opts.get("onlyOU") else cyr_lookalikes(font, st)
    for cp, g in ([] if opts.get("onlyOU") else found.items()):
        if cp not in cmap:
            mapped.append((cp, g))
            lcp = cp + 0x20 if 0x0410 <= cp <= 0x042F else None
            if lcp and lcp not in cmap and info["capslike"]:
                mapped.append((lcp, g))
    if up:
        plan.append((0x04AE, up[0], up[1], opts.get("fork", 100)))
    if lo:
        plan.append((0x04AF, lo[0], lo[1],
                     opts.get("fork", 100) if lo[0] in ("fork", "xfork") else opts.get("depth", 100)))

    order = list(font.getGlyphOrder())
    new_glyphs = {}
    for item in plan:
        cp, kind, src = item[0], item[1], item[2]
        if cp in cmap and not overwrite:
            report.append(f"{chr(cp)}: фонтод аль хэдийн байгаа тул алгаслаа")
            continue
        gname = TARGETS[cp]
        if gname in order and cmap.get(cp) != gname:
            gname = gname + ".mn"
        width = gs[src].width
        if is_cff:
            pen = T2CharStringPen(width, gs)
            draw_pen = pen
        else:
            pen = TTGlyphPen(gs)
            draw_pen = Cu2QuPen(pen, max_err=1.0, reverse_direction=False)
        if kind == "bar":
            _bar_glyph(font, src, item[3], item[4], draw_pen)
        elif kind == "stem":
            _stem_glyph(font, src, item[3], draw_pen)
        elif kind in ("fork", "xfork"):
            stem_src = _find(cmap, "I", "l", "\u0406")
            if cp == 0x04AF and not info["capslike"]:
                stem_src = _find(cmap, "l", "I")
            m = "v" if kind == "fork" else "x"
            if not (stem_src and _compose_fork(font, src, stem_src, item[3], draw_pen, m)):
                if is_cff:
                    pen = T2CharStringPen(width, gs)
                    draw_pen = pen
                else:
                    pen = TTGlyphPen(gs)
                    draw_pen = Cu2QuPen(pen, max_err=1.0, reverse_direction=False)
                _stem_glyph(font, src, item[3], draw_pen, fork=m)
        else:
            _copy(font, src, draw_pen)
        new_glyphs[gname] = (cp, src, width, pen)
        how = {"fork": "үсэгт шулуун хөл нэмж", "xfork": "үсгийн дээд хагаст хөл нэмж", "stem": "үсэгт доош сүүл нэмж",
               "bar": "үсэгт зураас нэмж"}.get(kind, "үсгийг хуулж")
        report.append(f"{chr(cp)}: «{chr(_rev(cmap, src))}» {how} үүсгэлээ")

    umap = {} if opts.get("onlyOU") else (opts.get("map") or {})
    no_kern = set()
    if umap:
        cmap_now = font.getBestCmap()
        done = []
        lower_jobs = []  # (lowercase cp, uppercase glyph, recipe, kern source)
        for key, m in umap.items():
            ucp = int(key)
            if ucp in cmap_now or not isinstance(m, dict):
                continue
            srcch, t, src2ch = m.get("src"), m.get("t", "none"), m.get("src2")
            if m.get("make"):
                lcp = ucp + 0x20 if 0x0410 <= ucp <= 0x042F else (0x0451 if ucp == 0x0401 else None)
                mapped[:] = [(c, g) for c, g in mapped if c not in (ucp, lcp)]
                gname = "uni%04X" % ucp
                if gname in order:
                    gname += ".mn"
                if is_cff:
                    pen = T2CharStringPen(0, gs)
                    dpen = pen
                else:
                    pen = TTGlyphPen(gs)
                    dpen = Cu2QuPen(pen, max_err=1.0, reverse_direction=False)
                width = construct(font, ucp, dpen)
                if not width:  # couldn't build it: fall back to a look-alike, if any
                    idea = MAP_IDEAS.get(ucp)
                    realmap = getattr(font, "_mn_realcmap", None) or cmap_now
                    alt = idea and idea[1] == "none" and (cmap_now.get(ord(idea[0])) or realmap.get(ord(idea[0])))
                    if alt:
                        mapped.append((ucp, alt))
                        if lcp and lcp not in cmap_now:
                            mapped.append((lcp, alt))
                        done.append(chr(ucp))
                    continue
                anysrc = cmap_now.get(ord("H")) or cmap_now.get(ord("I")) or list(cmap_now.values())[0]
                new_glyphs[gname] = (ucp, anysrc, width, pen)
                no_kern.add(gname)
                if lcp and lcp not in cmap_now:
                    lower_jobs.append((lcp, gname, ("make", ucp), anysrc))
                done.append(chr(ucp) + "⚙")
                continue
            realmap = getattr(font, "_mn_realcmap", None) or {}
            if not srcch or (ord(srcch[0]) not in cmap_now and ord(srcch[0]) not in realmap):
                continue
            src = cmap_now.get(ord(srcch[0])) or realmap[ord(srcch[0])]
            src2 = cmap_now.get(ord(src2ch[0])) if src2ch else None
            lcp = ucp + 0x20 if 0x0410 <= ucp <= 0x042F else (0x0451 if ucp == 0x0401 else None)
            mapped[:] = [(c, g) for c, g in mapped if c not in (ucp, lcp)]
            if t == "none" and not src2:
                mapped.append((ucp, src))
                lsrc = LOWER_LOOK.get(lcp)
                if lcp and lcp not in cmap_now:
                    if info["capslike"]:  # caps font: lowercase slots may hold alternates
                        mapped.append((lcp, src))
                    elif lsrc and ord(lsrc) in cmap_now:
                        mapped.append((lcp, cmap_now[ord(lsrc)]))
                    else:
                        lower_jobs.append((lcp, src, ("map", src, t, None), src))
                done.append(chr(ucp))
                continue
            gname = "uni%04X" % ucp
            if gname in order:
                gname += ".mn"
            if is_cff:
                pen = T2CharStringPen(0, gs)
                dpen = pen
            else:
                pen = TTGlyphPen(gs)
                dpen = Cu2QuPen(pen, max_err=1.0, reverse_direction=False)
            width = _map_glyph(font, src, t, src2, dpen)
            new_glyphs[gname] = (ucp, src, width, pen)
            no_kern.add(gname)
            if lcp and lcp not in cmap_now:
                lower_jobs.append((lcp, gname, ("map", src, t, src2), src))
            done.append(chr(ucp))
        sc = _smallcap_scale(font) if lower_jobs else None
        for lcp, upname, recipe, ksrc in lower_jobs:
            if not sc:
                mapped.append((lcp, upname))
                continue
            kx, ky = sc
            gname = "uni%04X" % lcp
            if gname in order:
                gname += ".mn"
            if is_cff:
                pen = T2CharStringPen(0, gs)
                dpen = pen
            else:
                pen = TTGlyphPen(gs)
                dpen = Cu2QuPen(pen, max_err=1.0, reverse_direction=False)
            tp = TransformPen(dpen, (kx, 0, 0, ky, 0, 0))
            if recipe[0] == "make":
                w = construct(font, recipe[1], tp)
            else:
                w = _map_glyph(font, recipe[1], recipe[2], recipe[3], tp)
            if not w:
                mapped.append((lcp, upname))
                continue
            new_glyphs[gname] = (lcp, ksrc, int(round(w * kx)), pen)
            no_kern.add(gname)
        if done:
            report.append("Кирилл үсэг нэмэв: " + " ".join(done)
                          + (" (жижиг үсгийг жижиг том үсгээр)" if sc else ""))

    if st.get("Y") and any(st["Y"]):
        bad = st["Y"][1] > st["Y"][0] + 0.05 and st["Y"][1] >= 0.5
        report.append(f"Фонтын «Y» үсэг: Y-тэй {st['Y'][0]:.0%}, Ч-тэй {st['Y'][1]:.0%} төстэй"
                      + (" → Ч хэлбэртэй тул Ү-г өөр үсгээс угсарлаа" if bad else ""))
    if mapped:
        report.append("Латинтай адил хэлбэртэй кирилл үсгийг холбов: "
                      + " ".join(chr(cp) for cp, _ in mapped))
    if not new_glyphs and not mapped:
        return None, None, report

    for gname in new_glyphs:
        if gname not in order:
            order.append(gname)
    font.setGlyphOrder(order)

    if is_cff:
        cff = font["CFF "].cff
        td = cff.topDictIndex[0]
        cs = td.CharStrings
        for gname, (cp, src, width, pen) in new_glyphs.items():
            priv = td.Private if hasattr(td, "Private") else None
            dflt = getattr(priv, "defaultWidthX", 0) if priv is not None else 0
            nom = getattr(priv, "nominalWidthX", 0) if priv is not None else 0
            pen._width = None if width == dflt else width - nom
            c = pen.getCharString(private=priv, globalSubrs=cff.GlobalSubrs)
            if gname in cs.charStrings:
                idx = cs.charStrings[gname]
                if cs.charStringsAreIndexed:
                    cs.charStringsIndex.items[idx] = c
                else:
                    cs.charStrings[gname] = c
            elif cs.charStringsAreIndexed:
                cs.charStringsIndex.append(c)
                cs.charStrings[gname] = len(cs.charStringsIndex) - 1
                td.charset.append(gname)
            else:
                cs.charStrings[gname] = c
                td.charset.append(gname)
    else:
        glyf = font["glyf"]
        for gname, (cp, src, width, pen) in new_glyphs.items():
            g = pen.glyph()
            g.recalcBounds(glyf)
            glyf[gname] = g

    hmtx = font["hmtx"]
    for gname, (cp, src, width, pen) in new_glyphs.items():
        lsb = hmtx[src][1]
        if not is_cff:
            g = font["glyf"][gname]
            lsb = getattr(g, "xMin", 0) if g.numberOfContours else 0
        hmtx[gname] = (width, lsb)
        if "vmtx" in font and src in font["vmtx"].metrics:
            font["vmtx"][gname] = font["vmtx"][src]
    if is_cff:
        # recompute lsb from actual outlines
        gs2 = font.getGlyphSet()
        for gname, (cp, src, width, pen) in new_glyphs.items():
            polys = _polys(gs2, gname)
            if polys:
                hmtx[gname] = (width, round(_bbox(polys)[0]))

    for t in font["cmap"].tables:
        if t.isUnicode() and t.format in (4, 6, 12, 13, 0):
            if t.format in (0, 6):
                continue
            for gname, (cp, *_r) in new_glyphs.items():
                t.cmap[cp] = gname
            for cp, gname in mapped:
                t.cmap.setdefault(cp, gname)
    if "post" in font and font["post"].formatType == 2.0:
        pass  # names come from glyph order on compile
    if "gvar" in font:  # variable TTF: new glyphs get no variations
        for gname in new_glyphs:
            font["gvar"].variations[gname] = []
    for tag in ("hdmx", "LTSH", "VDMX", "DSIG", "HVAR", "VVAR"):
        if tag in font:
            del font[tag]

    if opts.get("family"):
        _rename(font, opts["family"].strip())

    # copy kerning of the source glyphs (old-style kern table only)
    if "kern" in font:
        for st in font["kern"].kernTables:
            if not hasattr(st, "kernTable"):
                continue
            kt = st.kernTable
            src_map = {g: [n for n, v in new_glyphs.items() if v[1] == g and n not in no_kern]
                       for g in {v[1] for v in new_glyphs.values()}}
            add = {}
            for (l, r), v in kt.items():
                for nl in [l] + src_map.get(l, []):
                    for nr in [r] + src_map.get(r, []):
                        if (nl, nr) != (l, r):
                            add[(nl, nr)] = v
            kt.update(add)

    out = io.BytesIO()
    font.save(out)
    ext = "otf" if is_cff else "ttf"
    return out.getvalue(), ext, report


def _rev(cmap, gname):
    for k, v in cmap.items():
        if v == gname:
            return k
    return ord("?")


# ---------- hand editing ----------
def _metrics(font):
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()

    def top(ch):
        g = cmap.get(ord(ch))
        if not g:
            return None
        b = BoundsPen(gs)
        gs[g].draw(b)
        return round(b.bounds[3]) if b.bounds else None

    upm = font["head"].unitsPerEm
    hh = font["hhea"]
    return {"upm": upm, "asc": hh.ascent, "desc": hh.descent,
            "cap": top("H") or top("I") or round(upm * 0.7),
            "xh": top("x") or top("o") or None}


def glyph_outline(data, cp):
    """Contours of the glyph for codepoint cp as point lists [x, y, kind]
    (kind: 'on', 'q' quadratic or 'c' cubic off-curve), plus metrics."""
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    font = TTFont(io.BytesIO(data))
    cmap = font.getBestCmap()
    gname = cmap.get(cp)
    gs = font.getGlyphSet()
    if not gname:
        # a letter the font doesn't have: an empty glyph to draw into, as wide
        # as a typical letter of the same case
        lower = chr(cp).islower()
        ref = next((cmap[c] for c in ((ord("n"), ord("o"), ord("H")) if lower else (ord("H"), ord("O"), ord("n")))
                    if c in cmap and cmap[c] in gs), None)
        w = gs[ref].width if ref else int(font["head"].unitsPerEm * 0.6)
        out = _metrics(font)
        out.update({"cp": cp, "width": w, "contours": [], "missing": True})
        return out
    pen = DecomposingRecordingPen(gs)
    gs[gname].draw(pen)
    contours, cur = [], None
    for op, args in pen.value:
        if op == "moveTo":
            cur = [[round(args[0][0]), round(args[0][1]), "on"]]
        elif op == "lineTo":
            cur.append([round(args[0][0]), round(args[0][1]), "on"])
        elif op == "curveTo":
            for p in args[:-1]:
                cur.append([round(p[0]), round(p[1]), "c"])
            cur.append([round(args[-1][0]), round(args[-1][1]), "on"])
        elif op == "qCurveTo":
            pts = list(args)
            closed_off = pts[-1] is None
            if closed_off:  # contour made only of off-curve points
                pts = pts[:-1]
                cur = []
                pts = pts + [pts[0]]
                for i in range(len(pts) - 1):
                    a, b = pts[i], pts[i + 1]
                    cur.append([round(a[0]), round(a[1]), "q"])
                    cur.append([round((a[0] + b[0]) / 2), round((a[1] + b[1]) / 2), "on"])
                continue
            offs, end = pts[:-1], pts[-1]
            for i, p in enumerate(offs):  # one off-curve per segment: make implied points explicit
                cur.append([round(p[0]), round(p[1]), "q"])
                if i < len(offs) - 1:
                    n = offs[i + 1]
                    cur.append([round((p[0] + n[0]) / 2), round((p[1] + n[1]) / 2), "on"])
            cur.append([round(end[0]), round(end[1]), "on"])
        elif op in ("closePath", "endPath"):
            if cur:
                if len(cur) > 1 and cur[-1][2] == "on" and cur[-1][:2] == cur[0][:2]:
                    cur.pop()
                contours.append(cur)
            cur = None
    if cur:
        contours.append(cur)
    out = _metrics(font)
    out.update({"cp": cp, "width": gs[gname].width, "contours": contours})
    return out


def font_cps(data):
    """Every character the font draws (for the editor's "other characters")."""
    return sorted(TTFont(io.BytesIO(data)).getBestCmap())


def present_cps(data, cps):
    cmap = TTFont(io.BytesIO(data)).getBestCmap()
    return [c for c in cps if c in cmap]


def _draw_points(pen, contour):
    pts = contour
    n = len(pts)
    start = next((i for i, p in enumerate(pts) if p[2] == "on"), None)
    if start is None or n < 2:
        return
    seq = pts[start:] + pts[:start] + [pts[start]]
    pen.moveTo(tuple(seq[0][:2]))
    offs = []
    for p in seq[1:]:
        if p[2] != "on":
            offs.append(p)
            continue
        xy = tuple(p[:2])
        if not offs:
            pen.lineTo(xy)
        elif offs[0][2] == "c" and len(offs) == 2:
            pen.curveTo(tuple(offs[0][:2]), tuple(offs[1][:2]), xy)
        elif offs[0][2] == "c":
            pen.qCurveTo(*[tuple(o[:2]) for o in offs], xy) if len(offs) == 1 else \
                pen.curveTo(*[tuple(o[:2]) for o in offs[:2]], xy)
        else:
            pen.qCurveTo(*[tuple(o[:2]) for o in offs], xy)
        offs = []
    pen.closePath()


def _lower_of(cp):
    if 0x0410 <= cp <= 0x042F:
        return cp + 0x20
    if 0x0400 <= cp <= 0x040F:
        return cp + 0x50
    return {0x04E8: 0x04E9, 0x04AE: 0x04AF}.get(cp)


def apply_edits(data, edits):
    """edits: {cp: {"width": w, "contours": [...]}} drawn by hand. Each becomes
    a new glyph so that shared Latin glyphs stay as they were."""
    font = TTFont(io.BytesIO(data))
    font.flavor = None
    is_cff = "CFF " in font
    gs = font.getGlyphSet()
    order = list(font.getGlyphOrder())
    hmtx = font["hmtx"]
    done = {}
    for key, e in edits.items():
        cp = int(key)
        gname = "uni%04X.ed" % cp
        width = int(round(e.get("width", 500)))
        contours = [c for c in e.get("contours", []) if len(c) >= 2]
        if is_cff:
            pen = T2CharStringPen(width, gs)
            dpen = pen
        else:
            pen = TTGlyphPen(gs)
            dpen = Cu2QuPen(pen, max_err=1.0, reverse_direction=False)
        for c in contours:
            _draw_points(dpen, c)
        if gname not in order:
            order.append(gname)
        done[gname] = (cp, width, pen)
    if not done:
        return data
    font.setGlyphOrder(order)
    if is_cff:
        cff = font["CFF "].cff
        td = cff.topDictIndex[0]
        cs = td.CharStrings
        priv = td.Private if hasattr(td, "Private") else None
        dflt = getattr(priv, "defaultWidthX", 0) if priv is not None else 0
        nom = getattr(priv, "nominalWidthX", 0) if priv is not None else 0
        for gname, (cp, width, pen) in done.items():
            pen._width = None if width == dflt else width - nom
            c = pen.getCharString(private=priv, globalSubrs=cff.GlobalSubrs)
            if gname in cs.charStrings:
                if cs.charStringsAreIndexed:
                    cs.charStringsIndex.items[cs.charStrings[gname]] = c
                else:
                    cs.charStrings[gname] = c
            elif cs.charStringsAreIndexed:
                cs.charStringsIndex.append(c)
                cs.charStrings[gname] = len(cs.charStringsIndex) - 1
                td.charset.append(gname)
            else:
                cs.charStrings[gname] = c
                td.charset.append(gname)
        for gname, (cp, width, pen) in done.items():
            hmtx[gname] = (width, 0)
        gs2 = font.getGlyphSet()
        for gname, (cp, width, pen) in done.items():
            polys = _polys(gs2, gname)
            hmtx[gname] = (width, round(_bbox(polys)[0]) if polys else 0)
    else:
        glyf = font["glyf"]
        for gname, (cp, width, pen) in done.items():
            g = pen.glyph()
            g.recalcBounds(glyf)
            glyf[gname] = g
            hmtx[gname] = (width, getattr(g, "xMin", 0) if g.numberOfContours else 0)
    if "vmtx" in font:
        some = next(iter(font["vmtx"].metrics.values()), (0, 0))
        for gname in done:
            font["vmtx"][gname] = some
    if "gvar" in font:
        for gname in done:
            font["gvar"].variations[gname] = []
    # The lowercase of an edited capital follows the edit when the font drew
    # the two exactly alike (caps fonts), unless it was edited itself.
    # Latin letters keep their own shape.
    best = font.getBestCmap() or {}
    edited_cps = {cp for (cp, *_r) in done.values()}
    gs0 = TTFont(io.BytesIO(data)).getGlyphSet()

    def _rec(g):
        try:
            p = RecordingPen()
            gs0[g].draw(p)
            return p.value, gs0[g].width
        except Exception:
            return None

    follow = {}
    for gname, (cp, *_r) in done.items():
        g0 = best.get(cp)
        lo = _lower_of(cp)
        if g0 is None:
            # a capital drawn from nothing: a lowercase that is missing too
            # gets the same drawing rather than staying empty
            if lo and lo not in edited_cps and lo not in best:
                follow[lo] = gname
            continue
        if lo and lo not in edited_cps and lo in best:
            if best[lo] == g0:
                follow[lo] = gname
            else:
                a = _rec(g0)
                if a is not None and a == _rec(best[lo]):
                    follow[lo] = gname
    for t in font["cmap"].tables:
        if t.isUnicode() and t.format in (4, 12, 13):
            for gname, (cp, *_r) in done.items():
                t.cmap[cp] = gname
            for ocp, gname in follow.items():
                if ocp in t.cmap or ocp not in best:
                    t.cmap[ocp] = gname
    for tag in ("hdmx", "LTSH", "VDMX", "DSIG", "HVAR", "VVAR"):
        if tag in font:
            del font[tag]
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def build_all(data, opts, edits):
    """build() and then the hand edits. Returns (final bytes, base bytes, ext)."""
    out, ext, rep = build(data, opts)
    base = out if out is not None else data
    mp = (opts or {}).get("map") or {}
    if mp and not (opts or {}).get("onlyOU"):
        have = TTFont(io.BytesIO(base)).getBestCmap() or {}
        for k, v in mp.items():
            cp = int(k)
            if v and cp not in have:
                _note(cp, [], "FAIL")
    if edits:
        out = apply_edits(base, edits)
        ext = "otf" if out[:4] == b"OTTO" else "ttf"
    return (out or b""), base, (ext or "")


def to_woff(data):
    """The font as WOFF (zlib), for the public library."""
    font = TTFont(io.BytesIO(data))
    font.flavor = "woff"
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def zip_one(name, data):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, data)
    return buf.getvalue()


def _faux_info(font):
    caps = analyze(font)["capslike"]
    fx = faux_fix(font)
    if fx:
        _apply_faux(font)
    return {"mapped": "".join(chr(cp) for cp, _ in cyr_lookalikes(font)),
            "palette": map_palette(font),
            "suggest": map_suggest(font),
            "fauxFound": "".join(f"{ch}→{l} " for ch, l in fx[2].items() if ch.isupper() or not caps
                                 or ch.upper() not in fx[2]).strip() if fx else ""}


def font_info(data):
    font = TTFont(io.BytesIO(data))
    n = font["name"]
    cmap = font.getBestCmap()
    return {
        "family": (n.getDebugName(16) or n.getDebugName(1) or "Font").strip(),
        "style": (n.getDebugName(17) or n.getDebugName(2) or "Regular").strip(),
        "glyphs": len(font.getGlyphOrder()),
        "format": "OTF (CFF)" if "CFF " in font else ("TTF" if "glyf" in font else "?"),
        "flavor": font.flavor or "",
        "has": {chr(c): c in cmap for c in TARGETS},
        "capslike": analyze(font)["capslike"],
        "ue": [[k, chr(_rev(cmap, n))] if k else None for k, n in
               [p if p else (None, None) for p in plan_ue(font)[:2]]],
        "cyr": sum(1 for c in range(0x0410, 0x0450) if c in cmap),
        **_faux_info(font),
        "cyrMissing": "".join(chr(c) for c in range(0x0410, 0x0450) if c not in cmap),
    }
