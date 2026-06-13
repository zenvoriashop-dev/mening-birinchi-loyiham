# -*- coding: utf-8 -*-
"""Pipe Master — спецификация parametrlari (shared params).

Tanlangan trubalarga (va fitinglarga) BARQAROR GUID'li shared parametrlar
qo'shadi va ularga qiymat yozadi -> qiymatlar Revit спецификацияsida (schedule)
ko'rinadi. ISM plagini naqshi: alohida shared-param fayli (foydalanuvchining
SharedParametersFilename'i saqlab qoldiriladi va tiklanadi), barqaror GUID,
bitta Transaction + RollBack. ISM dan farqi: bu yerda InstanceBinding
(har trubada qiymat har xil).
"""
import os

from pyrevit import revit, DB

Transaction = DB.Transaction
CategorySet = DB.CategorySet
InstanceBinding = DB.InstanceBinding

# Alohida shared-param fayli (ISM bilan bir xil fayl, "Spiska" guruhi)
SHARED_PARAMS_PATH = \
    u"S:\\Claude\\pluginlar\\Zenit_Spiska.extension\\Zenit_shared_params.txt"
PARAM_GROUP_IN_FILE = u"Spiska"

# Bog'lanadigan kategoriyalar (truba + fiting + armatura)
BIND_CAT_NAMES = [
    u"OST_PipeCurves", u"OST_FlexPipeCurves",
    u"OST_PipeFitting", u"OST_PipeAccessory",
]

try:
    from System import Guid
except Exception:
    Guid = None


# --- datatype resolverlar (Revit 2022+ SpecTypeId, aks holda ParameterType) ---
def _dt_text():
    try:
        from Autodesk.Revit.DB import SpecTypeId
        return SpecTypeId.String.Text
    except Exception:
        from Autodesk.Revit.DB import ParameterType
        return ParameterType.Text


def _dt_int():
    try:
        from Autodesk.Revit.DB import SpecTypeId
        return SpecTypeId.Int.Integer
    except Exception:
        from Autodesk.Revit.DB import ParameterType
        return ParameterType.Integer


def _dt_num():
    try:
        from Autodesk.Revit.DB import SpecTypeId
        return SpecTypeId.Number
    except Exception:
        from Autodesk.Revit.DB import ParameterType
        return ParameterType.Number


# --- parametr guruhi: Data ---
def _group_type():
    try:
        from Autodesk.Revit.DB import GroupTypeId
        return GroupTypeId.Data
    except Exception:
        from Autodesk.Revit.DB import BuiltInParameterGroup
        return BuiltInParameterGroup.PG_DATA


# value_fn'lar: eksport satridan (build_export_rows dict) qiymat oladi
def _v_insul(row):
    return row.get("insulation", u"") or u""


def _v_system(row):
    return row.get("system", u"") or u""


def _v_diam(row):
    try:
        return int(row.get("diam", 0) or 0)
    except Exception:
        return 0


def _v_length(row):
    try:
        return float(row.get("length_mm", 0) or 0)
    except Exception:
        return 0.0


# Har parametr: key, nom, BARQAROR GUID, datatype turi, value_fn
# GUID'lar Pipe Master uchun MAXSUS (ISM GUID'idan farqli), sessiyalararo o'zgarmas.
PM_PARAMS = [
    {"key": "insulation", "name": u"PM_Изоляция",
     "guid": u"b2e7a1f0-1c01-4a51-9d11-7f3a2c0e0001",
     "dt": "text", "vfn": _v_insul},
    {"key": "system", "name": u"PM_Система",
     "guid": u"b2e7a1f0-1c01-4a51-9d11-7f3a2c0e0002",
     "dt": "text", "vfn": _v_system},
    {"key": "diam", "name": u"PM_Диаметр",
     "guid": u"b2e7a1f0-1c01-4a51-9d11-7f3a2c0e0003",
     "dt": "int", "vfn": _v_diam},
    {"key": "length", "name": u"PM_Длина",
     "guid": u"b2e7a1f0-1c01-4a51-9d11-7f3a2c0e0004",
     "dt": "num", "vfn": _v_length},
]

_DT_FN = {"text": _dt_text, "int": _dt_int, "num": _dt_num}


def _params_for_keys(keys):
    if not keys:
        return list(PM_PARAMS)
    keyset = set(keys)
    return [p for p in PM_PARAMS if p["key"] in keyset]


def _ensure_shared_param_file(app):
    """Shared-param faylini ta'minlaydi va joriy qiladi. (def_file, prev_path)."""
    previous = app.SharedParametersFilename
    if not os.path.exists(SHARED_PARAMS_PATH):
        d = os.path.dirname(SHARED_PARAMS_PATH)
        if not os.path.exists(d):
            os.makedirs(d)
        f = open(SHARED_PARAMS_PATH, "w")
        f.close()
    app.SharedParametersFilename = SHARED_PARAMS_PATH
    return app.OpenSharedParameterFile(), previous


def _get_group(def_file):
    for g in def_file.Groups:
        if g.Name == PARAM_GROUP_IN_FILE:
            return g
    return def_file.Groups.Create(PARAM_GROUP_IN_FILE)


def _get_or_create_def(group, pdef):
    """ExternalDefinition'ni GUID/nom bo'yicha topadi yoki yaratadi."""
    for d in group.Definitions:
        try:
            if Guid is not None and d.GUID == Guid(pdef["guid"]):
                return d
        except Exception:
            pass
        if d.Name == pdef["name"]:
            return d
    from Autodesk.Revit.DB import ExternalDefinitionCreationOptions
    datatype = _DT_FN[pdef["dt"]]()
    opts = ExternalDefinitionCreationOptions(pdef["name"], datatype)
    if Guid is not None:
        try:
            opts.GUID = Guid(pdef["guid"])
        except Exception:
            pass
    return group.Definitions.Create(opts)


def _bind_categories(doc):
    """Truba kategoriyalaridan CategorySet quradi (mavjudlari)."""
    from Autodesk.Revit.DB import BuiltInCategory
    want_ids = set()
    for nm in BIND_CAT_NAMES:
        bic = getattr(BuiltInCategory, nm, None)
        if bic is not None:
            want_ids.add(int(bic))
    cat_objs = []
    for cat in doc.Settings.Categories:
        try:
            if cat.Id.IntegerValue in want_ids:
                cat_objs.append(cat)
        except Exception:
            pass
    return cat_objs


def ensure_params(doc, app, keys):
    """Tanlangan PM_ parametrlarini truba kategoriyalariga InstanceBinding
    bilan bog'laydi (bor bo'lsa qayta o'rnatadi). Bitta Transaction, xatoda
    RollBack, foydalanuvchi SharedParametersFilename'i tiklanadi.
    Qaytaradi: (bound_new, already_bound)."""
    pdefs = _params_for_keys(keys)
    group_type = _group_type()
    bind_cats = _bind_categories(doc)

    bound_new = 0
    already_bound = 0
    prev_path = None

    t = Transaction(doc, u"Pipe Master: спецификация parametrlari")
    t.Start()
    try:
        def_file, prev_path = _ensure_shared_param_file(app)
        if def_file is None:
            raise Exception(u"Shared-param faylini ochib bo'lmadi.")
        group = _get_group(def_file)
        bmap = doc.ParameterBindings

        for pdef in pdefs:
            ext_def = _get_or_create_def(group, pdef)

            # shu nomdagi mavjud bog'lanish (kategoriyalari)
            already_ids = set()
            existing_binding = None
            it = bmap.ForwardIterator()
            it.Reset()
            while it.MoveNext():
                d = it.Key
                if d is not None and d.Name == pdef["name"]:
                    existing_binding = it.Current
                    try:
                        for c in existing_binding.Categories:
                            already_ids.add(c.Id.IntegerValue)
                    except Exception:
                        pass
                    break

            cat_set = CategorySet()
            # mavjudlarini saqlaymiz
            for cat in doc.Settings.Categories:
                if cat.Id.IntegerValue in already_ids:
                    cat_set.Insert(cat)
            added_any = False
            for cat in bind_cats:
                if cat.Id.IntegerValue not in already_ids:
                    cat_set.Insert(cat)
                    added_any = True

            binding = InstanceBinding(cat_set)
            if existing_binding is not None:
                bmap.ReInsert(ext_def, binding, group_type)
            else:
                bmap.Insert(ext_def, binding, group_type)

            if added_any or existing_binding is None:
                bound_new += 1
            else:
                already_bound += 1

        t.Commit()
    except Exception:
        t.RollBack()
        raise
    finally:
        if prev_path is not None:
            try:
                app.SharedParametersFilename = prev_path
            except Exception:
                pass

    return bound_new, already_bound


def write_values(doc, rows, keys):
    """Eksport satrlaridagi qiymatlarni PM_ parametrlariga yozadi.
    rows — build_export_rows dict ro'yxati. Bitta Transaction.
    Qaytaradi: (written_cells, skipped_cells)."""
    pdefs = _params_for_keys(keys)
    written = 0
    skipped = 0

    t = Transaction(doc, u"Pipe Master: спецификация qiymatlari")
    t.Start()
    try:
        for row in rows:
            el = row.get("element")
            if el is None:
                continue
            for pdef in pdefs:
                p = el.LookupParameter(pdef["name"])
                if p is None or p.IsReadOnly:
                    skipped += 1
                    continue
                val = pdef["vfn"](row)
                try:
                    st = p.StorageType
                    if st == DB.StorageType.String:
                        p.Set(u"{}".format(val))
                    elif st == DB.StorageType.Integer:
                        p.Set(int(round(float(val))))
                    elif st == DB.StorageType.Double:
                        p.Set(float(val))
                    else:
                        skipped += 1
                        continue
                    written += 1
                except Exception:
                    skipped += 1
        t.Commit()
    except Exception:
        t.RollBack()
        raise

    return written, skipped
