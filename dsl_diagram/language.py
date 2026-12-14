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

from ._lexical import RESERVED
from ._parser import Document, parse
from ._parser import _Block as _Block
from ._parser import _Decl as _Decl
from ._parser import _MessageStmt as _MessageStmt
from ._parser import _PlacementStmt as _PlacementStmt
from ._parser import _Token as _Token
from ._project_toml import load_config
from ._resolution import DEFAULT_MESSAGE_KIND as DEFAULT_MESSAGE_KIND
from ._resolution import resolve

__all__ = ["RESERVED", "Document", "load_config", "parse", "resolve"]
