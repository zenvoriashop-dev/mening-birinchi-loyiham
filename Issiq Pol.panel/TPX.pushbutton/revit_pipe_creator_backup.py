# -*- coding: utf-8 -*-
import clr
import math
clr.AddReference('RevitAPI')
from Autodesk.Revit.DB import *
from Autodesk.Revit.DB.Plumbing import Pipe, PipeType

class TPXFailureHandler(IFailuresPreprocessor):
    def PreprocessFailures(self, failuresAccessor):
        fail_list = failuresAccessor.GetFailureMessages()
        for fail in fail_list:
            failuresAccessor.DeleteWarning(fail)
        return FailureProcessingResult.Continue

def get_connectors(elem):
    try:
        if hasattr(elem, "ConnectorManager") and elem.ConnectorManager:
            return [c for c in elem.ConnectorManager.Connectors if c.ConnectorType != ConnectorType.Logical]
        elif hasattr(elem, "MEPModel") and elem.MEPModel and elem.MEPModel.ConnectorManager:
            return [c for c in elem.MEPModel.ConnectorManager.Connectors if c.ConnectorType != ConnectorType.Logical]
    except: pass
    return []

def find_matching_connectors(pipe1, pipe2):
    conns1, conns2 = get_connectors(pipe1), get_connectors(pipe2)
    if not conns1 or not conns2: return None, None
    best_c1, best_c2, best_dist = None, None, float('inf')
    for c1 in conns1:
        for c2 in conns2:
            dist = c1.Origin.DistanceTo(c2.Origin)
            if dist < best_dist: best_dist, best_c1, best_c2 = dist, c1, c2
    return best_c1, best_c2

def create_pipe(doc, system_type_id, pipe_type_id, level_id, start_xyz, end_xyz):
    try:
        return Pipe.Create(doc, system_type_id, pipe_type_id, level_id, start_xyz, end_xyz)
    except: return None

def set_pipe_diameter(pipe, diameter_ft):
    try:
        param = pipe.get_Parameter(BuiltInParameter.RBS_PIPE_DIAMETER_PARAM)
        if param and not param.IsReadOnly: param.Set(diameter_ft)
    except: pass

def create_elbow_between_pipes(doc, pipe1, pipe2):
    try:
        c1, c2 = find_matching_connectors(pipe1, pipe2)
        if c1 and c2: return doc.Create.NewElbowFitting(c1, c2)
    except: pass
    return None

def create_pipes_from_path(doc, points, z_offset_ft, system_type_id, pipe_type_id, level_id, diameter_mm=16):
    diameter_ft = diameter_mm / 304.8
    pipes = []
    for i in range(len(points) - 1):
        p1, p2 = points[i], points[i + 1]
        if math.sqrt((p2[0]-p1[0])**2 + (p2[1]-p1[1])**2) < 0.01: continue
        pipe = create_pipe(doc, system_type_id, pipe_type_id, level_id, XYZ(p1[0], p1[1], z_offset_ft), XYZ(p2[0], p2[1], z_offset_ft))
        if pipe:
            set_pipe_diameter(pipe, diameter_ft)
            pipes.append(pipe)
    doc.Regenerate()
    fittings = []
    for i in range(len(pipes) - 1):
        elbow = create_elbow_between_pipes(doc, pipes[i], pipes[i + 1])
        if elbow: fittings.append(elbow)
    return {'pipes': pipes, 'count': len(pipes)}
