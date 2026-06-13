# -*- coding: utf-8 -*-
u"""ADSK_Наименование = «<база> ⌀<OD1 пресс, мм> × <DN резьба, дюйм>″».

ТОЛЬКО для пресс-адаптера IVAR MP5608 (Straight male fitting):
  - OD1  — диаметр ПРЕСС-стороны (мм),
  - DN   — номинал РЕЗЬБОВОЙ стороны (мм), переводится в дюймы (DN20 → 3/4″).
База имени («Пресс Адаптер») запрашивается в окне (с подстановкой из существующего
ADSK_Наименование). Идемпотентно: старый «⌀…» суффикс срезается перед перезаписью.

Все экземпляры семейства MP5608 во всей модели обрабатываются в ОДНОЙ транзакции.
"""
__title__ = u"Имя по\nразмеру"
__author__ = u"Zenit"

import re
from Autodesk.Revit.DB import (
    FilteredElementCollector, BuiltInCategory, Transaction,
    StorageType, UnitUtils, FamilyInstance
)
from pyrevit import revit, forms, script

doc = revit.doc

NAME_PARAM = u"ADSK_Наименование"
CATEGORY = BuiltInCategory.OST_PipeAccessory   # «Арматура трубопроводов»
FAMILY_KEY = u"MP5608"                          # только это семейство

# DN (мм) -> резьба в дюймах (стандарт G-резьбы)
DN_TO_INCH = {
    6: u"1/8″", 8: u"1/4″", 10: u"3/8″", 15: u"1/2″",
    20: u"3/4″", 25: u"1″", 32: u"1 1/4″", 40: u"1 1/2″",
    50: u"2″", 65: u"2 1/2″", 80: u"3″", 100: u"4″",
}

# срезает хвост «⌀20 × 3/4″» / «⌀25-⌀20» и т.п., оставляя базовое имя
SUFFIX_RE = re.compile(u"\\s*[⌀Øф].*$", re.UNICODE)

# --- мм <-> внутренние (футы) ---
try:
    from Autodesk.Revit.DB import UnitTypeId
    def int2mm(v): return UnitUtils.ConvertFromInternalUnits(float(v), UnitTypeId.Millimeters)
except Exception:
    from Autodesk.Revit.DB import DisplayUnitType
    def int2mm(v): return UnitUtils.ConvertFromInternalUnits(float(v), DisplayUnitType.DUT_MILLIMETERS)


def len_mm(param):
    u"""Значение length-параметра в мм (int) либо None."""
    if param is None or not param.HasValue:
        return None
    try:
        if param.StorageType == StorageType.Double:
            return int(round(int2mm(param.AsDouble())))
        if param.StorageType == StorageType.Integer:
            return int(param.AsInteger())
        s = (param.AsString() or u"").strip()
        if not s:
            return None
        return int(round(float(re.findall(u"[-+]?\\d+(?:[\\.,]\\d+)?", s)[0].replace(u",", u"."))))
    except Exception:
        return None


def size_suffix(el):
    u"""«⌀25 × 3/4″» из OD1 (пресс, мм) и DN (резьба → дюйм). None если данных нет."""
    od = len_mm(el.LookupParameter(u"OD1"))
    dn = len_mm(el.LookupParameter(u"DN"))
    inch = DN_TO_INCH.get(dn) if dn is not None else None
    if od is None or inch is None:
        return None
    return u"⌀%d × %s" % (od, inch)


def is_mp5608(el):
    try:
        return FAMILY_KEY.lower() in el.Symbol.Family.Name.lower()
    except Exception:
        return False


def collect_mp5608():
    u"""Все экземпляры семейства MP5608 в модели."""
    col = FilteredElementCollector(doc).OfCategory(CATEGORY) \
        .WhereElementIsNotElementType().OfClass(FamilyInstance).ToElements()
    return [e for e in col if is_mp5608(e)]


def default_base(targets):
    u"""Базовое имя из первого непустого ADSK_Наименование (без размерного суффикса)."""
    for e in targets:
        p = e.LookupParameter(NAME_PARAM)
        if p is not None and p.StorageType == StorageType.String:
            v = (p.AsString() or u"").strip()
            if v:
                return SUFFIX_RE.sub(u"", v).strip()
    return u"Пресс Адаптер"


class PressNameWindow(forms.WPFWindow):
    def __init__(self, targets):
        forms.WPFWindow.__init__(self, script.get_bundle_file("ui.xaml"))
        self.targets = targets
        self.result_base = None

        self.found_text.Text = u"Семейство MP5608 — экземпляров: %d" % len(targets)
        self.base_name.Text = default_base(targets)

        self.headerBar.MouseLeftButtonDown += self._drag
        self.btnClose.Click += self._cancel
        self.btnCancel.Click += self._cancel
        self.btnOk.Click += self._ok
        self.base_name.TextChanged += self._refresh
        self._refresh(None, None)

    def _drag(self, sender, args):
        try:
            self.DragMove()
        except Exception:
            pass

    def _refresh(self, sender, args):
        base = (self.base_name.Text or u"").strip()
        # уникальные суффиксы для предпросмотра
        seen, examples, n_nosize = [], [], 0
        for e in self.targets:
            suf = size_suffix(e)
            if suf is None:
                n_nosize += 1
                continue
            if suf not in seen:
                seen.append(suf)
                examples.append(u"%s %s" % (base, suf) if base else suf)
        lines = examples[:6]
        if len(examples) > 6:
            lines.append(u"… ещё %d вариантов" % (len(examples) - 6))
        if n_nosize:
            lines.append(u"⚠ без OD1/DN (пропустятся): %d" % n_nosize)
        self.preview_text.Text = u"\n".join(lines) if lines else u"—"

    def _cancel(self, sender, args):
        self.result_base = None
        self.Close()

    def _ok(self, sender, args):
        base = (self.base_name.Text or u"").strip()
        if not base:
            forms.alert(u"Базовое имя пустое.", title=u"Имя по размеру")
            return
        self.result_base = base
        self.Close()


def main():
    targets = collect_mp5608()
    if not targets:
        forms.alert(u"В модели нет экземпляров семейства MP5608\n"
                    u"(категория «Арматура трубопроводов»).",
                    title=u"Имя по размеру")
        return

    win = PressNameWindow(targets)
    win.ShowDialog()
    base = win.result_base
    if not base:
        return

    n_set = n_nosize = n_noparam = 0
    t = Transaction(doc, u"ADSK_Наименование = имя + размер")
    t.Start()
    try:
        for e in targets:
            suf = size_suffix(e)
            if suf is None:
                n_nosize += 1
                continue
            p = e.LookupParameter(NAME_PARAM)
            if p is None or p.IsReadOnly or p.StorageType != StorageType.String:
                n_noparam += 1
                continue
            p.Set(u"%s %s" % (base, suf))
            n_set += 1
        t.Commit()
    except Exception as ex:
        t.RollBack()
        forms.alert(u"Ошибка — изменения отменены:\n%s" % ex,
                    title=u"Имя по размеру", warn_icon=True)
        return

    lines = [u"Записано ADSK_Наименование: %d" % n_set]
    if n_nosize:
        lines.append(u"Пропущено (нет OD1/DN или DN не в таблице): %d" % n_nosize)
    if n_noparam:
        lines.append(u"Пропущено (нет параметра/только чтение): %d" % n_noparam)
    forms.alert(u"\n".join(lines), title=u"Имя по размеру — готово", ok=True)


main()
