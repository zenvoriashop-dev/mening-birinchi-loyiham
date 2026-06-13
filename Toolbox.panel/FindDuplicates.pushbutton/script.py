# -*- coding: utf-8 -*-
"""
Dublikat topish — ustma-ust turgan elementlarni topadi.
Mezon: bir xil Tip + bir joyda (joylashuv markazlari dopusk ichida mos).
Amal: faqat ortiqcha nusxalarni Revit'da TANLAYDI va hisobot beradi (hech narsa o'chirmaydi).
Doira: butun model / joriy ko'rinish / oldindan tanlangan.
pyRevit IronPython 2.7. Modal oyna (ShowDialog) — Revit API konteksti ichida ishlaydi.
"""
import clr

clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from System.Collections.Generic import List

from pyrevit import revit, DB, forms
from Autodesk.Revit.UI import (TaskDialog, TaskDialogCommonButtons,
                               TaskDialogResult)

MM = 304.8  # 1 ft = 304.8 mm


# ═══════════════════════════════════════════════════
# GEOMETRIYA KALITI
# ═══════════════════════════════════════════════════
def _rmm(x, tol_mm):
    """Koordinatani (ft) dopusk panjarasiga yaxlitlaydi -> butun (mm/dopusk)."""
    step = tol_mm if tol_mm > 0.0 else 1.0
    return int(round((x * MM) / step))


def geom_key(el, tol_mm):
    """Element joylashuvi uchun yaxlitlangan kalit.
    LocationPoint -> nuqta; LocationCurve -> ikki uchi (yo'nalishdan qat'i nazar);
    aks holda -> bounding-box markazi. Topolmasa None."""
    try:
        loc = el.Location
    except:
        loc = None
    try:
        if isinstance(loc, DB.LocationPoint):
            p = loc.Point
            return ('P', _rmm(p.X, tol_mm), _rmm(p.Y, tol_mm), _rmm(p.Z, tol_mm))
        if isinstance(loc, DB.LocationCurve):
            c = loc.Curve
            a = c.GetEndPoint(0)
            b = c.GetEndPoint(1)
            ka = (_rmm(a.X, tol_mm), _rmm(a.Y, tol_mm), _rmm(a.Z, tol_mm))
            kb = (_rmm(b.X, tol_mm), _rmm(b.Y, tol_mm), _rmm(b.Z, tol_mm))
            lo, hi = (ka, kb) if ka <= kb else (kb, ka)
            return ('C', lo, hi)
    except:
        pass
    try:
        bb = el.get_BoundingBox(None)
        if bb is not None:
            c = (bb.Min + bb.Max).Multiply(0.5)
            return ('B', _rmm(c.X, tol_mm), _rmm(c.Y, tol_mm), _rmm(c.Z, tol_mm))
    except:
        pass
    return None


def _classes(names):
    """Mavjud bo'lgan DB klasslaridan tuple yasaydi (versiyaga chidamli)."""
    out = []
    for n in names:
        c = getattr(DB, n, None)
        if c is not None:
            out.append(c)
    return tuple(out)


def _bic_set(names):
    """Mavjud BuiltInCategory'lardan int to'plam yasaydi."""
    s = set()
    for n in names:
        try:
            s.add(int(getattr(DB.BuiltInCategory, n)))
        except:
            pass
    return s


# Dublikat emasligi aniq — chiqarib tashlanadigan KLASSLAR
# (chiziq/eskiz, ko'rinish/varaq, impost/panel, izolyatsiya, datum nuqtalari, guruh, annotatsiya...)
EXCLUDE_CLS = _classes([
    'CurveElement',        # ModelLine, DetailLine, Sketch egri chiziqlari («Линии», «Эскиз»)
    'View',                # ko'rinishlar va VARAQLAR («Листы» — ViewSheet : View)
    'Mullion',             # vitraj impostlari («Импосты витража»)
    'Panel',               # vitraj panellari
    'InsulationLiningBase',# quvur/vozduxovod izolyatsiyasi
    'BasePoint',           # loyiha bazaviy / s'yomka nuqtasi
    'InternalOrigin',      # ichki boshlanish (2021+)
    'Group',               # guruhlar
    'Dimension', 'TextNote', 'IndependentTag', 'SpatialElement',
    'ReferencePlane', 'Sketch', 'SketchPlane', 'ElementType',
])

# Qo'shimcha qora ro'yxat — kategoriya bo'yicha
EXCLUDE_BIC = _bic_set([
    'OST_Sheets', 'OST_ProjectBasePoint', 'OST_SharedBasePoint', 'OST_SiteProperty',
    'OST_Cameras', 'OST_CurtainWallMullions', 'OST_CurtainWallPanels',
    'OST_CurtainGridsWall', 'OST_CurtainGrids',
    'OST_PipeInsulations', 'OST_DuctInsulations',
    'OST_DetailComponents', 'OST_Lines', 'OST_SketchLines',
    'OST_Constraints', 'OST_Grids', 'OST_Levels', 'OST_RvtLinks',
])


def is_model_element(el):
    """Haqiqiy, mustaqil joylashtirilgan model elementimi?
    Chiziq/eskiz, varaq, impost, izolyatsiya, datum, nested qismlar — RAD etiladi."""
    try:
        if isinstance(el, EXCLUDE_CLS):
            return False
    except:
        pass
    # view-specific (annotatsiya/detal) — model emas
    try:
        if el.ViewSpecific:
            return False
    except:
        pass
    # boshqa oilaga ichki joylashgan (nested) — host bilan ustma-ust tushadi, soxta
    try:
        if isinstance(el, DB.FamilyInstance) and el.SuperComponent is not None:
            return False
    except:
        pass
    try:
        cat = el.Category
        if cat is None:
            return False
        if cat.CategoryType != DB.CategoryType.Model:
            return False
        if cat.Id.IntegerValue in EXCLUDE_BIC:
            return False
    except:
        return False
    return True


# ═══════════════════════════════════════════════════
# WINDOW
# ═══════════════════════════════════════════════════
class FindDupWindow(forms.WPFWindow):
    def __init__(self, xaml_file):
        forms.WPFWindow.__init__(self, xaml_file)
        self._extra_ids = None      # o'chiriladigan/tanlanadigan yangi nusxalar
        self._all_dup_ids = None    # dublikat guruhlardagi BARCHA a'zolar (isolate uchun)
        self.btnFind.Click += self._on_find
        self.btnClose.Click += self._on_close
        self.btnShow.Click += self._on_show
        self.btnDelete.Click += self._on_delete
        try:
            self.btnShow.IsEnabled = False
            self.btnDelete.IsEnabled = False
        except:
            pass
        try:
            self.headerBar.MouseLeftButtonDown += self._on_drag
        except:
            pass
        # oyna ochilishida tanlanган son
        try:
            n = revit.uidoc.Selection.GetElementIds().Count
            self.txtStatus.Text = u"Tayyor. Oldindan tanlangan: {} ta element.".format(n)
        except:
            pass

    # ---- doira bo'yicha elementlar ----
    def _collect(self, doc, uidoc):
        if self.rbModel.IsChecked:
            return list(DB.FilteredElementCollector(doc)
                        .WhereElementIsNotElementType().ToElements())
        if self.rbView.IsChecked:
            return list(DB.FilteredElementCollector(doc, doc.ActiveView.Id)
                        .WhereElementIsNotElementType().ToElements())
        # oldindan tanlangan
        return [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]

    def _on_find(self, s, e):
        doc = revit.doc
        uidoc = revit.uidoc
        # yangi qidiruv — eski natija va tugmalarni tozalaymiz
        self._extra_ids = None
        self._all_dup_ids = None
        try:
            self.btnShow.IsEnabled = False
            self.btnDelete.IsEnabled = False
        except:
            pass
        try:
            tol = float(self.txtTol.Text)
        except:
            tol = 1.0
        if tol <= 0:
            tol = 1.0

        try:
            els = self._collect(doc, uidoc)
        except Exception as ex:
            self.txtStatus.Text = u"Xato: " + str(ex)
            return

        if not els:
            self.txtStatus.Text = u"Tekshirish uchun element topilmadi (doirani tekshiring)."
            return

        # guruhlash: (TypeId, geom_key)
        groups = {}
        for el in els:
            if not is_model_element(el):
                continue
            gk = geom_key(el, tol)
            if gk is None:
                continue
            try:
                tid = el.GetTypeId().IntegerValue
            except:
                tid = -1
            key = (tid, gk)
            groups.setdefault(key, []).append(el)

        # dublikatli guruhlar -> ortiqcha nusxalar (har guruhdan 1 tasini qoldiramiz)
        extra_ids = List[DB.ElementId]()
        all_dup_ids = List[DB.ElementId]()
        dup_groups = 0
        total_extra = 0
        by_cat = {}
        for key, members in groups.items():
            if len(members) < 2:
                continue
            dup_groups += 1
            # ElementId qo'yilish tartibida o'sadi: kichik Id = eski, katta Id = yangi.
            # Eng ESKISINI qoldiramiz, YANGIROQlarini (keyin qo'yilgan) tanlaymiz.
            members = sorted(members, key=lambda x: x.Id.IntegerValue)
            for el in members:
                all_dup_ids.Add(el.Id)   # kept + extra — isolate uchun butun to'plam
            extras = members[1:]
            total_extra += len(extras)
            for el in extras:
                extra_ids.Add(el.Id)
                try:
                    cn = el.Category.Name
                except:
                    cn = u"?"
                by_cat[cn] = by_cat.get(cn, 0) + 1

        if dup_groups == 0:
            try:
                uidoc.Selection.SetElementIds(List[DB.ElementId]())
            except:
                pass
            self.txtStatus.Text = u"Dublikat topilmadi. ({} ta element tekshirildi)".format(len(els))
            return

        # ortiqcha nusxalarni tanlaymiz
        try:
            uidoc.Selection.SetElementIds(extra_ids)
        except Exception as ex:
            self.txtStatus.Text = u"Tanlashda xato: " + str(ex)
            return

        # natijani saqlaymiz va amal tugmalarini yoqamiz
        self._extra_ids = extra_ids
        self._all_dup_ids = all_dup_ids
        try:
            self.btnShow.IsEnabled = True
            self.btnDelete.IsEnabled = True
        except:
            pass

        self.txtStatus.Text = (u"{} ta dublikat guruh topildi. "
                               u"{} ta ortiqcha nusxa Revit'da tanlandi.".format(dup_groups, total_extra))

        # batafsil hisobot
        lines = [u"Dublikat topildi (bir xil tip + bir joy):",
                 u"",
                 u"  Guruhlar soni: {}".format(dup_groups),
                 u"  Ortiqcha nusxalar (tanlandi): {}".format(total_extra),
                 u""]
        lines.append(u"Kategoriya bo'yicha ortiqcha nusxalar:")
        for cn in sorted(by_cat.keys(), key=lambda k: -by_cat[k]):
            lines.append(u"  • {} — {} ta".format(cn, by_cat[cn]))
        lines.append(u"")
        lines.append(u"Har guruhda ENG ESKISI qoldirildi, YANGIROQ (keyin qo'yilgan) nusxalar tanlandi.")
        lines.append(u"Tekshirib, kerak bo'lsa o'zingiz O'CHIRING (Delete).")
        try:
            TaskDialog.Show("Dublikat topish", u"\n".join(lines))
        except:
            pass

    # ---- KO'RSATISH (vaqtincha ajratish) ----
    def _on_show(self, s, e):
        if not self._all_dup_ids or self._all_dup_ids.Count == 0:
            self.txtStatus.Text = u"Avval 'Dublikatlarni topish' bosing."
            return
        doc = revit.doc
        uidoc = revit.uidoc
        view = doc.ActiveView
        try:
            # vaqtincha ajratish — barcha dublikatlar (kept + extra) ko'rinadi
            t = DB.Transaction(doc, "Dublikat - Isolate")
            t.Start()
            try:
                view.IsolateElementsTemporary(self._all_dup_ids)
                t.Commit()
            except:
                t.RollBack()
                raise
            # tanlovni o'chiriladigan (yangi) nusxalarda qoldiramiz
            try:
                uidoc.Selection.SetElementIds(self._extra_ids)
            except:
                pass
            try:
                uidoc.RefreshActiveView()
            except:
                pass
            self.txtStatus.Text = (u"{} ta dublikat ajratildi (qoladigan + o'chiriladigan "
                                   u"ko'rinmoqda). Qaytarish: Revit pastki paneli -> "
                                   u"'Reset Temporary Hide/Isolate'."
                                   .format(self._all_dup_ids.Count))
        except Exception as ex:
            self.txtStatus.Text = u"Ajratishda xato: " + str(ex)

    # ---- ORTIQCHALARNI O'CHIRISH ----
    def _on_delete(self, s, e):
        if not self._extra_ids or self._extra_ids.Count == 0:
            self.txtStatus.Text = u"O'chiriladigan ortiqcha nusxa yo'q. Avval 'topish'."
            return
        n = self._extra_ids.Count
        td = TaskDialog("Ortiqchalarni o'chirish")
        td.MainInstruction = u"{} ta ortiqcha nusxa o'chirilsinmi?".format(n)
        td.MainContent = (u"Har dublikat guruhda ENG ESKI nusxa qoladi, "
                          u"keyin qo'yilganlari o'chiriladi. "
                          u"Bitta Ctrl+Z bilan qaytariladi.")
        td.CommonButtons = TaskDialogCommonButtons.Yes | TaskDialogCommonButtons.No
        td.DefaultButton = TaskDialogResult.No
        try:
            res = td.Show()
        except:
            res = TaskDialogResult.No
        if res != TaskDialogResult.Yes:
            self.txtStatus.Text = u"O'chirish bekor qilindi."
            return
        doc = revit.doc
        try:
            t = DB.Transaction(doc, "Dublikat - Ortiqchalarni o'chir")
            t.Start()
            try:
                doc.Delete(self._extra_ids)   # bitta Transaction = bitta Ctrl+Z
                t.Commit()
            except:
                t.RollBack()
                raise
            self.txtStatus.Text = u"{} ta ortiqcha nusxa o'chirildi. (Ctrl+Z bilan qaytadi)".format(n)
            # holatni tozalaymiz
            self._extra_ids = None
            self._all_dup_ids = None
            try:
                self.btnDelete.IsEnabled = False
                self.btnShow.IsEnabled = False
            except:
                pass
        except Exception as ex:
            self.txtStatus.Text = u"O'chirishda xato: " + str(ex)

    def _on_drag(self, s, e):
        try:
            self.DragMove()
        except:
            pass

    def _on_close(self, s, e):
        self.Close()


# ═══════════════════════════════════════════════════
# ENTRY
# ═══════════════════════════════════════════════════
def main():
    from pyrevit import script
    xaml = script.get_bundle_file('ui.xaml')
    FindDupWindow(xaml).ShowDialog()


if __name__ == '__main__':
    main()
