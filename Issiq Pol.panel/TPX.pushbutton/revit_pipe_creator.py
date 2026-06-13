# -*- coding: utf-8 -*-
"""TPX — Revit truba yaratish yordamchilari (uzluksiz bifilar halqa)."""
import clr
import math
clr.AddReference('RevitAPI')
from Autodesk.Revit.DB import *
from Autodesk.Revit.DB.Plumbing import Pipe, PipeType


class TPXFailureHandler(IFailuresPreprocessor):
    def PreprocessFailures(self, failuresAccessor):
        for fail in failuresAccessor.GetFailureMessages():
            failuresAccessor.DeleteWarning(fail)
        return FailureProcessingResult.Continue


def get_connectors(elem):
    try:
        if hasattr(elem, "ConnectorManager") and elem.ConnectorManager:
            return [c for c in elem.ConnectorManager.Connectors
                    if c.ConnectorType != ConnectorType.Logical]
        elif hasattr(elem, "MEPModel") and elem.MEPModel and elem.MEPModel.ConnectorManager:
            return [c for c in elem.MEPModel.ConnectorManager.Connectors
                    if c.ConnectorType != ConnectorType.Logical]
    except:
        pass
    return []


def find_matching_connectors(pipe1, pipe2):
    conns1, conns2 = get_connectors(pipe1), get_connectors(pipe2)
    if not conns1 or not conns2:
        return None, None
    best_c1, best_c2, best_dist = None, None, float('inf')
    for c1 in conns1:
        for c2 in conns2:
            dist = c1.Origin.DistanceTo(c2.Origin)
            if dist < best_dist:
                best_dist, best_c1, best_c2 = dist, c1, c2
    return best_c1, best_c2


def create_pipe(doc, system_type_id, pipe_type_id, level_id, start_xyz, end_xyz):
    try:
        return Pipe.Create(doc, system_type_id, pipe_type_id, level_id, start_xyz, end_xyz)
    except:
        return None


def set_pipe_diameter(pipe, diameter_ft):
    try:
        param = pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
        if param and not param.IsReadOnly:
            param.Set(diameter_ft)
    except:
        pass


def create_elbow_between_pipes(doc, pipe1, pipe2):
    """Ikki truba orasiga otvod qo'yadi. Tor burilishda xato bersa — jim o'tadi
    (truba uzilib qolmasligi uchun konnektorlarni bevosita ulashga urinadi)."""
    try:
        c1, c2 = find_matching_connectors(pipe1, pipe2)
        if not c1 or not c2:
            return None
        try:
            return doc.Create.NewElbowFitting(c1, c2)
        except:
            # Otvod yasalmasa (radius juda kichik) — konnektorlarni ulab qo'yamiz
            try:
                if not c1.IsConnectedTo(c2):
                    c1.ConnectTo(c2)
            except:
                pass
            return None
    except:
        return None


def build_loop(doc, points, turn_index, z_ft, sup_sys_id, ret_sys_id,
               pipe_type_id, level_id, diameter_ft, progress=None):
    """Uzluksiz nuqtalar yo'lidan trubalar halqasini quradi.
    points[:turn_index] -> supply tizimi, qolgani -> return tizimi.
    Qaytaradi: yaratilgan trubalar soni."""
    seg_count = len(points) - 1
    if seg_count < 1:
        return 0
    pipes = []
    for i in range(seg_count):
        p1, p2 = points[i], points[i + 1]
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 0.01:
            continue
        sys_id = sup_sys_id if i < turn_index else ret_sys_id
        pipe = create_pipe(doc, sys_id, pipe_type_id, level_id,
                           XYZ(p1[0], p1[1], z_ft), XYZ(p2[0], p2[1], z_ft))
        if pipe:
            set_pipe_diameter(pipe, diameter_ft)
            pipes.append(pipe)
        if progress is not None:
            try:
                progress.update_progress(i, seg_count)
            except:
                pass
    doc.Regenerate()
    # otvodlar bilan ketma-ket ulash
    for j in range(len(pipes) - 1):
        create_elbow_between_pipes(doc, pipes[j], pipes[j + 1])
    return len(pipes)


def create_pipes_from_path(doc, points, z_offset_ft, system_type_id,
                           pipe_type_id, level_id, diameter_mm=16):
    """Eski moslik uchun (bitta tizim)."""
    diameter_ft = diameter_mm / 304.8
    return {'count': build_loop(doc, points, len(points), z_offset_ft,
                                system_type_id, system_type_id,
                                pipe_type_id, level_id, diameter_ft)}
