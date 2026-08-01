from __future__ import annotations

from typing import Any

from app.adapters.base import CaseMetadataWriter, DataHubReader
from app.adapters.fixture import FixtureDataHubAdapter
from app.config import Settings


def get_adapter(settings: Settings) -> Any:
    """Return the configured DataHub adapter (fixture | gms).

    Prefer DATAHUB_MODE=gms for live demos. Alias values ``mcp`` / ``datahub``
    still select DataHubGmsAdapter for backward compatibility, but there is
    **no MCP Server or Agent Context Kit client** in this codebase — reads are
    GMS GraphQL and writeback is Rest.li institutionalMemory.
    """
    mode = (settings.datahub_mode or "fixture").strip().lower()
    if mode in ("gms", "mcp", "datahub"):
        from app.adapters.gms import DataHubGmsAdapter

        return DataHubGmsAdapter(settings)
    return FixtureDataHubAdapter(settings)


def get_reader(settings: Settings) -> DataHubReader:
    return get_adapter(settings)


def get_writer(settings: Settings) -> CaseMetadataWriter:
    return get_adapter(settings)
