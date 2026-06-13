# -*- coding: utf-8 -*-
"""Automatica 1 — Issiq pol konturlarini avtomatik guruhlash, hisoblash va razdelitel joylashtirish."""
__title__   = "Automatica 1\n(Smart Heating)"
__version__ = "1.0.0"

import clr
import math
import sys
import traceback

clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('PresentationFramework')

from Autodesk.Revit.DB import *
from System.Windows import Window
from pyrevit import revit, DB, UI, forms, script

doc = revit.doc
uidoc = revit.uidoc
config = script.get_config()

# ═══════════════════════════════════════════════════════
# KONSTANTALAR
# ═══════════════════════════════════════════════════════

VALID_PIPE_CATS = [
    int(BuiltInCategory.OST_PipeCurves),
    int(BuiltInCategory.OST_PipeFitting),
    int(BuiltInCategory.OST_FlexPipeCurves),
    int(BuiltInCategory.OST_MechanicalEquipment)
]

PIPE_ONLY_CATS = [
    int(BuiltInCategory.OST_PipeCurves),
    int(BuiltInCategory.OST_PipeFitting),
    int(BuiltInCategory.OST_FlexPipeCurves)
]

GAP_MM = 20.0
GAP_FT = GAP_MM / 304.8
HALF_GAP_FT = GAP_FT / 2.0

# ═══════════════════════════════════════════════════════
# FAILURE HANDLER
# ═══════════════════════════════════════════════════════

class SimpleFailureHandler(IFailuresPreprocessor):
    """Revit'ning 'Tarmoq uzildi' kabi ogohlantirishlarini bostirish."""
    def PreprocessFailures(self, failuresAccessor):
        fail_list = failuresAccessor.GetFailureMessages()
        for fail in fail_list:
            failuresAccessor.DeleteWarning(fail)
        return FailureProcessingResult.Continue

# ═══════════════════════════════════════════════════════
# YORDAMCHI FUNKSIYALAR
# ═══════════════════════════════════════════════════════

def mm_to_ft(mm):
    return mm / 304.8

def ft_to_m(ft):
    return ft * 0.3048

def get_connectors(elem, include_logical=False):
    """Elementning MEP konnektorlarini qaytaradi."""
    try:
        if not elem.IsValidObject:
            return []
        if hasattr(elem, "ConnectorManager") and elem.ConnectorManager:
            return [c for c in elem.ConnectorManager.Connectors
                    if include_logical or c.ConnectorType != ConnectorType.Logical]
        elif hasattr(elem, "MEPModel") and elem.MEPModel and elem.MEPModel.ConnectorManager:
            return [c for c in elem.MEPModel.ConnectorManager.Connectors
                    if include_logical or c.ConnectorType != ConnectorType.Logical]
    except:
        pass
    return []

def get_elem_elevation(elem):
    """Elementning Z (balandlik) koordinatasini olishga harakat qiladi."""
    try:
        return elem.Location.Curve.Evaluate(0.5, True).Z
    except:
        try:
            return elem.Location.Point.Z
        except:
            return 0

def get_fitting_length(fitting):
    """Fiting uzunligini hisoblash: arc yoki konnektorlar orasidagi masofa."""
    # Arc Length = Radius * Angle
    angle_param = fitting.LookupParameter("Angle")
    if not angle_param:
        angle_param = fitting.LookupParameter("Угол")
    radius_param = fitting.LookupParameter("Радиус изгиба")

    if angle_param and radius_param:
        return radius_param.AsDouble() * angle_param.AsDouble()

    # Fallback: konnektorlar orasidagi masofa
    try:
        connectors = get_connectors(fitting)
        if len(connectors) >= 2:
            return connectors[0].Origin.DistanceTo(connectors[1].Origin)
    except:
        pass
    return 0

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

# ═══════════════════════════════════════════════════════
# TARMOQ TOPISH (NETWORK DISCOVERY)
# ═══════════════════════════════════════════════════════

def get_network(start_elem):
    """
    BFS bilan tarmoqni topish. 
    Qaytaradi: (network_elems, network_ids, tails, avg_x, avg_y)
    """
    network_ids = set()
    network_elems = []
    to_visit = [start_elem]
    tails = []

    while to_visit:
        elem = to_visit.pop(0)
        elem_id = elem.Id.IntegerValue

        if elem_id in network_ids:
            continue

        network_ids.add(elem_id)
        network_elems.append(elem)

        conns = get_connectors(elem)
        for conn in conns:
            if not conn.IsConnected:
                # Ochiq uchi — tail
                tails.append({
                    'elem': elem, 'conn': conn,
                    'x': conn.Origin.X, 'y': conn.Origin.Y, 'z': conn.Origin.Z
                })
                continue

            for ref_conn in conn.AllRefs:
                if ref_conn.Owner.Id.IntegerValue == elem_id:
                    continue

                neighbor = ref_conn.Owner
                cat = neighbor.Category
                if not cat:
                    continue

                cat_id = cat.Id.IntegerValue

                if cat_id not in VALID_PIPE_CATS:
                    # Boshqa kategoriya — tail
                    tails.append({
                        'elem': elem, 'conn': conn,
                        'x': conn.Origin.X, 'y': conn.Origin.Y, 'z': conn.Origin.Z
                    })
                    continue

                # 2 dan ortiq konnektorli fitting = troynik → tail
                n_conns = get_connectors(neighbor)
                if len(n_conns) > 2:
                    tails.append({
                        'elem': elem, 'conn': conn,
                        'x': conn.Origin.X, 'y': conn.Origin.Y, 'z': conn.Origin.Z
                    })
                    continue

                if neighbor.Id.IntegerValue not in network_ids:
                    to_visit.append(neighbor)

    # O'rtacha X va Y
    if tails:
        avg_x = sum(t['x'] for t in tails) / float(len(tails))
        avg_y = sum(t['y'] for t in tails) / float(len(tails))
    else:
        xs, ys, cnt = 0.0, 0.0, 0
        for e in network_elems:
            bb = e.get_BoundingBox(None)
            if bb:
                xs += (bb.Min.X + bb.Max.X) / 2.0
                ys += (bb.Min.Y + bb.Max.Y) / 2.0
                cnt += 1
        avg_x = xs / cnt if cnt > 0 else 0
        avg_y = ys / cnt if cnt > 0 else 0

    return network_elems, network_ids, tails, avg_x, avg_y

# ═══════════════════════════════════════════════════════
# UZUNLIK HISOBLASH (METRAJI)
# ═══════════════════════════════════════════════════════

def calc_total_length(elements):
    """Butun konturning UMUMIY uzunligini hisoblash (filtr YO'Q).
    Bu CL_Длина ТП parametriga yoziladi."""
    total_ft = 0.0
    for elem in elements:
        cat_id = elem.Category.Id.IntegerValue
        if cat_id == int(BuiltInCategory.OST_PipeCurves):
            p = elem.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH)
            if p:
                total_ft += p.AsDouble()
        elif cat_id == int(BuiltInCategory.OST_PipeFitting):
            p = elem.LookupParameter("Длина")
            if p:
                total_ft += p.AsDouble()
            else:
                total_ft += get_fitting_length(elem)
    return total_ft

def calc_filtered_length(elements, min_elev_ft):
    """Faqat min_elev dan TEPADAGI elementlar uzunligini hisoblash.
    Bu razdelitel quvvat hisobi uchun ishlatiladi."""
    total_ft = 0.0
    for elem in elements:
        cat_id = elem.Category.Id.IntegerValue

        # Balandlik filtri
        bot_elev = get_elem_elevation(elem)
        if bot_elev < min_elev_ft:
            continue

        if cat_id == int(BuiltInCategory.OST_PipeCurves):
            p = elem.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH)
            if p:
                total_ft += p.AsDouble()
        elif cat_id == int(BuiltInCategory.OST_PipeFitting):
            p = elem.LookupParameter("Длина")
            if p:
                total_ft += p.AsDouble()
            else:
                total_ft += get_fitting_length(elem)
    return total_ft

# ═══════════════════════════════════════════════════════
# AUTO-SPACING ANIQLASH
# ═══════════════════════════════════════════════════════

def find_auto_spacing(elems):
    """Parallel trubalarning o'qi oraliqini avtomatik aniqlash."""
    long_pipes = []
    for e in elems:
        if isinstance(e, DB.Plumbing.Pipe):
            try:
                length = e.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble() * 304.8
                if length > 500:
                    c = e.Location.Curve
                    pt0 = c.GetEndPoint(0)
                    pt1 = c.GetEndPoint(1)
                    vec = (pt1 - pt0).Normalize()
                    if vec.X < 0 or (abs(vec.X) < 0.001 and vec.Y < 0):
                        vec = -vec
                    mid = (pt0 + pt1) / 2.0
                    long_pipes.append({'mid': mid, 'vec': vec, 'length': length})
            except:
                pass

    if len(long_pipes) < 2:
        return 0

    # Parallel yo'nalishlarni guruhlash
    dirs = []
    for lp in long_pipes:
        found = False
        for d in dirs:
            if d['vec'].AngleTo(lp['vec']) < 0.2:  # ~11 daraja
                d['pipes'].append(lp)
                found = True
                break
        if not found:
            dirs.append({'vec': lp['vec'], 'pipes': [lp]})

    dirs.sort(key=lambda d: len(d['pipes']), reverse=True)
    main_pipes = dirs[0]['pipes']
    if len(main_pipes) < 2:
        return 0

    # Perpendicular proeksiya
    main_v = dirs[0]['vec']
    perp = XYZ(-main_v.Y, main_v.X, 0)
    projs = []
    for p in main_pipes:
        dot = p['mid'].DotProduct(perp) * 304.8
        projs.append(dot)

    projs.sort()
    diffs = []
    for i in range(1, len(projs)):
        d = projs[i] - projs[i - 1]
        if d > 50:
            diffs.append(d)

    if not diffs:
        return 0

    # Eng ko'p takrorlangan oraliq (50mm yaxlitlash)
    rounded = [int(round(d / 50.0) * 50) for d in diffs]
    freq = {}
    for r in rounded:
        freq[r] = freq.get(r, 0) + 1
    return max(freq.keys(), key=lambda k: freq[k])

# ═══════════════════════════════════════════════════════
# GRAFIK MARKAZ (YANGI USLUB)
# ═══════════════════════════════════════════════════════

def find_visual_center_pipe(elems, min_elev_ft=0):
    """
    Grafik markaz algoritmi (sodda arxitektura):
    1. Balandlik filtri (min_elev dan tepadagilar)
    2. Parallel guruh (yo'nalish bo'yicha)
    3. Shag bo'yicha ketma-ket qatorga guruhlash
    4. Eng ko'p trubali qator (4+ shart)
    5. Shu qatordagi eng qisqa truba
    6. O'rtasidan kesish
    
    Qaytaradi: (pipe_element, midpoint) yoki None
    """
    # ═══ 1-QADAM: Trubalarni yig'ish va balandlik filtri ═══
    pipes_data = []
    for e in elems:
        if not isinstance(e, DB.Plumbing.Pipe):
            continue
        try:
            if not e.IsValidObject:
                continue
            elev = get_elem_elevation(e)
            if elev < min_elev_ft:
                continue
            c = e.Location.Curve
            pt0 = c.GetEndPoint(0)
            pt1 = c.GetEndPoint(1)
            length_ft = e.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble()
            vec = (pt1 - pt0).Normalize()
            if vec.X < 0 or (abs(vec.X) < 0.001 and vec.Y < 0):
                vec = -vec
            pipes_data.append({
                'elem': e, 'vec': vec, 'length_ft': length_ft,
                'mid': (pt0 + pt1) / 2.0, 'curve': c
            })
        except:
            pass

    if len(pipes_data) < 4:
        return None

    # ═══ 2-QADAM: Parallel guruhlar (yo'nalish bo'yicha) ═══
    dir_groups = []
    for pd in pipes_data:
        placed = False
        for g in dir_groups:
            if g['vec'].AngleTo(pd['vec']) < 0.087:
                g['pipes'].append(pd)
                placed = True
                break
        if not placed:
            dir_groups.append({'vec': pd['vec'], 'pipes': [pd]})

    dir_groups.sort(key=lambda g: len(g['pipes']), reverse=True)
    parallel = dir_groups[0]['pipes']

    if len(parallel) < 4:
        return None

    # ═══ 3-QADAM: Perpendicular proeksiya va saralash ═══
    main_vec = dir_groups[0]['vec']
    perp = XYZ(-main_vec.Y, main_vec.X, 0)
    for p in parallel:
        p['proj'] = p['mid'].DotProduct(perp) * 304.8
    parallel.sort(key=lambda p: p['proj'])

    # ═══ 4-QADAM: Shag bo'yicha ketma-ket qatorlarni guruhlash ═══
    spacings = []
    for i in range(len(parallel) - 1):
        spacings.append(parallel[i + 1]['proj'] - parallel[i]['proj'])

    rows = []
    row_start = 0
    row_shag = None

    for i in range(len(spacings)):
        sp = spacings[i]
        rounded = int(round(sp / 50.0) * 50)

        if 50 <= rounded <= 400:
            if row_shag is None:
                row_shag = rounded
            elif abs(rounded - row_shag) > 30:
                row_end = i + 1
                if row_end - row_start >= 4:
                    rows.append({
                        'pipes': parallel[row_start:row_end],
                        'count': row_end - row_start,
                        'shag': row_shag
                    })
                row_start = i + 1
                row_shag = rounded
        else:
            row_end = i + 1
            if row_shag is not None and row_end - row_start >= 4:
                rows.append({
                    'pipes': parallel[row_start:row_end],
                    'count': row_end - row_start,
                    'shag': row_shag
                })
            row_start = i + 1
            row_shag = None

    # Oxirgi qator
    row_end = len(parallel)
    if row_shag is not None and row_end - row_start >= 4:
        rows.append({
            'pipes': parallel[row_start:row_end],
            'count': row_end - row_start,
            'shag': row_shag
        })
    if not rows:
        return None

    # ═══ 5-QADAM: Eng ko'p trubali qator ═══
    rows.sort(key=lambda r: r['count'], reverse=True)
    best_row = rows[0]

    # ═══ 6-QADAM: Eng qisqa truba → o'rtasidan kesish ═══
    shortest = min(best_row['pipes'], key=lambda p: p['length_ft'])
    pipe_elem = shortest['elem']
    crv = shortest['curve']
    midpt = crv.Evaluate(0.5, True)
    return (pipe_elem, midpt)

# ═══════════════════════════════════════════════════════
# TOPOLOGIK MARKAZ (ESKI USLUB — TUZATILGAN)
# ═══════════════════════════════════════════════════════

def find_topological_center(network_elems):
    """
    Yo'l bo'ylab 50% nuqtadagi trubani topish.
    Qaytaradi: (pipe_element, midpoint, param_val) yoki None
    """
    valid_map = {e.Id.IntegerValue: e for e in network_elems}
    adj = {eid: [] for eid in valid_map.keys()}

    for eid, el in valid_map.items():
        for c in get_connectors(el):
            if c.IsConnected:
                for r in c.AllRefs:
                    r_id = r.Owner.Id.IntegerValue
                    if r_id in valid_map and r_id != eid:
                        adj[eid].append(r_id)

    # Start node: faqat 1 ta qo'shniga ega
    start_nodes = [eid for eid, nghb in adj.items() if len(set(nghb)) == 1]
    start_n = start_nodes[0] if start_nodes else list(valid_map.keys())[0]

    # Yo'l qurib chiqamiz
    path = []
    vis = set()
    curr = start_n
    total_path_l = 0
    path_lens = []

    while curr is not None:
        path.append(curr)
        vis.add(curr)
        el = valid_map[curr]
        if isinstance(el, DB.Plumbing.Pipe):
            try:
                lp = el.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble()
            except:
                lp = 0
        else:
            lp = get_fitting_length(el)
        total_path_l += lp
        path_lens.append(lp)
        nxts = [n for n in adj[curr] if n not in vis]
        curr = nxts[0] if nxts else None

    if total_path_l < 0.001:
        return None

    # 50% nuqtani topish
    target_len = total_path_l / 2.0
    acc = 0.0
    tgt_id = None
    d_into = 0.0
    for i, eid in enumerate(path):
        if acc + path_lens[i] >= target_len - 0.0001:
            tgt_id = eid
            d_into = target_len - acc
            break
        acc += path_lens[i]

    if not tgt_id:
        tgt_id = path[-1]
        d_into = path_lens[-1] / 2.0

    target_elem = valid_map[tgt_id]

    # Agar fitting ustiga tushsa — eng yaqin trubaga o'tish
    if not hasattr(target_elem.Location, "Curve"):
        found_curve = False
        for offset in [1, -1, 2, -2, 3, -3]:
            pidx = path.index(tgt_id) + offset
            if 0 <= pidx < len(path):
                candidate = valid_map[path[pidx]]
                if hasattr(candidate.Location, "Curve"):
                    target_elem = candidate
                    try:
                        d_into = target_elem.get_Parameter(
                            BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble() / 2.0
                    except:
                        d_into = target_elem.Location.Curve.Length / 2.0
                    found_curve = True
                    break
        if not found_curve:
            return None

    closest_pipe = target_elem
    crv = closest_pipe.Location.Curve
    try:
        plen = closest_pipe.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble()
    except:
        plen = crv.Length

    param_val = min(1.0, max(0.0, d_into / plen if plen > 0 else 0.5))

    # Yo'nalishni to'g'rilash
    try:
        curr_idx = path.index(closest_pipe.Id.IntegerValue)
        if curr_idx > 0:
            prev_elem = valid_map[path[curr_idx - 1]]
            prev_pts = [c.Origin for c in get_connectors(prev_elem)]
            if prev_pts:
                d0_min = min(crv.GetEndPoint(0).DistanceTo(pt) for pt in prev_pts)
                d1_min = min(crv.GetEndPoint(1).DistanceTo(pt) for pt in prev_pts)
                if d1_min < d0_min:
                    param_val = 1.0 - param_val
    except:
        pass

    midpt = crv.Evaluate(param_val, True)
    return (closest_pipe, midpt, param_val)

# ═══════════════════════════════════════════════════════
# TRUBA KESISH VA RAZDELITEL JOYLASHTIRISH
# ═══════════════════════════════════════════════════════

def break_pipe_and_create_gap(doc, pipe, midpt):
    """
    Trubani kesish, union fitting o'chirish va gap yaratish.
    Qaytaradi: (original_pipe, new_pipe) yoki (pipe, None) agar xato.
    """
    union_ids_to_delete = set()

    # 1. Kesish
    new_pipe_id = DB.Plumbing.PlumbingUtils.BreakCurve(doc, pipe.Id, midpt)
    new_pipe = doc.GetElement(new_pipe_id)

    # 2. Union fitting topish va o'chirish
    known_ids = {pipe.Id.IntegerValue, new_pipe.Id.IntegerValue}
    search_radius = 50.0 / 304.8  # 50mm

    for pipe_check in [pipe, new_pipe]:
        for c in get_connectors(pipe_check, include_logical=True):
            if c.Origin.DistanceTo(midpt) < search_radius and c.IsConnected:
                for ref in c.AllRefs:
                    if ref.Owner.Id.IntegerValue not in known_ids:
                        union_ids_to_delete.add(ref.Owner.Id)

    deleted_count = 0
    for uid in union_ids_to_delete:
        try:
            doc.Delete(uid)
            deleted_count += 1
        except:
            pass

    # 3. Regenerate — union o'chirilgandan keyin
    doc.Regenerate()

    # 4. Gap yaratish (20mm)
    def shorten(p_elem, pt):
        try:
            c = p_elem.Location.Curve
            if isinstance(c, DB.Line):
                p0 = c.GetEndPoint(0)
                p1 = c.GetEndPoint(1)
                direction = (p1 - p0).Normalize()
                if p0.DistanceTo(pt) < p1.DistanceTo(pt):
                    p_elem.Location.Curve = DB.Line.CreateBound(
                        p0 + direction * HALF_GAP_FT, p1)
                else:
                    p_elem.Location.Curve = DB.Line.CreateBound(
                        p0, p1 - direction * HALF_GAP_FT)
        except:
            pass

    shorten(pipe, midpt)
    shorten(new_pipe, midpt)
    doc.Regenerate()

    return (pipe, new_pipe, deleted_count)

def place_equipment(doc, midpt, symbol, ref_pipe, crv):
    """Razdelitel uskunasini joylashtirish va aylantirish."""
    # Level aniqlash
    ref_level_id = ElementId.InvalidElementId
    try:
        ref_level_id = ref_pipe.get_Parameter(
            BuiltInParameter.RBS_START_LEVEL_PARAM).AsElementId()
    except:
        pass
    ref_level = doc.GetElement(ref_level_id) if ref_level_id != ElementId.InvalidElementId else None

    # Uskuna joylashtirish
    if ref_level:
        eq = doc.Create.NewFamilyInstance(
            midpt, symbol, ref_level, DB.Structure.StructuralType.NonStructural)
    else:
        eq = doc.Create.NewFamilyInstance(
            midpt, symbol, DB.Structure.StructuralType.NonStructural)

    doc.Regenerate()

    # Level va Offset to'g'rilash
    if ref_level and eq:
        try:
            param_level = eq.get_Parameter(BuiltInParameter.FAMILY_LEVEL_PARAM)
            if param_level and not param_level.IsReadOnly:
                param_level.Set(ref_level.Id)
            offset_param = eq.get_Parameter(BuiltInParameter.INSTANCE_ELEVATION_PARAM)
            if offset_param and not offset_param.IsReadOnly:
                offset_param.Set(midpt.Z - ref_level.Elevation)
        except:
            pass

    # Aylanish (truba yo'nalishi bo'yicha)
    try:
        pipe_dir = crv.Direction if hasattr(crv, 'Direction') else (
            crv.GetEndPoint(1) - crv.GetEndPoint(0)).Normalize()
        axis = Line.CreateBound(midpt, midpt + XYZ.BasisZ)
        angle = XYZ.BasisX.AngleTo(pipe_dir)
        cross = XYZ.BasisX.CrossProduct(pipe_dir)
        if cross.Z < 0:
            angle = -angle
        DB.ElementTransformUtils.RotateElement(doc, eq.Id, axis, angle)
    except:
        pass

    # Konnektorlarni uzish
    try:
        for c in get_connectors(eq, include_logical=True):
            for r in c.AllRefs:
                if r.Owner.Id != eq.Id:
                    c.DisconnectFrom(r)
    except:
        pass

    return eq

# ═══════════════════════════════════════════════════════
# UI SINFI
# ═══════════════════════════════════════════════════════

class AutomaticaWindow(forms.WPFWindow):
    def __init__(self, xaml_file_name):
        forms.WPFWindow.__init__(self, xaml_file_name)
        self.is_run = False

        # Uskuna turlarini yuklash
        equip_symbols = FilteredElementCollector(doc) \
            .OfCategory(BuiltInCategory.OST_MechanicalEquipment) \
            .OfClass(FamilySymbol).ToElements()

        self.valid_symbols = []
        for symbol in equip_symbols:
            fn = symbol.get_Parameter(BuiltInParameter.SYMBOL_FAMILY_NAME_PARAM)
            tn = symbol.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            f_name = (fn.AsString() if fn else "").lower()
            t_name = (tn.AsString() if tn else "").lower()
            if any(kw in f_name or kw in t_name
                   for kw in ["разделитель", "razdelitel", "коллектор", "kollektor"]):
                self.valid_symbols.append(symbol)

        if not self.valid_symbols:
            self.valid_symbols = list(equip_symbols)

        eq_items = []
        for s in self.valid_symbols:
            fn = s.get_Parameter(BuiltInParameter.SYMBOL_FAMILY_NAME_PARAM)
            tn = s.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            eq_items.append("{} — {}".format(
                fn.AsString() if fn else "", tn.AsString() if tn else ""))

        self.cmbEquipmentType.ItemsSource = eq_items

        # Konfiguratsiyani yuklash
        self._load_config()

    def _load_config(self):
        """Saqlangan sozlamalarni yuklash."""
        try:
            self.tbFloor.Text = config.get_option('AT1_Floor', '1 этаж')
            self.tbCollector.Text = config.get_option('AT1_Collector', '01')
            self.tbPrefix.Text = config.get_option('AT1_Prefix', 'kontur')
            self.tbMinLength.Text = config.get_option('AT1_MinLength', '1.0')
            self.tbStartNumber.Text = config.get_option('AT1_StartNumber', '1')
            self.txtZapas.Text = config.get_option('AT1_Zapas', '50')
            self.txtMinElev.Text = config.get_option('AT1_MinElev', '20')

            # Matritsa
            self.txtA100.Text = config.get_option('AT1_A100', '0.10')
            self.txtA150.Text = config.get_option('AT1_A150', '0.15')
            self.txtA200.Text = config.get_option('AT1_A200', '0.21')
            self.txtA250.Text = config.get_option('AT1_A250', '0.26')
            self.txtA300.Text = config.get_option('AT1_A300', '0.31')
            self.txtP100.Text = config.get_option('AT1_P100', '90')
            self.txtP150.Text = config.get_option('AT1_P150', '70')
            self.txtP200.Text = config.get_option('AT1_P200', '55')
            self.txtP250.Text = config.get_option('AT1_P250', '45')
            self.txtP300.Text = config.get_option('AT1_P300', '35')

            # Qadam
            spacing = config.get_option('AT1_Spacing', '🤖 Auto')
            for item in self.cbSpacing.Items:
                if item.Content == spacing:
                    self.cbSpacing.SelectedItem = item
                    break

            # Uskuna indeksi
            eq_idx = config.get_option('AT1_EqIndex', '0')
            idx = int(eq_idx)
            if 0 <= idx < len(self.valid_symbols):
                self.cmbEquipmentType.SelectedIndex = idx
            elif self.valid_symbols:
                self.cmbEquipmentType.SelectedIndex = 0

            # Saralash yo'nalishi
            sort_dir = config.get_option('AT1_SortDir', 'LR')
            if sort_dir == 'RL':
                self.rbRightLeft.IsChecked = True
            elif sort_dir == 'TB':
                self.rbTopBottom.IsChecked = True
            elif sort_dir == 'BT':
                self.rbBottomTop.IsChecked = True
            else:
                self.rbLeftRight.IsChecked = True

            # Joylashtirish uslubi
            place_mode = config.get_option('AT1_PlaceMode', 'topological')
            if place_mode == 'visual':
                self.rbVisualCenter.IsChecked = True
            else:
                self.rbTopological.IsChecked = True

            # Checkboxlar
            write_p = config.get_option('AT1_WriteParams', 'True')
            self.chkWriteParams.IsChecked = write_p == 'True'

            place_eq = config.get_option('AT1_PlaceEquip', 'True')
            self.chkPlaceEquipment.IsChecked = place_eq == 'True'

        except:
            # Agar config bo'sh bo'lsa, default qiymatlar UI XAML dan keladi
            if self.valid_symbols:
                self.cmbEquipmentType.SelectedIndex = 0

    def _save_config(self):
        """Sozlamalarni saqlash."""
        config.AT1_Floor = self.tbFloor.Text
        config.AT1_Collector = self.tbCollector.Text
        config.AT1_Prefix = self.tbPrefix.Text
        config.AT1_MinLength = self.tbMinLength.Text
        config.AT1_StartNumber = self.tbStartNumber.Text
        config.AT1_Zapas = self.txtZapas.Text
        config.AT1_MinElev = self.txtMinElev.Text
        config.AT1_Spacing = self.cbSpacing.Text

        config.AT1_A100 = self.txtA100.Text
        config.AT1_A150 = self.txtA150.Text
        config.AT1_A200 = self.txtA200.Text
        config.AT1_A250 = self.txtA250.Text
        config.AT1_A300 = self.txtA300.Text
        config.AT1_P100 = self.txtP100.Text
        config.AT1_P150 = self.txtP150.Text
        config.AT1_P200 = self.txtP200.Text
        config.AT1_P250 = self.txtP250.Text
        config.AT1_P300 = self.txtP300.Text

        config.AT1_EqIndex = self.cmbEquipmentType.SelectedIndex

        # Saralash yo'nalishi
        if self.rbRightLeft.IsChecked:
            config.AT1_SortDir = 'RL'
        elif self.rbTopBottom.IsChecked:
            config.AT1_SortDir = 'TB'
        elif self.rbBottomTop.IsChecked:
            config.AT1_SortDir = 'BT'
        else:
            config.AT1_SortDir = 'LR'

        # Joylashtirish uslubi
        config.AT1_PlaceMode = 'visual' if self.rbVisualCenter.IsChecked else 'topological'

        # Checkboxlar
        config.AT1_WriteParams = str(bool(self.chkWriteParams.IsChecked))
        config.AT1_PlaceEquip = str(bool(self.chkPlaceEquipment.IsChecked))

        script.save_config()

    def btnExecute_Click(self, sender, e):
        """Ishga tushirish tugmasi."""
        # Qiymatlarni tekshirish
        try:
            self.val_zapas = float(self.txtZapas.Text)
            self.val_min_elev = float(self.txtMinElev.Text)
            self.val_min_length = float(self.tbMinLength.Text.replace(',', '.'))
            self.val_start_number = int(self.tbStartNumber.Text)
            self.power_matrix = {
                100: float(self.txtP100.Text),
                150: float(self.txtP150.Text),
                200: float(self.txtP200.Text),
                250: float(self.txtP250.Text),
                300: float(self.txtP300.Text)
            }
            self.area_matrix = {
                100: float(self.txtA100.Text),
                150: float(self.txtA150.Text),
                200: float(self.txtA200.Text),
                250: float(self.txtA250.Text),
                300: float(self.txtA300.Text)
            }
        except:
            forms.alert("Sonlarni to'g'ri kiriting!", title="Xatolik")
            return

        self.selected_symbol = self.valid_symbols[self.cmbEquipmentType.SelectedIndex]
        self.config_Floor = self.tbFloor.Text
        self.config_Collector = self.tbCollector.Text
        self.config_Prefix = self.tbPrefix.Text
        self.config_Spacing = self.cbSpacing.Text

        # Saralash yo'nalishini aniqlash
        if self.rbRightLeft.IsChecked:
            self.sort_direction = 'RL'
        elif self.rbTopBottom.IsChecked:
            self.sort_direction = 'TB'
        elif self.rbBottomTop.IsChecked:
            self.sort_direction = 'BT'
        else:
            self.sort_direction = 'LR'

        # Joylashtirish uslubi
        self.place_mode = 'visual' if self.rbVisualCenter.IsChecked else 'topological'

        # Checkboxlar
        self.do_write_params = bool(self.chkWriteParams.IsChecked)
        self.do_place_equip = bool(self.chkPlaceEquipment.IsChecked)

        self._save_config()
        self.Close()
        self.is_run = True

    def btnClose_Click(self, sender, e):
        """Yopish tugmasi."""
        self.Close()

# ═══════════════════════════════════════════════════════
# ASOSIY ISHGA TUSHIRISH
# ═══════════════════════════════════════════════════════

ui_file = script.get_bundle_file('ui.xaml')
window = AutomaticaWindow(ui_file)
window.ShowDialog()

if not window.is_run:
    sys.exit()

# Elementlarni olish
selection = uidoc.Selection.GetElementIds()
if not selection:
    try:
        selection = [r.ElementId for r in uidoc.Selection.PickObjects(
            UI.Selection.ObjectType.Element, "Truba va fitinglarni tanlang...")]
    except:
        sys.exit()

if not selection:
    sys.exit()

elements = [doc.GetElement(i) for i in selection]
valid_elems = [e for e in elements
               if getattr(e, "Category", None)
               and e.Category.Id.IntegerValue in VALID_PIPE_CATS]

if not valid_elems:
    forms.alert("Truba, fiting yoki uskuna topilmadi!", title="Xatolik")
    sys.exit()

# ════════════════════════════════════════════
# TARMOQLARNI TOPISH
# ════════════════════════════════════════════

networks = []
visited_global = set()

for start_e in valid_elems:
    if start_e.Id.IntegerValue in visited_global:
        continue
    net_elems, net_ids, net_tails, avg_x, avg_y = get_network(start_e)
    if len(net_elems) < 2:
        continue
    visited_global.update(net_ids)
    networks.append({
        'elems': net_elems,
        'ids': net_ids,
        'tails': net_tails,
        'x': avg_x,
        'y': avg_y
    })

if not networks:
    forms.alert("Hech qanday kontur topilmadi!", title="Xatolik")
    sys.exit()

# ════════════════════════════════════════════
# SARALASH (4 YO'NALISH)
# ════════════════════════════════════════════

if window.sort_direction == 'LR':
    networks.sort(key=lambda n: n['x'])           # Chapdan → O'ngga
elif window.sort_direction == 'RL':
    networks.sort(key=lambda n: n['x'], reverse=True)  # O'ngdan → Chapga
elif window.sort_direction == 'TB':
    networks.sort(key=lambda n: n['y'], reverse=True)  # Tepadan → Pastga
elif window.sort_direction == 'BT':
    networks.sort(key=lambda n: n['y'])           # Pastdan → Tepaga

# ════════════════════════════════════════════
# MINIMAL UZUNLIK FILTRI
# ════════════════════════════════════════════

min_elev_ft = mm_to_ft(window.val_min_elev)
filtered_networks = []

for network in networks:
    # Butun kontur uzunligi (CL_Длина ТП uchun — FILTR YO'Q)
    total_len_ft = calc_total_length(network['elems'])
    total_len_m = ft_to_m(total_len_ft)
    
    # Minimal uzunlik filtri (butun kontur bo'yicha)
    if total_len_m < window.val_min_length:
        continue
    
    # Filtrli uzunlik (razdelitel quvvat hisobi uchun — faqat 20mm dan tepada)
    filtered_len_ft = calc_filtered_length(network['elems'], min_elev_ft)
    filtered_len_m = ft_to_m(filtered_len_ft)
    
    network['total_len_ft'] = total_len_ft
    network['total_len_m'] = total_len_m
    network['filtered_len_ft'] = filtered_len_ft
    network['filtered_len_m'] = filtered_len_m
    filtered_networks.append(network)

if not filtered_networks:
    forms.alert("Filtrdan o'tgan kontur topilmadi!\n"
                "(Min uzunlik: {}m, Min balandlik: {}mm)".format(
                    window.val_min_length, window.val_min_elev),
                title="Xatolik")
    sys.exit()

# ════════════════════════════════════════════
# ASOSIY JARAYON
# ════════════════════════════════════════════

tg = TransactionGroup(doc, "Automatica 1")
tg.Start()

# Uskuna aktivatsiyasi (Transaction kerak)
t_activate = Transaction(doc, "Automatica1 — Activate Symbol")
t_activate.Start()
if not window.selected_symbol.IsActive:
    window.selected_symbol.Activate()
    doc.Regenerate()
t_activate.Commit()

count_success = 0
total_unions = 0
messages = []
report_lines = []

with forms.ProgressBar(title="⚡ Automatica 1 ishlamoqda...", step=1, cancellable=True) as pb:
    for idx_n, network in enumerate(filtered_networks):
        if pb.cancelled:
            break
        pb.update_progress(idx_n, len(filtered_networks))

        group_num = idx_n + window.val_start_number
        adsk_group = "{}_{}_{}_{:02d}".format(
            window.config_Floor.split()[0] if window.config_Floor else "",
            window.config_Collector,
            window.config_Prefix,
            group_num
        )

        # Butun kontur uzunligi (parametrga yozish uchun)
        total_len_m = network['total_len_m']
        length_m_total = int(math.ceil(total_len_m + 1.0))
        
        # Filtrli uzunlik (quvvat hisobi uchun — faqat 20mm dan tepada)
        length_m = network['filtered_len_m']

        # ── Qadam aniqlash ──
        actual_shag = 200
        is_auto = False
        if "Auto" in window.config_Spacing:
            auto_val = find_auto_spacing(network['elems'])
            if auto_val >= 50:
                actual_shag = auto_val
                is_auto = True
        else:
            try:
                actual_shag = int(window.config_Spacing)
            except:
                actual_shag = 200

        # ── Quvvat hisoblash ──
        if actual_shag in window.power_matrix:
            matched_power = window.power_matrix[actual_shag]
        else:
            closest = min(window.power_matrix.keys(), key=lambda k: abs(k - actual_shag))
            matched_power = window.power_matrix[closest]

        if actual_shag in window.area_matrix:
            matched_area = window.area_matrix[actual_shag]
        else:
            closest_area = min(window.area_matrix.keys(), key=lambda k: abs(k - actual_shag))
            matched_area = window.area_matrix[closest_area]

        area_m2 = length_m * matched_area
        base_power = area_m2 * matched_power
        total_p = base_power + window.val_zapas

        spacing_str = "{} Auto".format(actual_shag) if is_auto else str(actual_shag)

        note_str = "L(obsh): {:.1f}m | L(pol): {:.1f}m | S: {:.1f}m² (Shag={}) | ⚡: {}Vt/m²".format(
            total_len_m, length_m, area_m2, spacing_str, matched_power)
        tech_char = "{:.0f} Vt (+{:.0f}) = {:.0f} Vt".format(
            base_power, window.val_zapas, total_p)

        # ── Transaction boshlash ──
        t = Transaction(doc, "Automatica1 — Kontur {}".format(group_num))
        opts = t.GetFailureHandlingOptions()
        opts.SetFailuresPreprocessor(SimpleFailureHandler())
        t.SetFailureHandlingOptions(opts)
        t.Start()

        used_visual = False

        try:
            # ── Markazni aniqlash ──
            cut_pipe = None
            midpt = None
            crv = None

            if window.place_mode == 'visual':
                result = find_visual_center_pipe(network['elems'], min_elev_ft)
                if result:
                    cut_pipe, midpt = result
                    crv = cut_pipe.Location.Curve
                    used_visual = True
                else:
                    # Fallback: topologik
                    result = find_topological_center(network['elems'])
                    if result:
                        cut_pipe, midpt, _ = result
                        crv = cut_pipe.Location.Curve
            else:
                result = find_topological_center(network['elems'])
                if result:
                    cut_pipe, midpt, _ = result
                    crv = cut_pipe.Location.Curve

            if not cut_pipe or not midpt or not crv:
                messages.append("⚠️ Kontur #{}: Markaz topilmadi.".format(group_num))
                t.RollBack()
                continue

            # ── Razdelitel joylashtirish ──
            new_pipe = None
            eq = None

            if window.do_place_equip:
                # Kesish
                try:
                    orig_pipe, new_pipe, del_count = break_pipe_and_create_gap(
                        doc, cut_pipe, midpt)
                    total_unions += del_count
                except Exception as ex:
                    messages.append("⚠️ Kontur #{}: Kesishda xato: {}".format(
                        group_num, str(ex)))
                    t.RollBack()
                    continue

                # Uskuna joylashtirish
                # Curve ni yangilash (BreakCurve dan keyin o'zgargan bo'lishi mumkin)
                try:
                    crv = cut_pipe.Location.Curve
                except:
                    pass

                eq = place_equipment(doc, midpt, window.selected_symbol, cut_pipe, crv)

                # Uskuna parametrlari
                if eq:
                    try:
                        w_p = eq.LookupParameter("ADSK_Тепловая мощность")
                        if w_p:
                            try:
                                internal_power = DB.UnitUtils.ConvertToInternalUnits(
                                    total_p, DB.UnitTypeId.Watts)
                            except AttributeError:
                                internal_power = DB.UnitUtils.ConvertToInternalUnits(
                                    total_p, DB.UnitType.UT_Watts)
                            w_p.Set(internal_power)

                        lp = eq.LookupParameter("Длина") or eq.LookupParameter("ADSK_Размер_Длина")
                        if lp:
                            lp.Set(GAP_FT)

                        pdiam = cut_pipe.get_Parameter(
                            BuiltInParameter.RBS_PIPE_DIAMETER_PARAM).AsDouble()
                        dp = eq.LookupParameter("DN")
                        if dp:
                            dp.Set(pdiam)

                        write_param(eq, "ADSK_Группирование", adsk_group)
                        write_param(eq, "RB_номер_коллектора", window.config_Collector)
                        write_param(eq, "ADSK_Техническая характеристика", tech_char)
                        write_param(eq, "ADSK_Примечание", note_str)
                    except:
                        pass

            # ── Parametrlarni yozish ──
            if window.do_write_params:
                all_elems_to_write = list(network['elems'])
                if new_pipe:
                    all_elems_to_write.append(new_pipe)

                for e in all_elems_to_write:
                    try:
                        write_param(e, "ADSK_Группирование", adsk_group)
                        write_param(e, "CL_Длина ТП", str(length_m_total))
                        write_param(e, "CL_Шаг", str(actual_shag))
                        write_param(e, "CL_Номер контура ТП", group_num)
                        write_param(e, "RB_номер_коллектора", window.config_Collector)
                        write_param(e, "Комментарии", window.config_Floor)
                        write_param(e, "ADSK_Примечание", note_str)
                        write_param(e, "ADSK_Техническая характеристика", tech_char)
                    except:
                        pass  # O'chirilgan yoki noto'g'ri element

            t.Commit()
            count_success += 1

            # ── Hisobot qatori ──
            mode_str = "📐 Grafik" if used_visual else "🔬 Topologik"
            report_lines.append(
                "  #{:02d} ({}): L={:.0f}m | Pol={:.1f}m | S={:.1f}m² | ⚡{:.0f}Vt | {}={} | {}".format(
                    group_num, adsk_group, total_len_m, length_m, area_m2, total_p,
                    "Shag", spacing_str, mode_str))

        except Exception as ex:
            messages.append("⚠️ Kontur #{}: Xato: {}".format(group_num, str(ex)))
            if t.HasStarted() and not t.HasEnded():
                t.RollBack()

tg.Assimilate()

# ═══════════════════════════════════════════════════════
# YAKUNIY HISOBOT
# ═══════════════════════════════════════════════════════

msg = "✅ AUTOMATICA 1 — YAKUNLANDI!\n\n"
msg += "📊 Natijalar:\n"
msg += "─────────────────────────────\n"
msg += "✔️ Muvaffaqiyatli: {} ta kontur\n".format(count_success)
msg += "🔗 Union o'chirildi: {} ta\n".format(total_unions)
msg += "📝 Parametrlar: {}\n".format("Yozildi" if window.do_write_params else "O'tkazildi")
msg += "🔧 Razdelitel: {}\n".format("Joylashtirildi" if window.do_place_equip else "O'tkazildi")
msg += "🧭 Saralash: {}\n".format({
    'LR': '◀▶ Chapdan → O\'ngga',
    'RL': '▶◀ O\'ngdan → Chapga',
    'TB': '▲▼ Tepadan → Pastga',
    'BT': '▼▲ Pastdan → Tepaga'
}[window.sort_direction])
msg += "─────────────────────────────\n"

if report_lines:
    msg += "\n📋 Konturlar:\n"
    for rl in report_lines:
        msg += rl + "\n"

if messages:
    msg += "\n⚠️ Ogohlantirishlar:\n"
    for m in messages:
        msg += m + "\n"

msg += "\n─────────────────────────────\n"
msg += "⚡ Antigravity Workflow v{}\n".format(__version__)

forms.alert(msg, title="Automatica 1 — Natija")
