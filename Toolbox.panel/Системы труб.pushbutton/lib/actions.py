# -*- coding: utf-8 -*-
from pyrevit import DB, revit
from system_resolver import get_pipe_system_type_id, get_system_name


def set_revit_selection(uidoc, elements):
    from System.Collections.Generic import List

    ids = List[DB.ElementId]([el.Id for el in elements])
    uidoc.Selection.SetElementIds(ids)


def preview_changes(doc, pipes, target_system_type):
    rows = []
    target_name = get_system_name(doc, target_system_type.Id)
    change_count = 0
    skip_count = 0

    for pipe in pipes:
        old_id = get_pipe_system_type_id(pipe)
        old_name = get_system_name(doc, old_id)
        row = {
            "element_id": pipe.Id.IntegerValue,
            "old_system": old_name,
            "new_system": target_name,
            "status": "SKIP",
            "reason": "",
        }
        param = pipe.get_Parameter(DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
        if not param:
            row["reason"] = "parameter not found"
            skip_count += 1
        elif param.IsReadOnly:
            row["reason"] = "read-only parameter"
            skip_count += 1
        elif old_id == target_system_type.Id:
            row["reason"] = "already target system"
            skip_count += 1
        else:
            row["status"] = "WILL_CHANGE"
            row["reason"] = ""
            change_count += 1
        rows.append(row)

    return rows, change_count, skip_count


def apply_system_change(pipes, target_system_type, preview_rows):
    index = {}
    for row in preview_rows:
        index[row["element_id"]] = row

    changed_count = 0
    with revit.Transaction(u"Смена системы труб"):
        for pipe in pipes:
            row = index.get(pipe.Id.IntegerValue)
            if not row or row["status"] != "WILL_CHANGE":
                continue

            param = pipe.get_Parameter(DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
            if not param or param.IsReadOnly:
                row["status"] = "SKIP"
                row["reason"] = "read-only parameter"
                continue

            try:
                param.Set(target_system_type.Id)
                row["status"] = "CHANGED"
                row["reason"] = ""
                changed_count += 1
            except Exception as ex:
                row["status"] = "ERROR"
                row["reason"] = str(ex)

    return changed_count, preview_rows
