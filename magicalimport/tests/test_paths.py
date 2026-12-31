import importlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from magicalimport import import_from_physical_path, import_module, import_symbol


class PhysicalPathTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(directory.name)

        modules = patch.dict(sys.modules)
        modules.start()
        self.addCleanup(modules.stop)
        self.root = Path.cwd() / "plug-ins 日本語"
        self.package = self.root / "sample_plugin"
        self.package.mkdir(parents=True)
        self.init = self.package / "__init__.py"
        self.init.write_text("shared = object()\n", encoding="utf-8")
        self.model = self.package / "model.py"
        self.model.write_text("from . import shared\n", encoding="utf-8")

    def test_absolute_paths_reuse_the_imported_package_and_module(self):
        with patch.object(sys, "path", [str(self.root), *sys.path]):
            package = importlib.import_module("sample_plugin")
            model = importlib.import_module("sample_plugin.model")
            self.assertIs(import_module(str(self.init)), package)
            self.assertIs(import_from_physical_path(str(self.model)), model)
            self.assertIs(import_symbol(f"{self.model}:shared"), package.shared)

    def test_symbol_in_absolute_path_with_custom_separator(self):
        with patch.object(sys, "path", [str(self.root), *sys.path]):
            shared = import_symbol(f"{self.model}-shared", sep="-")
            self.assertIs(shared, import_module("sample_plugin").shared)

    def test_relative_search_directory(self):
        with patch.object(sys, "path", [self.root.name, *sys.path]):
            model = import_module("model.py", here=str(self.package))
            self.assertIs(model, importlib.import_module("sample_plugin.model"))

    def test_empty_search_entry_means_the_current_directory(self):
        os.chdir(self.root)
        with patch.object(sys, "path", ["", *sys.path]):
            package = import_module("sample_plugin/__init__.py")
            self.assertIs(package, importlib.import_module("sample_plugin"))

    def test_overlapping_search_directories_reuse_an_existing_module(self):
        # The working directory also exposes this file under a longer name.
        with patch.object(sys, "path", ["", str(self.root), *sys.path]):
            model = importlib.import_module("sample_plugin.model")
            self.assertIs(import_module(str(self.model)), model)
            self.assertNotIn(f"{self.root.name}.sample_plugin.model", sys.modules)

    def test_search_directory_must_match_a_whole_path_component(self):
        prefix = self.root.parent / "plug"
        prefix.mkdir()
        with patch.object(sys, "path", [str(prefix), str(self.root), *sys.path]):
            with patch(
                "magicalimport.import_module_original", wraps=importlib.import_module
            ) as resolve:
                model = import_module(str(self.model))
            resolve.assert_called_once_with("sample_plugin.model")
            self.assertIs(model, importlib.import_module("sample_plugin.model"))

    def test_same_name_in_an_earlier_directory(self):
        earlier = self.root.parent / "first"
        earlier.mkdir()
        (earlier / "shared_plugin.py").write_text(
            "raise AssertionError('wrong plugin')\n", encoding="utf-8"
        )
        requested = self.root / "shared_plugin.py"
        requested.write_text("name = 'requested'\n", encoding="utf-8")
        with patch.object(sys, "path", [str(earlier), str(self.root), *sys.path]):
            plugin = import_from_physical_path(str(requested))
            self.assertEqual(plugin.name, "requested")
            self.assertNotIn("shared_plugin", sys.modules)

    def test_same_package_name_does_not_import_the_wrong_parent(self):
        earlier = self.root.parent / "first"
        other = earlier / self.package.name
        other.mkdir(parents=True)
        (other / "__init__.py").write_text(
            "raise AssertionError('wrong package')\n", encoding="utf-8"
        )
        with patch.object(sys, "path", [str(earlier), str(self.root), *sys.path]):
            model = import_module(str(self.model))
            self.assertEqual(model.__file__, str(self.model))
            self.assertNotIn("sample_plugin", sys.modules)

    def test_initializer_outside_search_path_runs_once(self):
        self.init.write_text(
            "with open('runs.txt', 'a') as output: output.write('init')\n",
            encoding="utf-8",
        )
        with patch.object(sys, "path", []):
            package = import_module(str(self.init))
            self.assertIs(import_module(str(self.init)), package)
        self.assertEqual(Path("runs.txt").read_text(encoding="utf-8"), "init")

    def test_missing_dependency_does_not_retry_the_module_under_a_new_name(self):
        self.model.write_text(
            "with open('runs.txt', 'a') as output: output.write('model')\n"
            "import missing_plugin_dependency\n",
            encoding="utf-8",
        )
        with patch.object(sys, "path", [str(self.root), *sys.path]):
            with self.assertRaises(ModuleNotFoundError) as caught:
                import_module(str(self.model))
        self.assertEqual(caught.exception.name, "missing_plugin_dependency")
        self.assertEqual(Path("runs.txt").read_text(encoding="utf-8"), "model")

    def test_relative_import_outside_sys_path_with_dots_in_directory(self):
        folder = self.root / "release.1"
        folder.mkdir()
        (folder / "__init__.py").write_text("value = 42\n", encoding="utf-8")
        module = folder / "config.py"
        module.write_text("from . import value\n", encoding="utf-8")
        with patch.object(sys, "path", []):
            self.assertEqual(import_module(str(module)).value, 42)

    def test_alias_still_overrides_the_search_path(self):
        with patch.object(sys, "path", [str(self.root), *sys.path]):
            package = importlib.import_module("sample_plugin")
            alias = import_from_physical_path(str(self.init), as_="alias_plugin")
            self.assertIsNot(alias, package)
            self.assertIs(import_module("alias_plugin"), alias)

    def test_named_modules_and_symbol_namespaces(self):
        self.assertIs(import_module("os.path"), os.path)
        self.assertIs(import_symbol("os.path:join"), os.path.join)
        self.assertIs(import_symbol("join", ns="os.path"), os.path.join)
