# -*- coding: utf-8 -*-
"""Calculates the power for floor heating pipes based on length and adds a manifold with params."""
__title__   = "Issiq Pol\nAvto-Razdelitel"
__version__ = "1.0.0"

import clr
import math
import sys

clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')

from Autodesk.Revit.DB import *
from pyrevit import revit, DB, UI, forms, script

doc = revit.doc
uidoc = revit.uidoc

def mm_to_ft(mm):
    return mm * 0.00328084

def get_pipe_bottom_elevation(pipe):
    param = pipe.get_Parameter(BuiltInParameter.RBS_PIPE_BOTTOM_ELEVATION)
    if param:
        return param.AsDouble()
    p_name = pipe.LookupParameter("Нижняя отметка")
    if p_name:
        return p_name.AsDouble()
    try:
        crv = pipe.Location.Curve
        z_center = crv.Evaluate(0.5, True).Z
        diam = pipe.get_Parameter(BuiltInParameter.RBS_PIPE_OUTER_DIAM_PARAM).AsDouble()
        return z_center - (diam / 2)
    except:
        return 0

def get_fitting_bottom_elevation(fitting):
    p_name = fitting.LookupParameter("Нижняя отметка")
    if p_name:
        return p_name.AsDouble()
    # Or center elevation if bottom is absent
    try:
        return fitting.Location.Point.Z
    except:
        return 0

def get_fitting_length(fitting):
    # Arc Length = Radius * Angle
    angle_param = fitting.LookupParameter("Angle")
    if not angle_param:
        angle_param = fitting.LookupParameter("Угол")
        
    radius_param = fitting.LookupParameter("Радиус изгиба")
    
    if angle_param and radius_param:
        # Angle in Revit API (AsDouble) is usually evaluated in Radians
        angle_rad = angle_param.AsDouble()
        # Radius AsDouble) evaluates to feet
        r_ft = radius_param.AsDouble()
        length_ft = r_ft * angle_rad
        return length_ft

    # Fallback connector distance approach
    try:
        connectors = []
        con_manager = fitting.MEPModel.ConnectorManager
        if con_manager:
            for c in con_manager.Connectors:
                if c.ConnectorType != ConnectorType.Logical:
                    connectors.append(c)
        if len(connectors) >= 2:
            return connectors[0].Origin.DistanceTo(connectors[1].Origin)
    except:
        pass
    
    return 0

class CalculationWindow(forms.WPFWindow):
    def __init__(self, xaml_file_name):
        forms.WPFWindow.__init__(self, xaml_file_name)
        self.selected_symbol_index = -1
        self.populate_equipment()
        
        self.config = script.get_config()
        if getattr(self.config, "spacing_area", None):
            self.txtSpacing.Text = str(self.config.spacing_area)
        if getattr(self.config, "power", None):
            self.txtPower.Text = str(self.config.power)
        if getattr(self.config, "zapas", None):
            try:
                self.txtZapas.Text = str(self.config.zapas)
            except:
                pass
        if getattr(self.config, "min_elev", None):
            self.txtMinElev.Text = str(self.config.min_elev)
        if getattr(self.config, "equip_index", None) is not None:
            if 0 <= int(self.config.equip_index) < len(self.valid_symbols):
                self.cmbEquipmentType.SelectedIndex = int(self.config.equip_index)

    def populate_equipment(self):
        equip_symbols = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_MechanicalEquipment).OfClass(FamilySymbol).ToElements()
        self.valid_symbols = []
        for symbol in equip_symbols:
            fam_name = ""
            type_name = ""
            
            fn_param = symbol.get_Parameter(BuiltInParameter.SYMBOL_FAMILY_NAME_PARAM)
            if fn_param:
                fam_name = fn_param.AsString()
            
            tn_param = symbol.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            if tn_param:
                type_name = tn_param.AsString()
                
            fam_name = fam_name or ""
            type_name = type_name or ""
            
            if "Разделитель" in fam_name or "Разделитель" in type_name or "Razdelitel" in fam_name:
                self.valid_symbols.append(symbol)
                
        if not self.valid_symbols:
            self.valid_symbols = list(equip_symbols)
        
        items = []
        for s in self.valid_symbols:
            fn_param = s.get_Parameter(BuiltInParameter.SYMBOL_FAMILY_NAME_PARAM)
            tn_param = s.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            fn = fn_param.AsString() if fn_param else ""
            tn = tn_param.AsString() if tn_param else ""
            items.append(fn + " - " + tn)
            
        self.cmbEquipmentType.ItemsSource = items
        if self.valid_symbols:
            self.cmbEquipmentType.SelectedIndex = 0

    def btnCalculate_Click(self, sender, e):
        try:
            self.spacing_mm = float(self.txtSpacing.Text)
            self.power_per_m2 = float(self.txtPower.Text)
            self.zapas_watts = float(self.txtZapas.Text)
            self.min_elevation_mm = float(self.txtMinElev.Text)
        except ValueError:
            forms.alert("Iltimos, son qiymatlarini to'g'ri kiriting.", title="Xato")
            return

        if self.cmbEquipmentType.SelectedIndex < 0:
            forms.alert("Oborudovaniye turini tanlang!", title="Xato")
            return

        self.selected_symbol_index = self.cmbEquipmentType.SelectedIndex
        
        self.config.spacing_area = self.txtSpacing.Text
        self.config.power = self.txtPower.Text
        self.config.zapas = self.txtZapas.Text
        self.config.min_elev = self.txtMinElev.Text
        self.config.equip_index = self.selected_symbol_index
        script.save_config()
        
        self.Close()

# --- MAIN EXECUTION ---
ui_file = script.get_bundle_file('ui.xaml')
window = CalculationWindow(ui_file)
window.ShowDialog()

if window.selected_symbol_index != -1:
    # Proceed to calculate
    selection = uidoc.Selection.GetElementIds()
    if not selection:
        try:
            selection = [r.ElementId for r in uidoc.Selection.PickObjects(UI.Selection.ObjectType.Element, "Truba va fitinglarni tanlang")]
        except Exception:
            sys.exit()
    
    if not selection:
        sys.exit()
        
    elements = [doc.GetElement(id) for id in selection]
    pipes = [e for e in elements if isinstance(e, DB.Plumbing.Pipe)]
    fittings = [e for e in elements if isinstance(e, FamilyInstance) and e.Category.Id.IntegerValue == int(BuiltInCategory.OST_PipeFitting)]
    
    threshold_ft = mm_to_ft(window.min_elevation_mm)
    
    total_length_ft = 0.0
    valid_elements_count = 0
    bounding_boxes = []
    
    with forms.ProgressBar(title="Hisoblanmoqda...") as pb:
        # Process pipes
        for idx, pipe in enumerate(pipes):
            bot_elev = get_pipe_bottom_elevation(pipe)
            if bot_elev >= threshold_ft:
                length_param = pipe.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH)
                if length_param:
                    total_length_ft += length_param.AsDouble()
                    valid_elements_count += 1
                    bounding_boxes.append(pipe.get_BoundingBox(None))
            pb.update_progress(idx, len(pipes) + len(fittings))
            
        # Process fittings
        for idx, fitting in enumerate(fittings):
            bot_elev = get_fitting_bottom_elevation(fitting)
            if bot_elev >= threshold_ft:
                f_len = get_fitting_length(fitting)
                total_length_ft += f_len
                valid_elements_count += 1
                bounding_boxes.append(fitting.get_BoundingBox(None))
            pb.update_progress(len(pipes) + idx, len(pipes) + len(fittings))
            
    if valid_elements_count == 0:
        forms.alert(str(window.min_elevation_mm) + " mm dan baland bo'lgan trubalar va fitinglar topilmadi!", title="Natija yo'q")
        sys.exit()
        
    # Variables
    total_length_meters = total_length_ft * 0.3048
    area_factor = window.spacing_mm # Renamed parameter logically
    area_m2 = total_length_meters * area_factor
    base_power = area_m2 * window.power_per_m2
    total_power_watts = base_power + window.zapas_watts
    
    # Topological traversal to find the exact midpoint of the path
    valid_ids_set = set([e.Id.IntegerValue for e in pipes + fittings])
    valid_elements = {e.Id.IntegerValue: e for e in pipes + fittings}

    def get_element_connectors(elem):
        try:
            return [c for c in elem.ConnectorManager.Connectors if c.ConnectorType != DB.ConnectorType.Logical]
        except:
            if hasattr(elem, "MEPModel") and elem.MEPModel:
                return [c for c in elem.MEPModel.ConnectorManager.Connectors if c.ConnectorType != DB.ConnectorType.Logical]
        return []

    adj = {eid: [] for eid in valid_ids_set}
    
    for eid in valid_ids_set:
        elem = valid_elements[eid]
        conns = get_element_connectors(elem)
        for c in conns:
            if c.IsConnected:
                for ref in c.AllRefs:
                    ref_id = ref.Owner.Id.IntegerValue
                    if ref_id in valid_ids_set and ref_id != eid:
                        adj[eid].append(ref_id)

    # Find start nodes (elements with exactly 1 connection to the rest of the loop)
    start_nodes = [eid for eid, neighbors in adj.items() if len(set(neighbors)) == 1]
    start_node = start_nodes[0] if start_nodes else list(valid_ids_set)[0]
    
    # Traverse to build path
    path = []
    visited = set()
    curr = start_node
    while curr is not None:
        path.append(curr)
        visited.add(curr)
        neighbors = [n for n in adj[curr] if n not in visited]
        if neighbors:
            curr = neighbors[0] # Pick next unvisited segment
        else:
            curr = None

    # Cumulative path length calculation
    path_elem_lengths = []
    total_path_len = 0.0
    for eid in path:
        elem = valid_elements[eid]
        if isinstance(elem, DB.Plumbing.Pipe):
            l = elem.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble()
        else:
            l = get_fitting_length(elem)
        path_elem_lengths.append(l)
        total_path_len += l

    # Find 50% midpoint
    target_len = total_path_len / 2.0
    accum = 0.0
    target_elem_id = None
    dist_into_elem = 0.0
    
    for i, eid in enumerate(path):
        l = path_elem_lengths[i]
        if accum + l >= target_len - 0.0001:
            target_elem_id = eid
            dist_into_elem = target_len - accum
            break
        accum += l

    if not target_elem_id:
        target_elem_id = path[-1]
        dist_into_elem = path_elem_lengths[-1] / 2.0

    target_elem = valid_elements[target_elem_id]
    closest_pipe = target_elem
    
    if isinstance(target_elem, DB.Plumbing.Pipe):
        _plen = target_elem.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH).AsDouble()
        param = dist_into_elem / _plen if _plen > 0 else 0.5
        param = min(1.0, max(0.0, param))
        
        # Check alignment direction
        curr_idx = path.index(target_elem_id)
        if len(path) > 1 and curr_idx > 0:
            crv = target_elem.Location.Curve
            prev_elem = valid_elements[path[curr_idx - 1]]
            prev_pts = [c.Origin for c in get_element_connectors(prev_elem)]
            if prev_pts:
                d0_min = min([crv.GetEndPoint(0).DistanceTo(pt) for pt in prev_pts])
                d1_min = min([crv.GetEndPoint(1).DistanceTo(pt) for pt in prev_pts])
                if d1_min < d0_min:
                    param = 1.0 - param
                
        crv = target_elem.Location.Curve
        midpt = crv.Evaluate(param, True)
    else:
        # Landed on fitting? Find nearest pipe in sequence instead
        crv = None
        for offset in [1, -1, 2, -2]:
            idx = path.index(target_elem_id) + offset
            if 0 <= idx < len(path):
                if isinstance(valid_elements[path[idx]], DB.Plumbing.Pipe):
                    closest_pipe = valid_elements[path[idx]]
                    crv = closest_pipe.Location.Curve
                    break
        if not crv:
            forms.alert("Faqat fitinglar topildi, truba uzilmadi!", title="Xato")
            sys.exit()
        midpt = crv.Evaluate(0.5, True)

    equipment_symbol = window.valid_symbols[window.selected_symbol_index]
    
    t = Transaction(doc, "Issiq Pol - Razdelitel Joylash va Ulash")
    t.Start()
    
    if not equipment_symbol.IsActive:
        equipment_symbol.Activate()
        doc.Regenerate()

    # 1. Break the curve
    try:
        new_pipe_id = DB.Plumbing.PlumbingUtils.BreakCurve(doc, closest_pipe.Id, midpt)
        new_pipe = doc.GetElement(new_pipe_id)
        
        # Kesilgan joydan jami 20mm (ikki tomondan 10 mm dan) kesib tashlash (bo'shliq yaratish)
        gap_ft = 20.0 / 304.8
        half_gap = gap_ft / 2.0
        
        def shorten_pipe_end(pipe, target_pt, dist):
            try:
                lc = pipe.Location
                crv = lc.Curve
                if isinstance(crv, DB.Line):
                    p0 = crv.GetEndPoint(0)
                    p1 = crv.GetEndPoint(1)
                    d0 = p0.DistanceTo(target_pt)
                    d1 = p1.DistanceTo(target_pt)
                    dir = (p1 - p0).Normalize()
                    if d0 < d1:
                        new_p0 = p0 + dir * dist
                        lc.Curve = DB.Line.CreateBound(new_p0, p1)
                    else:
                        new_p1 = p1 - dir * dist
                        lc.Curve = DB.Line.CreateBound(p0, new_p1)
            except:
                pass
                
        if new_pipe:
            shorten_pipe_end(closest_pipe, midpt, half_gap)
            shorten_pipe_end(new_pipe, midpt, half_gap)
    except:
        new_pipe = None

    # Try finding the base level of the first valid pipe
    ref_level_id = ElementId.InvalidElementId
    try:
        ref_level_id = closest_pipe.get_Parameter(BuiltInParameter.RBS_START_LEVEL_PARAM).AsElementId()
    except:
        pass
    ref_level = doc.GetElement(ref_level_id) if ref_level_id != ElementId.InvalidElementId else None

    # 2. Place Equipment — LEVEL ni hisobga olib joylashtiramiz
    if ref_level:
        new_equipment = doc.Create.NewFamilyInstance(midpt, equipment_symbol, ref_level, DB.Structure.StructuralType.NonStructural)
    else:
        new_equipment = doc.Create.NewFamilyInstance(midpt, equipment_symbol, DB.Structure.StructuralType.NonStructural)
    
    # Uskuna Level va Offset ni to'g'rilash — aynan truba balandligida turishi kerak
    if ref_level and new_equipment:
        param_level = new_equipment.get_Parameter(BuiltInParameter.FAMILY_LEVEL_PARAM)
        if param_level and not param_level.IsReadOnly:
            param_level.Set(ref_level.Id)
        
        offset_param = new_equipment.get_Parameter(BuiltInParameter.INSTANCE_ELEVATION_PARAM)
        if offset_param and not offset_param.IsReadOnly:
            # Set absolute offset from level
            abs_z = midpt.Z
            level_z = ref_level.Elevation
            offset_param.Set(abs_z - level_z)

    # 3. Rotate to match pipe
    try:
        pipe_dir = getattr(crv, "Direction", None)
        if pipe_dir is None:
            pipe_dir = (crv.GetEndPoint(1) - crv.GetEndPoint(0)).Normalize()
        
        axis = Line.CreateBound(midpt, midpt + XYZ.BasisZ)
        angle = XYZ.BasisX.AngleTo(pipe_dir)
        cross = XYZ.BasisX.CrossProduct(pipe_dir)
        if cross.Z < 0:
            angle = -angle
        DB.ElementTransformUtils.RotateElement(doc, new_equipment.Id, axis, angle)
    except:
        pass

    # Write Parameters first before connecting
    power_param = new_equipment.LookupParameter("ADSK_Тепловая мощность")
    if power_param:
        try:
            watt_unit = DB.UnitTypeId.Watts
            internal_power = DB.UnitUtils.ConvertToInternalUnits(total_power_watts, watt_unit)
            power_param.Set(internal_power)
        except AttributeError:
            try:
                internal_power = DB.UnitUtils.ConvertToInternalUnits(total_power_watts, DisplayUnitType.DUT_WATTS)
                power_param.Set(internal_power)
            except:
                power_param.Set(total_power_watts)
    
    # Write Length to 20 mm
    length_param = new_equipment.LookupParameter("Длина")
    if not length_param:
        length_param = new_equipment.LookupParameter("ADSK_Размер_Длина")
    if length_param:
        length_param.Set(20.0 / 304.8) # 20mm in feet
        
    # Write Diameter to DN
    try:
        pipe_diam = closest_pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM).AsDouble()
        dn_param = new_equipment.LookupParameter("DN")
        if dn_param:
            dn_param.Set(pipe_diam)
    except:
        pass

    doc.Regenerate()

        
    t.Commit()
    
    equip_param = equipment_symbol.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
    equip_name = equip_param.AsString() if equip_param else ""
    
    msg = (
        "Xisoblash muvaffaqiyatli yakunlandi!\n\n"
        "✓ Tanlangan elementlar ({num} ta)\n"
        "•  Umumiy truba uzunligi: {len:.2f} m\n"
        "•  Xisoblangan maydon (qadam={spc}): {area:.2f} m²\n"
        "•  Qo'shimcha zapas: {zapas} Vt\n"
        "•  Jami ishlab chiqarish quvvati: {power:.0f} Vt\n\n"
        "🔧 {equip} uskunasi markaziy trubani kesib (o'rtasiga) tushdi!\n\n"
        "TAVSIYA: Uni eng oxirida ModPlus plaginining 'Ulash' tugmasi bilan uzilgan erkin uchlariga yakuniy qilib ulab qo'ying."
    ).format(
        num=valid_elements_count,
        len=total_length_meters,
        spc=window.spacing_mm,
        area=area_m2,
        zapas=window.zapas_watts,
        power=total_power_watts,
        equip=equip_name
    )
    
    forms.alert(msg, title="Muvaffaqiyat!")
