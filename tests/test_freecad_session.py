"""Tests for how an agent finds and starts the FreeCAD MCP connection."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock
from xmlrpc.server import SimpleXMLRPCServer

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "scripts"))

import freecad_session  # noqa: E402


class _FakeAddOn:
    def __init__(self, documents: list[dict]):
        self.documents = documents
        self.calls: list[str] = []

    def ping(self):
        return True

    def execute_code(self, code):
        self.calls.append("execute_code")
        line = freecad_session._DOCS_MARKER + json.dumps(self.documents)
        return {"success": True, "message": f"Output: {line}\n"}


def _serve(test: unittest.TestCase, documents: list[dict]) -> tuple[_FakeAddOn, str]:
    addon = _FakeAddOn(documents)
    server = SimpleXMLRPCServer(("127.0.0.1", 0), logRequests=False, allow_none=True)
    server.register_instance(addon)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return addon, f"http://127.0.0.1:{server.server_address[1]}"


class _DataDir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        (self.data / "Mod" / freecad_session.ADDON_DIR).mkdir(parents=True)
        self.settings = self.data / freecad_session.SETTINGS_FILE


class TestAutoStart(_DataDir):
    def test_it_creates_the_settings_file(self):
        self.assertTrue(freecad_session.enable_auto_start(self.data))
        self.assertEqual(json.loads(self.settings.read_text()), {"auto_start_rpc": True})

    def test_it_keeps_every_other_key(self):
        # Remote access and the token are the person's choice, and a safety one.
        mine = {"remote_enabled": False, "allowed_ips": "127.0.0.1", "auth_token": "x",
                "auto_start_rpc": False}
        self.settings.write_text(json.dumps(mine))
        self.assertTrue(freecad_session.enable_auto_start(self.data))
        self.assertEqual(json.loads(self.settings.read_text()), {**mine, "auto_start_rpc": True})

    def test_a_second_run_changes_nothing(self):
        freecad_session.enable_auto_start(self.data)
        self.assertFalse(freecad_session.enable_auto_start(self.data))

    def test_it_refuses_without_the_add_on(self):
        (self.data / "Mod" / freecad_session.ADDON_DIR).rmdir()
        with self.assertRaises(SystemExit):
            freecad_session.enable_auto_start(self.data)
        self.assertFalse(self.settings.exists())

    def test_broken_json_is_not_overwritten(self):
        self.settings.write_text("{not json")
        with self.assertRaises(SystemExit):
            freecad_session.enable_auto_start(self.data)
        self.assertEqual(self.settings.read_text(), "{not json")


class TestDecide(unittest.TestCase):
    def test_an_open_file_is_edited_through_mcp(self):
        self.assertEqual(freecad_session.decide(True, True, True)[0], "mcp")

    def test_no_freecad_means_headless(self):
        self.assertEqual(freecad_session.decide(False, False, None)[0], "headless")

    def test_a_silent_window_means_ask_the_person(self):
        # Nobody can see which files that window holds, so headless is not safe.
        self.assertEqual(freecad_session.decide(False, True, None)[0], "ask-user")


class TestStatus(_DataDir):
    def test_it_sees_which_file_is_open(self):
        part = self.data / "rail.FCStd"
        addon, url = _serve(self, [{"name": "rail", "file": str(part)}])
        with mock.patch.object(freecad_session, "user_data_dir", return_value=self.data):
            s = freecad_session.status(part, url=url)
            other = freecad_session.status(self.data / "other.FCStd", url=url)
        self.assertTrue(s.rpc)
        self.assertTrue(s.file_open)
        self.assertEqual(s.advice, "mcp")
        self.assertFalse(other.file_open)
        self.assertEqual(addon.calls, ["execute_code", "execute_code"])

    def test_without_the_server_it_does_not_guess_open_files(self):
        with mock.patch.object(freecad_session, "user_data_dir", return_value=self.data), \
                mock.patch.object(freecad_session, "gui_running", return_value=True):
            s = freecad_session.status(self.data / "rail.FCStd", url="http://127.0.0.1:9")
        self.assertIsNone(s.file_open)
        self.assertEqual(s.advice, "ask-user")


class TestStart(_DataDir):
    def patches(self, running: bool):
        return (mock.patch.object(freecad_session, "user_data_dir", return_value=self.data),
                mock.patch.object(freecad_session, "gui_running", return_value=running),
                mock.patch.object(freecad_session, "find_freecad", return_value="/bin/freecad"),
                mock.patch.object(freecad_session.subprocess, "Popen"))

    def test_an_answering_window_needs_nothing(self):
        _, url = _serve(self, [])
        code, _ = freecad_session.start(url=url)
        self.assertEqual(code, 0)
        self.assertFalse(self.settings.exists())

    def test_it_never_starts_a_second_window(self):
        a, b, c, popen = self.patches(running=True)
        with a, b, c, popen as launched:
            code, message = freecad_session.start(url="http://127.0.0.1:9", wait=0)
        self.assertEqual(code, 2)
        self.assertIn("Start RPC Server", message)
        launched.assert_not_called()
        # The next restart of that window answers by itself.
        self.assertTrue(json.loads(self.settings.read_text())["auto_start_rpc"])

    def test_it_starts_freecad_with_the_file_and_waits(self):
        a, b, c, popen = self.patches(running=False)
        answers = iter([False, True])
        with a, b, c, popen as launched, \
                mock.patch.object(freecad_session, "rpc_available", lambda url: next(answers)), \
                mock.patch.object(freecad_session.time, "sleep"):
            code, _ = freecad_session.start(Path("cad/rail.FCStd"), wait=5)
        self.assertEqual(code, 0)
        self.assertEqual(launched.call_args.args[0], ["/bin/freecad", "cad/rail.FCStd"])

    def test_it_says_so_when_the_window_never_answers(self):
        a, b, c, popen = self.patches(running=False)
        with a, b, c, popen:
            code, message = freecad_session.start(url="http://127.0.0.1:9", wait=0)
        self.assertEqual(code, 1)
        self.assertIn("nothing answered", message)


class _FakeSaver:
    """An add-on that answers a save request with a fixed result."""

    def __init__(self, result: dict):
        self.result = result
        self.code: list[str] = []

    def ping(self):
        return True

    def execute_code(self, code):
        self.code.append(code)
        return {"success": True,
                "message": f"Output: {freecad_session._SAVED_MARKER}{json.dumps(self.result)}\n"}


def _serve_saver(test: unittest.TestCase, result: dict) -> tuple[_FakeSaver, str]:
    saver = _FakeSaver(result)
    server = SimpleXMLRPCServer(("127.0.0.1", 0), logRequests=False, allow_none=True)
    server.register_instance(saver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    return saver, f"http://127.0.0.1:{server.server_address[1]}"


class TestSave(unittest.TestCase):
    def test_it_saves_inside_the_window_and_only_under_the_root(self):
        result = {"saved": ["/m/cad/rail.FCStd"], "unchanged": [], "unnamed": ["Unnamed"],
                  "outside": [], "failed": [], "missing": []}
        saver, url = _serve_saver(self, result)
        root = Path(tempfile.gettempdir())
        self.assertEqual(freecad_session.save_documents(root=root, url=url), result)
        code = saver.code[0]
        # The window does the save, on the document the person sees.
        self.assertIn("doc.save()", code)
        self.assertIn(repr(os.path.normcase(str(root.resolve()))), code)
        # A document without a file name needs a name from the person.
        self.assertIn('out["unnamed"]', code)

    def test_the_window_code_leaves_linked_and_library_documents_alone(self):
        # The side issue of refaqt/aqtuator#268. The code that the window
        # runs is run here against fake documents.
        root = Path(tempfile.mkdtemp(prefix="doqs-save-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / ".gitmodules").write_text('[submodule "stoq"]\n\tpath = modules/stoq\n')
        paths = {name: str(root / rel) for name, rel in {
            "base": "cad/parts/base/base.FCStd",
            "carriage_top": "cad/parts/carriage-top/carriage-top.FCStd",
            "rail": "modules/stoq/rail/rail.FCStd",
            "kit": "doqs/tests/kit.FCStd",
            "elsewhere": "../elsewhere.FCStd",
            "clean": "cad/parts/clean/clean.FCStd"}.items()}
        partial = {"carriage_top"}
        modified = set(paths) - {"clean"}
        saved: list[str] = []

        class Doc:
            def __init__(self, name):
                self.FileName, self.Partial, self.name = paths[name], name in partial, name

            def save(self):
                saved.append(self.FileName)

        documents = {name: Doc(name) for name in paths}
        fake_app = types.SimpleNamespace(GuiUp=True, listDocuments=lambda: documents)
        fake_gui = types.SimpleNamespace(
            getDocument=lambda name: types.SimpleNamespace(Modified=name in modified))
        saver, url = _serve_saver(self, {})

        def run(**kwargs) -> dict:
            saver.code.clear()
            freecad_session.save_documents(root=root, url=url, **kwargs)
            out = io.StringIO()
            with mock.patch.dict(sys.modules, {"FreeCAD": fake_app, "FreeCADGui": fake_gui}), \
                    contextlib.redirect_stdout(out):
                exec(saver.code[0], {})
            return json.loads(out.getvalue().split(freecad_session._SAVED_MARKER, 1)[1])

        plan = run(dry_run=True)
        self.assertEqual(plan["would_save"], [paths["base"]])
        self.assertEqual(plan["partial"], [paths["carriage_top"]])
        self.assertEqual(sorted(plan["protected"]), sorted([paths["rail"], paths["kit"]]))
        self.assertEqual(plan["unchanged"], [paths["clean"]])
        self.assertEqual(saved, [])
        done = run(only=plan["would_save"])
        self.assertEqual(done["saved"], [paths["base"]])
        self.assertEqual(saved, [paths["base"]])
        saved.clear()
        self.assertEqual(run(only=[])["saved"], [])
        self.assertEqual(saved, [])

    def test_the_command_fails_when_a_save_failed(self):
        result = {"saved": [], "unchanged": [], "unnamed": [], "outside": [],
                  "failed": ["/m/cad/rail.FCStd: disk full"], "missing": []}
        _, url = _serve_saver(self, result)
        with mock.patch("sys.stdout"):
            self.assertEqual(freecad_session.main(["--url", url, "save"]), 1)

    def test_the_command_succeeds_when_everything_was_saved(self):
        result = {"saved": ["/m/cad/rail.FCStd"], "unchanged": ["/m/cad/block.FCStd"],
                  "unnamed": [], "outside": [], "failed": [], "missing": []}
        _, url = _serve_saver(self, result)
        with mock.patch("sys.stdout"):
            self.assertEqual(freecad_session.main(["--url", url, "save", "rail"]), 0)

    def test_without_the_server_nothing_is_saved_and_it_says_why(self):
        with mock.patch.object(freecad_session, "gui_running", return_value=True), \
                mock.patch("sys.stderr") as err:
            code = freecad_session.main(["--url", "http://127.0.0.1:9", "save"])
        self.assertEqual(code, 1)
        self.assertIn("Start RPC Server", "".join(str(c.args[0]) for c in err.write.call_args_list))


if __name__ == "__main__":
    unittest.main()
