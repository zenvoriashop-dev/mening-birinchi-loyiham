# -*- coding: utf-8 -*-
"""
Smart Pipe Tagger V3 — Automated pipe tagging with professional leader control.
Works with Revit 2022+ (dual API support for leader management).
"""
import os
import json
import traceback
import clr

clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from System.Collections.ObjectModel import ObservableCollection

try:
    from pyrevit import revit, DB, forms, script
except ImportError:
    pass

# ═══════════════════════════════════════════════════
# SETTINGS PERSISTENCE
# ═══════════════════════════════════════════════════
CONFIG_PATH = os.path.join(os.path.expandvars('%USERPROFILE%'), 'SmartTaggerV3_Stable.json')

def load_cfg():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, 'r') as f: return json.load(f)
        except: pass
    return {}

def save_cfg(data):
    try:
        with open(CONFIG_PATH, 'w') as f: json.dump(data, f)
    except: pass

# ═══════════════════════════════════════════════════
# UI CLASSES
# ═══════════════════════════════════════════════════
class TagViewModel(object):
    """Wraps a FamilySymbol for display in the ComboBox."""
    def __init__(self, symbol):
        self.Symbol = symbol
        try: self.Name = "{}: {}".format(symbol.Family.Name, DB.Element.Name.GetValue(symbol))
        except: self.Name = symbol.Name

class SmartTaggerV3Window(forms.WPFWindow):
    """Main plugin window with all settings and controls."""
    def __init__(self, xaml_file):
        try:
            forms.WPFWindow.__init__(self, xaml_file)
            self._init_data()
            self._bind_events()
        except Exception as e:
            forms.alert("UI Error: " + str(e))
            traceback.print_exc()

    def _init_data(self):
        doc = revit.doc
        # Collect Pipe Tag families
        coll = DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol).OfCategory(DB.BuiltInCategory.OST_PipeTags)
        self.tag_list = [TagViewModel(s) for s in coll]
        self.tagTypeComboBox.ItemsSource = self.tag_list
        
        # Load persistent config
        c = load_cfg()
        for item in self.tag_list:
            if item.Name == c.get('tag', ''):
                self.tagTypeComboBox.SelectedItem = item; break
        
        self.txtOffset.Text = str(c.get('off', '5'))
        self.cb90Leader.IsChecked = c.get('90L', True)
        self.cbVertical.IsChecked = c.get('vert', False)
        self.cbCommonLine.IsChecked = c.get('common', False)
        self.cbOverlap.IsChecked = c.get('overlap', True)
        self.cbSkipTagged.IsChecked = c.get('skip', True)
        self.sliderLeaderLen.Value = c.get('leaderLen', 20)

        # Direction buttons — avval HAMMASINI o'chiramiz (XAML dirC ni default
        # belgilab qo'yadi), keyin saqlangan yo'nalishni yoqamiz. Aks holda ikki
        # tugma yonib qolar va _on_ok birinchi yonganni (dirC) olib, saqlangan
        # yo'nalish e'tiborsiz qolardi.
        self.dir_btns = [self.dirTL, self.dirT, self.dirTR, self.dirL, self.dirC, self.dirR, self.dirBL, self.dirB, self.dirBR]
        for b in self.dir_btns:
            b.IsChecked = False
        saved_dir = c.get('dir', 'dirC')
        match = None
        for b in self.dir_btns:
            if b.Name == saved_dir:
                match = b
                break
        (match or self.dirC).IsChecked = True

    def _bind_events(self):
        for b in self.dir_btns: b.Click += self._on_dir_click
        
        # Alignment buttons
        self.btnAlignLeft.Click += self._on_align_click
        self.btnAlignRight.Click += self._on_align_click
        self.btnAlignTop.Click += self._on_align_click
        self.btnAlignBottom.Click += self._on_align_click
        self.btnAlignCenterV.Click += self._on_align_click
        self.btnAlignCenterH.Click += self._on_align_click

        self.btnOk.Click += self._on_ok
        self.btnCancel.Click += lambda s,e: self.Close()
        self.btnClose.Click += lambda s,e: self.Close()

        # Sarlavha paneli orqali oynani sudrash (WindowStyle=None bo'lgani uchun)
        try:
            self.headerBar.MouseLeftButtonDown += self._on_drag
        except: pass

    def _on_drag(self, s, e):
        try: self.DragMove()
        except: pass

    def _on_dir_click(self, s, e):
        """Radio-button behavior for direction toggles."""
        for b in self.dir_btns:
            if b != s: b.IsChecked = False
        if not s.IsChecked: s.IsChecked = True

    def _on_align_click(self, s, e):
        """Tanlangan markalarni EKRAN o'qlari bo'yicha tekislaydi.
        Jahon X/Y emas, balki view.RightDirection (ekran gorizontali) va
        view.UpDirection (ekran vertikali) ishlatiladi -> Plan, Razrez va
        Fasadning hammasida to'g'ri ishlaydi."""
        doc = revit.doc
        selection = revit.uidoc.Selection.GetElementIds()
        tags = [doc.GetElement(i) for i in selection
                if isinstance(doc.GetElement(i), DB.IndependentTag)]
        if len(tags) < 2:
            forms.alert("Kamida 2 ta marka tanlang!")
            return

        view = doc.ActiveView
        right = view.RightDirection   # ekran gorizontal o'qi
        up = view.UpDirection         # ekran vertikal o'qi
        cmd = s.Name
        # CHAP/ONG/M-VERT -> gorizontal o'q; TEPA/PAST/M-GOR -> vertikal o'q
        horizontal = cmd in ("btnAlignLeft", "btnAlignRight", "btnAlignCenterV")
        axis = right if horizontal else up

        with revit.Transaction("Align Tags"):
            projs = [t.TagHeadPosition.DotProduct(axis) for t in tags]
            if cmd in ("btnAlignLeft", "btnAlignBottom"):
                target = min(projs)
            elif cmd in ("btnAlignRight", "btnAlignTop"):
                target = max(projs)
            else:  # M-VERT / M-GOR -> markaz (o'rtacha)
                target = sum(projs) / len(projs)
            for t, pr in zip(tags, projs):
                t.TagHeadPosition = t.TagHeadPosition + axis.Multiply(target - pr)

    def _on_ok(self, s, e):
        """Save settings and close dialog with success."""
        sel = self.tagTypeComboBox.SelectedItem
        if not sel: return
        
        active_dir = 'dirC'
        for b in self.dir_btns:
            if b.IsChecked: active_dir = b.Name; break

        # Save config for next session
        cfg = {
            'tag': sel.Name, 'off': self.txtOffset.Text,
            '90L': self.cb90Leader.IsChecked, 'vert': self.cbVertical.IsChecked,
            'common': self.cbCommonLine.IsChecked, 'overlap': self.cbOverlap.IsChecked,
            'skip': self.cbSkipTagged.IsChecked, 'dir': active_dir,
            'leaderLen': self.sliderLeaderLen.Value
        }
        save_cfg(cfg)

        # Export to main logic
        self.selected_symbol = sel.Symbol
        try:
            self.offset = float(self.txtOffset.Text)
        except:
            self.offset = 5.0
        self.active_dir = active_dir
        self.is_vertical = self.cbVertical.IsChecked
        self.use_common_line = self.cbCommonLine.IsChecked
        self.leader_ratio = self.sliderLeaderLen.Value / 100.0  # 0.0 to 1.0
        self.DialogResult = True
        self.Close()


# ═══════════════════════════════════════════════════
# GEOMETRY HELPERS
# ═══════════════════════════════════════════════════
def get_view_vec(view, name):
    """Get movement direction vector based on view orientation and button name."""
    up, right = view.UpDirection, view.RightDirection
    move_map = {
        'dirTL': up + right.Negate(), 'dirT': up, 'dirTR': up + right,
        'dirL': right.Negate(), 'dirC': None, 'dirR': right,
        'dirBL': up.Negate() + right.Negate(), 'dirB': up.Negate(), 'dirBR': up.Negate() + right
    }
    vec = move_map.get(name)
    return vec.Normalize() if vec else None


def get_leader_anchor(pipe, view, dir_vec):
    """
    Get the best point on the pipe for leader attachment.
    Instead of midpoint, uses the pipe endpoint closest to the tag direction.
    For 'PAST' direction → bottom of pipe. For 'TEPA' → top of pipe.
    """
    curve = pipe.Location.Curve
    p0 = curve.GetEndPoint(0)
    p1 = curve.GetEndPoint(1)
    mid = curve.Evaluate(0.5, True)
    
    if dir_vec is None:
        return mid  # Center placement, no leader
    
    # For vertical pipes in Elevation/Section views:
    # Pick the endpoint that is CLOSEST to where the tag will be placed
    # (i.e., bottom endpoint for PAST direction, top for TEPA)
    up = view.UpDirection
    # Compare endpoints along the UP direction to find which one aligns with tag direction
    up_val_0 = p0.X * up.X + p0.Y * up.Y + p0.Z * up.Z
    up_val_1 = p1.X * up.X + p1.Y * up.Y + p1.Z * up.Z
    dir_dot_up = dir_vec.DotProduct(up)
    
    if dir_dot_up < -0.1:
        # Direction is DOWN (PAST) → use the LOWER endpoint
        anchor = p0 if up_val_0 < up_val_1 else p1
    elif dir_dot_up > 0.1:
        # Direction is UP (TEPA) → use the UPPER endpoint
        anchor = p0 if up_val_0 > up_val_1 else p1
    else:
        # Direction is horizontal → use midpoint
        anchor = mid
    
    return anchor


# ═══════════════════════════════════════════════════
# COMMON ANCHOR LEVEL (qora nuqtalarni bir tekislikka)
# ═══════════════════════════════════════════════════
def _proj(p, axis):
    """Nuqtaning ixtiyoriy o'q (axis) bo'yicha proyeksiyasi (skalyar)."""
    return p.X * axis.X + p.Y * axis.Y + p.Z * axis.Z


def common_level_along(pipes, axis):
    """Tanlangan quvurlar uchun `axis` o'qi bo'yicha YAGONA umumiy darajani
    qaytaradi — qora nuqtalar shu darajada bir tekisda turadi. `axis` = teg
    chiqish yo'nalishi (dir_vec). Daraja hamma quvurning kesishish oralig'ida
    bo'lishi shart, aks holda None (har quvur o'z uchiga ulanadi).

    Qaytadi: teg tomoniga eng yaqin (axis bo'yicha eng katta) umumiy daraja —
    shunda vinoska kalta va parallel chiqadi. EKRAN o'qlari orqali ishlaydi,
    shu bois Plan / Razrez / Fasad — barchasi va 9 yo'nalishning hammasida
    bir xil to'g'ri ishlaydi."""
    lows, highs = [], []
    for p in pipes:
        try:
            c = p.Location.Curve
        except:
            return None
        v0 = _proj(c.GetEndPoint(0), axis)
        v1 = _proj(c.GetEndPoint(1), axis)
        lows.append(min(v0, v1))
        highs.append(max(v0, v1))
    lo, hi = max(lows), min(highs)         # hamma quvur uchun umumiy oraliq
    if lo > hi:
        return None                         # umumiy daraja yo'q
    return hi                               # teg tomoniga eng chetki umumiy daraja


def point_at_along(pipe, axis, level):
    """Quvur o'qida `axis` bo'yicha proyeksiyasi `level` bo'lgan nuqtani
    qaytaradi (oraliqdan tashqarisa uchiga qisib qo'yadi)."""
    c = pipe.Location.Curve
    p0, p1 = c.GetEndPoint(0), c.GetEndPoint(1)
    v0, v1 = _proj(p0, axis), _proj(p1, axis)
    if abs(v1 - v0) < 1e-9:
        return c.Evaluate(0.5, True)
    t = (level - v0) / (v1 - v0)
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return p0 + (p1 - p0).Multiply(t)


def screen_aabb(bbox, right, up):
    """Model bbox'ni EKRAN o'qlariga (right=gorizontal, up=vertikal)
    proyeksiya qilib (rmin, rmax, umin, umax) qaytaradi -> razrez/fasadda
    ustma-ustlikni to'g'ri aniqlash uchun."""
    mn, mx = bbox.Min, bbox.Max
    rs, us = [], []
    for x in (mn.X, mx.X):
        for y in (mn.Y, mx.Y):
            for z in (mn.Z, mx.Z):
                pr = x * right.X + y * right.Y + z * right.Z
                pu = x * up.X + y * up.Y + z * up.Z
                rs.append(pr)
                us.append(pu)
    return (min(rs), max(rs), min(us), max(us))


def _aabb_overlap(a, b):
    """Ikki ekran-AABB kesishadimi? a,b = (rmin,rmax,umin,umax)."""
    return a[0] < b[1] and a[1] > b[0] and a[2] < b[3] and a[3] > b[2]


# ═══════════════════════════════════════════════════
# LEADER SETUP (Revit 2022/2023+ dual support)
# ═══════════════════════════════════════════════════
def setup_leader(tag, anchor, target, elbow, view, dir_vec):
    """
    Set up leader line with proper anchor, elbow and head position.
    Tries Revit 2023+ API first, then falls back to Revit 2022 API.
    """
    tag.HasLeader = True
    leader_ok = False
    
    # === Attempt 1: Revit 2023+ API ===
    try:
        refs = tag.GetTaggedReferences()
        if refs and refs.Count > 0:
            tr = refs[0]
            tag.SetLeaderEndCondition(tr, DB.LeaderEndCondition.Free)
            tag.SetLeaderEnd(tr, anchor)
            tag.SetLeaderElbow(tr, elbow)
            leader_ok = True
    except:
        leader_ok = False
    
    # === Attempt 2: Revit 2022 API (direct properties) ===
    if not leader_ok:
        try:
            tag.LeaderEndCondition = DB.LeaderEndCondition.Free
            tag.LeaderEnd = anchor
            tag.LeaderElbow = elbow
            leader_ok = True
        except Exception as e2:
            print("Leader API error: " + str(e2))
    
    # === CRITICAL: Force TagHeadPosition after leader setup ===
    # Revit 2022 auto-adjusts head position when LeaderEnd changes
    try:
        tag.TagHeadPosition = target
    except:
        pass
    
    return leader_ok


# ═══════════════════════════════════════════════════
# MAIN TAGGING LOGIC
# ═══════════════════════════════════════════════════
def main():
    xaml = script.get_bundle_file('ui.xaml')
    win = SmartTaggerV3Window(xaml)
    if not win.ShowDialog(): return

    doc = revit.doc
    view = doc.ActiveView
    scale = view.Scale
    
    selection = revit.uidoc.Selection.GetElementIds()
    pipes = [doc.GetElement(i) for i in selection if isinstance(doc.GetElement(i), DB.MEPCurve)]
    
    if not pipes:
        forms.alert("Iltimos, quvurlarni tanlang!")
        return

    # ─── Constants ───
    model_offset = (win.offset * scale) / 304.8  # mm → feet
    dir_vec = get_view_vec(view, win.active_dir)
    tag_orient = DB.TagOrientation.Vertical if win.is_vertical else DB.TagOrientation.Horizontal
    placed_boxes = []
    # elbow joyi: anchor->target oralig'ida (xavfsiz oraliqqa qisamiz, aks holda
    # elbow anchor yoki head ustiga tushib Revit'ni xato beradi)
    leader_ratio = min(0.85, max(0.15, win.leader_ratio))

    # ─── Common Line ───
    # Hamma qora nuqta (vinoska uchi) dir_vec o'qi bo'yicha bitta umumiy
    # darajada turadi -> vinoskalar parallel va teng. EKRAN o'qlari (dir_vec)
    # orqali ishlagani uchun 9 yo'nalishning HAMMASIDA (chap/o'ng/diagonal
    # ham) va Plan/Razrez/Fasadda bir xil to'g'ri ishlaydi.
    use_common = bool(win.use_common_line and dir_vec is not None)
    common_level = common_level_along(pipes, dir_vec) if use_common else None

    # ─── Tagging loop ───
    with revit.Transaction("Smart Pipe Tag V3"):
        if not win.selected_symbol.IsActive: win.selected_symbol.Activate()

        for pipe in pipes:
            try:
                # Skip already tagged pipes
                if win.cbSkipTagged.IsChecked:
                    if any(isinstance(doc.GetElement(d), DB.IndependentTag) for d in pipe.GetDependentElements(None)):
                        continue

                # Qora nuqta (vinoska uchi). Umumiy daraja bo'lsa -> shu
                # darajada (hamma bir tekisda); aks holda quvur uchidan.
                if common_level is not None:
                    anchor = point_at_along(pipe, dir_vec, common_level)
                else:
                    anchor = get_leader_anchor(pipe, view, dir_vec)

                # Teg boshi: nuqtadan dir_vec yo'nalishida model_offset masofada.
                # Bu HAMMA yo'nalishda (gorizontal/vertikal/diagonal) ishlaydi:
                # anchor umumiy darajada bo'lgani uchun boshlar ham avtomatik
                # bitta umumiy chiziqda tekislanadi.
                if dir_vec is not None:
                    target = anchor + dir_vec.Multiply(model_offset)
                else:
                    target = anchor

                # Create the tag
                has_leader = dir_vec is not None
                tag = DB.IndependentTag.Create(doc, win.selected_symbol.Id, view.Id, DB.Reference(pipe), has_leader, tag_orient, target)

                # ─── Boshlang'ich (to'g'ri) lider ─── yakuniy tirsak teg
                # joylashgandan keyin qayta hisoblanadi.
                if has_leader:
                    setup_leader(tag, anchor, target,
                                 anchor + (target - anchor).Multiply(leader_ratio),
                                 view, dir_vec)
                else:
                    tag.HasLeader = False

                rr, uu = view.RightDirection, view.UpDirection
                # Vinoskaga PERPENDIKULYAR birlik vektor (view tekisligida
                # dir_vec ni 90° burib olamiz). Teglar SHU o'q bo'ylab
                # stack qilinadi va tirsakning birinchi segmenti shu yo'nalishda
                # -> 9 ta yo'nalishning HAMMASI (diagonal ham) bir xil toza L.
                perp_vec = None
                if has_leader:
                    da = dir_vec.DotProduct(rr)
                    db = dir_vec.DotProduct(uu)
                    pv = rr.Multiply(-db) + uu.Multiply(da)   # 90° burilgan
                    pl = pv.GetLength()
                    perp_vec = pv.Multiply(1.0 / pl) if pl > 1e-9 else uu

                # ─── Ustma-ustlik: teglarni perp_vec bo'ylab taqsimlaymiz.
                # Qadam teg o'lchamiga (perp_vec bo'yicha proyeksiya) moslab ->
                # bir urinishda toza ajraladi. (Common Line yoqilganda o'chiq.) ───
                if has_leader and win.cbOverlap.IsChecked and not use_common:
                    doc.Regenerate()
                    bbox = tag.get_BoundingBox(view)
                    if bbox:
                        ab = screen_aabb(bbox, rr, uu)
                        tries = 0
                        while any(_aabb_overlap(ab, b) for b in placed_boxes) and tries < 14:
                            # AABB ning perp_vec bo'yicha kengligi (aniq proyeksiya)
                            ext = abs(perp_vec.DotProduct(rr)) * (ab[1] - ab[0]) \
                                + abs(perp_vec.DotProduct(uu)) * (ab[3] - ab[2])
                            step = ext * 0.7 + abs(model_offset) * 0.1
                            if step < 1e-4:
                                step = abs(model_offset) * 0.3 + 0.05
                            DB.ElementTransformUtils.MoveElement(doc, tag.Id, perp_vec.Multiply(step))
                            doc.Regenerate()
                            bbox = tag.get_BoundingBox(view)
                            if not bbox:
                                break
                            ab = screen_aabb(bbox, rr, uu)
                            tries += 1
                        placed_boxes.append(ab)

                # ─── Yakuniy 90° tirsak ─── qora nuqta ASL joyida (quvurda),
                # teg boshi YAKUNIY (siljitilgan) joyida. MoveElement liderning
                # quvur-uchini ham sudraydi, shu bois bu yerda uni qaytadan
                # asl `anchor`ga biriktiramiz -> qora nuqta quvurda qoladi.
                if has_leader:
                    head = tag.TagHeadPosition
                    diff = head - anchor
                    if win.cb90Leader.IsChecked:
                        # 1-segment perp_vec bo'yicha, 2-segment (teg ichiga
                        # "qo'nish") dir_vec bo'yicha -> ortonormal bazis tufayli
                        # aniq 90° L (cardinal ham, diagonal ham).
                        elbow = anchor + perp_vec.Multiply(diff.DotProduct(perp_vec))
                        if (elbow - anchor).GetLength() < 1e-4 or (head - elbow).GetLength() < 1e-4:
                            elbow = anchor + diff.Multiply(0.5)   # perp ~0 -> to'g'ri lider
                    else:
                        elbow = anchor + diff.Multiply(leader_ratio)
                    setup_leader(tag, anchor, head, elbow, view, dir_vec)
            except Exception as e:
                print("Tag error for pipe {}: {}".format(pipe.Id, str(e)))

if __name__ == '__main__':
    try: main()
    except Exception:
        traceback.print_exc()
