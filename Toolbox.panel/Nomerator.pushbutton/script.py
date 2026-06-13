# -*- coding: utf-8 -*-
"""NOMERATOR — Varoqlarni professional tarzda qayta raqamlash (Fluent/Win11 UI)."""
__title__  = "Nomerator"
__author__ = "HeatingAutomation"
__doc__    = "Varoqlarni saralab qayta raqamlash — Nomerator"

import clr
import os
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')
clr.AddReference('System.Xml')

import System
from System.Windows import Point, DragDrop, DragDropEffects, DataFormats, Thickness
from System.Windows.Controls import (
    Grid, ColumnDefinition, TextBlock, CheckBox,
    TextBox as WpfTextBox, ComboBoxItem,
)
from System.Windows.Media import SolidColorBrush, BrushConverter, FontFamily
from System.Windows.Input import MouseButtonState, Key, Keyboard, ModifierKeys

from pyrevit import revit, forms, script
from pyrevit.forms import WPFWindow

from nomerator_core import (
    logger, save_settings, load_settings,
    has_undo_data, apply_undo, apply_renumbering,
    get_all_sheets, get_selected_sheet_ids, sort_sheets, _natural_key,
    format_number, get_zero_padding, SEPARATOR_MAP,
)

_bc = BrushConverter()

# ── Fluent palette (script tomonidagi ranglar) ──
C_ACCENT   = "#0067C0"
C_ACCENTBG = "#E8F1FB"
C_DARK     = "#1A1A1A"
C_MUTED    = "#606060"
C_FAINT    = "#A0A0A0"
C_ARROW    = "#C8C8C8"
C_DANGER   = "#C42B1C"
C_OK       = "#107C10"
_MONO = FontFamily("Consolas")


def _brush(hexstr):
    return _bc.ConvertFromString(hexstr)


class NomeratorWindow(WPFWindow):
    def __init__(self, xaml_file, doc, uidoc):
        WPFWindow.__init__(self, xaml_file)
        self.doc = doc
        self.uidoc = uidoc
        self.is_cancelled = True
        self.all_sheets = []
        self.display_sheets = []
        self._updating_ui = False
        self._drag_start_point = None
        self._drag_source_indices = []
        self._drop_target_idx = -1
        self._has_conflicts = False
        self._load_sheets()
        self._apply_saved_settings()
        self._setup_events()
        self._refresh_list()

    # ── DATA ─────────────────────────────────────────
    def _load_sheets(self):
        self.all_sheets = get_all_sheets(self.doc)
        if self.all_sheets:
            self.all_sheets = sort_sheets(self.all_sheets, 0)
            self.lblSheetCount.Text = u"{} varoq".format(len(self.all_sheets))
        self._populate_sections()

    def _populate_sections(self):
        """cbSection: 'Hammasi' + modeldagi browser bo'limlari (tabiiy tartibda)."""
        self.cbSection.Items.Clear()
        it_all = ComboBoxItem()
        it_all.Content = u"Hammasi"
        self.cbSection.Items.Add(it_all)
        seen = set()
        groups = []
        for s in self.all_sheets:
            g = s.browser_group or u"(bo'limsiz)"
            if g not in seen:
                seen.add(g)
                groups.append(g)
        for g in sorted(groups, key=_natural_key):
            it = ComboBoxItem()
            it.Content = g
            self.cbSection.Items.Add(it)
        self.cbSection.SelectedIndex = 0

    def _apply_saved_settings(self):
        s = load_settings(self.doc)
        if not s:
            return
        self._updating_ui = True
        try:
            si = s.get("sort_index", 0)
            if 0 <= si < self.cbSortType.Items.Count:
                self.cbSortType.SelectedIndex = si
            self.tbStartNumber.Text = str(s.get("start_number", "1"))
            self.tbPrefix.Text = s.get("prefix", "")
            self.tbSuffix.Text = s.get("suffix", "")
            sep_i = s.get("separator_index", 0)
            if 0 <= sep_i < self.cbSeparator.Items.Count:
                self.cbSeparator.SelectedIndex = sep_i
            zp_i = s.get("zero_pad_index", 1)
            if 0 <= zp_i < self.cbZeroPad.Items.Count:
                self.cbZeroPad.SelectedIndex = zp_i
            st_i = s.get("step_index", 0)
            if 0 <= st_i < self.cbStep.Items.Count:
                self.cbStep.SelectedIndex = st_i
            self.chkExcludeUnlisted.IsChecked = s.get("exclude_unlisted", True)
            sec = s.get("section", u"Hammasi")
            for i in range(self.cbSection.Items.Count):
                if self.cbSection.Items[i].Content == sec:
                    self.cbSection.SelectedIndex = i
                    break
            # oyna o'lchami/joyi xotirasi
            self._restore_window_bounds(s)
        except Exception:
            pass
        finally:
            self._updating_ui = False

    def _restore_window_bounds(self, s):
        try:
            w = float(s.get("win_w", 0))
            h = float(s.get("win_h", 0))
            if w >= self.MinWidth and h >= self.MinHeight:
                self.Width = w
                self.Height = h
            vw = System.Windows.SystemParameters.VirtualScreenWidth
            vh = System.Windows.SystemParameters.VirtualScreenHeight
            l = float(s.get("win_left", -99999))
            t = float(s.get("win_top", -99999))
            if -50 <= l <= vw - 100 and -50 <= t <= vh - 100:
                self.WindowStartupLocation = System.Windows.WindowStartupLocation.Manual
                self.Left = l
                self.Top = t
        except Exception:
            pass

    def _save_current_settings(self):
        data = {
            "sort_index": self.cbSortType.SelectedIndex,
            "start_number": self.tbStartNumber.Text.strip(),
            "prefix": self.tbPrefix.Text or "",
            "suffix": self.tbSuffix.Text or "",
            "separator_index": self.cbSeparator.SelectedIndex,
            "zero_pad_index": self.cbZeroPad.SelectedIndex,
            "step_index": self.cbStep.SelectedIndex,
            "exclude_unlisted": bool(self.chkExcludeUnlisted.IsChecked),
            "section": (self.cbSection.SelectedItem.Content
                        if self.cbSection.SelectedItem else u"Hammasi"),
        }
        try:
            data["win_w"] = float(self.ActualWidth)
            data["win_h"] = float(self.ActualHeight)
            data["win_left"] = float(self.Left)
            data["win_top"] = float(self.Top)
        except Exception:
            pass
        save_settings(self.doc, data)

    # ── EVENTS ───────────────────────────────────────
    def _setup_events(self):
        self.btnApply.Click += self._on_apply
        self.btnCancel.Click += self._on_cancel
        self.btnClose.Click += self._on_cancel
        self.btnMoveUp.Click += self._on_move_up
        self.btnMoveDown.Click += self._on_move_down
        self.btnUndo.Click += self._on_undo
        self.btnSelectAll.Click += self._on_select_all
        self.btnDeselectAll.Click += self._on_deselect_all
        self.btnUndo.IsEnabled = has_undo_data(self.doc)
        for ctrl in [self.cbSortType, self.cbZeroPad, self.cbStep, self.cbSeparator]:
            ctrl.SelectionChanged += self._on_settings_changed
        for ctrl in [self.tbStartNumber, self.tbPrefix, self.tbSuffix]:
            ctrl.TextChanged += self._on_settings_changed
        self.tbSearch.TextChanged += self._on_settings_changed
        self.chkExcludeUnlisted.Checked += self._on_settings_changed
        self.chkExcludeUnlisted.Unchecked += self._on_settings_changed
        self.cbSection.SelectionChanged += self._on_settings_changed
        self.lstSheets.PreviewMouseLeftButtonDown += self._on_mouse_down
        self.lstSheets.PreviewMouseMove += self._on_mouse_move
        self.lstSheets.Drop += self._on_drop
        self.lstSheets.DragOver += self._on_drag_over
        self.lstSheets.DragLeave += self._on_drag_leave
        # oyna: sudrash + klaviatura
        try:
            self.headerBar.MouseLeftButtonDown += self._on_drag_window
        except Exception:
            pass
        self.PreviewKeyDown += self._on_key

    def _on_settings_changed(self, sender, e):
        if not self._updating_ui:
            self._refresh_list()

    def _on_drag_window(self, sender, e):
        try:
            self.DragMove()
        except Exception:
            pass

    def _on_key(self, sender, e):
        ctrl = (Keyboard.Modifiers & ModifierKeys.Control) == ModifierKeys.Control
        if e.Key == Key.Escape:
            self._on_cancel(None, None)
        elif ctrl and e.Key == Key.Up:
            e.Handled = True
            self._on_move_up(None, None)
        elif ctrl and e.Key == Key.Down:
            e.Handled = True
            self._on_move_down(None, None)
        elif e.Key == Key.Enter:
            fe = Keyboard.FocusedElement
            if not isinstance(fe, WpfTextBox):
                self._on_apply(None, None)

    # ── LIST REFRESH ─────────────────────────────────
    def _refresh_list(self):
        self._updating_ui = True
        try:
            sort_idx = self.cbSortType.SelectedIndex
            if sort_idx == 5:  # Revit'da tanlangan
                sel_ids = get_selected_sheet_ids(self.uidoc)
                base = [s for s in self.all_sheets if s.element_id.IntegerValue in sel_ids]
            elif sort_idx == 4:  # qo'lda tartib — joriy tartibni saqlaymiz
                base = list(self.all_sheets)
            else:
                self.all_sheets = sort_sheets(self.all_sheets, sort_idx)
                base = list(self.all_sheets)

            exclude = self.chkExcludeUnlisted.IsChecked
            filtered = [s for s in base if s.appears_in_list] if exclude else list(base)
            # BO'LIM filtri: tanlangan bo'lim varoqlarini ko'rsatamiz (Hammasi = barchasi)
            if self.cbSection.SelectedIndex > 0 and self.cbSection.SelectedItem is not None:
                sec = self.cbSection.SelectedItem.Content
                filtered = [s for s in filtered
                            if (s.browser_group or u"(bo'limsiz)") == sec]
            search = (self.tbSearch.Text or "").strip().lower()
            if search:
                filtered = [s for s in filtered
                            if search in s.name.lower() or search in s.old_number.lower()]
            self.display_sheets = filtered

            start = self._get_start_number()
            prefix = self.tbPrefix.Text or ""
            suffix = self.tbSuffix.Text or ""
            sep = SEPARATOR_MAP.get(self.cbSeparator.SelectedIndex, "")
            zp = get_zero_padding(self.cbZeroPad.SelectedIndex)
            step = self._get_step()

            # Raqamlash — UZLUKSIZ (01…N), global prefiks bilan.
            ci = 0
            for s in self.display_sheets:
                if s.is_checked:
                    if s.manual_number:
                        s.new_number = s.manual_number
                    else:
                        s.new_number = format_number(ci, prefix, suffix, sep, zp, step, start)
                    ci += 1
                else:
                    s.new_number = s.old_number

            self._detect_conflicts()

            # render
            self.lstSheets.Items.Clear()
            for s in self.display_sheets:
                self.lstSheets.Items.Add(self._make_item(s))

            self._update_preview(prefix, suffix, sep, zp, step, start)
            self._update_status()
        except Exception as e:
            logger.error("Refresh xato: {}".format(str(e)))
        finally:
            self._updating_ui = False

    def _detect_conflicts(self):
        """Yangi raqam o'zgarmaydigan varoq bilan band yoki o'zaro takror bo'lsa belgilaydi."""
        changing = set()
        for s in self.display_sheets:
            if s.is_checked:
                changing.add(id(s))
        # modelda qoladigan (o'zgarmaydigan) raqamlar
        fixed_numbers = set()
        for s in self.all_sheets:
            if id(s) in changing:
                continue  # bu varoq raqami bo'shaydi
            fixed_numbers.add(s.old_number)
        # tanlanganlar orasidagi takror
        new_counts = {}
        for s in self.display_sheets:
            if s.is_checked:
                new_counts[s.new_number] = new_counts.get(s.new_number, 0) + 1
        conflicts = 0
        for s in self.display_sheets:
            s.has_conflict = False
            if s.is_checked:
                nn = s.new_number
                if not nn or not nn.strip():
                    s.has_conflict = True
                elif nn in fixed_numbers:
                    s.has_conflict = True
                elif new_counts.get(nn, 0) > 1:
                    s.has_conflict = True
                if s.has_conflict:
                    conflicts += 1
        self._has_conflicts = conflicts > 0
        self._conflict_count = conflicts

    def _update_status(self):
        total = len(self.display_sheets)
        checked = sum(1 for s in self.display_sheets if s.is_checked)
        changed = sum(1 for s in self.display_sheets
                      if s.is_checked and s.new_number != s.old_number)
        if self._has_conflicts:
            self.lblStatus.Text = u"⚠ {} ta to'qnashuv — raqamni tuzating".format(self._conflict_count)
            self.lblStatus.Foreground = _brush(C_DANGER)
            self.btnApply.IsEnabled = False
        else:
            self.lblStatus.Text = u"Tanlangan: {} / {}  ·  {} ta o'zgaradi".format(checked, total, changed)
            self.lblStatus.Foreground = _brush(C_MUTED)
            self.btnApply.IsEnabled = changed > 0

    # ── ROW BUILDERS ─────────────────────────────────
    def _make_item(self, sheet):
        grid = Grid()
        grid.Tag = sheet
        for w in (26, 70, -1, 22, 80):
            cd = ColumnDefinition()
            if w < 0:
                cd.Width = System.Windows.GridLength(1, System.Windows.GridUnitType.Star)
            else:
                cd.Width = System.Windows.GridLength(w)
            grid.ColumnDefinitions.Add(cd)

        chk = CheckBox()
        chk.IsChecked = sheet.is_checked
        chk.VerticalAlignment = System.Windows.VerticalAlignment.Center
        chk.Tag = sheet
        chk.Checked += self._on_chk
        chk.Unchecked += self._on_unchk
        Grid.SetColumn(chk, 0)
        grid.Children.Add(chk)

        tb_old = TextBlock()
        tb_old.Text = sheet.old_number
        tb_old.FontSize = 12
        tb_old.FontFamily = _MONO
        tb_old.Foreground = _brush(C_MUTED)
        tb_old.VerticalAlignment = System.Windows.VerticalAlignment.Center
        tb_old.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis
        Grid.SetColumn(tb_old, 1)
        grid.Children.Add(tb_old)

        tb_name = TextBlock()
        tb_name.Text = sheet.name
        tb_name.FontSize = 12
        tb_name.Foreground = _brush(C_DARK)
        tb_name.VerticalAlignment = System.Windows.VerticalAlignment.Center
        tb_name.Margin = Thickness(8, 0, 6, 0)
        tb_name.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis
        if not sheet.appears_in_list:
            tb_name.Foreground = _brush(C_FAINT)
            tb_name.FontStyle = System.Windows.FontStyles.Italic
        Grid.SetColumn(tb_name, 2)
        grid.Children.Add(tb_name)

        tb_arr = TextBlock()
        tb_arr.Text = u"→"
        tb_arr.FontSize = 12
        tb_arr.Foreground = _brush(C_ARROW)
        tb_arr.HorizontalAlignment = System.Windows.HorizontalAlignment.Center
        tb_arr.VerticalAlignment = System.Windows.VerticalAlignment.Center
        Grid.SetColumn(tb_arr, 3)
        grid.Children.Add(tb_arr)

        tb_new = TextBlock()
        tb_new.Text = sheet.new_number
        tb_new.FontSize = 12
        tb_new.FontWeight = System.Windows.FontWeights.SemiBold
        tb_new.FontFamily = _MONO
        tb_new.VerticalAlignment = System.Windows.VerticalAlignment.Center
        tb_new.TextTrimming = System.Windows.TextTrimming.CharacterEllipsis
        if sheet.has_conflict:
            tb_new.Foreground = _brush(C_DANGER)
        elif sheet.is_checked and sheet.new_number != sheet.old_number:
            tb_new.Foreground = _brush(C_ACCENT)
        else:
            tb_new.Foreground = _brush(C_FAINT)
        tb_new.Tag = sheet
        tb_new.Cursor = System.Windows.Input.Cursors.Hand
        tb_new.ToolTip = (u"Qo'lda kiritilgan (2 marta bosib o'zgartiring)"
                          if sheet.manual_number else u"2 marta bosib qo'lda raqam kiriting")
        tb_new.MouseLeftButtonDown += self._on_new_dblclick
        Grid.SetColumn(tb_new, 4)
        grid.Children.Add(tb_new)
        return grid

    def _on_new_dblclick(self, sender, e):
        if e.ClickCount != 2:
            return
        e.Handled = True
        sheet = sender.Tag
        if sheet is None:
            return
        cur = sheet.manual_number if sheet.manual_number else sheet.new_number
        try:
            val = forms.ask_for_string(default=cur,
                                       prompt=u"Yangi raqam (bo'sh = avtomatikga qaytadi):",
                                       title=u"Qo'lda raqam")
        except Exception:
            val = None
        if val is None:
            return
        val = val.strip()
        sheet.manual_number = val if val else None
        if val and not sheet.is_checked:
            sheet.is_checked = True
        self._refresh_list()

    def _on_chk(self, sender, e):
        if sender.Tag:
            sender.Tag.is_checked = True
        self._refresh_list()

    def _on_unchk(self, sender, e):
        if sender.Tag:
            sender.Tag.is_checked = False
        self._refresh_list()

    def _on_select_all(self, sender, e):
        for s in self.display_sheets:
            s.is_checked = True
        self._refresh_list()

    def _on_deselect_all(self, sender, e):
        for s in self.display_sheets:
            s.is_checked = False
        self._refresh_list()

    # ── MOVE (ko'p qatorni birga surish) ─────────────
    def _selected_display_indices(self):
        idxs = []
        for j in range(self.lstSheets.SelectedItems.Count):
            si = self.lstSheets.SelectedItems[j]
            if hasattr(si, 'Tag') and si.Tag and si.Tag in self.display_sheets:
                idxs.append(self.display_sheets.index(si.Tag))
        return sorted(idxs)

    def _move_selected(self, delta):
        idxs = self._selected_display_indices()
        if not idxs:
            return
        if delta < 0 and idxs[0] <= 0:
            return
        if delta > 0 and idxs[-1] >= len(self.display_sheets) - 1:
            return
        self._set_manual_sort()
        moved = [self.display_sheets[i] for i in idxs]
        for i in reversed(idxs):
            self.display_sheets.pop(i)
        insert_at = (idxs[0] - 1) if delta < 0 else (idxs[0] + 1)
        for k, s in enumerate(moved):
            self.display_sheets.insert(insert_at + k, s)
        self._sync_all_from_display()
        self._refresh_list()
        self._reselect(moved)

    def _on_move_up(self, sender, e):
        self._move_selected(-1)

    def _on_move_down(self, sender, e):
        self._move_selected(+1)

    def _sync_all_from_display(self):
        rest = [s for s in self.all_sheets if s not in self.display_sheets]
        self.all_sheets = list(self.display_sheets) + rest

    def _reselect(self, sheets):
        try:
            self.lstSheets.SelectedItems.Clear()
            for i in range(self.lstSheets.Items.Count):
                it = self.lstSheets.Items[i]
                if hasattr(it, 'Tag') and it.Tag in sheets:
                    self.lstSheets.SelectedItems.Add(it)
        except Exception:
            pass

    def _set_manual_sort(self):
        self._updating_ui = True
        try:
            self.cbSortType.SelectedIndex = 4
        finally:
            self._updating_ui = False

    # ── DRAG & DROP ──────────────────────────────────
    def _item_index_at_point(self, pt):
        for i in range(self.lstSheets.Items.Count):
            try:
                c = self.lstSheets.ItemContainerGenerator.ContainerFromIndex(i)
                if c is not None:
                    p = c.TranslatePoint(Point(0, 0), self.lstSheets)
                    r = System.Windows.Rect(p, System.Windows.Size(c.ActualWidth, c.ActualHeight))
                    if r.Contains(pt):
                        return i
            except Exception:
                pass
        return -1

    def _on_mouse_down(self, sender, e):
        self._drag_start_point = e.GetPosition(self.lstSheets)
        self._drag_source_indices = []
        idx = self._item_index_at_point(self._drag_start_point)
        if idx >= 0:
            panel = self.lstSheets.Items[idx]
            if hasattr(panel, 'Tag') and panel.Tag is not None:
                sel = []
                for j in range(self.lstSheets.SelectedItems.Count):
                    si = self.lstSheets.SelectedItems[j]
                    if hasattr(si, 'Tag') and si.Tag and si.Tag in self.display_sheets:
                        sel.append(self.display_sheets.index(si.Tag))
                if not sel and panel.Tag in self.display_sheets:
                    sel = [self.display_sheets.index(panel.Tag)]
                self._drag_source_indices = sel

    def _on_mouse_move(self, sender, e):
        if self._drag_start_point is None or not self._drag_source_indices:
            return
        if e.LeftButton != MouseButtonState.Pressed:
            self._drag_start_point = None
            return
        cp = e.GetPosition(self.lstSheets)
        if abs(cp.X - self._drag_start_point.X) < 6 and abs(cp.Y - self._drag_start_point.Y) < 6:
            return
        dragged = [self.display_sheets[i] for i in self._drag_source_indices
                   if 0 <= i < len(self.display_sheets)]
        try:
            data = System.Windows.DataObject(
                DataFormats.Text, ",".join(str(i) for i in self._drag_source_indices))
            self._set_rows_dragging(dragged, True)
            DragDrop.DoDragDrop(self.lstSheets, data, DragDropEffects.Move)
        except Exception:
            pass
        finally:
            self._set_rows_dragging(dragged, False)
            self._drag_start_point = None
            self._clear_drop_indicator()

    def _set_rows_dragging(self, sheets, on):
        """Surilayotgan qatorlarni xira (yarim shaffof) qilib belgilaydi."""
        try:
            for i in range(self.lstSheets.Items.Count):
                it = self.lstSheets.Items[i]
                if hasattr(it, 'Tag') and it.Tag is not None and it.Tag in sheets:
                    c = self.lstSheets.ItemContainerGenerator.ContainerFromIndex(i)
                    if c is not None:
                        c.Opacity = 0.45 if on else 1.0
        except Exception:
            pass

    def _on_drag_over(self, sender, e):
        e.Effects = DragDropEffects.Move
        e.Handled = True
        idx = self._item_index_at_point(e.GetPosition(self.lstSheets))
        self._show_drop_indicator(idx)

    def _on_drag_leave(self, sender, e):
        self._clear_drop_indicator()

    def _show_drop_indicator(self, target_idx):
        self._clear_drop_indicator()
        if target_idx < 0 or target_idx >= self.lstSheets.Items.Count:
            return
        try:
            c = self.lstSheets.ItemContainerGenerator.ContainerFromIndex(target_idx)
            if c is not None:
                c.BorderBrush = _brush(C_ACCENT)
                c.BorderThickness = Thickness(0, 3, 0, 0)
                self._drop_target_idx = target_idx
        except Exception:
            pass

    def _clear_drop_indicator(self):
        if self._drop_target_idx >= 0:
            try:
                c = self.lstSheets.ItemContainerGenerator.ContainerFromIndex(self._drop_target_idx)
                if c is not None:
                    c.BorderBrush = None
                    c.BorderThickness = Thickness(0)
            except Exception:
                pass
            self._drop_target_idx = -1

    def _on_drop(self, sender, e):
        self._clear_drop_indicator()
        try:
            src_str = e.Data.GetData(DataFormats.Text)
            src_indices = sorted([int(x) for x in src_str.split(",")], reverse=True)
        except Exception:
            return
        tgt_list_idx = self._item_index_at_point(e.GetPosition(self.lstSheets))
        if tgt_list_idx < 0:
            return
        tgt_panel = self.lstSheets.Items[tgt_list_idx]
        if not hasattr(tgt_panel, 'Tag') or tgt_panel.Tag is None:
            return
        tgt_sheet = tgt_panel.Tag
        if tgt_sheet not in self.display_sheets:
            return
        self._set_manual_sort()
        moved = []
        for si in src_indices:
            if 0 <= si < len(self.display_sheets):
                moved.insert(0, self.display_sheets[si])
                self.display_sheets.pop(si)
        if tgt_sheet in self.display_sheets:
            tgt_idx = self.display_sheets.index(tgt_sheet)
        else:
            tgt_idx = len(self.display_sheets)
        for i, s in enumerate(moved):
            self.display_sheets.insert(tgt_idx + i, s)
        # all_sheets tartibini display tartibiga moslaymiz (qo'lda rejim)
        rest = [s for s in self.all_sheets if s not in self.display_sheets]
        self.all_sheets = list(self.display_sheets) + rest
        self._refresh_list()

    # ── HELPERS ──────────────────────────────────────
    def _update_preview(self, prefix, suffix, sep, zp, step, start):
        samples = [format_number(i, prefix, suffix, sep, zp, step, start) for i in range(4)]
        self.lblFormatPreview.Text = ", ".join(samples) + ", ..."

    def _get_start_number(self):
        try:
            t = self.tbStartNumber.Text.strip()
            return int(t) if t else 1
        except ValueError:
            return 1

    def _get_step(self):
        try:
            item = self.cbStep.SelectedItem
            return int(item.Content.strip()) if item else 1
        except (ValueError, AttributeError):
            return 1

    # ── BUTTONS ──────────────────────────────────────
    def _on_apply(self, sender, e):
        if self._has_conflicts:
            self.lblStatus.Text = u"⚠ To'qnashuvlarni avval tuzating!"
            self.lblStatus.Foreground = _brush(C_DANGER)
            return
        plan = self.get_renumber_plan()
        if not plan:
            self.lblStatus.Text = u"O'zgariladigan varoq yo'q!"
            self.lblStatus.Foreground = _brush(C_DANGER)
            return
        self._save_current_settings()
        self.Hide()
        ok, err_msg = apply_renumbering(self.doc, plan)
        if ok > 0:
            self.lblStatus.Text = u"{} varoq raqamlandi!".format(ok)
            self.lblStatus.Foreground = _brush(C_OK)
            self.is_cancelled = False
            self.Close()
        else:
            self.lblStatus.Text = err_msg if err_msg else u"Xatolik yuz berdi!"
            self.lblStatus.Foreground = _brush(C_DANGER)
            self.ShowDialog()

    def _on_cancel(self, sender, e):
        self._save_current_settings()
        self.is_cancelled = True
        self.Close()

    def _on_undo(self, sender, e):
        self.Hide()
        if apply_undo(self.doc):
            self.is_cancelled = True
            self.Close()
        else:
            self.Show()

    def get_renumber_plan(self):
        plan = []
        for s in self.display_sheets:
            if s.is_checked and s.new_number != s.old_number:
                plan.append((s, s.new_number))
        return plan


# ═══════════════════════════════════════════════════
#  MAIN
# ═══════════════════════════════════════════════════
def main():
    from nomerator_core import FilteredElementCollector, BuiltInCategory
    d = revit.doc
    uidoc = revit.uidoc
    count = (FilteredElementCollector(d)
             .OfCategory(BuiltInCategory.OST_Sheets)
             .WhereElementIsNotElementType()
             .GetElementCount())
    if count == 0:
        forms.alert(u"Modelda varoqlar topilmadi!", title="Nomerator", warn_icon=True)
        return
    ui_file = script.get_bundle_file('ui.xaml')
    window = NomeratorWindow(ui_file, d, uidoc)
    window.ShowDialog()


try:
    main()
except Exception as e:
    import traceback
    err_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nomerator_error.txt')
    try:
        with open(err_path, 'w') as f:
            f.write(traceback.format_exc())
    except Exception:
        pass
    forms.alert(u"Nomerator xatolik!\n\n{}\n\nBatafsil: nomerator_error.txt".format(str(e)),
                title=u"Nomerator — Xatolik", warn_icon=True)
