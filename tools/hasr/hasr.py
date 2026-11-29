#!/usr/bin/env python3
"""hasr.py — wall-area quantity takeoff from an AutoCAD DXF (حصر مساحات الحوائط).

Layer convention (draw these in AutoCAD before exporting the DXF):
  HASR-WALL  closed polylines around each elevation (or each rectangle of it). A TEXT/MTEXT
             inside names it ("الواجهة 1"); pieces with the same name are one element.
  HASR-OPEN  closed polylines around openings (optional label inside: "شباك", "باب" ...).
  HASR-PLAN  closed plan outlines of walls drawn only in plan (mosque, fence ...). The text
             inside gives the name and parameters: "المسجد ارتفاع 6.5", "السور ارتفاع 2.8
             أوجه 2 بوابة 3.05". Area = (perimeter - gates) x height x faces.
Window hatches (patterns in --open-hatch) inside a wall are taken as openings automatically,
and with --auto-holes the unhatched rectangular gaps inside a hatched wall too.

Output (in --out): <name>_hasr.dxf (net hatches on layer QTY-AREA whose total area equals the
table, wall developments for plan items, readable dimensions, table, Arabic MTEXT, code page
ANSI_1256), <name>_hasr.xlsx (formulas), <name>_report.json, optional preview PNG.
Needs: ezdxf, shapely, openpyxl (matplotlib for --preview).
"""
import argparse, json, math, os, re, sys
from decimal import Decimal, ROUND_HALF_UP

import ezdxf
from ezdxf import bbox as ebbox, path as epath
from ezdxf.enums import MTextEntityAlignment as MA
from shapely.geometry import Polygon, box, Point
from shapely.ops import unary_union

AR_NUM = str.maketrans('٠١٢٣٤٥٦٧٨٩٫', '0123456789.')


def f2(x):
    return f"{Decimal(repr(round(x, 6))).quantize(Decimal('0.01'), ROUND_HALF_UP):,}"


def norm_layer(s):
    return (s or '').upper()


# ---------------------------------------------------------------- reading
def poly_of(e):
    """Closed polyline -> shapely Polygon, else None."""
    t = e.dxftype()
    if t == 'LWPOLYLINE':
        if not e.closed and len(e) > 2 and Point(e[0][:2]).distance(Point(e[-1][:2])) > 1e-6:
            return None
        pts = [(p[0], p[1]) for p in e.get_points('xy')]
    elif t == 'POLYLINE':
        if not e.is_closed:
            return None
        pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
    else:
        return None
    if len(pts) < 3:
        return None
    if Point(pts[0]).distance(Point(pts[-1])) < 1e-9:
        pts = pts[:-1]
    p = Polygon(pts)
    return p if p.is_valid else p.buffer(0)


def hatch_poly(h):
    g = None
    for bp in h.paths.rendering_paths(h.dxf.hatch_style):
        pts = [(v.x, v.y) for v in epath.from_hatch_boundary_path(bp).flattening(0.005)]
        if len(pts) > 2:
            q = Polygon(pts).buffer(0)
            g = q if g is None else g.symmetric_difference(q)
    return g


def text_of(e):
    if e.dxftype() == 'MTEXT':
        s, p = e.plain_text(), e.dxf.insert
    else:
        s, p = e.dxf.text, e.dxf.insert
    return s.strip().translate(AR_NUM), Point(p.x, p.y)


NUM = r'([0-9]+(?:\.[0-9]+)?)'
RX_H = re.compile(r'(?:الارتفاع|ارتفاع|ارتفاعه|h)\s*[=:]?\s*' + NUM + r'\s*(سم|cm|م|m)?', re.I)
RX_F = re.compile(r'(?:وجهين|الأوجه|أوجه|اوجه|وجه|faces?)\s*[=:]?\s*' + NUM + '?', re.I)
RX_G = re.compile(r'(?:بوابة|بوابه|فتحة|خصم|gate)\s*[=:]?\s*' + NUM, re.I)


def parse_label(s):
    h = None
    m = RX_H.search(s)
    if m:
        h = float(m.group(1))
        if (m.group(2) or '').lower() in ('سم', 'cm'):
            h /= 100
    faces = 1
    m = RX_F.search(s)
    if m:
        faces = int(float(m.group(1))) if m.group(1) else (2 if 'وجهين' in m.group(0) else 1)
    gates = [float(x) for x in RX_G.findall(s)]
    name = RX_G.sub('', RX_F.sub('', RX_H.sub('', s)))
    name = re.sub(r'\s+', ' ', name).strip(' -،,:')
    return name, h, faces, gates


def rect_dims(p):
    """(w, h) rounded to 6 decimals when the polygon is an axis-aligned rectangle, else None."""
    env = p.envelope
    if abs(env.area - p.area) > 1e-6 * max(1, p.area):
        return None
    x0, y0, x1, y1 = p.bounds
    return round(x1 - x0, 6), round(y1 - y0, 6)


# ---------------------------------------------------------------- core
def takeoff(doc, a, log):
    msp = doc.modelspace()
    texts = [text_of(e) for e in msp.query('TEXT MTEXT') if norm_layer(e.dxf.layer).startswith('HASR')]

    def label_in(poly):
        hits = [s for s, pt in texts if poly.buffer(1e-6).contains(pt)]
        return hits[0] if hits else None

    walls, plans, opens = [], [], []
    for e in msp.query('LWPOLYLINE POLYLINE'):
        L = norm_layer(e.dxf.layer)
        if L not in ('HASR-WALL', 'HASR-PLAN', 'HASR-OPEN'):
            continue
        p = poly_of(e)
        if p is None or p.area <= 0:
            log.append(f'تجاهلت خطاً غير مغلق على الطبقة {e.dxf.layer}')
            continue
        lab = label_in(p)
        if L == 'HASR-WALL':
            walls.append((lab, p))
        elif L == 'HASR-PLAN':
            plans.append((lab, p, e))
        else:
            opens.append((lab or 'فتحة', p))
    for e in msp.query('HATCH'):
        if norm_layer(e.dxf.layer) == 'HASR-WALL':
            p = hatch_poly(e)
            if p is not None:
                walls.append((label_in(p), p))
    if not walls and not plans:
        raise SystemExit('لا توجد خطوط على الطبقات HASR-WALL أو HASR-PLAN — راجع README.md')

    # ---- walls grouped by name
    groups, order, loose, piece_item = {}, [], [], {}
    for lab, p in sorted(walls, key=lambda w: (-w[1].bounds[3], w[1].bounds[0])):
        name = None
        if lab:
            nm_, _, it_ = lab.partition('|')        # "الواجهة 1 | اسم البند" names this piece's row
            name = parse_label(nm_)[0] or None
            if it_.strip():
                piece_item[id(p)] = it_.strip()
        if not name:
            loose.append(p); continue
        if name not in groups:
            groups[name] = []; order.append(name)
        groups[name].append(p)
    # unnamed pieces join the named element they touch (also through other unnamed pieces)
    changed = True
    while loose and changed:
        changed = False
        for p in list(loose):
            near = [g for g in order if any(p.distance(q) < 1e-3 for q in groups[g])]
            if near:
                groups[near[0]].append(p); loose.remove(p); changed = True
    while loose:
        p = loose.pop(0); name = f'واجهة {len(order) + 1}'
        groups[name] = [p]; order.append(name)
        changed = True
        while changed:
            changed = False
            for q in list(loose):
                if any(q.distance(r) < 1e-3 for r in groups[name]):
                    groups[name].append(q); loose.remove(q); changed = True
        log.append(f'{name}: حدود بدون نص اسم — سمّيتها تلقائياً')

    # ---- openings from hatches
    pats = {x.strip().upper() for x in a.open_hatch.split(',') if x.strip()}
    deco = []
    for e in msp.query('HATCH'):
        L = norm_layer(e.dxf.layer)
        if L.startswith('HASR') or L.startswith('QTY'):
            continue
        p = hatch_poly(e)
        if p is None or p.area <= 0:
            continue
        if e.dxf.pattern_name.upper() in pats:
            nm = 'فتحة' if e.dxf.pattern_name.upper() == 'SOLID' else 'شباك'
            # one hatch may hold many windows: each separate part is one opening
            for part in (p.geoms if hasattr(p, 'geoms') else [p]):
                if not any(o[1].intersection(part).area > 0.5 * part.area for o in opens):
                    bx = part.bounds
                    nm_p = 'باب / فتحة' if nm == 'شباك' and bx[3] - bx[1] >= 2.0 else nm
                    opens.append((nm_p, part))
        deco.append(p)
    deco_u = unary_union(deco) if deco else None

    rows, nets, report = [], {}, {'elements': {}}
    for g in order:
        G = unary_union(groups[g])
        overlap = sum(q.area for q in groups[g]) - G.area
        if overlap > 1e-4:
            log.append(f'{g}: أجزاء الحدود متداخلة بمساحة {overlap:.3f} م2 — حُسبت مرة واحدة')
        O = []
        for nm, p in opens:
            c = p.representative_point()
            if G.contains(c):
                q = p.intersection(G)
                if q.area > 1e-6:
                    O.append((nm, q))
        if a.auto_holes and deco_u is not None:
            holes = G.difference(unary_union([deco_u] + [q for _, q in O]))
            # morphological opening: cut the hair-thin slivers between outlines and hatches
            holes = holes.buffer(-0.02, join_style=2).buffer(0.02, join_style=2)
            hs = list(holes.geoms) if hasattr(holes, 'geoms') else [holes]
            if sum(h.area for h in hs) > 0.5 * G.area:
                log.append(f'{g}: الجزء غير المهشّر أكبر من نصف الواجهة — لم أستخرج فتحات تلقائية منها')
            else:
                for h in hs:
                    if h.area < a.min_hole:
                        continue
                    env = h.minimum_rotated_rectangle
                    x0, y0, x1, y1 = h.bounds
                    if h.area / env.area < 0.9 or min(x1 - x0, y1 - y0) < a.min_side:
                        continue
                    O.append(('فتحة', box(x0, y0, x1, y1).intersection(G)))
        # remove overlaps between openings (first wins)
        clean, acc = [], None
        for nm, q in O:
            if acc is not None:
                q = q.difference(acc)
            if q.area > 1e-6:
                clean.append((nm, q))
                acc = q if acc is None else acc.union(q)
        N = G.difference(acc) if acc is not None else G
        nets[g] = N
        # gross rows
        for k, q in enumerate(sorted(groups[g], key=lambda q: (q.bounds[0], q.bounds[1])), 1):
            d = rect_dims(q)
            item = piece_item.get(id(q)) or ('حدود الواجهة' if len(groups[g]) == 1 else f'الجزء {k}')
            rows.append(dict(g=g, item=item, n=1, L=d[0] if d else None, H=d[1] if d else None,
                             faces=1, sign=1, area=q.area))
        if overlap > 1e-4:
            rows.append(dict(g=g, item='تصحيح تداخل الأجزاء', n=1, L=None, H=None, faces=1, sign=-1, area=overlap))
        # opening rows grouped by name and size
        grp = {}
        for nm, q in clean:
            d = rect_dims(q)
            key = (nm, round(d[0], 4), round(d[1], 4)) if d else (nm, None, round(q.area, 4))
            grp.setdefault(key, []).append(q)
        for (nm, w, h), qs in sorted(grp.items(), key=lambda kv: (kv[0][0], -(kv[0][1] or 0))):
            exact = sum(q.area for q in qs)
            if w is not None and abs(len(qs) * w * h - exact) > 1e-3:
                # same name and rounded size but not identical: list them one by one
                for q in qs:
                    d = rect_dims(q)
                    rows.append(dict(g=g, item=f'خصم {nm}', n=1, L=d[0], H=d[1], faces=1, sign=-1, area=q.area))
                continue
            rows.append(dict(g=g, item=f'خصم {nm}', n=len(qs), L=w, H=h if w is not None else None,
                             faces=1, sign=-1, area=exact))
        report['elements'][g] = dict(gross=G.area, openings=sum(q.area for _, q in clean), net=N.area,
                                     n_openings=len(clean))

    # ---- plan items
    plan_items = []
    for lab, p, e in sorted(plans, key=lambda t: (-t[1].bounds[3], t[1].bounds[0])):
        name, h, faces, gates = parse_label(lab or '')
        name = name or f'مسقط {len(plan_items) + 1}'
        if h is None:
            log.append(f'{name}: لا يوجد ارتفاع في النص داخل المسقط — اكتب مثلاً «ارتفاع 3» — تم تخطيه')
            continue
        coords = list(p.exterior.coords)
        edges = [math.dist(coords[i], coords[i + 1]) for i in range(len(coords) - 1)]
        plan_items.append(dict(name=name, h=h, faces=faces, gates=gates, edges=edges, poly=p))

    def plan_area(pi):
        return (sum(pi['edges']) - sum(pi['gates'])) * pi['h'] * pi['faces']

    walls_total = sum(r['sign'] * r['area'] for r in rows)
    adjusted = None
    if a.target is not None and a.adjust:
        hit = [pi for pi in plan_items if a.adjust in pi['name']]
        if not hit:
            raise SystemExit(f'--adjust «{a.adjust}» لا يطابق اسم أي مسقط على HASR-PLAN')
        pi = hit[0]
        rest = walls_total + sum(plan_area(x) for x in plan_items if x is not pi)
        per = (sum(pi['edges']) - sum(pi['gates'])) * pi['faces']
        exact = (a.target - rest) / per
        # fewest decimals (2..6) that still lands on the target to the displayed cent
        new_h = next((round(exact, k) for k in range(2, 7) if abs(round(exact, k) * per + rest - a.target) < 0.005),
                     round(exact, 6))
        if new_h <= 0:
            raise SystemExit('الإجمالي المطلوب أقل من بقية العناصر — لا يمكن الوصول له بتعديل الارتفاع')
        adjusted = dict(name=pi['name'], old=pi['h'], new=new_h)
        pi['h'] = new_h
    for pi in plan_items:
        L = sum(pi['edges']) - sum(pi['gates'])
        txt = 'المحيط' + (f' - {"+".join(f2(x) for x in pi["gates"])} فتحات' if pi['gates'] else '')
        if adjusted and adjusted['name'] == pi['name']:
            txt += f' (ارتفاع معدّل من {adjusted["old"]:g})'
        rows.append(dict(g=pi['name'], item=txt, n=1, L=L, H=pi['h'], faces=pi['faces'], sign=1,
                         area=plan_area(pi), adj=bool(adjusted and adjusted['name'] == pi['name'])))
        order.append(pi['name'])
        report['elements'][pi['name']] = dict(gross=plan_area(pi), openings=0, net=plan_area(pi))
    total = sum(r['sign'] * r['area'] for r in rows)
    report.update(total=total, target=a.target, diff=None if a.target is None else total - a.target,
                  adjusted=adjusted)
    return order, rows, nets, plan_items, total, report


# ---------------------------------------------------------------- writing DXF
def write_dxf(doc, a, order, rows, nets, plan_items, total, log):
    msp = doc.modelspace()
    doc.encoding = 'cp1256'
    for n, c in (('QTY-AREA', 30), ('QTY-DIM', 1), ('QTY-TABLE', 7), ('QTY-NOTES', 5)):
        if n not in doc.layers:
            doc.layers.add(n, color=c)
    for e in list(msp.query('*')):
        if norm_layer(e.dxf.layer).startswith('QTY'):
            msp.delete_entity(e)        # re-run safe
    for lay in doc.layers:              # the preparation layers stay in the file, switched off
        if norm_layer(lay.dxf.name).startswith('HASR'):
            lay.off()

    def ar(s):
        return '{\\fArial|b0|i0|c178|p34;' + s + '}'

    def mt(s, p, h, color=5, layer='QTY-NOTES', att=MA.MIDDLE_CENTER):
        t = msp.add_mtext(ar(s), dxfattribs={'layer': layer, 'char_height': h, 'style': 'Standard', 'color': color})
        t.set_location(p, attachment_point=att)

    # text height from the size of the elements
    def th(poly, k):
        x0, y0, x1, y1 = poly.bounds
        return max(0.1, round(k * max(x1 - x0, y1 - y0), 2))
    allp = unary_union([*nets.values(), *[pi['poly'] for pi in plan_items]])
    X0, Y0, X1, Y1 = allp.bounds
    base_h = a.text or (min(th(n, 0.006) for n in nets.values()) if nets else th(allp, 0.004))

    # dimension styles: 2 decimals, height by the element the dimension belongs to
    styles = {}

    def dstyle(h):
        name = f'QTY-DIM-{h:.2f}'
        if name not in styles:
            if name in doc.dimstyles:
                doc.dimstyles.remove(name)
            s = doc.dimstyles.new(name)
            s.dxf.dimdec = 2; s.dxf.dimtxt = h; s.dxf.dimasz = h * 0.6
            s.dxf.dimexo = h * 0.25; s.dxf.dimexe = h * 0.4; s.dxf.dimgap = h * 0.25
            s.dxf.dimtxsty = 'Standard'; s.dxf.dimclrt = 1; s.dxf.dimclrd = 8; s.dxf.dimclre = 8
            s.dxf.dimtad = 1; s.dxf.dimzin = 0; s.dxf.dimdsep = ord('.'); s.dxf.dimlunit = 2
            s.dxf.dimtih = 0; s.dxf.dimtoh = 0; s.dxf.dimtofl = 1; s.dxf.dimscale = 1; s.dxf.dimlfac = 1
            styles[name] = h
        return name
    zones = [(n.buffer(max(n.bounds[2] - n.bounds[0], n.bounds[3] - n.bounds[1]) * 0.15), th(n, 0.006))
             for n in nets.values()]
    zones += [(pi['poly'].buffer(max(pi['poly'].bounds[2] - pi['poly'].bounds[0], 1) * 0.15), th(pi['poly'], 0.016))
              for pi in plan_items]
    n_dim = 0
    if not a.keep_dims:
        for e in list(msp.query('DIMENSION')):
            if e.dimtype & 7 not in (0, 1):
                continue
            pt = Point(e.dxf.defpoint2.x, e.dxf.defpoint2.y)
            hs = [h for z, h in zones if z.contains(pt)]
            e.dxf.dimstyle = dstyle(round(min(hs) if hs else base_h, 2))
            if e.dxf.hasattr('text'):
                e.dxf.discard('text')
            if e.has_xdata('ACAD'):
                e.discard_xdata('ACAD')
            try:
                e.render(); n_dim += 1
            except Exception as ex:   # keep going; report it
                log.append(f'تعذّر إعادة رسم بُعد: {ex}')

    scales = [e.dxf.pattern_scale for e in msp.query('HATCH')
              if e.dxf.pattern_name.upper() == 'ANSI31' and not norm_layer(e.dxf.layer).startswith(('HASR', 'QTY'))]
    hscale = a.hatch_scale or (max(set(scales), key=scales.count) if scales else round(max(0.02, base_h * 0.25), 3))

    def hatch(poly, color=30, scale=None):
        scale = scale or hscale
        h = msp.add_hatch(color=color, dxfattribs={'layer': 'QTY-AREA'})
        h.set_pattern_fill('ANSI31', scale=scale, color=color)
        h.dxf.hatch_style = 0
        for p in (poly.geoms if hasattr(poly, 'geoms') else [poly]):
            h.paths.add_polyline_path(list(p.exterior.coords)[:-1], is_closed=True, flags=1)
            for r in p.interiors:
                h.paths.add_polyline_path(list(r.coords)[:-1], is_closed=True, flags=0)

    net_of = {g: sum(r['sign'] * r['area'] for r in rows if r['g'] == g) for g in order}
    gross_of = {g: sum(r['area'] for r in rows if r['g'] == g and r['sign'] > 0) for g in order}
    for g, N in nets.items():
        if a.replace_hatches:
            for e in list(msp.query('HATCH')):
                if not norm_layer(e.dxf.layer).startswith(('HASR', 'QTY')) and e.dxf.pattern_name.upper() not in \
                        {x.strip().upper() for x in a.open_hatch.split(',')}:
                    p = hatch_poly(e)
                    if p is not None and N.buffer(0.01).contains(p.representative_point()) and \
                            p.intersection(N).area > 0.5 * p.area:
                        msp.delete_entity(e)
        hatch(N)
        x0, y0, x1, y1 = N.bounds
        h = th(N, 0.009)
        s = (f'{g}: إجمالي {f2(gross_of[g])} - خصم {f2(gross_of[g] - net_of[g])} = صافي {f2(net_of[g])} م2'
             if gross_of[g] - net_of[g] > 1e-6 else f'{g} = {f2(net_of[g])} م2')
        mt(s, ((x0 + x1) / 2, y0 - 6 * h), h)

    # developments for plan items, under everything
    y = Y0 - 20 * base_h - 8
    x_start = X0
    for pi in plan_items:
        h = pi['h']
        th_ = max(base_h, min(1.2, h / 3.5))
        for face in range(pi['faces']):
            edges = list(pi['edges'])
            for gl in pi['gates']:
                i = max(range(len(edges)), key=lambda k: edges[k]); edges[i] -= gl
            x = x_start
            tot = 0
            for L in edges:
                if L <= 1e-6:
                    continue
                r = box(x, y, x + L, y + h)
                hatch(r)
                msp.add_lwpolyline(list(r.exterior.coords)[:-1], close=True, dxfattribs={'layer': 'QTY-AREA'})
                mt(f'{f2(L)} × {h:g}', (x + L / 2, y + h / 2), th_, color=7)
                msp.add_linear_dim(base=(x + L / 2, y - 2.5 * th_), p1=(x, y), p2=(x + L, y),
                                   dimstyle=dstyle(round(th_, 2)), dxfattribs={'layer': 'QTY-DIM'}).render()
                x += L + max(1.0, th_ * 2); tot += L * h
            msp.add_linear_dim(base=(x_start - 2.5 * th_, y + h / 2), p1=(x_start, y), p2=(x_start, y + h), angle=90,
                               dimstyle=dstyle(round(th_, 2)), dxfattribs={'layer': 'QTY-DIM'}).render()
            fl = '' if pi['faces'] == 1 else f' - الوجه {face + 1}'
            mt(f'مفرود {pi["name"]}{fl} (ارتفاع {h:g}) = {f2(tot)} م2', (x_start + (x - x_start) / 2, y + h + 2.5 * th_),
               th_ * 1.3)
            y -= h + 9 * th_
        y -= 3 * th_

    # table at the right
    H = base_h * 1.1
    RH = H * 2.2
    cols = [('م', 3.5), ('العنصر', 14), ('البند', 28), ('العدد', 6), ('الطول م', 8.5),
            ('الارتفاع م', 8.5), ('الأوجه', 6), ('المساحة م2', 12)]
    cols = [(c, w * H) for c, w in cols]
    W = sum(w for _, w in cols)
    XR = X1 + W + 10 * H
    YT = Y1
    XL = XR - W
    edges_x = [XR]
    for _, w in cols:
        edges_x.append(edges_x[-1] - w)
    L = {'layer': 'QTY-TABLE'}
    lines = [('title', f'جدول حصر المساحات{(" - " + a.project) if a.project else ""}'), ('head', [c for c, _ in cols])]
    i = 0
    for g in order:
        for r in [r for r in rows if r['g'] == g]:
            i += 1
            lines.append(('ded' if r['sign'] < 0 else 'row', [
                str(i), g, r['item'], str(r['n']),
                f2(r['L']) if r['L'] is not None else '—',
                (f'{r["H"]:g}' if r.get('adj') else f2(r['H'])) if r['H'] is not None else '—',
                str(r['faces']), f2(r['sign'] * r['area'])]))
        lines.append(('sub', ['', f'صافي {g}', '', '', '', '', '', f2(net_of[g])]))
    G_ALL = sum(r['area'] for r in rows if r['sign'] > 0)
    D_ALL = sum(r['area'] for r in rows if r['sign'] < 0)
    lines += [('sub', ['', 'الإجمالي قبل الخصم', '', '', '', '', '', f2(G_ALL)]),
              ('sub', ['', 'إجمالي الخصومات', '', '', '', '', '', '-' + f2(D_ALL)]),
              ('total', ['', 'الصافي العام', '', '', '', '', '', f2(total)]),
              ('note', 'المساحة = العدد × الطول × الارتفاع × الأوجه — مجموع هاتشات الطبقة QTY-AREA = الصافي العام')]
    y = YT
    for kind, val in lines:
        top, bot = y, y - RH * (1.3 if kind in ('title', 'head', 'total') else 1)
        mid = (top + bot) / 2
        msp.add_lwpolyline([(XL, top), (XR, top), (XR, bot), (XL, bot)], close=True, dxfattribs=L)
        if kind in ('title', 'note'):
            mt(val, ((XL + XR) / 2, mid), H * (1.4 if kind == 'title' else 0.8), color=7, layer='QTY-TABLE')
        else:
            fill = {'head': 253, 'sub': 254, 'total': 253, 'ded': 51}.get(kind)
            if fill:
                hh = msp.add_hatch(color=fill, dxfattribs=L)
                hh.paths.add_polyline_path([(XL, top), (XR, top), (XR, bot), (XL, bot)])
            span = kind in ('sub', 'total')
            for k in range(1, len(edges_x) - 1):
                if span and 1 < k < len(cols) - 1:
                    continue
                msp.add_line((edges_x[k], top), (edges_x[k], bot), dxfattribs=L)
            for k, v in enumerate(val):
                if not v:
                    continue
                cx = (edges_x[1] + edges_x[len(cols) - 1]) / 2 if span and k == 1 else (edges_x[k] + edges_x[k + 1]) / 2
                col = 1 if kind == 'total' or (kind == 'ded' and k == len(cols) - 1) else 7
                mt(v, (cx, mid), H * (1.1 if kind in ('head', 'total') else 0.95), color=col, layer='QTY-TABLE')
        y = bot
    return n_dim


# ---------------------------------------------------------------- Excel
def write_xlsx(path, a, order, rows, doc):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    F = 'Arial'
    wb = Workbook(); ws = wb.active; ws.title = 'حصر المساحات'; ws.sheet_view.rightToLeft = True
    thin = Side(style='thin', color='999999'); B = Border(left=thin, right=thin, top=thin, bottom=thin)
    C = Alignment(horizontal='center', vertical='center', wrap_text=True, readingOrder=2)
    fill = lambda c: PatternFill('solid', fgColor=c)

    def cell(r, c, v, **k):
        x = ws.cell(r, c, v); x.border = B; x.alignment = C; x.font = Font(name=F, **k); return x
    ws.merge_cells('A1:I1'); cell(1, 1, 'جدول حصر المساحات' + (f' - {a.project}' if a.project else ''), bold=True, size=14)
    ws.merge_cells('A2:I2'); cell(2, 1, 'المساحة = العدد × الطول × الارتفاع × الأوجه — الخصومات بالسالب — مطابق لجدول الرسمة', size=9, italic=True)
    for i, h in enumerate(['م', 'العنصر', 'البند', 'النوع', 'العدد', 'الطول (م)', 'الارتفاع (م)', 'الأوجه', 'المساحة (م2)'], 1):
        cell(3, i, h, bold=True, color='FFFFFF').fill = fill('1F4E78')
    r = 4; n = 0; subs = []
    for g in order:
        first = r
        for x in [x for x in rows if x['g'] == g]:
            n += 1; dd = x['sign'] < 0
            if x['L'] is not None and x['H'] is not None:
                fa = f'=IF(D{r}="خصم",-1,1)*E{r}*F{r}*G{r}*H{r}'
            else:   # non-rectangular shape: exact area from the drawing
                fa = round(x['sign'] * x['area'], 6)
            vals = [n, g, x['item'], 'خصم' if dd else 'إضافة', x['n'], x['L'], x['H'], x['faces'], fa]
            for i, v in enumerate(vals, 1):
                c = cell(r, i, v, color='C00000' if dd and i in (4, 9) else '000000')
                if dd: c.fill = fill('FFF2CC')
                if i in (6, 9): c.number_format = '#,##0.00;-#,##0.00'
                if i == 7: c.number_format = '0.00###' if x.get('adj') else '0.00'
            r += 1
        ws.merge_cells(f'A{r}:H{r}'); cell(r, 1, f'صافي {g}', bold=True)
        for i in range(2, 9): cell(r, i, None)
        cell(r, 9, f'=SUM(I{first}:I{r - 1})', bold=True).number_format = '#,##0.00'
        for i in range(1, 10): ws.cell(r, i).fill = fill('D9E1F2')
        subs.append(r); r += 1
    last = r - 1
    for lab, frm in (('الإجمالي قبل الخصم', f'=SUMIF(D4:D{last},"إضافة",I4:I{last})'),
                     ('إجمالي الخصومات', f'=SUMIF(D4:D{last},"خصم",I4:I{last})')):
        ws.merge_cells(f'A{r}:H{r}'); cell(r, 1, lab, bold=True)
        for i in range(2, 9): cell(r, i, None)
        cell(r, 9, frm, bold=True).number_format = '#,##0.00;-#,##0.00'; r += 1
    ws.merge_cells(f'A{r}:H{r}'); cell(r, 1, 'الصافي العام', bold=True, size=12, color='C00000')
    for i in range(2, 9): cell(r, i, None)
    cell(r, 9, '=' + '+'.join(f'I{s}' for s in subs), bold=True, size=12, color='C00000').number_format = '#,##0.00'
    for i in range(1, 10): ws.cell(r, i).fill = fill('FFE699')
    tot = r; r += 1
    if a.target is not None:
        ws.merge_cells(f'A{r}:H{r}'); cell(r, 1, f'المطابقة مع الإجمالي المطلوب ({a.target:,.2f})')
        for i in range(2, 9): cell(r, i, None)
        cell(r, 9, f'=IF(ROUND(I{tot},2)={a.target},"مطابق","الفرق "&TEXT(I{tot}-{a.target},"0.00"))', bold=True)
    for i, w in enumerate([5, 16, 34, 8, 8, 11, 12, 8, 14], 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = 'A4'
    # summary
    s2 = wb.create_sheet('ملخص'); s2.sheet_view.rightToLeft = True
    R = "'حصر المساحات'!"
    for i, h in enumerate(['العنصر', 'الإجمالي (م2)', 'الخصومات (م2)', 'الصافي (م2)'], 1):
        x = s2.cell(1, i, h); x.font = Font(name=F, bold=True, color='FFFFFF'); x.fill = fill('1F4E78'); x.border = B; x.alignment = C
    for k, g in enumerate(order, 2):
        s2.cell(k, 1, g)
        s2.cell(k, 2, f'=SUMIFS({R}I$4:I${last},{R}B$4:B${last},A{k},{R}D$4:D${last},"إضافة")').number_format = '#,##0.00'
        s2.cell(k, 3, f'=-SUMIFS({R}I$4:I${last},{R}B$4:B${last},A{k},{R}D$4:D${last},"خصم")').number_format = '#,##0.00'
        s2.cell(k, 4, f'=B{k}-C{k}').number_format = '#,##0.00'
    k = len(order) + 2; s2.cell(k, 1, 'الإجمالي').font = Font(name=F, bold=True)
    for col in 'BCD':
        s2[f'{col}{k}'] = f'=SUM({col}2:{col}{k - 1})'; s2[f'{col}{k}'].number_format = '#,##0.00'
    for col, w in zip('ABCD', [20, 15, 15, 15]): s2.column_dimensions[col].width = w
    # dimensions
    s3 = wb.create_sheet('الأطوال والأبعاد'); s3.sheet_view.rightToLeft = True
    for i, h in enumerate(['م', 'الاتجاه', 'البعد (م)', 'X', 'Y'], 1):
        x = s3.cell(1, i, h); x.font = Font(name=F, bold=True, color='FFFFFF'); x.fill = fill('1F4E78'); x.border = B
    dims = []
    for e in doc.modelspace().query('DIMENSION'):
        if e.dimtype & 7 in (0, 1):
            p2, p3 = e.dxf.defpoint2, e.dxf.defpoint3
            dims.append(('رأسي' if abs(p2.x - p3.x) < 1e-3 else 'أفقي', round(e.get_measurement(), 2), round(p2.x, 2), round(p2.y, 2)))
    for k, d in enumerate(sorted(dims, key=lambda d: (-d[3], d[2])), 2):
        s3.cell(k, 1, k - 1)
        for i, v in enumerate(d, 2): s3.cell(k, i, v)
    wb.save(path)


# ---------------------------------------------------------------- verify / preview
def verify(path):
    d = ezdxf.readfile(path)
    t = 0.0
    for h in d.modelspace().query('HATCH[layer=="QTY-AREA"]'):
        p = hatch_poly(h)
        t += p.area if p is not None else 0
    return t


def preview(path, png):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import RenderContext, Frontend
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from ezdxf.addons.drawing.config import Configuration, BackgroundPolicy
    d = ezdxf.readfile(path); m = d.modelspace()
    for t in m.query('MTEXT'):
        t.text = t.text.replace('\\fArial|b0|i0|c178|p34;', '')   # preview fonts lack Arial Arabic
    ext = ebbox.extents(e for e in m if e.dxf.layer.upper().startswith(('QTY', 'HASR')))
    fig = plt.figure(figsize=(30, 30 * ext.size.y / max(ext.size.x, 1)))
    ax = fig.add_axes([0, 0, 1, 1])
    Frontend(RenderContext(d), MatplotlibBackend(ax),
             config=Configuration(background_policy=BackgroundPolicy.WHITE)).draw_layout(m, finalize=False)
    ax.set_xlim(ext.extmin.x - 5, ext.extmax.x + 5); ax.set_ylim(ext.extmin.y - 5, ext.extmax.y + 5)
    ax.set_aspect('equal'); ax.axis('off'); fig.savefig(png, dpi=60)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('dxf')
    ap.add_argument('--out', default='.')
    ap.add_argument('--project', default='', help='اسم المشروع في عنوان الجدول')
    ap.add_argument('--target', type=float, help='الإجمالي المطلوب (م2) للمقارنة')
    ap.add_argument('--adjust', help='اسم مسقط على HASR-PLAN يُعدَّل ارتفاعه ليطابق --target')
    ap.add_argument('--open-hatch', default='ANSI32,SOLID', help='أنماط هاتش تُعتبر فتحات')
    ap.add_argument('--auto-holes', action='store_true', help='الفراغات غير المهشّرة داخل الواجهة = فتحات')
    ap.add_argument('--min-hole', type=float, default=0.5)
    ap.add_argument('--min-side', type=float, default=0.6)
    ap.add_argument('--replace-hatches', action='store_true', help='حذف هاتشات الواجهات القديمة (غير الفتحات)')
    ap.add_argument('--keep-dims', action='store_true', help='لا تعدّل شكل الأبعاد')
    ap.add_argument('--text', type=float, help='ارتفاع النص (يُحسب تلقائياً)')
    ap.add_argument('--hatch-scale', type=float, help='مقياس نمط ANSI31 (تلقائي من هاتشات الرسمة)')
    ap.add_argument('--preview', action='store_true')
    a = ap.parse_args()
    if a.target is not None and a.adjust is None:
        print('ملاحظة: --target بدون --adjust: سأحسب الفرق فقط ولن أغيّر شيئاً')
    os.makedirs(a.out, exist_ok=True)
    base = os.path.splitext(os.path.basename(a.dxf))[0]
    doc = ezdxf.readfile(a.dxf)
    log = []
    order, rows, nets, plans, total, rep = takeoff(doc, a, log)
    nd = write_dxf(doc, a, order, rows, nets, plans, total, log)
    out_dxf = os.path.join(a.out, base + '_hasr.dxf')
    doc.saveas(out_dxf)
    out_x = os.path.join(a.out, base + '_hasr.xlsx')
    write_xlsx(out_x, a, order, rows, doc)
    hatch_total = verify(out_dxf)
    rep.update(dims_restyled=nd, hatch_total=hatch_total, match=abs(hatch_total - total) < 1e-3,
               files=[out_dxf, out_x], notes=log)
    if a.preview:
        png = os.path.join(a.out, base + '_preview.png'); preview(out_dxf, png); rep['files'].append(png)
    with open(os.path.join(a.out, base + '_report.json'), 'w', encoding='utf-8') as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, default=float)
    print(f'العناصر: {len(order)} | الصفوف: {len(rows)} | الأبعاد المعدلة: {nd}')
    for g, v in rep['elements'].items():
        print(f'  {g}: إجمالي {v["gross"]:.2f} - خصم {v["openings"]:.2f} = {v["net"]:.2f}')
    print(f'الصافي العام {total:.4f} | مجموع هاتشات QTY-AREA {hatch_total:.4f} | {"مطابق" if rep["match"] else "غير مطابق!"}')
    if a.target is not None:
        print(f'المطلوب {a.target:.2f} | الفرق {total - a.target:+.4f}' + (f' | عُدّل ارتفاع {rep["adjusted"]["name"]}: '
              f'{rep["adjusted"]["old"]:g} → {rep["adjusted"]["new"]:g}' if rep['adjusted'] else ''))
    for s in log:
        print('تنبيه:', s)
    return 0 if rep['match'] else 2


if __name__ == '__main__':
    sys.exit(main())
