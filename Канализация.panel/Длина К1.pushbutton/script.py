# -*- coding: utf-8 -*-
"""DrainCut — kanalizatsiya trubalari uchun uzunlik + standart kesim vositasi.

Mantiq (muhandis TZ'si — o'zgarmagan):
  - har trubaning uzunligini standart bo'lakka YUMALAB (yuqoriga): 250/500/1000/2000/3000 mm;
  - eng katta standartdan uzun trubalarni fizik KESAMIZ (PlumbingUtils.BreakCurve)
    «kesim uzunligi» bo'yicha, qoldiqni eng yaqin standartga yumalаb;
  - natijani har bo'lakning 'Длина_К1_труб' (mm) parametriga + 'ADSK_Наименование' ga yozamiz.

Yangiliklar (DrainCut):
  - Fluent (Win11) interfeys: manba + tur checklisti + tahrirlanadigan sozlamalar;
  - OLDINDAN KO'RISH (dry-run): nechta kesim / qancha bo'lak / std taqsimot — model tegilmasdan;
  - 'Длина_К1_труб' parametri modelda bo'lmasa — avtomatik shared-param sifatida yaratiladi.

XAVFSIZLIK: barcha o'zgarish bitta Transaction (bitta Ctrl+Z), xatoda RollBack.
pyRevit IronPython 2.7, modal WPF oyna (ShowDialog).
"""
__title__ = "DrainCut"
__author__ = "Zenit"

import os

import clr
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from Autodesk.Revit.DB import (
    FilteredElementCollector, BuiltInCategory, BuiltInParameter,
    Transaction, StorageType, UnitUtils, ElementId, Element,
    CategorySet, InstanceBinding,
)
from Autodesk.Revit.DB.Plumbing import PlumbingUtils
from pyrevit import revit, forms, script
from pyrevit.forms import WPFWindow

try:
    from System import Guid
except Exception:
    Guid = None

doc = revit.doc
uidoc = revit.uidoc
config = script.get_config()

# ─── doimiylar ───
PARAM_NAME = u"Длина_К1_труб"
NAME_PARAM = u"ADSK_Наименование"
DEFAULT_PREFIX = u"Труба канализационная"
DEFAULT_CUT_MM = 2950.0
DEFAULT_STD = [250, 500, 1000, 2000, 3000]

# Длина_К1_труб uchun BARQAROR GUID (Pipe Master PM_ GUID'laridan farqli, sessiyalararo o'zgarmas)
LEN_PARAM_GUID = u"c7d4f2a8-3b10-4e62-9a07-1d5b8e2f0a10"
SHARED_PARAMS_PATH = \
    u"S:\\Claude\\pluginlar\\Zenit_Spiska.extension\\Zenit_shared_params.txt"
PARAM_GROUP_IN_FILE = u"Spiska"

SRC_SELECTION = 0
SRC_VIEW = 1
SRC_MODEL = 2

_PIPE_BIC = int(BuiltInCategory.OST_PipeCurves)


# ─── birliklar: mm <-> ichki (fut), yangi/eski Revit ───
try:
    from Autodesk.Revit.DB import UnitTypeId
    def mm2int(v): return UnitUtils.ConvertToInternalUnits(float(v), UnitTypeId.Millimeters)
    def int2mm(v): return UnitUtils.ConvertFromInternalUnits(float(v), UnitTypeId.Millimeters)
except Exception:
    from Autodesk.Revit.DB import DisplayUnitType
    def mm2int(v): return UnitUtils.ConvertToInternalUnits(float(v), DisplayUnitType.DUT_MILLIMETERS)
    def int2mm(v): return UnitUtils.ConvertFromInternalUnits(float(v), DisplayUnitType.DUT_MILLIMETERS)


# ─── datatype / group resolverlar ───
def _dt_length():
    try:
        from Autodesk.Revit.DB import SpecTypeId
        return SpecTypeId.Length
    except Exception:
        from Autodesk.Revit.DB import ParameterType
        return ParameterType.Length


def _group_type():
    try:
        from Autodesk.Revit.DB import GroupTypeId
        return GroupTypeId.Data
    except Exception:
        from Autodesk.Revit.DB import BuiltInParameterGroup
        return BuiltInParameterGroup.PG_DATA


# ═══════════════════════════════════════════════════
# Geometriya / parametr yordamchilari (mantiq saqlangan)
# ═══════════════════════════════════════════════════
def round_std(mm, std):
    for s in std:
        if mm <= s + 1.0:
            return s
    return std[-1]


def pipe_len_mm(pipe):
    return int2mm(pipe.Location.Curve.Length)


def break_point(pipe, mm_from_start):
    c = pipe.Location.Curve
    p0 = c.GetEndPoint(0)
    p1 = c.GetEndPoint(1)
    d = (p1 - p0).Normalize()
    return p0 + d.Multiply(mm2int(mm_from_start))


def diam_mm(pipe):
    p = pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
    if p is not None:
        try:
            return int(round(int2mm(p.AsDouble())))
        except Exception:
            pass
    try:
        return int(round(int2mm(pipe.Diameter)))
    except Exception:
        return 0


def _m_label(mm):
    """mm -> metr yorlig'i: 250->'0.25', 500->'0.5', 1000->'1.0'."""
    s = u"%.2f" % (mm / 1000.0)
    s = s.rstrip("0")
    if s.endswith("."):
        s += "0"
    return s


def set_name(pipe, value_mm, prefix):
    p = pipe.LookupParameter(NAME_PARAM)
    if p is None or p.IsReadOnly or p.StorageType != StorageType.String:
        return False
    p.Set(u"%s Ø%d- %s м" % (prefix, diam_mm(pipe), _m_label(value_mm)))
    return True


def set_param(pipe, value_mm, prefix):
    """Длина_К1_труб (mm) + ADSK_Наименование yozadi. True = uzunlik yozildi."""
    set_name(pipe, value_mm, prefix)
    p = pipe.LookupParameter(PARAM_NAME)
    if p is None or p.IsReadOnly:
        return False
    st = p.StorageType
    if st == StorageType.Double:
        p.Set(mm2int(value_mm))
    elif st == StorageType.Integer:
        p.Set(int(value_mm))
    elif st == StorageType.String:
        p.Set(str(int(value_mm)))
    else:
        return False
    return True


def type_name(pipe):
    t = doc.GetElement(pipe.GetTypeId())
    if t is None:
        return u"(без типа)"
    try:
        return Element.Name.GetValue(t)
    except Exception:
        return t.Name


def _is_pipe(el):
    try:
        return el is not None and el.Category is not None \
            and el.Category.Id.IntegerValue == _PIPE_BIC
    except Exception:
        return False


# ═══════════════════════════════════════════════════
# Dry-run: bitta truba uchun bo'laklar ro'yxati (model tegilmaydi)
# ═══════════════════════════════════════════════════
def simulate(length_mm, std, cut):
    pieces = []
    mx = max(std)
    L = length_mm
    guard = 0
    while L > mx + 1.0 and guard < 500:
        guard += 1
        pieces.append(round_std(cut, std))
        L -= cut
    pieces.append(round_std(L, std))
    return pieces


def parse_std(text):
    vals = []
    for tok in text.replace(u",", u" ").split():
        try:
            v = int(round(float(tok)))
            if v > 0:
                vals.append(v)
        except Exception:
            pass
    vals = sorted(set(vals))
    return vals or list(DEFAULT_STD)


def parse_cut(text, std):
    try:
        v = float(text.replace(u",", u"."))
    except Exception:
        v = 0.0
    if v <= 0:
        v = float(max(std))
    return v


# ═══════════════════════════════════════════════════
# Длина_К1_труб parametrini ta'minlash (yo'q bo'lsa yaratish)
# ═══════════════════════════════════════════════════
def param_exists_on(elements):
    """Tanlangan trubalardan birida Длина_К1_труб bormi?"""
    for el in elements:
        try:
            if el.LookupParameter(PARAM_NAME) is not None:
                return True
        except Exception:
            pass
    return False


def ensure_length_param(app):
    """Длина_К1_труб'ni shared-param sifatida yaratib OST_PipeCurves ga bog'laydi.
    Bitta Transaction; xatoda RollBack; foydalanuvchi SharedParametersFilename'i tiklanadi."""
    previous = app.SharedParametersFilename
    t = Transaction(doc, u"DrainCut: Длина_К1_труб parametrini yaratish")
    t.Start()
    try:
        if not os.path.exists(SHARED_PARAMS_PATH):
            d = os.path.dirname(SHARED_PARAMS_PATH)
            if not os.path.exists(d):
                os.makedirs(d)
            f = open(SHARED_PARAMS_PATH, "w")
            f.close()
        app.SharedParametersFilename = SHARED_PARAMS_PATH
        def_file = app.OpenSharedParameterFile()
        if def_file is None:
            raise Exception(u"Shared-param faylini ochib bo'lmadi.")

        group = None
        for g in def_file.Groups:
            if g.Name == PARAM_GROUP_IN_FILE:
                group = g
                break
        if group is None:
            group = def_file.Groups.Create(PARAM_GROUP_IN_FILE)

        ext_def = None
        for dfn in group.Definitions:
            try:
                if Guid is not None and dfn.GUID == Guid(LEN_PARAM_GUID):
                    ext_def = dfn
                    break
            except Exception:
                pass
            if dfn.Name == PARAM_NAME:
                ext_def = dfn
                break
        if ext_def is None:
            from Autodesk.Revit.DB import ExternalDefinitionCreationOptions
            opts = ExternalDefinitionCreationOptions(PARAM_NAME, _dt_length())
            if Guid is not None:
                try:
                    opts.GUID = Guid(LEN_PARAM_GUID)
                except Exception:
                    pass
            ext_def = group.Definitions.Create(opts)

        cat = doc.Settings.Categories.get_Item(BuiltInCategory.OST_PipeCurves)
        cat_set = CategorySet()
        cat_set.Insert(cat)
        binding = InstanceBinding(cat_set)
        bmap = doc.ParameterBindings
        if bmap.Contains(ext_def):
            bmap.ReInsert(ext_def, binding, _group_type())
        else:
            bmap.Insert(ext_def, binding, _group_type())

        t.Commit()
        return True
    except Exception:
        t.RollBack()
        raise
    finally:
        try:
            app.SharedParametersFilename = previous
        except Exception:
            pass


# ═══════════════════════════════════════════════════
# Manba bo'yicha trubalarni yig'ish
# ═══════════════════════════════════════════════════
def collect_pipes(source_index):
    if source_index == SRC_SELECTION:
        out = []
        try:
            for i in uidoc.Selection.GetElementIds():
                el = doc.GetElement(i)
                if _is_pipe(el):
                    out.append(el)
        except Exception:
            pass
        return out
    if source_index == SRC_VIEW:
        col = FilteredElementCollector(doc, doc.ActiveView.Id)
    else:
        col = FilteredElementCollector(doc)
    return list(col.OfCategory(BuiltInCategory.OST_PipeCurves)
                .WhereElementIsNotElementType().ToElements())


# ═══════════════════════════════════════════════════
# WPF OYNA
# ═══════════════════════════════════════════════════
class TypeItem(object):
    def __init__(self, name, count, checked=True):
        self.Name = name
        self.Count = count
        self.IsChecked = checked


class DrainCutWindow(WPFWindow):
    def __init__(self):
        WPFWindow.__init__(self, script.get_bundle_file("ui.xaml"))
        from System.Windows import Visibility  # noqa: F401 (kelajak uchun)
        self._checked = {}            # tur nomi -> belgilangan?
        self._by_type = {}            # tur nomi -> [ElementId, ...]
        self._pipes = []              # joriy manbadagi trubalar
        self._type_items = []
        self.type_list.ItemsSource = self._type_items

        # sozlamalarni tiklash
        self.cut_mm.Text = unicode(config.get_option("cut_mm", int(DEFAULT_CUT_MM)))
        self.std_text.Text = config.get_option("std_text", u"250 500 1000 2000 3000")
        self.name_prefix.Text = config.get_option("name_prefix", DEFAULT_PREFIX)

        has_sel = self._has_selection()
        saved_src = config.get_option("source_index", SRC_VIEW)
        if saved_src == SRC_SELECTION and not has_sel:
            saved_src = SRC_VIEW
        if not has_sel:
            try:
                self.source_combo.Items[SRC_SELECTION].IsEnabled = False
            except Exception:
                pass

        # hodisalar
        self.btnClose.Click += self._cancel
        self.btnCancel.Click += self._cancel
        self.btnOk.Click += self._confirm
        self.btnSelectAll.Click += self._select_all
        self.btnClear.Click += self._clear
        self.source_combo.SelectionChanged += self._on_source_changed
        self.cut_mm.TextChanged += self._on_settings_changed
        self.std_text.TextChanged += self._on_settings_changed
        try:
            self.headerBar.MouseLeftButtonDown += self._drag
        except Exception:
            pass

        self.source_combo.SelectedIndex = saved_src   # -> _reload

    # ---- yordamchilar ----
    def _has_selection(self):
        try:
            return uidoc.Selection.GetElementIds().Count > 0
        except Exception:
            return False

    def _drag(self, s, e):
        try:
            self.DragMove()
        except Exception:
            pass

    def std(self):
        return parse_std(self.std_text.Text)

    def cut(self):
        return parse_cut(self.cut_mm.Text, self.std())

    def prefix(self):
        p = (self.name_prefix.Text or u"").strip()
        return p or DEFAULT_PREFIX

    def _save_checks(self):
        for it in self._type_items:
            self._checked[it.Name] = it.IsChecked

    def _reload(self):
        idx = self.source_combo.SelectedIndex
        if idx < 0:
            return
        self._pipes = collect_pipes(idx)

        self._by_type = {}
        for p in self._pipes:
            tn = type_name(p)
            self._by_type.setdefault(tn, []).append(p.Id)

        new_items = []
        for tn in sorted(self._by_type.keys()):
            chk = self._checked.get(tn, True)
            new_items.append(TypeItem(tn, len(self._by_type[tn]), chk))
        self._type_items[:] = []
        self._type_items.extend(new_items)
        try:
            self.type_list.Items.Refresh()
        except Exception:
            pass

        self._update_param_status()
        self._update_preview()

    def selected_ids(self):
        on = dict((it.Name, it.IsChecked) for it in self._type_items)
        out = []
        for tn, ids in self._by_type.items():
            if on.get(tn, False):
                out.extend(ids)
        return out

    def _selected_pipes(self):
        out = []
        for i in self.selected_ids():
            el = doc.GetElement(i)
            if el is not None:
                out.append(el)
        return out

    def _update_param_status(self):
        if param_exists_on(self._pipes):
            self.param_icon.Text = u""   # check
            self.param_status.Text = u"{}: parametr mavjud ✓".format(PARAM_NAME)
        else:
            self.param_icon.Text = u""   # add
            self.param_status.Text = u"{}: yo'q — Bajarishda yaratiladi".format(PARAM_NAME)

    def _update_preview(self):
        std = self.std()
        cut = self.cut()
        pipes = self._selected_pipes()
        n = len(pipes)
        n_cut = 0
        total_pieces = 0
        dist = {}
        mx = max(std)
        for p in pipes:
            try:
                L = pipe_len_mm(p)
            except Exception:
                continue
            pieces = simulate(L, std, cut)
            if L > mx + 1.0:
                n_cut += 1
            total_pieces += len(pieces)
            for v in pieces:
                dist[v] = dist.get(v, 0) + 1

        self.preview_main.Text = (
            u"Trubalar: {} · Kesiladigan (>{} mm): {} · Jami bo'lak: {}".format(
                n, mx, n_cut, total_pieces))
        if dist:
            parts = [u"{} → {}".format(s, dist[s]) for s in sorted(dist.keys(), reverse=True)]
            self.preview_dist.Text = u"Taqsimot: " + u"  ·  ".join(parts)
        else:
            self.preview_dist.Text = u"Taqsimot: —"

    # ---- hodisalar ----
    def on_item_checked(self, s, e):
        self._update_preview()

    def _on_source_changed(self, s, e):
        self._save_checks()
        self._reload()

    def _on_settings_changed(self, s, e):
        self._update_preview()

    def _select_all(self, s, e):
        for it in self._type_items:
            it.IsChecked = True
        try:
            self.type_list.Items.Refresh()
        except Exception:
            pass
        self._update_preview()

    def _clear(self, s, e):
        for it in self._type_items:
            it.IsChecked = False
        try:
            self.type_list.Items.Refresh()
        except Exception:
            pass
        self._update_preview()

    def _confirm(self, s, e):
        if not self.selected_ids():
            forms.alert(u"Hech qaysi tur tanlanmadi.")
            return
        if not self.std():
            forms.alert(u"Standart uzunliklar noto'g'ri. Masalan: 250 500 1000 2000 3000")
            return
        config.source_index = self.source_combo.SelectedIndex
        config.cut_mm = int(self.cut())
        config.std_text = self.std_text.Text
        config.name_prefix = self.prefix()
        script.save_config()
        self.DialogResult = True
        self.Close()

    def _cancel(self, s, e):
        self.DialogResult = False
        self.Close()


# ═══════════════════════════════════════════════════
# Bajarish: kesish + parametr yozish (bitta Transaction)
# ═══════════════════════════════════════════════════
def run_cut(target_ids, std, cut, prefix):
    counts = {}
    n_cut = 0
    n_pieces = 0
    n_set = 0
    n_fail = 0
    mx = max(std)

    t = Transaction(doc, u"DrainCut: Длина_К1_труб + kesim")
    t.Start()
    try:
        for pid in target_ids:
            pipe = doc.GetElement(pid)
            if pipe is None:
                continue
            cur = pipe
            was_cut = False
            guard = 0
            while True:
                guard += 1
                if guard > 200:
                    break
                L = pipe_len_mm(cur)
                if L > mx + 1.0:
                    try:
                        ptb = break_point(cur, cut)
                        new_id = PlumbingUtils.BreakCurve(doc, cur.Id, ptb)
                        doc.Regenerate()
                    except Exception:
                        v = round_std(L, std)
                        if set_param(cur, v, prefix):
                            counts[v] = counts.get(v, 0) + 1; n_set += 1; n_pieces += 1
                        else:
                            n_fail += 1
                        break
                    if new_id is None or new_id == ElementId.InvalidElementId:
                        v = round_std(L, std)
                        if set_param(cur, v, prefix):
                            counts[v] = counts.get(v, 0) + 1; n_set += 1; n_pieces += 1
                        else:
                            n_fail += 1
                        break
                    was_cut = True
                    piece = doc.GetElement(new_id)
                    v = round_std(pipe_len_mm(piece), std)
                    if set_param(piece, v, prefix):
                        counts[v] = counts.get(v, 0) + 1; n_set += 1; n_pieces += 1
                    else:
                        n_fail += 1
                    continue
                else:
                    v = round_std(L, std)
                    if set_param(cur, v, prefix):
                        counts[v] = counts.get(v, 0) + 1; n_set += 1; n_pieces += 1
                    else:
                        n_fail += 1
                    break
            if was_cut:
                n_cut += 1
        t.Commit()
    except Exception as ex:
        t.RollBack()
        forms.alert(u"Xato — o'zgarishlar bekor qilindi:\n%s" % ex,
                    title=u"DrainCut", warn_icon=True)
        return None

    return {"target": len(target_ids), "cut": n_cut, "pieces": n_pieces,
            "set": n_set, "fail": n_fail, "counts": counts}


def main():
    win = DrainCutWindow()
    if not win.ShowDialog():
        return

    target_ids = win.selected_ids()
    if not target_ids:
        forms.alert(u"Hech narsa tanlanmadi.")
        return

    std = win.std()
    cut = win.cut()
    prefix = win.prefix()

    # parametr yo'q bo'lsa — yaratamiz (alohida Transaction)
    pipes = [doc.GetElement(i) for i in target_ids]
    if not param_exists_on(pipes):
        try:
            ensure_length_param(doc.Application)
        except Exception as ex:
            forms.alert(u"Параметр yaratib bo'lmadi (bekor qilindi):\n%s" % ex,
                        title=u"DrainCut", warn_icon=True)
            return

    res = run_cut(target_ids, std, cut, prefix)
    if res is None:
        return

    lines = []
    lines.append(u"Qayta ishlangan truba: %d" % res["target"])
    lines.append(u"Kesilgan (>%d mm): %d" % (max(std), res["cut"]))
    lines.append(u"Kesimdan keyin jami bo'lak: %d" % res["pieces"])
    if res["fail"]:
        lines.append(u"Yozilmadi (parametr yo'q/read-only): %d" % res["fail"])
    lines.append(u"\nStandart uzunliklar bo'yicha:")
    for s in sorted(res["counts"].keys(), reverse=True):
        lines.append(u"   %d mm  →  %d ta" % (s, res["counts"][s]))

    forms.alert(u"\n".join(lines), title=u"DrainCut — tayyor", ok=True)


main()
