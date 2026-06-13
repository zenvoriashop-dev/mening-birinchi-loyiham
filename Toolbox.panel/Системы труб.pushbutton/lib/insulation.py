# -*- coding: utf-8 -*-
"""Pipe Master — izolyatsiya moduli.
Truba (va imkon bo'lsa fiting) ustiga PipeInsulation qo'shadi yoki almashtiradi.
Bitta Transaction = bitta Ctrl+Z.
"""
from pyrevit import DB, revit

Plumbing = DB.Plumbing


# --- birlik: mm -> internal (ft) ---
try:
    from Autodesk.Revit.DB import UnitTypeId

    def mm_to_ft(v):
        return DB.UnitUtils.ConvertToInternalUnits(v, UnitTypeId.Millimeters)
except ImportError:
    from Autodesk.Revit.DB import DisplayUnitType

    def mm_to_ft(v):
        return DB.UnitUtils.ConvertToInternalUnits(v, DisplayUnitType.DUT_MILLIMETERS)


def get_pipe_insulation_types(doc):
    """Loyihadagi barcha PipeInsulationType lar."""
    return list(
        DB.FilteredElementCollector(doc)
        .OfClass(Plumbing.PipeInsulationType)
        .ToElements()
    )


# --- birlik: internal (ft) -> mm (eksport uchun) ---
try:
    from Autodesk.Revit.DB import UnitTypeId as _UTI

    def _ft_to_mm(v):
        return DB.UnitUtils.ConvertFromInternalUnits(v, _UTI.Millimeters)
except ImportError:
    from Autodesk.Revit.DB import DisplayUnitType as _DUT

    def _ft_to_mm(v):
        return DB.UnitUtils.ConvertFromInternalUnits(v, _DUT.DUT_MILLIMETERS)


def _ins_name(el):
    """Element nomini ishonchli oladi (IronPython Name xatosidan himoyalangan)."""
    try:
        nm = DB.Element.Name.GetValue(el)
        if nm:
            return nm
    except Exception:
        pass
    try:
        return el.Name
    except Exception:
        return u""


def get_insulation_info(doc, el):
    """Element ustidagi izolyatsiya ma'lumoti: "<tur> <qalinlik>mm" yoki "".
    Bir nechta izolyatsiya bo'lsa, birinchisi olinadi."""
    try:
        ids = Plumbing.PipeInsulation.GetInsulationIds(doc, el.Id)
    except Exception:
        return u""
    for iid in ids:
        ins = doc.GetElement(iid)
        if ins is None:
            continue
        # tur nomi
        tname = u""
        try:
            tname = _ins_name(doc.GetElement(ins.GetTypeId()))
        except Exception:
            tname = u""
        if not tname:
            tname = _ins_name(ins)
        # qalinlik (mm)
        thick = 0
        try:
            thick = int(round(_ft_to_mm(ins.Thickness)))
        except Exception:
            thick = 0
        if thick:
            return u"{} {}mm".format(tname, thick).strip()
        return tname.strip()
    return u""


def _existing_ids(doc, el):
    """Element ustidagi mavjud izolyatsiya id'lari (ro'yxat)."""
    try:
        ids = Plumbing.PipeInsulation.GetInsulationIds(doc, el.Id)
        return [i for i in ids]
    except Exception:
        return []


def preview_insulation(doc, elements, replace):
    """(to_add, existing) — qo'shiladigan va allaqachon izolyatsiyali sonlar.
    replace=True bo'lsa amaliy o'zgaradiganlar = to_add + existing."""
    to_add = 0
    existing = 0
    for el in elements:
        if _existing_ids(doc, el):
            existing += 1
        else:
            to_add += 1
    return to_add, existing


def add_insulation(doc, elements, type_id, thickness_ft, replace):
    """Izolyatsiyani qo'shadi/almashtiradi.
    Qaytaradi: (added, replaced, skipped, failed).
      added    — yangi qo'shilgan (avval izolyatsiyasiz);
      replaced — mavjudi o'chirilib qayta qo'yilgan (replace=True);
      skipped  — mavjud izolyatsiyali, replace=False -> tegilmadi;
      failed   — Create xato berdi (masalan fiting qo'llab-quvvatlamadi).
    """
    added = replaced = skipped = failed = 0
    with revit.Transaction(u"Pipe Master: izolyatsiya"):
        for el in elements:
            exist = _existing_ids(doc, el)
            if exist:
                if not replace:
                    skipped += 1
                    continue
                # eskisini o'chiramiz
                for iid in exist:
                    try:
                        doc.Delete(iid)
                    except Exception:
                        pass
                try:
                    Plumbing.PipeInsulation.Create(doc, el.Id, type_id, thickness_ft)
                    replaced += 1
                except Exception:
                    failed += 1
            else:
                try:
                    Plumbing.PipeInsulation.Create(doc, el.Id, type_id, thickness_ft)
                    added += 1
                except Exception:
                    failed += 1
    return added, replaced, skipped, failed
