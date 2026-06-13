# -*- coding: utf-8 -*-
"""
Pipe Master — trubalar uchun vositalar poydevori.
Hozir: (1) sistema + diametr bo'yicha filtr (AND), (2) ommaviy sistemani almashtirish,
(3) tanlangan trubalarga izolyatsiya qo'shish/almashtirish.
Oqim: Filtr -> Amal (tanlash / almashtirish / izolyatsiya). Har o'zgarish bitta
Transaction (bitta Ctrl+Z). pyRevit IronPython 2.7, modal oynalar (ShowDialog).
"""
import os
import sys

import clr
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from System.Windows import Visibility

from pyrevit import forms, revit, script, DB
from pyrevit.forms import WPFWindow


def _elem_name(el):
    """Element nomini ishonchli oladi (IronPython Name xatolaridan himoyalangan)."""
    try:
        nm = DB.Element.Name.GetValue(el)
        if nm:
            return nm
    except Exception:
        pass
    try:
        return el.Name
    except Exception:
        return u"<{}>".format(el.Id)

# Lokal lib'ni IronPython uchun import yo'liga qo'shamiz (boshiga — shadowing bo'lmasin).
LIB_DIR = os.path.join(os.path.dirname(__file__), "lib")
if LIB_DIR in sys.path:
    sys.path.remove(LIB_DIR)
sys.path.insert(0, LIB_DIR)

# pyRevit dvigateli modullarni qayta ishlatadi -> eski keshni tozalaymiz,
# aks holda Reload'dan keyin ham eski lib fayllari import qilinaveradi.
for _m in ("collectors", "actions", "report", "system_resolver", "insulation",
           "params", "analyze"):
    sys.modules.pop(_m, None)

from collectors import (
    get_pipe_elements_for_source,
    build_rows,
    build_export_rows,
    get_all_piping_system_types,
    CAT_ORDER,
    CAT_LABELS,
)
from actions import apply_system_change, preview_changes, set_revit_selection
from report import write_csv_report, write_pipe_export
from system_resolver import get_system_name
from insulation import (
    get_pipe_insulation_types,
    preview_insulation,
    add_insulation,
    mm_to_ft,
)
import params as pm_params
import analyze as pm_analyze

doc = revit.doc
uidoc = revit.uidoc
config = script.get_config()

SRC_SELECTION = 0
SRC_VIEW = 1
SRC_MODEL = 2

ACT_SELECT = 0
ACT_SYSTEM = 1
ACT_INSULATE = 2

TAB_MODIFY = 0
TAB_ANALYZE = 1
TAB_EXPORT = 2

# Eksport maydonlari: (checkbox nomi, kalit)
EXPORT_FIELDS = [
    ("chkFieldInsul", "insulation"),
    ("chkFieldSystem", "system"),
    ("chkFieldDiam", "diam"),
    ("chkFieldLength", "length_mm"),
]
# параметр kalitlari (build_export_rows kaliti -> params kaliti)
EXPORT_PARAM_KEY = {
    "insulation": "insulation",
    "system": "system",
    "diam": "diam",
    "length_mm": "length",
}


class SystemFilterItem(object):
    def __init__(self, name, count, checked=True):
        self.Name = name
        self.Count = count
        self.IsChecked = checked


class DiamFilterItem(object):
    def __init__(self, value, count, checked=True):
        self.Value = value                       # mm (int)
        self.Label = u"⌀{}".format(value) if value else u"—"
        self.Count = count
        self.IsChecked = checked


class CatFilterItem(object):
    def __init__(self, key, label, count, checked=True):
        self.Key = key                           # 'pipe'/'fitting'/'accessory'/'equipment'
        self.Label = label                       # Трубы/Фитинги/Армарура/Оборудование
        self.Count = count
        self.IsChecked = checked


class TypeFilterItem(object):
    def __init__(self, name, count, checked=True):
        self.Name = name
        self.Count = count
        self.IsChecked = checked


# ═══════════════════════════════════════════════════
# 1) FILTR OYNASI (kategoriya ∩ sistema ∩ [diametr ∩ tip — faqat truba])
# ═══════════════════════════════════════════════════
class FilterWindow(WPFWindow):
    def __init__(self):
        WPFWindow.__init__(self, script.get_bundle_file("filter_ui.xaml"))
        self._checked_cat = {}     # kategoriya kaliti -> belgilangan?
        self._checked_sys = {}     # nom -> belgilangan?
        self._checked_diam = {}    # mm  -> belgilangan?
        self._checked_type = {}    # truba tipi nomi -> belgilangan?
        self._rows = []            # [{element,cat,system,diam,ptype}, ...]

        self.cat_items = []
        self.sys_items = []
        self.diam_items = []
        self.type_items = []
        self.cat_list.ItemsSource = self.cat_items
        self.systems_list.ItemsSource = self.sys_items
        self.diam_list.ItemsSource = self.diam_items
        self.type_list.ItemsSource = self.type_items

        has_sel = self._has_selection()
        if has_sel:
            # tanlab ishga tushirilgan bo'lsa — avtomatik "Tanlangan"ga o'tadi
            saved_src = SRC_SELECTION
        else:
            saved_src = config.get_option("source_index", SRC_VIEW)
            if saved_src == SRC_SELECTION:
                saved_src = SRC_VIEW

        # hodisalar
        self.btnClose.Click += self._cancel
        self.btnOk.Click += self._confirm
        self.btnCancel.Click += self._cancel
        self.btnSelectAll.Click += self._select_all
        self.btnClear.Click += self._clear
        self.source_combo.SelectionChanged += self._on_source_changed
        self.chkStrict.IsChecked = config.get_option("filter_strict", False)
        self.chkStrict.Checked += self.on_item_checked
        self.chkStrict.Unchecked += self.on_item_checked
        try:
            self.headerBar.MouseLeftButtonDown += self._drag
        except Exception:
            pass

        if not has_sel:
            try:
                self.source_combo.Items[SRC_SELECTION].IsEnabled = False
            except Exception:
                pass

        self.source_combo.SelectedIndex = saved_src   # -> _reload chaqiradi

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

    def _save_checks(self):
        for it in self.cat_items:
            self._checked_cat[it.Key] = it.IsChecked
        for it in self.sys_items:
            self._checked_sys[it.Name] = it.IsChecked
        for it in self.diam_items:
            self._checked_diam[it.Value] = it.IsChecked
        for it in self.type_items:
            self._checked_type[it.Name] = it.IsChecked

    def _reload(self):
        idx = self.source_combo.SelectedIndex
        if idx < 0:
            return
        elements = get_pipe_elements_for_source(doc, uidoc, idx)
        self._rows = build_rows(doc, elements)

        # kategoriya/sistema — BARCHA rows'dan; diametr/tip — faqat 'pipe' rows'dan.
        cat_count = {}
        sys_count = {}
        diam_count = {}
        type_count = {}
        for r in self._rows:
            cat_count[r["cat"]] = cat_count.get(r["cat"], 0) + 1
            sys_count[r["system"]] = sys_count.get(r["system"], 0) + 1
            if r["cat"] == "pipe":
                diam_count[r["diam"]] = diam_count.get(r["diam"], 0) + 1
                type_count[r["ptype"]] = type_count.get(r["ptype"], 0) + 1

        new_cat = []
        for key in CAT_ORDER:
            if key not in cat_count:
                continue
            chk = self._checked_cat.get(
                key, config.get_option("cat_" + key, True))
            new_cat.append(CatFilterItem(key, CAT_LABELS[key], cat_count[key], chk))
        self.cat_items[:] = []
        self.cat_items.extend(new_cat)

        new_sys = []
        for name in sorted(sys_count.keys()):
            chk = self._checked_sys.get(name, True)
            new_sys.append(SystemFilterItem(name, sys_count[name], chk))
        self.sys_items[:] = []
        self.sys_items.extend(new_sys)

        new_diam = []
        for v in sorted(diam_count.keys()):
            chk = self._checked_diam.get(v, True)
            new_diam.append(DiamFilterItem(v, diam_count[v], chk))
        self.diam_items[:] = []
        self.diam_items.extend(new_diam)

        new_type = []
        for name in sorted(type_count.keys()):
            chk = self._checked_type.get(name, True)
            new_type.append(TypeFilterItem(name, type_count[name], chk))
        self.type_items[:] = []
        self.type_items.extend(new_type)

        self._refresh_total()

    def _refresh_total(self):
        total = len(self._intersection())
        self.total_text.Text = u"Jami tanlangan: {} ta element".format(total)
        try:
            self.cat_list.Items.Refresh()
            self.systems_list.Items.Refresh()
            self.diam_list.Items.Refresh()
            self.type_list.Items.Refresh()
        except Exception:
            pass

    def _strict(self):
        try:
            return bool(self.chkStrict.IsChecked)
        except Exception:
            return False

    def _intersection(self):
        cat_on = dict((it.Key, it.IsChecked) for it in self.cat_items)
        sys_on = dict((it.Name, it.IsChecked) for it in self.sys_items)
        diam_on = dict((it.Value, it.IsChecked) for it in self.diam_items)
        type_on = dict((it.Name, it.IsChecked) for it in self.type_items)
        strict = self._strict()
        out = []
        for r in self._rows:
            if not cat_on.get(r["cat"], False):
                continue
            if not sys_on.get(r["system"], False):
                continue
            if r["cat"] == "pipe":
                if not diam_on.get(r["diam"], False):
                    continue
                if not type_on.get(r["ptype"], False):
                    continue
            elif strict:
                # "Aniq saralash": diametr/tipi yo'q elementlar (fiting/
                # armatura/jihoz) qattiq saralashda tanlovga kirmaydi.
                continue
            out.append(r["element"])
        return out

    # ---- hodisalar ----
    def on_item_checked(self, s, e):
        self._refresh_total()

    def _on_source_changed(self, s, e):
        self._save_checks()
        self._reload()

    def _select_all(self, s, e):
        for it in self.cat_items:
            it.IsChecked = True
        for it in self.sys_items:
            it.IsChecked = True
        for it in self.diam_items:
            it.IsChecked = True
        for it in self.type_items:
            it.IsChecked = True
        self._refresh_total()

    def _clear(self, s, e):
        for it in self.cat_items:
            it.IsChecked = False
        for it in self.sys_items:
            it.IsChecked = False
        for it in self.diam_items:
            it.IsChecked = False
        for it in self.type_items:
            it.IsChecked = False
        self._refresh_total()

    # ---- natija ----
    def selected_elements(self):
        return self._intersection()

    def _confirm(self, s, e):
        self._save_checks()
        config.source_index = self.source_combo.SelectedIndex
        config.filter_strict = self._strict()
        for key in CAT_ORDER:
            setattr(config, "cat_" + key, self._checked_cat.get(key, True))
        script.save_config()
        self.DialogResult = True
        self.Close()

    def _cancel(self, s, e):
        self.DialogResult = False
        self.Close()


# ═══════════════════════════════════════════════════
# 2) AMAL OYNASI (tanlash / almashtirish / izolyatsiya)
# ═══════════════════════════════════════════════════
class ActionWindow(WPFWindow):
    def __init__(self, found_elements, system_types, insul_types):
        WPFWindow.__init__(self, script.get_bundle_file("action_ui.xaml"))
        self.found = found_elements
        self._preview_rows = []

        self.name_to_type = {}
        for st in system_types:
            self.name_to_type[get_system_name(doc, st.Id)] = st

        self.name_to_insul = {}
        for it in insul_types:
            self.name_to_insul[_elem_name(it)] = it

        self.found_text.Text = u"Topildi: {} ta element".format(len(found_elements))
        self.target_combo.ItemsSource = sorted(self.name_to_type.keys())
        self.ins_combo.ItemsSource = sorted(self.name_to_insul.keys())
        if self.name_to_insul:
            self.ins_combo.SelectedIndex = 0

        # sozlamalarni tiklash
        self.action_combo.SelectedIndex = config.get_option("last_action", 0)
        self.chkCsv.IsChecked = config.get_option("save_csv", False)
        self.ins_thickness.Text = unicode(config.get_option("ins_thickness_mm", 9))
        self.chkReplace.IsChecked = config.get_option("ins_replace", True)

        # eksport sozlamalari
        self.chkFieldInsul.IsChecked = config.get_option("exp_insulation", True)
        self.chkFieldSystem.IsChecked = config.get_option("exp_system", True)
        self.chkFieldDiam.IsChecked = config.get_option("exp_diam", True)
        self.chkFieldLength.IsChecked = config.get_option("exp_length", True)
        self.chkWriteParams.IsChecked = config.get_option("exp_write_params", True)
        self.chkExportCsv.IsChecked = config.get_option("exp_save_csv", False)

        # tahlil sozlamasi
        self.analyze_combo.SelectedIndex = config.get_option("last_analyze", 0)

        # boshlang'ich tab
        saved_tab = config.get_option("last_tab", TAB_MODIFY)
        self.tab_modify.IsChecked = (saved_tab == TAB_MODIFY)
        self.tab_analyze.IsChecked = (saved_tab == TAB_ANALYZE)
        self.tab_export.IsChecked = (saved_tab == TAB_EXPORT)

        # hodisalar
        self.btnClose.Click += self._cancel
        self.btnOk.Click += self._confirm
        self.btnCancel.Click += self._cancel
        self.action_combo.SelectionChanged += self._on_action_changed
        self.target_combo.SelectionChanged += self._on_target_changed
        self.ins_combo.SelectionChanged += self._on_ins_changed
        self.ins_thickness.TextChanged += self._on_ins_changed
        self.chkReplace.Checked += self._on_ins_changed
        self.chkReplace.Unchecked += self._on_ins_changed
        self.tab_modify.Checked += self._on_tab_changed
        self.tab_analyze.Checked += self._on_tab_changed
        self.tab_export.Checked += self._on_tab_changed
        for cbn, _ in EXPORT_FIELDS:
            cb = getattr(self, cbn)
            cb.Checked += self._on_export_changed
            cb.Unchecked += self._on_export_changed
        self.chkWriteParams.Checked += self._on_export_changed
        self.chkWriteParams.Unchecked += self._on_export_changed
        try:
            self.headerBar.MouseLeftButtonDown += self._drag
        except Exception:
            pass

        self._update_tab()

    def _drag(self, s, e):
        try:
            self.DragMove()
        except Exception:
            pass

    @property
    def tab(self):
        if self.tab_export.IsChecked:
            return TAB_EXPORT
        if self.tab_analyze.IsChecked:
            return TAB_ANALYZE
        return TAB_MODIFY

    @property
    def action(self):
        return self.action_combo.SelectedIndex

    @property
    def analyze_index(self):
        return self.analyze_combo.SelectedIndex

    @property
    def is_replace(self):
        return self.action == ACT_SYSTEM

    @property
    def is_insulate(self):
        return self.action == ACT_INSULATE

    def target_type(self):
        n = self.target_combo.SelectedItem
        return self.name_to_type.get(n) if n else None

    def insul_type(self):
        n = self.ins_combo.SelectedItem
        return self.name_to_insul.get(n) if n else None

    def thickness_mm(self):
        try:
            return float(self.ins_thickness.Text.replace(",", "."))
        except Exception:
            return 0.0

    def export_field_keys(self):
        """Yoqilgan eksport maydon kalitlari (build_export_rows kaliti)."""
        keys = []
        for cbn, key in EXPORT_FIELDS:
            if bool(getattr(self, cbn).IsChecked):
                keys.append(key)
        return keys

    # ---- hodisalar ----
    def _on_action_changed(self, s, e):
        self._update_mode()

    def _on_target_changed(self, s, e):
        self._update_preview()

    def _on_ins_changed(self, s, e):
        self._update_ins_preview()

    def _on_tab_changed(self, s, e):
        self._update_tab()

    def _on_export_changed(self, s, e):
        self._update_export_count()

    def _vis(self, flag):
        return Visibility.Visible if flag else Visibility.Collapsed

    def _update_tab(self):
        t = self.tab
        self.modify_content.Visibility = self._vis(t == TAB_MODIFY)
        self.analyze_content.Visibility = self._vis(t == TAB_ANALYZE)
        self.export_content.Visibility = self._vis(t == TAB_EXPORT)
        if t == TAB_MODIFY:
            self._update_mode()
        elif t == TAB_EXPORT:
            self.btnOk.Content = u"Eksport qilish"
            self._update_export_count()
        else:
            self.btnOk.Content = u"Tekshirish"

    def _update_export_count(self):
        n = len(self.found)
        write_p = bool(self.chkWriteParams.IsChecked)
        nfields = len(self.export_field_keys())
        if write_p and nfields:
            self.export_count_text.Text = (
                u"{} ta elementga {} ta maydon yoziladi".format(n, nfields))
        else:
            self.export_count_text.Text = u"{} ta element eksport qilinadi".format(n)

    def _update_mode(self):
        self.target_panel.Visibility = self._vis(self.is_replace)
        self.preview_panel.Visibility = self._vis(self.is_replace)
        self.insulation_panel.Visibility = self._vis(self.is_insulate)
        self.ins_preview_panel.Visibility = self._vis(self.is_insulate)
        self.chkCsv.Visibility = self._vis(self.is_replace)

        if self.is_replace:
            self.btnOk.Content = u"O'zgartirish"
            self._update_preview()
        elif self.is_insulate:
            self.btnOk.Content = u"Izolyatsiya qo'shish"
            self._update_ins_preview()
        else:
            self.btnOk.Content = u"Faqat tanlash"

    def _update_preview(self):
        tt = self.target_type()
        if not tt:
            self.change_text.Text = u"O'zgaradi: —"
            self.skip_text.Text = u"O'tkaziladi: —"
            self._preview_rows = []
            return
        rows, chg, skp = preview_changes(doc, self.found, tt)
        self._preview_rows = rows
        self.change_text.Text = u"O'zgaradi: {} ta".format(chg)
        self.skip_text.Text = u"O'tkaziladi (fitinglar/read-only/allaqachon): {} ta".format(skp)

    def _update_ins_preview(self):
        replace = bool(self.chkReplace.IsChecked)
        to_add, existing = preview_insulation(doc, self.found, replace)
        self.ins_add_text.Text = u"Qo'shiladi: {} ta".format(to_add)
        if replace:
            self.ins_exist_text.Text = u"Mavjud izolyatsiyali (almashtiriladi): {} ta".format(existing)
        else:
            self.ins_exist_text.Text = u"Mavjud izolyatsiyali (o'tkaziladi): {} ta".format(existing)

    def _confirm(self, s, e):
        t = self.tab
        if t == TAB_MODIFY:
            if self.is_replace and not self.target_type():
                forms.alert(u"Avval maqsad sistemani tanlang.")
                return
            if self.is_insulate:
                if not self.insul_type():
                    forms.alert(u"Avval izolyatsiya turini tanlang.")
                    return
                if self.thickness_mm() <= 0:
                    forms.alert(u"Izolyatsiya qalinligini (mm) to'g'ri kiriting.")
                    return
        elif t == TAB_EXPORT:
            if not self.export_field_keys():
                forms.alert(u"Kamida bitta maydonni tanlang.")
                return
            if not (bool(self.chkWriteParams.IsChecked) or bool(self.chkExportCsv.IsChecked)):
                forms.alert(u"Kamida bitta chiqishni tanlang (parametr yoki CSV).")
                return

        config.last_tab = t
        config.last_analyze = self.analyze_index
        config.last_action = self.action
        config.save_csv = bool(self.chkCsv.IsChecked)
        config.ins_thickness_mm = self.thickness_mm()
        config.ins_replace = bool(self.chkReplace.IsChecked)
        config.exp_insulation = bool(self.chkFieldInsul.IsChecked)
        config.exp_system = bool(self.chkFieldSystem.IsChecked)
        config.exp_diam = bool(self.chkFieldDiam.IsChecked)
        config.exp_length = bool(self.chkFieldLength.IsChecked)
        config.exp_write_params = bool(self.chkWriteParams.IsChecked)
        config.exp_save_csv = bool(self.chkExportCsv.IsChecked)
        script.save_config()
        self.DialogResult = True
        self.Close()

    def _cancel(self, s, e):
        self.DialogResult = False
        self.Close()


# ═══════════════════════════════════════════════════
# ENTRY
# ═══════════════════════════════════════════════════
def main():
    fw = FilterWindow()
    if not fw.ShowDialog():
        return

    selected = fw.selected_elements()
    if not selected:
        forms.alert(u"Hech narsa tanlanmadi (sistema/diametr mosligi yo'q).", exitscript=True)

    # filtrlangan elementlarni Revit'da tanlaymiz
    set_revit_selection(uidoc, selected)

    system_types = get_all_piping_system_types(doc)
    insul_types = get_pipe_insulation_types(doc)

    aw = ActionWindow(selected, system_types, insul_types)
    if not aw.ShowDialog():
        return   # tanlov Revit'da qoladi, hech narsa o'zgarmaydi

    # ═══ TAB: EKSPORT ═══
    if aw.tab == TAB_EXPORT:
        field_keys = aw.export_field_keys()
        rows = build_export_rows(doc, selected)
        lines = []

        if bool(aw.chkWriteParams.IsChecked):
            param_keys = [EXPORT_PARAM_KEY[k] for k in field_keys]
            try:
                bound_new, already = pm_params.ensure_params(doc, doc.Application, param_keys)
                written, skipped = pm_params.write_values(doc, rows, param_keys)
                lines.append(u"Revit parametrlari:")
                lines.append(u"  Bog'landi (yangi): {}, mavjud: {}".format(bound_new, already))
                lines.append(u"  Yozilgan qiymatlar: {}, o'tkazildi: {}".format(written, skipped))
            except Exception as ex:
                lines.append(u"Parametr xatosi (bekor qilindi): {}".format(ex))

        if bool(aw.chkExportCsv.IsChecked):
            try:
                path = write_pipe_export(rows, field_keys)
                lines.append(u"CSV: {}".format(path))
            except Exception as ex:
                lines.append(u"CSV xato: {}".format(ex))

        forms.alert(u"Eksport yakunlandi.\n{} ta element.\n\n{}".format(
            len(selected), u"\n".join(lines) if lines else u"—"))
        return

    # ═══ TAB: TAHLIL ═══
    if aw.tab == TAB_ANALYZE:
        idx = aw.analyze_index
        if idx == 1:
            probs, summary = pm_analyze.check_unconnected(doc, selected)
        elif idx == 2:
            probs, summary = pm_analyze.check_warmfloor_elevation(doc, selected)
        else:
            probs, summary = pm_analyze.check_system_mismatch(doc, selected)

        prob_els = [p[0] for p in probs]
        if prob_els:
            set_revit_selection(uidoc, prob_els)
            forms.alert(u"{}\n\nMuammoli {} ta truba Revitda tanlandi.".format(
                summary, len(prob_els)))
        else:
            forms.alert(u"{}\n\nMuammo topilmadi ✓".format(summary))
        return

    # --- faqat tanlash ---
    if aw.action == ACT_SELECT:
        forms.alert(u"{} ta element tanlandi.".format(len(selected)))
        return

    # --- sistemani almashtirish ---
    if aw.action == ACT_SYSTEM:
        target = aw.target_type()
        rows = aw._preview_rows
        changed, final_rows = apply_system_change(selected, target, rows)

        report_line = u""
        if bool(aw.chkCsv.IsChecked):
            try:
                path = write_csv_report(final_rows)
                report_line = u"\nCSV hisobot: {}".format(path)
            except Exception as ex:
                report_line = u"\nCSV xato: {}".format(ex)

        forms.alert(u"Yakunlandi.\nTanlangan: {}\nO'zgargan: {}{}".format(
            len(selected), changed, report_line))
        return

    # --- izolyatsiya qo'shish ---
    if aw.action == ACT_INSULATE:
        insul = aw.insul_type()
        thick_ft = mm_to_ft(aw.thickness_mm())
        replace = bool(aw.chkReplace.IsChecked)
        added, replaced, skipped, failed = add_insulation(
            doc, selected, insul.Id, thick_ft, replace)
        forms.alert(
            u"Izolyatsiya yakunlandi.\n"
            u"Qo'shildi: {}\nAlmashtirildi: {}\nO'tkazildi: {}\nXato/qo'llab-quvvatlamaydi: {}".format(
                added, replaced, skipped, failed))
        return


if __name__ == "__main__":
    main()
