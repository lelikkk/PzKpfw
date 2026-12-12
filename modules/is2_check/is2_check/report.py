"""Editable coursework report generated from the current project, without changing it."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import math
import os
import re
import tempfile
from datetime import date

from is2_re.i18n import tr
from is2_re.decomposition_view import primitives
from is2_re.coursework import sheet_actions
from is2_re.specifications import action_code, action_sort_key, parameter_code, primary_links, project_forms


@dataclass(frozen=True)
class ReportOptions:
    author: str = ''
    group: str = 'ИДБ-24-17'
    topic: str = ''
    source: str = ''              # the textbook for form C («Постоянная»)
    diagrams: bool = True
    forms: bool = True
    matrix: bool = True
    placeholders: bool = True


def _dependencies():
    try:
        import docx
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError(tr('Для экспорта DOCX установите зависимости: python -m pip install -r requirements.txt')) from exc
    return docx, Image, ImageDraw, ImageFont


def _font(ImageFont, size):
    candidates = [Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'arial.ttf',
                  Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                  Path('/System/Library/Fonts/Supplemental/Arial.ttf')]
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    try:
        return ImageFont.truetype('arial.ttf', size=size)
    except OSError as exc:
        raise RuntimeError(tr('Не найден шрифт с поддержкой кириллицы для схем.')) from exc


def diagram_image(doc, focus, *, max_pixels=12000):
    """Rasterize one whole sheet from the application's own primitives (not a screenshot).

    Returns (PNG stream, width, height) with the size in diagram units. The sheet is
    never cut into parts: it is drawn at 2x for a crisp result and scaled in the report."""
    _, Image, ImageDraw, ImageFont = _dependencies()
    ops, width, height = primitives(doc, focus)
    width, height = max(1, math.ceil(width)), max(1, math.ceil(height))
    scale = max(0.25, min(2.0, max_pixels / max(width, height)))
    image = Image.new('RGB', (math.ceil(width * scale), math.ceil(height * scale)), 'white')
    draw = ImageDraw.Draw(image)
    rectangles = [op for op in ops if op[0] == 'rect']
    fonts = {}

    def font_for(size):
        pixels = max(6, int(round(size * scale)))
        if pixels not in fonts:
            fonts[pixels] = _font(ImageFont, pixels)
        return fonts[pixels]

    line = max(2, round(2 * scale))
    for op in ops:
        if op[0] == 'rect':
            _, x, y, w, h, _ = op
            draw.rectangle((x*scale, y*scale, (x+w)*scale, (y+h)*scale), outline='black', width=line)
        elif op[0] == 'path':
            _, points, arrow = op
            points = [(x*scale, y*scale) for x, y in points]
            if len(points) < 2:
                continue
            draw.line(points, fill='black', width=line)
            if arrow:
                (x1, y1), (x2, y2) = points[-2:]
                angle = math.atan2(y2-y1, x2-x1)
                size = 10 * scale
                triangle = [(x2, y2)] + [(x2-size*math.cos(angle+d), y2-size*math.sin(angle+d)) for d in (-.45, .45)]
                draw.polygon(triangle, fill='black')
        elif op[0] == 'text':
            _, x, y, value, size, anchor = op
            if not value:
                continue
            containing = [w for _, rx, ry, w, h, _ in rectangles if rx < x < rx+w and ry < y < ry+h]
            if containing:
                max_text_width = (min(containing) - 16) * scale
                while size > 8 and font_for(size).getlength(str(value)) > max_text_width:
                    size -= 1
            draw.text((x*scale, y*scale), str(value), font=font_for(size), fill='black',
                      anchor={'middle': 'mm', 'end': 'rm'}.get(anchor, 'lm'))
    stream = BytesIO()
    image.save(stream, format='PNG')
    stream.seek(0)
    return stream, width, height


TEMPLATE_PATH = Path(__file__).resolve().parent / 'assets' / 'title_page.docx'
TEXT_WIDTH_CM = 16.5          # A4 minus the 3 cm and 1.5 cm margins of the template
MAX_PICTURE_HEIGHT_CM = 23.0
FONT_PT = 14                  # the report text, the captions and the tables, as in the reference report

# Column widths of the reference report (cm, scaled to the text width)
WIDTHS = {'A': (2.24, 2.25, 2.5, 9.0), 'B': (1.2, 9.7, 1.75, 3.85), 'C': (3.29, 3.67, 9.52),
          'D': (1.7, 3.0, 1.4, 2.7, 3.6, 4.6), 'D1': (1.25, 8.6, 3.25, 3.4), 'D2': (3.12, 4.47, 8.89),
          'schema': (4.24, 0.96, 5.7, 0.8, 5.3)}
TITLES = {'A': 'ФОРМА А: ОПИСАНИЕ СТРУКТУРЫ ДЕЙСТВИЙ ПРЕДМЕТНОЙ ЗАДАЧИ',
          'B': 'ФОРМА B: ОПИСАНИЕ ДЕЙСТВИЙ ПРЕДМЕТНОЙ ЗАДАЧИ',
          'C': 'ФОРМА C: КЛАССИФИКАЦИЯ ИНФОРМАЦИИ',
          'D': 'ФОРМА D: ОПИСАНИЕ ЭЛЕМЕНТАРНЫХ ДЕЙСТВИЙ',
          'D1': 'ФОРМА D1: ОПИСАНИЕ ПАРАМЕТРОВ',
          'D2': 'ФОРМА D2: ОПИСАНИЕ ПОТОКОВ ДАННЫХ'}
LEFT_COLUMNS = {'B': {1}, 'C': {2}, 'D': {1, 3, 4, 5}, 'D1': {1}, 'schema': {0, 2, 4}}
TEMPLATE_PARAMS = ('KUZ', 'NUZ', 'i', 'KSE', 'NSE', 'KD', 'ND')       # service parameters of the course template


def _set_text(paragraph, text):
    """Replace the text of a paragraph, keeping the formatting of its first run."""
    if paragraph.runs:
        paragraph.runs[0].text = text
        for run in paragraph.runs[1:]:
            run.text = ''
    else:
        paragraph.add_run(text)


def course_of(group, today=None):
    """«ИДБ-24-17» in December 2026 -> 3 (the year of admission is the number after the first hyphen)."""
    match = re.search(r'-(\d{2})-', group or '')
    if not match:
        return None
    today = today or date.today()
    admitted = 2000 + int(match.group(1))
    course = today.year - admitted + (1 if today.month >= 9 else 0)
    return course if 1 <= course <= 6 else None


def _fill_title_page(document, doc, options):
    """Fill the title page of the reference report (assets/title_page.docx): group, course, name, topic, year."""
    year = str(date.today().year)
    tables = document.tables
    group_row = tables[1].rows[1].cells
    _set_text(group_row[6].paragraphs[0], options.group.strip())             # «ГРУППЫ …»
    course = course_of(options.group)
    if course:
        _set_text(group_row[1].paragraphs[0], str(course))                     # «СТУДЕНТА 3 КУРСА»
    _set_text(tables[2].rows[0].cells[0].paragraphs[0], options.author.strip())   # ФИО
    _set_text(tables[3].rows[0].cells[0].paragraphs[0], options.topic.strip() or doc.root.get('name', ''))
    seen = set()
    paragraphs = list(document.paragraphs)
    for table in tables:
        for row in table.rows:
            for cell in row.cells:
                paragraphs.extend(cell.paragraphs)
    for paragraph in paragraphs:                 # «Отчет сдан … 2026г.», «Москва 2026 г.»
        if id(paragraph._p) in seen:
            continue
        seen.add(id(paragraph._p))
        for run in paragraph.runs:
            if re.search(r'20\d\d', run.text):
                run.text = re.sub(r'20\d\d', year, run.text)


# ---- forms as IS-2 prints them -----------------------------------------------------------------------
def _describe(param):
    return f"{param.get('name', '')}, {param.get('sign', '')}"


def report_forms(doc):
    """Forms A, B, C, D, D1, D2 and the data schema as in the reference report (IS-2 forms).

    Differences from the program's «Спецификации»: form D lists, with «-/», the default arguments and the
    arguments a block inherits from the alternatives («?») and the loop («!») it lies in; D2 repeats form D
    row by row (Функция / Аргумент / Аргумент по умолчанию); «-» marks an empty cell."""
    forms, _warnings = project_forms(doc)
    nodes = {n.get('id', ''): n for n in doc.actions}
    params = {p.get('id', ''): p for p in doc.params_node.findall('param')}
    order = {pid: k for k, pid in enumerate(sorted(params, key=lambda i: (_number(params[i].get('group')),
                                                                         _number(params[i].get('number')))))}
    parent = {link.get('afe2', ''): link.get('afe1', '') for link in doc.links if link.get('type') == '2'}
    cells = {}
    for a, p, mark, _power in primary_links(doc)[0]:
        cells.setdefault(a, []).append((p, mark))

    def marks(aid, mark):
        return sorted((p for p, m in cells.get(aid, []) if m == mark), key=lambda p: order.get(p, 10**6))

    def inherited(aid):
        """?-parameters of the enclosing alternatives and !-parameters of the enclosing loop bodies."""
        found, current = [], aid
        while current in parent:
            up = parent[current]
            if nodes.get(up) is not None and nodes[up].get('type') == '1':
                found += marks(up, '?')
            found += marks(current, '!') if nodes.get(up) is not None and nodes[up].get('type') == '3' else []
            current = up
        return list(dict.fromkeys(found))

    a_rows = [[r[0], r[1], '-' if r[2] in ('—', '') else r[2], r[3]] for r in forms['A'][1]]
    d_rows, d2_rows = [], []
    for row in forms['D'][1]:
        node = next((n for n in doc.actions if action_code(n) == row[0] and n.get('type') == '0'), None)
        if node is None:
            d_rows.append(row)
            continue
        aid = node.get('id', '')
        function = marks(aid, '*')
        plus = marks(aid, '+')
        defaults = [p for p in dict.fromkeys(marks(aid, '.') + inherited(aid)) if p not in plus]
        args = ['-' + _describe(params[p]) for p in plus] + ['-/\u2060' + _describe(params[p]) for p in defaults]
        d_rows.append([row[0], row[1], row[2], '\n'.join(_describe(params[p]) for p in function), '\n'.join(args), row[5]])
        d2_rows += [[row[0], parameter_code(params[p]), 'Функция'] for p in function]
        d2_rows += [[row[0], parameter_code(params[p]), 'Аргумент'] for p in plus]
        d2_rows += [[row[0], parameter_code(params[p]), 'Аргумент по умолчанию'] for p in defaults]
    return {'A': (forms['A'][0], a_rows), 'B': forms['B'], 'D': (forms['D'][0], d_rows), 'D1': forms['D1'],
            'D2': (['Код ПД', 'Код парам.', 'Роль парам.'], d2_rows)}


def _number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 10**6


def sources_used(doc):
    """Formula and table numbers from the Примечания («По формуле (6.9): …», «По таблице 6.13»)."""
    formulas, tables = [], []
    for node in doc.actions:
        mark = node.get('mark', '') or ''
        formulas += re.findall(r'По формуле\s*\(([\w.,-]+)\)', mark)
        tables += re.findall(r'По таблиц\w*\s+([\d.]+\d)', mark)
    return list(dict.fromkeys(formulas)), list(dict.fromkeys(tables))


def form_c(doc, options):
    """Form C: УПИ — service parameters and those found by a specialist or a table; ППР — found by a formula;
    ЗПР — the array of results {X}; ПИ — the textbook (from the report options) with its formulas and tables."""
    params = sorted(doc.params_node.findall('param'), key=lambda p: (_number(p.get('group')), _number(p.get('number'))))
    nodes = {n.get('id', ''): n for n in doc.actions}
    found_by = {}
    for a, p, mark, _power in primary_links(doc)[0]:
        if mark == '*' and nodes.get(a) is not None and nodes[a].get('type') == '0':
            found_by.setdefault(p, nodes[a].get('formalization', ''))
    by_sign = {p.get('sign', ''): p for p in params}
    upi = [by_sign[s] for s in TEMPLATE_PARAMS if s in by_sign]
    ppr, zpr = [], []
    for p in params:
        sign = p.get('sign', '')
        if sign in TEMPLATE_PARAMS:
            continue
        if sign.startswith('{') and sign.endswith('}'):
            zpr.append(p)
        elif found_by.get(p.get('id', '')) == '0':
            ppr.append(p)
        else:
            upi.append(p)
    formulas, tables = sources_used(doc)
    book = options.source.strip() or '«Название пособия»: авторы, издательство, год (заполните)'
    used = []
    if formulas:
        used.append('формулы ' + ', '.join(f'({f})' for f in formulas))
    if tables:
        used.append('таблицы ' + ', '.join(tables))
    constant = book + (':\n' + '; '.join(used) if used else '')
    listing = lambda items: ';\n'.join(_describe(p) for p in items) or '-'
    return (['Тип информации', 'Вид информации', 'Содержание информации'],
            [['Постоянная', 'Текстовая', constant],
             ['Условно-постоянная', 'Параметрическая', listing(upi)],
             ['Промежуточные проектные решения', 'Параметрическая', listing(ppr)],
             ['Законченные проектные решения', 'Параметрическая', listing(zpr)]])


def data_schema(doc):
    """The objects side by side with «1 … n» between them; under each, its parameters «sign — name, code»."""
    objects = [(o.get('id', ''), o.get('name', '')) for o in doc.objects_node.findall('object')]
    params = sorted(doc.params_node.findall('param'), key=lambda p: (_number(p.get('group')), _number(p.get('number'))))
    columns = [[f"{p.get('sign', '')} — {p.get('name', '')}, {parameter_code(p)}" for p in params if p.get('o') == oid]
               for oid, _name in objects]
    header, height = [], max([len(c) for c in columns] or [0])
    for k, (_oid, name) in enumerate(objects):
        header.append(name)
        if k < len(objects) - 1:
            header.append('1')
    rows = []
    for r in range(height):
        row = []
        for k, column in enumerate(columns):
            row.append(column[r] if r < len(column) else '')
            if k < len(columns) - 1:
                row.append('n' if r == 0 else '')
        rows.append(row)
    return header, rows


def constant_tables(doc):
    """For every «По таблице N»: the parameter the block finds and the parameters that choose the row
    (the block's arguments and those of the alternatives it lies in; not the loop counter)."""
    nodes = {n.get('id', ''): n for n in doc.actions}
    params = {p.get('id', ''): p for p in doc.params_node.findall('param')}
    parent = {link.get('afe2', ''): link.get('afe1', '') for link in doc.links if link.get('type') == '2'}
    cells = {}
    for a, p, mark, _power in primary_links(doc)[0]:
        cells.setdefault(a, []).append((p, mark))
    loop = {p for a, items in cells.items() for p, m in items if m == '!'}
    result = {}
    for node in sorted(doc.actions, key=action_sort_key):
        match = re.search(r'По таблиц\w*\s+([\d.]+\d)', node.get('mark', '') or '')
        if not match or node.get('type') != '0':
            continue
        aid = node.get('id', '')
        found = [params[p] for p, m in cells.get(aid, []) if m == '*' and p in params]
        args = [p for p, m in cells.get(aid, []) if m == '+']
        current = aid
        while current in parent:
            up = parent[current]
            if nodes.get(up) is not None and nodes[up].get('type') == '1':
                args += [p for p, m in cells.get(up, []) if m == '?']
            current = up
        args = [params[p] for p in dict.fromkeys(args) if p in params and p not in loop
                and params[p].get('sign', '') not in TEMPLATE_PARAMS and p not in {f.get('id') for f in found}]
        entry = result.setdefault(match.group(1), {'found': [], 'args': []})
        entry['found'] += [f for f in found if f not in entry['found']]
        entry['args'] += [a for a in args if a not in entry['args']]
    return result


def matrix_images(doc, per_image=22):
    """The matrix diagram as pictures (rows: blocks, columns: parameters), at most `per_image` columns each."""
    _, Image, ImageDraw, ImageFont = _dependencies()
    forms, _ = project_forms(doc)
    headers, rows = forms['M']
    codes = headers[2:]
    font, bold = _font(ImageFont, 22), _font(ImageFont, 24)
    cell_w, cell_h, code_w, struct_w, head_h = 74, 40, 120, 60, 54
    images = []
    for start in range(0, len(codes), per_image):
        part = codes[start:start + per_image]
        width = struct_w + code_w + cell_w * len(part) + 2
        height = head_h + cell_h * len(rows) + 2
        image = Image.new('RGB', (width, height), 'white')
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, width - 1, height - 1), outline='black', width=2)
        x0 = struct_w + code_w
        draw.text((struct_w // 2, head_h // 2), 'Стр.', font=bold, fill='black', anchor='mm')
        draw.text((struct_w + code_w // 2, head_h // 2), 'Код ПД', font=bold, fill='black', anchor='mm')
        for k, code in enumerate(part):
            draw.text((x0 + cell_w * k + cell_w // 2, head_h // 2), str(code), font=font, fill='black', anchor='mm')
        for r, row in enumerate(rows):
            y = head_h + cell_h * r
            draw.line((0, y, width, y), fill='black', width=1)
            draw.text((struct_w // 2, y + cell_h // 2), str(row[0]), font=font, fill='black', anchor='mm')
            draw.text((struct_w + code_w // 2, y + cell_h // 2), str(row[1]), font=font, fill='black', anchor='mm')
            for k, value in enumerate(row[2 + start:2 + start + per_image]):
                if value:
                    draw.text((x0 + cell_w * k + cell_w // 2, y + cell_h // 2), str(value), font=bold,
                              fill='black', anchor='mm')
        for x in [struct_w, x0] + [x0 + cell_w * k for k in range(1, len(part) + 1)]:
            draw.line((x, 0, x, height), fill='black', width=1)
        stream = BytesIO()
        image.save(stream, format='PNG')
        stream.seek(0)
        images.append((stream, width, height, part[0], part[-1]))
    return images


# ---- the document ---------------------------------------------------------------------------------------
def create_report(doc, options=ReportOptions()):
    """Build a Word document from in-memory model projections; does not write the .is2."""
    docx, _, _, _ = _dependencies()
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt
    document = docx.Document(str(TEMPLATE_PATH))      # the title page of the reference report
    _fill_title_page(document, doc, options)
    document.core_properties.author = document.core_properties.last_modified_by = options.author.strip()
    document.core_properties.title = options.topic.strip() or doc.root.get('name', '')
    counters = {'section': 0, 'table': 0, 'figure': 0}
    ALIGN = {'center': WD_ALIGN_PARAGRAPH.CENTER, 'right': WD_ALIGN_PARAGRAPH.RIGHT,
             'justify': WD_ALIGN_PARAGRAPH.JUSTIFY, 'left': WD_ALIGN_PARAGRAPH.LEFT}

    def para(text='', *, align='justify', bold=False, before=0, after=0, indent=True, keep=False):
        paragraph = document.add_paragraph()
        fmt = paragraph.paragraph_format
        paragraph.alignment = ALIGN[align]
        fmt.line_spacing = 1.5
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.first_line_indent = Cm(1.25) if indent and align == 'justify' else Cm(0)
        fmt.keep_with_next = keep
        if text:
            run = paragraph.add_run(text)
            run.font.size, run.bold, run.font.name = Pt(FONT_PT), bold, 'Times New Roman'
        return paragraph

    def heading(title):
        counters['section'] += 1
        paragraph = para(f"{counters['section']}. {title}", align='center', bold=True, before=5, after=7, keep=True)
        paragraph.paragraph_format.page_break_before = True
        return paragraph

    def table_caption(title):
        counters['table'] += 1
        para(f"Таблица {counters['table']}.", align='right', after=10, keep=True)
        para(title, align='right', after=10, keep=True)

    def picture(stream, width, height, caption):
        counters['figure'] += 1
        holder = para(align='center', keep=True)
        size = min(TEXT_WIDTH_CM, MAX_PICTURE_HEIGHT_CM * width / max(1, height))
        holder.add_run().add_picture(stream, width=Cm(size))
        para(caption, align='center', before=1, after=5)

    def table(key, headers, rows, *, header_bold=True):
        widths = WIDTHS.get(key)
        result = document.add_table(rows=1, cols=len(headers))
        borders = OxmlElement('w:tblBorders')
        for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
            element = OxmlElement(f'w:{edge}')
            for name, value in (('val', 'single'), ('sz', '6'), ('space', '0'), ('color', '000000')):
                element.set(qn(f'w:{name}'), value)
            borders.append(element)
        result._tbl.tblPr.append(borders)
        repeat = OxmlElement('w:tblHeader')
        repeat.set(qn('w:val'), 'true')
        result.rows[0]._tr.get_or_add_trPr().append(repeat)
        left = LEFT_COLUMNS.get(key, set())
        for r, values in enumerate([headers] + list(rows)):
            row_cells = result.rows[0].cells if r == 0 else result.add_row().cells
            for c, (cell, value) in enumerate(zip(row_cells, values)):
                paragraph = cell.paragraphs[0]
                paragraph.alignment = ALIGN['left' if r and c in left else 'center']
                paragraph.paragraph_format.line_spacing = 1.5
                paragraph.paragraph_format.first_line_indent = Cm(0)
                run = paragraph.add_run(str(value if value is not None else ''))
                run.font.size, run.font.name = Pt(FONT_PT), 'Times New Roman'
                run.bold = bool(r == 0 and header_bold)
        if widths:                                      # tblGrid too: LibreOffice reads only the grid
            total = sum(widths)
            result.autofit = False
            for col, w in zip(result._tbl.tblGrid.findall(qn('w:gridCol')), widths):
                col.set(qn('w:w'), str(int(TEXT_WIDTH_CM * w / total * 567)))
            for row in result.rows:
                for cell, w in zip(row.cells, widths):
                    cell.width = Cm(TEXT_WIDTH_CM * w / total)
        para()
        return result

    actions = {node.get('id', ''): node for node in doc.actions}
    children = {link.get('afe2', '') for link in doc.links if link.get('type') == '2'}
    if options.diagrams:
        heading('ФУНКЦИОНАЛЬНАЯ ДИАГРАММА (ДЕКОМПОЗИЦИЯ)')
        for number, ident in enumerate(sheet_actions(doc), 1):        # the sheets as in IS-2, from the root z11
            code = action_code(actions[ident])
            image, width, height = diagram_image(doc, ident)
            kind = 'корневого' if ident not in children else 'действия'
            picture(image, width, height, f'Рисунок {number}. Декомпозиция {kind} {code}')
    if options.forms:
        forms = report_forms(doc)
        for key in ('A', 'B', 'C', 'D', 'D1', 'D2'):
            heading(TITLES[key])
            table_caption('Форма ' + key)
            headers, rows = form_c(doc, options) if key == 'C' else forms[key]
            if rows:
                table(key, headers, rows)
            else:
                para('Данные для формы отсутствуют.')
        heading('СХЕМА ДАННЫХ')
        table_caption('Схема данных')
        header, rows = data_schema(doc)
        if header:
            table('schema', header, rows)
        else:
            para('Объекты в проекте не заданы.')
    if options.placeholders:
        heading('ОПИСАНИЕ ТАБЛИЦ ПОСТОЯННОЙ ИНФОРМАЦИИ')
        used = constant_tables(doc)
        if used:
            para('В расчёте используются таблицы пособия (по Примечаниям формы D). Приведите каждую '
                 'в первой нормальной форме: столбцы — признаки выбора строки и найденные значения.')
            for number, entry in used.items():
                found = ', '.join(p.get('sign', '') for p in entry['found']) or '-'
                keys = ', '.join(p.get('sign', '') for p in entry['args']) or '-'
                para(f'Таблица {number}: находит {found}; выбор строки по {keys}.', indent=True)
        else:
            para('Таблицы пособия в Примечаниях («По таблице N») не указаны. Если расчёт использует таблицы, '
                 'приведите их здесь в первой нормальной форме.')
        heading('ПРОГРАММНАЯ РЕАЛИЗАЦИЯ')
        para('Опишите программную реализацию: язык, библиотеки, СУБД, состав файлов; снимки ввода, '
             'вывода, структуры программы и базы данных поместите в приложение.')
    if options.placeholders or options.matrix:
        heading('ПРИЛОЖЕНИЕ')
        appendix = 0
        if options.placeholders:
            para('Добавьте страницы пособия с вариантом и снимки программной реализации; '
                 'матричная диаграмма ниже — последнее приложение, перенумеруйте её после вставки.')
        if options.matrix:
            images = matrix_images(doc)
            for stream, width, height, first, last in images:
                appendix += 1
                suffix = f' (параметры {first}–{last})' if len(images) > 1 else ''
                holder = para(align='center', keep=True)
                holder.add_run().add_picture(stream, width=Cm(min(TEXT_WIDTH_CM, MAX_PICTURE_HEIGHT_CM * width / max(1, height))))
                para(f'Приложение {appendix} – Матричная диаграмма{suffix}', align='center')
    return document


def write_docx_report(doc, destination, options=ReportOptions(), *, source_path=None):
    destination = Path(destination)
    if source_path and (destination.resolve() == Path(source_path).resolve() or
                        (destination.exists() and Path(source_path).exists() and destination.samefile(source_path))):
        raise ValueError(tr('Нельзя сохранять отчёт поверх проекта .is2'))
    document = create_report(doc, options)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(prefix='.pzk-report-', suffix='.docx', dir=destination.parent, delete=False) as stream:
            tmp = Path(stream.name)
            document.save(stream)
        os.replace(tmp, destination)
    finally:
        if tmp is not None and tmp.exists(): tmp.unlink()
    return destination
