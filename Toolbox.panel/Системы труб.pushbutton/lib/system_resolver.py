# -*- coding: utf-8 -*-
from pyrevit import DB


def get_pipe_system_type_id(pipe):
    param = pipe.get_Parameter(DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
    if param and param.StorageType == DB.StorageType.ElementId:
        return param.AsElementId()
    return DB.ElementId.InvalidElementId


def get_system_name(doc, system_type_id):
    if system_type_id == DB.ElementId.InvalidElementId:
        return u"<Не определено>"
    element = doc.GetElement(system_type_id)
    if not element:
        return u"<Не определено>"

    try:
        name_value = DB.Element.Name.GetValue(element)
        if name_value:
            return name_value
    except Exception:
        pass

    try:
        name_value = element.Name
        if name_value:
            return name_value
    except Exception:
        pass

    for bip in (
        DB.BuiltInParameter.SYMBOL_NAME_PARAM,
        DB.BuiltInParameter.ALL_MODEL_TYPE_NAME,
        DB.BuiltInParameter.RBS_SYSTEM_NAME_PARAM,
    ):
        try:
            param = element.get_Parameter(bip)
            if param:
                text = param.AsString()
                if text:
                    return text
        except Exception:
            pass

    return u"<Без имени>"
