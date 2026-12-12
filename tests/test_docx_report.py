import tempfile
import unittest
import unittest.mock
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from is2_re.coursework import create_course_project, sheet_actions
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules" / "is2_check"))
from is2_check.report import ReportOptions, TEMPLATE_PATH, write_docx_report  # noqa: E402  (module since 1.3.2)
from is2_re.specifications import add_primary_link
from is2_re import i18n


class DocxReportTests(unittest.TestCase):
    def setUp(self):
        self.doc = create_course_project('Тема проекта', 'Корневое действие')
        action = self.doc.add_action('Элементарное действие', action_type='0', parent_id='1', symbol='122', level=2, number=1)
        obj = self.doc.add_object('Деталь')
        parameter = self.doc.add_parameter({'name':'Диаметр', 'sign':'d', 'group':'5', 'number':'1', 'o':obj})
        add_primary_link(self.doc, action, parameter, '*')

    def test_export_has_editable_forms_images_and_no_model_mutation(self):
        before = self.doc.to_bytes()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'report.docx'
            write_docx_report(self.doc, path)
            document = Document(path)
            text = '\n'.join(p.text for p in document.paragraphs)
            cells = '\n'.join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
            self.assertIn('ИДБ-24-17', cells)
            self.assertIn('Тема проекта', cells)
            self.assertIn('4. ФОРМА C: КЛАССИФИКАЦИЯ ИНФОРМАЦИИ', text)
            self.assertNotIn('Харин', text)
            self.assertGreaterEqual(len(document.inline_shapes), 2)        # the sheet and the matrix
            tables = [[[cell.text for cell in row.cells] for row in table.rows] for table in document.tables]
            self.assertTrue(any(row[:2] == ['A5.1', 'Диаметр'] for table in tables for row in table))
            self.assertTrue(any(table[0] == ['Код ПД1', 'Код ПД2', 'Код ПД3', 'Вид компоновки'] for table in tables))
            self.assertIsNone(ZipFile(path).testzip())
        self.assertEqual(self.doc.to_bytes(), before)

    def test_sections_captions_and_appendix_follow_the_reference_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'report.docx'
            write_docx_report(self.doc, path)
            paragraphs = Document(path).paragraphs
        text = [p.text for p in paragraphs]
        headings = [t for t in text if t[:1].isdigit() and '. ' in t and t.split('. ', 1)[1].isupper()]
        self.assertEqual([h.split('. ', 1)[1] for h in headings], [
            'ФУНКЦИОНАЛЬНАЯ ДИАГРАММА (ДЕКОМПОЗИЦИЯ)', 'ФОРМА А: ОПИСАНИЕ СТРУКТУРЫ ДЕЙСТВИЙ ПРЕДМЕТНОЙ ЗАДАЧИ',
            'ФОРМА B: ОПИСАНИЕ ДЕЙСТВИЙ ПРЕДМЕТНОЙ ЗАДАЧИ', 'ФОРМА C: КЛАССИФИКАЦИЯ ИНФОРМАЦИИ',
            'ФОРМА D: ОПИСАНИЕ ЭЛЕМЕНТАРНЫХ ДЕЙСТВИЙ', 'ФОРМА D1: ОПИСАНИЕ ПАРАМЕТРОВ', 'ФОРМА D2: ОПИСАНИЕ ПОТОКОВ ДАННЫХ',
            'СХЕМА ДАННЫХ', 'ОПИСАНИЕ ТАБЛИЦ ПОСТОЯННОЙ ИНФОРМАЦИИ', 'ПРОГРАММНАЯ РЕАЛИЗАЦИЯ', 'ПРИЛОЖЕНИЕ'])
        self.assertEqual(text[text.index('Таблица 1.') + 1], 'Форма A')
        self.assertIn('Рисунок 1. Декомпозиция корневого z11', text)
        self.assertIn('Приложение 1 – Матричная диаграмма', text)
        heading = next(p for p in paragraphs if p.text == headings[0])
        self.assertTrue(heading.paragraph_format.page_break_before)
        self.assertTrue(all(run.bold for run in heading.runs))

    def test_form_d_d2_c_and_the_schema_are_printed_as_in_is2(self):
        from is2_re.document import ProjectDocument
        from is2_check.report import report_forms, form_c, data_schema
        doc = ProjectDocument.load(Path(__file__).resolve().parent / 'data' / 'is2_sheets_variant2.is2')
        forms = report_forms(doc)
        rows = {row[0]: row for row in forms['D'][1]}
        # z31 finds i; its arguments are the defaults «.» of the template written as «-/»
        self.assertEqual(rows['z31'][3], 'Количество передач, i')
        self.assertTrue(all(line.startswith('-/') for line in rows['z31'][4].split('\n')))
        self.assertIn('-/\u2060Код узла, KUZ', rows['z31'][4].split('\n'))
        # own arguments «-» first, then the inherited loop counter, never twice
        z45 = rows['z45'][4].split('\n')
        self.assertTrue(z45[0].startswith('-') and not z45[0].startswith('-/'))
        self.assertEqual(z45[-1], '-/\u2060Количество передач, i')
        self.assertEqual(len(z45), len(set(line.replace('/\u2060', '') for line in z45)))
        headers, d2 = forms['D2']
        self.assertEqual(headers, ['Код ПД', 'Код парам.', 'Роль парам.'])
        self.assertEqual({row[2] for row in d2}, {'Функция', 'Аргумент', 'Аргумент по умолчанию'})
        self.assertEqual({row[0] for row in d2}, set(rows))                       # elementary actions only
        self.assertEqual(sum(1 for row in d2 if row[2] == 'Функция'), sum(len(r[3].split('\n')) for r in rows.values()))
        _, c = form_c(doc, ReportOptions(source='Пособие'))
        self.assertEqual([row[0] for row in c], ['Постоянная', 'Условно-постоянная', 'Промежуточные проектные решения',
                                                'Законченные проектные решения'])
        self.assertTrue(c[0][2].startswith('Пособие'))
        self.assertTrue(c[1][2].startswith('Код узла, KUZ;'))
        self.assertNotIn(', i;', c[2][2])
        header, schema = data_schema(doc)
        self.assertEqual(header[1::2], ['1'] * (len(header) // 2))
        self.assertEqual(schema[0][0], 'KUZ — Код узла, A1.1')
        self.assertEqual(schema[0][1], 'n')

    def test_course_is_taken_from_the_group(self):
        from datetime import date
        from is2_check.report import course_of
        self.assertEqual(course_of('ИДБ-24-17', date(2026, 12, 12)), 3)
        self.assertEqual(course_of('ИДБ-24-17', date(2026, 5, 1)), 2)
        self.assertIsNone(course_of('группа', date(2026, 12, 12)))

    def test_title_page_is_the_reference_title_page_and_is_filled(self):
        template = Document(str(TEMPLATE_PATH))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'report.docx'
            write_docx_report(self.doc, path, ReportOptions(author='Иванов И. И.', group='ИДБ-24-01', topic='Моя тема',
                                                            diagrams=False, forms=False, matrix=False, placeholders=False))
            report = Document(path)
        cells = '\n'.join(cell.text for table in report.tables for row in table.rows for cell in row.cells)
        for value in ('Иванов И. И.', 'ИДБ-24-01', 'Моя тема', 'Гаврилова С.А.', '09.03.04 Программная инженерия'):
            self.assertIn(value, cells)
        self.assertNotIn('ИДБ-24-17', cells)
        self.assertNotIn('Шефер', cells)
        self.assertEqual(len(report.tables), len(template.tables))
        text = [p.text for p in report.paragraphs]
        self.assertIn('КУРСОВОЙ ПРОЕКТ\nПО ДИСЦИПЛИНЕ', text)
        self.assertIn('«Базы данных»', text)

    def test_each_sheet_is_one_picture_with_a_caption_starting_from_the_root(self):
        child = self.doc.add_action('Составное действие', action_type='2', parent_id='1', symbol='122', level=2, number=2)
        self.doc.add_action('Вложенное', action_type='0', parent_id=child, symbol='122', level=3, number=1)
        self.doc.add_action('Вложенное 2', action_type='0', parent_id=child, symbol='122', level=3, number=2)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'report.docx'
            write_docx_report(self.doc, path, ReportOptions(forms=False, matrix=False, placeholders=False))
            document = Document(path)
        sheets = sheet_actions(self.doc)
        self.assertGreaterEqual(len(sheets), 2)
        text = [p.text for p in document.paragraphs]
        self.assertIn('1. ФУНКЦИОНАЛЬНАЯ ДИАГРАММА (ДЕКОМПОЗИЦИЯ)', text)
        captions = [t for t in text if t.startswith('Рисунок ')]
        self.assertEqual(len(captions), len(sheets))
        self.assertEqual(captions[0], 'Рисунок 1. Декомпозиция корневого z11')
        self.assertTrue(all('Декомпозиция действия z' in c for c in captions[1:]))
        joined = '\n'.join(text)
        for banned in ('Полная диаграмма', 'Часть '):
            self.assertNotIn(banned, joined)

    def test_selection_and_cannot_overwrite_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.is2'
            path.write_bytes(b'original')
            with self.assertRaises(ValueError):
                write_docx_report(self.doc, path, source_path=path)
            self.assertEqual(path.read_bytes(), b'original')
            out = path.with_suffix('.docx')
            write_docx_report(self.doc, out, ReportOptions(diagrams=False, forms=True, matrix=False, placeholders=False))
            document = Document(out)
            self.assertEqual(len(document.tables), len(Document(str(TEMPLATE_PATH)).tables) + 7)   # A, B, C, D, D1, D2, schema


if __name__ == '__main__':
    unittest.main()


class ReportModuleTests(unittest.TestCase):
    """The report is a command of the «Помощник по курсовой» module since 1.3.2."""

    def make_api(self, folder, doc, project):
        class Api:
            toolkit = "tk"
            commands = []
            notes = []

            @property
            def data_dir(self):                     # a property, as in ModuleAPI
                return Path(folder)

            def document(self):
                return doc

            def project_path(self):
                return project

            def notify(self, text):
                self.notes.append(text)

            def run_in_background(self, work, done=None, failed=None):
                try:
                    result = work()
                except Exception as exc:  # noqa: BLE001
                    if failed:
                        failed(exc)
                    return
                if done:
                    done(result)

            def add_menu_command(self, label, callback):
                self.commands.append((label, callback))

            def add_side_panel(self, *args, **kwargs):
                return None
        return Api()

    def test_fields_are_remembered_and_written(self):
        from is2_check import report_ui
        doc = create_course_project('Тема проекта', 'Корневое действие')
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / 'вариант13.is2'
            api = self.make_api(folder, doc, project)
            fields = report_ui.load_fields(api, doc)
            self.assertEqual((fields['author'], fields['group'], fields['topic']), ('', '', 'Тема проекта'))
            fields.update(author='Салгереев М.А.', group='ИДБ-24-17', topic='Цепная передача', matrix=False)
            report_ui.save_fields(api, fields)
            again = report_ui.load_fields(api, doc)
            self.assertEqual((again['author'], again['topic'], again['matrix']), ('Салгереев М.А.', 'Цепная передача', False))
            self.assertEqual(Path(report_ui.default_target(api)).name, 'вариант13 — отчёт.docx')
            target = str(Path(folder) / 'r.docx')
            results = []
            report_ui.write_in_background(api, target, again, results.append, self.fail)
            self.assertEqual([str(r) for r in results], [target])
            cells = '\n'.join(c.text for t in Document(target).tables for r in t.rows for c in r.cells)
            self.assertIn('Цепная передача', cells)
            self.assertIn('Салгереев М.А.', cells)

    def test_module_registers_the_command(self):
        import is2_check
        from is2_check.report_ui import COMMAND
        with tempfile.TemporaryDirectory() as folder:
            api = self.make_api(folder, None, None)
            api.commands = []
            with unittest.mock.patch.object(is2_check, 'CheckPanel', create=True):
                try:
                    is2_check.register(api)
                except Exception:  # the Tk panel needs a window; the command is added before it
                    pass
            self.assertIn(COMMAND, [label for label, _ in api.commands])
