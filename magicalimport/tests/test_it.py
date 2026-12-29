import unittest
import os.path

here = os.path.dirname(os.path.abspath(__file__))


class Tests(unittest.TestCase):
    def _callFUT(self, *args, **kwargs):
        from magicalimport import import_from_physical_path

        return import_from_physical_path(*args, **kwargs)

    def test_impot_from_physical_path(self):
        path = os.path.join(here, "../../examples/a/b/c/foo.py")
        foo = self._callFUT(path, as_="foo2")
        self.assertEqual(foo.name, "foo")

        from foo2 import name

        self.assertEqual(name, "foo")

    def test_impot_from_physical_path__with_here_option(self):
        foo = self._callFUT("../../examples/a/b/c/foo.py", as_="foo3", here=here)
        self.assertEqual(foo.name, "foo")

        from foo2 import name

        self.assertEqual(name, "foo")

    def test_retry_after_failed_import(self):
        import sys
        import tempfile
        from pathlib import Path

        module_id = "foo_retry"
        self.addCleanup(sys.modules.pop, module_id, None)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "foo.py"
            path.write_text("raise RuntimeError('not ready')\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "not ready"):
                self._callFUT(str(path), as_=module_id)
            self.assertNotIn(module_id, sys.modules)

            path.write_text("name = 'foo'\n", encoding="utf-8")
            foo = self._callFUT(str(path), as_=module_id)
            self.assertEqual(foo.name, "foo")
            self.assertIs(sys.modules[module_id], foo)

    def test_expose_all_members(self):
        from magicalimport import expose_all_members

        path = os.path.join(here, "../../examples/a/b/c/foo.py")
        foo = self._callFUT(path, as_="foo3")

        expose_all_members(foo)

        self.assertEqual(name, "foo")  # NOQA
        with self.assertRaises(NameError):
            self.assertEqual(_age, "*secret*")  # NOQA

    def test_expose_members(self):
        from magicalimport import expose_members

        path = os.path.join(here, "../../examples/a/b/c/foo.py")
        foo = self._callFUT(path, as_="foo4")

        expose_members(foo, ["_age"])

        self.assertEqual(_age, "*secret*")  # NOQA


    def test_debug_logging_on_create_module(self):
        import logging

        path = os.path.join(here, "../../examples/a/b/c/foo.py")
        with self.assertLogs("magicalimport", level=logging.DEBUG) as cm:
            foo = self._callFUT(path, as_="foo_debug_logging")

        self.assertEqual(foo.name, "foo")
        messages = [record.getMessage() for record in cm.records]
        self.assertTrue(
            any("foo_debug_logging" in m and "foo.py" in m for m in messages),
            "expected debug logs mentioning the module id and path "
            "when a module is created",
        )
