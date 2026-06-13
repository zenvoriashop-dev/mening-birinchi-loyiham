# -*- coding: utf-8 -*-
"""Barcha konturlarni guruhlash, markazni kesish, razdelitel qo'yish va sistemani taqsimlash."""
__title__   = "Smart Circuits\n(Guruhlash + Vt + Sistema)"
__version__ = "1.0.0"

import clr
import math
import sys

clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('PresentationFramework')

from Autodesk.Revit.DB import *
from System.Windows import Window
from pyrevit import revit, DB, UI, forms, script

doc = revit.doc
uidoc = revit.uidoc
config = script.get_config()

def mm_to_ft(mm):
    return mm * 0.00328084

def get_connectors(elem):
    try:
        if hasattr(elem, "ConnectorManager") and elem.ConnectorManager:
            return [c for c in elem.ConnectorManager.Connectors if c.ConnectorType != ConnectorType.Logical]
        elif hasattr(elem, "MEPModel") and elem.MEPModel and elem.MEPModel.ConnectorManager:
            return [c for c in elem.MEPModel.ConnectorManager.Connectors if c.ConnectorType != ConnectorType.Logical]
    except:
        pass
    return []

def get_network(start_elem):
    """
    Bitta trubadan boshlab unga ulangan barcha ochiq kontur (loop) larni qidiradi.
    Tails (uchlari) ning XYZ koordinatalarini qaytaradi.
    """
    network_ids = set()
    network_elems = []
    to_visit = [start_elem]
    tails = []
    
    valid_pipe_cats = [
        int(BuiltInCategory.OST_PipeCurves), 
        int(BuiltInCategory.OST_PipeFitting),
        int(BuiltInCategory.OST_FlexPipeCurves),
        int(BuiltInCategory.OST_MechanicalEquipment) # Razdelitellar uchun ham davom etishga ruxsat
    ]
    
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
                # Ochiq uchi topildi
                tails.append({'elem': elem, 'conn': conn, 'z': conn.Origin.Z, 'x': conn.Origin.X})
                continue
                
            for ref_conn in conn.AllRefs:
                if ref_conn.Owner.Id.IntegerValue == elem_id:
                    continue
                
                neighbor = ref_conn.Owner
                cat = neighbor.Category
                if not cat: continue
                
                cat_id = cat.Id.IntegerValue
                
                if cat_id not in valid_pipe_cats:
                    tails.append({'elem': elem, 'conn': conn, 'z': conn.Origin.Z, 'x': conn.Origin.X})
                    continue
                
                n_conns = get_connectors(neighbor)
                if len(n_conns) > 2:
                    tails.append({'elem': elem, 'conn': conn, 'z': conn.Origin.Z, 'x': conn.Origin.X})
                    continue
                    
                if neighbor.Id.IntegerValue not in network_ids:
                    to_visit.append(neighbor)
                        
    # Sort tails by X coordinate or just compute an average X for left-to-right sorting of loops
    avg_x = 0
    if len(tails) > 0:
        avg_x = sum([t['x'] for t in tails]) / float(len(tails))
    else:
        avg_x = sum([(e.get_BoundingBox(None).Min.X + e.get_BoundingBox(None).Max.X)/2.0 for e in network_elems if e.get_BoundingBox(None)]) / float(len(network_elems)+1)

    return network_elems, network_ids, tails, avg_x

def get_fitting_length(fitting):
    # Arc Length = Radius * Angle
    angle_param = fitting.LookupParameter("Angle")
    if not angle_param: angle_param = fitting.LookupParameter("Угол")
    radius_param = fitting.LookupParameter("Радиус изгиба")
    
    if angle_param and radius_param:
        return radius_param.AsDouble() * angle_param.AsDouble()
    try:
        connectors = get_connectors(fitting)
        if len(connectors) >= 2:
            return connectors[0].Origin.DistanceTo(connectors[1].Origin)
    except:
        pass
    return 0

def calc_network_metraj(elements, min_elev_ft):
    total_ft = 0.0
    for elem in elements:
        cat_id = elem.Category.Id.IntegerValue
        # Calculate bottom elevation intuitively
        try:
            bot_elev = elem.Location.Curve.Evaluate(0.5, True).Z
        except:
            try:
                bot_elev = elem.Location.Point.Z
            except:
                bot_elev = 0
                
        if bot_elev < min_elev_ft:
            continue
            
        if cat_id == int(BuiltInCategory.OST_PipeCurves):
            p = elem.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH)
            if p: total_ft += p.AsDouble()
        elif cat_id == int(BuiltInCategory.OST_PipeFitting):
            p = elem.LookupParameter("Длина")
            if p: total_ft += p.AsDouble()
            else: total_ft += get_fitting_length(elem)
    return total_ft

def write_param(elem, param_name, value):
    param = elem.LookupParameter(param_name)
    if param and not param.IsReadOnly:
        param.Set(str(value))

def set_system_type(doc, piping_system_id, pipe_element):
    """Assigns the piping system type to the pipe segment"""
    try:
        pipe_element.SetSystemType(piping_system_id)
        return True
    except:
        pass
    try:
        param = pipe_element.get_Parameter(BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
        if param and not param.IsReadOnly:
            param.Set(piping_system_id)
            return True
    except:
        pass
    return False

def find_auto_spacing(elems):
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
                    if vec.X < 0 or (vec.X == 0 and vec.Y < 0):
                        vec = -vec
                    mid = (pt0 + pt1) / 2.0
                    long_pipes.append({'mid': mid, 'vec': vec})
            except: pass
            
    if len(long_pipes) < 2: return 0
    dirs = []
    for lp in long_pipes:
        found = False
        for d in dirs:
            if d['vec'].AngleTo(lp['vec']) < 0.2:
                d['pipes'].append(lp)
                found = True
                break
        if not found:
            dirs.append({'vec': lp['vec'], 'pipes': [lp]})
            
    dirs.sort(key=lambda d: len(d['pipes']), reverse=True)
    main_pipes = dirs[0]['pipes']
    if len(main_pipes) < 2: return 0
    
    main_v = dirs[0]['vec']
    perp = XYZ(-main_v.Y, main_v.X, 0)
    projs = []
    for p in main_pipes:
        dot = p['mid'].DotProduct(perp) * 304.8
        projs.append(dot)
        
    projs.sort()
    diffs = []
    for i in range(1, len(projs)):
        d = projs[i] - projs[i-1]
        if d > 50:
            diffs.append(d)
            
    if not diffs: return 0
    rounded = [int(round(d / 50.0) * 50) for d in diffs]
    freq = {}
    for r in rounded: freq[r] = freq.get(r, 0) + 1
    return max(freq.keys(), key=lambda k: freq[k])

class SmartCircuitWindow(forms.WPFWindow):
    def __init__(self, xaml_file_name):
        forms.WPFWindow.__init__(self, xaml_file_name)
        
        # Load Systems
        systems = FilteredElementCollector(doc).OfClass(DB.Plumbing.PipingSystemType).ToElements()
        self.sys_dict = {}
        items = []
        for s in systems:
            param = s.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            if not param: param = s.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_NAME)
            s_name = param.AsString() if param else getattr(s, "Name", "System-" + str(s.Id.IntegerValue))
            self.sys_dict[s_name] = s.Id
            items.append(s_name)
            
        self.cmbSupplySystem.ItemsSource = items
        self.cmbReturnSystem.ItemsSource = items
        
        # Load Equipment
        equip_symbols = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_MechanicalEquipment).OfClass(FamilySymbol).ToElements()
        self.valid_symbols = []
        for symbol in equip_symbols:
            fn = symbol.get_Parameter(BuiltInParameter.SYMBOL_FAMILY_NAME_PARAM)
            tn = symbol.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            f_name = (fn.AsString() if fn else "").lower()
            t_name = (tn.AsString() if tn else "").lower()
            if "разделитель" in f_name or "разделитель" in t_name or "razdelitel" in f_name or "razdelitel" in t_name:
                self.valid_symbols.append(symbol)
        if not self.valid_symbols:
            self.valid_symbols = list(equip_symbols)
        
        eq_items = []
        for s in self.valid_symbols:
            fn = s.get_Parameter(BuiltInParameter.SYMBOL_FAMILY_NAME_PARAM)
            tn = s.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            eq_items.append((fn.AsString() if fn else "") + " - " + (tn.AsString() if tn else ""))
        self.cmbEquipmentType.ItemsSource = eq_items
        
        # Restore logic
        if getattr(config, 'eq_index', None) is not None and int(config.eq_index) < len(self.valid_symbols):
            self.cmbEquipmentType.SelectedIndex = int(config.eq_index)
        elif self.valid_symbols:
            self.cmbEquipmentType.SelectedIndex = 0
            
        if getattr(config, 'sup_index', None) is not None and int(config.sup_index) < len(items):
            self.cmbSupplySystem.SelectedIndex = int(config.sup_index)
        if getattr(config, 'ret_index', None) is not None and int(config.ret_index) < len(items):
            self.cmbReturnSystem.SelectedIndex = int(config.ret_index)
            
        self.tbFloor.Text = config.get_option('SC_Floor', '1 этаж')
        self.tbCollector.Text = config.get_option('SC_Collector', '01')
        self.tbPrefix.Text = config.get_option('SC_Prefix', 'kontur')
        
        spacing = config.get_option('SC_Spacing', '200')
        for item in self.cbSpacing.Items:
            if item.Content == spacing:
                self.cbSpacing.SelectedItem = item
                break
                
        self.txtA100.Text = config.get_option('SC_A100', '0.10')
        self.txtA150.Text = config.get_option('SC_A150', '0.15')
        self.txtA200.Text = config.get_option('SC_A200', '0.21')
        self.txtA250.Text = config.get_option('SC_A250', '0.26')
        self.txtA300.Text = config.get_option('SC_A300', '0.31')
        self.txtP100.Text = config.get_option('SC_P100', '90')
        self.txtP150.Text = config.get_option('SC_P150', '70')
        self.txtP200.Text = config.get_option('SC_P200', '55')
        self.txtP250.Text = config.get_option('SC_P250', '45')
        self.txtP300.Text = config.get_option('SC_P300', '35')
        self.txtZapas.Text = config.get_option('SC_Zapas', '50')
        self.txtMinElev.Text = config.get_option('SC_MinElev', '20')
        
        tb = config.get_option('SC_TopBottom', 0)
        self.cmbTopBottomLogic.SelectedIndex = tb

    def btnExecute_Click(self, sender, e):
        self.config_Floor = self.tbFloor.Text
        self.config_Collector = self.tbCollector.Text
        self.config_Prefix = self.tbPrefix.Text
        self.config_Spacing = self.cbSpacing.Text
        
        try:
            self.val_zapas = float(self.txtZapas.Text)
            self.val_min_elev = float(self.txtMinElev.Text)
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
            
        if self.cmbSupplySystem.SelectedIndex < 0 or self.cmbReturnSystem.SelectedIndex < 0:
            forms.alert("Podacha va Obratka sistemalarini tanlang!", title="Xatolik")
            return
            
        sup_name = self.cmbSupplySystem.SelectedItem
        ret_name = self.cmbReturnSystem.SelectedItem
        self.sys_sup_id = self.sys_dict[sup_name]
        self.sys_ret_id = self.sys_dict[ret_name]
        self.is_top_supply = (self.cmbTopBottomLogic.SelectedIndex == 0)
        self.selected_symbol = self.valid_symbols[self.cmbEquipmentType.SelectedIndex]
        
        # Save config
        config.SC_Floor = self.config_Floor
        config.SC_Collector = self.config_Collector
        config.SC_Prefix = self.config_Prefix
        config.SC_Spacing = self.config_Spacing
        config.SC_A100 = self.txtA100.Text
        config.SC_A150 = self.txtA150.Text
        config.SC_A200 = self.txtA200.Text
        config.SC_A250 = self.txtA250.Text
        config.SC_A300 = self.txtA300.Text
        config.SC_P100 = self.txtP100.Text
        config.SC_P150 = self.txtP150.Text
        config.SC_P200 = self.txtP200.Text
        config.SC_P250 = self.txtP250.Text
        config.SC_P300 = self.txtP300.Text
        config.SC_Zapas = self.txtZapas.Text
        config.SC_MinElev = self.txtMinElev.Text
        config.SC_TopBottom = self.cmbTopBottomLogic.SelectedIndex
        config.eq_index = self.cmbEquipmentType.SelectedIndex
        config.sup_index = self.cmbSupplySystem.SelectedIndex
        config.ret_index = self.cmbReturnSystem.SelectedIndex
        script.save_config()
        
        self.Close()
        self.is_run = True

ui_file = script.get_bundle_file('ui.xaml')
window = SmartCircuitWindow(ui_file)
window.is_run = False
window.ShowDialog()

if not window.is_run:
    sys.exit()

selection = uidoc.Selection.GetElementIds()
if not selection:
    try:
        selection = [r.ElementId for r in uidoc.Selection.PickObjects(UI.Selection.ObjectType.Element, "Truba va fitinglarni tanlang...")]
    except:
        sys.exit()
        
if not selection:
    sys.exit()

valid_cats = [int(BuiltInCategory.OST_PipeCurves), int(BuiltInCategory.OST_PipeFitting), int(BuiltInCategory.OST_FlexPipeCurves), int(BuiltInCategory.OST_MechanicalEquipment)]
elements = [doc.GetElement(i) for i in selection]
valid_elems = [e for e in elements if getattr(e, "Category", None) and e.Category.Id.IntegerValue in valid_cats]

networks = []
visited_global = set()

# Tarmoqlarni izlash
for start_e in valid_elems:
    if start_e.Id.IntegerValue in visited_global:
        continue
    net_elems, net_ids, net_tails, avg_x = get_network(start_e)
    if len(net_elems) < 2: 
        continue # ignore loose single items
    visited_global.update(net_ids)
    networks.append({
        'elems': net_elems, 
        'ids': net_ids,
        'tails': net_tails,
        'x': avg_x
    })

networks.sort(key=lambda n: n['x']) # Chapdan o'ngga

t = Transaction(doc, "SmartCircuits & Calc")
t.Start()

if not window.selected_symbol.IsActive:
    window.selected_symbol.Activate()
    doc.Regenerate()

import traceback
messages = []
count_success = 0
system_tasks = []

min_elev_ft = mm_to_ft(window.val_min_elev)

with forms.ProgressBar(title="Tarmoqlar ishlanmoqda...", step=1, cancellable=True) as pb:
    for idx_n, network in enumerate(networks):
        if pb.cancelled: break
        pb.update_progress(idx_n, len(networks))
        
        group_num = idx_n + 1
        adsk_group = "{}_{}_{}_{}".format(window.config_Floor.split()[0] if window.config_Floor else "", window.config_Collector, window.config_Prefix, group_num)
        
        length_ft = calc_network_metraj(network['elems'], min_elev_ft)
        length_m = length_ft * 0.3048
        length_m_total = math.ceil(length_m + 1.0)
        
        # Determine actual spacing
        actual_shag = 200
        is_auto = False
        if "Auto" in window.config_Spacing:
            auto_val = find_auto_spacing(network['elems'])
            if auto_val >= 50:
                actual_shag = auto_val
                is_auto = True
        else:
            try: actual_shag = int(window.config_Spacing)
            except: actual_shag = 200
            
        # Select matching power
        if actual_shag in window.power_matrix:
            matched_power = window.power_matrix[actual_shag]
        else:
            closest = min(window.power_matrix.keys(), key=lambda k: abs(k - actual_shag))
            matched_power = window.power_matrix[closest]
            
        # Select matching Area
        if actual_shag in window.area_matrix:
            matched_area = window.area_matrix[actual_shag]
        else:
            closest_area = min(window.area_matrix.keys(), key=lambda k: abs(k - actual_shag))
            matched_area = window.area_matrix[closest_area]
            
        area_m2 = length_m * matched_area
        base_power = area_m2 * matched_power
        total_p = base_power + window.val_zapas
        
        spacing_str = "{} Auto".format(actual_shag) if is_auto else str(actual_shag)
        
        # Tizimlarni ajratish mantiqiy qismi oxiriga ko'chirildi (Truba kesilgandan so'ng)
        tails = network['tails']
        
        # Markazni topish topologiyasi
        valid_map = {e.Id.IntegerValue: e for e in network['elems']}
        adj = {eid: [] for eid in valid_map.keys()}
        for eid, el in valid_map.items():
            for c in get_connectors(el):
                if c.IsConnected:
                    for r in c.AllRefs:
                        r_id = r.Owner.Id.IntegerValue
                        if r_id in valid_map and r_id != eid:
                            adj[eid].append(r_id)
                            
        start_nodes = [eid for eid, nghb in adj.items() if len(set(nghb)) == 1]
        start_n = start_nodes[0] if start_nodes else list(valid_map.keys())[0]
        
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
                lp = el.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble()
            else:
                lp = get_fitting_length(el)
            total_path_l += lp
            path_lens.append(lp)
            nxts = [n for n in adj[curr] if n not in vis]
            curr = nxts[0] if nxts else None
            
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
        if not hasattr(target_elem.Location, "Curve"):
            # Fallback for fitting
            found_curve = False
            for offset in [1, -1, 2, -2]:
                pidx = path.index(tgt_id) + offset
                if 0 <= pidx < len(path):
                    candidate = valid_map[path[pidx]]
                    if hasattr(candidate.Location, "Curve"):
                        target_elem = candidate
                        try:
                            d_into = target_elem.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble() / 2.0
                        except:
                            d_into = target_elem.Location.Curve.Length / 2.0
                        found_curve = True
                        break
            if not found_curve:
                messages.append("⚠️ Guruh {}: O'rta nuqta mos kelmadi, keskich turadigan truba qismi atrofidan topilmadi. O'tkazib yuborildi.".format(group_num))
                continue
                
        closest_pipe = target_elem
        crv = closest_pipe.Location.Curve
        try:
            plen = closest_pipe.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble()
        except:
            plen = crv.Length
        param_val = min(1.0, max(0.0, d_into / plen if plen > 0 else 0.5))
        
        try:
            curr_idx = path.index(closest_pipe.Id.IntegerValue)
            if curr_idx > 0:
                prev_elem = valid_map[path[curr_idx - 1]]
                prev_pts = [c.Origin for c in get_connectors(prev_elem)]
                if prev_pts:
                    d0_min = min([crv.GetEndPoint(0).DistanceTo(pt) for pt in prev_pts])
                    d1_min = min([crv.GetEndPoint(1).DistanceTo(pt) for pt in prev_pts])
                    if d1_min < d0_min:
                        param_val = 1.0 - param_val
        except:
            pass
            
        midpt = crv.Evaluate(param_val, True)
        note_str = "L: {:.2f}m | S: {:.2f}m2 (Shag={}) | ⚡: {}Vt/m2".format(length_m, area_m2, spacing_str, matched_power)
        
        tech_char = "{:.0f} Vt (+{:.0f}) = {:.0f} Vt ⚡".format(base_power, window.val_zapas, total_p)
        
        # Parametrlarni eski elementlarga yozish
        for e in network['elems']:
            write_param(e, "ADSK_Группирование", adsk_group)
            write_param(e, "CL_Длина ТП", str(int(length_m_total)))
            write_param(e, "CL_Шаг", str(actual_shag))
            write_param(e, "CL_Номер контура ТП", group_num)
            write_param(e, "RB_номер_коллектора", window.config_Collector)
            write_param(e, "Комментарии", window.config_Floor)
            write_param(e, "ADSK_Примечание", note_str)
            write_param(e, "ADSK_Техническая характеристика", tech_char)

        # Trubani kesish va 20mm olib tashlash
        try:
            new_pipe_id = DB.Plumbing.PlumbingUtils.BreakCurve(doc, closest_pipe.Id, midpt)
            new_pipe = doc.GetElement(new_pipe_id)
            
            # Yangi pipe'ga ham markalarni yopishtiramiz
            write_param(new_pipe, "ADSK_Группирование", adsk_group)
            write_param(new_pipe, "CL_Длина ТП", str(int(length_m_total)))
            write_param(new_pipe, "CL_Шаг", str(actual_shag))
            write_param(new_pipe, "CL_Номер контура ТП", group_num)
            write_param(new_pipe, "RB_номер_коллектора", window.config_Collector)
            write_param(new_pipe, "Комментарии", window.config_Floor)
            write_param(new_pipe, "ADSK_Примечание", note_str)
            write_param(new_pipe, "ADSK_Техническая характеристика", tech_char)
            
            gap_ft = 20.0 / 304.8
            half_gap = gap_ft / 2.0
            
            def shorten_pipe(pipe_elem, ptarget):
                try:
                    c = pipe_elem.Location.Curve
                    if isinstance(c, DB.Line):
                        p0 = c.GetEndPoint(0)
                        p1 = c.GetEndPoint(1)
                        if p0.DistanceTo(ptarget) < p1.DistanceTo(ptarget):
                            pipe_elem.Location.Curve = DB.Line.CreateBound(p0 + (p1-p0).Normalize()*half_gap, p1)
                        else:
                            pipe_elem.Location.Curve = DB.Line.CreateBound(p0, p1 - (p1-p0).Normalize()*half_gap)
                except: pass
                
            shorten_pipe(closest_pipe, midpt)
            if new_pipe: shorten_pipe(new_pipe, midpt)

            doc.Regenerate()
            
            # Haqiqiy qattiq uzish algoritmi (ko'rinmas Union'larni ham yo'q qiladi)
            def sever_connectors_near(pipe_e, target_pt):
                try:
                    for c in get_connectors(pipe_e):
                        if c.Origin.DistanceTo(target_pt) < (100.0 / 304.8): # 100mm
                            for r in c.AllRefs:
                                if r.Owner.Id.IntegerValue != pipe_e.Id.IntegerValue and r.ConnectorType != getattr(DB.ConnectorType, "Logical", 0):
                                    try: c.DisconnectFrom(r)
                                    except: pass
                except: pass
                
            sever_connectors_near(closest_pipe, midpt)
            sever_connectors_near(new_pipe, midpt)
            
            doc.Regenerate()
        except:
            new_pipe = None

        # Uskuna o'rnatish
        eq = doc.Create.NewFamilyInstance(midpt, window.selected_symbol, DB.Structure.StructuralType.NonStructural)
        
        doc.Regenerate() # offset yozish uchun update qilish kerak bo'ladi ba'zida
        
        # O'rnatilgan razdelitel uskuna yana o'ziga atrofdagi konnektorlarni yopishtirib tutashtirib qo'ymasligi uchun uni ham shafqatsiz uzamiz:
        def sever_equipment_connectors(eq_elem):
            try:
                for c in get_connectors(eq_elem):
                    for r in c.AllRefs:
                        if r.Owner.Id.IntegerValue != eq_elem.Id.IntegerValue and r.ConnectorType != getattr(DB.ConnectorType, "Logical", 0):
                            try: c.DisconnectFrom(r)
                            except: pass
            except: pass
            
        try:
            p_dir = getattr(crv, "Direction", (crv.GetEndPoint(1) - crv.GetEndPoint(0)).Normalize())
            axis = Line.CreateBound(midpt, midpt + XYZ.BasisZ)
            angle = XYZ.BasisX.AngleTo(p_dir)
            cross = XYZ.BasisX.CrossProduct(p_dir)
            if cross.Z < 0: angle = -angle
            DB.ElementTransformUtils.RotateElement(doc, eq.Id, axis, angle)
        except: pass
        
        sever_equipment_connectors(eq)
        doc.Regenerate()
        
        try:
            w_p = eq.LookupParameter("ADSK_Тепловая мощность")
            if w_p: w_p.Set(DB.UnitUtils.ConvertToInternalUnits(total_p, DB.UnitTypeId.Watts if hasattr(DB, "UnitTypeId") else DisplayUnitType.DUT_WATTS))
            lp = eq.LookupParameter("Длина") or eq.LookupParameter("ADSK_Размер_Длина")
            if lp: lp.Set(20.0 / 304.8)
            pdiam = closest_pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM).AsDouble()
            dp = eq.LookupParameter("DN")
            if dp: dp.Set(pdiam)
            write_param(eq, "ADSK_Группирование", adsk_group)
            write_param(eq, "RB_номер_коллектора", window.config_Collector)
            
            write_param(eq, "ADSK_Техническая характеристика", tech_char)
            
        except:
            pass
            
        write_param(eq, "ADSK_Примечание", note_str)
        
        # Tizimlarni taqsimlash vazifalarini eng oxiriga saqlab qolamiz (kollektor bilashishi buzmasligi uchun)
        system_tasks.append({
            'group_num': group_num,
            'tails': tails,
            'path': path,
            'curr_idx': curr_idx,
            'valid_map': valid_map,
            'new_pipe': new_pipe
        })
        
        count_success += 1

if system_tasks:
    with forms.ProgressBar(title="Sistemalar almashtirilmoqda...", step=1, cancellable=True) as pb2:
        for i_task, task in enumerate(system_tasks):
            if pb2.cancelled: break
            pb2.update_progress(i_task, len(system_tasks))
            tails = task['tails']
            group_num = task['group_num']
            path = task['path']
            curr_idx = task['curr_idx']
            valid_map = task['valid_map']
            new_pipe = task['new_pipe']
            
            if len(tails) >= 2:
                tails.sort(key=lambda t: t['z'], reverse=True) # Tepa birinchi
                top_tail = tails[0]
                bot_tail = tails[-1]
                diff_mm = abs(top_tail['z'] - bot_tail['z']) * 304.8
                if diff_mm < 10:
                    messages.append("⚠️ Guruh {}: Uchlari tekis joylashgan (Balandlik farqi ~ 0). Sistemalar tarqatilmadi.".format(group_num))
                else:
                    s_top = window.sys_sup_id if window.is_top_supply else window.sys_ret_id
                    s_bot = window.sys_ret_id if window.is_top_supply else window.sys_sup_id
                    
                    te_top_id = top_tail['elem'].Id.IntegerValue
                    te_bot_id = bot_tail['elem'].Id.IntegerValue
                    
                    top_is_first = False
                    if te_top_id in path:
                        if path.index(te_top_id) < len(path) / 2.0:
                            top_is_first = True
                            
                    for eid in path:
                        idx = path.index(eid)
                        e = valid_map.get(eid)
                        if e and isinstance(e, DB.Plumbing.Pipe):
                            target_sys = (s_top if idx <= curr_idx else s_bot) if top_is_first else (s_bot if idx <= curr_idx else s_top)
                            try: e.SetSystemType(target_sys)
                            except: set_system_type(doc, target_sys, e)
                    
                    if new_pipe:
                        try:
                            te_top = doc.GetElement(top_tail['elem'].Id)
                            te_bot = doc.GetElement(bot_tail['elem'].Id)
                            if te_top and te_bot:
                                d_top = new_pipe.Location.Curve.GetEndPoint(0).DistanceTo(te_top.Location.Curve.GetEndPoint(0))
                                d_bot = new_pipe.Location.Curve.GetEndPoint(0).DistanceTo(te_bot.Location.Curve.GetEndPoint(0))
                                target_sys = s_top if d_top < d_bot else s_bot
                                try: new_pipe.SetSystemType(target_sys)
                                except: set_system_type(doc, target_sys, new_pipe)
                        except: pass

t.Commit()

msg = "✅ BARCHASI TAYYOR!\n\nMuvaffaqiyatli excludes: {} ta kontur.\n".format(count_success)
if messages:
    msg += "\n⚠️ OGOHLANTIRISHLAR:\n" + "\n".join(messages)

forms.alert(msg, title="Smart Circuits Natijasi")
