# -*- coding: utf-8 -*-
"""
Build Tag — TAG MASTER uslubidagi marka vositasi.
Modeless oyna: oyna ochiq turib element/marka tanlanadi (ExternalEvent orqali).
3 tab: Tag (Create / Position / Align) · Leader (Offset Elbow / Angle) · Comment.
Revit 2022+ (leader uchun dual API). pyRevit IronPython 2.7.
"""
# MUHIM: modeless oyna uchun IronPython engine TIRIK qolishi shart.
# Aks holda main() qaytgach pyRevit engine'ni tashlaydi va keyingi tugma
# bosilishi o'lik engine'ni chaqirib Revit'ni fatal yiqitadi (0xe0434352).
__persistentengine__ = True

import os
import json
import math
import traceback
import clr

clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from System.Collections.ObjectModel import ObservableCollection

from pyrevit import revit, DB, forms, script

from Autodesk.Revit.UI import IExternalEventHandler, ExternalEvent, TaskDialog
from Autodesk.Revit.UI.Selection import ObjectType, ISelectionFilter
import Autodesk.Revit.Exceptions as RvtEx

XYZ = DB.XYZ
MM = 304.8  # 1 ft = 304.8 mm

# ═══════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════
CONFIG_PATH = os.path.join(os.path.expandvars('%USERPROFILE%'), 'BuildTag.json')
DEFAULT_COMMENTS = [
    {"Code": "51", "Content": "FROM ABOVE"},
    {"Code": "52", "Content": "FUTURE"},
    {"Code": "57", "Content": "TO BELOW"},
]

def load_cfg():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, 'r') as f:
                return json.load(f)
        except:
            pass
    return {}

def save_cfg(data):
    try:
        with open(CONFIG_PATH, 'w') as f:
            json.dump(data, f)
    except:
        pass


# ═══════════════════════════════════════════════════
# LOG  (diagnostika — har amal faylga yoziladi)
# ═══════════════════════════════════════════════════
LOG_PATH = os.path.join(os.path.expandvars('%USERPROFILE%'), 'BuildTag_log.txt')

def log(msg):
    try:
        import datetime
        ts = datetime.datetime.now().strftime('%H:%M:%S')
        line = u"[{}] {}\n".format(ts, msg)
        with open(LOG_PATH, 'a') as f:
            try:
                f.write(line.encode('utf-8'))
            except:
                f.write(str(msg) + "\n")
    except:
        pass

def log_reset():
    try:
        import datetime
        with open(LOG_PATH, 'w') as f:
            f.write("=== BuildTag log " + datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S') + " ===\n")
    except:
        pass


# ═══════════════════════════════════════════════════
# GEOMETRY HELPERS  (V3'dan — ekran o'qlari bilan ishlaydi)
# ═══════════════════════════════════════════════════
def _proj(p, axis):
    return p.X * axis.X + p.Y * axis.Y + p.Z * axis.Z


def perp_in_view(view, dir_vec):
    """dir_vec ni view tekisligida 90° buradi (ortonormal sherigi)."""
    rr, uu = view.RightDirection, view.UpDirection
    da = dir_vec.DotProduct(rr)
    db = dir_vec.DotProduct(uu)
    pv = rr.Multiply(-db) + uu.Multiply(da)
    pl = pv.GetLength()
    return pv.Multiply(1.0 / pl) if pl > 1e-9 else uu


def elem_anchor(el, view):
    """Element uchun lider biriktiriladigan nuqta."""
    try:
        loc = el.Location
        if isinstance(loc, DB.LocationCurve):
            return loc.Curve.Evaluate(0.5, True)
        if isinstance(loc, DB.LocationPoint):
            return loc.Point
    except:
        pass
    try:
        bb = el.get_BoundingBox(view)
        if bb:
            return (bb.Min + bb.Max).Multiply(0.5)
    except:
        pass
    return XYZ(0, 0, 0)


def setup_leader(tag, anchor, target, elbow, view):
    """Leader o'rnatish — Revit 2023+ API, keyin 2022 fallback."""
    tag.HasLeader = True
    ok = False
    try:
        refs = tag.GetTaggedReferences()
        if refs and refs.Count > 0:
            tr = refs[0]
            tag.SetLeaderEndCondition(tr, DB.LeaderEndCondition.Free)
            tag.SetLeaderEnd(tr, anchor)
            tag.SetLeaderElbow(tr, elbow)
            ok = True
    except:
        ok = False
    if not ok:
        try:
            tag.LeaderEndCondition = DB.LeaderEndCondition.Free
            tag.LeaderEnd = anchor
            tag.LeaderElbow = elbow
            ok = True
        except Exception as e2:
            print("Leader API error: " + str(e2))
    try:
        tag.TagHeadPosition = target
    except:
        pass
    return ok


def get_leader_anchor_of_tag(tag):
    """Mavjud tagning lider uchini (qora nuqta) oladi."""
    try:
        refs = tag.GetTaggedReferences()
        if refs and refs.Count > 0:
            return tag.GetLeaderEnd(refs[0])
    except:
        pass
    try:
        return tag.LeaderEnd
    except:
        pass
    return None


def reanchor_L(tag, anchor, head, view, horizontal_first=True):
    """Toza 90° L-lider: anchor (quvurda) -> elbow -> head."""
    rr, uu = view.RightDirection, view.UpDirection
    diff = head - anchor
    if horizontal_first:
        elbow = anchor + rr.Multiply(diff.DotProduct(rr))
    else:
        elbow = anchor + uu.Multiply(diff.DotProduct(uu))
    if (elbow - anchor).GetLength() < 1e-4 or (head - elbow).GetLength() < 1e-4:
        elbow = anchor + diff.Multiply(0.5)
    setup_leader(tag, anchor, head, elbow, view)


# ═══════════════════════════════════════════════════
# EXTERNAL EVENT HANDLER
# ═══════════════════════════════════════════════════
class TagRequestHandler(IExternalEventHandler):
    def __init__(self):
        self.request = None
        self.window = None

    def GetName(self):
        return "BuildTag External Event"

    def Execute(self, uiapp):
        win = self.window
        try:
            uidoc = uiapp.ActiveUIDocument
            doc = uidoc.Document
            req = self.request
            log(u"--- request: {} | view='{}' | tanlangan={} ta".format(
                req, doc.ActiveView.Name, uidoc.Selection.GetElementIds().Count))
            if req == 'create':
                self._create(uidoc, doc, win)
            elif req == 'position':
                self._position(uidoc, doc, win)
            elif req == 'leader_offset':
                self._leader_offset(uidoc, doc, win)
            elif req == 'leader_angle':
                self._leader_angle(uidoc, doc, win)
            elif req == 'comment_set':
                self._comment_set(uidoc, doc, win)
            elif req == 'quick_copy':
                self._quick_copy(uidoc, doc, win)
            elif req and req.startswith('align_'):
                self._align(uidoc, doc, win, req[6:])
        except RvtEx.OperationCanceledException:
            if win:
                win.set_status(u"Bekor qilindi.")
            log(u"bekor qilindi (OperationCanceled)")
        except Exception as e:
            if win:
                win.set_status(u"Xato: " + str(e))
            log(u"XATO Execute: " + str(e))
            log(traceback.format_exc())
            traceback.print_exc()

    # ---- selection helpers ----
    def _selected_tags(self, uidoc, doc):
        tags = []
        for i in uidoc.Selection.GetElementIds():
            el = doc.GetElement(i)
            if isinstance(el, DB.IndependentTag):
                tags.append(el)
        return tags

    # ───────────────── CREATE ─────────────────
    def _place_one(self, doc, view, r, sym, p, activated):
        """Bitta element uchun marka qo'yadi (transaction TASHQARIDA ochilgan bo'ladi)."""
        rr, uu = view.RightDirection, view.UpDirection
        el = doc.GetElement(r.ElementId)
        if sym.Id not in activated:
            if not sym.IsActive:
                sym.Activate()
                doc.Regenerate()
            activated.add(sym.Id)
        anchor = p['base_pt'] if p['base_pt'] is not None else elem_anchor(el, view)
        head = anchor + rr.Multiply(p['signH'] * p['h_ft']) + uu.Multiply(p['v_ft'])
        tag = DB.IndependentTag.Create(
            doc, sym.Id, view.Id, r, p['add_leader'],
            DB.TagOrientation.Horizontal, head)
        if p['add_leader']:
            if abs(p['angle_deg']) > 0.01:
                self._apply_angle(tag, anchor, head, view, p['angle_deg'], p['signH'])
            else:
                reanchor_L(tag, anchor, head, view, horizontal_first=True)
        return tag

    def _dedup_key(self, el):
        """«Bir xil model» kaliti = Revit Tip + o'lcham (diametr/razmer).
        Quvur/fiting/armatura DN'i razmer parametrida bo'ladi; jihozda u yo'q -> faqat tip.
        Boshqa parametrlar (uzunlik, joy, sistema) kalitга kirmaydi."""
        try:
            tid = el.GetTypeId().IntegerValue
        except:
            tid = None
        size = None
        try:
            pr = el.get_Parameter(DB.BuiltInParameter.RBS_CALCULATED_SIZE)
            if pr is not None:
                size = pr.AsString()
        except:
            size = None
        return (tid, size)

    def _create(self, uidoc, doc, win):
        view = doc.ActiveView

        gp = win.get_create_params()
        p = {
            'signH': (1.0 if gp['side_right'] else -1.0),
            'h_ft': gp['hoff'] / MM,
            'v_ft': gp['voff'] / MM,
            'add_leader': gp['leader'],
            'angle_deg': gp['angle'],
            'base_pt': None,
        }
        # marka tipi har kategoriya uchun foydalanuvchi tanlovidan olinadi -> saqlaymiz
        win.save_cat_maps()
        log(u"create: side_right={} V={} H={} leader={} angle={} pick_point={}".format(
            gp['side_right'], gp['voff'], gp['hoff'], gp['leader'], gp['angle'], gp['pick_point']))

        # Start point (Nuqta tanlash rejimida foydalanuvchi nuqta beradi)
        if gp['pick_point']:
            win.set_status(u"Boshlang'ich nuqtani belgilang (ESC — bekor).")
            prev_top = self._set_topmost(win, False)
            try:
                p['base_pt'] = uidoc.Selection.PickPoint("Build Tag: boshlang'ich nuqta")
            except RvtEx.OperationCanceledException:
                self._set_topmost(win, prev_top)
                win.set_status(u"Bekor qilindi.")
                return
            self._set_topmost(win, prev_top)

        # Oldindan tanlangan (tag bo'lmagan) elementlar
        pre_els = []
        for i in uidoc.Selection.GetElementIds():
            el = doc.GetElement(i)
            if el is not None and not isinstance(el, DB.IndependentTag):
                pre_els.append(el)
        log(u"create: oldindan tanlangan markalanadigan element = {} ta".format(len(pre_els)))

        one_per_type = gp.get('one_per_type', False)
        arrange = gp.get('arrange', False)
        made = [0]
        created = []        # arrange uchun yangi qo'yilgan markalar
        skipped_cats = {}
        skipped_dup = [0]
        seen_types = set()
        errors = []
        activated = set()

        def handle_ref(r):
            el = doc.GetElement(r.ElementId)
            sym = win.auto_symbol_for_element(el)
            cat_nm = win.host_cat_name(el)
            if sym is None:
                skipped_cats[cat_nm] = skipped_cats.get(cat_nm, 0) + 1
                log(u"  - {} (id {}): MOS TIP YO'Q".format(cat_nm, r.ElementId))
                return
            # "har tipdan bitta" — shu (tip + o'lcham) allaqachon markalangan bo'lsa, o'tkazib yuboramiz.
            # Boshqa parametrlar (uzunlik, joylashuv, sistema...) farqi takror yaratmaydi.
            if one_per_type:
                key = self._dedup_key(el)
                if key in seen_types:
                    skipped_dup[0] += 1
                    log(u"  - {} (id {}): takror model (tip+o'lcham) o'tkazib yuborildi".format(cat_nm, r.ElementId))
                    return
                seen_types.add(key)
            try:
                tag = self._place_one(doc, view, r, sym, p, activated)
                made[0] += 1
                if tag is not None:
                    created.append(tag)
                log(u"  + {} (id {}): marka qo'yildi (tip id {})".format(cat_nm, r.ElementId, sym.Id))
            except Exception as e:
                errors.append(str(e))
                log(u"  ! {} (id {}): XATO — {}".format(cat_nm, r.ElementId, str(e)))

        if pre_els:
            # ── REJIM 1: oldindan tanlangan elementlarga darrov ──
            with revit.Transaction("Build Tag - Create"):
                for el in pre_els:
                    try:
                        handle_ref(DB.Reference(el))
                    except Exception as e:
                        errors.append(str(e))
                        log(u"  ! Reference xato: " + str(e))
        else:
            # ── REJIM 2: ketma-ket bosib tanlash (har bosishda marka) ──
            win.set_status(u"Revit'da elementlarni birma-bir bosing. Tugatish: ESC.")
            prev_top = self._set_topmost(win, False)
            try:
                while True:
                    try:
                        r = uidoc.Selection.PickObject(ObjectType.Element, u"Build Tag: element tanlang (ESC — tugatish)")
                    except RvtEx.OperationCanceledException:
                        break
                    with revit.Transaction("Build Tag - Create"):
                        handle_ref(r)
            finally:
                self._set_topmost(win, prev_top)

        # ── qo'ygach ustun qilib tartiblash (ixtiyoriy) ──
        arranged_step = None
        if arrange and len(created) > 1:
            try:
                with revit.Transaction("Build Tag - Create Arrange"):
                    arranged_step = self._arrange_column(
                        doc, view, created, gp['voff'], gp['hoff'], gp['side_right'])
                log(u"create: {} ta marka ustun qilib tartiblandi (oraliq {} mm)".format(
                    len(created), arranged_step))
            except Exception as e:
                errors.append(str(e))
                log(u"  ! arrange XATO: " + str(e))

        # natija
        msg = u"{} ta marka qo'yildi.".format(made[0])
        if arranged_step is not None:
            msg += u"  Ustun qilib tartiblandi (oraliq {} mm).".format(arranged_step)
        if skipped_dup[0]:
            msg += u"  Takror tip o'tkazib yuborildi: {} ta.".format(skipped_dup[0])
        if skipped_cats:
            parts = [u"{} ({})".format(k, v) for k, v in skipped_cats.items()]
            msg += u"  Mos marka tipi yo'q: " + u", ".join(parts)
        if made[0] == 0 and errors:
            msg += u"  Xato: " + errors[0]
        win.set_status(msg)
        log(u"create natijasi: " + msg)
        # 0 marka — sababni baland ko'rsatamiz
        if made[0] == 0:
            self._warn_zero(skipped_cats, errors, pre_els)

    def _set_topmost(self, win, value):
        prev = True
        try:
            prev = win.Topmost
            win.Topmost = value
        except:
            pass
        return prev

    def _warn_zero(self, skipped_cats, errors, pre_els):
        lines = [u"Hech qanday marka qo'yilmadi."]
        if not pre_els:
            lines.append(u"\nSabab: hech narsa tanlanmagan yoki ESC bosildi.")
        if skipped_cats:
            lines.append(u"\nMos marka tipi (tag oilasi) loyihaga yuklanmagan:")
            for k, v in skipped_cats.items():
                lines.append(u"  • {} — {} ta".format(k, v))
            lines.append(u"\nYechim: shu kategoriya uchun Annotation Tag oilasini loyihaga yuklang.")
        if errors:
            lines.append(u"\nXato: " + errors[0])
        lines.append(u"\nBatafsil: %USERPROFILE%\\BuildTag_log.txt")
        try:
            TaskDialog.Show("Build Tag", u"".join(lines))
        except:
            pass

    def _apply_angle(self, tag, anchor, head, view, angle_deg, signH):
        """Lider birinchi segmentini berilgan burchakka qo'yadi (ekran o'qida)."""
        rr, uu = view.RightDirection, view.UpDirection
        ang = math.radians(angle_deg)
        dir_screen = rr.Multiply(signH * math.cos(ang)) + uu.Multiply(math.sin(ang))
        diff = head - anchor
        proj_len = diff.DotProduct(dir_screen)
        elbow = anchor + dir_screen.Multiply(proj_len)
        if (elbow - anchor).GetLength() < 1e-4 or (head - elbow).GetLength() < 1e-4:
            elbow = anchor + diff.Multiply(0.5)
        setup_leader(tag, anchor, head, elbow, view)

    # ───────────────── POSITION (taroqsimon joylash) ─────────────────
    def _arrange_column(self, doc, view, tags, voff_mm, hoff_mm, side_right):
        """Berilgan markalarni chetga, teng oraliqli vertikal ustun qilib tizadi.
        TRANSACTION TASHQARIDA ochilgan bo'lishi kerak. Qaytaradi: oraliq (mm)."""
        rr, uu = view.RightDirection, view.UpDirection
        signH = (1.0 if side_right else -1.0)
        h_ft = hoff_mm / MM
        # markazdan-markazga oraliq (foydalanuvchi qiymati to'g'ridan-to'g'ri ochadi)
        v_step = voff_mm / MM
        # kesishmaslik kafolati: matn balandligidan kichik bo'lmasin
        # (taxminiy matn balandligi = 2.5mm qog'ozda * ko'rinish masshtabi)
        try:
            min_mm = 2.5 * float(view.Scale) * 1.2
            if voff_mm < min_mm:
                v_step = min_mm / MM
        except:
            pass

        items = []
        for t in tags:
            a = get_leader_anchor_of_tag(t)
            if a is None:
                a = t.TagHeadPosition
            items.append((t, a))
        items.sort(key=lambda it: -_proj(it[1], uu))  # tepadan pastga

        # umumiy gorizontal chiziq: eng chetki anchor + h_ft
        anchors_r = [_proj(a, rr) for (_, a) in items]
        base_r = (max(anchors_r) if signH > 0 else min(anchors_r))
        col_r = base_r + signH * h_ft
        # boshlang'ich vertikal: eng tepadagi anchorning up darajasi
        top_u = max(_proj(a, uu) for (_, a) in items)

        for i, (t, a) in enumerate(items):
            a_r = _proj(a, rr)
            a_u = _proj(a, uu)
            head_u = top_u - i * v_step   # teng markazdan-markazga oraliq
            head = a + rr.Multiply(col_r - a_r) + uu.Multiply(head_u - a_u)
            reanchor_L(t, a, head, view, horizontal_first=True)
        return int(round(v_step * MM))

    def _position(self, uidoc, doc, win):
        tags = self._selected_tags(uidoc, doc)
        if len(tags) < 1:
            win.set_status(u"Avval markalarni tanlang!")
            return
        view = doc.ActiveView
        p = win.get_position_params()
        with revit.Transaction("Build Tag - Position"):
            step = self._arrange_column(doc, view, tags, p['voff'], p['hoff'], p['side_right'])
        win.set_status(u"{} ta marka tartibga solindi (oraliq {} mm).".format(len(tags), step))

    # ───────────────── ALIGN ─────────────────
    def _align(self, uidoc, doc, win, mode):
        tags = self._selected_tags(uidoc, doc)
        if len(tags) < 2:
            win.set_status(u"Kamida 2 ta marka tanlang!")
            return
        view = doc.ActiveView
        rr, uu = view.RightDirection, view.UpDirection
        maintain = win.cbMaintainLeader.IsChecked
        horiz = mode in ('left', 'right', 'distH')
        axis = rr if horiz else uu

        with revit.Transaction("Build Tag - Align"):
            # asl anchorlarni saqlab qo'yamiz (lider uchini joyida ushlash uchun)
            anchors = {}
            if maintain:
                for t in tags:
                    anchors[t.Id] = get_leader_anchor_of_tag(t)

            heads = [(t, t.TagHeadPosition) for t in tags]
            projs = [_proj(h, axis) for (_, h) in heads]

            if mode in ('left', 'bottom'):
                target = min(projs)
            elif mode in ('right', 'top'):
                target = max(projs)
            elif mode in ('distV', 'distH'):
                target = None  # taqsimlash quyida

            if mode in ('distV', 'distH'):
                order = sorted(range(len(heads)), key=lambda i: projs[i])
                lo, hi = projs[order[0]], projs[order[-1]]
                n = len(order) - 1
                step = (hi - lo) / n if n > 0 else 0
                for rank, idx in enumerate(order):
                    t, h = heads[idx]
                    want = lo + rank * step
                    t.TagHeadPosition = h + axis.Multiply(want - projs[idx])
            else:
                for (t, h), pr in zip(heads, projs):
                    t.TagHeadPosition = h + axis.Multiply(target - pr)

            # liderni asl uchiga qaytarish
            if maintain:
                doc.Regenerate()
                for t in tags:
                    a = anchors.get(t.Id)
                    if a is not None:
                        reanchor_L(t, a, t.TagHeadPosition, view, horizontal_first=True)
        win.set_status(u"Tekislandi ({}).".format(mode))

    # ───────────────── LEADER: Offset Elbow ─────────────────
    def _leader_offset(self, uidoc, doc, win):
        tags = self._selected_tags(uidoc, doc)
        if not tags:
            win.set_status(u"Avval markalarni tanlang!")
            return
        view = doc.ActiveView
        rr = view.RightDirection
        try:
            off = float(win.txtElbow.Text) / MM
        except:
            off = 0.0
        with revit.Transaction("Build Tag - Elbow Offset"):
            for t in tags:
                a = get_leader_anchor_of_tag(t)
                head = t.TagHeadPosition
                if a is None:
                    continue
                # yangi tirsak: gorizontal off masofada
                elbow = a + rr.Multiply((head - a).DotProduct(rr) + off)
                setup_leader(t, a, head, elbow, view)
        win.set_status(u"Tirsak siljitildi: {} ta.".format(len(tags)))

    # ───────────────── LEADER: Angle ─────────────────
    def _leader_angle(self, uidoc, doc, win):
        tags = self._selected_tags(uidoc, doc)
        if not tags:
            win.set_status(u"Avval markalarni tanlang!")
            return
        view = doc.ActiveView
        try:
            angle = float(win.txtLeaderAngle.Text)
        except:
            angle = 45.0
        with revit.Transaction("Build Tag - Leader Angle"):
            for t in tags:
                a = get_leader_anchor_of_tag(t)
                head = t.TagHeadPosition
                if a is None:
                    continue
                rr = view.RightDirection
                signH = 1.0 if (head - a).DotProduct(rr) >= 0 else -1.0
                self._apply_angle(t, a, head, view, angle, signH)
        win.set_status(u"Lider burchagi {}° qilindi: {} ta.".format(angle, len(tags)))

    # ───────────────── COMMENT: Set ─────────────────
    def _comment_set(self, uidoc, doc, win):
        txt = win.txtActiveComment.Text or ""
        ids = list(uidoc.Selection.GetElementIds())
        if not ids:
            win.set_status(u"Avval elementlarni tanlang!")
            return
        n = 0
        with revit.Transaction("Build Tag - Set Comment"):
            for i in ids:
                el = doc.GetElement(i)
                # markani tanlasa, markalangan elementga yozamiz
                if isinstance(el, DB.IndependentTag):
                    try:
                        tids = el.GetTaggedLocalElementIds()
                        for tid in tids:
                            el = doc.GetElement(tid)
                            break
                    except:
                        pass
                try:
                    pr = el.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
                    if pr and not pr.IsReadOnly:
                        pr.Set(txt)
                        n += 1
                except:
                    pass
        win.set_status(u"Izoh yozildi: {} ta elementga.".format(n))

    # ───────────────── COMMENT: Quick Copy ─────────────────
    def _quick_copy(self, uidoc, doc, win):
        win.set_status(u"Manba elementni tanlang (izoh undan ko'chiriladi).")
        prev_top = self._set_topmost(win, False)
        try:
            try:
                src_ref = uidoc.Selection.PickObject(ObjectType.Element, u"Manba element")
            except RvtEx.OperationCanceledException:
                win.set_status(u"Bekor qilindi.")
                return
            src = doc.GetElement(src_ref.ElementId)
            try:
                spr = src.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
                val = spr.AsString() if spr else None
            except:
                val = None
            if not val:
                win.set_status(u"Manba elementda izoh yo'q.")
                return
            win.set_status(u"Nusxalanadigan elementlarni tanlang (ESC — tugatish).")
            try:
                refs = uidoc.Selection.PickObjects(ObjectType.Element, u"Maqsad elementlar")
            except RvtEx.OperationCanceledException:
                win.set_status(u"Bekor qilindi.")
                return
            n = 0
            with revit.Transaction("Build Tag - Quick Copy Comment"):
                for r in refs:
                    el = doc.GetElement(r.ElementId)
                    try:
                        pr = el.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
                        if pr and not pr.IsReadOnly:
                            pr.Set(val)
                            n += 1
                    except:
                        pass
            win.set_status(u"'{}' izohi {} ta elementga ko'chirildi.".format(val, n))
        finally:
            self._set_topmost(win, prev_top)


# ═══════════════════════════════════════════════════
# VIEW-MODELS
# ═══════════════════════════════════════════════════
class TagTypeVM(object):
    def __init__(self, symbol):
        self.Symbol = symbol
        try:
            self.Name = u"{}: {}".format(symbol.Family.Name, DB.Element.Name.GetValue(symbol))
        except:
            self.Name = symbol.Name


class CommentVM(object):
    def __init__(self, code, content):
        self.Code = code
        self.Content = content


# ═══════════════════════════════════════════════════
# WINDOW
# ═══════════════════════════════════════════════════
TAG_CATEGORIES = [
    DB.BuiltInCategory.OST_PipeTags,
    DB.BuiltInCategory.OST_DuctTags,
    DB.BuiltInCategory.OST_FlexPipeTags,
    DB.BuiltInCategory.OST_FlexDuctTags,
    DB.BuiltInCategory.OST_PipeFittingTags,
    DB.BuiltInCategory.OST_DuctFittingTags,
    DB.BuiltInCategory.OST_PipeAccessoryTags,
    DB.BuiltInCategory.OST_DuctAccessoryTags,
    DB.BuiltInCategory.OST_MechanicalEquipmentTags,
]

# Element (host) kategoriyasi  ->  unga mos marka (tag) kategoriyasi
HOST_TO_TAGCAT = [
    (DB.BuiltInCategory.OST_PipeCurves,          DB.BuiltInCategory.OST_PipeTags),
    (DB.BuiltInCategory.OST_DuctCurves,          DB.BuiltInCategory.OST_DuctTags),
    (DB.BuiltInCategory.OST_FlexPipeCurves,      DB.BuiltInCategory.OST_FlexPipeTags),
    (DB.BuiltInCategory.OST_FlexDuctCurves,      DB.BuiltInCategory.OST_FlexDuctTags),
    (DB.BuiltInCategory.OST_PipeFitting,         DB.BuiltInCategory.OST_PipeFittingTags),
    (DB.BuiltInCategory.OST_DuctFitting,         DB.BuiltInCategory.OST_DuctFittingTags),
    (DB.BuiltInCategory.OST_PipeAccessory,       DB.BuiltInCategory.OST_PipeAccessoryTags),
    (DB.BuiltInCategory.OST_DuctAccessory,       DB.BuiltInCategory.OST_DuctAccessoryTags),
    (DB.BuiltInCategory.OST_MechanicalEquipment, DB.BuiltInCategory.OST_MechanicalEquipmentTags),
]
# kategoriya nomlari (status xabarlari uchun)
CAT_RU = {
    int(DB.BuiltInCategory.OST_PipeCurves):          u"Quvur (Трубы)",
    int(DB.BuiltInCategory.OST_DuctCurves):          u"Vozduxovod (Воздуховоды)",
    int(DB.BuiltInCategory.OST_FlexPipeCurves):      u"Egiluvchan quvur",
    int(DB.BuiltInCategory.OST_FlexDuctCurves):      u"Egiluvchan vozduxovod",
    int(DB.BuiltInCategory.OST_PipeFitting):         u"Quvur fitingi",
    int(DB.BuiltInCategory.OST_DuctFitting):         u"Vozduxovod fitingi",
    int(DB.BuiltInCategory.OST_PipeAccessory):       u"Quvur armaturasi",
    int(DB.BuiltInCategory.OST_DuctAccessory):       u"Vozduxovod armaturasi",
    int(DB.BuiltInCategory.OST_MechanicalEquipment): u"Jihoz (Оборудование)",
}


class BuildTagWindow(forms.WPFWindow):
    def __init__(self, xaml_file, ext_event, handler):
        forms.WPFWindow.__init__(self, xaml_file)
        self.ext_event = ext_event
        self.handler = handler
        self._init_data()
        self._bind_events()

    def _init_data(self):
        doc = revit.doc
        # marka turlari — kategoriya bo'yicha indekslar
        self.tags_by_tagcat = {}    # {tagcat_int: [FamilySymbol, ...]}
        self.vms_by_tagcat = {}     # {tagcat_int: [TagTypeVM, ...]}
        all_syms = []
        for bic in TAG_CATEGORIES:
            try:
                coll = DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol).OfCategory(bic)
                lst = self.tags_by_tagcat.setdefault(int(bic), [])
                vlst = self.vms_by_tagcat.setdefault(int(bic), [])
                for s in coll:
                    vm = TagTypeVM(s)
                    all_syms.append(vm)
                    lst.append(s)
                    vlst.append(vm)
            except:
                pass
        self.tag_types = all_syms
        # host kategoriya -> tag kategoriya
        self.host_to_tagcat = {}
        for host_bic, tag_bic in HOST_TO_TAGCAT:
            self.host_to_tagcat[int(host_bic)] = int(tag_bic)

        cfg = load_cfg()

        # ── Har model kategoriyasi uchun marka tipi tanlash (4 ta belgilangan ustun) ──
        # (host BIC, tag BIC, ComboBox, CheckBox)
        cat_defs = [
            (DB.BuiltInCategory.OST_PipeCurves,          DB.BuiltInCategory.OST_PipeTags,          self.cmbPipe,      self.cbCatPipe),
            (DB.BuiltInCategory.OST_PipeFitting,         DB.BuiltInCategory.OST_PipeFittingTags,   self.cmbFitting,   self.cbCatFitting),
            (DB.BuiltInCategory.OST_PipeAccessory,       DB.BuiltInCategory.OST_PipeAccessoryTags, self.cmbAccessory, self.cbCatAccessory),
            (DB.BuiltInCategory.OST_MechanicalEquipment, DB.BuiltInCategory.OST_MechanicalEquipmentTags, self.cmbEquip, self.cbCatEquip),
        ]
        self.cat_combos = {}        # {host_int: ComboBox}
        self.cat_checks = {}        # {host_int: CheckBox}
        self.cat_vm_by_name = {}    # {host_int: {name(str): TagTypeVM}}
        # IronPython WPF Python-obyekt atributiga bog'lana olmaydi (DisplayMemberPath ishlamaydi),
        # shuning uchun ComboBox'ga oddiy STRING nomlar beramiz, nomdan -> simbolga xaritalaymiz.
        saved_maps = cfg.get('cat_types', {})
        saved_enabled = cfg.get('cat_enabled', {})
        for host_bic, tag_bic, combo, check in cat_defs:
            host_int = int(host_bic)
            tag_int = int(tag_bic)
            vms = self.vms_by_tagcat.get(tag_int, [])
            self.cat_combos[host_int] = combo
            self.cat_checks[host_int] = check
            if not vms:
                # bu kategoriya uchun marka oilasi loyihaga yuklanmagan -> o'chirib qo'yamiz
                combo.ItemsSource = []
                combo.IsEnabled = False
                check.IsChecked = False
                check.IsEnabled = False
                self.cat_vm_by_name[host_int] = {}
                continue
            name_map = {}
            names = []
            for vm in vms:
                name_map[vm.Name] = vm
                names.append(vm.Name)
            self.cat_vm_by_name[host_int] = name_map
            combo.ItemsSource = names
            saved_name = saved_maps.get(str(host_int))
            combo.SelectedItem = saved_name if saved_name in name_map else names[0]
            # saqlangan yoqilgan/o'chirilgan holatini tiklash (default: yoqilgan)
            en = saved_enabled.get(str(host_int))
            if en is not None:
                check.IsChecked = bool(en)

        # comment kutubxonasi
        stored = cfg.get('comments', DEFAULT_COMMENTS)
        self.comments = ObservableCollection[object]()
        for c in stored:
            self.comments.Add(CommentVM(c.get('Code', ''), c.get('Content', '')))
        self.dgComments.ItemsSource = self.comments

        # side tugma holatlari (default)
        self._create_right = True
        self._pos_right = True
        self._create_pick = False

        # ── saqlangan oyna sozlamalarini tiklash ──
        ui = cfg.get('ui', {})
        if ui:
            try:
                def _set(tb, key):
                    v = ui.get(key)
                    if v is not None:
                        tb.Text = unicode(v)
                _set(self.txtCreateV, 'create_v')
                _set(self.txtCreateH, 'create_h')
                _set(self.txtCreateAngle, 'create_angle')
                _set(self.txtPosV, 'pos_v')
                _set(self.txtPosH, 'pos_h')
                _set(self.txtElbow, 'elbow')
                _set(self.txtLeaderAngle, 'leader_angle')
                if 'create_leader' in ui:
                    self.cbCreateLeader.IsChecked = bool(ui['create_leader'])
                if 'create_one_per_type' in ui:
                    self.cbCreateOnePerType.IsChecked = bool(ui['create_one_per_type'])
                if 'create_arrange' in ui:
                    self.cbCreateArrange.IsChecked = bool(ui['create_arrange'])
                self._create_right = bool(ui.get('create_right', True))
                self._pos_right = bool(ui.get('pos_right', True))
                self._create_pick = bool(ui.get('create_pick', False))
                # tugma yozuvlarini holatga moslash
                self.btnCreateSide.Content = u"O'ng" if self._create_right else u"Chap"
                self.btnPosSide.Content = u"O'ng" if self._pos_right else u"Chap"
                self.btnCreateStart.Content = u"Nuqta tanlash" if self._create_pick else u"Avto"
            except:
                pass

    def _bind_events(self):
        # Tag tab
        self.btnCreate.Click += lambda s, e: self._raise('create')
        self.btnPosition.Click += lambda s, e: self._raise('position')
        self.btnCreateSide.Click += self._toggle_create_side
        self.btnPosSide.Click += self._toggle_pos_side
        self.btnCreateStart.Click += self._toggle_create_start
        self.btnPosStart.Click += lambda s, e: None
        # Align
        self.btnAlTop.Click += lambda s, e: self._raise('align_top')
        self.btnAlBottom.Click += lambda s, e: self._raise('align_bottom')
        self.btnAlLeft.Click += lambda s, e: self._raise('align_left')
        self.btnAlRight.Click += lambda s, e: self._raise('align_right')
        self.btnAlDistV.Click += lambda s, e: self._raise('align_distV')
        self.btnAlDistH.Click += lambda s, e: self._raise('align_distH')
        # Leader tab
        self.btnElbow.Click += lambda s, e: self._raise('leader_offset')
        self.btnLeaderAngle.Click += lambda s, e: self._raise('leader_angle')
        # Comment tab
        self.btnQuickCopy.Click += lambda s, e: self._raise('quick_copy')
        self.btnCommentSet.Click += lambda s, e: self._raise('comment_set')
        self.btnCommentAdd.Click += self._comment_add
        self.btnEditCmt.Click += self._comment_edit
        self.btnRemoveCmt.Click += self._comment_remove
        self.btnImport.Click += self._comment_import
        self.btnExport.Click += self._comment_export
        # double-click on grid row -> active comment
        self.dgComments.MouseDoubleClick += self._comment_pick
        # window
        self.btnClose.Click += self._on_close
        try:
            self.headerBar.MouseLeftButtonDown += self._on_drag
        except:
            pass
        try:
            self.Closing += lambda s, e: self.save_cat_maps()
        except:
            pass

    # ---- request dispatch ----
    def _raise(self, request):
        log(u"_raise: {}".format(request))
        try:
            self.handler.request = request
            self.handler.window = self
            res = self.ext_event.Raise()
            log(u"_raise: Raise() -> {}".format(res))
        except Exception:
            log(u"XATO _raise:\n" + traceback.format_exc())

    def set_status(self, text):
        try:
            self.txtStatus.Text = text
        except:
            pass

    # ---- params readers ----
    def _num(self, tb, default=0.0):
        try:
            return float(tb.Text)
        except:
            return default

    def save_cat_maps(self):
        """Barcha sozlamalarni config'ga saqlaydi (marka tiplari, galochkalar, maydonlar, toggle'lar)."""
        try:
            cfg = load_cfg()
            maps = {}
            enabled = {}
            for host_int, combo in self.cat_combos.items():
                name = combo.SelectedItem   # STRING
                if name is not None:
                    maps[str(host_int)] = name
                chk = self.cat_checks.get(host_int)
                if chk is not None:
                    enabled[str(host_int)] = bool(chk.IsChecked)
            cfg['cat_types'] = maps
            cfg['cat_enabled'] = enabled
            # ── boshqa oyna sozlamalari ──
            try:
                cfg['ui'] = {
                    'create_v': self.txtCreateV.Text,
                    'create_h': self.txtCreateH.Text,
                    'create_angle': self.txtCreateAngle.Text,
                    'create_leader': bool(self.cbCreateLeader.IsChecked),
                    'create_one_per_type': bool(self.cbCreateOnePerType.IsChecked),
                    'create_arrange': bool(self.cbCreateArrange.IsChecked),
                    'create_right': bool(self._create_right),
                    'create_pick': bool(self._create_pick),
                    'pos_v': self.txtPosV.Text,
                    'pos_h': self.txtPosH.Text,
                    'pos_right': bool(self._pos_right),
                    'elbow': self.txtElbow.Text,
                    'leader_angle': self.txtLeaderAngle.Text,
                }
            except:
                pass
            save_cfg(cfg)
        except:
            pass

    def auto_symbol_for_element(self, el):
        """Element kategoriyasi uchun foydalanuvchi tanlagan marka tipini qaytaradi.
        Galochka o'chirilgan bo'lsa None qaytaradi (o'sha kategoriyaga marka qo'yilmaydi)."""
        try:
            cat = el.Category
            if cat is None:
                return None
            host_int = cat.Id.IntegerValue
        except:
            return None
        chk = self.cat_checks.get(host_int)
        if chk is not None and not chk.IsChecked:
            return None
        combo = self.cat_combos.get(host_int)
        if combo is None:
            return None
        name = combo.SelectedItem   # STRING
        if name is None:
            return None
        vm = self.cat_vm_by_name.get(host_int, {}).get(name)
        return vm.Symbol if vm is not None else None

    def host_cat_name(self, el):
        try:
            return CAT_RU.get(el.Category.Id.IntegerValue, el.Category.Name)
        except:
            return u"?"

    def get_create_params(self):
        return {
            'voff': self._num(self.txtCreateV, 0.0),
            'hoff': self._num(self.txtCreateH, 0.0),
            'angle': self._num(self.txtCreateAngle, 0.0),
            'side_right': self._create_right,
            'leader': bool(self.cbCreateLeader.IsChecked),
            'pick_point': self._create_pick,
            'one_per_type': bool(self.cbCreateOnePerType.IsChecked),
            'arrange': bool(self.cbCreateArrange.IsChecked),
        }

    def get_position_params(self):
        return {
            'voff': self._num(self.txtPosV, 450.0),
            'hoff': self._num(self.txtPosH, 2400.0),
            'side_right': self._pos_right,
        }

    # ---- side/start toggles ----
    def _toggle_create_side(self, s, e):
        self._create_right = not self._create_right
        s.Content = u"O'ng" if self._create_right else u"Chap"

    def _toggle_pos_side(self, s, e):
        self._pos_right = not self._pos_right
        s.Content = u"O'ng" if self._pos_right else u"Chap"

    def _toggle_create_start(self, s, e):
        self._create_pick = not self._create_pick
        s.Content = u"Nuqta tanlash" if self._create_pick else u"Avto"

    # ---- comment library ----
    def _save_comments(self):
        cfg = load_cfg()
        cfg['comments'] = [{"Code": c.Code, "Content": c.Content} for c in self.comments]
        save_cfg(cfg)

    def _comment_add(self, s, e):
        txt = self.txtActiveComment.Text
        if not txt:
            self.set_status(u"Avval izoh matnini yozing.")
            return
        code = forms.ask_for_string(default="", prompt=u"Kod (Code):", title="Build Tag")
        self.comments.Add(CommentVM(code or "", txt))
        self._save_comments()
        self.set_status(u"Izoh qo'shildi.")

    def _comment_remove(self, s, e):
        vm = self.dgComments.SelectedItem
        if vm is None:
            self.set_status(u"O'chirish uchun qatorni tanlang.")
            return
        self.comments.Remove(vm)
        self._save_comments()

    def _comment_edit(self, s, e):
        vm = self.dgComments.SelectedItem
        if vm is None:
            self.set_status(u"Tahrirlash uchun qatorni tanlang.")
            return
        new = forms.ask_for_string(default=vm.Content, prompt=u"Yangi matn:", title="Build Tag")
        if new is not None:
            idx = self.comments.IndexOf(vm)
            self.comments[idx] = CommentVM(vm.Code, new)
            self._save_comments()

    def _comment_pick(self, s, e):
        vm = self.dgComments.SelectedItem
        if vm is not None:
            self.txtActiveComment.Text = vm.Content

    def _comment_import(self, s, e):
        path = forms.pick_file(file_ext='json')
        if not path:
            return
        try:
            with open(path, 'r') as f:
                data = json.load(f)
            self.comments.Clear()
            for c in data:
                self.comments.Add(CommentVM(c.get('Code', ''), c.get('Content', '')))
            self._save_comments()
            self.set_status(u"Import qilindi.")
        except Exception as ex:
            self.set_status(u"Import xatosi: " + str(ex))

    def _comment_export(self, s, e):
        path = forms.save_file(file_ext='json')
        if not path:
            return
        try:
            with open(path, 'w') as f:
                json.dump([{"Code": c.Code, "Content": c.Content} for c in self.comments], f)
            self.set_status(u"Export qilindi.")
        except Exception as ex:
            self.set_status(u"Export xatosi: " + str(ex))

    # ---- window chrome ----
    def _on_drag(self, s, e):
        try:
            self.DragMove()
        except:
            pass

    def _on_close(self, s, e):
        self.save_cat_maps()   # yopishdan oldin barcha sozlamalarni saqlaymiz
        self.Close()


# ═══════════════════════════════════════════════════
# ENTRY
# ═══════════════════════════════════════════════════
# MUHIM: modeless oyna + ExternalEvent. main() qaytgach lokal o'zgaruvchilar
# (handler/ext_event/win) GC tomonidan yo'q qilinmasin uchun MODUL DARAJASIDA
# global referensiya saqlaymiz. Aks holda ext_event yig'ib tashlanadi va
# .Raise() jim qoladi — Execute() hech qachon chaqirilmaydi.
__handler__ = None
__ext_event__ = None
__window__ = None


def main():
    global __handler__, __ext_event__, __window__
    log_reset()
    log(u"plagin ishga tushdi")
    xaml = script.get_bundle_file('ui.xaml')
    handler = TagRequestHandler()
    ext_event = ExternalEvent.Create(handler)
    win = BuildTagWindow(xaml, ext_event, handler)
    handler.window = win
    # GC dan himoya — global referensiyalar
    __handler__ = handler
    __ext_event__ = ext_event
    __window__ = win
    log(u"oyna ochildi; marka tiplari soni = {}".format(len(win.tag_types)))
    win.show(modal=False)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        traceback.print_exc()
