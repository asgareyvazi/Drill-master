"""Registry of import channels that are NOT plain file imports.

``core.import_capabilities`` answers "can I import this file suffix?". Some data
reaches DrillMaster through another channel (for example a read-only WITSML
store query), and one suffix can have a working channel and a placeholder at
the same time. This module states the truth for each channel so the UI and the
documentation do not have to guess.

Pure data: no parsing, no network, no Qt, no SQLite, no engineering formulas.
The registry is checked against the repository by
``tests/test_import_channels.py``.

Statuses
--------
``pilot``           works end to end for the stated data only, labelled as a
                    pilot (read-only, not field-accepted, not certified)
``not_implemented`` recognised, the code is a placeholder that imports nothing
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

PILOT = "pilot"
NOT_IMPLEMENTED = "not_implemented"


@dataclass(frozen=True)
class ImportChannel:
    key: str
    label: str
    status: str
    module: str          # repository path of the implementing module
    ui: str              # repository path of the dialog, or "" when there is none
    data: Tuple[str, ...]  # what the channel can bring in; empty when nothing
    suffixes: Tuple[str, ...]  # file suffixes this channel claims; empty for a network channel
    note: str

    @property
    def imports_data(self) -> bool:
        return self.status == PILOT


_CHANNELS: Tuple[ImportChannel, ...] = (
    ImportChannel(
        "witsml_store_trajectory",
        "WITSML 1.4.1.1 store (trajectory)",
        PILOT,
        "core/witsml_pilot.py",
        "dialogs/witsml_import_dialog.py",
        ("trajectory stations (MD, inclination, azimuth)",),
        (),
        "Read-only query of one trajectory through a WITSML store; saved as an immutable survey revision after "
        "review. Not real-time, not a certified WITSML client, not field-accepted.",
    ),
    ImportChannel(
        "witsml_file",
        "WITSML file (.witsml / .xml)",
        NOT_IMPLEMENTED,
        "core/witsml_import.py",
        "",
        (),
        (".witsml", ".xml"),
        "Offline WITSML documents are only structurally validated; no data is imported.",
    ),
    ImportChannel(
        "las_file",
        "LAS well log (.las)",
        NOT_IMPLEMENTED,
        "core/witsml_import.py",
        "",
        (),
        (".las",),
        "Recognised format; the parser is a placeholder and imports nothing.",
    ),
)


def channel_registry() -> Tuple[ImportChannel, ...]:
    """All non-file import channels, in display order."""
    return _CHANNELS


def channel_for_suffix(suffix: str) -> Tuple[ImportChannel, ...]:
    """Channels that claim a file suffix (case-insensitive, with leading dot)."""
    wanted = str(suffix or "").lower()
    return tuple(c for c in _CHANNELS if wanted in c.suffixes)


def working_channels() -> Tuple[ImportChannel, ...]:
    """Channels that really import data today (all of them labelled pilot)."""
    return tuple(c for c in _CHANNELS if c.imports_data)
