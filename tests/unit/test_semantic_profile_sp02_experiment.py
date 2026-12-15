"""Provider-free SP02 fixed versus bounded tool-assisted qualification."""

from __future__ import annotations

import hashlib
import json
import stat
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from test_semantic_profile_sp02_execution import (
    _materialization_inputs,
    _measure,
    _parsed_document,
)

from offline_rag.generation.protocol import GeneratorRequest, GeneratorResponse
from offline_rag.ingestion import semantic_profile_experiment
from offline_rag.ingestion import semantic_profile_tasks as tasks
from offline_rag.ingestion.semantic_enrichment import _EnrichmentCheckpointStore
from offline_rag.ingestion.semantic_profile_discovery import (
    DerivationMethod,
    InventoryStatus,
    ValueStatus,
)
from offline_rag.ingestion.semantic_profile_execution import (
    SemanticProfileContextBudgetExceeded,
    SemanticProfileExecutionCancelled,
    SemanticProfileExecutionError,
)
from offline_rag.ingestion.semantic_profile_experiment import (
    SemanticProfileWorkflowSettings,
    _actions_for_task,
    _ArmRunner,
    _build_tool_source,
    _dispatch_tool,
    _InspectSourceBlocks,
    _turn_model,
    build_sp02_call_budget,
    run_semantic_profile_experiment,
)


@dataclass
class _WorkflowGenerator:
    responses_by_stage: dict[str, dict[str, Any]]
    tool_first_discovery: bool = False
    repeat_tool_requests: bool = False
    tool_context_id: str = "ctx_2"

    def __post_init__(self) -> None:
        self.requests: list[GeneratorRequest] = []
        self.stage_calls: dict[str, int] = {}

    def generate(self, request: GeneratorRequest) -> GeneratorResponse:
        self.requests.append(request)
        system_message = request.messages[0].content
        stage = next(
            name
            for name in self.responses_by_stage
            if f"stage={name}" in system_message
        )
        call_number = self.stage_calls.get(stage, 0) + 1
        self.stage_calls[stage] = call_number
        is_tool_schema = request.response_format["json_schema"]["name"].endswith(
            "ToolTurnV1"
        )
        has_prior_turn = any(
            message.role == "assistant" for message in request.messages[2:]
        )
        if (
            stage == "discovery_whole"
            and is_tool_schema
            and (
                (self.tool_first_discovery and not has_prior_turn)
                or (self.repeat_tool_requests and call_number <= 2)
            )
        ):
            payload = {
                "turn": {
                    "kind": "tool_request",
                    "call_id": f"lookup-{call_number}",
                    "action": {
                        "operation": "inspect_source_blocks",
                        "context_ids": [self.tool_context_id],
                    },
                }
            }
        else:
            response = self.responses_by_stage[stage]
            payload = (
                {"turn": {"kind": "complete", "response": response}}
                if is_tool_schema
                else response
            )
        return GeneratorResponse(
            content=json.dumps(payload, sort_keys=True, separators=(",", ":")),
            usage={"prompt_tokens": 23, "completion_tokens": 11},
            finish_reason="stop",
            http_status=200,
        )

    def probe(self) -> Any:
        raise AssertionError("SP02 comparison must not probe or call a provider")


def _workflow_responses(parsed: Any) -> tuple[str, Any, dict[str, dict[str, Any]]]:
    parsed_sha256, seed, discovery, navigation, terminology, _ = (
        _materialization_inputs(parsed)
    )
    fields = discovery.response
    whole = tasks.DocumentDiscoveryWholeResponseV2(
        schema_version=tasks.DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT,
        **fields.model_dump(mode="python"),
    )
    partition_inventory = tasks.TaskInventoryV2[tasks.DocumentTopicObservationV2](
        status=fields.major_topics.status,
        items=[
            tasks.DocumentTopicObservationV2.model_validate(
                item.model_dump(mode="python")
            )
            for item in fields.major_topics.items
        ],
        omissions=fields.major_topics.omissions,
    )
    partition = tasks.DocumentTopicPartitionResponseV2(
        schema_version=tasks.DOCUMENT_TOPIC_PARTITION_CONTRACT,
        partition_id="part_1",
        observations=partition_inventory,
    )
    synthesis = tasks.DocumentDiscoverySynthesisResponseV2(
        schema_version=tasks.DOCUMENT_DISCOVERY_SYNTHESIS_CONTRACT,
        **fields.model_dump(mode="python"),
    )
    responses = {
        "discovery_whole": whole.model_dump(mode="json"),
        "discovery_partition": partition.model_dump(mode="json"),
        "discovery_synthesis": synthesis.model_dump(mode="json"),
        "navigation": navigation.response.model_dump(mode="json"),
        "terminology": terminology.response.model_dump(mode="json"),
    }
    return parsed_sha256, seed, responses


def _settings(
    tmp_path: Path,
    *,
    arm: str,
    generator: _WorkflowGenerator,
    maximum_provider_calls: int = 24,
    effective_context_tokens: int = 32_000,
    cancelled=None,
    maximum_tool_calls_per_task: int = 2,
    maximum_tool_result_bytes: int = 96_000,
    adaptive_tool_history_reservation_tokens: int = 0,
    measure_input_tokens=_measure,
) -> SemanticProfileWorkflowSettings:
    stages = (
        "discovery_whole",
        "discovery_partition",
        "discovery_rollup",
        "discovery_synthesis",
        "navigation",
        "terminology",
    )
    stage_call_ceilings = {stage: 0 for stage in stages}
    quotient, remainder = divmod(maximum_provider_calls, len(stages))
    for index, stage in enumerate(stages):
        stage_call_ceilings[stage] = quotient + (1 if index < remainder else 0)
    return SemanticProfileWorkflowSettings(
        generator=generator,
        checkpoint_root=tmp_path / "shared-checkpoints",
        checkpoint_run_id=f"test-run-{arm}",
        execution_identity={
            "provider": "scripted-provider",
            "model_digest": "sha256:" + "a" * 64,
            "configuration_sha256": "b" * 64,
            "arm": arm,
        },
        model="scripted-model",
        tokenizer_identity="synthetic-byte-framing-v1",
        effective_context_tokens=effective_context_tokens,
        safety_margin_tokens=8,
        maximum_provider_calls=maximum_provider_calls,
        instructions_by_stage={
            stage: f"stage={stage}; use source evidence only" for stage in stages
        },
        output_reservations_by_stage={stage: 128 for stage in stages},
        measure_input_tokens=measure_input_tokens,
        cancelled=cancelled,
        maximum_tool_calls_per_task=maximum_tool_calls_per_task,
        maximum_tool_result_bytes=maximum_tool_result_bytes,
        adaptive_tool_history_reservation_tokens=(
            adaptive_tool_history_reservation_tokens
        ),
        stage_call_ceilings=stage_call_ceilings,
    )


def test_fixed_and_tool_assisted_workflows_materialize_isolated_profiles(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("NMR instrument context and technical procedure.")
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    fixed_generator = _WorkflowGenerator(responses)
    fixed = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=_settings(tmp_path, arm="fixed-arm", generator=fixed_generator),
        strategy="fixed",
    )

    tool_generator = _WorkflowGenerator(responses, tool_first_discovery=True)
    assisted = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=_settings(tmp_path, arm="tool-arm", generator=tool_generator),
        strategy="tool_assisted",
    )

    assert fixed.profile.source_identity == assisted.profile.source_identity
    assert fixed.arm == "fixed-arm"
    assert assisted.arm == "tool-arm"
    assert fixed.checkpoint_scope_sha256 != assisted.checkpoint_scope_sha256
    assert fixed.provider_attempt_count == len(fixed_generator.requests)
    assert assisted.provider_attempt_count == len(tool_generator.requests)
    assert len(fixed.task_results) >= 3
    assert len(assisted.task_results) >= 3
    assert assisted.tool_interactions[0].requested_handles == ("ctx_2",)
    assert (
        assisted.tool_interactions[0].request_sha256
        == assisted.observations[0].request_sha256
    )
    assert (
        assisted.tool_interactions[0].bound_request_sha256
        == assisted.observations[1].request_sha256
    )
    assert assisted.tool_interactions[0].result_sha256
    assert "NMR instrument context" in tool_generator.requests[1].messages[-1].content
    first_request_sha256 = hashlib.sha256(
        json.dumps(
            asdict(tool_generator.requests[0]),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    followup_request_sha256 = hashlib.sha256(
        json.dumps(
            asdict(tool_generator.requests[1]),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    tool_result_sha256 = hashlib.sha256(
        tool_generator.requests[1].messages[-1].content.encode("utf-8")
    ).hexdigest()
    assert assisted.tool_interactions[0].request_sha256 == first_request_sha256
    assert assisted.tool_interactions[0].bound_request_sha256 == followup_request_sha256
    assert assisted.tool_interactions[0].result_sha256 == tool_result_sha256
    assert "ctx_2" in {
        context.context_id
        for context in assisted.task_results[0].task_input.source_contexts
    }


def test_tool_directory_compacts_context_handles_into_exact_ranges() -> None:
    parsed = _parsed_document("Synthetic structural content for range binding.")
    template = parsed.blocks[0]
    block_specs = (
        ("block-a1", ["Section A"]),
        ("block-a2", ["Section A"]),
        ("block-b1", ["Section B"]),
        ("block-a3", ["Section A"]),
    )
    blocks = [
        template.model_copy(
            update={"id": block_id, "order": ordinal, "section_path": path}
        )
        for ordinal, (block_id, path) in enumerate(block_specs)
    ]
    parsed = parsed.model_copy(update={"blocks": blocks})
    contexts, bindings = tasks.create_task_contexts(parsed)
    source = _build_tool_source(
        parsed,
        "a" * 64,
        sidecar=None,
        section_requests=[],
        term_cues=[],
        row_cues=[],
        prepared_contexts=(contexts, bindings),
    )

    assert source.block_directory == [
        [["Section A"], [[1, 2], [4, 4]]],
        [["Section B"], [[3, 3]]],
    ]
    expanded_handles = {
        tuple(path): [
            f"ctx_{ordinal}"
            for start, end in ranges
            for ordinal in range(start, end + 1)
        ]
        for path, ranges in source.block_directory
    }
    assert expanded_handles == {
        ("Section A",): ["ctx_1", "ctx_2", "ctx_4"],
        ("Section B",): ["ctx_3"],
    }


def test_sp02_call_budget_uses_the_accepted_fixed_and_adaptive_ceilings() -> None:
    fixed_whole = build_sp02_call_budget(
        "fixed",
        discovery_path="whole",
        discovery_partition_count=0,
        terminology_partition_count=2,
    )
    assert fixed_whole.stage_call_ceilings == {
        "discovery_whole": 1,
        "discovery_partition": 0,
        "discovery_rollup": 0,
        "discovery_synthesis": 0,
        "navigation": 16,
        "terminology": 2,
    }
    assert fixed_whole.maximum_provider_calls == 19
    assert fixed_whole.maximum_tool_calls_per_task == 0

    fixed_partitioned = build_sp02_call_budget(
        "fixed",
        discovery_path="partitioned",
        discovery_partition_count=5,
        terminology_partition_count=2,
    )
    assert fixed_partitioned.stage_call_ceilings == {
        "discovery_whole": 0,
        "discovery_partition": 5,
        "discovery_rollup": 8,
        "discovery_synthesis": 1,
        "navigation": 16,
        "terminology": 2,
    }
    assert fixed_partitioned.maximum_provider_calls == 32

    adaptive_whole = build_sp02_call_budget(
        "tool_assisted",
        discovery_path="whole",
        discovery_partition_count=0,
        terminology_partition_count=4,
    )
    assert adaptive_whole.stage_call_ceilings == {
        "discovery_whole": 3,
        "discovery_partition": 0,
        "discovery_rollup": 0,
        "discovery_synthesis": 0,
        "navigation": 32,
        "terminology": 12,
    }
    assert adaptive_whole.maximum_provider_calls == 47

    adaptive_partitioned = build_sp02_call_budget(
        "tool_assisted",
        discovery_path="partitioned",
        discovery_partition_count=5,
        terminology_partition_count=4,
    )
    assert adaptive_partitioned.stage_call_ceilings == {
        "discovery_whole": 0,
        "discovery_partition": 15,
        "discovery_rollup": 8,
        "discovery_synthesis": 3,
        "navigation": 32,
        "terminology": 12,
    }
    assert adaptive_partitioned.maximum_provider_calls == 70
    assert adaptive_partitioned.maximum_tool_calls_per_task == 2

    with pytest.raises(ValueError, match="at least one partition"):
        build_sp02_call_budget(
            "fixed",
            discovery_path="partitioned",
            discovery_partition_count=0,
            terminology_partition_count=1,
        )


def test_tool_contract_rejects_unknown_operations_handles_and_extra_fields(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("NMR instrument context.")
    parsed_sha256, _, _ = _workflow_responses(parsed)
    source = _build_tool_source(
        parsed,
        parsed_sha256,
        sidecar=None,
    )
    request_model = _turn_model(
        tasks.DocumentDiscoveryWholeResponseV2,
        stage="probe",
        actions=(_InspectSourceBlocks,),
        allow_tool_request=True,
    )
    with pytest.raises(ValidationError):
        request_model.model_validate(
            {
                "turn": {
                    "kind": "tool_request",
                    "call_id": "bad",
                    "action": {"operation": "run_command", "command": "whoami"},
                }
            }
        )
    with pytest.raises(ValidationError):
        request_model.model_validate(
            {
                "turn": {
                    "kind": "tool_request",
                    "call_id": "bad",
                    "action": {
                        "operation": "inspect_source_blocks",
                        "context_ids": ["ctx_2"],
                        "path": "/etc/passwd",
                    },
                },
            }
        )
    with pytest.raises(ValueError, match="unknown source handle"):
        _dispatch_tool(
            _InspectSourceBlocks(
                operation="inspect_source_blocks", context_ids=["ctx_999"]
            ),
            source=source,
            stage_input=tasks.DocumentDiscoveryWholeTaskInputV2(
                schema_version=tasks.DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT,
                coverage_scope="complete_parsed_document",
                source_contexts=list(source.contexts),
            ),
            already_assigned_term_ids=set(),
        )
    schema = request_model.model_json_schema()
    assert schema["additionalProperties"] is False
    assert "command" not in json.dumps(schema)


def test_tool_instructions_pin_compact_directory_and_result_byte_limit(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("NMR instrument context.")
    parsed_sha256, seed, _ = _workflow_responses(parsed)
    source = _build_tool_source(parsed, parsed_sha256, sidecar=None)
    settings = _settings(
        tmp_path,
        arm="bounded-tool-instructions-arm",
        generator=_WorkflowGenerator({}),
        maximum_tool_result_bytes=2_048,
        adaptive_tool_history_reservation_tokens=24_576,
    )
    runner = _ArmRunner(
        settings,
        strategy="tool_assisted",
        parsed=parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        sidecar=None,
    )
    task_input = tasks.DocumentDiscoveryWholeTaskInputV2(
        schema_version=tasks.DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT,
        coverage_scope="complete_parsed_document",
        source_contexts=list(source.contexts),
    )

    instructions = runner._tool_instructions(
        "discovery_whole", source, _actions_for_task(task_input, source)
    )

    assert "semantic-profile-tool-directory-ranges-v1" in instructions
    assert "inclusive one-based context-handle ordinal ranges" in instructions
    assert "capped at 2048 serialized bytes" in instructions
    assert "oversized results are unavailable" in instructions


def test_rollup_uses_canonical_response_without_inapplicable_tools(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("NMR instrument context.")
    parsed_sha256, seed, _ = _workflow_responses(parsed)
    source = _build_tool_source(parsed, parsed_sha256, sidecar=None)
    claim_a = tasks.ContextualClaimV2[str](
        value="topic A",
        status=ValueStatus.EXPLICIT_SOURCE,
        evidence_context_ids=["ctx_2"],
        derivation_method=DerivationMethod.SOURCE_QUOTE,
    )
    claim_b = tasks.ContextualClaimV2[str](
        value="topic B",
        status=ValueStatus.EXPLICIT_SOURCE,
        evidence_context_ids=["ctx_2"],
        derivation_method=DerivationMethod.SOURCE_QUOTE,
    )
    topic_cues, _ = tasks.build_topic_observation_cues(
        [
            tasks.DocumentTopicObservationV2(topic=claim_a, description=claim_a),
            tasks.DocumentTopicObservationV2(topic=claim_b, description=claim_b),
        ]
    )
    rollup_input = tasks.DocumentTopicRollupTaskInputV2(
        schema_version=tasks.DOCUMENT_TOPIC_ROLLUP_INPUT_CONTRACT,
        rollup_id="rollup_1",
        topic_observations=topic_cues,
    )
    assert _actions_for_task(rollup_input, source) == ()
    response = tasks.DocumentTopicRollupResponseV2(
        schema_version=tasks.DOCUMENT_TOPIC_ROLLUP_CONTRACT,
        rollup_id="rollup_1",
        observations=[
            tasks.TopicRollupObservationV2(
                input_observation_ids=[item.observation_id for item in topic_cues],
                topic=claim_a,
                description=claim_a,
            )
        ],
    )
    generator = _WorkflowGenerator(
        {"discovery_rollup": response.model_dump(mode="json")}
    )
    runner = _ArmRunner(
        _settings(tmp_path, arm="tool-rollup-arm", generator=generator),
        strategy="tool_assisted",
        parsed=parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        sidecar=None,
    )
    result = runner._execute_with_tools(
        rollup_input,
        stage="discovery_rollup",
        task_id="rollup-1",
        tool_source=source,
    )
    assert result.response.rollup_id == "rollup_1"
    assert generator.requests[0].response_format["json_schema"]["name"] == (
        "DocumentTopicRollupResponseV2"
    )


def test_tool_call_ceiling_and_context_budget_fail_before_unbounded_execution(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("NMR instrument context and technical procedure.")
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    capped = _WorkflowGenerator(responses, repeat_tool_requests=True)
    with pytest.raises(SemanticProfileExecutionError):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=_settings(
                tmp_path / "call-ceiling",
                arm="call-ceiling-arm",
                generator=capped,
                maximum_provider_calls=1,
            ),
            strategy="tool_assisted",
        )
    assert len(capped.requests) == 1

    tool_limited = _WorkflowGenerator(responses, repeat_tool_requests=True)
    with pytest.raises(SemanticProfileExecutionError):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=_settings(
                tmp_path / "tool-ceiling",
                arm="tool-ceiling-arm",
                generator=tool_limited,
                maximum_tool_calls_per_task=1,
            ),
            strategy="tool_assisted",
        )
    assert len(tool_limited.requests) == 2

    over_limit = _WorkflowGenerator(responses, repeat_tool_requests=True)
    with pytest.raises(ValueError, match="tool-action ceiling"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=_settings(
                tmp_path / "over-tool-ceiling",
                arm="over-tool-ceiling-arm",
                generator=over_limit,
                maximum_tool_calls_per_task=3,
            ),
            strategy="tool_assisted",
        )
    assert over_limit.requests == []

    context_limited = _WorkflowGenerator(responses)
    with pytest.raises((SemanticProfileContextBudgetExceeded, ValueError)):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=_settings(
                tmp_path / "context-limit",
                arm="context-limit-arm",
                generator=context_limited,
                effective_context_tokens=1,
            ),
            strategy="fixed",
        )
    assert context_limited.requests == []


def test_tool_history_uses_the_shared_context_budget(tmp_path: Path) -> None:
    parsed = _parsed_document("NMR instrument context and technical procedure.")
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    generator = _WorkflowGenerator(responses, tool_first_discovery=True)

    def measure_with_history(request: GeneratorRequest) -> int:
        if len(request.messages) > 2:
            return 100_000
        return _measure(request)

    with pytest.raises(SemanticProfileContextBudgetExceeded):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=_settings(
                tmp_path,
                arm="history-budget-arm",
                generator=generator,
                measure_input_tokens=measure_with_history,
            ),
            strategy="tool_assisted",
        )
    assert len(generator.requests) == 1


def test_tool_interaction_resumes_from_the_shared_checkpoint(tmp_path: Path) -> None:
    parsed = _parsed_document("NMR instrument context and technical procedure.")
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    first_generator = _WorkflowGenerator(responses, tool_first_discovery=True)
    checks = iter((False, False, True))
    first_settings = _settings(
        tmp_path,
        arm="resumable-tool-arm",
        generator=first_generator,
        cancelled=lambda: next(checks),
    )
    with pytest.raises(SemanticProfileExecutionCancelled):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=first_settings,
            strategy="tool_assisted",
        )
    assert len(first_generator.requests) == 1

    cache_scope = next(
        (tmp_path / "shared-checkpoints" / "semantic-enrichment-cache").iterdir()
    )
    first_store = _EnrichmentCheckpointStore(
        tmp_path / "shared-checkpoints", scope_hash=cache_scope.name
    )
    retained_interactions = first_store.load_tool_interactions()
    assert len(retained_interactions) == 1
    retained_receipt = retained_interactions[0]
    assert retained_receipt["followup_request"] is None
    assert retained_receipt["action"]["context_ids"] == ["ctx_2"]
    assert retained_receipt["tool_result"]["source_contexts"][0]["source_text"]
    assert (
        hashlib.sha256(
            json.dumps(
                retained_receipt["tool_result"],
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        ).hexdigest()
        == retained_receipt["tool_result_sha256"]
    )
    interaction_path = (
        cache_scope / "tool-interactions" / f"{retained_receipt['interaction_id']}.json"
    )
    assert stat.S_IMODE(interaction_path.stat().st_mode) == 0o600
    assert stat.S_IMODE((cache_scope / "tool-interactions").stat().st_mode) == 0o700

    resumed_generator = _WorkflowGenerator(responses, tool_first_discovery=True)
    resumed = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=_settings(
            tmp_path,
            arm="resumable-tool-arm",
            generator=resumed_generator,
        ),
        strategy="tool_assisted",
    )

    assert resumed.observations[0].cache_hit is True
    assert resumed_generator.requests[0].messages[2].role == "assistant"
    assert resumed.tool_interactions[0].bound_request_sha256 == (
        resumed.observations[1].request_sha256
    )
    assert resumed.provider_attempt_count == len(resumed_generator.requests) + 1
    resumed_store = _EnrichmentCheckpointStore(
        tmp_path / "shared-checkpoints", scope_hash=resumed.checkpoint_scope_sha256
    )
    resumed_receipt = resumed_store.load_tool_interactions()[0]
    assert resumed_receipt["followup_request"] == {
        "call_key": resumed.observations[1].call_key,
        "request_sha256": resumed.observations[1].request_sha256,
    }
    followup_attempt = next(
        attempt
        for attempt in range(1, resumed_store.count_attempts() + 1)
        if resumed_store.load_attempt(attempt)["call_key"]
        == resumed.observations[1].call_key
    )
    assert b"NMR instrument context" in resumed_store.load_request_for_attempt(
        followup_attempt
    )

    followup_artifact = resumed_store.load_attempt(followup_attempt)["request_artifact"]
    (cache_scope / followup_artifact["path"]).unlink()
    with pytest.raises(ValueError, match="outbound request file is invalid"):
        resumed_store.load_tool_interactions()


def test_checkpoint_run_rejects_increased_or_changed_stage_limits_on_resume(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document()
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    initial_generator = _WorkflowGenerator(responses)
    initial_settings = _settings(
        tmp_path,
        arm="immutable-budget-arm",
        generator=initial_generator,
        maximum_provider_calls=1,
    )
    with pytest.raises(SemanticProfileExecutionError, match="budget is exhausted"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=initial_settings,
            strategy="fixed",
        )
    assert len(initial_generator.requests) == 1
    cache_scope = next(
        (tmp_path / "shared-checkpoints" / "semantic-enrichment-cache").iterdir()
    )
    configuration_path = cache_scope / "sp02-run-configuration.json"
    assert stat.S_IMODE(configuration_path.stat().st_mode) == 0o600
    pinned_configuration = json.loads(configuration_path.read_bytes())
    assert pinned_configuration["configuration"]["maximum_provider_calls"] == 1
    assert "NMR instrument" not in configuration_path.read_text(encoding="utf-8")
    attempt = _EnrichmentCheckpointStore(
        tmp_path / "shared-checkpoints", scope_hash=cache_scope.name
    ).load_attempt(1)
    assert (
        attempt["generation_contracts"]["run_configuration_sha256"]
        == (pinned_configuration["configuration_sha256"])
    )

    incoherent_generator = _WorkflowGenerator(responses)
    with pytest.raises(ValueError, match="sum to the overall ceiling"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=replace(
                initial_settings,
                generator=incoherent_generator,
                maximum_provider_calls=2,
            ),
            strategy="fixed",
        )
    assert incoherent_generator.requests == []

    increased_generator = _WorkflowGenerator(responses)
    increased_settings = _settings(
        tmp_path,
        arm="immutable-budget-arm",
        generator=increased_generator,
        maximum_provider_calls=2,
    )
    with pytest.raises(ValueError, match="configuration mismatch"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=increased_settings,
            strategy="fixed",
        )
    assert increased_generator.requests == []

    redistributed_ceilings = dict(initial_settings.stage_call_ceilings or {})
    redistributed_ceilings["discovery_whole"] = 0
    redistributed_ceilings["navigation"] = 1
    changed_generator = _WorkflowGenerator(responses)
    changed_settings = replace(
        initial_settings,
        generator=changed_generator,
        stage_call_ceilings=redistributed_ceilings,
    )
    with pytest.raises(ValueError, match="configuration mismatch"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=changed_settings,
            strategy="fixed",
        )
    assert changed_generator.requests == []

    runtime_changes = (
        replace(increased_settings, model="different-model"),
        replace(
            increased_settings,
            effective_context_tokens=increased_settings.effective_context_tokens + 1,
        ),
        replace(
            increased_settings,
            execution_identity={
                **increased_settings.execution_identity,
                "configuration_sha256": "c" * 64,
            },
        ),
        replace(
            increased_settings,
            execution_identity={
                **increased_settings.execution_identity,
                "arm": "different-arm",
            },
        ),
    )
    for index, changed_runtime in enumerate(runtime_changes):
        changed_runtime_generator = _WorkflowGenerator(responses)
        with pytest.raises(ValueError, match="configuration mismatch"):
            run_semantic_profile_experiment(
                parsed,
                parsed_sha256=parsed_sha256,
                seed=seed,
                settings=replace(changed_runtime, generator=changed_runtime_generator),
                strategy="fixed",
            )
        assert changed_runtime_generator.requests == [], index

    changed_source_generator = _WorkflowGenerator(responses)
    with pytest.raises(ValueError, match="configuration mismatch"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256="d" * 64,
            seed=seed,
            settings=replace(initial_settings, generator=changed_source_generator),
            strategy="fixed",
        )
    assert changed_source_generator.requests == []

    changed_reservations = dict(initial_settings.output_reservations_by_stage)
    changed_reservations["discovery_whole"] += 1
    changed_reservation_generator = _WorkflowGenerator(responses)
    with pytest.raises(ValueError, match="configuration mismatch"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=replace(
                initial_settings,
                generator=changed_reservation_generator,
                output_reservations_by_stage=changed_reservations,
            ),
            strategy="fixed",
        )
    assert changed_reservation_generator.requests == []

    changed_tool_limit_generator = _WorkflowGenerator(responses)
    with pytest.raises(ValueError, match="configuration mismatch"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=replace(
                initial_settings,
                generator=changed_tool_limit_generator,
                maximum_tool_calls_per_task=1,
            ),
            strategy="fixed",
        )
    assert changed_tool_limit_generator.requests == []

    changed_history_reservation_generator = _WorkflowGenerator(responses)
    with pytest.raises(ValueError, match="configuration mismatch"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=replace(
                initial_settings,
                generator=changed_history_reservation_generator,
                adaptive_tool_history_reservation_tokens=1,
            ),
            strategy="fixed",
        )
    assert changed_history_reservation_generator.requests == []

    configuration_path.unlink()
    missing_manifest_generator = _WorkflowGenerator(responses)
    with pytest.raises(ValueError, match="configuration is missing"):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=replace(increased_settings, generator=missing_manifest_generator),
            strategy="fixed",
        )
    assert missing_manifest_generator.requests == []


def test_adaptive_history_reservation_is_kept_free_in_stage_budgets(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("A short synthetic source block.")
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    settings = _settings(
        tmp_path,
        arm="adaptive-history-budget-arm",
        generator=_WorkflowGenerator(responses),
        effective_context_tokens=65_536,
        maximum_tool_result_bytes=2_048,
        adaptive_tool_history_reservation_tokens=24_576,
    )
    adaptive = _ArmRunner(
        settings,
        strategy="tool_assisted",
        parsed=parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        sidecar=None,
    )
    assert adaptive._usable_input_budget("discovery_whole") == 40_824
    adaptive._measure_stage = lambda *_args, **_kwargs: 40_825
    assert not adaptive._fits("discovery_whole", object())
    adaptive._measure_stage = lambda *_args, **_kwargs: 40_824
    assert adaptive._fits("discovery_whole", object())

    fixed_settings = replace(
        settings,
        checkpoint_run_id="test-run-fixed-history-budget-arm",
        execution_identity={**settings.execution_identity, "arm": "fixed-history"},
    )
    fixed = _ArmRunner(
        fixed_settings,
        strategy="fixed",
        parsed=parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        sidecar=None,
    )
    assert fixed._usable_input_budget("discovery_whole") == 65_400
    fixed._measure_stage = lambda *_args, **_kwargs: 65_400
    assert fixed._fits("discovery_whole", object())


def test_cancellation_prevents_tool_dispatch_and_resumes_cached_turn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parsed = _parsed_document("NMR instrument context and technical procedure.")
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    generator = _WorkflowGenerator(responses, tool_first_discovery=True)
    dispatched: list[str] = []
    canonical_dispatch = semantic_profile_experiment._dispatch_tool

    def record_dispatch(*args: Any, **kwargs: Any) -> dict[str, Any]:
        dispatched.append(args[0].operation)
        return canonical_dispatch(*args, **kwargs)

    monkeypatch.setattr(semantic_profile_experiment, "_dispatch_tool", record_dispatch)
    cancellation_checks = iter((False, True))
    with pytest.raises(SemanticProfileExecutionCancelled):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=_settings(
                tmp_path,
                arm="cancel-before-tool-arm",
                generator=generator,
                cancelled=lambda: next(cancellation_checks),
            ),
            strategy="tool_assisted",
        )
    assert dispatched == []

    resumed_generator = _WorkflowGenerator(responses, tool_first_discovery=True)
    resumed = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=_settings(
            tmp_path,
            arm="cancel-before-tool-arm",
            generator=resumed_generator,
        ),
        strategy="tool_assisted",
    )
    assert resumed.observations[0].cache_hit is True
    assert dispatched == ["inspect_source_blocks"]
    assert resumed.tool_interactions[0].requested_handles == ("ctx_2",)


def test_cancellation_is_pre_submission_and_fixed_checkpoint_reuse_is_exact(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("NMR instrument context and technical procedure.")
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    cancelled_generator = _WorkflowGenerator(responses)
    with pytest.raises(SemanticProfileExecutionCancelled):
        run_semantic_profile_experiment(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            settings=_settings(
                tmp_path,
                arm="cancelled-arm",
                generator=cancelled_generator,
                cancelled=lambda: True,
            ),
            strategy="fixed",
        )
    assert cancelled_generator.requests == []

    generator = _WorkflowGenerator(responses)
    settings = _settings(tmp_path, arm="resumable-arm", generator=generator)
    first = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=settings,
        strategy="fixed",
    )
    second_generator = _WorkflowGenerator(responses)
    second_settings = _settings(
        tmp_path,
        arm="resumable-arm",
        generator=second_generator,
    )
    second = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=second_settings,
        strategy="fixed",
    )
    assert second.profile.profile_id == first.profile.profile_id
    assert second_generator.requests == []
    assert all(item.cache_hit for item in second.observations)


def test_partial_discovery_status_survives_canonical_materialization(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("NMR instrument context and technical procedure.")
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    whole = tasks.DocumentDiscoveryWholeResponseV2.model_validate_json(
        json.dumps(responses["discovery_whole"])
    )
    whole = whole.model_copy(
        update={
            "major_topics": tasks.TaskInventoryV2(
                status=InventoryStatus.PARTIAL,
                items=[],
                omissions=[
                    tasks.TaskOmissionV2(
                        reason="scripted fixture leaves a topic unresolved",
                        source_context_ids=["ctx_2"],
                    )
                ],
            )
        }
    )
    responses["discovery_whole"] = whole.model_dump(mode="json")
    generator = _WorkflowGenerator(responses)
    result = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=_settings(tmp_path, arm="partial-arm", generator=generator),
        strategy="fixed",
    )
    assert result.profile.discovery.major_topics.status is InventoryStatus.PARTIAL


def test_unfit_discovery_partition_is_preserved_as_partial_coverage(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document("technical source description " * 1200)
    parsed_sha256, seed, responses = _workflow_responses(parsed)

    def measure_with_unfit_block(request: GeneratorRequest) -> int:
        payload = json.loads(request.messages[1].content)
        contexts = payload.get("source_contexts", ())
        if any(len(item["source_text"]) > 1000 for item in contexts):
            return 100_000
        return _measure(request)

    def remap_contexts(value: Any) -> Any:
        if isinstance(value, str):
            return "ctx_1" if value == "ctx_2" else value
        if isinstance(value, list):
            return [remap_contexts(item) for item in value]
        if isinstance(value, dict):
            return {key: remap_contexts(item) for key, item in value.items()}
        return value

    responses = remap_contexts(responses)
    generator = _WorkflowGenerator(responses)
    result = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=_settings(
            tmp_path,
            arm="unfit-block-arm",
            generator=generator,
            measure_input_tokens=measure_with_unfit_block,
        ),
        strategy="fixed",
    )

    discovery_coverage = next(
        coverage
        for coverage in result.profile.quality.coverage
        if coverage.product == "discovery"
    )
    assert discovery_coverage.status is InventoryStatus.PARTIAL
    assert discovery_coverage.omitted_source_block_ids == ["block_1"]
    assert any(
        omission.reason == "source block did not fit a discovery partition"
        for omission in discovery_coverage.omissions
    )


@pytest.mark.parametrize("hierarchy", [False, True])
def test_final_discovery_topics_feed_navigation(
    tmp_path: Path, hierarchy: bool
) -> None:
    parsed = _parsed_document()
    parsed_sha256, seed, responses = _workflow_responses(parsed)

    def claim(value: str) -> dict[str, Any]:
        return tasks.ContextualClaimV2[str](
            value=value,
            status=ValueStatus.DERIVED_SUPPORTED,
            evidence_context_ids=["ctx_2"],
            derivation_method=DerivationMethod.MODEL_INTERPRETATION,
        ).model_dump(mode="json")

    final_topic = {
        "topic": claim("Instrument operation"),
        "description": claim("Operation and context"),
    }
    inventory = {"status": "complete", "items": [final_topic], "omissions": []}
    responses["discovery_whole"]["major_topics"] = inventory
    responses["discovery_synthesis"]["major_topics"] = inventory
    responses["discovery_partition"]["observations"] = {
        **inventory,
        "items": [
            {"topic": claim(label), "description": claim(label)}
            for label in ("Tool", "Procedure")
        ],
    }
    partition_topics = [
        tasks.DocumentTopicObservationV2.model_validate_json(json.dumps(item))
        for item in responses["discovery_partition"]["observations"]["items"]
    ]
    cues, _ = tasks.build_topic_observation_cues(partition_topics)
    responses["discovery_rollup"] = {
        "schema_version": tasks.DOCUMENT_TOPIC_ROLLUP_CONTRACT,
        "rollup_id": "rollup_1",
        "observations": [
            {
                "input_observation_ids": [cue.observation_id for cue in cues],
                "topic": claim("Technical overview"),
                "description": claim("Combined observations"),
            }
        ],
    }
    measured_rollups = []

    def measure(request: GeneratorRequest) -> int:
        prompt = request.messages[0].content
        if "stage=discovery_rollup" in prompt:
            measured_rollups.append(request)
        if hierarchy and (
            "stage=discovery_whole" in prompt
            or (
                "stage=discovery_synthesis" in prompt
                and len(json.loads(request.messages[1].content)["topic_observations"])
                > 1
            )
        ):
            return 100_000
        return _measure(request)

    generator = _WorkflowGenerator(responses)
    settings = _settings(
        tmp_path, arm="lineage", generator=generator, measure_input_tokens=measure
    )
    result = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=settings,
        strategy="tool_assisted" if hierarchy else "fixed",
    )
    navigation = next(
        item
        for item in result.task_results
        if isinstance(item.task_input, tasks.NavigationTaskInputV2)
    )
    assert [cue.topic.value for cue in navigation.task_input.topic_observations] == [
        "Instrument operation"
    ]
    if hierarchy:
        rollups = [
            req
            for req in generator.requests
            if "stage=discovery_rollup" in req.messages[0].content
        ]
        assert len(rollups) == 1
        assert rollups[0] in measured_rollups
        assert (
            rollups[0].response_format["json_schema"]["name"]
            == "DocumentTopicRollupResponseV2"
        )

    def identity(value: object) -> str:
        return hashlib.sha256(
            json.dumps(
                value,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
        ).hexdigest()

    submitted = [
        (json.loads(req.messages[1].content)["schema_version"], req)
        for req in generator.requests
    ]
    assert result.profile.provenance.prompt_sha256 == identity(
        sorted({(stage, req.messages[0].content) for stage, req in submitted})
    )
    assert result.profile.provenance.response_schema_sha256 == identity(
        sorted(
            {
                (
                    stage,
                    json.dumps(
                        req.response_format["json_schema"]["schema"],
                        sort_keys=True,
                        separators=(",", ":"),
                        ensure_ascii=False,
                        allow_nan=False,
                    ),
                )
                for stage, req in submitted
            }
        )
    )

    resumed_generator = _WorkflowGenerator(responses)
    resumed = run_semantic_profile_experiment(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        settings=replace(settings, generator=resumed_generator),
        strategy=result.strategy,
    )
    assert resumed_generator.requests == []
    assert all(observation.cache_hit for observation in resumed.observations)
    assert resumed.profile == result.profile


def test_stage_ceiling_counts_tool_turns_across_resume(tmp_path: Path) -> None:
    parsed = _parsed_document()
    parsed_sha256, seed, responses = _workflow_responses(parsed)
    generator = _WorkflowGenerator(responses, tool_first_discovery=True)
    settings = _settings(tmp_path, arm="stage-ceiling", generator=generator)
    settings = replace(
        settings,
        stage_call_ceilings={
            stage: 1 for stage in settings.output_reservations_by_stage
        },
        maximum_provider_calls=len(settings.output_reservations_by_stage),
    )
    for _ in range(2):
        with pytest.raises(SemanticProfileExecutionError, match="budget is exhausted"):
            run_semantic_profile_experiment(
                parsed,
                parsed_sha256=parsed_sha256,
                seed=seed,
                settings=settings,
                strategy="tool_assisted",
            )
        assert len(generator.requests) == 1


def test_navigation_batches_skip_rows_assigned_during_tool_expansion(
    tmp_path: Path,
) -> None:
    parsed = _parsed_document()
    parsed_sha256, seed, responses = _workflow_responses(parsed)

    class NavigationGenerator(_WorkflowGenerator):
        def generate(self, request: GeneratorRequest) -> GeneratorResponse:
            if len(request.messages) == 2 and not self.requests:
                self.requests.append(request)
                return GeneratorResponse(
                    content=json.dumps(
                        {
                            "turn": {
                                "kind": "tool_request",
                                "call_id": "rows",
                                "action": {
                                    "operation": "inspect_source_blocks",
                                    "context_ids": ["ctx_2"],
                                },
                            },
                        }
                    ),
                    finish_reason="stop",
                )
            return super().generate(request)

    generator = NavigationGenerator(responses)

    def measure(request: GeneratorRequest) -> int:
        # Force separate planned row batches. The section's tool turn will
        # acquire both rows before either planned row batch executes.
        if len(json.loads(request.messages[1].content).get("source_rows", [])) > 1:
            return 100_000
        return _measure(request)

    runner = _ArmRunner(
        _settings(
            tmp_path,
            arm="navigation-rows",
            generator=generator,
            measure_input_tokens=measure,
        ),
        strategy="tool_assisted",
        parsed=parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        sidecar=None,
    )
    rows = [
        tasks.NavigationRowCueV2(
            row_candidate_id=f"row_{i}",
            context_id="ctx_2",
            row_index=i,
            roles=["table_of_contents"],
            raw_row=f"Row {i}",
        )
        for i in range(1, 3)
    ]
    runner.row_cues = rows
    assert runner.tool_source is not None
    runner.tool_source.row_cues_by_context["ctx_2"] = rows
    discovery = tasks.DocumentDiscoveryWholeResponseV2.model_validate_json(
        json.dumps(responses["discovery_whole"])
    )
    results = runner._run_navigation(discovery)
    assert len(generator.requests) == 2
    assert len(results) == 1
    assert [row.row_candidate_id for row in results[0].task_input.source_rows] == [
        "row_1",
        "row_2",
    ]

    previous_section = results[0].task_input.section_candidates[0]
    section_request = semantic_profile_experiment._InspectSections(
        operation="inspect_section_structure",
        section_candidate_ids=[previous_section.section_candidate_id],
    )
    replay = _dispatch_tool(
        section_request,
        source=runner.tool_source,
        stage_input=results[0].task_input,
        already_assigned_term_ids=set(),
        already_assigned_sections={previous_section.section_candidate_id},
    )
    assert replay["sections"] == []
