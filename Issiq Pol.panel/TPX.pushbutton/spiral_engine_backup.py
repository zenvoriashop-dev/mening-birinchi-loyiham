# -*- coding: utf-8 -*-
import math

MM_TO_FT = 1.0 / 304.8
FT_TO_MM = 304.8

def mm_to_ft(mm):
    return mm * MM_TO_FT

def ft_to_mm(ft):
    return ft * FT_TO_MM

def polygon_area_signed(pts):
    n = len(pts)
    if n < 3: return 0.0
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

def line_intersection(p1, d1, p2, d2):
    dx1, dy1 = d1
    dx2, dy2 = d2
    denom = dx1 * dy2 - dy1 * dx2
    if abs(denom) < 1e-10: return None
    t = ((p2[0] - p1[0]) * dy2 - (p2[1] - p1[1]) * dx2) / denom
    return (p1[0] + t * dx1, p1[1] + t * dy1)

def offset_polygon_inward(pts, distance):
    n = len(pts)
    if n < 3: return None
    shifted_edges = []
    for i in range(n):
        j = (i + 1) % n
        ex, ey = pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]
        length = math.sqrt(ex * ex + ey * ey)
        if length < 1e-10: continue
        nx, ny = -ey / length, ex / length
        sp = (pts[i][0] + nx * distance, pts[i][1] + ny * distance)
        shifted_edges.append((sp, (ex, ey)))
    if len(shifted_edges) < 3: return None
    new_pts = []
    for idx in range(len(shifted_edges)):
        next_idx = (idx + 1) % len(shifted_edges)
        p1, d1 = shifted_edges[idx]
        p2, d2 = shifted_edges[next_idx]
        pt = line_intersection(p1, d1, p2, d2)
        if pt is None: pt = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0)
        new_pts.append(pt)
    if polygon_area(new_pts) < 1e-6: return None
    return new_pts

def get_room_boundary_points(room):
    from Autodesk.Revit.DB import SpatialElementBoundaryOptions, SpatialElementBoundaryLocation
    opt = SpatialElementBoundaryOptions()
    opt.SpatialElementBoundaryLocation = SpatialElementBoundaryLocation.Finish
    segments_list = room.GetBoundarySegments(opt)
    if not segments_list or segments_list.Count == 0: return None
    pts = []
    for seg in segments_list[0]:
        pts.append((seg.GetCurve().GetEndPoint(0).X, seg.GetCurve().GetEndPoint(0).Y))
    return ensure_ccw(pts) if len(pts) >= 3 else None

def find_nearest_edge(polygon, click_point):
    n = len(polygon)
    best_dist, best_idx = float('inf'), 0
    cx, cy = click_point
    for i in range(n):
        j = (i + 1) % n
        dist = math.sqrt((cx - (polygon[i][0] + polygon[j][0]) / 2.0)**2 + (cy - (polygon[i][1] + polygon[j][1]) / 2.0)**2)
        if dist < best_dist: best_dist, best_idx = dist, i
    return best_idx

def generate_ulitka_path(polygon, step_ft, wall_offset_ft, entry_edge_idx):
    base_poly = offset_polygon_inward(polygon, wall_offset_ft)
    if not base_poly: return None
    supply_polys, offset = [], 0.0
    while len(supply_polys) < 1000:
        poly = offset_polygon_inward(base_poly, offset)
        if not poly or polygon_area(poly) < (step_ft * step_ft): break
        supply_polys.append(poly)
        offset += step_ft
    if not supply_polys: return None
    supply_points = []
    for i, poly in enumerate(supply_polys):
        np_ = len(poly)
        start_idx = entry_edge_idx % np_
        for j in range(np_): supply_points.append(poly[(start_idx + j) % np_])
    return_polys, offset = [], step_ft / 2.0
    while len(return_polys) < 1000:
        poly = offset_polygon_inward(base_poly, offset)
        if not poly or polygon_area(poly) < (step_ft * step_ft): break
        return_polys.append(poly)
        offset += step_ft
    return_points = []
    for poly in reversed(return_polys):
        np_ = len(poly)
        start_idx = entry_edge_idx % np_
        for j in range(np_): return_points.append(poly[(start_idx + j) % np_])
    s_len, r_len = _calc_path_length(supply_points), _calc_path_length(return_points)
    return {'supply_points': supply_points, 'return_points': return_points, 'total_length_ft': s_len + r_len}

def generate_rect_ulitka(x_min, y_min, x_max, y_max, step_ft, wall_offset_ft, entry_side='bottom'):
    l, r, b, t = x_min + wall_offset_ft, x_max - wall_offset_ft, y_min + wall_offset_ft, y_max - wall_offset_ft
    if r - l < step_ft * 2 or t - b < step_ft * 2: return None
    supply_points, sl, sr, sb, st = [], l, r, b, t
    if entry_side == 'bottom': supply_points.append((sl, sb)); dir = 'right'
    elif entry_side == 'top': supply_points.append((sr, st)); dir = 'left'
    elif entry_side == 'left': supply_points.append((sl, st)); dir = 'down'
    else: supply_points.append((sr, sb)); dir = 'up'
    while sr - sl >= step_ft and st - sb >= step_ft:
        if dir == 'right': supply_points.append((sr, sb)); dir = 'up'
        elif dir == 'up': supply_points.append((sr, st)); dir = 'left'; sb += step_ft; sr -= step_ft
        elif dir == 'left': supply_points.append((sl, st)); dir = 'down'
        elif dir == 'down': supply_points.append((sl, sb)); dir = 'right'; st -= step_ft; sl += step_ft
    half = step_ft / 2.0
    return_points, rl, rr, rb, rt = [], sl - half, sr + half, sb - half, st + half
    if entry_side == 'bottom': dir = 'left'
    elif entry_side == 'top': dir = 'right'
    elif entry_side == 'left': dir = 'up'
    else: dir = 'down'
    return_points.append((rl if dir in ('left', 'down') else rr, rb if dir in ('right', 'down') else rt))
    while len(return_points) < 1000:
        if rr - rl < step_ft or rt - rb < step_ft: break
        if dir == 'left': return_points.append((rl, rt)); dir = 'down'
        elif dir == 'down': return_points.append((rl, rb)); dir = 'right'; rt += step_ft; rl -= step_ft
        elif dir == 'right': return_points.append((rr, rb)); dir = 'up'
        elif dir == 'up': return_points.append((rr, rt)); dir = 'left'; rb -= step_ft; rr += step_ft
        if rl <= l + half - step_ft and rr >= r - half + step_ft and rb <= b + half - step_ft and rt >= t - half + step_ft: break
    return {'supply_points': supply_points, 'return_points': return_points, 'total_length_ft': _calc_path_length(supply_points) + _calc_path_length(return_points)}

def calculate_num_circuits(area_m2, step_mm, max_circuit_m):
    total_pipe_m = area_m2 * (1000.0 / step_mm)
    return max(1, int(math.ceil(total_pipe_m / max_circuit_m))), total_pipe_m

def split_room_into_zones(polygon, num_zones, split_edge_idx):
    if num_zones <= 1: return [polygon]
    xs, ys = [p[0] for p in polygon], [p[1] for p in polygon]
    xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
    w, h, n, i = xmax - xmin, ymax - ymin, len(polygon), split_edge_idx
    j = (i + 1) % n
    zones = []
    if abs(polygon[j][0] - polygon[i][0]) > abs(polygon[j][1] - polygon[i][1]):
        zw = w / num_zones
        for z in range(num_zones): zones.append([(xmin + z * zw, ymin), (xmin + (z + 1) * zw, ymin), (xmin + (z + 1) * zw, ymax), (xmin + z * zw, ymax)])
    else:
        zh = h / num_zones
        for z in range(num_zones): zones.append([(xmin, ymin + z * zh), (xmax, ymin + z * zh), (xmax, ymin + (z + 1) * zh), (xmin, ymin + (z + 1) * zh)])
    return zones

def _calc_path_length(points):
    total = 0.0
    for i in range(len(points) - 1):
        total += math.sqrt((points[i+1][0] - points[i][0])**2 + (points[i+1][1] - points[i][1])**2)
    return total
