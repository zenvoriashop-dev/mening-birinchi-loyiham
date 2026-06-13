# -*- coding: utf-8 -*-
"""Создаёт общий параметр «ISM» (текст) и привязывает его к выбранным
категориям как параметр ТИПА (Type binding).

Логика:
  - используем стабильный (фиксированный) GUID, чтобы определение «ISM»
    было одним и тем же во всех моделях/сессиях;
  - параметр пишем в выделенный файл общих параметров
    Zenit_shared_params.txt (создаётся при отсутствии), при этом
    исходный SharedParametersFilename пользователя сохраняем и возвращаем;
  - в диалоге показываем только категории, которые допускают параметры
    (AllowsBoundParameters) и реально имеют размещённые экземпляры;
  - привязка — TypeBinding (параметр Типа). Если «ISM» уже привязан к
    категории — учитываем это (Insert для новых, ReInsert при наличии);
  - всё в ОДНОЙ транзакции, RollBack при любой ошибке.

Существующие параметры (в т.ч. ADSK_*) не трогаем.
"""
__title__ = "Добавить\nISM"
__author__ = "Zenit"

import os

from Autodesk.Revit.DB import (
    FilteredElementCollector, Transaction, BuiltInParameterGroup,
    CategorySet, TypeBinding, CategoryType
)
from pyrevit import revit, forms, script

from System.ComponentModel import INotifyPropertyChanged, PropertyChangedEventArgs
from System.Collections.ObjectModel import ObservableCollection

doc = revit.doc
app = doc.Application

PARAM_NAME = u"ISM"
SRC_PARAM = u"ADSK_Наименование"         # источник для автозаполнения ISM
PARAM_GROUP_IN_FILE = u"Spiska"          # группа внутри файла общих параметров
# Стабильный фиксированный GUID определения «ISM» (не менять между сессиями!)
PARAM_GUID = u"7f3a1c2e-4b6d-4a8f-9c1e-2d5b8a0f6e34"

# Файл общих параметров для наших инструментов
SHARED_PARAMS_PATH = \
    u"S:\\Claude\\pluginlar\\Zenit_Spiska.extension\\Zenit_shared_params.txt"

# --- тип параметра: Text (Revit 2022+ ForgeTypeId, иначе ParameterType) -----
try:
    from Autodesk.Revit.DB import SpecTypeId
    PARAM_DATATYPE = SpecTypeId.String.Text
except Exception:
    from Autodesk.Revit.DB import ParameterType
    PARAM_DATATYPE = ParameterType.Text

# --- группа параметра: Data (Revit 2021+ GroupTypeId, иначе PG_DATA) --------
try:
    from Autodesk.Revit.DB import GroupTypeId
    PARAM_GROUP_TYPE = GroupTypeId.Data
except Exception:
    PARAM_GROUP_TYPE = BuiltInParameterGroup.PG_DATA


# импорт System.Guid для адресации определения по GUID
try:
    from System import Guid
except Exception:
    Guid = None


def ensure_shared_param_file():
    """Гарантирует существование файла общих параметров и делает его
    текущим для приложения. Возвращает (def_file, previous_path)."""
    previous = app.SharedParametersFilename
    # создать пустой файл, если его нет
    if not os.path.exists(SHARED_PARAMS_PATH):
        d = os.path.dirname(SHARED_PARAMS_PATH)
        if not os.path.exists(d):
            os.makedirs(d)
        # пустой файл; Revit при открытии сам инициализирует структуру
        f = open(SHARED_PARAMS_PATH, "w")
        f.close()
    app.SharedParametersFilename = SHARED_PARAMS_PATH
    def_file = app.OpenSharedParameterFile()
    return def_file, previous


def get_or_create_external_def(def_file):
    """Находит ExternalDefinition «ISM» по GUID/имени или создаёт его."""
    # ищем нужную группу
    group = None
    for g in def_file.Groups:
        if g.Name == PARAM_GROUP_IN_FILE:
            group = g
            break
    if group is None:
        group = def_file.Groups.Create(PARAM_GROUP_IN_FILE)

    # ищем существующее определение по GUID, затем по имени
    found = None
    for d in group.Definitions:
        try:
            if Guid is not None and d.GUID == Guid(PARAM_GUID):
                found = d
                break
        except Exception:
            pass
        if d.Name == PARAM_NAME:
            found = d
            break
    if found is not None:
        return found

    # создаём с фиксированным GUID (ExternalDefinitionCreationOptions)
    from Autodesk.Revit.DB import ExternalDefinitionCreationOptions
    opts = ExternalDefinitionCreationOptions(PARAM_NAME, PARAM_DATATYPE)
    if Guid is not None:
        try:
            opts.GUID = Guid(PARAM_GUID)
        except Exception:
            pass
    return group.Definitions.Create(opts)


# не-изделия: системы, листы, материалы, пространства, зоны, ссылки и т.п.
# Их Revit относит к CategoryType.Model, но в спецификацию изделий они не идут.
_EXCLUDE_BIC_NAMES = [
    u"OST_HVAC_Zones", u"OST_Sheets", u"OST_Materials", u"OST_MEPSpaces",
    u"OST_ProjectInformation", u"OST_RvtLinks", u"OST_PipingSystem",
    u"OST_DuctSystem", u"OST_Lines", u"OST_Levels", u"OST_Grids",
    u"OST_Areas", u"OST_AreaSchemes", u"OST_Views", u"OST_Schedules",
    u"OST_Cameras", u"OST_SectionBox", u"OST_ScopeBoxes",
]


def _excluded_category_ids():
    from Autodesk.Revit.DB import BuiltInCategory
    ids = set()
    for nm in _EXCLUDE_BIC_NAMES:
        try:
            ids.add(int(getattr(BuiltInCategory, nm)))
        except Exception:
            pass
    return ids


def collect_bindable_categories():
    """Возвращает список (Category) — допускают параметры и имеют
    размещённые экземпляры в модели. Отсортирован по имени."""
    # сколько экземпляров в каждой категории (по Id)
    counts = {}
    for el in FilteredElementCollector(doc).WhereElementIsNotElementType():
        cat = el.Category
        if cat is None:
            continue
        cid = cat.Id.IntegerValue
        counts[cid] = counts.get(cid, 0) + 1

    excluded = _excluded_category_ids()
    result = []
    for cat in doc.Settings.Categories:
        try:
            # только МОДЕЛЬНЫЕ категории (убирает Виды/Спецификации и т.п.)
            if cat.CategoryType != CategoryType.Model:
                continue
            if not cat.AllowsBoundParameters:
                continue
        except Exception:
            continue
        cid = cat.Id.IntegerValue
        if cid in excluded:        # не-изделия (системы/листы/материалы/...)
            continue
        if counts.get(cid, 0) <= 0:
            continue
        result.append((cat, counts[cid]))

    result.sort(key=lambda t: t[0].Name)
    return result


class CatItem(INotifyPropertyChanged):
    """Обёртка строки списка: имя, количество, флажок. Реализует
    INotifyPropertyChanged, чтобы флажок в WPF-биндинге обновлял футер.
    Хранит исходный объект Category."""

    def __init__(self, category, count, on_toggle):
        self._category = category
        self._name = category.Name
        self._count = count
        self._checked = False
        self._on_toggle = on_toggle           # callback при изменении флажка
        self._handlers = []

    # --- INotifyPropertyChanged ---
    def add_PropertyChanged(self, handler):
        self._handlers.append(handler)

    def remove_PropertyChanged(self, handler):
        if handler in self._handlers:
            self._handlers.remove(handler)

    def _notify(self, prop):
        args = PropertyChangedEventArgs(prop)
        for h in list(self._handlers):
            h(self, args)

    # --- свойства для биндинга (геттеры/сеттеры через .NET property) ---
    def get_Name(self):
        return self._name
    Name = property(get_Name)

    def get_CountText(self):
        return u"%d шт" % self._count
    CountText = property(get_CountText)

    def get_IsChecked(self):
        return self._checked

    def set_IsChecked(self, value):
        value = bool(value)
        if value != self._checked:
            self._checked = value
            self._notify("IsChecked")
            if self._on_toggle is not None:
                self._on_toggle()
    IsChecked = property(get_IsChecked, set_IsChecked)

    @property
    def category(self):
        return self._category

    @property
    def count(self):
        return self._count


class CategoryPickerWindow(forms.WPFWindow):
    """Современное окно выбора категорий (WPF из CategoryPicker.xaml).
    После ShowDialog: self.selected — список Category либо None (отмена)."""

    def __init__(self, cats):
        forms.WPFWindow.__init__(self, "CategoryPicker.xaml")
        self.selected = None
        self.fill_after = True
        # все элементы (полный набор), и видимый набор (с учётом фильтра)
        self._all_items = [CatItem(c, n, self._update_footer) for c, n in cats]
        self._visible = ObservableCollection[object]()
        self._apply_filter(u"")
        self.cat_list.ItemsSource = self._visible
        self._update_footer()

        # события
        self.search_box.TextChanged += self.on_search_changed
        self.btn_all.Click += self.on_select_all
        self.btn_none.Click += self.on_select_none
        self.btn_ok.Click += self.on_ok
        self.btn_cancel.Click += self.on_cancel

    # --- фильтрация ---
    def _apply_filter(self, text):
        text = (text or u"").strip().lower()
        self._visible.Clear()
        for it in self._all_items:
            if not text or text in it.Name.lower():
                self._visible.Add(it)

    def on_search_changed(self, sender, args):
        self._apply_filter(self.search_box.Text)

    # --- футер ---
    def _update_footer(self):
        n = sum(1 for it in self._all_items if it.IsChecked)
        self.footer.Text = u"Выбрано: %d" % n

    # --- кнопки toolbar (действуют на ВИДИМЫЕ строки) ---
    def on_select_all(self, sender, args):
        for it in list(self._visible):
            it.IsChecked = True

    def on_select_none(self, sender, args):
        for it in list(self._visible):
            it.IsChecked = False

    # --- ОК/Отмена ---
    def on_ok(self, sender, args):
        self.selected = [it.category for it in self._all_items if it.IsChecked]
        try:
            self.fill_after = bool(self.chk_fill.IsChecked)
        except Exception:
            self.fill_after = False
        self.DialogResult = True
        self.Close()

    def on_cancel(self, sender, args):
        self.selected = None
        self.DialogResult = False
        self.Close()


def _str_param_value(p):
    """Возвращает строковое значение String-параметра или None."""
    if p is None:
        return None
    try:
        from Autodesk.Revit.DB import StorageType
        if p.StorageType != StorageType.String:
            return None
    except Exception:
        return None
    try:
        v = p.AsString()
    except Exception:
        return None
    if v is None:
        return None
    v = v.strip()
    return v if v else None


def fill_ism_for_categories(chosen_cats):
    """Заполняет «ISM» по ТИПАМ выбранных категорий значением SRC_PARAM
    (наиболее частым непустым среди экземпляров типа). Не перезаписывает
    уже заполненный ISM. Возвращает (filled, skipped_no_src, skipped_has_ism).
    Работает в собственной транзакции (Commit/RollBack)."""
    filled = 0
    skipped_no_src = 0
    skipped_has_ism = 0

    t = Transaction(doc, u"Заполнить ISM из ADSK_Наименование")
    t.Start()
    try:
        for cat in chosen_cats:
            # экземпляры категории, сгруппированные по типу
            groups = {}            # typeId.IntegerValue -> (typeId, [instances])
            insts = FilteredElementCollector(doc).OfCategoryId(cat.Id) \
                .WhereElementIsNotElementType().ToElements()
            for el in insts:
                try:
                    tid = el.GetTypeId()
                except Exception:
                    continue
                if tid is None:
                    continue
                key = tid.IntegerValue
                if key not in groups:
                    groups[key] = (tid, [])
                groups[key][1].append(el)

            for key in groups:
                tid, members = groups[key]
                if not members:
                    continue

                # подсчёт наиболее частого непустого значения SRC_PARAM
                tally = {}
                for el in members:
                    val = _str_param_value(el.LookupParameter(SRC_PARAM))
                    if val is not None:
                        tally[val] = tally.get(val, 0) + 1

                if not tally:
                    skipped_no_src += 1
                    continue

                # детерминированный выбор: max по (частота, само значение)
                best = max(tally.items(), key=lambda kv: (kv[1], kv[0]))[0]

                etype = doc.GetElement(tid)
                if etype is None:
                    skipped_no_src += 1
                    continue

                ism_p = etype.LookupParameter(PARAM_NAME)
                if ism_p is None or ism_p.IsReadOnly:
                    continue
                try:
                    from Autodesk.Revit.DB import StorageType
                    if ism_p.StorageType != StorageType.String:
                        continue
                except Exception:
                    continue

                cur = ism_p.AsString()
                if cur is not None and cur.strip():
                    skipped_has_ism += 1
                    continue

                ism_p.Set(best)
                filled += 1

        t.Commit()
    except Exception:
        t.RollBack()
        raise

    return filled, skipped_no_src, skipped_has_ism


def main():
    cats = collect_bindable_categories()
    if not cats:
        forms.alert(u"В модели нет категорий, допускающих параметры "
                    u"и имеющих размещённые экземпляры.",
                    title=u"Добавить ISM")
        return

    # современный диалог выбора категорий (WPF)
    win = CategoryPickerWindow(cats)
    win.ShowDialog()
    chosen_cats = win.selected
    fill_after = bool(getattr(win, "fill_after", False))

    if not chosen_cats:
        return

    n_new = 0          # вновь привязано категорий
    n_already = 0      # уже было привязано
    prev_path = None

    t = Transaction(doc, u"Добавить общий параметр ISM (Type)")
    t.Start()
    try:
        def_file, prev_path = ensure_shared_param_file()
        if def_file is None:
            raise Exception(u"Не удалось открыть файл общих параметров.")
        ext_def = get_or_create_external_def(def_file)

        bmap = doc.ParameterBindings

        # проверяем, к каким категориям параметр уже привязан
        already_ids = set()
        existing_binding = None
        it = bmap.ForwardIterator()
        it.Reset()
        while it.MoveNext():
            d = it.Key
            if d is not None and d.Name == PARAM_NAME:
                existing_binding = it.Current
                try:
                    for c in existing_binding.Categories:
                        already_ids.add(c.Id.IntegerValue)
                except Exception:
                    pass
                break

        # формируем итоговый набор категорий: существующие + выбранные новые
        cat_set = CategorySet()
        # уже привязанные сохраняем
        for cat in doc.Settings.Categories:
            if cat.Id.IntegerValue in already_ids:
                cat_set.Insert(cat)
        for cat in chosen_cats:
            if cat.Id.IntegerValue in already_ids:
                n_already += 1
            else:
                cat_set.Insert(cat)
                n_new += 1

        binding = TypeBinding(cat_set)

        if existing_binding is not None:
            # параметр уже привязан — переустанавливаем расширенный набор
            ok = bmap.ReInsert(ext_def, binding, PARAM_GROUP_TYPE)
        else:
            ok = bmap.Insert(ext_def, binding, PARAM_GROUP_TYPE)

        if not ok:
            raise Exception(u"BindingMap.Insert/ReInsert вернул False "
                            u"(возможно конфликт имени параметра).")

        t.Commit()
    except Exception as ex:
        t.RollBack()
        forms.alert(u"Ошибка — изменения отменены:\n%s" % ex,
                    title=u"Добавить ISM", warn_icon=True)
        return
    finally:
        # возвращаем пользователю его исходный файл общих параметров
        if prev_path is not None:
            try:
                app.SharedParametersFilename = prev_path
            except Exception:
                pass

    # --- опциональное автозаполнение ISM (отдельная транзакция) ---
    fill_done = False
    f_filled = f_no_src = f_has_ism = 0
    if fill_after:
        try:
            doc.Regenerate()
        except Exception:
            pass
        try:
            f_filled, f_no_src, f_has_ism = fill_ism_for_categories(chosen_cats)
            fill_done = True
        except Exception as ex:
            forms.alert(u"Привязка выполнена, но автозаполнение ISM "
                        u"не удалось (изменения автозаполнения отменены):\n%s" % ex,
                        title=u"Добавить ISM", warn_icon=True)

    lines = []
    lines.append(u"Параметр «%s» — текстовый, параметр ТИПА (Type)." % PARAM_NAME)
    lines.append(u"")
    lines.append(u"Новых категорий привязано: %d" % n_new)
    lines.append(u"Уже было привязано: %d" % n_already)
    lines.append(u"")
    if fill_done:
        lines.append(u"Автозаполнение ISM из «%s»:" % SRC_PARAM)
        lines.append(u"Заполнено типов: %d" % f_filled)
        lines.append(u"Пропущено (нет ADSK_Наименование): %d" % f_no_src)
        lines.append(u"Пропущено (ISM уже заполнен): %d" % f_has_ism)
    elif not fill_after:
        lines.append(u"Автозаполнение пропущено (флажок снят).")
        lines.append(u"Параметр создан ПУСТЫМ — заполняется следующим инструментом.")
    else:
        lines.append(u"Автозаполнение не выполнено (см. сообщение об ошибке).")

    forms.alert(u"\n".join(lines), title=u"Добавить ISM — готово", ok=True)


main()
