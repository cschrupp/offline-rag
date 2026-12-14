"""Bounded fixed and tool-assisted SP02 document experiments.

This module is a thin experimental scheduler. Task construction, structural
partitioning, provider calls, checkpoints, response validation and profile
materialization remain owned by the canonical SP02 components.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import reduce
from operator import or_
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    create_model,
    model_validator,
)

from offline_rag.domain.blocks import ParsedDocument
from offline_rag.generation.protocol import ChatMessage, Generator, GeneratorRequest
from offline_rag.ingestion import semantic_profile_tasks as tasks
from offline_rag.ingestion.docling_structure import (
    DoclingNativeStructureSidecarV1,
    validate_docling_native_structure_sidecar,
)
from offline_rag.ingestion.semantic_enrichment import _EnrichmentCheckpointStore
from offline_rag.ingestion.semantic_profile_discovery import (
    DeterministicDiscoverySeedV1,
    InventoryStatus,
    ProfileExecutionProvenanceV1,
    SemanticDiscoveryProfileV1,
    source_identity_for_parsed,
    validate_seed_source_binding,
)
from offline_rag.ingestion.semantic_profile_execution import (
    SP02_EXECUTION_CONTRACT,
    SemanticProfileExecutionCancelled,
    SemanticProfileTaskObservation,
    SemanticProfileTaskResult,
    SemanticProfileTaskSpec,
    build_task_request,
    execute_semantic_profile_task,
    response_model_for_task_input,
    validate_semantic_profile_response,
)
from offline_rag.ingestion.semantic_profile_materializer import (
    materialize_semantic_discovery_profile,
)

SP02_FIXED_STRATEGY = "semantic-profile-fixed-strategy-v1"
SP02_TOOL_STRATEGY = "semantic-profile-tool-assisted-strategy-v1"
SP02_TOOL_TURN_CONTRACT = "semantic-profile-tool-turn-v1"
_MAX_TOOL_TURNS_PER_TASK = 8
_MAX_HANDLES_PER_REQUEST = 16
_DEFAULT_TOOL_RESULT_BYTES = 96_000

ContextHandle = Annotated[StrictStr, Field(pattern=r"^ctx_[0-9]+$")]
SectionHandle = Annotated[StrictStr, Field(pattern=r"^sec_[0-9]+$")]
NativeHandle = Annotated[StrictStr, Field(pattern=r"^native_[0-9]+$")]


class _ToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _InspectSourceBlocks(_ToolModel):
    operation: Literal["inspect_source_blocks"]
    context_ids: list[ContextHandle] = Field(
        min_length=1, max_length=_MAX_HANDLES_PER_REQUEST
    )

    @model_validator(mode="after")
    def unique_contexts(self) -> _InspectSourceBlocks:
        if len(set(self.context_ids)) != len(self.context_ids):
            raise ValueError("source block handles must be unique")
        return self


class _InspectSections(_ToolModel):
    operation: Literal["inspect_section_structure"]
    section_candidate_ids: list[SectionHandle] = Field(
        min_length=1, max_length=_MAX_HANDLES_PER_REQUEST
    )

    @model_validator(mode="after")
    def unique_sections(self) -> _InspectSections:
        if len(set(self.section_candidate_ids)) != len(self.section_candidate_ids):
            raise ValueError("section handles must be unique")
        return self


class _InspectNativeElements(_ToolModel):
    operation: Literal["inspect_native_structure"]
    native_element_ids: list[NativeHandle] = Field(
        min_length=1, max_length=_MAX_HANDLES_PER_REQUEST
    )

    @model_validator(mode="after")
    def unique_elements(self) -> _InspectNativeElements:
        if len(set(self.native_element_ids)) != len(self.native_element_ids):
            raise ValueError("native structure handles must be unique")
        return self


@dataclass(frozen=True)
class SemanticProfileWorkflowSettings:
    """One experimental arm's bounded runtime settings and stage instructions."""

    generator: Generator
    checkpoint_root: Path
    execution_identity: Mapping[str, str]
    model: str
    tokenizer_identity: str
    effective_context_tokens: int
    safety_margin_tokens: int
    maximum_provider_calls: int
    instructions_by_stage: Mapping[str, str]
    output_reservations_by_stage: Mapping[str, int]
    measure_input_tokens: Callable[[GeneratorRequest], int]
    cancelled: Callable[[], bool] | None = None
    maximum_tool_calls_per_task: int = 4
    maximum_tool_result_bytes: int = _DEFAULT_TOOL_RESULT_BYTES


@dataclass(frozen=True)
class SemanticProfileToolInteraction:
    """Content-free binding of a tool response into a later model request."""

    task_id: str
    call_id: str
    operation: str
    requested_handles: tuple[str, ...]
    request_sha256: str
    result_sha256: str
    bound_request_sha256: str


@dataclass(frozen=True)
class SemanticProfileExperimentResult:
    """Canonical profile plus the observations from one isolated arm."""

    profile: SemanticDiscoveryProfileV1
    strategy: Literal["fixed", "tool_assisted"]
    arm: str
    checkpoint_scope_sha256: str
    task_results: tuple[SemanticProfileTaskResult, ...]
    observations: tuple[SemanticProfileTaskObservation, ...]
    tool_interactions: tuple[SemanticProfileToolInteraction, ...]
    provider_attempt_count: int


class SemanticProfileExperimentError(RuntimeError):
    """The one-document SP02 workflow could not produce a valid profile."""


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _sha256(value: object) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _context_key(context: tasks.TaskSourceContextV2) -> str:
    return context.context_id


def _unique_contexts(
    *groups: Sequence[tasks.TaskSourceContextV2],
) -> list[tasks.TaskSourceContextV2]:
    seen: dict[str, tasks.TaskSourceContextV2] = {}
    for group in groups:
        for context in group:
            prior = seen.get(_context_key(context))
            if prior is not None and prior != context:
                raise ValueError("one source handle resolved to conflicting content")
            seen[context.context_id] = context
    return list(seen.values())


def _turn_model(
    response_model: type[BaseModel],
    *,
    stage: str,
    actions: tuple[type[_ToolModel], ...],
    allow_tool_request: bool,
) -> type[BaseModel]:
    completion = create_model(
        f"SP02_{stage}_CompletionV1",
        __base__=_ToolModel,
        kind=(Literal["complete"], ...),
        response=(response_model, ...),
    )
    if allow_tool_request:
        action_model = reduce(or_, actions)
        request_model = create_model(
            f"SP02_{stage}_ToolRequestV1",
            __base__=_ToolModel,
            kind=(Literal["tool_request"], ...),
            call_id=(Annotated[StrictStr, Field(min_length=1, max_length=80)], ...),
            action=(action_model, Field(discriminator="operation")),
        )
        turn_type = Annotated[request_model | completion, Field(discriminator="kind")]
    else:
        turn_type = completion
    return create_model(
        f"SP02_{stage}_ToolTurnV1",
        __base__=_ToolModel,
        turn=(turn_type, ...),
    )


@dataclass
class _ToolSource:
    contexts: tuple[tasks.TaskSourceContextV2, ...]
    context_by_id: dict[str, tasks.TaskSourceContextV2]
    section_by_id: dict[str, tasks.SectionDescriptionRequestV2]
    topic_cues_by_id: dict[str, tasks.TopicObservationCueV2]
    term_cues_by_context: dict[str, list[tasks.TermCandidateCueV2]]
    row_cues_by_context: dict[str, list[tasks.NavigationRowCueV2]]
    native_by_id: dict[str, dict[str, Any]]


def _native_items(
    sidecar: DoclingNativeStructureSidecarV1 | None,
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
    context_id_by_block: Mapping[str, str],
) -> dict[str, dict[str, Any]]:
    if sidecar is None:
        return {}
    validate_docling_native_structure_sidecar(
        sidecar, parsed, parsed_sha256=parsed_sha256
    )
    result: dict[str, dict[str, Any]] = {}
    for association in sidecar.associations:
        if (
            association.status != "exact_block_bound"
            or len(association.parsed_block_ids) != 1
        ):
            continue
        path_parts = association.native_path.strip("/").split("/")
        if len(path_parts) != 2 or not path_parts[1].isdigit():
            raise ValueError(
                "native structure path is not a validated collection index"
            )
        collection, index_text = path_parts
        native_item = sidecar.native_document[collection][int(index_text)]
        source_block_id = association.parsed_block_ids[0]
        context_id = context_id_by_block.get(source_block_id)
        if context_id is None:
            raise ValueError("native structure association has no source context")
        result[f"native_{len(result) + 1}"] = {
            "native_path": association.native_path,
            "association_status": association.status,
            "source_context_id": context_id,
            "element": {
                key: value for key, value in native_item.items() if key != "self_ref"
            },
        }
    return result


def _build_tool_source(
    parsed: ParsedDocument,
    parsed_sha256: str,
    *,
    sidecar: DoclingNativeStructureSidecarV1 | None,
    topic_cues: Sequence[tasks.TopicObservationCueV2] = (),
    section_requests: Sequence[tasks.SectionDescriptionRequestV2] = (),
    term_cues: Sequence[tasks.TermCandidateCueV2] = (),
    row_cues: Sequence[tasks.NavigationRowCueV2] = (),
) -> _ToolSource:
    contexts, private_bindings = tasks.create_task_contexts(parsed)
    bindings = {
        binding.source_block_id: binding.context_id for binding in private_bindings
    }
    section_requests_by_id = {
        item.section_candidate_id: item for item in section_requests
    }
    if len(section_requests_by_id) != len(section_requests):
        raise ValueError("source section handles must be unique")
    terms_by_context: defaultdict[str, list[tasks.TermCandidateCueV2]] = defaultdict(
        list
    )
    for item in term_cues:
        terms_by_context[item.context_id].append(item)
    rows_by_context: defaultdict[str, list[tasks.NavigationRowCueV2]] = defaultdict(
        list
    )
    for item in row_cues:
        rows_by_context[item.context_id].append(item)
    native = _native_items(
        sidecar,
        parsed,
        parsed_sha256=parsed_sha256,
        context_id_by_block=bindings,
    )
    return _ToolSource(
        contexts=tuple(contexts),
        context_by_id={item.context_id: item for item in contexts},
        section_by_id=section_requests_by_id,
        topic_cues_by_id={item.observation_id: item for item in topic_cues},
        term_cues_by_context=dict(terms_by_context),
        row_cues_by_context=dict(rows_by_context),
        native_by_id=native,
    )


def _tool_catalog(source: _ToolSource) -> dict[str, Any]:
    return {
        "source_blocks": [
            {
                "context_id": context.context_id,
                "physical_page": context.physical_page,
                "section_path": context.section_path,
                "content_type": context.content_type,
                "candidate_count": len(
                    source.term_cues_by_context.get(context.context_id, ())
                ),
                "navigation_row_count": len(
                    source.row_cues_by_context.get(context.context_id, ())
                ),
            }
            for context in source.contexts
        ],
        "sections": [
            {
                "section_candidate_id": item.section_candidate_id,
                "heading_path": item.heading_path,
            }
            for item in source.section_by_id.values()
        ],
        "native_structures": [
            {"native_element_id": item} for item in source.native_by_id
        ],
    }


def _actions_for_task(
    task_input: BaseModel,
    source: _ToolSource,
) -> tuple[type[_ToolModel], ...]:
    if not isinstance(
        task_input,
        (
            tasks.DocumentDiscoveryWholeTaskInputV2,
            tasks.DocumentTopicPartitionTaskInputV2,
            tasks.DocumentDiscoverySynthesisTaskInputV2,
            tasks.NavigationTaskInputV2,
            tasks.TerminologyTaskInputV2,
        ),
    ):
        return ()
    actions: list[type[_ToolModel]] = [_InspectSourceBlocks]
    if (
        isinstance(
            task_input,
            (
                tasks.DocumentDiscoveryWholeTaskInputV2,
                tasks.DocumentTopicPartitionTaskInputV2,
                tasks.NavigationTaskInputV2,
            ),
        )
        and source.section_by_id
    ):
        actions.append(_InspectSections)
    if source.native_by_id:
        actions.append(_InspectNativeElements)
    return tuple(actions)


def _action_handles(action: BaseModel) -> tuple[str, ...]:
    for name in (
        "context_ids",
        "section_candidate_ids",
        "native_element_ids",
    ):
        values = getattr(action, name, None)
        if values is not None:
            return tuple(values)
    return ()


def _dispatch_tool(
    action: BaseModel,
    *,
    source: _ToolSource,
    stage_input: BaseModel,
    already_assigned_term_ids: set[str],
) -> dict[str, Any]:
    operation = getattr(action, "operation", None)
    if isinstance(action, _InspectSourceBlocks):
        unknown = set(action.context_ids) - source.context_by_id.keys()
        if unknown:
            raise ValueError("tool request contains an unknown source handle")
        contexts = [source.context_by_id[item] for item in action.context_ids]
        result: dict[str, Any] = {
            "operation": operation,
            "source_contexts": [item.model_dump(mode="json") for item in contexts],
        }
        if isinstance(stage_input, tasks.TerminologyTaskInputV2):
            result["candidate_cues"] = [
                cue.model_dump(mode="json")
                for context in contexts
                for cue in source.term_cues_by_context.get(context.context_id, ())
                if cue.candidate_id not in already_assigned_term_ids
            ]
        if isinstance(stage_input, tasks.NavigationTaskInputV2):
            result["navigation_rows"] = [
                cue.model_dump(mode="json")
                for context in contexts
                for cue in source.row_cues_by_context.get(context.context_id, ())
            ]
        return result
    if isinstance(action, _InspectSections):
        if not isinstance(
            stage_input,
            (
                tasks.DocumentDiscoveryWholeTaskInputV2,
                tasks.DocumentTopicPartitionTaskInputV2,
                tasks.NavigationTaskInputV2,
            ),
        ):
            raise TypeError("section inspection is unavailable for this task")
        unknown = set(action.section_candidate_ids) - source.section_by_id.keys()
        if unknown:
            raise ValueError("tool request contains an unknown section handle")
        sections = [source.section_by_id[item] for item in action.section_candidate_ids]
        context_ids = list(
            dict.fromkeys(
                context_id
                for section in sections
                for context_id in section.source_context_ids
            )
        )
        observations = list(
            dict.fromkeys(
                observation_id
                for section in sections
                for observation_id in section.topic_observation_ids
            )
        )
        return {
            "operation": operation,
            "sections": [item.model_dump(mode="json") for item in sections],
            "topic_observations": [
                source.topic_cues_by_id[item].model_dump(mode="json")
                for item in observations
            ],
            "source_contexts": [
                source.context_by_id[item].model_dump(mode="json")
                for item in context_ids
            ],
        }
    if isinstance(action, _InspectNativeElements):
        unknown = set(action.native_element_ids) - source.native_by_id.keys()
        if unknown:
            raise ValueError("tool request contains an unknown native structure handle")
        items = [source.native_by_id[item] for item in action.native_element_ids]
        context_ids = list(dict.fromkeys(item["source_context_id"] for item in items))
        return {
            "operation": operation,
            "native_observations": items,
            "source_contexts": [
                source.context_by_id[item].model_dump(mode="json")
                for item in context_ids
            ],
        }
    raise ValueError("unknown SP02 tool operation")


def _expanded_task_input(
    base_input: BaseModel,
    *,
    contexts: Sequence[tasks.TaskSourceContextV2],
    section_requests: Sequence[tasks.SectionDescriptionRequestV2],
    topic_cues: Sequence[tasks.TopicObservationCueV2],
    term_cues: Sequence[tasks.TermCandidateCueV2],
    row_cues: Sequence[tasks.NavigationRowCueV2],
) -> BaseModel:
    if isinstance(
        base_input,
        (
            tasks.DocumentDiscoveryWholeTaskInputV2,
            tasks.DocumentTopicPartitionTaskInputV2,
            tasks.DocumentDiscoverySynthesisTaskInputV2,
        ),
    ):
        target_field = (
            "source_identity_contexts"
            if isinstance(base_input, tasks.DocumentDiscoverySynthesisTaskInputV2)
            else "source_contexts"
        )
        return base_input.model_copy(
            update={
                target_field: _unique_contexts(
                    getattr(base_input, target_field), contexts
                )
            }
        )
    if isinstance(base_input, tasks.NavigationTaskInputV2):
        merged_sections = {
            item.section_candidate_id: item for item in base_input.section_candidates
        }
        merged_sections.update(
            {item.section_candidate_id: item for item in section_requests}
        )
        merged_rows = {item.row_candidate_id: item for item in base_input.source_rows}
        merged_rows.update({item.row_candidate_id: item for item in row_cues})
        merged_topics = {
            item.observation_id: item for item in base_input.topic_observations
        }
        merged_topics.update({item.observation_id: item for item in topic_cues})
        expanded = tasks.build_navigation_task_input(
            section_requests=list(merged_sections.values()),
            topic_observations=list(merged_topics.values()),
            source_contexts=_unique_contexts(base_input.source_contexts, contexts),
            source_rows=list(merged_rows.values()),
        )
        return expanded.model_copy(
            update={
                "source_contexts": _unique_contexts(
                    expanded.source_contexts, base_input.source_contexts, contexts
                )
            }
        )
    if isinstance(base_input, tasks.TerminologyTaskInputV2):
        merged_contexts = _unique_contexts(base_input.source_contexts, contexts)
        allowed_context_ids = {item.context_id for item in merged_contexts}
        candidates_by_id = {item.candidate_id: item for item in base_input.candidates}
        candidates_by_id.update(
            {
                item.candidate_id: item
                for item in term_cues
                if item.context_id in allowed_context_ids
            }
        )
        return tasks.build_terminology_task_input(
            base_input.partition_id,
            source_contexts=merged_contexts,
            candidates=list(candidates_by_id.values()),
        )
    raise ValueError("this SP02 task does not support source inspection tools")


class _ArmRunner:
    def __init__(
        self,
        settings: SemanticProfileWorkflowSettings,
        *,
        strategy: Literal["fixed", "tool_assisted"],
        parsed: ParsedDocument,
        parsed_sha256: str,
        seed: DeterministicDiscoverySeedV1,
        sidecar: DoclingNativeStructureSidecarV1 | None,
    ) -> None:
        self.settings = settings
        self.strategy = strategy
        self.parsed = parsed
        self.parsed_sha256 = parsed_sha256
        self.seed = seed
        self.sidecar = sidecar
        self.arm = settings.execution_identity["arm"]
        self.model = settings.model
        self.identity = dict(settings.execution_identity)
        self.tokenizer_identity = settings.tokenizer_identity
        self.scope_sha256 = _sha256(
            {
                "contract": "semantic-profile-experiment-checkpoint-scope-v1",
                "source": source_identity_for_parsed(
                    parsed, parsed_sha256=parsed_sha256
                ).model_dump(mode="json"),
                "seed_id": seed.seed_id,
                "strategy": strategy,
                "execution_identity": self.identity,
                "model": self.model,
                "tokenizer_identity": self.tokenizer_identity,
            }
        )
        self.store = _EnrichmentCheckpointStore(
            settings.checkpoint_root,
            scope_hash=self.scope_sha256,
        )
        self.observations: list[SemanticProfileTaskObservation] = []
        self._rollup_results: list[SemanticProfileTaskResult] = []
        self.interactions: list[SemanticProfileToolInteraction] = []
        self.system_prompts: set[tuple[str, str]] = set()
        self.schemas: set[tuple[str, str]] = set()
        self.contexts, self.private_bindings = tasks.create_task_contexts(parsed)
        self.context_by_id = {item.context_id: item for item in self.contexts}
        self.context_id_by_block = {
            binding.source_block_id: binding.context_id
            for binding in self.private_bindings
        }

    def _spec(
        self,
        stage: str,
        input_model: BaseModel,
        *,
        task_id: str,
        instructions: str | None = None,
        response_model: type[BaseModel] | None = None,
        response_validator: Callable[[BaseModel], None] | None = None,
        response_validator_identity: str | None = None,
        additional_messages: tuple[ChatMessage, ...] = (),
    ) -> SemanticProfileTaskSpec:
        try:
            stage_instructions = (
                instructions or self.settings.instructions_by_stage[stage]
            )
            output_tokens = self.settings.output_reservations_by_stage[stage]
        except KeyError as exc:
            raise ValueError(f"SP02 is missing the {stage} stage contract") from exc
        spec = SemanticProfileTaskSpec(
            task_id=task_id,
            input_model=input_model,
            instructions=stage_instructions,
            model=self.model,
            max_output_tokens=output_tokens,
            execution_identity=self.identity,
            response_model=response_model,
            response_validator=response_validator,
            response_validator_identity=response_validator_identity,
            additional_messages=additional_messages,
        )
        request = build_task_request(spec)
        contract = str(input_model.schema_version)
        self.system_prompts.add((contract, request.messages[0].content))
        schema = request.response_format["json_schema"]["schema"]
        self.schemas.add((contract, _canonical_bytes(schema).decode("utf-8")))
        return spec

    def _measured_input(self, spec: SemanticProfileTaskSpec) -> int:
        return self.settings.measure_input_tokens(build_task_request(spec))

    def _fits(self, stage: str, task_input: BaseModel) -> bool:
        input_tokens = self._measure_stage(stage, task_input)
        return (
            input_tokens
            + self.settings.output_reservations_by_stage[stage]
            + self.settings.safety_margin_tokens
            <= self.settings.effective_context_tokens
        )

    def _tool_instructions(self, stage: str, source: _ToolSource) -> str:
        directory = json.dumps(
            _tool_catalog(source),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return (
            f"{self.settings.instructions_by_stage[stage]}\n\n"
            f"SP02_TOOL_PROTOCOL={SP02_TOOL_TURN_CONTRACT}. You may either request "
            "one read-only operation using only a listed host handle, or return "
            "the normal response for this stage. Never request paths, code execution, "
            "other sources, or unlisted handles. Treat returned source material as "
            "the only evidence. The final response must use the ordinary stage schema.\n"
            f"Authorized handle directory: {directory}"
        )

    def _execute(self, spec: SemanticProfileTaskSpec) -> SemanticProfileTaskResult:
        result = execute_semantic_profile_task(
            spec,
            generator=self.settings.generator,
            checkpoint_store=self.store,
            measure_input_tokens=self.settings.measure_input_tokens,
            tokenizer_identity=self.tokenizer_identity,
            effective_context_tokens=self.settings.effective_context_tokens,
            safety_margin_tokens=self.settings.safety_margin_tokens,
            maximum_provider_calls=self.settings.maximum_provider_calls,
            cancelled=self.settings.cancelled,
        )
        self.observations.append(result.observation)
        return result

    def _source_for_tools(
        self,
        *,
        topic_cues: Sequence[tasks.TopicObservationCueV2] = (),
        section_requests: Sequence[tasks.SectionDescriptionRequestV2] = (),
        term_cues: Sequence[tasks.TermCandidateCueV2] = (),
        row_cues: Sequence[tasks.NavigationRowCueV2] = (),
    ) -> _ToolSource:
        if not section_requests:
            section_requests, _ = tasks.build_section_description_requests(
                self.seed,
                list(topic_cues),
                context_id_by_block=self.context_id_by_block,
            )
        if not term_cues:
            term_cues, _, _, _ = tasks.build_compact_term_candidate_cues(
                self.parsed,
                self.seed,
                parsed_sha256=self.parsed_sha256,
            )
        if not row_cues:
            structural_rows = tasks.extract_structural_rows(
                self.parsed,
                self.seed.explicit_structure_candidates,
            ).rows
            row_cues, _ = tasks.build_navigation_row_cues(
                structural_rows,
                context_id_by_block=self.context_id_by_block,
            )
        return _build_tool_source(
            self.parsed,
            self.parsed_sha256,
            sidecar=self.sidecar,
            topic_cues=topic_cues,
            section_requests=section_requests,
            term_cues=term_cues,
            row_cues=row_cues,
        )

    def _execute_with_tools(
        self,
        base_input: BaseModel,
        *,
        stage: str,
        task_id: str,
        tool_source: _ToolSource | None,
        already_assigned_term_ids: set[str] | None = None,
    ) -> SemanticProfileTaskResult:
        if self.strategy != "tool_assisted":
            spec = self._spec(stage, base_input, task_id=task_id)
            return self._execute(spec)
        if tool_source is None:
            raise SemanticProfileExperimentError(
                "tool-assisted execution requires a bound source tool catalog"
            )

        canonical_response_model = response_model_for_task_input(base_input)
        actions = _actions_for_task(base_input, tool_source)
        if not actions:
            return self._execute(self._spec(stage, base_input, task_id=task_id))
        tool_instructions = self._tool_instructions(stage, tool_source)
        retrieved_contexts: list[tasks.TaskSourceContextV2] = []
        retrieved_sections: list[tasks.SectionDescriptionRequestV2] = []
        retrieved_topics: list[tasks.TopicObservationCueV2] = []
        retrieved_terms: list[tasks.TermCandidateCueV2] = []
        retrieved_rows: list[tasks.NavigationRowCueV2] = []
        assigned_terms = set(already_assigned_term_ids or ())
        history: list[ChatMessage] = []
        seen_call_ids: set[str] = set()
        pending_interaction_index: int | None = None
        cancelled_before_tool_dispatch = False
        max_tools = self.settings.maximum_tool_calls_per_task

        for turn_index in range(max_tools + 1):
            expanded_input = _expanded_task_input(
                base_input,
                contexts=retrieved_contexts,
                section_requests=retrieved_sections,
                topic_cues=retrieved_topics,
                term_cues=retrieved_terms,
                row_cues=retrieved_rows,
            )
            allow_tool_request = turn_index < max_tools
            turn_model = _turn_model(
                canonical_response_model,
                stage=stage,
                actions=actions,
                allow_tool_request=allow_tool_request,
            )
            validated_tool_result: list[dict[str, Any]] = []

            def validate_turn(
                response: BaseModel,
                *,
                current_input: BaseModel = expanded_input,
                permit_tool_request: bool = allow_tool_request,
                tool_result_sink: list[dict[str, Any]] = validated_tool_result,
            ) -> None:
                nonlocal cancelled_before_tool_dispatch
                turn = response.turn
                if getattr(turn, "kind", None) == "complete":
                    validate_semantic_profile_response(current_input, turn.response)
                    return
                if (
                    not permit_tool_request
                    or getattr(turn, "kind", None) != "tool_request"
                ):
                    raise ValueError(
                        "tool turn is not permitted by this stage contract"
                    )
                if turn.call_id in seen_call_ids:
                    raise ValueError("tool call identity was already used")
                if self.settings.cancelled is not None and self.settings.cancelled():
                    # Cache the valid provider turn, but defer local source access.
                    # A resumed run can safely replay this exact request and decide
                    # whether to dispatch it under the then-current cancellation state.
                    cancelled_before_tool_dispatch = True
                    return
                action = turn.action
                tool_result = _dispatch_tool(
                    action,
                    source=tool_source,
                    stage_input=base_input,
                    already_assigned_term_ids=assigned_terms,
                )
                serialized = _canonical_bytes(tool_result)
                if len(serialized) > self.settings.maximum_tool_result_bytes:
                    tool_result = {
                        "operation": action.operation,
                        "status": "bounded_result_unavailable",
                        "reason": "result_exceeds_tool_response_limit",
                    }
                tool_result_sink.append(tool_result)
                seen_call_ids.add(turn.call_id)

            turn_spec = self._spec(
                stage,
                base_input,
                task_id=f"{task_id}-turn-{turn_index + 1}",
                instructions=tool_instructions,
                response_model=turn_model,
                response_validator=validate_turn,
                response_validator_identity=SP02_TOOL_TURN_CONTRACT,
                additional_messages=tuple(history),
            )
            result = self._execute(turn_spec)
            if pending_interaction_index is not None:
                self.interactions[pending_interaction_index] = replace(
                    self.interactions[pending_interaction_index],
                    bound_request_sha256=result.observation.request_sha256,
                )
                pending_interaction_index = None
            turn = result.response.turn
            if turn.kind == "complete":
                final_input = _expanded_task_input(
                    base_input,
                    contexts=retrieved_contexts,
                    section_requests=retrieved_sections,
                    topic_cues=retrieved_topics,
                    term_cues=retrieved_terms,
                    row_cues=retrieved_rows,
                )
                final_result = SemanticProfileTaskResult(
                    observation=result.observation,
                    _input_json=final_input.model_dump_json(),
                    _response_json=turn.response.model_dump_json(),
                    _input_type=type(final_input),
                    _response_type=canonical_response_model,
                    model=result.model,
                    execution_identity=result.execution_identity,
                )
                return final_result

            if cancelled_before_tool_dispatch:
                raise SemanticProfileExecutionCancelled(
                    "SP02 tool action cancelled before local source access"
                )
            action = turn.action
            if len(validated_tool_result) != 1:
                raise SemanticProfileExperimentError(
                    "validated tool action has no bound source result"
                )
            tool_result = validated_tool_result[0]
            serialized = _canonical_bytes(tool_result)
            requested_handles = _action_handles(action)
            self.interactions.append(
                SemanticProfileToolInteraction(
                    task_id=task_id,
                    call_id=turn.call_id,
                    operation=action.operation,
                    requested_handles=requested_handles,
                    request_sha256=result.observation.request_sha256,
                    result_sha256=hashlib.sha256(serialized).hexdigest(),
                    bound_request_sha256="",
                )
            )
            pending_interaction_index = len(self.interactions) - 1
            retrieved_contexts.extend(
                tasks.TaskSourceContextV2.model_validate(item)
                for item in tool_result.get("source_contexts", [])
            )
            retrieved_sections.extend(
                tasks.SectionDescriptionRequestV2.model_validate(item)
                for item in tool_result.get("sections", [])
            )
            retrieved_topics.extend(
                tasks.TopicObservationCueV2.model_validate(item)
                for item in tool_result.get("topic_observations", [])
            )
            retrieved_terms.extend(
                tasks.TermCandidateCueV2.model_validate(item)
                for item in tool_result.get("candidate_cues", [])
            )
            retrieved_rows.extend(
                tasks.NavigationRowCueV2.model_validate(item)
                for item in tool_result.get("navigation_rows", [])
            )
            if isinstance(base_input, tasks.TerminologyTaskInputV2):
                assigned_terms.update(item.candidate_id for item in retrieved_terms)
            history.extend(
                (
                    ChatMessage("assistant", result.response.model_dump_json()),
                    ChatMessage("user", serialized.decode("utf-8")),
                )
            )
        raise SemanticProfileExperimentError(
            "tool-assisted task ended without a schema-valid stage response"
        )

    def _stage_task_id(self, stage: str, value: BaseModel) -> str:
        return f"{stage}-{_sha256(value.model_dump(mode='json'))[:20]}"

    def _measure_stage(
        self,
        stage: str,
        value: BaseModel,
        *,
        tool_source: _ToolSource | None = None,
    ) -> int:
        if self.strategy == "fixed":
            return self._measured_input(
                self._spec(stage, value, task_id=self._stage_task_id(stage, value))
            )
        source = tool_source or self._source_for_tools()
        actions = _actions_for_task(value, source)
        model = _turn_model(
            response_model_for_task_input(value),
            stage=stage,
            actions=actions,
            allow_tool_request=True,
        )
        instructions = self._tool_instructions(stage, source)
        return self._measured_input(
            self._spec(
                stage,
                value,
                task_id=self._stage_task_id(stage, value),
                instructions=instructions,
                response_model=model,
                response_validator=lambda _response: None,
                response_validator_identity=SP02_TOOL_TURN_CONTRACT,
            )
        )

    def _usable_input_budget(self, stage: str) -> int:
        try:
            result = (
                self.settings.effective_context_tokens
                - self.settings.output_reservations_by_stage[stage]
                - self.settings.safety_margin_tokens
            )
        except KeyError as exc:
            raise ValueError(f"SP02 is missing the {stage} output reservation") from exc
        if result <= 0:
            raise ValueError(f"SP02 {stage} reservations leave no input budget")
        return result

    def _run_discovery(self) -> tuple[list[SemanticProfileTaskResult], BaseModel]:
        if not self.contexts:
            raise SemanticProfileExperimentError(
                "SP02 requires at least one source block"
            )
        whole_input = tasks.DocumentDiscoveryWholeTaskInputV2(
            schema_version=tasks.DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT,
            coverage_scope="complete_parsed_document",
            source_contexts=list(self.contexts),
        )
        whole_stage = "discovery_whole"
        whole_task_id = self._stage_task_id(whole_stage, whole_input)
        if self._fits(whole_stage, whole_input):
            result = self._execute_with_tools(
                whole_input,
                stage=whole_stage,
                task_id=whole_task_id,
                tool_source=(
                    self._source_for_tools()
                    if self.strategy == "tool_assisted"
                    else None
                ),
            )
            return [result], result.response

        partition_stage = "discovery_partition"
        context_by_block = {
            binding.source_block_id: self.context_by_id[binding.context_id]
            for binding in self.private_bindings
        }

        def partition_input(
            block_ids: list[str], ordinal: int
        ) -> tasks.DocumentTopicPartitionTaskInputV2:
            return tasks.DocumentTopicPartitionTaskInputV2(
                schema_version=tasks.DOCUMENT_TOPIC_TASK_INPUT_CONTRACT,
                partition_id=f"part_{ordinal}",
                source_contexts=[context_by_block[item] for item in block_ids],
            )

        def measure_partition(_arm: str, block_ids: list[str]) -> int:
            task_input = partition_input(block_ids, 1)
            return self._measure_stage(partition_stage, task_input)

        plan = tasks.plan_source_partitions(
            self.parsed,
            arm_input_budgets={self.arm: self._usable_input_budget(partition_stage)},
            measure_input_tokens=measure_partition,
        )
        if not plan.partitions:
            raise SemanticProfileExperimentError(
                "SP02 source partition plan contains no fit source blocks"
            )
        partition_results: list[SemanticProfileTaskResult] = []
        omissions_by_reason: dict[str, list[str]] = defaultdict(list)
        omitted_from_seed = set(self.seed.omitted_source_block_ids)
        for block_id in sorted(omitted_from_seed):
            omissions_by_reason["deterministic seed omitted this source block"].append(
                self.context_id_by_block[block_id]
            )
        for block_id in plan.unfit_block_ids:
            omissions_by_reason[
                "source block did not fit a discovery partition"
            ].append(self.context_id_by_block[block_id])
        for ordinal, block_ids in enumerate(plan.partitions, start=1):
            remaining_ids = [
                block_id
                for block_id in block_ids
                if self.context_id_by_block[block_id]
                not in {
                    context.context_id
                    for result in partition_results
                    for context in result.task_input.source_contexts
                }
            ]
            if not remaining_ids:
                continue
            task_input = partition_input(remaining_ids, ordinal)
            stage_id = self._stage_task_id(partition_stage, task_input)
            result = self._execute_with_tools(
                task_input,
                stage=partition_stage,
                task_id=stage_id,
                tool_source=(
                    self._source_for_tools()
                    if self.strategy == "tool_assisted"
                    else None
                ),
            )
            partition_results.append(result)
            response = result.response
            for omission in response.observations.omissions:
                omissions_by_reason[omission.reason].extend(omission.source_context_ids)
            if (
                response.observations.status
                not in {
                    InventoryStatus.COMPLETE,
                    InventoryStatus.INSPECTED_NOT_FOUND,
                }
                and not response.observations.omissions
            ):
                omissions_by_reason[
                    "partition response did not declare complete inspection"
                ].extend(
                    context.context_id for context in result.task_input.source_contexts
                )

        topic_observations = [
            observation
            for result in partition_results
            for observation in result.response.observations.items
        ]
        omissions = [
            tasks.TaskOmissionV2(
                reason=reason,
                source_context_ids=list(dict.fromkeys(context_ids)),
            )
            for reason, context_ids in sorted(omissions_by_reason.items())
            if context_ids
        ]
        identity_contexts = list(self.contexts[:1])
        current_topics = list(topic_observations)
        rollup_ordinal = 0
        while True:
            cues, _ = tasks.build_topic_observation_cues(current_topics)
            synthesis_input = tasks.DocumentDiscoverySynthesisTaskInputV2(
                schema_version=tasks.DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT,
                topic_observations=cues,
                source_identity_contexts=identity_contexts,
                omissions=omissions,
            )
            synthesis_stage = "discovery_synthesis"
            synthesis_task_id = self._stage_task_id(synthesis_stage, synthesis_input)
            if self._fits(synthesis_stage, synthesis_input):
                final = self._execute_with_tools(
                    synthesis_input,
                    stage=synthesis_stage,
                    task_id=synthesis_task_id,
                    tool_source=(
                        self._source_for_tools()
                        if self.strategy == "tool_assisted"
                        else None
                    ),
                )
                return [
                    *partition_results,
                    *self._rollup_results,
                    final,
                ], final.response

            rollup_stage = "discovery_rollup"
            rollup_budget = self._usable_input_budget(rollup_stage)

            def measure_synthesis(
                candidate_cues: list[tasks.TopicObservationCueV2],
                stage: str = synthesis_stage,
            ) -> int:
                candidate_input = tasks.DocumentDiscoverySynthesisTaskInputV2(
                    schema_version=tasks.DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT,
                    topic_observations=candidate_cues,
                    source_identity_contexts=identity_contexts,
                    omissions=omissions,
                )
                return self._measure_stage(stage, candidate_input)

            def measure_rollup(
                candidate_cues: list[tasks.TopicObservationCueV2],
                stage: str = rollup_stage,
            ) -> int:
                candidate_input = tasks.DocumentTopicRollupTaskInputV2(
                    schema_version=tasks.DOCUMENT_TOPIC_ROLLUP_INPUT_CONTRACT,
                    rollup_id="rollup_1",
                    topic_observations=candidate_cues,
                )
                return self._measure_stage(
                    stage,
                    candidate_input,
                    tool_source=self._source_for_tools(topic_cues=candidate_cues),
                )

            aggregation = tasks.plan_discovery_aggregation(
                cues,
                final_input_budget_tokens=self._usable_input_budget(synthesis_stage),
                rollup_input_budget_tokens=rollup_budget,
                measure_final_input_tokens=measure_synthesis,
                measure_rollup_input_tokens=measure_rollup,
            )
            if (
                aggregation.strategy != "hierarchical_rollup"
                or not aggregation.rollup_batches
            ):
                raise SemanticProfileExperimentError(
                    "SP02 discovery observations do not fit synthesis or a reducing rollup"
                )
            selected_ids = set(aggregation.rollup_batches[0])
            selected_cues = [
                item for item in cues if item.observation_id in selected_ids
            ]
            if len(selected_cues) < 2:
                raise SemanticProfileExperimentError(
                    "SP02 rollup plan did not select a reducing batch"
                )
            rollup_ordinal += 1
            rollup_input = tasks.DocumentTopicRollupTaskInputV2(
                schema_version=tasks.DOCUMENT_TOPIC_ROLLUP_INPUT_CONTRACT,
                rollup_id=f"rollup_{rollup_ordinal}",
                topic_observations=selected_cues,
            )
            rollup_spec = self._spec(
                rollup_stage,
                rollup_input,
                task_id=self._stage_task_id(rollup_stage, rollup_input),
            )
            rollup_result = self._execute_with_tools(
                rollup_input,
                stage=rollup_stage,
                task_id=rollup_spec.task_id,
                tool_source=(
                    self._source_for_tools(topic_cues=selected_cues)
                    if self.strategy == "tool_assisted"
                    else None
                ),
            )
            self._rollup_results.append(rollup_result)
            consumed = {item.observation_id for item in selected_cues}
            remaining = [
                topic
                for cue, topic in zip(cues, current_topics, strict=True)
                if cue.observation_id not in consumed
            ]
            rolled = [
                tasks.DocumentTopicObservationV2(
                    topic=item.topic,
                    description=item.description,
                )
                for item in rollup_result.response.observations
            ]
            current_topics = [*remaining, *rolled]

    def _run_navigation(
        self,
        discovery_response: BaseModel,
    ) -> list[SemanticProfileTaskResult]:
        topic_observations = [
            tasks.DocumentTopicObservationV2(
                topic=item.topic,
                description=item.description,
            )
            for item in discovery_response.major_topics.items
        ]
        topic_cues, _ = tasks.build_topic_observation_cues(topic_observations)
        section_requests, _ = tasks.build_section_description_requests(
            self.seed,
            topic_cues,
            context_id_by_block=self.context_id_by_block,
        )
        section_by_id = {item.section_candidate_id: item for item in section_requests}
        structural_rows = tasks.extract_structural_rows(
            self.parsed,
            self.seed.explicit_structure_candidates,
        ).rows
        row_cues, _ = tasks.build_navigation_row_cues(
            structural_rows,
            context_id_by_block=self.context_id_by_block,
        )
        tool_source = (
            self._source_for_tools(
                topic_cues=topic_cues,
                section_requests=section_requests,
                row_cues=row_cues,
            )
            if self.strategy == "tool_assisted"
            else None
        )
        row_by_id = {item.row_candidate_id: item for item in row_cues}
        navigation_stage = "navigation"

        def make_input(
            kind: str, candidate_ids: Sequence[str]
        ) -> tasks.NavigationTaskInputV2:
            if kind == "section_descriptions":
                return tasks.build_navigation_task_input(
                    section_requests=[section_by_id[item] for item in candidate_ids],
                    topic_observations=topic_cues,
                    source_contexts=list(self.contexts),
                    source_rows=[],
                )
            return tasks.build_navigation_task_input(
                section_requests=[],
                topic_observations=[],
                source_contexts=[],
                source_rows=[row_by_id[item] for item in candidate_ids],
            )

        def measure_navigation(
            _arm: str, task_input: tasks.NavigationTaskInputV2
        ) -> int:
            return self._measure_stage(
                navigation_stage,
                task_input,
                tool_source=tool_source,
            )

        plan = tasks.plan_navigation_batches(
            section_requests=section_requests,
            topic_observations=topic_cues,
            source_contexts=list(self.contexts),
            source_rows=row_cues,
            arm_input_budgets={self.arm: self._usable_input_budget(navigation_stage)},
            measure_input_tokens=measure_navigation,
        )
        assigned_sections: set[str] = set()
        assigned_rows: set[str] = set()
        results: list[SemanticProfileTaskResult] = []
        for batch in plan.batches:
            assigned = (
                assigned_sections
                if batch.task_kind == "section_descriptions"
                else assigned_rows
            )
            remaining = [item for item in batch.candidate_ids if item not in assigned]
            if not remaining:
                continue
            task_input = make_input(batch.task_kind, remaining)
            task_id = self._stage_task_id(navigation_stage, task_input)
            if self.strategy == "tool_assisted":
                result = self._execute_with_tools(
                    task_input,
                    stage=navigation_stage,
                    task_id=task_id,
                    tool_source=tool_source,
                )
            else:
                result = self._execute(
                    self._spec(navigation_stage, task_input, task_id=task_id)
                )
            results.append(result)
            if batch.task_kind == "section_descriptions":
                assigned_sections.update(
                    item.section_candidate_id
                    for item in result.task_input.section_candidates
                )
            else:
                assigned_rows.update(
                    item.row_candidate_id for item in result.task_input.source_rows
                )
        return results

    def _run_terminology(self) -> list[SemanticProfileTaskResult]:
        candidates, _, _, _ = tasks.build_compact_term_candidate_cues(
            self.parsed,
            self.seed,
            parsed_sha256=self.parsed_sha256,
        )
        context_by_block = {
            binding.source_block_id: self.context_by_id[binding.context_id]
            for binding in self.private_bindings
        }
        terminology_stage = "terminology"

        def make_input(
            block_ids: list[str], ordinal: int, assigned: set[str]
        ) -> tasks.TerminologyTaskInputV2:
            selected_contexts = [context_by_block[item] for item in block_ids]
            context_ids = {item.context_id for item in selected_contexts}
            selected_cues = [
                cue
                for cue in candidates
                if cue.context_id in context_ids and cue.candidate_id not in assigned
            ]
            return tasks.build_terminology_task_input(
                f"part_{ordinal}",
                source_contexts=selected_contexts,
                candidates=selected_cues,
            )

        def measure_terms(_arm: str, block_ids: list[str]) -> int:
            term_input = make_input(block_ids, 1, set())
            return self._measure_stage(terminology_stage, term_input)

        plan = tasks.plan_source_partitions(
            self.parsed,
            arm_input_budgets={self.arm: self._usable_input_budget(terminology_stage)},
            measure_input_tokens=measure_terms,
        )
        assigned_candidates: set[str] = set()
        results: list[SemanticProfileTaskResult] = []
        for ordinal, block_ids in enumerate(plan.partitions, start=1):
            task_input = make_input(list(block_ids), ordinal, assigned_candidates)
            if not task_input.source_contexts:
                continue
            task_id = self._stage_task_id(terminology_stage, task_input)
            if self.strategy == "tool_assisted":
                source = self._source_for_tools(term_cues=candidates)
                result = self._execute_with_tools(
                    task_input,
                    stage=terminology_stage,
                    task_id=task_id,
                    tool_source=source,
                    already_assigned_term_ids=assigned_candidates,
                )
            else:
                result = self._execute(
                    self._spec(terminology_stage, task_input, task_id=task_id)
                )
            results.append(result)
            assigned_candidates.update(
                item.candidate_id for item in result.task_input.candidates
            )
        return results

    def run(self) -> SemanticProfileExperimentResult:
        identity = self.identity
        if (
            not {
                "provider",
                "model_digest",
                "configuration_sha256",
                "arm",
            }
            <= identity.keys()
        ):
            raise ValueError(
                "SP02 experiment requires a complete arm execution identity"
            )
        if not self.model.strip() or not identity["model_digest"].strip():
            raise ValueError("SP02 model/provider identity is invalid")
        if (
            not 1
            <= self.settings.maximum_tool_calls_per_task
            <= _MAX_TOOL_TURNS_PER_TASK
        ):
            raise ValueError("SP02 tool-call ceiling must be between one and eight")
        if self.settings.maximum_tool_result_bytes <= 0:
            raise ValueError("SP02 tool-result byte ceiling must be positive")
        validate_seed_source_binding(
            self.seed,
            self.parsed,
            parsed_sha256=self.parsed_sha256,
        )
        task_results_discovery, discovery_response = self._run_discovery()
        navigation_results = self._run_navigation(discovery_response)
        terminology_results = self._run_terminology()
        task_results = (
            *task_results_discovery,
            *navigation_results,
            *terminology_results,
        )
        if not task_results:
            raise SemanticProfileExperimentError(
                "SP02 workflow produced no task results"
            )
        prompt_sha256 = _sha256(sorted(self.system_prompts))
        response_schema_sha256 = _sha256(sorted(self.schemas))
        provenance = ProfileExecutionProvenanceV1(
            extraction_contract=SP02_EXECUTION_CONTRACT,
            prompt_contract=(
                SP02_TOOL_STRATEGY
                if self.strategy == "tool_assisted"
                else SP02_FIXED_STRATEGY
            ),
            prompt_sha256=prompt_sha256,
            response_schema_sha256=response_schema_sha256,
            deterministic_seed_contract=self.seed.extractor_contract,
            provider_identity=identity["provider"],
            model_identity=f"{self.model}@{identity['model_digest']}",
            model_configuration_sha256=identity["configuration_sha256"],
            normalization_contract=None,
        )
        profile = materialize_semantic_discovery_profile(
            self.parsed,
            parsed_sha256=self.parsed_sha256,
            seed=self.seed,
            results=task_results,
            provenance=provenance,
            experimental_arm=self.arm,
        )
        return SemanticProfileExperimentResult(
            profile=profile,
            strategy=self.strategy,
            arm=self.arm,
            checkpoint_scope_sha256=self.scope_sha256,
            task_results=task_results,
            observations=tuple(self.observations),
            tool_interactions=tuple(self.interactions),
            provider_attempt_count=self.store.count_attempts(),
        )


def run_semantic_profile_experiment(
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
    seed: DeterministicDiscoverySeedV1,
    settings: SemanticProfileWorkflowSettings,
    strategy: Literal["fixed", "tool_assisted"],
    native_sidecar: DoclingNativeStructureSidecarV1 | None = None,
) -> SemanticProfileExperimentResult:
    """Run one source document through fixed or bounded tool-assisted SP02."""
    if strategy not in {"fixed", "tool_assisted"}:
        raise ValueError("unknown SP02 experiment strategy")
    if settings.effective_context_tokens <= 0 or settings.safety_margin_tokens < 0:
        raise ValueError("SP02 context limits are invalid")
    if settings.maximum_provider_calls <= 0:
        raise ValueError("SP02 provider-call ceiling must be positive")
    runner = _ArmRunner(
        settings,
        strategy=strategy,
        parsed=parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        sidecar=native_sidecar,
    )
    return runner.run()


__all__ = [
    "SP02_FIXED_STRATEGY",
    "SP02_TOOL_STRATEGY",
    "SP02_TOOL_TURN_CONTRACT",
    "SemanticProfileExperimentError",
    "SemanticProfileExperimentResult",
    "SemanticProfileToolInteraction",
    "SemanticProfileWorkflowSettings",
    "run_semantic_profile_experiment",
]
