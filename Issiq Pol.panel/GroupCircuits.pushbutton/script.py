# -*- coding: utf-8 -*-
import sys
import clr
clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
from Autodesk.Revit.DB import *
from pyrevit import revit, DB, forms, script

doc = revit.doc
config = script.get_config()

def get_connectors(elem):
    try:
        if hasattr(elem, "ConnectorManager"):
            return elem.ConnectorManager.Connectors
        elif hasattr(elem, "MEPModel") and hasattr(elem.MEPModel, "ConnectorManager"):
            return elem.MEPModel.ConnectorManager.Connectors
    except Exception:
        pass
    return []

def get_network(start_elem):
    """
    Bitta trubadan boshlab unga ulangan barcha truba va fitinglarni qidiradi.
    Tizimning ochiq qolgan uchlari yoki uskunaga ulangan uchlarini topib o'sha "dumbosh" orqali X o'qqa o'rta hisoblaydi.
    """
    network_ids = set()
    network_elems = []
    to_visit = [start_elem]
    tails_x = []
    
    while to_visit:
        elem = to_visit.pop(0)
        elem_id = elem.Id.IntegerValue
        
        if elem_id in network_ids:
            continue
            
        network_ids.add(elem_id)
        network_elems.append(elem)
        
        for conn in get_connectors(elem):
            if not conn.IsConnected:
                # Ochiq uchi topildi. Bu kollektorga boradigan "dumbosh"
                tails_x.append(conn.Origin.X)
                continue
                
            for ref_conn in conn.AllRefs:
                if ref_conn.Owner.Id.IntegerValue == elem_id:
                    continue
                neighbor = ref_conn.Owner
                cat = neighbor.Category
                if not cat:
                    continue
                
                cat_id = cat.Id.IntegerValue
                valid_pipe_cats = [
                    int(BuiltInCategory.OST_PipeCurves), 
                    int(BuiltInCategory.OST_PipeFitting),
                    int(BuiltInCategory.OST_FlexPipeCurves)
                ]
                
                # Agar uskunaga yoki armaturaga ulangan bo'lsa
                if cat_id not in valid_pipe_cats:
                    tails_x.append(conn.Origin.X)
                    continue
                
                # Agar troynik kelsa
                if cat_id == int(BuiltInCategory.OST_PipeFitting):
                    n_conns = list(get_connectors(neighbor))
                    if len(n_conns) > 2:
                        tails_x.append(conn.Origin.X)
                        continue
                        
                # Zanjirni davom ettiramiz
                if neighbor.Id.IntegerValue not in network_ids:
                    to_visit.append(neighbor)
                        
    avg_x = 0
    if len(tails_x) > 0:
        avg_x = sum(tails_x) / float(len(tails_x))
    else:
        # Failsafe
        sum_x = 0
        valid_cnt = 0
        for e in network_elems:
            bb = e.get_BoundingBox(None)
            if bb:
                sum_x += (bb.Min.X + bb.Max.X) / 2.0
                valid_cnt += 1
        if valid_cnt > 0:
            avg_x = sum_x / valid_cnt
            
    return network_elems, network_ids, avg_x

def calc_network_length(elements):
    total_ft = 0.0
    for elem in elements:
        cat_id = elem.Category.Id.IntegerValue
        if cat_id == int(BuiltInCategory.OST_PipeCurves):
            param = elem.get_Parameter(BuiltInParameter.CURVE_ELEM_LENGTH)
            if param:
                total_ft += param.AsDouble()
        elif cat_id == int(BuiltInCategory.OST_PipeFitting):
            param_len = elem.LookupParameter("Длина")
            if param_len:
                total_ft += param_len.AsDouble()
            else:
                conns = list(get_connectors(elem))
                if len(conns) >= 2:
                    max_d = 0
                    for i in range(len(conns)):
                        for j in range(i+1, len(conns)):
                            d = conns[i].Origin.DistanceTo(conns[j].Origin)
                            if d > max_d: max_d = d
                    total_ft += max_d
    return total_ft

# UI Class
import clr
clr.AddReference('PresentationFramework')
from System.Windows import Window

class GroupCircuitsWindow(forms.WPFWindow):
    def __init__(self, xaml_file_name):
        forms.WPFWindow.__init__(self, xaml_file_name)
        
        # Restore configuration
        self.tbFloor.Text = config.get_option('Floor', '1 этаж')
        self.tbCollector.Text = config.get_option('Collector', '01')
        self.tbPrefix.Text = config.get_option('Prefix', 'kontur')
        
        if hasattr(self, 'tbMinLength'):
            self.tbMinLength.Text = config.get_option('MinLength', '1.0')
        
        spacing = config.get_option('Spacing', '200')
        for item in self.cbSpacing.Items:
            if item.Content == spacing:
                self.cbSpacing.SelectedItem = item
                break
                
        is_left_to_right = config.get_option('LeftToRight', True)
        self.rbLeftToRight.IsChecked = is_left_to_right
        self.rbRightToLeft.IsChecked = not is_left_to_right
        
    def OnApplyClick(self, sender, e):
        # Save config
        config.Floor = self.tbFloor.Text
        config.Collector = self.tbCollector.Text
        config.Prefix = self.tbPrefix.Text
        config.Spacing = self.cbSpacing.Text
        config.LeftToRight = self.rbLeftToRight.IsChecked
        if hasattr(self, 'tbMinLength'):
            config.MinLength = self.tbMinLength.Text
        script.save_config()
        self.Close()
        
        self.execute_grouping()
        
    def OnExitClick(self, sender, e):
        self.Close()
        
    def write_param(self, elem, param_name, value):
        param = elem.LookupParameter(param_name)
        if param and not param.IsReadOnly:
            param.Set(str(value))
        
    def execute_grouping(self):
        selection_ids = revit.uidoc.Selection.GetElementIds()
        if not selection_ids:
            forms.alert("Iltimos, avval guruhlanadigan konturlarning trubalaridan kamida bittadan tanlang!", title="Xatolik")
            return
            
        elements = [doc.GetElement(i) for i in selection_ids]
        valid_cats = [int(BuiltInCategory.OST_PipeCurves), int(BuiltInCategory.OST_PipeFitting), int(BuiltInCategory.OST_FlexPipeCurves)]
        valid_elems = [e for e in elements if e.Category and e.Category.Id.IntegerValue in valid_cats]
        
        if not valid_elems:
            forms.alert("Siz tanlagan elementlar orasida truba yoki fiting topilmadi.", title="Xatolik")
            return
            
        networks = []
        visited_global = set()
        
        for start_e in valid_elems:
            if start_e.Id.IntegerValue in visited_global:
                continue
                
            net_elems, net_ids, tail_x = get_network(start_e)
            visited_global.update(net_ids)
            networks.append({'elems': net_elems, 'x': tail_x})
            
        # Chapdan o'ngga yoki O'ngdan chapga saralash
        networks.sort(key=lambda n: n['x'], reverse=not self.rbLeftToRight.IsChecked)
        
        floor = self.tbFloor.Text
        collector = self.tbCollector.Text
        prefix = self.tbPrefix.Text
        spacing = self.cbSpacing.Text
        
        try:
            min_len_m = float(self.tbMinLength.Text.replace(',', '.'))
        except ValueError:
            min_len_m = 1.0

        t = Transaction(doc, "Issiq pol konturlarini guruhlash")
        t.Start()
        
        import math
        valid_group_count = 0
        for net in networks:
            length_ft = calc_network_length(net['elems'])
            length_m = (length_ft * 0.3048)
            
            # Kichik parchalarni o'tkazib yuborish
            if length_m < min_len_m:
                continue
                
            length_m_total = math.ceil(length_m + 1.0)
            valid_group_count += 1
            group_num = valid_group_count
            
            # Parametr qiymatlari
            adsk_group = "{}_{}_{}_{}".format(floor.split()[0] if floor else "", collector, prefix, group_num)
            str_length = str(int(length_m_total))
            
            for elem in net['elems']:
                self.write_param(elem, "ADSK_Группирование", adsk_group)
                self.write_param(elem, "CL_Длина ТП", str_length)
                self.write_param(elem, "CL_Шаг", spacing)
                self.write_param(elem, "CL_Номер контура ТП", group_num)
                self.write_param(elem, "RB_номер_коллектора", collector)
                self.write_param(elem, "Комментарии", floor)
                
        t.Commit()
        
        forms.alert("✅ Muvaffaqiyatli yakunlandi!\n\nFiltrdan o'tgan {} ta kontur topildi va guruhlandi.".format(valid_group_count), title="Hisobot")

# Run window
try:
    window = GroupCircuitsWindow('ui.xaml')
    window.ShowDialog()
except Exception as e:
    forms.alert(str(e), title="Xatolik yuz berdi")
