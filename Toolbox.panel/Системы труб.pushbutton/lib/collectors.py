# -*- coding: utf-8 -*-
from pyrevit import DB
from system_resolver import get_pipe_system_type_id, get_system_name

# Asosiy truba kategoriyalari (qattiq + egiluvchan)
PIPE_CATS = ["OST_PipeCurves", "OST_FlexPipeCurves"]
# Ixtiyoriy qo'shiladigan: fitinglar va armatura
FITTING_CATS = ["OST_PipeFitting", "OST_PipeAccessory"]

# Kategoriya kalitlari -> BuiltInCategory nomlari (filtrning kategoriya o'lchami)
CAT_BICS = {
    "pipe":      ["OST_PipeCurves", "OST_FlexPipeCurves"],
    "fitting":   ["OST_PipeFitting"],
    "accessory": ["OST_PipeAccessory"],
    "equipment": ["OST_MechanicalEquipment"],
}
# Ko'rinish uchun ruscha yorliqlar va sobit tartib
CAT_LABELS = {
    "pipe":      u"Трубы",
    "fitting":   u"Фитинги",
    "accessory": u"Армарура",
    "equipment": u"Оборудование",
}
CAT_ORDER = ["pipe", "fitting", "accessory", "equipment"]

# BuiltInCategory int -> kategoriya kaliti (tez izlash uchun)
_BIC_INT_TO_CAT = {}
for _k, _names in CAT_BICS.items():
    for _n in _names:
        _bic = getattr(DB.BuiltInCategory, _n, None)
        if _bic is not None:
            _BIC_INT_TO_CAT[int(_bic)] = _k


def elem_cat(el):
    """Element kategoriyasi kaliti: 'pipe'/'fitting'/'accessory'/'equipment' yoki None."""
    try:
        return _BIC_INT_TO_CAT.get(el.Category.Id.IntegerValue)
    except Exception:
        return None


def pipe_type_name(doc, el):
    """Truba tipi (PipeType/FlexPipeType) nomi. FAQAT pipe uchun chaqiriladi."""
    try:
        tel = doc.GetElement(el.GetTypeId())
        if tel is not None:
            try:
                nm = DB.Element.Name.GetValue(tel)
                if nm:
                    return nm
            except Exception:
                pass
            try:
                if tel.Name:
                    return tel.Name
            except Exception:
                pass
    except Exception:
        pass
    return u"<Без типа>"


def _all_cat_names():
    out = []
    for _k in CAT_ORDER:
        out.extend(CAT_BICS[_k])
    return out


# --- birlik: internal (ft) -> mm ---
try:
    from Autodesk.Revit.DB import UnitTypeId

    def _int2mm(v):
        return DB.UnitUtils.ConvertFromInternalUnits(v, UnitTypeId.Millimeters)
except ImportError:
    from Autodesk.Revit.DB import DisplayUnitType

    def _int2mm(v):
        return DB.UnitUtils.ConvertFromInternalUnits(v, DisplayUnitType.DUT_MILLIMETERS)


def _bic_list(names):
    out = []
    for n in names:
        c = getattr(DB.BuiltInCategory, n, None)
        if c is not None:
            out.append(c)
    return out


def _multicat_filter():
    from System.Collections.Generic import List
    cats = List[DB.BuiltInCategory]()
    for c in _bic_list(_all_cat_names()):
        cats.Add(c)
    return DB.ElementMulticategoryFilter(cats)


def get_pipe_elements_for_source(doc, uidoc, source_index):
    """source_index: 0=tanlangan, 1=aktiv ko'rinish, 2=butun model.
    Endi DOIM 5 kategoriyani yig'adi (truba/fiting/armatura/jihoz);
    inklyuziya UI kategoriya checklistida hal qilinadi."""
    if source_index == 0:
        out = []
        for eid in uidoc.Selection.GetElementIds():
            el = doc.GetElement(eid)
            if el is not None and elem_cat(el) is not None:
                out.append(el)
        return out

    flt = _multicat_filter()
    if source_index == 1:
        col = DB.FilteredElementCollector(doc, doc.ActiveView.Id)
    else:
        col = DB.FilteredElementCollector(doc)
    return list(col.WherePasses(flt).WhereElementIsNotElementType().ToElements())


def diam_mm(el):
    """Element nominal diametri (mm, butun). Fiting/topolmasa -> 0."""
    p = el.get_Parameter(DB.BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
    if p is not None:
        try:
            return int(round(_int2mm(p.AsDouble())))
        except Exception:
            pass
    try:
        return int(round(_int2mm(el.Diameter)))
    except Exception:
        return 0


def build_rows(doc, elements):
    """Har element uchun dict quradi:
       {element, cat, system, diam, ptype}.
    cat: 'pipe'/'fitting'/'accessory'/'equipment'. Faqat 'pipe' uchun
    diam va ptype hisoblanadi; non-pipe -> diam=0, ptype=None."""
    rows = []
    for el in elements:
        cat = elem_cat(el)
        sid = get_pipe_system_type_id(el)
        sname = get_system_name(doc, sid)
        if cat == "pipe":
            rows.append({
                "element": el,
                "cat": cat,
                "system": sname,
                "diam": diam_mm(el),
                "ptype": pipe_type_name(doc, el),
            })
        else:
            rows.append({
                "element": el,
                "cat": cat,
                "system": sname,
                "diam": 0,
                "ptype": None,
            })
    return rows


def pipe_len_mm(el):
    """Truba uzunligi (mm, butun). Location.Curve.Length -> mm.
    Fitingda/topolmasa -> 0 (bo'sh deb qaraladi)."""
    try:
        loc = el.Location
        crv = loc.Curve
        return int(round(_int2mm(crv.Length)))
    except Exception:
        return 0


def build_export_rows(doc, elements):
    """Eksport uchun har element uchun dict quradi:
       id, system, diam, length_mm, insulation.
    Izolyatsiya ma'lumoti insulation moduldan olinadi."""
    from insulation import get_insulation_info
    rows = []
    for el in elements:
        sid = get_pipe_system_type_id(el)
        sname = get_system_name(doc, sid)
        rows.append({
            "element": el,
            "id": el.Id.IntegerValue,
            "system": sname,
            "diam": diam_mm(el),
            "length_mm": pipe_len_mm(el),
            "insulation": get_insulation_info(doc, el),
        })
    return rows


def collect_by_system(doc, elements):
    """Element ro'yxatini sistema nomi bo'yicha guruhlaydi -> {nom: [el, ...]}."""
    smap = {}
    for el in elements:
        sid = get_pipe_system_type_id(el)
        sname = get_system_name(doc, sid)
        smap.setdefault(sname, []).append(el)
    return smap


def get_all_piping_system_types(doc):
    return list(
        DB.FilteredElementCollector(doc)
        .OfClass(DB.Plumbing.PipingSystemType)
        .ToElements()
    )
