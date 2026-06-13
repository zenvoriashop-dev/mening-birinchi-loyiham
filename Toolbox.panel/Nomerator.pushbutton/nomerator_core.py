# -*- coding: utf-8 -*-
"""NOMERATOR v2.0 — Yordamchi funksiyalar va ma'lumot modeli."""
import os
import re
import json
import codecs
import clr
clr.AddReference('RevitAPI')
from Autodesk.Revit.DB import (
    FilteredElementCollector, BuiltInCategory, BuiltInParameter,
    Transaction, TransactionStatus, ElementId, BrowserOrganization,
)
import Autodesk.Revit.DB
import System
from pyrevit import revit, forms, script

logger = script.get_logger()

# Bundle papkasi — sozlama/undo fayllari shu yerda saqlanadi
_DIR = os.path.dirname(__file__)

def _safe_filename(name):
    import re
    return re.sub(r'[^\w\s-]', '', name).strip().replace(' ', '_')

def get_settings_file(doc):
    try:
        name = _safe_filename(doc.Title)
        return os.path.join(_DIR, 'nomerator_settings_{}.json'.format(name))
    except Exception:
        return os.path.join(_DIR, 'nomerator_settings.json')

def get_undo_file(doc):
    try:
        name = _safe_filename(doc.Title)
        return os.path.join(_DIR, 'nomerator_undo_{}.json'.format(name))
    except Exception:
        return os.path.join(_DIR, 'nomerator_undo.json')

# ═══════════════════════════════════════════════════
#  SETTINGS
# ═══════════════════════════════════════════════════
def save_settings(doc, data):
    try:
        path = get_settings_file(doc)
        with codecs.open(path, 'w', 'utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.warning("Settings saqlashda xato: {}".format(str(e)))

def load_settings(doc):
    path = get_settings_file(doc)
    if not os.path.exists(path):
        return {}
    try:
        with codecs.open(path, 'r', 'utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

# ═══════════════════════════════════════════════════
#  UNDO
# ═══════════════════════════════════════════════════
def save_undo_data(doc, plan):
    data = {
        "timestamp": str(System.DateTime.Now),
        "model": doc.Title,
        "sheets": []
    }
    for sheet, new_num in plan:
        data["sheets"].append({
            "id": sheet.element_id.IntegerValue,
            "old_number": sheet.old_number,
            "new_number": new_num,
            "name": sheet.name
        })
    try:
        path = get_undo_file(doc)
        with codecs.open(path, 'w', 'utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.warning("Undo saqlashda xato: {}".format(str(e)))

def has_undo_data(doc):
    return os.path.exists(get_undo_file(doc))

def apply_undo(doc):
    path = get_undo_file(doc)
    if not os.path.exists(path):
        forms.alert("Qaytarish uchun ma'lumot topilmadi!", title="Nomerator", warn_icon=True)
        return False
    try:
        with codecs.open(path, 'r', 'utf-8') as f:
            data = json.load(f)
    except Exception:
        forms.alert("Undo faylini o'qishda xato!", title="Nomerator", warn_icon=True)
        return False

    # Model mosligini tekshiramiz
    if data.get("model") != doc.Title:
        forms.alert("Undo ma'lumotlari boshqa modelga tegishli!\n\nUndo: {}\nJoriy: {}".format(
            data.get("model", "?"), doc.Title
        ), title="Nomerator — Xatolik", warn_icon=True)
        return False

    sheets_data = data.get("sheets", [])
    if not sheets_data:
        forms.alert("Qaytariladigan varoqlar yo'q!", title="Nomerator", warn_icon=True)
        return False

    info = "Model: {}\nVaqt: {}\nVaroqlar: {}\n\n".format(
        data.get("model", "?"), data.get("timestamp", "?"), len(sheets_data)
    )
    for s in sheets_data[:12]:
        info += "  {} <- {}  |  {}\n".format(
            s["old_number"].ljust(8), s["new_number"].ljust(8), s["name"]
        )
    if len(sheets_data) > 12:
        info += "  ... va yana {} ta\n".format(len(sheets_data) - 12)

    if not forms.alert(info, title="Qaytarish — Tasdiqlash", ok=False, yes=True, no=True):
        return False

    t = Transaction(doc, "Nomerator: Qaytarish (Undo)")
    t.Start()
    try:
        temp_map = []
        for s in sheets_data:
            el = doc.GetElement(Autodesk.Revit.DB.ElementId(s["id"]))
            if el:
                p = el.get_Parameter(BuiltInParameter.SHEET_NUMBER)
                if p and not p.IsReadOnly:
                    p.Set("##UNDO_{:06d}##".format(s["id"] % 999999))
                    temp_map.append((el, s["old_number"]))
        ok = 0
        for el, old_num in temp_map:
            p = el.get_Parameter(BuiltInParameter.SHEET_NUMBER)
            if p and not p.IsReadOnly:
                p.Set(old_num)
                ok += 1
        t.Commit()
        try:
            os.remove(path)
        except Exception:
            pass
        forms.alert("{} varoq eski raqamiga tiklandi.".format(ok), title="Nomerator — Qaytarildi")
        return True
    except Exception as e:
        if t.HasStarted() and t.GetStatus() != TransactionStatus.Committed:
            t.RollBack()
        forms.alert("Qaytarishda xato: {}".format(str(e)), title="Xatolik", warn_icon=True)
        return False

# ═══════════════════════════════════════════════════
#  DATA MODEL
# ═══════════════════════════════════════════════════
class SheetItem(object):
    def __init__(self, sheet_element):
        self.element = sheet_element
        self.element_id = sheet_element.Id
        self.is_checked = True
        try:
            p = sheet_element.get_Parameter(BuiltInParameter.SHEET_NAME)
            self.name = p.AsString() if p and p.HasValue else ""
        except Exception:
            self.name = ""
        try:
            p = sheet_element.get_Parameter(BuiltInParameter.SHEET_NUMBER)
            self.old_number = p.AsString() if p and p.HasValue else ""
        except Exception:
            self.old_number = ""
        try:
            p = sheet_element.get_Parameter(BuiltInParameter.SHEET_SCHEDULED)
            self.appears_in_list = (p.AsInteger() == 1) if p and p.HasValue else True
        except Exception:
            self.appears_in_list = True
        self.new_number = ""
        self.manual_number = None   # qo'lda kiritilgan raqam (None = avtomatik)
        self.has_conflict = False   # yangi raqam band/takror bo'lsa True
        self.browser_group = u""    # Project Browser bo'limi (Раздел проекта)

# ═══════════════════════════════════════════════════
#  HELPERS
# ═══════════════════════════════════════════════════
def _get_browser_group(org, sheet):
    """Varoqning Project Browser dagi guruh (papka) yo'lini qaytaradi.
    Masalan «ОВ.С», «ТМ» — brauzerda qanday ko'rinsa, shu nom."""
    if org is None:
        return u""
    try:
        folders = org.GetFolderItems(sheet.Id)
        names = []
        for f in folders:
            try:
                nm = f.Name
                if nm:
                    names.append(nm)
            except Exception:
                pass
        return u" / ".join(names)
    except Exception:
        return u""

def get_all_sheets(doc):
    collector = (FilteredElementCollector(doc)
                 .OfCategory(BuiltInCategory.OST_Sheets)
                 .WhereElementIsNotElementType())
    try:
        org = BrowserOrganization.GetCurrentBrowserOrganizationForSheets(doc)
    except Exception:
        org = None
    items = []
    for el in collector:
        try:
            it = SheetItem(el)
            it.browser_group = _get_browser_group(org, el)
            items.append(it)
        except Exception:
            pass
    return items

def get_selected_sheet_ids(uidoc):
    """Revit'da hozir tanlangan varoqlarning ElementId.IntegerValue to'plami."""
    ids = set()
    try:
        for eid in uidoc.Selection.GetElementIds():
            el = uidoc.Document.GetElement(eid)
            try:
                if el is not None and el.Category is not None \
                        and el.Category.Id.IntegerValue == int(BuiltInCategory.OST_Sheets):
                    ids.add(eid.IntegerValue)
            except Exception:
                pass
    except Exception:
        pass
    return ids

def sort_sheets(sheets, sort_index):
    if sort_index == 0:
        return sorted(sheets, key=lambda s: s.name.lower())
    elif sort_index == 1:
        return sorted(sheets, key=lambda s: s.name.lower(), reverse=True)
    elif sort_index == 2:
        return sorted(sheets, key=lambda s: _natural_key(s.old_number))
    elif sort_index == 3:
        return sorted(sheets, key=lambda s: _natural_key(s.old_number), reverse=True)
    return sheets

def _natural_key(text):
    parts = re.split(r'(\d+)', text)
    return [int(p) if p.isdigit() else p.lower() for p in parts]

def extract_group_prefix(sheet_number):
    for sep in ['-', '.', '_', ' ']:
        if sep in sheet_number:
            prefix = sheet_number[:sheet_number.index(sep)]
            if prefix:
                return prefix
    for i, ch in enumerate(sheet_number):
        if ch.isdigit() and i > 0:
            prefix = sheet_number[:i]
            if prefix.isalpha():
                return prefix
    return ""

SEPARATOR_MAP = {0: "", 1: "-", 2: ".", 3: "_", 4: " "}

def format_number(index, prefix, suffix, separator, zero_pad, step, start):
    num = start + (index * step)
    num_str = str(num).zfill(zero_pad) if zero_pad > 0 else str(num)
    if prefix and separator:
        return "{}{}{}{}".format(prefix, separator, num_str, suffix)
    return "{}{}{}".format(prefix, num_str, suffix)

def get_zero_padding(combo_index):
    return {0: 0, 1: 2, 2: 3, 3: 4}.get(combo_index, 0)

# ═══════════════════════════════════════════════════
#  RENUMBERING ENGINE
# ═══════════════════════════════════════════════════
def apply_renumbering(doc, plan):
    if not plan:
        return (0, "")
    save_undo_data(doc, plan)
    t = Transaction(doc, "Nomerator: Varoqlarni qayta raqamlash")
    t.Start()
    try:
        temp_map = []
        errors = []
        for idx, (sheet, new_num) in enumerate(plan):
            try:
                p = sheet.element.get_Parameter(BuiltInParameter.SHEET_NUMBER)
                if p and not p.IsReadOnly:
                    p.Set("##NOM_T_{:06d}##".format(idx))
                    temp_map.append((sheet, new_num))
                else:
                    errors.append("Faqat o'qish uchun: {}".format(sheet.name))
            except Exception as e:
                errors.append("Temp: {} - {}".format(sheet.name, str(e)))
                
        if errors:
            t.RollBack()
            return (0, errors[0])

        ok = 0
        for sheet, new_num in temp_map:
            try:
                p = sheet.element.get_Parameter(BuiltInParameter.SHEET_NUMBER)
                if p and not p.IsReadOnly:
                    p.Set(new_num)
                    ok += 1
            except Exception as e:
                errors.append("{} -> {}".format(sheet.old_number, new_num))
                
        if errors:
            t.RollBack()
            return (0, "Bunday raqam avval qo'yilgan yoki band: " + errors[0])
            
        t.Commit()
        return (ok, "")
    except Exception as e:
        if t.HasStarted() and t.GetStatus() != TransactionStatus.Committed:
            t.RollBack()
        logger.error("Fatal: {}".format(str(e)))
        return (0, str(e))
