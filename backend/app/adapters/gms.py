from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

from app.adapters.base import (
    ContextGraph,
    DeletionCaseSummary,
    GraphAsset,
    LineageEdge,
    WritebackRef,
)
from app.config import Settings

TYPE_TAG_PREFIX = "forget-me-flow:type:"
TABLE_TAG_PREFIX = "forget-me-flow:table:"
CASE_LINK_LABEL_PREFIX = "forget-me-flow:case:"

ENTITY_FIELDS = """
  urn
  type
  ... on Dataset {
    name
    properties { name description }
    ownership {
      owners {
        owner {
          ... on CorpUser { username }
          ... on CorpGroup { name }
        }
      }
    }
    tags { tags { tag { name properties { name } } } }
    schemaMetadata { fields { fieldPath } }
    institutionalMemory {
      elements { url description created { time actor } }
    }
  }
  ... on Dashboard {
    properties { name description }
    ownership {
      owners {
        owner {
          ... on CorpUser { username }
          ... on CorpGroup { name }
        }
      }
    }
    tags { tags { tag { name properties { name } } } }
    institutionalMemory {
      elements { url description created { time actor } }
    }
  }
"""

LINEAGE_QUERY = f"""
query SearchAcrossLineage($urn: String!) {{
  searchAcrossLineage(
    input: {{
      urn: $urn
      query: "*"
      count: 100
      start: 0
      direction: DOWNSTREAM
      orFilters: [
        {{ and: [{{ field: "degree", condition: EQUAL, values: ["1", "2", "3+"] }}] }}
      ]
      searchFlags: {{ skipAggregates: true, skipHighlighting: true }}
    }}
  ) {{
    searchResults {{
      degree
      entity {{
        {ENTITY_FIELDS}
      }}
      paths {{
        path {{
          urn
        }}
      }}
    }}
  }}
}}
"""

ENTITY_QUERY = f"""
query Entity($urn: String!) {{
  entity(urn: $urn) {{
    {ENTITY_FIELDS}
  }}
}}
"""


class DataHubGmsError(RuntimeError):
    pass


class DataHubGmsAdapter:
    """Live DataHub GMS adapter: GraphQL lineage reads + institutionalMemory writeback."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        if not settings.datahub_gms_url:
            raise DataHubGmsError("DATAHUB_GMS_URL is required when DATAHUB_MODE=gms")
        self.settings = settings
        self.base_url = settings.datahub_gms_url.rstrip("/") + "/"
        self._owns_client = client is None
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if settings.datahub_token:
            headers["Authorization"] = f"Bearer {settings.datahub_token}"
        self.client = client or httpx.Client(
            base_url=self.base_url,
            headers=headers,
            timeout=60.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def _graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self.client.post(
            "api/graphql",
            json={"query": query, "variables": variables or {}},
        )
        resp.raise_for_status()
        body = resp.json()
        if body.get("errors"):
            raise DataHubGmsError(f"GraphQL errors: {body['errors']}")
        data = body.get("data")
        if data is None:
            raise DataHubGmsError(f"Empty GraphQL data: {body}")
        return data

    def ingest_proposal(self, proposal: dict[str, Any]) -> None:
        resp = self.client.post("aspects?action=ingestProposal", json={"proposal": proposal})
        if resp.status_code >= 400:
            raise DataHubGmsError(f"ingestProposal failed ({resp.status_code}): {resp.text}")
        resp.raise_for_status()

    def load_context(self, identifier_hint: str = "customer_id") -> ContextGraph:
        anchor = self.settings.anchor_asset_urn
        anchor_entity = self._graphql(ENTITY_QUERY, {"urn": anchor}).get("entity")
        if not anchor_entity:
            raise DataHubGmsError(
                f"Anchor asset not found in DataHub: {anchor}. "
                "Run `make emit-datahub` after DataHub quickstart."
            )

        lineage = self._graphql(LINEAGE_QUERY, {"urn": anchor})
        results = (lineage.get("searchAcrossLineage") or {}).get("searchResults") or []

        assets_by_urn: dict[str, GraphAsset] = {
            anchor: self._entity_to_asset(anchor_entity, fallback_type="direct_identifier_store")
        }
        edges: list[LineageEdge] = []
        seen_edges: set[tuple[str, str]] = set()

        for row in results:
            entity = row.get("entity") or {}
            urn = entity.get("urn")
            if not urn or urn == anchor:
                continue
            assets_by_urn[urn] = self._entity_to_asset(entity)
            path = ((row.get("paths") or [{}])[0].get("path")) or []
            path_urns = [p.get("urn") for p in path if isinstance(p, dict) and p.get("urn")]
            if not path_urns:
                edge = (anchor, urn)
                if edge not in seen_edges:
                    edges.append(LineageEdge(anchor, urn))
                    seen_edges.add(edge)
                continue
            chain = path_urns if path_urns[0] == anchor else [anchor, *path_urns]
            if chain[-1] != urn:
                chain = [*chain, urn]
            for up, down in zip(chain, chain[1:]):
                edge = (up, down)
                if edge in seen_edges:
                    continue
                seen_edges.add(edge)
                edges.append(LineageEdge(up, down))
                if up not in assets_by_urn:
                    mid = self._graphql(ENTITY_QUERY, {"urn": up}).get("entity")
                    if mid:
                        assets_by_urn[up] = self._entity_to_asset(mid)

        assets = list(assets_by_urn.values())
        digest = hashlib.sha256(
            json.dumps(
                {
                    "assets": sorted(a.urn for a in assets),
                    "edges": sorted((e.upstream_urn, e.downstream_urn) for e in edges),
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()[:16]
        return ContextGraph(
            snapshot_id=f"gms-{digest}",
            assets=assets,
            edges=edges,
            identifier_field=identifier_hint,
            anchor_urn=anchor,
        )

    def write(self, summary: DeletionCaseSummary) -> WritebackRef:
        if not summary.public_artifact_url.startswith(("https://", "http://")):
            raise ValueError("public_artifact_url must be an http(s) URL")
        if "file://" in summary.public_artifact_url or summary.public_artifact_url.startswith("/"):
            raise ValueError("local filesystem paths are not allowed as public artifact URLs")

        label = f"{CASE_LINK_LABEL_PREFIX}{summary.case_id}|{summary.artifact_checksum}|{summary.status}"
        recorded = datetime.now(timezone.utc).isoformat()
        actor = "urn:li:corpuser:datahub"
        now_ms = int(time.time() * 1000)

        existing = self._memory_elements(summary.anchor_asset_urn)
        kept = [
            el
            for el in existing
            if CASE_LINK_LABEL_PREFIX + summary.case_id not in (el.get("description") or "")
        ]
        kept.append(
            {
                "url": summary.public_artifact_url,
                "description": label,
                "createStamp": {"time": now_ms, "actor": actor},
            }
        )
        entity_type = "dashboard" if ":dashboard:" in summary.anchor_asset_urn else "dataset"
        self.ingest_proposal(
            {
                "entityType": entity_type,
                "entityUrn": summary.anchor_asset_urn,
                "changeType": "UPSERT",
                "aspectName": "institutionalMemory",
                "aspect": {
                    "contentType": "application/json",
                    "value": json.dumps({"elements": kept}),
                },
            }
        )
        return WritebackRef(
            urn_or_id=f"{summary.anchor_asset_urn}::{summary.case_id}",
            anchor_asset_urn=summary.anchor_asset_urn,
            mechanism="gms_institutional_memory",
            checksum=summary.artifact_checksum,
            public_artifact_url=summary.public_artifact_url,
            recorded_at=recorded,
        )

    def read(self, ref: WritebackRef) -> DeletionCaseSummary | None:
        case_id = ref.urn_or_id.split("::")[-1] if "::" in ref.urn_or_id else None
        for el in self._memory_elements(ref.anchor_asset_urn):
            label = el.get("description") or ""
            url = (el.get("url") or "").rstrip("/")
            matches_case = bool(case_id and (CASE_LINK_LABEL_PREFIX + case_id) in label)
            matches_url = bool(
                ref.public_artifact_url and url == ref.public_artifact_url.rstrip("/")
            )
            if not (matches_case or matches_url):
                continue
            checksum = ref.checksum
            status = "completed"
            m = re.search(r"\|([a-f0-9]{64})\|(\w+)", label)
            if m:
                checksum = m.group(1)
                status = m.group(2)
            return DeletionCaseSummary(
                case_id=case_id or "unknown",
                request_type="delete",
                status=status,
                anchor_asset_urn=ref.anchor_asset_urn,
                public_artifact_url=el.get("url") or ref.public_artifact_url,
                artifact_checksum=checksum,
                graph_snapshot_id="",
                fixture_env=self.settings.fixture_env,
            )
        return None

    def _memory_elements(self, urn: str) -> list[dict[str, Any]]:
        def _normalize(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                {
                    "url": e.get("url"),
                    "description": e.get("description"),
                    "createStamp": {
                        "time": ((e.get("created") or {}).get("time"))
                        or (e.get("createStamp") or {}).get("time")
                        or int(time.time() * 1000),
                        "actor": ((e.get("created") or {}).get("actor"))
                        or (e.get("createStamp") or {}).get("actor")
                        or "urn:li:corpuser:datahub",
                    },
                }
                for e in elements
                if e.get("url")
            ]

        try:
            entity = self._graphql(ENTITY_QUERY, {"urn": urn}).get("entity")
        except Exception:
            entity = None
        if entity is not None:
            # Trust GraphQL even when the list is empty (avoid Rest.li round-trip)
            return _normalize(((entity.get("institutionalMemory") or {}).get("elements")) or [])

        encoded = quote(urn, safe="")
        resp = self.client.get(f"entitiesV2/{encoded}", params={"aspects": "institutionalMemory"})
        if resp.status_code >= 400:
            return []
        raw = resp.json()
        aspect = (raw.get("aspects") or {}).get("institutionalMemory") or {}
        value = aspect.get("value") if isinstance(aspect, dict) else {}
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                value = {}
        return _normalize(list((value or {}).get("elements") or []))

    def _entity_to_asset(
        self, entity: dict[str, Any], fallback_type: str | None = None
    ) -> GraphAsset:
        urn = entity["urn"]
        tags = self._extract_tags(entity)
        asset_type = self._type_from_tags(tags) or fallback_type or self._infer_type(urn, entity)
        table_name = self._table_from_tags(tags)
        name = (entity.get("properties") or {}).get("name") or entity.get("name") or urn
        description = (entity.get("properties") or {}).get("description") or ""
        owner = self._extract_owner(entity)
        fields = [
            f.get("fieldPath")
            for f in ((entity.get("schemaMetadata") or {}).get("fields") or [])
            if f.get("fieldPath")
        ]
        return GraphAsset(
            urn=urn,
            name=name,
            asset_type=asset_type,
            owner=owner,
            tags=tags,
            fields=fields,
            description=description,
            table_name=table_name,
        )

    @staticmethod
    def _extract_tags(entity: dict[str, Any]) -> list[str]:
        out: list[str] = []
        for assoc in ((entity.get("tags") or {}).get("tags") or []):
            tag = assoc.get("tag") or {}
            name = (tag.get("properties") or {}).get("name") or tag.get("name")
            if name:
                out.append(name)
        return out

    @staticmethod
    def _extract_owner(entity: dict[str, Any]) -> str | None:
        for row in ((entity.get("ownership") or {}).get("owners") or []):
            owner = row.get("owner") or {}
            if owner.get("username"):
                return owner["username"]
            if owner.get("name"):
                return owner["name"]
        return None

    @staticmethod
    def _type_from_tags(tags: list[str]) -> str | None:
        for t in tags:
            if t.startswith(TYPE_TAG_PREFIX):
                return t[len(TYPE_TAG_PREFIX) :]
        return None

    @staticmethod
    def _table_from_tags(tags: list[str]) -> str | None:
        for t in tags:
            if t.startswith(TABLE_TAG_PREFIX):
                return t[len(TABLE_TAG_PREFIX) :]
        return None

    @staticmethod
    def _infer_type(urn: str, entity: dict[str, Any]) -> str:
        et = (entity.get("type") or "").upper()
        name = ((entity.get("properties") or {}).get("name") or entity.get("name") or "").lower()
        if "dashboard" in urn.lower() or et == "DASHBOARD":
            return "bi_extract"
        if "stats" in name or "aggregate" in name:
            return "aggregate"
        if "feature" in name or "ml_" in name:
            return "ml_feature"
        if "order" in name:
            return "derived_table"
        if "customer" in name and "stats" not in name:
            return "direct_identifier_store"
        return "derived_table"
