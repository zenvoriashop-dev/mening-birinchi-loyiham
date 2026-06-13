# -*- coding: utf-8 -*-
import sys
import math
import os
import json
import traceback
import clr

clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from System.Windows.Data import CollectionViewSource, PropertyGroupDescription
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility

try:
    from pyrevit import revit, DB, forms, script
except ImportError:
    pass

# CONFIG PATH V2 FINAL
CONFIG_FILE = os.path.join(os.path.expandvars('%APPDATA%'), 'pyRevit_SmartPipeTagger_V2_ultra.json')

TRANSLATIONS = {
    "UZ": {
        "title": "Smart Tagger V2",
        "subtitle": "NEXT-GEN BIM PIPELINE",
        "tag_style": "MARKA TIPI",
        "mode": "ISHLASH REJIMI (AUTO)",
        "plan": "PLAN",
        "section": "RAZREZ",
        "sel_strategy": "TANLASH STRATEGIYASI",
        "mode_selected": "Tanlangan elementlar",
        "mode_outer": "Tizimdagi tashqi quvurlar"
    },
    "RU": {
        "title": "Smart Tagger V2",
        "subtitle": "NEXT-GEN BIM PIPELINE",
        "tag_style": "ТИПОРАЗМЕР МАРКИ",
        "mode": "РЕЖИМ РАБОТЫ (АВТО)",
        "plan": "ПЛАН",
        "section": "РАЗРЕЗ",
        "sel_strategy": "СТРАТЕГИЯ ВЫБОРА",
        "mode_selected": "Выбранные элементы",
        "mode_outer": "Крайние трубы систем"
    }
}

def load_ui_settings():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        except: pass
    return {}

def save_ui_settings(settings):
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(settings, f)
    except: pass

doc = revit.doc
uidoc = revit.uidoc

class TagItem(object):
    def __init__(self, symbol):
        self.Symbol = symbol
        try: self.FamilyName = symbol.Family.Name
        except: self.FamilyName = "Other"
        try: self.Name = DB.Element.Name.GetValue(symbol) or symbol.Name
        except: self.Name = "Unknown"

class SmartTaggerV2Window(forms.WPFWindow):
    def btn_cancel_Click(self, s, e):
        self.DialogResult = False; self.Close()

    def btn_ok_Click(self, s, e):
        self.sel_item = self.tagTypeComboBox.SelectedItem
        if not self.sel_item: self.Close(); return
        try:
            cfg = {
                'lang': str(self.langComboBox.SelectedItem or "RU"),
                'tag': "{}: {}".format(self.sel_item.FamilyName, self.sel_item.Name),
                'off': str(self.leaderLengthBox.Text),
                'cross_off': str(self.horizontalOffsetBox.Text),
                'sel': 1 if self.modeSelected.IsChecked else 0,
                'hor': 1 if self.optHoriz.IsChecked else 0,
                'att': 1 if self.optAttached.IsChecked else 0,
                'edge': 1 if self.cbSectionEdge.IsChecked else 0,
                'skip': 1 if self.cbSkipTagged.IsChecked else 0,
                'sync': 1 if self.cbAutoDistance.IsChecked else 0,
                'dog': 1 if self.cbDogLeg.IsChecked else 0
            }
            save_ui_settings(cfg)
        except: pass

        self.selected_symbol = self.sel_item.Symbol
        self.use_edge = bool(self.cbSectionEdge.IsChecked)
        self.skip_tagged = bool(self.cbSkipTagged.IsChecked)
        
        try: 
            val = float(self.leaderLengthBox.Text)
            self.offset_foot = val / 304.8
            self.raw_offset = val
        except: 
            self.offset_foot = -500.0/304.8
            self.raw_offset = -500.0
            
        try:
            cross_val = float(self.horizontalOffsetBox.Text)
            self.cross_offset_foot = cross_val / 304.8
            self.raw_cross = cross_val
        except:
            self.cross_offset_foot = 0.0
            self.raw_cross = 0.0
            
        self.tag_orient = DB.TagOrientation.Horizontal if self.optHoriz.IsChecked else DB.TagOrientation.Vertical
        self.mode_selected_check = bool(self.modeSelected.IsChecked)
        self.DialogResult = True; self.Close()

    def update_ui_language(self, l):
        t = TRANSLATIONS.get(l, TRANSLATIONS["RU"])
        self.txtTitle.Text = t["title"]; self.txtSubtitle.Text = t["subtitle"]
        self.lblTagStyle.Text = t["tag_style"]; self.grpMode.Header = t["mode"]
        self.modePlan.Content = t["plan"]; self.modeSection.Content = t["section"]
        self.grpSelection.Header = t["sel_strategy"]; self.modeSelected.Content = t["mode_selected"]; self.modeOutermost.Content = t["mode_outer"]

    def toggle_section_opts(self, s, e):
        self.brdSectionOpts.Visibility = Visibility.Visible if self.modeSection.IsChecked else Visibility.Collapsed

    def __init__(self, xaml_file_name):
        forms.WPFWindow.__init__(self, xaml_file_name)
        try:
            coll = DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol).OfCategory(DB.BuiltInCategory.OST_PipeTags)
            raw = list(coll.ToElements())
            self.objs = ObservableCollection[TagItem]()
            raw.sort(key=lambda x: (getattr(x.Family, 'Name', ''), DB.Element.Name.GetValue(x)))
            for t in raw: self.objs.Add(TagItem(t))
            cvs = CollectionViewSource(); cvs.Source = self.objs
            cvs.GroupDescriptions.Add(PropertyGroupDescription("FamilyName"))
            self.tagTypeComboBox.ItemsSource = cvs.View
            
            self.btnOk.Click += self.btn_ok_Click
            self.btnCancel.Click += self.btn_cancel_Click
            self.btnClose.Click += self.btn_cancel_Click
            
            c = load_ui_settings()
            self.langComboBox.ItemsSource = ["RU", "UZ"]
            init_lang = c.get('lang', "RU")
            self.langComboBox.SelectedItem = init_lang
            self.update_ui_language(init_lang)
            self.langComboBox.SelectionChanged += lambda s,e: self.update_ui_language(self.langComboBox.SelectedItem)

            lt = c.get('tag', "")
            for i in self.objs:
                if "{}: {}".format(i.FamilyName, i.Name) == lt:
                    self.tagTypeComboBox.SelectedItem = i; break
            
            v = doc.ActiveView
            is_view_section = v.ViewType in [DB.ViewType.Section, DB.ViewType.Elevation] or abs(v.ViewDirection.Z) < 0.01
            
            self.modeSection.IsChecked = is_view_section
            self.modePlan.IsChecked = not is_view_section
            
            self.leaderLengthBox.Text = str(c.get('off', "-500"))
            self.horizontalOffsetBox.Text = str(c.get('cross_off', "0"))
            self.modeSelected.IsChecked = bool(int(c.get('sel', 1)))
            self.modeOutermost.IsChecked = not self.modeSelected.IsChecked
            self.optHoriz.IsChecked = bool(int(c.get('hor', 0)))
            self.optVert.IsChecked = not self.optHoriz.IsChecked
            self.optAttached.IsChecked = bool(int(c.get('att', 1)))
            self.optFree.IsChecked = not self.optAttached.IsChecked
            self.cbSectionEdge.IsChecked = bool(int(c.get('edge', 1)))
            self.cbSkipTagged.IsChecked = bool(int(c.get('skip', 0)))
            self.cbAutoDistance.IsChecked = bool(int(c.get('sync', 1)))
            self.cbDogLeg.IsChecked = bool(int(c.get('dog', 0)))

            self.modeSection.Checked += self.toggle_section_opts
            self.modeSection.Unchecked += self.toggle_section_opts
            self.toggle_section_opts(None, None)
            self.mainGrid.MouseLeftButtonDown += lambda s,e: self.DragMove()
        except Exception as e: print("INIT ERROR V2: " + str(e))

if __name__ == '__main__':
    try:
        xaml = script.get_bundle_file('ui.xaml')
        win = SmartTaggerV2Window(xaml)
        if win.ShowDialog():
            view = doc.ActiveView
            is_sideways = abs(view.ViewDirection.Z) < 0.01
            
            if win.mode_selected_check:
                ids = uidoc.Selection.GetElementIds()
                pipes = [doc.GetElement(i) for i in ids if doc.GetElement(i) and doc.GetElement(i).Category and doc.GetElement(i).Category.Id.IntegerValue == int(DB.BuiltInCategory.OST_PipeCurves)]
            else:
                pipes = list(DB.FilteredElementCollector(doc, view.Id).OfCategory(DB.BuiltInCategory.OST_PipeCurves).WhereElementIsNotElementType().ToElements())

            if not pipes:
                forms.alert("Quvurlar topilmadi! (No pipes found). Iltimos, quvurni tanlang yoki 'Tizimdagi barcha quvurlar' ni bosing.")
                sys.exit()

            with revit.Transaction("Smart Pipe Tag V2 PRO"):
                if not win.selected_symbol.IsActive: win.selected_symbol.Activate()
                for pipe in pipes:
                    try:
                        if win.skip_tagged:
                            deps = pipe.GetDependentElements(None)
                            has_tag = False
                            for d_id in deps:
                                if isinstance(doc.GetElement(d_id), DB.IndependentTag):
                                    has_tag = True
                                    break
                            if has_tag:
                                continue
                                
                        # 1. STRICT SCREEN GEOMETRY (Tag Master Logic)
                        curve = pipe.Location.Curve
                        p0 = curve.GetEndPoint(0)
                        p1 = curve.GetEndPoint(1)
                        p_dir = (p1 - p0).Normalize()
                        
                        v_up = view.UpDirection
                        v_right = view.RightDirection
                        
                        # Quvur asosan vertikalmi? (Ekrandagi holati)
                        is_vert = abs(p_dir.DotProduct(v_up)) > abs(p_dir.DotProduct(v_right))
                        
                        # Asosiy surilish yo'nalishi (Axis) va Yondosh yo'nalish (Cross)
                        # Agar quvur vertikal bo'lsa: Axis = Vertikal, Cross = Gorizontal
                        if is_vert:
                            axial_vec = v_up
                            cross_vec = v_right
                        else:
                            axial_vec = v_right
                            cross_vec = v_up
                            
                        # 2. ANCHOR (ULANISH NUQTASI)
                        if win.use_edge:
                            # Offset musbat bo'lsa eng tepa/o'ng nuqtani, manfiy bo'lsa eng past/chap nuqtani oladi
                            if win.raw_offset >= 0:
                                anchor = p1 if p1.DotProduct(axial_vec) > p0.DotProduct(axial_vec) else p0
                            else:
                                anchor = p0 if p0.DotProduct(axial_vec) < p1.DotProduct(axial_vec) else p1
                        else:
                            anchor = curve.Evaluate(0.5, True)
                            
                        # 3. TARGET (MARKANING JOYI) - MILLIMETRDAN FUTGA O'GIRILGAN
                        # Bu yerda Axis Offset va Cross Offset mutlaq ekran o'qlari bo'yicha hisoblanadi
                        shift_axial = axial_vec.Multiply(win.offset_foot)
                        shift_cross = cross_vec.Multiply(win.cross_offset_foot)
                        target = anchor + shift_axial + shift_cross

                        # 4. MARKANI YARATISH
                        tag = DB.IndependentTag.Create(doc, win.selected_symbol.Id, view.Id, DB.Reference(pipe), True, win.tag_orient, target)
                        tag.HasLeader = True
                        doc.Regenerate()
                        
                        # 5. VINOSKANI "MIXLAB" QO'YISH (Diagonalni o'ldirish)
                        # Biz Elbow (tirsak) nuqtasini aynan anchor (nuqta) ustiga qo'yamiz.
                        # Shunda Revit diagonal chizishga joy topolmaydi va tekkis chiziq beradi.
                        try:
                            # Revit 2022+
                            tr = tag.GetTaggedReferences()[0]
                            tag.SetLeaderEndCondition(tr, DB.LeaderEndCondition.Free)
                            tag.SetLeaderEnd(tr, anchor)
                            tag.SetLeaderElbow(tr, anchor) # Tirsakni nuqtaga yopishtiramiz
                        except:
                            # Revit 2021 va eski
                            tag.LeaderEndCondition = DB.LeaderEndCondition.Free
                            tag.LeaderEnd = anchor
                            tag.LeaderElbow = anchor
                    except Exception as pipe_err:
                        print("PIPE ERROR V2: " + str(pipe_err))
                        import traceback
                        traceback.print_exc()
    except Exception as e: print("GLOBAL ERROR V2: " + str(e))
