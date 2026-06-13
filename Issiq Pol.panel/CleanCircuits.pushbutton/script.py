# -*- coding: utf-8 -*-
"""CleanCircuits — SmartCircuits / CalcPower ishlarini qaytarish va tozalash."""
__title__   = "Clean Circuits\n(Tozalash)"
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

# ═══════════════════════════════════════════════════
# FAILURE HANDLING (XATOLARNI BOSHTIRISH)
# ═══════════════════════════════════════════════════

class SimpleFailureHandler(IFailuresPreprocessor):
    """Revit'ning 'Tarmoq uzildi' kabi ogohlantirishlarini bekitish uchun."""
    def PreprocessFailures(self, failuresAccessor):
        fail_list = failuresAccessor.GetFailureMessages()
        for fail in fail_list:
            # Ogohlantirishlarni o'chirib yuboramiz (suppress)
            failuresAccessor.DeleteWarning(fail)
        return FailureProcessingResult.Continue

# ═══════════════════════════════════════════════════
# YORDAMCHI FUNKSIYALAR
# ═══════════════════════════════════════════════════

def get_connectors(elem, include_logical=False):
    try:
        if hasattr(elem, "ConnectorManager") and elem.ConnectorManager:
            return [c for c in elem.ConnectorManager.Connectors if include_logical or c.ConnectorType != ConnectorType.Logical]
        elif hasattr(elem, "MEPModel") and elem.MEPModel and elem.MEPModel.ConnectorManager:
            return [c for c in elem.MEPModel.ConnectorManager.Connectors if include_logical or c.ConnectorType != ConnectorType.Logical]
    except:
        pass
    return []

def get_connector_at_point(elem, pt, tolerance=0.01):
    """Berilgan nuqtaga eng yaqin konnektorni qaytaradi."""
    for c in get_connectors(elem):
        if c.Origin.DistanceTo(pt) < tolerance:
            return c
    return None

def clear_string_param(elem, param_name):
    """String parametrni bo'sh qilish."""
    param = elem.LookupParameter(param_name)
    if param and not param.IsReadOnly:
        if param.StorageType == StorageType.String:
            param.Set("")
        elif param.StorageType == StorageType.Integer:
            param.Set(0)
        elif param.StorageType == StorageType.Double:
            param.Set(0.0)

def clear_number_param(elem, param_name):
    """Raqamli parametrni 0 qilish."""
    param = elem.LookupParameter(param_name)
    if param and not param.IsReadOnly:
        if param.StorageType == StorageType.Double:
            param.Set(0.0)
        elif param.StorageType == StorageType.Integer:
            param.Set(0)

def mark_modified(elem):
    """ADSK_Позиция_Комплект ga 101010 yozish."""
    param = elem.LookupParameter("ADSK_Позиция_Комплект")
    if param and not param.IsReadOnly:
        if param.StorageType == StorageType.Integer:
            param.Set(101010)
        elif param.StorageType == StorageType.Double:
            param.Set(101010.0)

def get_network_from_selection(start_elem, valid_global_ids):
    """
    Bitta elementdan boshlab unga ulangan barcha truba/fiting/uskunalarni topadi.
    Faqat valid_global_ids ichidagi elementlar hisobga olinadi.
    """
    network_ids = set()
    network_elems = []
    to_visit = [start_elem]
    
    valid_pipe_cats = [
        int(BuiltInCategory.OST_PipeCurves), 
        int(BuiltInCategory.OST_PipeFitting),
        int(BuiltInCategory.OST_FlexPipeCurves),
        int(BuiltInCategory.OST_MechanicalEquipment)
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
                continue
                
            for ref_conn in conn.AllRefs:
                if ref_conn.Owner.Id.IntegerValue == elem_id:
                    continue
                neighbor = ref_conn.Owner
                cat = neighbor.Category
                if not cat:
                    continue
                cat_id = cat.Id.IntegerValue
                
                if cat_id not in valid_pipe_cats:
                    continue
                    
                if neighbor.Id.IntegerValue not in network_ids:
                    to_visit.append(neighbor)
                        
    return network_elems, network_ids





# ═══════════════════════════════════════════════════
# UI SINFI
# ═══════════════════════════════════════════════════

class CleanCircuitsWindow(forms.WPFWindow):
    def __init__(self, xaml_file_name):
        forms.WPFWindow.__init__(self, xaml_file_name)
        self.is_run = False
        
        # Sistema turlarini yuklash
        systems = FilteredElementCollector(doc).OfClass(DB.Plumbing.PipingSystemType).ToElements()
        self.sys_dict = {}
        items = []
        for s in systems:
            param = s.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
            if not param:
                param = s.get_Parameter(BuiltInParameter.ALL_MODEL_TYPE_NAME)
            s_name = param.AsString() if param else getattr(s, "Name", "System-" + str(s.Id.IntegerValue))
            self.sys_dict[s_name] = s.Id
            items.append(s_name)
            
        self.cmbTargetSystem.ItemsSource = items
        if items:
            self.cmbTargetSystem.SelectedIndex = 0
        
        # chkChangeSystem checkbox o'zgarishini kuzatish
        self.chkChangeSystem.Checked += self.on_system_check_changed
        self.chkChangeSystem.Unchecked += self.on_system_check_changed
        
        # Konfiguratsiyani yuklash
        self._load_config()
    
    def _load_config(self):
        """Saqlangan sozlamalarni yuklash."""
        try:
            if getattr(config, 'CL_chkPipeGrup', None) is not None:
                self.chkPipeGrup.IsChecked = bool(config.CL_chkPipeGrup)
            if getattr(config, 'CL_chkPipeDlina', None) is not None:
                self.chkPipeDlina.IsChecked = bool(config.CL_chkPipeDlina)
            if getattr(config, 'CL_chkPipeShag', None) is not None:
                self.chkPipeShag.IsChecked = bool(config.CL_chkPipeShag)
            if getattr(config, 'CL_chkPipeNomer', None) is not None:
                self.chkPipeNomer.IsChecked = bool(config.CL_chkPipeNomer)
            if getattr(config, 'CL_chkPipeKollek', None) is not None:
                self.chkPipeKollek.IsChecked = bool(config.CL_chkPipeKollek)
            if getattr(config, 'CL_chkPipeComment', None) is not None:
                self.chkPipeComment.IsChecked = bool(config.CL_chkPipeComment)
            if getattr(config, 'CL_chkPipePrim', None) is not None:
                self.chkPipePrim.IsChecked = bool(config.CL_chkPipePrim)
            if getattr(config, 'CL_chkPipeTech', None) is not None:
                self.chkPipeTech.IsChecked = bool(config.CL_chkPipeTech)
            
            if getattr(config, 'CL_chkEqPower', None) is not None:
                self.chkEqPower.IsChecked = bool(config.CL_chkEqPower)
            if getattr(config, 'CL_chkEqGrup', None) is not None:
                self.chkEqGrup.IsChecked = bool(config.CL_chkEqGrup)
            if getattr(config, 'CL_chkEqKollek', None) is not None:
                self.chkEqKollek.IsChecked = bool(config.CL_chkEqKollek)
            if getattr(config, 'CL_chkEqTech', None) is not None:
                self.chkEqTech.IsChecked = bool(config.CL_chkEqTech)
            if getattr(config, 'CL_chkEqPrim', None) is not None:
                self.chkEqPrim.IsChecked = bool(config.CL_chkEqPrim)
            
            if getattr(config, 'CL_chkDeleteEquip', None) is not None:
                self.chkDeleteEquip.IsChecked = bool(config.CL_chkDeleteEquip)
            
            if getattr(config, 'CL_chkChangeSystem', None) is not None:
                self.chkChangeSystem.IsChecked = bool(config.CL_chkChangeSystem)
            if getattr(config, 'CL_sysIndex', None) is not None:
                idx = int(config.CL_sysIndex)
                if 0 <= idx < self.cmbTargetSystem.Items.Count:
                    self.cmbTargetSystem.SelectedIndex = idx
        except:
            pass
        
        # ComboBox yoqish/o'chirish
        self.cmbTargetSystem.IsEnabled = bool(self.chkChangeSystem.IsChecked)
    
    def _save_config(self):
        """Sozlamalarni saqlash."""
        config.CL_chkPipeGrup = bool(self.chkPipeGrup.IsChecked)
        config.CL_chkPipeDlina = bool(self.chkPipeDlina.IsChecked)
        config.CL_chkPipeShag = bool(self.chkPipeShag.IsChecked)
        config.CL_chkPipeNomer = bool(self.chkPipeNomer.IsChecked)
        config.CL_chkPipeKollek = bool(self.chkPipeKollek.IsChecked)
        config.CL_chkPipeComment = bool(self.chkPipeComment.IsChecked)
        config.CL_chkPipePrim = bool(self.chkPipePrim.IsChecked)
        config.CL_chkPipeTech = bool(self.chkPipeTech.IsChecked)
        
        config.CL_chkEqPower = bool(self.chkEqPower.IsChecked)
        config.CL_chkEqGrup = bool(self.chkEqGrup.IsChecked)
        config.CL_chkEqKollek = bool(self.chkEqKollek.IsChecked)
        config.CL_chkEqTech = bool(self.chkEqTech.IsChecked)
        config.CL_chkEqPrim = bool(self.chkEqPrim.IsChecked)
        
        config.CL_chkDeleteEquip = bool(self.chkDeleteEquip.IsChecked)
        config.CL_chkChangeSystem = bool(self.chkChangeSystem.IsChecked)
        config.CL_sysIndex = self.cmbTargetSystem.SelectedIndex
        script.save_config()
    
    # ── Event Handlers ──
    
    def on_system_check_changed(self, sender, e):
        self.cmbTargetSystem.IsEnabled = bool(self.chkChangeSystem.IsChecked)
    
    # Truba parametrlari Select All / Deselect All
    def btnPipeSelectAll_Click(self, sender, e):
        for cb in [self.chkPipeGrup, self.chkPipeDlina, self.chkPipeShag, self.chkPipeNomer,
                   self.chkPipeKollek, self.chkPipeComment, self.chkPipePrim, self.chkPipeTech]:
            cb.IsChecked = True
    
    def btnPipeDeselectAll_Click(self, sender, e):
        for cb in [self.chkPipeGrup, self.chkPipeDlina, self.chkPipeShag, self.chkPipeNomer,
                   self.chkPipeKollek, self.chkPipeComment, self.chkPipePrim, self.chkPipeTech]:
            cb.IsChecked = False
    
    # Razdelitel parametrlari Select All / Deselect All
    def btnEqSelectAll_Click(self, sender, e):
        for cb in [self.chkEqPower, self.chkEqGrup, self.chkEqKollek, self.chkEqTech, self.chkEqPrim]:
            cb.IsChecked = True
    
    def btnEqDeselectAll_Click(self, sender, e):
        for cb in [self.chkEqPower, self.chkEqGrup, self.chkEqKollek, self.chkEqTech, self.chkEqPrim]:
            cb.IsChecked = False
    
    # ASOSIY TOZALASH
    def btnClean_Click(self, sender, e):
        self._save_config()
        self.Close()
        self.is_run = True


# ═══════════════════════════════════════════════════
# ASOSIY ISHGA TUSHIRISH
# ═══════════════════════════════════════════════════

ui_file = script.get_bundle_file('ui.xaml')
window = CleanCircuitsWindow(ui_file)
window.ShowDialog()

if not window.is_run:
    sys.exit()

# ── Elementlarni olish ──
selection = uidoc.Selection.GetElementIds()
if not selection:
    try:
        selection = [r.ElementId for r in uidoc.Selection.PickObjects(
            UI.Selection.ObjectType.Element, "Tozalanadigan truba va fitinglarni tanlang...")]
    except:
        sys.exit()

if not selection:
    sys.exit()

valid_cats = [
    int(BuiltInCategory.OST_PipeCurves), 
    int(BuiltInCategory.OST_PipeFitting), 
    int(BuiltInCategory.OST_FlexPipeCurves), 
    int(BuiltInCategory.OST_MechanicalEquipment)
]

elements = [doc.GetElement(i) for i in selection]
valid_elems = [e for e in elements if getattr(e, "Category", None) and e.Category.Id.IntegerValue in valid_cats]

if not valid_elems:
    forms.alert("Truba, fiting yoki uskuna topilmadi!", title="Xatolik")
    sys.exit()

# Tarmoqlarni qurish (Tanlangan elementlar va ularga ulanganlar)
all_network_elems = list(valid_elems) # Har doim foydalanuvchi tanlaganlarni birinchi qo'shamiz
visited_global = set([e.Id.IntegerValue for e in valid_elems])

for start_e in valid_elems:
    net_elems, net_ids = get_network_from_selection(start_e, visited_global)
    visited_global.update(net_ids)
    all_network_elems.extend(net_elems)

# Kategoriyalarni ajratish
pipes_and_fittings = []
equipment_list = []

for e in all_network_elems:
    cat_id = e.Category.Id.IntegerValue
    if cat_id == int(BuiltInCategory.OST_MechanicalEquipment):
        equipment_list.append(e)
    else:
        pipes_and_fittings.append(e)

# Faqat trubalar (Pipe) — trim va sistema uchun
only_pipes = [e for e in all_network_elems if isinstance(e, DB.Plumbing.Pipe)]

# ═══════════════════════════════════════════════════
# TOZALASH JARAYONI
# ═══════════════════════════════════════════════════

tg = TransactionGroup(doc, "CleanCircuits")
tg.Start()

t = Transaction(doc, "CleanCircuits — Tozalash")
ops = t.GetFailureHandlingOptions()
ops.SetFailuresPreprocessor(SimpleFailureHandler())
t.SetFailureHandlingOptions(ops)
t.Start()

stats = {
    'params_cleaned': 0,
    'eq_params_cleaned': 0,
    'eq_deleted': 0,
    'system_changed': 0
}

# ════════════════════════════════════════════
# QADAM 1: Truba/Fitting parametrlarini tozalash
# ════════════════════════════════════════════

pipe_params_to_clear = []
if window.chkPipeGrup.IsChecked:    pipe_params_to_clear.append("ADSK_Группирование")
if window.chkPipeDlina.IsChecked:   pipe_params_to_clear.append("CL_Длина ТП")
if window.chkPipeShag.IsChecked:    pipe_params_to_clear.append("CL_Шаг")
if window.chkPipeNomer.IsChecked:   pipe_params_to_clear.append("CL_Номер контура ТП")
if window.chkPipeKollek.IsChecked:  pipe_params_to_clear.append("RB_номер_коллектора")
if window.chkPipeComment.IsChecked: pipe_params_to_clear.append("Комментарии")
if window.chkPipePrim.IsChecked:    pipe_params_to_clear.append("ADSK_Примечание")
if window.chkPipeTech.IsChecked:    pipe_params_to_clear.append("ADSK_Техническая характеристика")

if pipe_params_to_clear:
    for elem in pipes_and_fittings:
        modified = False
        for pname in pipe_params_to_clear:
            p = elem.LookupParameter(pname)
            if p and not p.IsReadOnly:
                if p.StorageType == StorageType.String:
                    if p.AsString():  # Faqat bo'sh bo'lmasa
                        p.Set("")
                        modified = True
                elif p.StorageType == StorageType.Integer:
                    if p.AsInteger() != 0:
                        p.Set(0)
                        modified = True
                elif p.StorageType == StorageType.Double:
                    if p.AsDouble() != 0.0:
                        p.Set(0.0)
                        modified = True
        if modified:
            mark_modified(elem)
            stats['params_cleaned'] += 1

# ════════════════════════════════════════════
# QADAM 2: Razdelitel parametrlarini tozalash
# ════════════════════════════════════════════

eq_string_params = []
eq_number_params = []

if window.chkEqGrup.IsChecked:    eq_string_params.append("ADSK_Группирование")
if window.chkEqKollek.IsChecked:  eq_string_params.append("RB_номер_коллектора")
if window.chkEqTech.IsChecked:    eq_string_params.append("ADSK_Техническая характеристика")
if window.chkEqPrim.IsChecked:    eq_string_params.append("ADSK_Примечание")
if window.chkEqPower.IsChecked:   eq_number_params.append("ADSK_Тепловая мощность")

# DN, Длина, ADSK_Размер_Длина — O'ZGARMAYDI!

if (eq_string_params or eq_number_params) and not window.chkDeleteEquip.IsChecked:
    # Agar razdelitel o'chirilmasa — parametrlarini tozalaymiz
    for eq in equipment_list:
        modified = False
        for pname in eq_string_params:
            p = eq.LookupParameter(pname)
            if p and not p.IsReadOnly:
                if p.StorageType == StorageType.String:
                    if p.AsString():
                        p.Set("")
                        modified = True
                elif p.StorageType == StorageType.Integer:
                    if p.AsInteger() != 0:
                        p.Set(0)
                        modified = True
                elif p.StorageType == StorageType.Double:
                    if p.AsDouble() != 0.0:
                        p.Set(0.0)
                        modified = True
        for pname in eq_number_params:
            clear_number_param(eq, pname)
            modified = True
        if modified:
            mark_modified(eq)
            stats['eq_params_cleaned'] += 1

# ════════════════════════════════════════════
# QADAM 3: Razdelitellarni O'CHIRISH
# ════════════════════════════════════════════

if window.chkDeleteEquip.IsChecked:
    for eq in equipment_list:
        try:
            # Avval konnektorlarni uzish
            for c in get_connectors(eq, include_logical=True):
                if c.IsConnected:
                    for r in c.AllRefs:
                        if r.Owner.Id.IntegerValue != eq.Id.IntegerValue:
                            try:
                                c.DisconnectFrom(r)
                            except:
                                pass
            doc.Delete(eq.Id)
            stats['eq_deleted'] += 1
        except:
            pass
    doc.Regenerate()


# ════════════════════════════════════════════
# QADAM 5: Sistema O'zgartirish
# ════════════════════════════════════════════

if window.chkChangeSystem.IsChecked and window.cmbTargetSystem.SelectedIndex >= 0:
    sys_name = window.cmbTargetSystem.SelectedItem
    target_sys_id = window.sys_dict[sys_name]
    
    # Hali mavjud bo'lgan trubalarni olish
    for p in only_pipes:
        try:
            check = doc.GetElement(p.Id)
            if check and isinstance(check, DB.Plumbing.Pipe):
                try:
                    check.SetSystemType(target_sys_id)
                    stats['system_changed'] += 1
                except:
                    # Fallback — parametr orqali
                    try:
                        param = check.get_Parameter(BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
                        if param and not param.IsReadOnly:
                            param.Set(target_sys_id)
                            stats['system_changed'] += 1
                    except:
                        pass
        except:
            pass

t.Commit()
tg.Assimilate()

# ═══════════════════════════════════════════════════
# NATIJA HISOBOTI
# ═══════════════════════════════════════════════════

msg = "✅ TOZALASH YAKUNLANDI!\n\n"
msg += "📊 Natijalar:\n"
msg += "─────────────────────────\n"

if stats['params_cleaned'] > 0:
    msg += "🏷️ Truba/Fitting parametrlari: {} ta element tozalandi\n".format(stats['params_cleaned'])

if stats['eq_params_cleaned'] > 0:
    msg += "🔧 Razdelitel parametrlari: {} ta tozalandi\n".format(stats['eq_params_cleaned'])

if stats['eq_deleted'] > 0:
    msg += "🗑️ Razdelitellar o'chirildi: {} ta\n".format(stats['eq_deleted'])


if stats['system_changed'] > 0:
    msg += "🔄 Sistema o'zgartirildi: {} ta truba\n".format(stats['system_changed'])

total_actions = sum(stats.values())
if total_actions == 0:
    msg += "\n⚠️ Hech narsa o'zgarmadi. Checkboxlarni tekshiring."

msg += "\n─────────────────────────\n"
msg += "📌 O'zgargan elementlarga ADSK_Позиция_Комплект = 101010 yozildi"

forms.alert(msg, title="CleanCircuits Natijasi")
