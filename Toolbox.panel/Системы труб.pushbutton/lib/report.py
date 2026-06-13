# -*- coding: utf-8 -*-
import codecs
import os
from datetime import datetime
from System import Environment


def write_csv_report(rows):
    desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(desktop, "pipe_system_report_{}.csv".format(ts))

    with codecs.open(path, "w", "utf-8-sig") as f:
        f.write("ElementId,OldSystem,NewSystem,Status,Reason\n")
        for row in rows:
            line = u'{},{},{},{},{}\n'.format(
                row.get("element_id", ""),
                _esc(row.get("old_system", "")),
                _esc(row.get("new_system", "")),
                _esc(row.get("status", "")),
                _esc(row.get("reason", "")),
            )
            f.write(line)
    return path


_EXPORT_COLS = [
    ("system", u"Система"),
    ("diam", u"Диаметр (mm)"),
    ("length_mm", u"Длина (mm)"),
    ("insulation", u"Изоляция"),
]


def write_pipe_export(rows, fields):
    """Tanlangan ustunlar bilan eksport CSV (ish stoliga, utf-8-sig).
    rows — build_export_rows dict ro'yxati;
    fields — yoqilgan kalitlar to'plami/ro'yxati ("system","diam","length_mm","insulation").
    Qaytaradi: yozilgan fayl yo'li."""
    fset = set(fields) if fields else set(k for k, _ in _EXPORT_COLS)
    cols = [(k, h) for k, h in _EXPORT_COLS if k in fset]

    desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(desktop, "pipe_master_export_{}.csv".format(ts))

    with codecs.open(path, "w", "utf-8-sig") as f:
        header = u"ElementId," + u",".join(_esc(h) for _, h in cols) + u"\n"
        f.write(header)
        for row in rows:
            cells = [u"{}".format(row.get("id", ""))]
            for k, _ in cols:
                cells.append(_esc(row.get(k, "")))
            f.write(u",".join(cells) + u"\n")
    return path


def _esc(value):
    text = u"{}".format(value).replace('"', '""')
    if "," in text or '"' in text:
        return u'"{}"'.format(text)
    return text
