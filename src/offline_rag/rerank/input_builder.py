"""plain-pair-v1 query–passage construction for Slice 6."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from offline_rag.core.ids import PLAIN_PAIR_INPUT_CONTRACT
from offline_rag.domain.indexing import HybridCandidate
from offline_rag.rerank.protocol import RerankerPair


class PairInputError(ValueError):
    """Raised when plain-pair-v1 construction fails validation."""


class PlainPairInputBuilder:
    """Build ``plain-pair-v1`` pairs from hybrid candidates."""

    contract = PLAIN_PAIR_INPUT_CONTRACT

    def build(self, *, query: str, candidates: Sequence[HybridCandidate]) -> list[RerankerPair]:
        query_text = query.strip()
        if not query_text:
            raise PairInputError("query must be non-empty after strip for plain-pair-v1")

        pairs: list[RerankerPair] = []
        for candidate in candidates:
            passage = candidate.text
            if not passage or not passage.strip():
                raise PairInputError(
                    "plain-pair-v1 invariant failure: empty or whitespace-only passage "
                    f"for chunk_id={candidate.chunk_id!r}"
                )
            pairs.append(
                RerankerPair(
                    chunk_id=candidate.chunk_id,
                    query_text=query_text,
                    passage_text=passage,
                )
            )
        return pairs


class ContextualPairInputBuilder:
    """Add only snapshot-bound document title and section ancestry metadata."""

    contract = "contextualized-pair-v1"

    def __init__(
        self,
        *,
        source_name_by_document_id: Mapping[str, str],
        metadata_token_limit: int,
    ) -> None:
        if metadata_token_limit < 0 or metadata_token_limit > 128:
            raise PairInputError("context metadata token limit must be in [0, 128]")
        self.source_name_by_document_id = dict(source_name_by_document_id)
        self.metadata_token_limit = int(metadata_token_limit)

    def build(
        self,
        *,
        query: str,
        candidates: Sequence[HybridCandidate],
    ) -> list[RerankerPair]:
        query_text = query.strip()
        if not query_text:
            raise PairInputError(
                "query must be non-empty after strip for contextualized-pair-v1"
            )

        pairs: list[RerankerPair] = []
        for candidate in candidates:
            if not candidate.text or not candidate.text.strip():
                raise PairInputError(
                    "contextualized-pair-v1 invariant failure: empty passage "
                    f"for chunk_id={candidate.chunk_id!r}"
                )
            title = self.source_name_by_document_id.get(candidate.document_id)
            sections = [part.strip() for part in candidate.section_path if part.strip()]
            context_parts = []
            if title:
                context_parts.append(f"Document: {title.strip()}")
            if sections:
                context_parts.append("Section: " + " > ".join(sections))
            pairs.append(
                RerankerPair(
                    chunk_id=candidate.chunk_id,
                    query_text=query_text,
                    passage_text=candidate.text,
                    context_text="\n".join(context_parts) or None,
                    context_token_limit=self.metadata_token_limit,
                )
            )
        return pairs
