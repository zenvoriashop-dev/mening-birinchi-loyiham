# -*- coding: utf-8 -*-
"""Pipe Master — Tahlil moduli (faqat OQUVCHI, modelni o'zgartirmaydi).

Uch tekshiruv:
  1) check_system_mismatch  — ulangan qo'shnisi BOSHQA sistemada bo'lgan trubalar.
  2) check_unconnected      — uchi ulanmagan (ochiq) trubalar.
  3) check_warmfloor_elevation — issiq pol: izolyatsiyali (kelish) qismi
     izolyatsiyasiz konturidan «Нижняя отметка» bo'yicha PASTROQDA bo'lishi kerak.
Har biri (problems, summary) qaytaradi; problems = [(element, sabab_str), ...].
"""
from pyrevit import DB
from system_resolver import get_pipe_system_type_id, get_system_name


# --- birlik: internal (ft) -> mm ---
try:
    from Autodesk.Revit.DB import UnitTypeId as _UTI

    def _int2mm(v):
        return DB.UnitUtils.ConvertFromInternalUnits(v, _UTI.Millimeters)
except ImportError:
    from Autodesk.Revit.DB import DisplayUnitType as _DUT

    def _int2mm(v):
        return DB.UnitUtils.ConvertFromInternalUnits(v, _DUT.DUT_MILLIMETERS)


_PIPE_BIC = []
for _n in ("OST_PipeCurves", "OST_FlexPipeCurves"):
    _c = getattr(DB.BuiltInCategory, _n, None)
    if _c is not None:
        _PIPE_BIC.append(int(_c))


def _is_pipe(el):
    try:
        return el.Category.Id.IntegerValue in _PIPE_BIC
    except Exception:
        return False


def _connectors(el):
    """Element konnektorlari (truba yoki fiting/armatura)."""
    cm = None
    try:
        cm = el.ConnectorManager
    except Exception:
        cm = None
    if cm is None:
        try:
            cm = el.MEPModel.ConnectorManager
        except Exception:
            cm = None
    if cm is None:
        return []
    try:
        return [c for c in cm.Connectors]
    except Exception:
        return []


def _sysname(doc, el):
    return get_system_name(doc, get_pipe_system_type_id(el))


def _defined(name):
    return bool(name) and not name.startswith(u"<")


# ════════════════════════════════════════════════
# 1) Sistema mos kelmasligi
# ════════════════════════════════════════════════
def check_system_mismatch(doc, elements):
    problems = []
    seen = set()
    for el in elements:
        s_el = _sysname(doc, el)
        if not _defined(s_el):
            continue
        for conn in _connectors(el):
            try:
                if not conn.IsConnected:
                    continue
            except Exception:
                continue
            hit = False
            try:
                refs = conn.AllRefs
            except Exception:
                refs = []
            for ref in refs:
                owner = None
                try:
                    owner = ref.Owner
                except Exception:
                    owner = None
                if owner is None or owner.Id == el.Id:
                    continue
                s_n = _sysname(doc, owner)
                if _defined(s_n) and s_n != s_el:
                    key = el.Id.IntegerValue
                    if key not in seen:
                        seen.add(key)
                        problems.append((el, u"{}  ↔  {}".format(s_el, s_n)))
                    hit = True
                    break
            if hit:
                break
    summary = u"Tekshirildi: {} ta. Sistema mos kelmasligi: {} ta.".format(
        len(elements), len(problems))
    return problems, summary


# ════════════════════════════════════════════════
# 2) Ulanmagan trubalar (ochiq uch)
# ════════════════════════════════════════════════
def check_unconnected(doc, elements):
    problems = []
    n_pipes = 0
    for el in elements:
        if not _is_pipe(el):
            continue
        n_pipes += 1
        open_ends = 0
        for conn in _connectors(el):
            try:
                if conn.ConnectorType != DB.ConnectorType.End:
                    continue
                if not conn.IsConnected:
                    open_ends += 1
            except Exception:
                pass
        if open_ends:
            problems.append((el, u"ochiq uch: {} ta".format(open_ends)))
    summary = u"Tekshirilgan truba: {} ta. Ulanmagan uchi bor: {} ta.".format(
        n_pipes, len(problems))
    return problems, summary


# ════════════════════════════════════════════════
# 3) Issiq pol balandligi (izolyatsiyali qism pastda)
# ════════════════════════════════════════════════
def _bottom_elev_mm(el):
    """«Нижняя отметка» (truba pastki chizig'i) -> mm yoki None."""
    for nm in (u"Нижняя отметка",
               u"Отметка низа"):
        try:
            p = el.LookupParameter(nm)
            if p is not None and p.StorageType == DB.StorageType.Double:
                return _int2mm(p.AsDouble())
        except Exception:
            pass
    for bipn in ("RBS_PIPE_BOTTOM_ELEVATION", "RBS_PIPE_INVERT_ELEVATION"):
        bip = getattr(DB.BuiltInParameter, bipn, None)
        if bip is None:
            continue
        try:
            p = el.get_Parameter(bip)
            if p is not None:
                return _int2mm(p.AsDouble())
        except Exception:
            pass
    return None


def check_warmfloor_elevation(doc, elements):
    from insulation import get_insulation_info
    insulated = []   # (el, bottom_mm) — kelish (izolyatsiyali)
    plain = []       # (el, bottom_mm) — issiq pol konturi (izolyatsiyasiz)
    for el in elements:
        if not _is_pipe(el):
            continue
        be = _bottom_elev_mm(el)
        if be is None:
            continue
        if get_insulation_info(doc, el):
            insulated.append((el, be))
        else:
            plain.append((el, be))

    if not insulated:
        return [], u"Izolyatsiyali truba topilmadi — tekshiruv uchun ma'lumot yo'q."
    if not plain:
        return [], (u"Izolyatsiyasiz (issiq pol konturi) truba topilmadi — "
                    u"solishtirish darajasi aniqlanmadi.")

    wf_ref = min(be for _, be in plain)   # issiq pol eng past nuqtasi
    tol = 1.0
    problems = []
    for el, be in insulated:
        if be >= wf_ref - tol:
            problems.append((el, u"низ {:.0f}mm ≥ пол {:.0f}mm".format(be, wf_ref)))

    summary = (u"Issiq pol darajasi (eng past): {:.0f}mm.\n"
               u"Izolyatsiyali (kelish): {} ta. Pastga tushmagan: {} ta.").format(
        wf_ref, len(insulated), len(problems))
    return problems, summary
