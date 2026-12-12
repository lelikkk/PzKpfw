"""Modules shipped in modules/: «Помощник по курсовой» and «ИИ-помощник»,
plus the core pieces they use (secrets store, module API 1.1.1)."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for folder in ("is2_check", "ai_assistant"):
    path = str(ROOT / "modules" / folder)
    if path not in sys.path:
        sys.path.insert(0, path)

from is2_re import secrets_store  # noqa: E402
from is2_re.coursework import spd_sheet_heads  # noqa: E402
from is2_re.document import ProjectDocument  # noqa: E402
from is2_re.specifications import action_code  # noqa: E402

from is2_check.rules import branch_argument_moves, check, hoist_branch_arguments  # noqa: E402
from ai_assistant import providers  # noqa: E402
from ai_assistant.context import describe_project  # noqa: E402
from ai_assistant.edits import EditError, EditPlan, parse_edit_blocks, strip_edit_blocks  # noqa: E402

SAMPLE = ROOT / "tests" / "data" / "is2_sheets_variant2.is2"


def load():
    return ProjectDocument.from_bytes(SAMPLE.read_bytes())


def code_map(doc):
    return {action_code(n): n.get("id") for n in doc.actions}


def to_skill_v2(doc):
    """The sample was made before the teacher's corrections (skill v2): bring it to the new rules."""
    ids = code_map(doc)
    hoist_branch_arguments(doc.root)
    for code, mark in (("z6.15", "Константа: C2 = 1"), ("z74", "Константа: C0 = 1"),
                       ("z83", "Константа: C0 = 0,9"), ("z84", "Константа: C0 = 0,8")):
        doc.update_action(ids[code], mark=mark, formalization="1")
    doc.update_action(ids["z6.22"], mark="По таблице 1.4")
    return doc


class CheckRulesTests(unittest.TestCase):
    def test_old_sample_has_no_errors(self):
        self.assertEqual([f for f in check(load().root) if f.level == "error"], [])

    def test_clean_course_project_has_no_findings(self):
        self.assertEqual([f for f in check(to_skill_v2(load()).root) if f.level != "info"], [])

    def test_branch_arguments_move_to_the_alternative(self):
        doc = load()
        ids = code_map(doc)
        moves = branch_argument_moves(doc.root)
        self.assertIn(("z5.15", "z6.21", "bCalc"), moves)
        self.assertEqual(len(moves), len([f for f in check(doc.root) if f.rule == "branch-arg"]))
        removed = hoist_branch_arguments(doc.root)
        self.assertEqual(removed, len(moves))
        self.assertFalse(branch_argument_moves(doc.root))
        cells = {(c.get("e1"), c.get("e2"), c.get("char")) for c in doc.root.find("./models/primaryModel/matrix")}
        bcalc = next(p.get("id") for p in doc.params_node.findall("param") if p.get("sign") == "bCalc")
        self.assertIn((ids["z5.15"], bcalc, "63"), cells)
        self.assertNotIn((ids["z6.21"], bcalc, "43"), cells)
        self.assertEqual(hoist_branch_arguments(doc.root), 0)         # idempotent
        self.assertNotIn("branch-arg", {f.rule for f in check(doc.root)})

    def test_mark_rules_of_the_skill(self):
        doc = to_skill_v2(load())
        ids = code_map(doc)
        doc.update_action(ids["z55"], mark="F = 10^3*N/v (1.10)")                      # not one of the 4 forms
        doc.update_action(ids["z57"], mark="По формуле: sigma0 = 1.8")                 # table block with a formula
        doc.update_action(ids["z59"], mark="По формуле (1.12): sigmaF0 = A +- W*delta/D1")
        doc.update_action(ids["z45"], name="Расчет допускаемого напряжения (σF), sigmaF")   # book designation: allowed
        matrix = doc.root.find("./models/primaryModel/matrix")
        import xml.etree.ElementTree as ET
        ET.SubElement(matrix, "AElement", {"e1": ids["z53"], "e3": "0", "e2": "12", "id": "0", "name": "",
                                           "char": "43", "power": "1", "type": "4"})   # specialist block with + D1
        found = {(f.code, f.rule) for f in check(doc.root)}
        self.assertIn(("z55", "mark-format"), found)
        self.assertIn(("z57", "mark-formal"), found)
        self.assertIn(("z59", "mark-plusminus"), found)
        self.assertIn(("z53", "expert-args"), found)
        self.assertNotIn(("z45", "typography"), found)

    def test_alternative_argument_found_after_the_alternative(self):
        doc = to_skill_v2(load())
        ids = code_map(doc)
        matrix = doc.root.find("./models/primaryModel/matrix")
        import xml.etree.ElementTree as ET
        sigma = next(p.get("id") for p in doc.params_node.findall("param") if p.get("sign") == "sigmaF")
        ET.SubElement(matrix, "AElement", {"e1": ids["z52"], "e3": "0", "e2": sigma, "id": "0", "name": "",
                                           "char": "63", "power": "1", "type": "4"})   # sigmaF is found later
        self.assertIn(("z52", "alt-arg-late"), {(f.code, f.rule) for f in check(doc.root)})

    def test_constructions_and_matrix_rules(self):
        doc = load()
        ids = code_map(doc)
        # A third branch of an alternative and a function used before it is found.
        doc.add_action("Третья ветвь, b", action_type="0", parent_id=ids["z5.15"])
        matrix = doc.root.find("./models/primaryModel/matrix")
        for cell in matrix:
            if cell.get("e1") == ids["z5.14"] and cell.get("char") == "42":
                matrix.remove(cell)          # bCalc no longer found…
                break
        rules = {(f.level, f.rule) for f in check(doc.root)}
        self.assertIn(("error", "alt-2"), rules)
        self.assertIn(("warning", "never-found"), rules)

    def test_found_twice_and_typography(self):
        doc = load()
        ids = code_map(doc)
        matrix = doc.root.find("./models/primaryModel/matrix")
        import xml.etree.ElementTree as ET
        ET.SubElement(matrix, "AElement", {"e1": ids["z61"], "e3": "0", "e2": "12", "id": "0", "name": "",
                                           "char": "42", "power": "1", "type": "4"})   # D1 found twice, z61 two functions
        doc.update_action(ids["z5.14"], mark="bCalc = F/(delta·sigmaF) (1.13).")
        found = {f.rule for f in check(doc.root)}
        self.assertTrue({"found-twice", "one-function", "typography", "mark-style"} <= found)

    def test_sheet_overflow(self):
        doc = load()
        ids = code_map(doc)
        for n in range(5):
            doc.add_action(f"Лишний блок {n}, b", action_type="0", parent_id=ids["z32"])
        self.assertIn("seq-6", {f.rule for f in check(doc.root)})


class EditPlanTests(unittest.TestCase):
    REPLY = """Предлагаю:
```pzkpfw-edit
{"summary": "K1", "operations": [
 {"op": "add_param", "sign": "K1", "name": "Коэффициент K1", "group": 9, "object": "Деталь"},
 {"op": "add", "parent": "z44", "type": "элемент", "name": "Определение K1, K1", "formalization": "Э",
  "mark": "Определяется специалистом", "position": "start", "id": "$1"},
 {"op": "link", "block": "$1", "param": "K1", "role": "*"},
 {"op": "update", "block": "z5.11", "name": "Определение коэффициента угла обхвата, C1"},
 {"op": "move", "block": "z43", "position": {"after": "z44"}}
]}
```
Готово."""

    def test_parse_describe_apply(self):
        blocks = parse_edit_blocks(self.REPLY)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(strip_edit_blocks(self.REPLY), "Предлагаю:\n\nГотово.")
        plan = EditPlan.from_block(blocks[0])
        self.assertEqual(len(plan.lines), 5)
        self.assertIn("Новый параметр K1", plan.lines[0])
        doc = load()
        heads_before = [doc.action(i).get("name") for i in spd_sheet_heads(doc)]
        plan.apply(doc)
        self.assertEqual(doc.validate(deep=True), [])
        new = next(n for n in doc.actions if n.get("name") == "Определение K1, K1")
        self.assertEqual(new.get("formalization"), "1")
        # SPD sheets stay on the same blocks after renumbering.
        self.assertEqual(sorted(doc.action(i).get("name") for i in spd_sheet_heads(doc)), sorted(heads_before))
        self.assertEqual([f for f in check(doc.root) if f.level == "error"], [])

    def test_element_parent_becomes_sequence(self):
        doc = load()
        plan = EditPlan.from_block({"operations": [
            {"op": "add", "parent": "z45", "type": "элемент", "name": "Расчет a, a"},
            {"op": "add", "parent": "z45", "type": "элемент", "name": "Расчет b, b"}]})
        ident = code_map(doc)["z45"]
        plan.apply(doc)
        self.assertEqual(doc.action(ident).get("type"), "2")
        self.assertEqual(len(doc.sibling_order(ident)), 2)

    def test_bad_reference_is_reported(self):
        plan = EditPlan.from_block({"operations": [{"op": "delete", "block": "z99"}]})
        with self.assertRaises(EditError):
            plan.apply(load())
        with self.assertRaises(EditError):
            EditPlan.from_block(parse_edit_blocks("```pzkpfw-edit\n{oops\n```")[0])


class ProviderTests(unittest.TestCase):
    def request(self, key):
        provider = providers.PROVIDERS[key]
        req = providers.ChatRequest(provider, "m", "system", [{"role": "user", "content": "hi"}], "KEY")
        return providers.build_http_request(req, stream=True)

    def test_anthropic_request(self):
        http = self.request("anthropic")
        body = json.loads(http.data)
        self.assertTrue(http.full_url.endswith("/v1/messages"))
        self.assertEqual(http.get_header("X-api-key"), "KEY")
        self.assertEqual(body["system"], "system")
        self.assertTrue(body["stream"])

    def test_openai_request(self):
        http = self.request("openai")
        body = json.loads(http.data)
        self.assertTrue(http.full_url.endswith("/v1/chat/completions"))
        self.assertEqual(http.get_header("Authorization"), "Bearer KEY")
        self.assertEqual(body["messages"][0], {"role": "system", "content": "system"})

    def test_stream_events(self):
        anthropic, openai = providers.PROVIDERS["anthropic"], providers.PROVIDERS["openai"]
        self.assertEqual(providers.parse_stream_event(
            anthropic, '{"type":"content_block_delta","delta":{"type":"text_delta","text":"Привет"}}'), "Привет")
        self.assertIsNone(providers.parse_stream_event(anthropic, '{"type":"message_stop"}'))
        self.assertEqual(providers.parse_stream_event(openai, '{"choices":[{"delta":{"content":"ok"}}]}'), "ok")
        self.assertIsNone(providers.parse_stream_event(openai, "[DONE]"))
        with self.assertRaises(providers.ChatError):
            providers.parse_stream_event(openai, '{"error":{"message":"bad"}}')

    def test_services_to_choose(self):
        names = [service.name for service in providers.SERVICES]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(providers.SERVICES[0].name, providers.AUTO)                  # default: found from the key
        for service in providers.SERVICES:
            if service.base_url:
                self.assertTrue(service.base_url.startswith(("https://", "http://localhost")), service.name)
                self.assertIs(providers.service_for_url(service.base_url + "/"), service)
            if service.key_url:
                self.assertTrue(service.key_url.startswith("https://"), service.name)
            self.assertTrue(service.steps, service.name)
        groq = next(s for s in providers.SERVICES if s.name.startswith("Groq"))
        self.assertEqual(groq.base_url, "https://api.groq.com/openai/v1")
        self.assertIn("console.groq.com/keys", groq.key_url)
        self.assertIs(providers.service_for_url(""), providers.SERVICES[0])
        self.assertEqual(providers.service_for_url("https://my-reseller.example/v1").name,
                         "Другой сервис или посредник")
        self.assertEqual(providers._candidates("gsk_" + "a" * 40, "")[0][1], groq.base_url)
        gemini = providers._candidates("AIza" + "b" * 35, "")[0]
        self.assertEqual(gemini[1], "https://generativelanguage.googleapis.com/v1beta/openai")

    def test_default_model_on_groq(self):
        compatible = providers.PROVIDERS["compatible"]
        self.assertEqual(providers.pick_model(["openai/gpt-oss-20b", "openai/gpt-oss-120b", "whisper-large-v3",
                                               "llama-3.1-8b-instant"], compatible), "openai/gpt-oss-120b")
        self.assertEqual(providers.pick_model(["llama-3.1-8b-instant", "llama-3.3-70b-versatile"], compatible),
                         "llama-3.3-70b-versatile")

    def test_request_too_large_is_explained(self):
        text = providers.explain_http_error(413, '{"error": {"message": "Request too large"}}',
                                            providers.PROVIDERS["compatible"])
        self.assertIn("Передавать открытый проект", text)
        self.assertIn("Request too large", text)

    def test_errors_are_explained(self):
        self.assertIn("Ключ API не принят", providers.explain_http_error(401, "{}", providers.PROVIDERS["openai"]))

    def test_context_lists_blocks_and_parameters(self):
        text = describe_project(load(), selected_id=None)
        self.assertIn("z5.10 | последовательность", text)
        self.assertIn("bCalc | A5.6", text)


class SecretsTests(unittest.TestCase):
    def test_file_backend_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"PZKPFW_SECRETS": "file", "LOCALAPPDATA": tmp, "XDG_DATA_HOME": tmp}):
            self.assertEqual(secrets_store.backend(), "file")
            self.assertIsNone(secrets_store.get_secret("t/key"))
            secrets_store.set_secret("t/key", "sk-test-1234567890")
            self.assertEqual(secrets_store.get_secret("t/key"), "sk-test-1234567890")
            raw = (Path(tmp) / "PzKpfw" / "secrets.json").read_text(encoding="utf-8")
            self.assertNotIn("sk-test", raw)
            secrets_store.delete_secret("t/key")
            self.assertIsNone(secrets_store.get_secret("t/key"))
        self.assertEqual(secrets_store.mask("sk-ant-api03-abcdefgh1234"), "sk-ant…1234")

    @unittest.skipUnless(sys.platform == "win32", "Windows Credential Manager")
    def test_windows_credential_manager(self):
        name = "tests/roundtrip"
        try:
            secrets_store.set_secret(name, "секрет-123")
            self.assertEqual(secrets_store.get_secret(name), "секрет-123")
        finally:
            secrets_store.delete_secret(name)
        self.assertIsNone(secrets_store.get_secret(name))


class CatalogueTests(unittest.TestCase):
    def test_index_matches_the_module_folders(self):
        spec = importlib.util.spec_from_file_location("build_modules", ROOT / "tools" / "build_modules.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(module.main(["--output", tmp]), 0,
                             "modules/index.json is out of date: run tools/build_modules.py --update")

    def test_archives_do_not_depend_on_the_operating_system(self):
        # zipfile writes the packing OS into the headers; Windows and Linux must give the same bytes.
        spec = importlib.util.spec_from_file_location("pack_module", ROOT / "tools" / "pack_module.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        digests = set()
        for platform in ("win32", "linux"):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sys, "platform", platform):
                digests.add(module.pack(ROOT / "modules" / "is2_check", Path(tmp))[1]["sha256"])
        self.assertEqual(len(digests), 1)


if __name__ == "__main__":
    unittest.main()


class ModuleHostTests(unittest.TestCase):
    """The 1.1.1 module API on the real window: dock panels, selection, preview, background work."""

    def setUp(self):
        import tkinter as tk
        self.tmp = tempfile.TemporaryDirectory()
        self.patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name, "APPDATA": self.tmp.name,
                                                  "XDG_DATA_HOME": self.tmp.name, "LOCALAPPDATA": self.tmp.name,
                                                  "PZKPFW_SECRETS": "file"})
        self.patch.start()
        try:
            from is2_re.gui import Is2Studio
            self.app = Is2Studio()
        except tk.TclError as exc:
            self.patch.stop()
            self.tmp.cleanup()
            self.skipTest(f"no display: {exc}")
        self.app.update()

    def tearDown(self):
        self.app.dirty = False
        self.app.destroy()
        self.patch.stop()
        self.tmp.cleanup()

    def test_panels_preview_and_background(self):
        from types import SimpleNamespace
        from is2_re import gui
        from is2_re.modules import ModuleAPI, InstalledModule, parse_manifest
        manifest = parse_manifest({"id": "is2-check", "name": "Проверка", "version": "1.0.0",
                                   "entry": "is2_check:register", "min_app_version": "1.1.1"})
        module = InstalledModule(manifest, Path(self.tmp.name), True)
        api = ModuleAPI(self.app, module)
        import is2_check
        is2_check.register(api)
        app = self.app
        app.doc = load()
        app._reset_history(saved=True)
        app.refresh_all()
        app._set_enabled(True)
        dock = app.module_dock
        key = next(iter(dock.panels))
        self.assertIn(dock.panels[key].button, app._right_group())
        dock.panels[key].button.invoke()
        app.update()
        self.assertTrue(dock.is_open and dock.winfo_ismapped())
        self.assertLess(dock.winfo_rootx(), app.winfo_rootx() + app.winfo_width())
        # select_action reveals the block on the diagram
        ident = code_map(app.doc)["z5.12"]
        api.select_action(ident)
        app.update()
        self.assertEqual(app.course_panel.selected_id, ident)
        self.assertTrue(app.course_panel.canvas.find_withtag("course-action:" + ident))
        # preview_change: cancelled → unchanged; confirmed → one undoable edit
        rename = lambda doc: doc.update_action(ident, name="Новое имя, C2")
        with mock.patch.object(gui.ChangePreviewDialog, "ask", return_value=False):
            self.assertFalse(api.preview_change("t", ["x"], rename))
        self.assertNotEqual(app.doc.action(ident).get("name"), "Новое имя, C2")
        with mock.patch.object(gui.ChangePreviewDialog, "ask", return_value=True):
            self.assertTrue(api.preview_change("t", ["x"], rename))
        self.assertEqual(app.doc.action(ident).get("name"), "Новое имя, C2")
        app.undo()
        self.assertNotEqual(app.doc.action(ident).get("name"), "Новое имя, C2")
        # background work comes back on the Tk thread
        results = []
        api.run_in_background(lambda: 6 * 7, results.append)
        for _ in range(100):
            app.update()
            if results:
                break
            __import__("time").sleep(0.01)
        self.assertEqual(results, [42])
        # secrets are per module
        api.set_secret("key", "abc123456789")
        self.assertEqual(secrets_store.get_secret("is2-check/key"), "abc123456789")
        dock.hide()
        app.update()
        self.assertFalse(dock.winfo_ismapped())


class ViewStateLocationTests(unittest.TestCase):
    def test_state_is_kept_in_the_data_folder_and_old_file_migrates(self):
        from is2_re.view_state import legacy_sidecar_path, load_view_state, save_view_state, sidecar_path
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            project = tmp / "downloads" / "p.is2"
            project.parent.mkdir()
            project.write_bytes(SAMPLE.read_bytes())
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(tmp / "local"), "XDG_DATA_HOME": str(tmp / "local")}):
                legacy = legacy_sidecar_path(project)
                legacy.write_text(json.dumps({"schema_version": 3, "zoom": 1.5}), encoding="utf-8")
                self.assertEqual(load_view_state(project)["zoom"], 1.5)          # old file still read
                target = save_view_state(project, positions={}, zoom=1.25)
                self.assertTrue(target.is_relative_to(tmp / "local"))
                self.assertEqual(target, sidecar_path(project))
                self.assertFalse(legacy.exists())                               # nothing left beside the project
                self.assertEqual(list(project.parent.iterdir()), [project])
                self.assertEqual(load_view_state(project)["zoom"], 1.25)
