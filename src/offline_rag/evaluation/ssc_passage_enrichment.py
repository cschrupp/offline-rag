"""Verified section-local passage enrichment for isolated SSC experiments.

This module does not change the application's active index or retrieval path.
It binds derived section descriptions to child chunks using document, heading,
page and source-block identities, then renders the metadata as an appended
indexing-only suffix. Original passage text remains unchanged.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

PASSAGE_ENRICHMENT_CONTRACT = "section-description-heading-passage-v1"


@dataclass(frozen=True, slots=True)
class BoundSectionDescription:
    """A section description with verifiable association to one child."""

    section_index: int
    heading_path: tuple[str, ...]
    description: str
    page_start: int
    page_end: int
    matched_source_block_ids: tuple[str, ...]
    summary_source_block_ids: tuple[str, ...]

    @property
    def identity(self) -> str:
        """Return a deterministic digest for the bound metadata value."""
        payload = {
            "contract": PASSAGE_ENRICHMENT_CONTRACT,
            "section_index": self.section_index,
            "heading_path": list(self.heading_path),
            "description_sha256": hashlib.sha256(
                self.description.encode("utf-8")
            ).hexdigest(),
            "page_start": self.page_start,
            "page_end": self.page_end,
            "matched_source_block_ids": list(self.matched_source_block_ids),
            "summary_source_block_ids": list(self.summary_source_block_ids),
        }
        encoded = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


def _integer(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def bind_section_descriptions(
    *,
    chunk: Any,
    profile: Mapping[str, Any],
) -> tuple[BoundSectionDescription, ...]:
    """Return only profile summaries structurally bound to ``chunk``.

    A binding requires the exact document and section path, overlapping page
    spans, overlap between the child's source blocks and the summary's source
    blocks, and the summary's source blocks to be a subset of its section's
    source blocks. Unavailable or inconsistent structure fails closed.
    """
    document_id = str(getattr(chunk, "document_id", "") or "")
    if not document_id or profile.get("document_id") != document_id:
        return ()

    section_field = (profile.get("fields") or {}).get("sections")
    if (
        not isinstance(section_field, Mapping)
        or section_field.get("status") != "derived"
    ):
        return ()
    raw_sections = section_field.get("value")
    if not isinstance(raw_sections, list):
        return ()

    child_path = tuple(
        str(part) for part in (getattr(chunk, "section_path", None) or [])
    )
    if not child_path:
        return ()
    child_page_start = _integer(getattr(chunk, "page_start", None))
    child_page_end = _integer(getattr(chunk, "page_end", None))
    if child_page_start is None or child_page_end is None:
        return ()
    child_blocks = {
        str(block_id)
        for block_id in (getattr(chunk, "source_block_ids", None) or [])
        if isinstance(block_id, str) and block_id
    }
    if not child_blocks:
        return ()

    bound: list[BoundSectionDescription] = []
    seen: set[int] = set()
    for section in raw_sections:
        if not isinstance(section, Mapping):
            continue
        section_index = _integer(section.get("section_index"))
        section_start = _integer(section.get("page_start"))
        section_end = _integer(section.get("page_end"))
        heading_raw = section.get("heading_path")
        summary = section.get("summary")
        summary_sources_raw = section.get("summary_source_block_ids")
        section_sources_raw = section.get("source_block_ids")

        if (
            section_index is None
            or section_index in seen
            or section.get("summary_status") != "derived"
            or section_start is None
            or section_end is None
            or section_end < section_start
            or not isinstance(heading_raw, list)
            or not heading_raw
            or not all(isinstance(item, str) and item.strip() for item in heading_raw)
            or tuple(heading_raw) != child_path
            or not isinstance(summary, str)
            or not summary.strip()
            or not isinstance(summary_sources_raw, list)
            or not isinstance(section_sources_raw, list)
        ):
            continue

        summary_sources = {
            str(block_id)
            for block_id in summary_sources_raw
            if isinstance(block_id, str) and block_id
        }
        section_sources = {
            str(block_id)
            for block_id in section_sources_raw
            if isinstance(block_id, str) and block_id
        }
        if (
            not summary_sources
            or not section_sources
            or not summary_sources.issubset(section_sources)
            or section_end < child_page_start
            or child_page_end < section_start
        ):
            continue

        matched_summary_sources = tuple(sorted(child_blocks & summary_sources))
        matched_section_sources = tuple(sorted(child_blocks & section_sources))
        if not matched_summary_sources or not matched_section_sources:
            continue

        bound.append(
            BoundSectionDescription(
                section_index=section_index,
                heading_path=tuple(heading_raw),
                description=summary.strip(),
                page_start=section_start,
                page_end=section_end,
                matched_source_block_ids=matched_section_sources,
                summary_source_block_ids=matched_summary_sources,
            )
        )
        seen.add(section_index)

    return tuple(sorted(bound, key=lambda item: (item.section_index, item.identity)))


def render_enriched_passage(
    original_text: str,
    descriptions: Sequence[BoundSectionDescription],
) -> str:
    """Append bound section metadata without changing the original prefix."""
    if not original_text:
        raise ValueError("original passage text must be non-empty")
    if not descriptions:
        return original_text

    blocks: list[str] = []
    for item in descriptions:
        heading = " > ".join(item.heading_path)
        blocks.append(
            f"Section headings: {heading}\nSection description: {item.description}"
        )
    suffix = "\n\n[Source-bound section context]\n" + "\n\n".join(blocks)
    return original_text + suffix


def metadata_fits_without_displacing_passage(
    *,
    original_text: str,
    enriched_text: str,
    original_token_count: int,
    enriched_token_count: int,
    max_sequence_tokens: int,
) -> bool:
    """Require an unchanged source-text prefix and complete tokenized-input fit.

    Subword tokenizers can retokenize characters at the join boundary when a
    suffix is appended (for example, terminal punctuation plus newline). That
    does not remove source content. The immutable text prefix is therefore the
    source-preservation invariant, while the model-specific framed token count
    proves the complete augmented input fits without truncation.
    """
    if (
        not original_text
        or not enriched_text.startswith(original_text)
        or len(enriched_text) <= len(original_text)
        or max_sequence_tokens < 1
        or original_token_count < 1
        or enriched_token_count < 1
    ):
        return False
    return (
        original_token_count <= max_sequence_tokens
        and enriched_token_count <= max_sequence_tokens
    )
