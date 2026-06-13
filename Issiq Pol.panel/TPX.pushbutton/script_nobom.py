# -*- coding: utf-8 -*-
"""
TPX Asosiy Skript - Issiq pol spiral (ulitka) chizish.
"""

import clr
import sys
import os

clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')

from Autodesk.Revit.DB import *
from Autodesk.Revit.UI import *
from Autodesk.Revit.UI.Selection import *
import System.Windows

# -*- coding: utf-8 -*-
"""
TPX Spiral Engine вЂ” Ulitka issiq pol trubasi geometriya algoritmi.
Sof geometriya moduli (Revit API siz ishlaydi).
"""

import math

# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# KONSTANTALAR
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

MM_TO_FT = 1.0 / 304.8
FT_TO_MM = 304.8


def mm_to_ft(mm):
    return mm * MM_TO_FT


def ft_to_mm(ft):
    return ft * FT_TO_MM


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# POLYGON YORDAMCHI FUNKSIYALAR
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def polygon_area_signed(pts):
    """Polygon maydonini hisoblash (ishorali). Soat yo'nalishi = manfiy."""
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
    """Polygon maydoni (absolyut)."""
    return abs(polygon_area_signed(pts))


def ensure_ccw(pts):
    """Nuqtalarni soat strelkasiga qarshi (CCW) tartibga keltirish."""
    if polygon_area_signed(pts) < 0:
        return list(reversed(pts))
    return list(pts)


def line_intersection(p1, d1, p2, d2):
    """
    Ikki chiziq kesishish nuqtasi.
    p1 + t*d1 = p2 + s*d2
    Qaytaradi: (x, y) yoki None
    """
    dx1, dy1 = d1
    dx2, dy2 = d2
    denom = dx1 * dy2 - dy1 * dx2
    if abs(denom) < 1e-10:
        return None
    t = ((p2[0] - p1[0]) * dy2 - (p2[1] - p1[1]) * dx2) / denom
    return (p1[0] + t * dx1, p1[1] + t * dy1)


def offset_polygon_inward(pts, distance):
    """
    Poligonni ichkariga 'distance' ga siljitish.
    Har bir qirrani ichki normalga ko'chirib, yangi kesishish nuqtalarini hisoblaydi.

    Args:
        pts: CCW tartibdagi nuqtalar [(x,y), ...]
        distance: Siljitish masofasi (ft)

    Returns:
        Yangi polygon nuqtalari yoki None (agar juda kichik bo'lsa)
    """
    n = len(pts)
    if n < 3:
        return None

    # Har bir qirra uchun siljitilgan chiziq
    shifted_edges = []
    for i in range(n):
        j = (i + 1) % n
        ex = pts[j][0] - pts[i][0]
        ey = pts[j][1] - pts[i][1]
        length = math.sqrt(ex * ex + ey * ey)
        if length < 1e-10:
            continue
        # Ichki normal (CCW polygon uchun: chapga burilish)
        nx = -ey / length
        ny = ex / length
        # Siljitilgan qirra boshlang'ich nuqtasi
        sp = (pts[i][0] + nx * distance, pts[i][1] + ny * distance)
        # Yo'nalish vektori
        d = (ex, ey)
        shifted_edges.append((sp, d, i, j))

    if len(shifted_edges) < 3:
        return None

    # Qo'shni qirralar kesishish nuqtalarini topish
    new_pts = []
    for idx in range(len(shifted_edges)):
        next_idx = (idx + 1) % len(shifted_edges)
        p1, d1, _, _ = shifted_edges[idx]
        p2, d2, _, _ = shifted_edges[next_idx]
        pt = line_intersection(p1, d1, p2, d2)
        if pt is None:
            # Parallel qirralar вЂ” o'rtacha nuqta
            pt = ((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0)
        new_pts.append(pt)

    # Maydon tekshiruvi
    if polygon_area(new_pts) < 1e-6:
        return None

    return new_pts


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# XONA CHEGARASIDAN NUQTALAR OLISH
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def get_room_boundary_points(room):
    """
    Revit Room elementidan chegara nuqtalarini olish.

    Args:
        room: Revit Room elementi

    Returns:
        [(x, y), ...] nuqtalar ro'yxati (ft koordinatalarda)
    """
    from Autodesk.Revit.DB import SpatialElementBoundaryOptions, SpatialElementBoundaryLocation

    opt = SpatialElementBoundaryOptions()
    opt.SpatialElementBoundaryLocation = SpatialElementBoundaryLocation.Finish
    segments_list = room.GetBoundarySegments(opt)

    if not segments_list or segments_list.Count == 0:
        return None

    # Birinchi boundary loop
    segments = segments_list[0]
    pts = []
    for seg in segments:
        curve = seg.GetCurve()
        pt = curve.GetEndPoint(0)
        pts.append((pt.X, pt.Y))

    if len(pts) < 3:
        return None

    return ensure_ccw(pts)


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# ENG YAQIN DEVORNI ANIQLASH
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def find_nearest_edge(polygon, click_point):
    """
    Foydalanuvchi bosgan nuqtaga eng yaqin qirrani topish.

    Args:
        polygon: [(x,y), ...] nuqtalar
        click_point: (x, y) foydalanuvchi bosgan nuqta

    Returns:
        edge_index: Eng yaqin qirra indeksi
    """
    n = len(polygon)
    best_dist = float('inf')
    best_idx = 0
    cx, cy = click_point

    for i in range(n):
        j = (i + 1) % n
        # Qirra o'rta nuqtasi
        mx = (polygon[i][0] + polygon[j][0]) / 2.0
        my = (polygon[i][1] + polygon[j][1]) / 2.0
        dist = math.sqrt((cx - mx) ** 2 + (cy - my) ** 2)
        if dist < best_dist:
            best_dist = dist
            best_idx = i

    return best_idx


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# ASOSIY SPIRAL GENERATSIYA
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def generate_ulitka_path(polygon, step_ft, wall_offset_ft, entry_edge_idx):
    """
    Ulitka (bifilyar spiral) yo'lini generatsiya qilish.

    Algoritm:
    1. Poligonni wall_offset ga ichkariga siljitish
    2. Spiral borish yo'li вЂ” tashqidan ichkariga (step oraliqda)
    3. Markazda U-burilish (step/2 siljish)
    4. Spiral qaytish yo'li вЂ” ichkaridan tashqariga

    Args:
        polygon: [(x,y), ...] xona chegarasi nuqtalari (CCW)
        step_ft: Qadam (ft)
        wall_offset_ft: Devordan chekinish (ft)
        entry_edge_idx: Kirish qirrasi indeksi

    Returns:
        {
            'supply_points': [(x,y), ...],  - Borish nuqtalari
            'return_points': [(x,y), ...],  - Qaytish nuqtalari
            'total_length_ft': float,       - Umumiy uzunlik
            'supply_length_ft': float,
            'return_length_ft': float
        }
    """
    # 1. Boshlang'ich polygon (devordan chekinish)
    base_poly = offset_polygon_inward(polygon, wall_offset_ft)
    if not base_poly:
        return None

    # 2. Borish spirali uchun ketma-ket offset polygonlar
    supply_polys = []
    offset = 0.0
    while True:
        poly = offset_polygon_inward(base_poly, offset)
        if poly is None:
            break
        # Polygon juda kichik bo'lsa to'xtash
        area = polygon_area(poly)
        if area < (step_ft * step_ft):
            break
        supply_polys.append(poly)
        offset += step_ft

    if not supply_polys:
        return None

    # 3. Spiral yo'lni qurish
    # Polygon nuqtalarini entry_edge dan boshlab aylantirish
    n = len(polygon)
    supply_points = []
    return_points = []

    # Borish yo'li вЂ” tashqi polygondan ichkariga
    for i, poly in enumerate(supply_polys):
        np_ = len(poly)
        # Entry qirrasidan boshlash uchun nuqtalarni aylantirish
        start_idx = entry_edge_idx % np_
        for j in range(np_):
            idx = (start_idx + j) % np_
            supply_points.append(poly[idx])
        # Oxirgi nuqtani qo'shish (loop yopish uchun emas, o'tish uchun)
        # Keyingi polygonga o'tish nuqtasi
        if i < len(supply_polys) - 1:
            # Ichki polygonning boshlang'ich nuqtasiga o'tish
            pass  # Nuqtalar ketma-ket qo'shiladi, elbow lar qo'yiladi

    # 4. Qaytish yo'li вЂ” yarim shag siljitilgan
    half_step = step_ft / 2.0
    return_polys = []
    offset = half_step
    while True:
        poly = offset_polygon_inward(base_poly, offset)
        if poly is None:
            break
        area = polygon_area(poly)
        if area < (step_ft * step_ft):
            break
        return_polys.append(poly)
        offset += step_ft

    # Qaytish вЂ” ichkaridan tashqariga (teskari tartib)
    for poly in reversed(return_polys):
        np_ = len(poly)
        start_idx = entry_edge_idx % np_
        for j in range(np_):
            idx = (start_idx + j) % np_
            return_points.append(poly[idx])

    # 5. Uzunlik hisoblash
    supply_len = _calc_path_length(supply_points)
    return_len = _calc_path_length(return_points)

    return {
        'supply_points': supply_points,
        'return_points': return_points,
        'total_length_ft': supply_len + return_len,
        'supply_length_ft': supply_len,
        'return_length_ft': return_len,
        'supply_polys': supply_polys,
        'return_polys': return_polys
    }


def generate_rect_ulitka(x_min, y_min, x_max, y_max, step_ft, wall_offset_ft, entry_side='bottom'):
    """
    To'rtburchak xona uchun soddalashtirilgan ulitka spirali.
    Bu funksiya to'g'ri burchakli xonalar uchun optimallashtirilgan.

    Args:
        x_min, y_min, x_max, y_max: Xona chegaralari (ft)
        step_ft: Qadam (ft)
        wall_offset_ft: Devordan chekinish (ft)
        entry_side: Kirish tomoni ('bottom', 'top', 'left', 'right')

    Returns:
        {
            'supply_points': [(x,y,z), ...],
            'return_points': [(x,y,z), ...],
            'total_length_ft': float
        }
    """
    # Ichki chegaralar
    left = x_min + wall_offset_ft
    right = x_max - wall_offset_ft
    bottom = y_min + wall_offset_ft
    top = y_max - wall_offset_ft

    if right - left < step_ft * 2 or top - bottom < step_ft * 2:
        return None

    # в•ђв•ђв•ђ BORISH (SUPPLY) SPIRALI в•ђв•ђв•ђ
    # Tashqidan ichkariga, soat strelkasi yo'nalishida
    supply_points = []
    s_left = left
    s_right = right
    s_bottom = bottom
    s_top = top

    # Boshlanish nuqtasi вЂ” entry side ga qarab
    if entry_side == 'bottom':
        # Pastdan kirish: chap-past burchak
        supply_points.append((s_left, s_bottom))
        direction = 'right'  # Birinchi yo'nalish
    elif entry_side == 'top':
        supply_points.append((s_right, s_top))
        direction = 'left'
    elif entry_side == 'left':
        supply_points.append((s_left, s_top))
        direction = 'down'
    else:  # right
        supply_points.append((s_right, s_bottom))
        direction = 'up'

    while True:
        if s_right - s_left < step_ft or s_top - s_bottom < step_ft:
            break

        if direction == 'right':
            supply_points.append((s_right, s_bottom))
            direction = 'up'
        elif direction == 'up':
            supply_points.append((s_right, s_top))
            direction = 'left'
            # Qirralarni ichkariga siljitish
            s_bottom += step_ft
            s_right -= step_ft
        elif direction == 'left':
            supply_points.append((s_left, s_top))
            direction = 'down'
        elif direction == 'down':
            supply_points.append((s_left, s_bottom))
            direction = 'right'
            # Qirralarni ichkariga siljitish
            s_top -= step_ft
            s_left += step_ft

    # в•ђв•ђв•ђ QAYTISH (RETURN) SPIRALI в•ђв•ђв•ђ
    # Ichkaridan tashqariga, yarim shag siljigan
    return_points = []
    half = step_ft / 2.0

    r_left = left + half
    r_right = right - half
    r_bottom = bottom + half
    r_top = top - half

    # Qaytish yo'lining ichki chegaralarini hisoblash
    # Borish spirali qancha loop qilgan bo'lsa, qaytish ham shuncha
    num_supply_loops = len(supply_points) // 4  # Taxminan

    # Ichki chegarani topish (borish spirali qayerda to'xtagan)
    inner_left = s_left
    inner_right = s_right
    inner_bottom = s_bottom
    inner_top = s_top

    # Qaytish вЂ” ichki chegaradan boshlab tashqariga
    r_left_cur = inner_left - half
    r_right_cur = inner_right + half
    r_bottom_cur = inner_bottom - half
    r_top_cur = inner_top + half

    # Qaytish nuqtalarini ichkaridan tashqariga to'plash
    ret_segments = []
    rl = r_left_cur
    rr = r_right_cur
    rb = r_bottom_cur
    rt = r_top_cur

    if entry_side == 'bottom':
        direction = 'left'  # Markazda teskari yo'nalish
    elif entry_side == 'top':
        direction = 'right'
    elif entry_side == 'left':
        direction = 'up'
    else:
        direction = 'down'

    # Markazdan tashqariga spirallash
    return_points.append((rl if direction in ('left', 'down') else rr,
                          rb if direction in ('right', 'down') else rt))

    while True:
        if rl > r_left and rr < r_right and rb > r_bottom and rt < r_top:
            pass  # Hali ichkarida

        if rr - rl < step_ft or rt - rb < step_ft:
            break

        if direction == 'left':
            return_points.append((rl, rt))
            direction = 'down'
        elif direction == 'down':
            return_points.append((rl, rb))
            direction = 'right'
            rt += step_ft
            rl -= step_ft
        elif direction == 'right':
            return_points.append((rr, rb))
            direction = 'up'
        elif direction == 'up':
            return_points.append((rr, rt))
            direction = 'left'
            rb -= step_ft
            rr += step_ft

        # Tashqi chegaraga yetganmi?
        if rl <= r_left and rr >= r_right and rb <= r_bottom and rt >= r_top:
            # Oxirgi nuqtalar
            if direction == 'left':
                return_points.append((r_left, rt))
            elif direction == 'down':
                return_points.append((rl, r_bottom))
            elif direction == 'right':
                return_points.append((r_right, rb))
            elif direction == 'up':
                return_points.append((rr, r_top))
            break

    # Uzunlik hisoblash
    supply_len = _calc_path_length(supply_points)
    return_len = _calc_path_length(return_points)

    return {
        'supply_points': supply_points,
        'return_points': return_points,
        'total_length_ft': supply_len + return_len,
        'supply_length_ft': supply_len,
        'return_length_ft': return_len
    }


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# XONANI ZONALARGA BO'LISH
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def calculate_num_circuits(area_m2, step_mm, max_circuit_m):
    """
    Kerakli kontur sonini hisoblash.

    Args:
        area_m2: Xona maydoni (mВІ)
        step_mm: Qadam (mm)
        max_circuit_m: Max kontur uzunligi (m)

    Returns:
        num_circuits: Konturlar soni
        total_pipe_m: Umumiy truba uzunligi (m)
    """
    # mВІ ga necha metr truba ketadi
    pipe_per_m2 = 1000.0 / step_mm  # masalan 200mm в†’ 5 m/mВІ
    total_pipe_m = area_m2 * pipe_per_m2
    # Konturlar soni (yuqoriga yaxlitlash)
    num_circuits = max(1, int(math.ceil(total_pipe_m / max_circuit_m)))
    return num_circuits, total_pipe_m


def split_room_into_zones(polygon, num_zones, split_edge_idx):
    """
    Xonani teng zonalarga bo'lish.

    Args:
        polygon: [(x,y), ...] xona chegarasi
        num_zones: Nechta zonaga bo'lish
        split_edge_idx: Qaysi qirra bo'ylab bo'lish

    Returns:
        List of zone polygons
    """
    if num_zones <= 1:
        return [polygon]

    # Bounding box
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)

    width = x_max - x_min
    height = y_max - y_min

    zones = []

    # Bo'lish qirrasi yo'nalishiga qarab
    # Entry qirra gorizontal bo'lsa вЂ” vertikalga bo'lamiz
    # Entry qirra vertikal bo'lsa вЂ” gorizontalga bo'lamiz
    n = len(polygon)
    i = split_edge_idx
    j = (i + 1) % n
    edge_dx = abs(polygon[j][0] - polygon[i][0])
    edge_dy = abs(polygon[j][1] - polygon[i][1])

    if edge_dx > edge_dy:
        # Gorizontal qirra вЂ” vertikal bo'lish (X bo'yicha)
        zone_width = width / num_zones
        for z in range(num_zones):
            zx_min = x_min + z * zone_width
            zx_max = x_min + (z + 1) * zone_width
            zone = [(zx_min, y_min), (zx_max, y_min),
                    (zx_max, y_max), (zx_min, y_max)]
            zones.append(zone)
    else:
        # Vertikal qirra вЂ” gorizontal bo'lish (Y bo'yicha)
        zone_height = height / num_zones
        for z in range(num_zones):
            zy_min = y_min + z * zone_height
            zy_max = y_min + (z + 1) * zone_height
            zone = [(x_min, zy_min), (x_max, zy_min),
                    (x_max, zy_max), (x_min, zy_max)]
            zones.append(zone)

    return zones


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# YORDAMCHI
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def _calc_path_length(points):
    """Nuqtalar ro'yxati bo'yicha yo'l uzunligini hisoblash (ft)."""
    total = 0.0
    for i in range(len(points) - 1):
        dx = points[i + 1][0] - points[i][0]
        dy = points[i + 1][1] - points[i][1]
        total += math.sqrt(dx * dx + dy * dy)
    return total


def path_length_in_meters(points):
    """Yo'l uzunligini metrlarda qaytarish."""
    return _calc_path_length(points) * 0.3048
# -*- coding: utf-8 -*-
"""
TPX Revit Pipe Creator вЂ” Revit API orqali truba va fitting yaratish moduli.
"""

import clr
clr.AddReference('RevitAPI')

from Autodesk.Revit.DB import *
from Autodesk.Revit.DB.Plumbing import Pipe, PipeType


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# FAILURE HANDLER
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

class TPXFailureHandler(IFailuresPreprocessor):
    """Revit ogohlantirishlarini bostirish."""
    def PreprocessFailures(self, failuresAccessor):
        fail_list = failuresAccessor.GetFailureMessages()
        for fail in fail_list:
            failuresAccessor.DeleteWarning(fail)
        return FailureProcessingResult.Continue


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# KONNEKTORLAR
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def get_connectors(elem):
    """Elementning MEP konnektorlarini qaytaradi."""
    try:
        if hasattr(elem, "ConnectorManager") and elem.ConnectorManager:
            return [c for c in elem.ConnectorManager.Connectors
                    if c.ConnectorType != ConnectorType.Logical]
        elif hasattr(elem, "MEPModel") and elem.MEPModel and elem.MEPModel.ConnectorManager:
            return [c for c in elem.MEPModel.ConnectorManager.Connectors
                    if c.ConnectorType != ConnectorType.Logical]
    except:
        pass
    return []


def find_nearest_connector(elem, point):
    """Elementning berilgan nuqtaga eng yaqin konnektorini topish."""
    conns = get_connectors(elem)
    if not conns:
        return None
    best = None
    best_dist = float('inf')
    for c in conns:
        dist = c.Origin.DistanceTo(point)
        if dist < best_dist:
            best_dist = dist
            best = c
    return best


def find_matching_connectors(pipe1, pipe2):
    """Ikki trubaning bir-biriga eng yaqin konnektorlarini topish."""
    conns1 = get_connectors(pipe1)
    conns2 = get_connectors(pipe2)
    if not conns1 or not conns2:
        return None, None

    best_c1, best_c2 = None, None
    best_dist = float('inf')
    for c1 in conns1:
        for c2 in conns2:
            dist = c1.Origin.DistanceTo(c2.Origin)
            if dist < best_dist:
                best_dist = dist
                best_c1 = c1
                best_c2 = c2
    return best_c1, best_c2


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# TRUBA YARATISH
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def create_pipe(doc, system_type_id, pipe_type_id, level_id, start_xyz, end_xyz):
    """
    Yangi truba yaratish.

    Args:
        doc: Revit Document
        system_type_id: ElementId вЂ” PipingSystemType
        pipe_type_id: ElementId вЂ” PipeType
        level_id: ElementId вЂ” Level
        start_xyz: XYZ вЂ” boshlanish nuqtasi
        end_xyz: XYZ вЂ” tugash nuqtasi

    Returns:
        Pipe elementi yoki None
    """
    try:
        pipe = Pipe.Create(doc, system_type_id, pipe_type_id, level_id,
                           start_xyz, end_xyz)
        return pipe
    except Exception as ex:
        return None


def set_pipe_diameter(pipe, diameter_ft):
    """Truba diametrini o'rnatish."""
    try:
        param = pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
        if param and not param.IsReadOnly:
            param.Set(diameter_ft)
    except:
        pass


def set_pipe_offset(pipe, offset_ft):
    """Truba offset (poldan balandlik) ni o'rnatish."""
    try:
        # Nijniy otmetka
        param = pipe.LookupParameter("РќРёР¶РЅСЏСЏ РѕС‚РјРµС‚РєР°")
        if param and not param.IsReadOnly:
            param.Set(offset_ft)
            return
        # Fallback: Start/End offset
        p1 = pipe.get_Parameter(BuiltInParameter.RBS_START_OFFSET_PARAM)
        p2 = pipe.get_Parameter(BuiltInParameter.RBS_END_OFFSET_PARAM)
        if p1 and not p1.IsReadOnly:
            p1.Set(offset_ft)
        if p2 and not p2.IsReadOnly:
            p2.Set(offset_ft)
    except:
        pass


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# ELBOW FITTING YARATISH
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def create_elbow_between_pipes(doc, pipe1, pipe2):
    """
    Ikki truba orasiga elbow (burilish) fitting yaratish.

    Args:
        doc: Revit Document
        pipe1: Birinchi Pipe
        pipe2: Ikkinchi Pipe

    Returns:
        FamilyInstance (elbow) yoki None
    """
    try:
        c1, c2 = find_matching_connectors(pipe1, pipe2)
        if c1 is None or c2 is None:
            return None

        elbow = doc.Create.NewElbowFitting(c1, c2)
        return elbow
    except Exception as ex:
        return None


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# SPIRAL TRUBALARNI YARATISH
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def create_pipes_from_path(doc, points, z_offset_ft, system_type_id,
                           pipe_type_id, level_id, diameter_mm=16):
    """
    Nuqtalar ro'yxatidan trubalar va elbowlar yaratish.

    Args:
        doc: Revit Document
        points: [(x, y), ...] 2D nuqtalar
        z_offset_ft: Poldan balandlik (ft)
        system_type_id: ElementId
        pipe_type_id: ElementId
        level_id: ElementId
        diameter_mm: Diametr (mm)

    Returns:
        {
            'pipes': [Pipe, ...],
            'fittings': [FamilyInstance, ...],
            'count': int
        }
    """
    diameter_ft = diameter_mm / 304.8
    pipes = []
    fittings = []

    for i in range(len(points) - 1):
        p1 = points[i]
        p2 = points[i + 1]

        # Juda qisqa segment вЂ” o'tkazib yuborish
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        import math
        seg_len = math.sqrt(dx * dx + dy * dy)
        if seg_len < 0.01:  # ~3mm dan qisqa
            continue

        start_pt = XYZ(p1[0], p1[1], z_offset_ft)
        end_pt = XYZ(p2[0], p2[1], z_offset_ft)

        pipe = create_pipe(doc, system_type_id, pipe_type_id, level_id,
                           start_pt, end_pt)
        if pipe:
            set_pipe_diameter(pipe, diameter_ft)
            pipes.append(pipe)

    # Regenerate вЂ” trubalar yaratilgandan keyin
    doc.Regenerate()

    # Elbowlar yaratish вЂ” qo'shni trubalar orasida
    for i in range(len(pipes) - 1):
        elbow = create_elbow_between_pipes(doc, pipes[i], pipes[i + 1])
        if elbow:
            fittings.append(elbow)

    return {
        'pipes': pipes,
        'fittings': fittings,
        'count': len(pipes)
    }


# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ
# PARAMETR YOZISH
# в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђ

def write_param(elem, param_name, value):
    """Elementga parametr qiymatini yozish."""
    try:
        if not elem.IsValidObject:
            return
        param = elem.LookupParameter(param_name)
        if param and not param.IsReadOnly:
            param.Set(str(value))
    except:
        pass


def write_params_to_elements(elements, params_dict):
    """
    Elementlar ro'yxatiga parametrlar yozish.

    Args:
        elements: [Element, ...]
        params_dict: {'param_name': value, ...}
    """
    for elem in elements:
        for name, value in params_dict.items():
            write_param(elem, name, value)
from pyrevit import script, forms, revit
from pyrevit.forms import WPFWindow

uidoc = revit.uidoc
doc = revit.doc

class TPXWindow(WPFWindow):
    def __init__(self, xaml_file_name):
        WPFWindow.__init__(self, xaml_file_name)
        self.doc = doc
        self.is_cancelled = True
        self.setup_ui()

    def setup_ui(self):
        self.btnRun.Click += self.btnRun_Click
        self.btnCancel.Click += self.btnCancel_Click

        from Autodesk.Revit.DB.Plumbing import PipeType, PipingSystemType
        # Pipe Types
        pipe_types = FilteredElementCollector(self.doc).OfClass(PipeType).ToElements()
        self.pipe_types_dict = {}
        for pt in pipe_types:
            try:
                name = Element.Name.GetValue(pt)
            except:
                try:
                    name = pt.Name
                except:
                    name = "PipeType_" + str(pt.Id.IntegerValue)
            self.pipe_types_dict[name] = pt

        for name in sorted(self.pipe_types_dict.keys()):
            self.cbPipeType.Items.Add(name)
            if "RAUTITAN stabil" in name:
                self.cbPipeType.SelectedItem = name

        if self.cbPipeType.SelectedItem is None and self.cbPipeType.Items.Count > 0:
            self.cbPipeType.SelectedIndex = 0

        # Piping Systems
        sys_types = FilteredElementCollector(self.doc).OfClass(PipingSystemType).ToElements()
        self.sys_types_dict = {}
        for st in sys_types:
            try:
                name = Element.Name.GetValue(st)
            except:
                try:
                    name = st.Name
                except:
                    name = "SysType_" + str(st.Id.IntegerValue)
            self.sys_types_dict[name] = st

        for name in sorted(self.sys_types_dict.keys()):
            self.cbSystemSupply.Items.Add(name)
            self.cbSystemReturn.Items.Add(name)
            if "РўРџ11" in name:
                self.cbSystemSupply.SelectedItem = name
            if "РўРџ21" in name:
                self.cbSystemReturn.SelectedItem = name

        if self.cbSystemSupply.SelectedItem is None and self.cbSystemSupply.Items.Count > 0:
            self.cbSystemSupply.SelectedIndex = 0
        if self.cbSystemReturn.SelectedItem is None and self.cbSystemReturn.Items.Count > 0:
            self.cbSystemReturn.SelectedIndex = 0

    def btnRun_Click(self, sender, e):
        self.is_cancelled = False
        self.Close()

    def btnCancel_Click(self, sender, e):
        self.is_cancelled = True
        self.Close()

def process_room():
    # UI ni ko'rsatish
    ui_file = script.get_bundle_file('ui.xaml')
    window = TPXWindow(ui_file)
    from Autodesk.Revit.UI import TaskDialog
    TaskDialog.Show("TPX Debug", "XAML yuklandi. Endi oyna ochilishi kerak.")
    window.ShowDialog()

    if window.is_cancelled:
        return

    # UI dan ma'lumotlarni o'qish
    step_mm = float(window.cbStep.Text)
    wall_offset_mm = float(window.tbWallOffset.Text)
    max_len_m = float(window.tbMaxLen.Text)
    
    pipe_type_name = window.cbPipeType.SelectedItem
    pipe_type_id = window.pipe_types_dict[pipe_type_name].Id
    
    sys_sup_name = window.cbSystemSupply.SelectedItem
    sys_sup_id = window.sys_types_dict[sys_sup_name].Id
    
    sys_ret_name = window.cbSystemReturn.SelectedItem
    sys_ret_id = window.sys_types_dict[sys_ret_name].Id
    
    dia_mm = float(window.cbDiameter.Text)
    z_offset_mm = float(window.tbZOffset.Text)

    circuits_str = window.cbCircuits.Text

    # 1. Xonani tanlash
    try:
        class RoomSelectionFilter(ISelectionFilter):
            def AllowElement(self, elem):
                return elem.Category and elem.Category.Id.IntegerValue == int(BuiltInCategory.OST_Rooms)
            def AllowReference(self, ref, pos):
                return False

        ref = uidoc.Selection.PickObject(ObjectType.Element, RoomSelectionFilter(), "Issiq pol uchun Xonani (Room) tanlang")
        room = doc.GetElement(ref)
    except Exception as e:
        return  # Bekor qilindi

    # 2. Ochiq uchlar yo'nalishini tanlash (Nuqta bosish)
    try:
        click_xyz = uidoc.Selection.PickPoint("Truba uchlari qaysi tomondan chiqishini ko'rsating (devorga yaqin bosing)")
    except:
        return

    # Xona chegarasini olish
    pts = get_room_boundary_points(room)
    if not pts:
        forms.alert("Xona chegarasi topilmadi!")
        return

    click_pt_2d = (click_xyz.X, click_xyz.Y)
    
    # Eng yaqin qirrani topish (entry_edge)
    entry_edge_idx = find_nearest_edge(pts, click_pt_2d)

    # Parametrlarni ft ga o'tkazish
    step_ft = mm_to_ft(step_mm)
    wall_offset_ft = mm_to_ft(wall_offset_mm)
    z_offset_ft = mm_to_ft(z_offset_mm)

    # Maydon va kontur sonini hisoblash
    area_ft2 = room.Area
    area_m2 = area_ft2 * 0.092903
    
    if "Avto" in circuits_str:
        num_circuits, expected_len = calculate_num_circuits(area_m2, step_mm, max_len_m)
    else:
        num_circuits = int(circuits_str.split()[0])

    print("Xona maydoni: {:.1f} m2".format(area_m2))
    print("Tanlangan konturlar soni: {}".format(num_circuits))

    # Xonani zonalarga bo'lish
    zones = split_room_into_zones(pts, num_circuits, entry_edge_idx)

    level_id = room.LevelId

    # Tranzaksiya boshlash
    t = Transaction(doc, "TPX: Ulitka chizish")
    t.Start()

    failure_options = t.GetFailureHandlingOptions()
    failure_options.SetFailuresPreprocessor(TPXFailureHandler())
    t.SetFailureHandlingOptions(failure_options)

    total_created = 0
    total_len_m = 0

    try:
        for i, zone_poly in enumerate(zones):
            # To'rtburchak spiralni sinab ko'ramiz (hozircha generic bifilyar o'rniga rect ishlatsa bo'ladi agar to'rtburchak bo'lsa)
            # Lekin general algoritmni chaqiramiz
            res = generate_ulitka_path(zone_poly, step_ft, wall_offset_ft, entry_edge_idx)
            
            if not res:
                # Agar general algoritm ishlamasa (oddiy to'rtburchak xona deb faraz qilib, rect chaqiramiz)
                xs = [p[0] for p in zone_poly]
                ys = [p[1] for p in zone_poly]
                xmin, xmax = min(xs), max(xs)
                ymin, ymax = min(ys), max(ys)
                
                # Qaysi tomondan kirishni aniqlash entry_edge_idx orqali
                # Bu soddalashtirilgan
                res = generate_rect_ulitka(xmin, ymin, xmax, ymax, step_ft, wall_offset_ft, entry_side='bottom')

            if res:
                # Supply
                sup_res = create_pipes_from_path(
                    doc, res['supply_points'], z_offset_ft, sys_sup_id, pipe_type_id, level_id, dia_mm)
                
                # Return
                ret_res = create_pipes_from_path(
                    doc, res['return_points'], z_offset_ft, sys_ret_id, pipe_type_id, level_id, dia_mm)
                
                total_created += sup_res['count'] + ret_res['count']
                len_m = res['total_length_ft'] * 0.3048
                total_len_m += len_m
                
                # Markazni tutashtirish (Supply oxiri bilan Return boshi)
                if sup_res['pipes'] and ret_res['pipes']:
                    last_sup = sup_res['pipes'][-1]
                    first_ret = ret_res['pipes'][0]
                    create_elbow_between_pipes(doc, last_sup, first_ret)

                print("Kontur {}: Uzunlik = {:.1f} m".format(i+1, len_m))
            else:
                print("Kontur {} ni yaratib bo'lmadi. Geometriya mos emas.".format(i+1))

        t.Commit()
        forms.alert("TPX Muvaffaqiyatli yakunlandi!\n\nKonturlar soni: {}\nUmumiy truba uzunligi: {:.1f} m\nYaratilgan trubalar: {}".format(
            num_circuits, total_len_m, total_created))
    except Exception as e:
        t.RollBack()
        import traceback
        traceback.print_exc()
        forms.alert("Xatolik yuz berdi: {}".format(str(e)))

try:
    process_room()
except Exception as e:
    import traceback
    err_msg = traceback.format_exc()
    try:
        with open(r's:\ANtigravity scriptts\prompt script\TPX_error.txt', 'w') as f:
            f.write(err_msg)
    except:
        pass
    from Autodesk.Revit.UI import TaskDialog
    try:
        TaskDialog.Show("TPX Xatoligi", "Kutilmagan xatolik yuz berdi. Iltimos, TPX_error.txt faylini tekshiring.")
    except:
        pass

