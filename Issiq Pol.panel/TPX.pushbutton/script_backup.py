# -*- coding: utf-8 -*-
import clr
import sys
import os

clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')

from Autodesk.Revit.DB import *
from Autodesk.Revit.UI import *
from Autodesk.Revit.UI.Selection import *
import System.Windows

import spiral_engine
import revit_pipe_creator

from pyrevit import script, forms, revit
from pyrevit.forms import WPFWindow

uidoc = revit.uidoc
doc = revit.doc

class TPXWindow(WPFWindow):
    def __init__(self, xaml_file_name):
        WPFWindow.__init__(self, xaml_file_name)
        self.doc = doc
        self.is_cancelled = True
        self.setup_ui()

    def setup_ui(self):
        self.btnRun.Click += self.btnRun_Click
        self.btnCancel.Click += self.btnCancel_Click

        from Autodesk.Revit.DB.Plumbing import PipeType, PipingSystemType
        pipe_types = FilteredElementCollector(self.doc).OfClass(PipeType).ToElements()
        self.pipe_types_dict = {}
        for pt in pipe_types:
            try: name = pt.Name
            except: name = "PipeType_" + str(pt.Id.IntegerValue)
            self.pipe_types_dict[name] = pt

        for name in sorted(self.pipe_types_dict.keys()):
            self.cbPipeType.Items.Add(name)
            if "RAUTITAN stabil" in name: self.cbPipeType.SelectedItem = name

        if self.cbPipeType.SelectedItem is None and self.cbPipeType.Items.Count > 0:
            self.cbPipeType.SelectedIndex = 0

        sys_types = FilteredElementCollector(self.doc).OfClass(PipingSystemType).ToElements()
        self.sys_types_dict = {}
        for st in sys_types:
            try: name = st.Name
            except: name = "SysType_" + str(st.Id.IntegerValue)
            self.sys_types_dict[name] = st

        for name in sorted(self.sys_types_dict.keys()):
            self.cbSystemSupply.Items.Add(name)
            self.cbSystemReturn.Items.Add(name)
            if "TP11" in name or "ТП11" in name: self.cbSystemSupply.SelectedItem = name
            if "TP21" in name or "ТП21" in name: self.cbSystemReturn.SelectedItem = name

        if self.cbSystemSupply.SelectedItem is None and self.cbSystemSupply.Items.Count > 0: self.cbSystemSupply.SelectedIndex = 0
        if self.cbSystemReturn.SelectedItem is None and self.cbSystemReturn.Items.Count > 0: self.cbSystemReturn.SelectedIndex = 0

    def btnRun_Click(self, sender, e):
        self.is_cancelled = False
        self.Close()

    def btnCancel_Click(self, sender, e):
        self.is_cancelled = True
        self.Close()

def process_room():
    ui_file = script.get_bundle_file('ui.xaml')
    window = TPXWindow(ui_file)
    window.ShowDialog()
    if window.is_cancelled: return

    try:
        step_mm = float(window.cbStep.Text)
        wall_offset_mm = float(window.tbWallOffset.Text)
        max_len_m = float(window.tbMaxLen.Text)
        pipe_type_id = window.pipe_types_dict[window.cbPipeType.SelectedItem].Id
        sys_sup_id = window.sys_types_dict[window.cbSystemSupply.SelectedItem].Id
        sys_ret_id = window.sys_types_dict[window.cbSystemReturn.SelectedItem].Id
        dia_mm = float(window.cbDiameter.Text)
        z_offset_mm = float(window.tbZOffset.Text)
        circuits_str = window.cbCircuits.Text
    except:
        forms.alert("Ma'lumotlar noto'g'ri!")
        return

    try:
        class RoomSelectionFilter(ISelectionFilter):
            def AllowElement(self, elem): return elem.Category and elem.Category.Id.IntegerValue == int(BuiltInCategory.OST_Rooms)
            def AllowReference(self, ref, pos): return False
        ref = uidoc.Selection.PickObject(ObjectType.Element, RoomSelectionFilter(), "Xonani tanlang")
        room = doc.GetElement(ref)
    except: return

    try:
        click_xyz = uidoc.Selection.PickPoint("Uchlar chiqish joyini ko'rsating")
    except: return

    pts = spiral_engine.get_room_boundary_points(room)
    if not pts:
        forms.alert("Chegara topilmadi!")
        return

    entry_edge_idx = spiral_engine.find_nearest_edge(pts, (click_xyz.X, click_xyz.Y))
    step_ft, wall_offset_ft, z_offset_ft = spiral_engine.mm_to_ft(step_mm), spiral_engine.mm_to_ft(wall_offset_mm), spiral_engine.mm_to_ft(z_offset_mm)
    area_m2 = room.Area * 0.092903
    
    if "Avto" in circuits_str: num_circuits, _ = spiral_engine.calculate_num_circuits(area_m2, step_mm, max_len_m)
    else: num_circuits = int(circuits_str.split()[0])

    zones = spiral_engine.split_room_into_zones(pts, num_circuits, entry_edge_idx)
    level_id = room.LevelId

    t = Transaction(doc, "TPX: Ulitka")
    t.Start()
    failure_options = t.GetFailureHandlingOptions()
    failure_options.SetFailuresPreprocessor(revit_pipe_creator.TPXFailureHandler())
    t.SetFailureHandlingOptions(failure_options)

    total_created, total_len_m = 0, 0
    try:
        for i, zone_poly in enumerate(zones):
            res = spiral_engine.generate_ulitka_path(zone_poly, step_ft, wall_offset_ft, entry_edge_idx)
            if not res:
                xs, ys = [p[0] for p in zone_poly], [p[1] for p in zone_poly]
                res = spiral_engine.generate_rect_ulitka(min(xs), min(ys), max(xs), max(ys), step_ft, wall_offset_ft, entry_side='bottom')

            if res:
                # Progress Bar orqali foydalanuvchini xabardor qilamiz
                with forms.ProgressBar(title="Kontur {} chizilmoqda...".format(i+1), cancellable=True) as pb:
                    sup_pts, ret_pts = res['supply_points'], res['return_points']
                    total_pts = len(sup_pts) + len(ret_pts)
                    
                    # Supply
                    sup_pipes = []
                    for idx, pt in enumerate(sup_pts[:-1]):
                        pb.update(idx, total_pts)
                        p = revit_pipe_creator.create_pipe(doc, sys_sup_id, pipe_type_id, level_id, XYZ(pt[0], pt[1], z_offset_ft), XYZ(sup_pts[idx+1][0], sup_pts[idx+1][1], z_offset_ft))
                        if p: revit_pipe_creator.set_pipe_diameter(p, dia_mm/304.8); sup_pipes.append(p)
                    
                    # Return
                    ret_pipes = []
                    for idx, pt in enumerate(ret_pts[:-1]):
                        pb.update(len(sup_pts) + idx, total_pts)
                        p = revit_pipe_creator.create_pipe(doc, sys_ret_id, pipe_type_id, level_id, XYZ(pt[0], pt[1], z_offset_ft), XYZ(ret_pts[idx+1][0], ret_pts[idx+1][1], z_offset_ft))
                        if p: revit_pipe_creator.set_pipe_diameter(p, dia_mm/304.8); ret_pipes.append(p)

                    total_created += len(sup_pipes) + len(ret_pipes)
                    total_len_m += res['total_length_ft'] * 0.3048
                    
                    # Elbows
                    doc.Regenerate()
                    for j in range(len(sup_pipes)-1): revit_pipe_creator.create_elbow_between_pipes(doc, sup_pipes[j], sup_pipes[j+1])
                    for j in range(len(ret_pipes)-1): revit_pipe_creator.create_elbow_between_pipes(doc, ret_pipes[j], ret_pipes[j+1])
                    if sup_pipes and ret_pipes: revit_pipe_creator.create_elbow_between_pipes(doc, sup_pipes[-1], ret_pipes[0])

        t.Commit()
        forms.alert("TPX Tayyor!\n\nKonturlar: {}\nUzunlik: {:.1f} m".format(num_circuits, total_len_m))
    except Exception as e:
        if t.HasStarted(): t.RollBack()
        forms.alert("Xatolik: {}".format(str(e)))

# To'g'ridan-to'g'ri chaqirish
try:
    process_room()
except Exception as e:
    import traceback
    with open(r's:\ANtigravity scriptts\prompt script\TPX_error.txt', 'w') as f: f.write(traceback.format_exc())
    forms.alert("Fatal Xatolik! TPX_error.txt ni ko'ring.")
