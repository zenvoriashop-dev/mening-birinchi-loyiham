# -*- coding: utf-8 -*-
import sys
import System
import clr
clr.AddReference('System.Windows.Forms')
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
from System.Windows import Window, Thickness, WindowState
from System.Windows.Controls import CheckBox

from pyrevit import revit, DB
from pyrevit import forms
from pyrevit import script

doc = revit.doc
config = script.get_config()

# --- Height-mode labels (must match items added to the combo) ---
MODE_AUTO  = u"По верхнему уровню (авто)"
MODE_FIXED = u"Фиксированная высота"
HEIGHT_MODES = [MODE_AUTO, MODE_FIXED]

# --- Units: mm <-> internal feet (works on Revit 2021+ and older) ---
try:
    from Autodesk.Revit.DB import UnitTypeId
    def mm_to_ft(v):
        return DB.UnitUtils.ConvertToInternalUnits(v, UnitTypeId.Millimeters)
except ImportError:
    from Autodesk.Revit.DB import DisplayUnitType
    def mm_to_ft(v):
        return DB.UnitUtils.ConvertToInternalUnits(v, DisplayUnitType.DUT_MILLIMETERS)


def parse_float(text, default):
    try:
        return float(str(text).replace(',', '.').strip())
    except Exception:
        return default


class RoomFlowWindow(forms.WPFWindow):
    def __init__(self, xaml_file_name, phases, room_tag_types, levels):
        forms.WPFWindow.__init__(self, xaml_file_name)

        self.phases_dict = {p.Name: p for p in phases}

        # Room tag types -> readable names
        self.tags_dict = {}
        for t in room_tag_types:
            fp = t.get_Parameter(DB.BuiltInParameter.SYMBOL_FAMILY_NAME_PARAM)
            tp = t.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
            f_name = fp.AsString() if fp else ""
            t_name = tp.AsString() if tp else "Unknown Type"
            full_name = "{} - {}".format(f_name, t_name) if f_name else t_name
            self.tags_dict[full_name] = t

        self.PhaseCombo.ItemsSource = sorted(self.phases_dict.keys())
        self.TagCombo.ItemsSource = sorted(self.tags_dict.keys())
        self.HeightModeCombo.ItemsSource = HEIGHT_MODES

        # ---- restore saved options ----
        last_phase = config.get_option('last_phase', '')
        if last_phase in self.phases_dict:
            self.PhaseCombo.SelectedItem = last_phase
        elif self.PhaseCombo.Items.Count > 0:
            self.PhaseCombo.SelectedIndex = self.PhaseCombo.Items.Count - 1

        last_tag = config.get_option('last_tag', '')
        if last_tag in self.tags_dict:
            self.TagCombo.SelectedItem = last_tag
        elif self.TagCombo.Items.Count > 0:
            self.TagCombo.SelectedIndex = 0

        last_mode = config.get_option('height_mode', MODE_AUTO)
        self.HeightModeCombo.SelectedItem = last_mode if last_mode in HEIGHT_MODES else MODE_AUTO

        self.HeightInput.Text = str(config.get_option('height_mm', '3000'))
        self.BaseOffsetInput.Text = str(config.get_option('base_offset_mm', '0'))
        self.RoomNameInput.Text = config.get_option('room_name', u'Помещение')
        self.MinAreaInput.Text = str(config.get_option('min_area', '1.0'))

        # ---- levels checklist ----
        self.level_checkboxes = []
        saved_levels = config.get_option('selected_levels', [])
        for lvl in sorted(levels, key=lambda x: x.Elevation):
            cb = CheckBox()
            cb.Content = lvl.Name
            cb.Tag = lvl
            cb.IsChecked = (lvl.Name in saved_levels) if saved_levels else True
            cb.Margin = Thickness(0, 4, 0, 4)
            self.LevelsPanel.Children.Add(cb)
            self.level_checkboxes.append(cb)

    # ---- window chrome ----
    def DragWindow(self, sender, args):
        self.DragMove()

    def btn_minimize_click(self, sender, args):
        self.WindowState = WindowState.Minimized

    def btn_close_click(self, sender, args):
        self.Close()

    # ---- run ----
    def btn_create_click(self, sender, args):
        config.last_phase = self.PhaseCombo.SelectedItem
        config.last_tag = self.TagCombo.SelectedItem
        config.height_mode = self.HeightModeCombo.SelectedItem
        config.height_mm = self.HeightInput.Text
        config.base_offset_mm = self.BaseOffsetInput.Text
        config.room_name = self.RoomNameInput.Text
        config.min_area = self.MinAreaInput.Text
        config.selected_levels = [cb.Content for cb in self.level_checkboxes if cb.IsChecked]
        script.save_config()

        self.selected_phase = self.phases_dict.get(self.PhaseCombo.SelectedItem)
        self.selected_tag_type = self.tags_dict.get(self.TagCombo.SelectedItem)
        self.selected_levels_elements = [cb.Tag for cb in self.level_checkboxes if cb.IsChecked]

        self.height_mode = self.HeightModeCombo.SelectedItem or MODE_AUTO
        self.height_mm = parse_float(self.HeightInput.Text, 3000.0)
        self.base_offset_mm = parse_float(self.BaseOffsetInput.Text, 0.0)
        self.room_name = (self.RoomNameInput.Text or u"Помещение").strip()
        self.min_area_val = parse_float(self.MinAreaInput.Text, 1.0)

        self.Close()


def get_plan_view_for_level(doc, level_id, phase_id):
    views = DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan).ToElements()
    for v in views:
        if v.GenLevel and v.GenLevel.Id == level_id and not v.IsTemplate and v.ViewType == DB.ViewType.FloorPlan:
            vp = v.get_Parameter(DB.BuiltInParameter.VIEW_PHASE)
            if vp and vp.AsElementId() == phase_id:
                return v
    return None


def build_level_above_map(all_levels):
    """For each level, the nearest level strictly above it (by elevation), or None."""
    ordered = sorted(all_levels, key=lambda l: l.Elevation)
    above = {}
    for i, lvl in enumerate(ordered):
        nxt = None
        for j in range(i + 1, len(ordered)):
            if ordered[j].Elevation > lvl.Elevation + 1e-6:
                nxt = ordered[j]
                break
        above[lvl.Id.IntegerValue] = nxt
    return above


def get_room_uv(room):
    """A point guaranteed inside the room (LocationPoint); falls back to bbox center."""
    loc = room.Location
    if isinstance(loc, DB.LocationPoint) and loc.Point is not None:
        p = loc.Point
        return DB.UV(p.X, p.Y)
    bb = room.get_BoundingBox(None)
    if bb:
        return DB.UV((bb.Min.X + bb.Max.X) / 2.0, (bb.Min.Y + bb.Max.Y) / 2.0)
    return None


def main():
    phases = doc.Phases
    room_tag_types = DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol)\
        .OfCategory(DB.BuiltInCategory.OST_RoomTags).ToElements()
    all_levels = DB.FilteredElementCollector(doc).OfClass(DB.Level)\
        .WhereElementIsNotElementType().ToElements()

    if not phases or not all_levels:
        forms.alert(u"В проекте отсутствуют уровни или стадии!")
        return

    window = RoomFlowWindow('ui.xaml', phases, room_tag_types, all_levels)
    window.ShowDialog()

    if not (hasattr(window, 'selected_phase') and window.selected_phase and window.selected_levels_elements):
        return

    min_area_sqft = window.min_area_val * 10.7639104  # m² -> ft²
    height_ft = mm_to_ft(window.height_mm)
    base_offset_ft = mm_to_ft(window.base_offset_mm)
    level_above = build_level_above_map(all_levels)

    total_created = 0
    deleted_count = 0
    tag_errors = 0

    with revit.Transaction(u"RoomFlow: размещение помещений"):
        tag_type = window.selected_tag_type
        if tag_type and not tag_type.IsActive:
            tag_type.Activate()
            doc.Regenerate()

        for lvl in window.selected_levels_elements:
            plan_view = get_plan_view_for_level(doc, lvl.Id, window.selected_phase.Id)
            try:
                new_room_ids = doc.Create.NewRooms2(lvl, window.selected_phase)
                doc.Regenerate()

                up_lvl = level_above.get(lvl.Id.IntegerValue)

                for r_id in new_room_ids:
                    room = doc.GetElement(r_id)
                    if room is None:
                        continue
                    if room.Area < min_area_sqft:
                        doc.Delete(r_id)
                        deleted_count += 1
                        continue

                    # --- name ---
                    try:
                        room.Name = window.room_name
                    except Exception:
                        pass

                    # --- height / upper limit ---
                    try:
                        room.BaseOffset = base_offset_ft
                        if window.height_mode == MODE_AUTO and up_lvl is not None:
                            room.UpperLimit = up_lvl
                            room.LimitOffset = 0.0
                        else:
                            # fixed, or top floor with no level above -> fixed fallback
                            room.UpperLimit = lvl
                            room.LimitOffset = height_ft
                    except Exception:
                        pass

                    total_created += 1

                    # --- tag (always inside the room) ---
                    if plan_view and tag_type:
                        uv = get_room_uv(room)
                        if uv is not None:
                            try:
                                tag = doc.Create.NewRoomTag(room, uv, plan_view)
                                tag.RoomTagType = tag_type
                            except Exception:
                                tag_errors += 1
            except Exception as ex:
                print(u"Уровень '{}': ошибка — {}".format(lvl.Name, str(ex)))

    mode_note = u"привязка к верхнему уровню" if window.height_mode == MODE_AUTO else u"фикс. {:.0f} мм".format(window.height_mm)
    forms.alert(
        u"Готово!\n\n"
        u"Создано помещений: {}\n"
        u"Удалено (мелкие — шахты/щели): {}\n"
        u"Высота: {}\n"
        u"Ошибок маркировки: {} (обычно нет плана для уровня/стадии).".format(
            total_created, deleted_count, mode_note, tag_errors),
        title=u"RoomFlow"
    )


if __name__ == '__main__':
    main()
