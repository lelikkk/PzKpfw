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

from .i18n import tr
from .decomposition_view import primitives
from .coursework import sheet_actions
from .matrix_view import grouped_matrix
from .specifications import FORM_NAMES, action_code, project_forms


@dataclass(frozen=True)
class ReportOptions:
    author: str = ''
    group: str = 'ИДБ-24-17'
    topic: str = ''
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
MAX_PICTURE_HEIGHT_CM = 20.0


def _set_text(paragraph, text):
    """Replace the text of a paragraph, keeping the formatting of its first run."""
    if paragraph.runs:
        paragraph.runs[0].text = text
        for run in paragraph.runs[1:]:
            run.text = ''
    else:
        paragraph.add_run(text)


def _fill_title_page(document, doc, options):
    """Fill the university title page (assets/title_page.docx); everything else in it stays as is."""
    year = str(date.today().year)
    tables = document.tables
    # «ГРУППЫ …»: always replaced, so that an empty group does not leave the template's ИДБ-24-17
    _set_text(tables[1].rows[0].cells[5].paragraphs[0], options.group.strip())
    if options.author.strip():                      # line under «СТУДЕНТА … КУРСА …»
        _set_text(tables[2].rows[0].cells[0].paragraphs[0], options.author.strip())
    topic = options.topic.strip() or doc.root.get('name', '')
    if topic:                                       # line under «НА ТЕМУ»
        _set_text(tables[3].rows[0].cells[0].paragraphs[0], topic)
    seen = set()
    for table in tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    if id(paragraph._p) in seen:
                        continue
                    seen.add(id(paragraph._p))
                    for run in paragraph.runs:
                        if re.search(r'20\d\d', run.text):
                            run.text = re.sub(r'20\d\d', year, run.text)


def _plain(paragraph, *, align='center', keep_next=False, space_after=6):
    """Reset the inherited justification, 1.25 cm indent and 1.5 line spacing of Normal."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    fmt = paragraph.paragraph_format
    paragraph.alignment = {'center': WD_ALIGN_PARAGRAPH.CENTER, 'left': WD_ALIGN_PARAGRAPH.LEFT}[align]
    fmt.first_line_indent = 0
    fmt.line_spacing = 1.0
    fmt.space_before = 0
    fmt.space_after = space_after * 12700
    fmt.keep_with_next = keep_next
    return paragraph


def _table(document, headers, rows, *, font_size=9):
    from docx.shared import Pt
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    table = document.add_table(rows=1, cols=len(headers))
    borders = OxmlElement('w:tblBorders')          # the title-page template has no 'Table Grid' style
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        element = OxmlElement(f'w:{edge}')
        for key, value in (('val', 'single'), ('sz', '4'), ('space', '0'), ('color', 'auto')):
            element.set(qn(f'w:{key}'), value)
        borders.append(element)
    table._tbl.tblPr.append(borders)
    table.autofit = True
    repeat = OxmlElement('w:tblHeader')
    repeat.set(qn('w:val'), 'true')
    table.rows[0]._tr.get_or_add_trPr().append(repeat)
    for cell, value in zip(table.rows[0].cells, headers):
        cell.text = str(value)
        for run in cell.paragraphs[0].runs: run.bold = True
    for row in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, row):
            cell.text = str(value or '')
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                _plain(paragraph, align='left', space_after=0)
                for run in paragraph.runs: run.font.size = Pt(font_size)
                paragraph.paragraph_format.space_after = Pt(0)
    return table


def create_report(doc, options=ReportOptions()):
    """Build a Word document from in-memory model projections; does not write the .is2."""
    docx, _, _, _ = _dependencies()
    from docx.shared import Cm, Pt, RGBColor
    document = docx.Document(str(TEMPLATE_PATH))      # the title page is the template itself
    _fill_title_page(document, doc, options)
    section = 0

    def heading(title):
        nonlocal section
        section += 1
        paragraph = document.add_paragraph(style='Heading 1')
        _plain(paragraph, keep_next=True, space_after=12)
        run = paragraph.add_run(f'{section}. {title}')
        run.bold, run.font.size, run.font.name = True, Pt(14), 'Times New Roman'
        run.font.color.rgb = RGBColor(0, 0, 0)
        if section == 1:
            paragraph.paragraph_format.page_break_before = True      # content starts on page 2
        return paragraph

    if options.diagrams:
        heading(tr('Функциональная диаграмма (декомпозиция)'))
        actions = {node.get('id', ''): node for node in doc.actions}
        children = {link.get('afe2', '') for link in doc.links if link.get('type') == '2'}
        # Sheets as in IS-2, starting with the root z11; no overview diagram, no tiles.
        for number, ident in enumerate(sheet_actions(doc), 1):
            code = action_code(actions[ident])
            image, width, height = diagram_image(doc, ident)
            picture = document.add_paragraph()
            _plain(picture, keep_next=True, space_after=2)
            picture.add_run().add_picture(image, width=Cm(min(TEXT_WIDTH_CM, width * 2.54 / 96,
                                                                MAX_PICTURE_HEIGHT_CM * width / height)))
            caption = document.add_paragraph()
            _plain(caption, space_after=12)
            if ident not in children:
                caption_text = tr('Рисунок {number}. Декомпозиция корневого действия {code}')
            else:
                caption_text = tr('Рисунок {number}. Декомпозиция действия {code}')
            caption.add_run(caption_text.format(number=number, code=code))
    forms, warnings = project_forms(doc)
    if options.forms:
        for key in ('A', 'B', 'D', 'D1', 'D2'):
            if key == 'D' and options.placeholders:
                heading(tr('Форма C: классификация информации'))
                document.add_paragraph(tr('Заполните по материалам работы и требованиям преподавателя.'))
            heading(tr(FORM_NAMES[key]))
            headers, rows = forms[key]
            if rows: _table(document, headers, rows)
            else: document.add_paragraph(tr('Данные для формы отсутствуют.'))
    if options.matrix:
        heading(tr('Матричная диаграмма'))
        document.add_paragraph(tr('Структурные обозначения рассчитаны по данным проекта; проверьте их соответствие ИС-2.'))
        headers, rows, _, matrix_warnings = grouped_matrix(doc)
        if not rows or len(headers) <= 2:
            document.add_paragraph(tr('Матрица пуста или слишком велика для отображения. Проверьте проект и экспорт CSV.'))
        else:
            for start in range(2, len(headers), 6):
                indices = list(range(start, min(start + 6, len(headers))))
                document.add_paragraph(tr('Параметры {first}–{last}').format(first=start - 1, last=indices[-1] - 1))
                _table(document, headers[:2] + [headers[i] for i in indices],
                       [row[:2] + [row[i] for i in indices] for row in rows], font_size=8)
    if options.placeholders:
        heading(tr('Схема данных'))
        document.add_paragraph(tr('Связь объектов и параметров проекта. Схему базы данных дополните вручную.'))
        if forms['D1'][1]:
            _table(document, forms['D1'][0], forms['D1'][1])
        else:
            document.add_paragraph(tr('Объекты и параметры в проекте не заданы.'))
        for title, body in (
            (tr('Описание таблиц постоянной информации'), tr('Добавьте необходимые таблицы из исходных данных.')),
            (tr('Программная реализация'), tr('Добавьте описание реализации и её изображения.')),
            (tr('Приложение'), tr('Добавьте необходимые материалы.')),
        ):
            heading(title)
            document.add_paragraph(body)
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
