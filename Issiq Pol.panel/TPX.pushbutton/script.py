# -*- coding: utf-8 -*-
"""TPX — Spiral (bifilar ulitka) issiq pol trubalarini avtomatik chizish."""
__title__ = "TPX\nSpiral Issiq Pol"
__version__ = "2.0.0"

import clr
import os
import tempfile
import traceback

clr.AddReference('RevitAPI')
clr.AddReference('RevitAPIUI')
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')

from Autodesk.Revit.DB import *
from Autodesk.Revit.UI import *
from Autodesk.Revit.UI.Selection import *
from System.Windows import WindowState

import sys
# pyRevit IronPython import keshini tozalab, har ishga tushganda
# modullarning ENG YANGI versiyasini yuklaymiz (eski kesh xatosini oldini olish)
sys.modules.pop('spiral_engine', None)
sys.modules.pop('revit_pipe_creator', None)
import spiral_engine
import revit_pipe_creator

from pyrevit import script, forms, revit
from pyrevit.forms import WPFWindow

uidoc = revit.uidoc
doc = revit.doc
config = script.get_config()


def _combo_text(cb):
    """ComboBox tanlovini matn ko'rinishida oladi (ComboBoxItem yoki string)."""
    it = cb.SelectedItem
    if it is None:
        return cb.Text
    try:
        c = it.Content
        if c is not None:
            return c
    except:
        pass
    return str(it)


def _elem_name(elem):
    """Element nomini ISHONCHLI oladi. IronPython'da `elem.Name` ba'zan
    'ambiguous' xato beradi — shuning uchun avval Element.Name CLR getteri,
    keyin tip nomi parametrlari orqali urinamiz."""
    # 1) Element.Name property'ni to'g'ridan-to'g'ri getter orqali
    try:
        n = Element.Name.GetValue(elem)
        if n:
            return n
    except:
        pass
    # 2) Tip nomi parametrlari
    for bip in (BuiltInParameter.ALL_MODEL_TYPE_NAME,
                BuiltInParameter.SYMBOL_NAME_PARAM,
                BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM):
        try:
            p = elem.get_Parameter(bip)
            if p and p.HasValue:
                v = p.AsString()
                if v:
                    return v
        except:
            pass
    return None


class TPXWindow(WPFWindow):
    def __init__(self, xaml_file_name):
        WPFWindow.__init__(self, xaml_file_name)
        self.doc = doc
        self.is_cancelled = True
        self.setup_ui()

    def setup_ui(self):
        from Autodesk.Revit.DB.Plumbing import PipeType, PipingSystemType

        # Truba tiplari
        pipe_types = FilteredElementCollector(self.doc).OfClass(PipeType).ToElements()
        self.pipe_types_dict = {}
        for pt in pipe_types:
            name = _elem_name(pt)
            if not name:
                name = "PipeType_" + str(pt.Id.IntegerValue)
            self.pipe_types_dict[name] = pt
        for name in sorted(self.pipe_types_dict.keys()):
            self.cbPipeType.Items.Add(name)
            if "RAUTITAN stabil" in name:
                self.cbPipeType.SelectedItem = name
        if self.cbPipeType.SelectedItem is None and self.cbPipeType.Items.Count > 0:
            self.cbPipeType.SelectedIndex = 0

        # Quvur tizimlari (podacha / obratka)
        sys_types = FilteredElementCollector(self.doc).OfClass(PipingSystemType).ToElements()
        self.sys_types_dict = {}
        for st in sys_types:
            name = _elem_name(st)
            if not name:
                name = "SysType_" + str(st.Id.IntegerValue)
            self.sys_types_dict[name] = st
        for name in sorted(self.sys_types_dict.keys()):
            self.cbSystemSupply.Items.Add(name)
            self.cbSystemReturn.Items.Add(name)
            if "TP11" in name or "ТП11" in name:
                self.cbSystemSupply.SelectedItem = name
            if "TP21" in name or "ТП21" in name:
                self.cbSystemReturn.SelectedItem = name
        if self.cbSystemSupply.SelectedItem is None and self.cbSystemSupply.Items.Count > 0:
            self.cbSystemSupply.SelectedIndex = 0
        if self.cbSystemReturn.SelectedItem is None and self.cbSystemReturn.Items.Count > 0:
            # Обратка'ni Подача'dan FARQLI tizimga qo'yamiz (agar imkon bo'lsa)
            if self.cbSystemReturn.Items.Count > 1 and self.cbSystemSupply.SelectedIndex == 0:
                self.cbSystemReturn.SelectedIndex = 1
            else:
                self.cbSystemReturn.SelectedIndex = 0

        self._load_config()

    # ── config ──
    def _load_config(self):
        try:
            self.tbMaxLen.Text = config.get_option('TPX_MaxLen', '80')
            self.tbWallOffset.Text = config.get_option('TPX_WallOffset', '150')
            self.tbZOffset.Text = config.get_option('TPX_ZOffset', '30')

            def _sel_combo(cb, val):
                for it in cb.Items:
                    txt = getattr(it, 'Content', it)
                    if str(txt) == str(val):
                        cb.SelectedItem = it
                        return

            _sel_combo(self.cbStep, config.get_option('TPX_Step', '200'))
            _sel_combo(self.cbDiameter, config.get_option('TPX_Diameter', '16'))
            _sel_combo(self.cbCircuits, config.get_option('TPX_Circuits', 'Avto (Hisoblash)'))
        except:
            pass

    def _save_config(self):
        try:
            config.TPX_MaxLen = self.tbMaxLen.Text
            config.TPX_WallOffset = self.tbWallOffset.Text
            config.TPX_ZOffset = self.tbZOffset.Text
            config.TPX_Step = _combo_text(self.cbStep)
            config.TPX_Diameter = _combo_text(self.cbDiameter)
            config.TPX_Circuits = _combo_text(self.cbCircuits)
            script.save_config()
        except:
            pass

    # ── window chrome ──
    def DragWindow(self, sender, args):
        self.DragMove()

    def btn_minimize_click(self, sender, args):
        self.WindowState = WindowState.Minimized

    def btn_close_click(self, sender, args):
        self.is_cancelled = True
        self.Close()

    # ── buttons ──
    def btnRun_Click(self, sender, args):
        self._save_config()
        self.is_cancelled = False
        self.Close()

    def btnCancel_Click(self, sender, args):
        self.is_cancelled = True
        self.Close()


def process_room():
    ui_file = script.get_bundle_file('ui.xaml')
    window = TPXWindow(ui_file)
    window.ShowDialog()
    if window.is_cancelled:
        return

    # ── parametrlarni o'qish ──
    try:
        step_mm = float(_combo_text(window.cbStep))
        wall_offset_mm = float(window.tbWallOffset.Text)
        max_len_m = float(window.tbMaxLen.Text)
        pipe_type_id = window.pipe_types_dict[window.cbPipeType.SelectedItem].Id
        sys_sup_id = window.sys_types_dict[window.cbSystemSupply.SelectedItem].Id
        sys_ret_id = window.sys_types_dict[window.cbSystemReturn.SelectedItem].Id
        dia_mm = float(_combo_text(window.cbDiameter))
        z_offset_mm = float(window.tbZOffset.Text)
        circuits_str = _combo_text(window.cbCircuits)
    except Exception as ex:
        forms.alert(u"Ma'lumotlar noto'g'ri!\n{}".format(ex), title="TPX")
        return

    # ── xona/prostranstvo tanlash (Помещение yoki Пространство) ──
    try:
        _ROOM_CAT = int(BuiltInCategory.OST_Rooms)
        _SPACE_CAT = int(BuiltInCategory.OST_MEPSpaces)

        class RoomSelectionFilter(ISelectionFilter):
            def AllowElement(self, elem):
                return (elem.Category and
                        elem.Category.Id.IntegerValue in (_ROOM_CAT, _SPACE_CAT))
            def AllowReference(self, ref, pos):
                return False
        ref = uidoc.Selection.PickObject(
            ObjectType.Element, RoomSelectionFilter(),
            u"Xona (Помещение) yoki Prostranstvo (Пространство) tanlang")
        room = doc.GetElement(ref)
    except:
        return

    try:
        click_xyz = uidoc.Selection.PickPoint(u"Uchlar chiqish joyini (kollektor tomon) ko'rsating")
    except:
        return

    pts = spiral_engine.get_room_boundary_points(room)
    if not pts:
        forms.alert(u"Xona chegarasi topilmadi!", title="TPX")
        return

    step_ft = spiral_engine.mm_to_ft(step_mm)
    wall_offset_ft = spiral_engine.mm_to_ft(wall_offset_mm)
    z_offset_ft = spiral_engine.mm_to_ft(z_offset_mm)
    dia_ft = dia_mm / 304.8
    click_xy = (click_xyz.X, click_xyz.Y)
    half_step = step_ft / 2.0

    # ── Zonalashtirish (haqiqiy poligon -> ichki to'rtburchaklar) ──
    # Devordan offset bir marta xona darajasida: (wall_offset - step/2),
    # keyin har zona step/2 ga inset bo'ladi -> tashqi perimetr aniq wall_offset,
    # zonalararo chegarada esa aynan step oraliq (ikki baravar gap yo'q).
    room_off = max(0.0, wall_offset_ft - half_step)
    room_inset = spiral_engine.inset_polygon(pts, room_off)
    if not room_inset:
        room_inset = pts
    ixs = [p[0] for p in room_inset]
    iys = [p[1] for p in room_inset]
    room_bbox = (min(ixs), max(ixs), min(iys), max(iys))

    # Maks kontur uzunligi: Avto -> UI qiymati; aniq son -> shu songa moslab
    area_ft2 = spiral_engine.polygon_area(pts)
    if "Avto" in circuits_str:
        max_len_ft = max_len_m / 0.3048
    else:
        try:
            n_hint = max(1, int(circuits_str.split()[0]))
        except:
            n_hint = 1
        total_pipe_ft = area_ft2 / step_ft if step_ft > 0 else 0.0
        max_len_ft = (total_pipe_ft / n_hint) if n_hint > 0 else (max_len_m / 0.3048)

    zones = spiral_engine.plan_zones(room_inset, step_ft, max_len_ft)
    level_id = room.LevelId

    # ── chizish ──
    t = Transaction(doc, "TPX: Bifilar ulitka")
    t.Start()
    fo = t.GetFailureHandlingOptions()
    fo.SetFailuresPreprocessor(revit_pipe_creator.TPXFailureHandler())
    t.SetFailureHandlingOptions(fo)

    total_created = 0
    total_len_m = 0.0
    done_circuits = 0
    try:
        for i, (zl, zr, zb, zt) in enumerate(zones):
            li, ri = zl + half_step, zr - half_step
            bi, ti = zb + half_step, zt - half_step
            if (ri - li) < 2.0 * step_ft or (ti - bi) < 2.0 * step_ft:
                continue
            corner = spiral_engine.collector_corner(zl, zr, zb, zt, click_xy, room_bbox)
            res = spiral_engine.generate_rect_bifilar(li, ri, bi, ti, step_ft, corner)
            if not res:
                continue
            with forms.ProgressBar(title=u"Kontur {}/{} chizilmoqda...".format(i + 1, len(zones)),
                                   cancellable=True) as pb:
                cnt = revit_pipe_creator.build_loop(
                    doc, res['points'], res['turn_index'], z_offset_ft,
                    sys_sup_id, sys_ret_id, pipe_type_id, level_id, dia_ft, progress=pb)
            total_created += cnt
            total_len_m += res['total_length_ft'] * 0.3048
            done_circuits += 1

        t.Commit()
        if total_created == 0:
            forms.alert(u"Truba chizilmadi.\nXona juda kichik yoki qadam/offset katta bo'lishi mumkin.",
                        title="TPX")
        else:
            forms.alert(u"✅ TPX tayyor!\n\nKonturlar: {}\nTrubalar: {}\nUmumiy uzunlik: {:.1f} m".format(
                done_circuits, total_created, total_len_m), title="TPX")
    except Exception as ex:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        err_path = os.path.join(tempfile.gettempdir(), "TPX_error.txt")
        try:
            with open(err_path, 'w') as f:
                f.write(traceback.format_exc())
        except:
            pass
        forms.alert(u"Xatolik:\n{}\n\nBatafsil: {}".format(ex, err_path), title="TPX")


# ── ishga tushirish ──
try:
    process_room()
except Exception as ex:
    err_path = os.path.join(tempfile.gettempdir(), "TPX_error.txt")
    try:
        with open(err_path, 'w') as f:
            f.write(traceback.format_exc())
    except:
        pass
    forms.alert(u"Fatal xatolik:\n{}\n\nBatafsil: {}".format(ex, err_path), title="TPX")
