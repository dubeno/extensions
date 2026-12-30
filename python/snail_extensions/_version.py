"""Package version, derived from installed package metadata.

The single source of truth is ``pyproject.toml``'s ``[project].version``
(kept in lock-step with ``package.json`` by ``tests/test_version_alignment.py``).
At runtime we read the installed distribution metadata via
``importlib.metadata`` so there is no second hand-maintained version string.
``_FALLBACK_VERSION`` is only used when the package is imported without being
installed (for example straight off a source checkout with no build).
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

#: Fallback used only when the package is not installed (no dist metadata).
#: Kept in lock-step with pyproject.toml/package.json by the version test.
_FALLBACK_VERSION = "0.1.0"

try:
    __version__: str = version("snail-extensions")
except PackageNotFoundError:  # not installed (e.g. raw source checkout)
    __version__ = _FALLBACK_VERSION
