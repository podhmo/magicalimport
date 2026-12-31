import logging
import os.path
import sys
from importlib import import_module as import_module_original
from importlib.util import find_spec, spec_from_file_location
from importlib.util import module_from_spec

logger = logging.getLogger(__name__)


# Moved from compat.py
def _create_module(module_id, path):
    logger.debug("	-> %s, %s (module_id, path)", module_id, path)
    spec = spec_from_file_location(module_id, path)
    module = module_from_spec(spec)
    sys.modules[module_id] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        # Do not return a partially initialized module on the next import.
        if sys.modules.get(module_id) is module:
            del sys.modules[module_id]
        raise
    logger.debug("	<- %s (module)", module)
    return module


def expose_all_members(module, globals_=None, _depth=2):
    members = {k: v for k, v in module.__dict__.items() if not k.startswith("_")}
    return expose_members(module, members, globals_=globals_, _depth=_depth)


def expose_members(module, members, globals_=None, _depth=1):
    if globals_ is None:
        frame = sys._getframe(_depth)  # xxx: black magic
        globals_ = frame.f_globals
    globals_.update({k: module.__dict__[k] for k in members})
    return globals_


def _module_id_from_path(path):
    logger.debug("	-> %s (path)", path)

    dirname = os.path.dirname(path)
    basename = os.path.basename(path)

    module_id = "{}.{}".format(dirname.replace("/", "_"), basename.rsplit(".py", 1)[0])
    logger.debug("	<- %s (module_id)", module_id)
    return module_id


def _module_name_from_path(path, directory):
    """Map a file below a sys.path entry to its dotted import name."""
    if not isinstance(directory, str):
        return None
    try:
        relative = os.path.relpath(path, directory or os.curdir)
    except ValueError:  # Different drives on Windows.
        return None

    parts = relative.split(os.sep)
    if parts[0] == os.pardir:
        return None
    if parts[-1] == "__init__.py":
        parts.pop()
    else:
        parts[-1] = parts[-1].removesuffix(".py")
    # A literal dot in a filename is not a package boundary.
    if not parts or any("." in part for part in parts):
        return None
    return ".".join(parts)


def _matches_file(origin, path):
    return origin and os.path.normcase(os.path.abspath(origin)) == os.path.normcase(path)


def _resolves_to_file(name, path):
    # find_spec("a.b") imports "a". Check each parent directory first so
    # another package of the same name isn't initialized along the way.
    parts = name.split(".")
    for index in range(1, len(parts)):
        parent = ".".join(parts[:index])
        if parent in sys.modules:
            locations = getattr(sys.modules[parent], "__path__", ())
        else:
            spec = find_spec(parent)
            locations = spec.submodule_search_locations if spec else None
        remainder = ".".join(parts[index:])
        if not locations or not any(
            _module_name_from_path(path, entry) == remainder for entry in locations
        ):
            return False
    spec = find_spec(name)
    return spec is not None and _matches_file(spec.origin, path)


def import_from_physical_path(path, as_=None, here=None, _depth=1, cwd=True):
    if here is None:
        if cwd:
            here = os.getcwd()
        elif _depth > 0:
            frame = sys._getframe(_depth)  # xxx: black magic
            here = frame.f_globals["__file__"]
        else:
            raise ValueError(
                "invalid option found _depth={}, cwd={}".format(_depth, cwd)
            )
    if here is not None:
        here = here if os.path.isdir(here) else os.path.dirname(here)
        here = os.path.abspath(here)
        path = os.path.join(here, path)

    path = os.path.normpath(os.path.abspath(path))

    module_id = as_ or _module_id_from_path(path)
    if module_id in sys.modules:
        return sys.modules[module_id]

    if as_ is None:
        # Overlapping roots (e.g. cwd and src/) can expose the same file under
        # several names. Check for an existing import before executing it again.
        candidates = []
        for sys_path in sys.path:
            guessed_module = _module_name_from_path(path, sys_path)
            if not guessed_module:
                continue
            if guessed_module in sys.modules:
                module = sys.modules[guessed_module]
                if _matches_file(getattr(module, "__file__", None), path):
                    return module
                continue
            if guessed_module not in candidates:
                candidates.append(guessed_module)

        for guessed_module in candidates:
            if _resolves_to_file(guessed_module, path):
                return import_module_original(guessed_module)

    if "." in module_id and as_ is None and os.path.basename(path) != "__init__.py":
        parent_module_id = module_id.rsplit(".", 1)[0]
        if parent_module_id not in sys.modules:
            init_py = os.path.join(os.path.dirname(path), "__init__.py")
            if os.path.exists(init_py):
                _create_module(parent_module_id, init_py)
            else:
                # TODO: don't have to create __init__.py
                try:
                    with open(init_py, "w"):
                        pass
                    _create_module(parent_module_id, init_py)
                    # # xxx: using fake module as parent module
                    # import magicalimport._fake as fake_module

                    # parent_module = _create_module(parent_module_id, fake_module.__file__)
                    # parent_module.__file__ = init_py
                except PermissionError as e:
                    module_id = module_id.replace(".", "_")
                    logger.warning(
                        "open %s, cannot accessable (%r). new module_id is %r",
                        init_py,
                        e,
                        module_id,
                    )
    try:
        return _create_module(module_id, path)
    except (FileNotFoundError, OSError) as e:
        raise ModuleNotFoundError(e)


def import_module(module_path, here=None, sep=":", _depth=2, cwd=True):
    _, ext = os.path.splitext(module_path)
    if ext == ".py":
        m = import_from_physical_path(module_path, here=here, _depth=_depth, cwd=cwd)
        logger.debug("import module %s", m)
        return m
    else:
        try:
            return import_module_original(module_path)
        except ImportError as e:
            if ImportError.__module__ == ModuleNotFoundError.__module__:
                raise
            raise ModuleNotFoundError(e)


def import_symbol(sym, here=None, sep=":", ns=None, silent=False, _depth=3, cwd=True):
    if ns is not None and sep not in sym:
        sym = "{}{}{}".format(ns, sep, sym)
    module_path, fn_name = sym.rsplit(sep, 1)
    try:
        module = import_module(module_path, here=here, sep=sep, _depth=_depth, cwd=cwd)
    except (
        ImportError,
        ModuleNotFoundError,
    ) as e:  # ModuleNotFoundError is subclass of ImportError
        if not silent:
            sys.stderr.write("could not import {!r}\n{}\n".format(sym, e))
        raise
    try:
        return getattr(module, fn_name)
    except AttributeError as e:
        if not silent:
            sys.stderr.write("could not import {!r}\n{}\n".format(sym, e))
        raise ImportError(e)
