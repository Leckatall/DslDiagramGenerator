"""DSL grammar, resolution and TOML project loading (spec A, B, G, K).

``parse`` turns source text into an opaque ``Document``; ``resolve`` checks it
against a project and registry and returns a ``ResolvedDiagram``;
``load_config`` reads and validates a closed TOML project.

Each stage has its own private module: ``_parser``, ``_resolution`` and
``_project_toml``. The identifier rule is in ``_lexical`` and the static
placement rule shared with layout is in ``_placement``. The parsed records
keep their names here so that pickled ``Document`` objects still load.
"""

from __future__ import annotations

# Names marked noqa: F401 stay importable here, outside __all__: the parsed
# record classes so pickled Documents still load, DEFAULT_MESSAGE_KIND for
# existing callers.
from ._lexical import RESERVED
from ._parser import (
    Document,
    _Block,  # noqa: F401
    _Decl,  # noqa: F401
    _KeyBlock,  # noqa: F401
    _KeyEntry,  # noqa: F401
    _MessageStmt,  # noqa: F401
    _PlacementStmt,  # noqa: F401
    _Token,  # noqa: F401
    parse,
)
from ._project_toml import load_config
from ._resolution import (
    DEFAULT_MESSAGE_KIND,  # noqa: F401
    resolve,
)

__all__ = ["RESERVED", "Document", "load_config", "parse", "resolve"]
