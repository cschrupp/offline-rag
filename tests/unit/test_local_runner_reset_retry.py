from __future__ import annotations

import httpx
import pytest

from offline_rag.config import load_settings
from offline_rag.generation.executor import _generate_with_local_reset_recovery
from offline_rag.generation.openai_compatible import (
    OpenAICompatibleGenerator,
    OpenAICompatibleGeneratorError,
)
from offline_rag.generation.protocol import (
    ChatMessage,
    GeneratorRequest,
    GeneratorResponse,
)


def _request() -> GeneratorRequest:
    return GeneratorRequest(
        messages=(ChatMessage(role="user", content="Use this evidence."),),
        model="local-model",
        temperature=0.0,
        max_output_tokens=1200,
    )


@pytest.mark.parametrize(
    ("base_url", "message", "expected"),
    [
        (
            "http://127.0.0.1:11434/v1",
            "wsarecv: An existing connection was forcibly closed by the remote host",
            "local_runner_connection_reset",
        ),
        (
            "http://127.0.0.1:11434/v1",
            "internal server error",
            "provider_error",
        ),
        (
            "https://api.example/v1",
            "wsarecv: An existing connection was forcibly closed by the remote host",
            "provider_error",
        ),
    ],
)
def test_only_exact_local_ollama_reset_signature_is_retryable(
    base_url: str, message: str, expected: str
) -> None:
    settings = load_settings(
        yaml_paths=[], environ={"OFFLINE_RAG_STRICT_OFFLINE": "false"}
    )
    generation = settings.generation.model_copy(
        update={
            "enabled": True,
            "base_url": base_url,
            "model": "test-model",
            "approved_endpoints": [base_url],
            "approved_models": ["test-model"],
        }
    )
    settings = settings.model_copy(update={"generation": generation})

    def respond(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": message})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        adapter = OpenAICompatibleGenerator(settings, client=client)
        with pytest.raises(OpenAICompatibleGeneratorError) as raised:
            adapter.generate(_request())

    assert raised.value.failure_reason == expected


def _reset_error() -> OpenAICompatibleGeneratorError:
    return OpenAICompatibleGeneratorError(
        "generator HTTP 500",
        failure_reason="local_runner_connection_reset",
        http_status=500,
        safe_detail="ollama_local_runner_connection_reset",
    )


class _ResetThenSuccess:
    def __init__(self) -> None:
        self.requests: list[GeneratorRequest] = []
        self.retry_timeouts: list[float] = []

    def generate(self, request: GeneratorRequest) -> GeneratorResponse:
        self.requests.append(request)
        raise _reset_error()

    def generate_with_timeout(
        self, request: GeneratorRequest, *, timeout_seconds: float
    ) -> GeneratorResponse:
        self.requests.append(request)
        self.retry_timeouts.append(timeout_seconds)
        return GeneratorResponse(content="valid response", http_status=200)


def test_local_reset_retries_once_with_same_request_and_remaining_timeout() -> None:
    generator = _ResetThenSuccess()
    request = _request()

    outcome = _generate_with_local_reset_recovery(
        generator,  # type: ignore[arg-type]
        request,
        timeout_seconds=240,
        checkpoint=lambda _where: None,
        remaining_seconds=lambda: 37.5,
    )

    assert outcome.response is not None
    assert outcome.failure is None
    assert outcome.retry_attempted
    assert len(outcome.attempts) == 2
    assert generator.requests == [request, request]
    assert generator.requests[0] is generator.requests[1]
    assert generator.retry_timeouts == [37.5]


def test_provider_submission_budget_charges_local_retry_before_dispatch() -> None:
    from offline_rag.evaluation.conditional_recovery_execution import (
        ConditionalRecoverySubmissionBudget,
    )
    from offline_rag.generation.attempt_observation import (
        ProviderSubmissionBudgetExceeded,
    )

    generator = _ResetThenSuccess()
    budget = ConditionalRecoverySubmissionBudget(max_submissions=1)

    with pytest.raises(ProviderSubmissionBudgetExceeded):
        _generate_with_local_reset_recovery(
            generator,  # type: ignore[arg-type]
            _request(),
            timeout_seconds=240,
            checkpoint=lambda _where: None,
            remaining_seconds=lambda: 37.5,
            on_attempt_start=lambda _attempt: budget.generation_submission_started(),
        )

    counts = budget.snapshot()
    assert counts.generation == 1
    assert counts.rewriter == 0
    assert counts.denied == 1
    assert generator.requests and len(generator.requests) == 1
    assert generator.retry_timeouts == []


def test_provider_submission_budget_counts_http_posts_and_blocks_reset_retry() -> None:
    from offline_rag.evaluation.conditional_recovery_execution import (
        ConditionalRecoverySubmissionBudget,
    )
    from offline_rag.generation.attempt_observation import (
        ProviderSubmissionBudgetExceeded,
    )

    settings = load_settings(
        yaml_paths=[], environ={"OFFLINE_RAG_STRICT_OFFLINE": "false"}
    )
    generation = settings.generation.model_copy(
        update={
            "enabled": True,
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "test-model",
            "approved_endpoints": ["http://127.0.0.1:11434/v1"],
            "approved_models": ["test-model"],
        }
    )
    settings = settings.model_copy(update={"generation": generation})
    posted_requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        posted_requests.append(request)
        if len(posted_requests) == 1:
            return httpx.Response(
                500,
                json={
                    "error": (
                        "wsarecv: An existing connection was forcibly closed by "
                        "the remote host"
                    )
                },
                request=request,
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
            request=request,
        )

    client = httpx.Client(transport=httpx.MockTransport(respond))
    generator = OpenAICompatibleGenerator(settings, client=client)
    budget = ConditionalRecoverySubmissionBudget(max_submissions=1)

    try:
        with pytest.raises(ProviderSubmissionBudgetExceeded):
            _generate_with_local_reset_recovery(
                generator,
                _request(),
                timeout_seconds=240,
                checkpoint=lambda _where: None,
                remaining_seconds=lambda: 100,
                on_attempt_start=lambda _attempt: (
                    budget.generation_submission_started()
                ),
            )
    finally:
        client.close()

    counts = budget.snapshot()
    assert len(posted_requests) == 1
    assert counts.generation == 1
    assert counts.denied == 1


def test_local_reset_retry_failure_records_both_provider_outcomes() -> None:
    class AlwaysReset(_ResetThenSuccess):
        def generate_with_timeout(
            self, request: GeneratorRequest, *, timeout_seconds: float
        ) -> GeneratorResponse:
            self.requests.append(request)
            self.retry_timeouts.append(timeout_seconds)
            raise _reset_error()

    outcome = _generate_with_local_reset_recovery(
        AlwaysReset(),  # type: ignore[arg-type]
        _request(),
        timeout_seconds=240,
        checkpoint=lambda _where: None,
        remaining_seconds=lambda: 100,
    )

    assert outcome.response is None
    assert outcome.failure is not None
    assert outcome.retry_attempted
    assert [row["attempt"] for row in outcome.attempts] == [1, 2]
    assert all(
        row["failure_class"] == "local_runner_connection_reset"
        for row in outcome.attempts
    )


def test_retry_is_skipped_when_deadline_has_expired() -> None:
    generator = _ResetThenSuccess()
    outcome = _generate_with_local_reset_recovery(
        generator,  # type: ignore[arg-type]
        _request(),
        timeout_seconds=240,
        checkpoint=lambda _where: None,
        remaining_seconds=lambda: 0,
    )

    assert outcome.response is None
    assert not outcome.retry_attempted
    assert outcome.retry_skipped == "deadline_exhausted"
    assert len(generator.requests) == 1
    assert generator.retry_timeouts == []


def test_cancellation_checkpoint_prevents_retry() -> None:
    generator = _ResetThenSuccess()

    def cancel_at_retry(_where: str) -> None:
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        _generate_with_local_reset_recovery(
            generator,  # type: ignore[arg-type]
            _request(),
            timeout_seconds=240,
            checkpoint=cancel_at_retry,
            remaining_seconds=lambda: 100,
        )

    assert len(generator.requests) == 1
    assert generator.retry_timeouts == []


def test_unrelated_provider_error_does_not_retry() -> None:
    class UnrelatedFailure(_ResetThenSuccess):
        def generate(self, request: GeneratorRequest) -> GeneratorResponse:
            self.requests.append(request)
            raise OpenAICompatibleGeneratorError(
                "provider error", failure_reason="provider_error", http_status=500
            )

    generator = UnrelatedFailure()
    outcome = _generate_with_local_reset_recovery(
        generator,  # type: ignore[arg-type]
        _request(),
        timeout_seconds=240,
        checkpoint=lambda _where: None,
        remaining_seconds=lambda: 100,
    )

    assert outcome.failure is not None
    assert outcome.failure.failure_reason == "provider_error"
    assert not outcome.retry_attempted
    assert len(generator.requests) == 1


def test_completed_model_response_is_not_retried_for_output_validation() -> None:
    class CompletedResponse:
        def __init__(self) -> None:
            self.calls = 0

        def generate(self, request: GeneratorRequest) -> GeneratorResponse:
            self.calls += 1
            return GeneratorResponse(
                content='{"abstain":true,"blocks":[{"text":"conflict"}]}',
                http_status=200,
            )

        def generate_with_timeout(self, **_kwargs) -> GeneratorResponse:
            raise AssertionError("completed model output must go to validation once")

    generator = CompletedResponse()
    outcome = _generate_with_local_reset_recovery(
        generator,  # type: ignore[arg-type]
        _request(),
        timeout_seconds=240,
        checkpoint=lambda _where: None,
        remaining_seconds=lambda: 100,
    )

    assert outcome.response is not None
    assert outcome.response.content.startswith('{"abstain":true')
    assert not outcome.retry_attempted
    assert generator.calls == 1
