# -*- coding: utf-8 -*-
"""
TPX spiral engine v2 — HAQIQIY uzluksiz bifilar (qarama-qarshi oqimli) ulitka.

Asosiy g'oya (counter-flow / "ulitka"):
  - Подача (supply) trubasi xona chetidan markazga qarab QADAM*2 oraliq bilan kiradi
    (har ikkinchi yo'lakni bo'sh qoldiradi).
  - Markazda U-burilish qiladi.
  - Обратка (return) trubasi qaytib chiqadi va bo'sh qolgan yo'laklarni to'ldiradi.
  - Natija: supply va return yonma-yon parallel yotadi (issiq-sovuq aralashib,
    pol bir tekis isiydi). Ikkala uchi ham bitta chetda (kollektor yonida).

Chiqish: BITTA uzluksiz nuqtalar ro'yxati (uzilmaydigan halqa) + turn_index
(qaysi nuqtadan supply -> return ga o'tishi). Diagonal "sakrash" YO'Q.
"""
import math

MM_TO_FT = 1.0 / 304.8
FT_TO_MM = 304.8


def mm_to_ft(mm):
    return mm * MM_TO_FT


def ft_to_mm(ft):
    return ft * FT_TO_MM


# ═══════════════════════════════════════════════════════════════
# GEOMETRIYA YORDAMCHILARI
# ═══════════════════════════════════════════════════════════════

def polygon_area_signed(pts):
    n = len(pts)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        j = (i + 1) % n
        area += pts[i][0] * pts[j][1]
        area -= pts[j][0] * pts[i][1]
    return area / 2.0


def polygon_area(pts):
    return abs(polygon_area_signed(pts))


def ensure_ccw(pts):
    if polygon_area_signed(pts) < 0:
        return list(reversed(pts))
    return list(pts)


def is_convex(pts):
    """CCW poligon konveksmi? (barcha burilishlar bir tomonga)."""
    n = len(pts)
    if n < 3:
        return False
    sign = 0
    for i in range(n):
        ax, ay = pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1]
        bx, by = pts[(i + 2) % n][0] - pts[(i + 1) % n][0], pts[(i + 2) % n][1] - pts[(i + 1) % n][1]
        cross = ax * by - ay * bx
        if abs(cross) < 1e-9:
            continue
        s = 1 if cross > 0 else -1
        if sign == 0:
            sign = s
        elif s != sign:
            return False
    return True


def line_intersection(p1, d1, p2, d2):
    dx1, dy1 = d1
    dx2, dy2 = d2
    denom = dx1 * dy2 - dy1 * dx2
    if abs(denom) < 1e-10:
        return None
    t = ((p2[0] - p1[0]) * dy2 - (p2[1] - p1[1]) * dx2) / denom
    return (p1[0] + t * dx1, p1[1] + t * dy1)


def offset_polygon_inward(pts, distance):
    """CCW poligonni ichkariga `distance` ga suradi. Konveks shakllarda
    vertex sonini saqlaydi (1:1 moslik)."""
    n = len(pts)
    if n < 3:
        return None
    shifted_edges = []
    for i in range(n):
        j = (i + 1) % n
        ex, ey = pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]
        length = math.sqrt(ex * ex + ey * ey)
        if length < 1e-10:
            continue
        # CCW poligonda ichki normal = (-ey, ex)/len  (chap tomon)
        nx, ny = -ey / length, ex / length
        sp = (pts[i][0] + nx * distance, pts[i][1] + ny * distance)
        shifted_edges.append((sp, (ex, ey)))
    if len(shifted_edges) < 3:
        return None
    new_pts = []
    for idx in range(len(shifted_edges)):
        next_idx = (idx + 1) % len(shifted_edges)
        p1, d1 = shifted_edges[idx]
        p2, d2 = shifted_edges[next_idx]
        pt = line_intersection(p1, d1, p2, d2)
        if pt is None:
            pt = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0)
        new_pts.append(pt)
    if polygon_area(new_pts) < 1e-6:
        return None
    return new_pts


def _calc_path_length(points):
    total = 0.0
    for i in range(len(points) - 1):
        total += math.hypot(points[i + 1][0] - points[i][0],
                            points[i + 1][1] - points[i][1])
    return total


def _offset_polyline_left(pts, d):
    """Ochiq polilliniyani chap (ichki) normal bo'yicha `d` ga suradi.
    O'qqa parallel spiral uchun natija ham o'qqa parallel bo'ladi.
    Har segment perpendikulyar suriladi, qo'shni segmentlar kesishtiriladi —
    shuning uchun supply spiralining aniq parallel "qo'shni yo'lagi" hosil bo'ladi
    (diagonal sakrashsiz). Vertex soni saqlanadi (1:1)."""
    n = len(pts)
    if n < 2:
        return list(pts)
    shifted = []  # (surilgan_boshlang'ich_nuqta, yo'nalish_vektori)
    for i in range(n - 1):
        ex = pts[i + 1][0] - pts[i][0]
        ey = pts[i + 1][1] - pts[i][1]
        length = math.hypot(ex, ey)
        if length < 1e-10:
            continue
        nx, ny = -ey / length, ex / length  # CCW spiral uchun chap = ichki normal
        sp = (pts[i][0] + nx * d, pts[i][1] + ny * d)
        shifted.append((sp, (ex, ey)))
    if not shifted:
        return list(pts)
    out = [shifted[0][0]]
    for idx in range(len(shifted) - 1):
        p1, d1 = shifted[idx]
        p2, d2 = shifted[idx + 1]
        ip = line_intersection(p1, d1, p2, d2)
        if ip is None:  # 180° qaytish (parallel) — o'rtacha nuqta
            ip = ((p1[0] + d1[0] + p2[0]) / 2.0,
                  (p1[1] + d1[1] + p2[1]) / 2.0)
        out.append(ip)
    last_p, last_d = shifted[-1]
    out.append((last_p[0] + last_d[0], last_p[1] + last_d[1]))
    return out


def _lerp(a, b, f):
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)


# ═══════════════════════════════════════════════════════════════
# REVIT XONA CHEGARASI
# ═══════════════════════════════════════════════════════════════

def get_room_boundary_points(room):
    from Autodesk.Revit.DB import (SpatialElementBoundaryOptions,
                                   SpatialElementBoundaryLocation)
    opt = SpatialElementBoundaryOptions()
    opt.SpatialElementBoundaryLocation = SpatialElementBoundaryLocation.Finish
    segments_list = room.GetBoundarySegments(opt)
    if not segments_list or segments_list.Count == 0:
        return None
    pts = []
    for seg in segments_list[0]:
        c = seg.GetCurve()
        pts.append((c.GetEndPoint(0).X, c.GetEndPoint(0).Y))
    return ensure_ccw(pts) if len(pts) >= 3 else None


def find_nearest_edge(polygon, click_point):
    n = len(polygon)
    best_dist, best_idx = float('inf'), 0
    cx, cy = click_point
    for i in range(n):
        j = (i + 1) % n
        mx = (polygon[i][0] + polygon[j][0]) / 2.0
        my = (polygon[i][1] + polygon[j][1]) / 2.0
        dist = math.hypot(cx - mx, cy - my)
        if dist < best_dist:
            best_dist, best_idx = dist, i
    return best_idx


def calculate_num_circuits(area_m2, step_mm, max_circuit_m):
    """Maydon va qadam bo'yicha kerakli kontur sonini hisoblaydi."""
    if step_mm <= 0 or max_circuit_m <= 0:
        return 1, 0.0
    total_pipe_m = area_m2 * (1000.0 / step_mm)
    return max(1, int(math.ceil(total_pipe_m / max_circuit_m))), total_pipe_m


# ═══════════════════════════════════════════════════════════════
# TO'RTBURCHAK ANIQLASH + ZONALARGA BO'LISH
# ═══════════════════════════════════════════════════════════════

def is_rectangle(pts, tol=0.03):
    """O'qqa parallel to'rtburchakmi? (maydon ~= bounding box maydoni)."""
    if len(pts) < 4:
        return False
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    bbox_area = (max(xs) - min(xs)) * (max(ys) - min(ys))
    if bbox_area < 1e-9:
        return False
    return abs(polygon_area(pts) - bbox_area) / bbox_area < tol


def split_room_into_zones(polygon, num_zones, split_edge_idx):
    """Xonani bounding box bo'yicha teng polosalarga (zonalarga) bo'ladi.
    Har zona to'rtburchak -> ishonchli rect bifilar bilan chiziladi."""
    if num_zones <= 1:
        return [polygon]
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
    w, h = xmax - xmin, ymax - ymin
    n = len(polygon)
    i = split_edge_idx % n
    j = (i + 1) % n
    horizontal_edge = abs(polygon[j][0] - polygon[i][0]) > abs(polygon[j][1] - polygon[i][1])
    zones = []
    if horizontal_edge:
        # tanlangan chet gorizontal -> vertikal polosalar
        zw = w / num_zones
        for z in range(num_zones):
            x0 = xmin + z * zw
            x1 = xmin + (z + 1) * zw
            zones.append([(x0, ymin), (x1, ymin), (x1, ymax), (x0, ymax)])
    else:
        zh = h / num_zones
        for z in range(num_zones):
            y0 = ymin + z * zh
            y1 = ymin + (z + 1) * zh
            zones.append([(xmin, y0), (xmax, y0), (xmax, y1), (xmin, y1)])
    return zones


# ═══════════════════════════════════════════════════════════════
# POLIGON -> TO'RTBURCHAKLAR (rectilinear decomposition)
# ═══════════════════════════════════════════════════════════════

def inset_polygon(polygon, d):
    """Poligonni ichkariga `d` ga suradi (devordan offset). Kichik d uchun
    L-shakl va konkav shakllarda ham ishlaydi."""
    if d <= 1e-9:
        return ensure_ccw(polygon)
    res = offset_polygon_inward(ensure_ccw(polygon), d)
    return res if res and polygon_area(res) > 1e-9 else None


def _vertical_inside_intervals(polygon, xm):
    """x=xm vertikal chizig'i poligon ichida qaysi y-oraliqlarni kesib o'tadi.
    (rectilinear poligon uchun: faqat gorizontal qirralar vertikal chiziqni kesadi)"""
    ys = []
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        lo, hi = (x1, x2) if x1 <= x2 else (x2, x1)
        if lo < xm < hi and abs(x2 - x1) > 1e-12:
            ty = (xm - x1) / (x2 - x1)
            ys.append(y1 + ty * (y2 - y1))
    ys.sort()
    out = []
    k = 0
    while k + 1 < len(ys):
        if ys[k + 1] - ys[k] > 1e-7:
            out.append((ys[k], ys[k + 1]))
        k += 2
    return out


def _merge_h(rects):
    """Bir xil (b,t) ga ega va yonma-yon (xr==xl) to'rtburchaklarni birlashtiradi."""
    groups = {}
    for (l, r, b, t) in rects:
        key = (round(b, 6), round(t, 6))
        groups.setdefault(key, []).append([l, r, b, t])
    out = []
    for key in groups:
        lst = sorted(groups[key], key=lambda z: z[0])
        cur = lst[0][:]
        for z in lst[1:]:
            if abs(z[0] - cur[1]) < 1e-6:
                cur[1] = z[1]
            else:
                out.append(cur)
                cur = z[:]
        out.append(cur)
    return out


def decompose_into_rectangles(polygon, min_size):
    """Rectilinear (o'qqa parallel) poligonni ICHKI to'rtburchaklarga ajratadi.
    Vertical-slab usuli + gorizontal birlashtirish. Bo'sh joyga chiqmaydi."""
    xs = sorted(p[0] for p in polygon)
    ux = []
    for x in xs:
        if not ux or x - ux[-1] > 1e-6:
            ux.append(x)
    rects = []
    for i in range(len(ux) - 1):
        xl, xr = ux[i], ux[i + 1]
        if xr - xl < 1e-9:
            continue
        xm = 0.5 * (xl + xr)
        for (yb, yt) in _vertical_inside_intervals(polygon, xm):
            rects.append([xl, xr, yb, yt])
    merged = _merge_h(rects)
    return [r for r in merged
            if (r[1] - r[0]) > min_size and (r[3] - r[2]) > min_size]


def _rect_pipe_len_ft(l, r, b, t, step_ft):
    """Bifilar truba uzunligini taxminlaydi: maydon / qadam."""
    if step_ft <= 0:
        return 0.0
    return ((r - l) * (t - b)) / step_ft


def subdivide_rect(l, r, b, t, step_ft, max_len_ft):
    """To'rtburchakni maks kontur uzunligi bo'yicha IXCHAM (kvadratga yaqin)
    kataklarga ajratadi. Yassi keng-past tasma EMAS — har katak ~kvadrat
    bo'lib, ixcham spiral (ulitka) chizishga mos keladi.
    target ~50m bo'lsa, 55m kontur 1 ta qoladi (±10-15m bardosh)."""
    if max_len_ft <= 0:
        return [(l, r, b, t)]
    n = max(1, int(round(_rect_pipe_len_ft(l, r, b, t, step_ft) / max_len_ft)))
    if n <= 1:
        return [(l, r, b, t)]
    w = r - l
    h = t - b
    # n ta katakni kvadratga yaqin qilib taqsimlaymiz:
    # ustunlar soni c, qatorlar soni rr; c*rr >= n, har katak ~kvadrat
    c = max(1, int(round(math.sqrt(n * w / h)))) if h > 0 else n
    c = min(c, n)
    rr = int(math.ceil(n / float(c)))
    # ortiqcha katak bo'lib ketmasligi uchun c ni qayta moslaymiz
    while c > 1 and (c - 1) * rr >= n:
        c -= 1
        rr = int(math.ceil(n / float(c)))
    out = []
    cw = w / float(c)
    rh = h / float(rr)
    for ci in range(c):
        for ri in range(rr):
            out.append((l + ci * cw, l + (ci + 1) * cw,
                        b + ri * rh, b + (ri + 1) * rh))
    return out


def _try_merge_rects(a, b, eps=1e-6):
    """Ikki to'rtburchak ustma-ust/yonma-yon turib, ulanish qirrasi va unga
    perpendikulyar o'lchovlari `eps` ichida mos kelsa, ularni bitta yirik
    to'rtburchakka (min/max bilan) birlashtiradi; aks holda None.
    `eps` tolerantligi mayda nuqsonlarni (mas. 25mm o'yiq) yutib yuboradi."""
    al, ar, ab, at = a
    bl, br, bb, bt = b
    # x-oraliqlar ~mos, y bo'ylab ustma-ust (vertikal qo'shni)
    if abs(al - bl) < eps and abs(ar - br) < eps:
        if abs(at - bb) < eps or abs(bt - ab) < eps:
            return [min(al, bl), max(ar, br), min(ab, bb), max(at, bt)]
    # y-oraliqlar ~mos, x bo'ylab yonma-yon (gorizontal qo'shni)
    if abs(ab - bb) < eps and abs(at - bt) < eps:
        if abs(ar - bl) < eps or abs(br - al) < eps:
            return [min(al, bl), max(ar, br), min(ab, bb), max(at, bt)]
    return None


def _merge_all(rects, eps):
    """Qo'shni to'rtburchaklarni UZUNLIK CHEGARASISIZ, faqat geometrik
    moslik (eps tolerantligi) bo'yicha maksimal birlashtiradi.
    Natijada xona kamaytirilgan (ideal — 1 ta) yirik to'rtburchakka aylanadi;
    haqiqiy L/T shakllar esa o'lchovlari mos kelmagani uchun birlashmaydi."""
    rects = [list(r) for r in rects]
    changed = True
    while changed:
        changed = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                m = _try_merge_rects(rects[i], rects[j], eps)
                if m:
                    rects[i] = m
                    del rects[j]
                    changed = True
                    break
            if changed:
                break
    return rects


def plan_zones(polygon, step_ft, max_len_ft):
    """Xona poligonini (devordan inset qilingan) chizishga tayyor
    to'rtburchak zonalarga (l, r, b, t) ajratadi.
    1) ICHKI to'rtburchaklarga ajratish,
    2) tolerantlik bilan MAKSIMAL birlashtirish (mayda o'yiqlarni yutadi),
    3) har bo'lakni maks uzunlik bo'yicha IXCHAM kvadrat kataklarga bo'lish."""
    rects = decompose_into_rectangles(polygon, 2.0 * step_ft)
    eps = max(mm_to_ft(120.0), step_ft * 0.6)
    rects = _merge_all(rects, eps)
    zones = []
    for (l, r, b, t) in rects:
        zones.extend(subdivide_rect(l, r, b, t, step_ft, max_len_ft))
    return zones


def collector_corner(l, r, b, t, click_xy, room_bbox):
    """Klik nuqtasiga eng yaqin DEVOR tomonini aniqlab, shu devordagi
    burchakni qaytaradi -> barcha zonalar uchlari bitta devorga yig'iladi."""
    cx, cy = click_xy
    xmin, xmax, ymin, ymax = room_bbox
    dists = {'L': abs(cx - xmin), 'R': abs(cx - xmax),
             'B': abs(cy - ymin), 'T': abs(cy - ymax)}
    side = min(dists, key=lambda k: dists[k])
    if side == 'L':
        return 'BL' if abs(cy - b) <= abs(cy - t) else 'TL'
    if side == 'R':
        return 'BR' if abs(cy - b) <= abs(cy - t) else 'TR'
    if side == 'B':
        return 'BL' if abs(cx - l) <= abs(cx - r) else 'BR'
    return 'TL' if abs(cx - l) <= abs(cx - r) else 'TR'


# ═══════════════════════════════════════════════════════════════
# TO'RTBURCHAK BIFILAR ULITKA (ishonchli, devorga parallel)
# ═══════════════════════════════════════════════════════════════

def _rect_spiral_inward(l, r, b, t, pitch):
    """BL burchakdan boshlab CCW ichkariga buraladigan to'rtburchak spiral."""
    pts = [(l, b)]
    sl, sr, sb, st = l, r, b, t
    d = 'R'
    guard = 0
    while guard < 100000:
        guard += 1
        if d == 'R':
            pts.append((sr, sb)); d = 'U'
        elif d == 'U':
            pts.append((sr, st)); d = 'L'; sb += pitch; sr -= pitch
        elif d == 'L':
            pts.append((sl, st)); d = 'D'
        elif d == 'D':
            pts.append((sl, sb)); d = 'R'; st -= pitch; sl += pitch
        if (sr - sl) < pitch * 0.6 or (st - sb) < pitch * 0.6:
            break
    return pts


def _nearest_corner(l, r, b, t, cx, cy):
    corners = {'BL': (l, b), 'BR': (r, b), 'TL': (l, t), 'TR': (r, t)}
    return min(corners, key=lambda k: (corners[k][0] - cx) ** 2 + (corners[k][1] - cy) ** 2)


def generate_rect_bifilar(l, r, b, t, step_ft, corner='BL'):
    """To'rtburchak ichida bifilar ulitka.
    Supply: tashqaridan markazga (qadam 2*step). Return: bo'shliqlarda qaytib chiqadi."""
    if (r - l) < 2.0 * step_ft or (t - b) < 2.0 * step_ft:
        return None
    pitch = 2.0 * step_ft
    # kanonik (BL) ramkada hisoblaymiz, keyin kerakli burchakka aks ettiramiz.
    # Supply — tashqaridan markazga buraladigan spiral (qadam = pitch = 2*step).
    # Return — supply'ning ICHKI perpendikulyar ofseti (step ga). Shu sabab
    # return aynan supply yo'laklari orasidagi bo'shliqqa tushadi va markazda
    # ulanish QISQA U-burilish bo'ladi (uzun diagonal YO'Q).
    supply = _rect_spiral_inward(l, r, b, t, pitch)
    if len(supply) < 2:
        return None
    ret = _offset_polyline_left(supply, step_ft)
    if len(ret) < 2:
        return None
    path = supply + list(reversed(ret))
    turn = len(supply)
    # burchakni tanlash: markaz atrofida aks ettirish (BL -> tanlangan)
    fx = corner in ('BR', 'TR')
    fy = corner in ('TL', 'TR')
    if fx or fy:
        cxx = l + r
        cyy = b + t
        path = [((cxx - x) if fx else x, (cyy - y) if fy else y) for (x, y) in path]
    return {'points': path, 'turn_index': turn, 'total_length_ft': _calc_path_length(path)}


# ═══════════════════════════════════════════════════════════════
# KONVEKS POLIGON BIFILAR ULITKA (konsentrik halqalar, uzluksiz)
# ═══════════════════════════════════════════════════════════════

def generate_poly_bifilar(polygon, step_ft, wall_offset_ft, anchor_xy):
    """Konveks (yoki ~konveks) poligon uchun uzluksiz bifilar spiral.
    Konsentrik ichki offsetlardan (har biri `step` oraliq) tuziladi;
    supply juft halqalardan ichkariga, return toq halqalardan tashqariga."""
    base = offset_polygon_inward(polygon, wall_offset_ft)
    if not base:
        return None
    n0 = len(base)
    if n0 < 3:
        return None
    # Konsentrik-halqa usuli faqat KONVEKS shakllarda ishonchli.
    # Konkav (L-shakl va h.k.) bo'lsa offset o'z-o'zini kesib runaway beradi -> bail.
    if not is_convex(base):
        return None
    rings = [base]
    off = step_ft
    prev_area = polygon_area(base)
    while len(rings) < 1000:
        rg = offset_polygon_inward(base, off)
        # topologiya o'zgarsa, kichrayish to'xtasa yoki juda kichik bo'lsa to'xta
        if (not rg) or len(rg) != n0:
            break
        ar = polygon_area(rg)
        if ar < (step_ft * step_ft * 1.5) or ar >= prev_area - 1e-9:
            break
        rings.append(rg)
        prev_area = ar
        off += step_ft
    N = len(rings)
    if N < 3:
        return None
    # kollektor uchun: anchor (klik) ga eng yaqin vertexdan boshlaymiz
    s = min(range(n0), key=lambda i: (base[i][0] - anchor_xy[0]) ** 2 + (base[i][1] - anchor_xy[1]) ** 2)

    def vert(k, ci):
        return rings[k][(s + ci) % n0]

    pts = []
    # ── Supply: markazga (har to'liq aylanada 2 halqa ichkari) ──
    g = 0
    max_g = N * n0 * 2 + 4
    while g < max_g:
        loop = g // n0
        ci = g % n0
        rf = 2.0 * loop + 2.0 * ci / float(n0)
        k = int(rf)
        fr = rf - k
        if k + 1 > N - 1:
            break
        pts.append(_lerp(vert(k, ci), vert(k + 1, ci), fr))
        g += 1
    turn = len(pts)
    if turn < 3:
        return None
    # ── Return: tashqariga (bo'sh yo'laklarda, +1 halqa siljish) ──
    g2 = g - 1
    while g2 >= 0:
        loop = g2 // n0
        ci = g2 % n0
        rf = 2.0 * loop + 2.0 * ci / float(n0) + 1.0
        k = int(rf)
        fr = rf - k
        if 0 <= k and k + 1 <= N - 1:
            pts.append(_lerp(vert(k, ci), vert(k + 1, ci), fr))
        g2 -= 1
    if len(pts) < turn + 2:
        return None
    return {'points': pts, 'turn_index': turn, 'total_length_ft': _calc_path_length(pts)}


# ═══════════════════════════════════════════════════════════════
# ASOSIY DISPETCHER
# ═══════════════════════════════════════════════════════════════

def generate_spiral(polygon, step_ft, wall_offset_ft, click_xy):
    """Xona poligoni uchun eng mos bifilar ulitkani qaytaradi.
    -> {'points': [(x,y)...], 'turn_index': k, 'total_length_ft': L} yoki None."""
    if not polygon or len(polygon) < 3:
        return None
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    l = min(xs) + wall_offset_ft
    r = max(xs) - wall_offset_ft
    b = min(ys) + wall_offset_ft
    t = max(ys) - wall_offset_ft

    # 1) To'g'ri to'rtburchak (zonalar doim shunday) -> faqat crisp rect bifilar.
    #    To'rtburchakni HECH QACHON poly yo'liga yubormaymiz — u 4 vertexni
    #    halqalararo lerp qilib diagonal "burchak kesish" hosil qiladi.
    if is_rectangle(polygon):
        if (r - l) > 2 * step_ft and (t - b) > 2 * step_ft:
            corner = _nearest_corner(l, r, b, t, click_xy[0], click_xy[1])
            return generate_rect_bifilar(l, r, b, t, step_ft, corner)
        return None  # juda kichik to'rtburchak

    # 2) To'rtburchak bo'lmagan konveks poligon -> konsentrik bifilar
    res = generate_poly_bifilar(polygon, step_ft, wall_offset_ft, click_xy)
    if res:
        return res

    # 3) Zaxira: bounding box to'rtburchagi
    if (r - l) > 2 * step_ft and (t - b) > 2 * step_ft:
        corner = _nearest_corner(l, r, b, t, click_xy[0], click_xy[1])
        return generate_rect_bifilar(l, r, b, t, step_ft, corner)
    return None
