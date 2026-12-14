"""Exact token accounting for catalog-aware recovery prompts."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from offline_rag.chunking.tokenize import TiktokenTokenCounter
from offline_rag.generation.protocol import GeneratorRequest

QWEN4_ENCODING = "qwen4-verified-base"
QWEN4_TOKENIZER_ID = "qwen4-official-tokenizer-v1"
QWEN4_VOCAB_SIZE = 248_320
QWEN4_MERGEABLE_RANKS = 248_044
QWEN4_TOKENIZER_MODEL_SHA256 = (
    "0962a705e31bbe4a227efd28017240ad97378a5aeb16ea0fa0b818048dda7315"
)
QWEN4_TOKENIZER_CONFIG_SHA256 = (
    "905ca410d792e6ac350c8b3047f49ea51ab5e9a2e83f054226a68cf458112d15"
)
QWEN4_CHAT_ENCODER_SHA256 = (
    "65b904c1196040fce39387469b9c94a80d005a031eef441fdcdc282f2ee50ad7"
)
CATALOG_RESPONSE_FORMAT = {"type": "json_object"}


class CatalogSourceProfileSummaryV1(BaseModel):
    """Prompt-safe selected-source descriptor status retained in observations."""

    model_config = ConfigDict(extra="forbid")

    source_index: int = Field(ge=1)
    source_name: str = Field(min_length=1, max_length=512)
    profile_status: str = Field(
        pattern=r"^(deterministic|partial|complete|unavailable)$"
    )


class CatalogFieldCoverageV1(BaseModel):
    """Included or omitted catalog metadata count by selected source and field."""

    model_config = ConfigDict(extra="forbid")

    source_index: int = Field(ge=1)
    source_name: str = Field(min_length=1, max_length=512)
    field: str = Field(min_length=1, max_length=80)
    count: int = Field(ge=0)


class CatalogTokenizerUnavailableError(RuntimeError):
    """The configured catalog tokenizer contract cannot be verified."""


@dataclass(frozen=True)
class CatalogPromptMeasurement:
    """Exact input and structured-output accounting for one request."""

    input_tokens: int
    structured_output_tokens: int
    prompt_sha256: str
    tokenizer_identity: str


class Qwen4ChatTokenCounter:
    """Verified Qwen4 BPE and chat-template counter loaded from local artifacts."""

    name = "qwen4"
    version = QWEN4_TOKENIZER_ID
    encoding = QWEN4_ENCODING

    def __init__(self, artifacts_path: Path) -> None:
        self.artifacts_path = Path(artifacts_path).expanduser().resolve(strict=True)
        if not self.artifacts_path.is_dir():
            raise CatalogTokenizerUnavailableError(
                "Qwen4 tokenizer root is not a directory"
            )
        model_path = self._verified_file("tiktoken.model", QWEN4_TOKENIZER_MODEL_SHA256)
        config_path = self._verified_file(
            "tokenizer_config.json", QWEN4_TOKENIZER_CONFIG_SHA256
        )
        encoder_path = self._verified_file(
            "encoding_qwen4.py", QWEN4_CHAT_ENCODER_SHA256
        )

        try:
            import tiktoken
            from tiktoken.load import load_tiktoken_bpe

            mergeable = load_tiktoken_bpe(str(model_path))
            tokenizer_config = json.loads(config_path.read_text(encoding="utf-8"))
            known_tokens: dict[int, str] = {}
            added = tokenizer_config.get("added_tokens_decoder", {})
            if isinstance(added, dict):
                for token_id, token in added.items():
                    if isinstance(token, dict) and isinstance(
                        token.get("content"), str
                    ):
                        known_tokens[int(token_id)] = token["content"]
            special_start = len(mergeable)
            special_tokens = {
                known_tokens.get(token_id, f"<|reserved_token_{token_id}|>"): token_id
                for token_id in range(special_start, special_start + 276)
            }
            pattern = (
                r"(?i:'s|'t|'re|'ve|'m|'ll|'d)"
                r"|[^\r\n\p{L}\p{N}]?[\p{L}\p{M}]+"
                r"|\p{N}"
                r"| ?[^\s\p{L}\p{M}\p{N}]+[\r\n]*"
                r"|\s*[\r\n]+"
                r"|\s+(?!\S)"
                r"|\s+"
            )
            self._encoding = tiktoken.Encoding(
                name=QWEN4_ENCODING,
                pat_str=pattern,
                mergeable_ranks=mergeable,
                special_tokens=special_tokens,
            )
            if (
                self._encoding.n_vocab != QWEN4_VOCAB_SIZE
                or len(mergeable) != QWEN4_MERGEABLE_RANKS
            ):
                raise CatalogTokenizerUnavailableError(
                    "Qwen4 tokenizer vocabulary differs from the verified contract"
                )
            self._chat_encoder = self._load_chat_encoder(encoder_path, self._encoding)
        except CatalogTokenizerUnavailableError:
            raise
        except Exception as exc:
            raise CatalogTokenizerUnavailableError(
                "Qwen4 tokenizer artifacts could not be loaded"
            ) from exc

    def _verified_file(self, name: str, expected_sha256: str) -> Path:
        path = self.artifacts_path / name
        if path.is_symlink() or not path.is_file():
            raise CatalogTokenizerUnavailableError(
                f"required Qwen4 tokenizer artifact is unavailable: {name}"
            )
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected_sha256:
            raise CatalogTokenizerUnavailableError(
                f"Qwen4 tokenizer artifact identity mismatch: {name}"
            )
        return path

    @staticmethod
    def _load_chat_encoder(encoder_path: Path, encoding: Any) -> Any:
        module_name = "_seneca_verified_qwen4_chat_encoder"
        module = sys.modules.get(module_name)
        if module is None:
            spec = importlib.util.spec_from_file_location(module_name, encoder_path)
            if spec is None or spec.loader is None:
                raise CatalogTokenizerUnavailableError(
                    "Qwen4 chat encoder module cannot be loaded"
                )
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
            except Exception:
                sys.modules.pop(module_name, None)
                raise

        class _TokenizerAdapter:
            def __init__(self, encoding: Any) -> None:
                self._encoding = encoding

            def tokenize_segment(
                self, text: str, *, allow_special: bool = False
            ) -> list[int]:
                if allow_special:
                    return self._encoding.encode(text, allowed_special="all")
                return self._encoding.encode(text, disallowed_special=())

        return module.Qwen4ChatEncoder(_TokenizerAdapter(encoding))

    def count(self, text: str) -> int:
        """Count plain text under the verified Qwen4 base encoding."""
        return len(self._encoding.encode(text, disallowed_special=()))

    def count_messages(self, messages: list[dict[str, str]]) -> int:
        """Count the rendered messages and generation prefix with thinking off."""
        return len(
            self._chat_encoder.render_tokens(
                messages,
                add_generation_prompt=True,
                enable_thinking=False,
            )
        )

    def measure_request_input(self, request: GeneratorRequest) -> int:
        """Count rendered chat input plus the existing structured-output charge."""
        if request.response_format is None:
            raise ValueError("Qwen4 structured request requires its response format")
        measurement = self.measure_prompt(
            [{"role": msg.role, "content": msg.content} for msg in request.messages],
            response_format=request.response_format,
        )
        return measurement.input_tokens + measurement.structured_output_tokens

    def measure_prompt(
        self,
        messages: list[dict[str, str]],
        *,
        response_format: dict[str, Any] = CATALOG_RESPONSE_FORMAT,
    ) -> CatalogPromptMeasurement:
        """Measure rendered input and JSON-mode overhead with one tokenizer."""
        input_tokens = self.count_messages(messages)
        format_json = json.dumps(
            response_format, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        structured_tokens = self.count(format_json)
        canonical = json.dumps(
            {
                "messages": messages,
                "response_format": response_format,
                "chat_template": "qwen4-openai-messages-enable-thinking-false-v1",
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return CatalogPromptMeasurement(
            input_tokens=input_tokens,
            structured_output_tokens=structured_tokens,
            prompt_sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
            tokenizer_identity=QWEN4_TOKENIZER_ID,
        )


def create_catalog_token_counter(*, encoding: str, artifacts_path: Path):
    """Create the configured offline counter; unknown identities fail closed."""
    if encoding == QWEN4_ENCODING:
        return Qwen4ChatTokenCounter(artifacts_path)
    return TiktokenTokenCounter(encoding=encoding, artifacts_path=artifacts_path)


def resolve_catalog_tokenizer_artifacts_path(
    *,
    encoding: str,
    shared_artifacts_path: Path,
    catalog_artifacts_path: Path | None,
) -> Path:
    """Resolve model-specific catalog assets without repointing shared tokenizers."""
    if encoding == QWEN4_ENCODING:
        if catalog_artifacts_path is None:
            raise CatalogTokenizerUnavailableError(
                "Qwen4 catalog tokenizer artifacts require an explicit path"
            )
        return Path(catalog_artifacts_path)
    return Path(shared_artifacts_path)


def measure_catalog_prompt(
    counter: Any,
    messages: list[dict[str, str]],
    *,
    response_format: dict[str, Any] = CATALOG_RESPONSE_FORMAT,
    message_overhead_tokens: int = 0,
) -> CatalogPromptMeasurement:
    """Use the same prompt-counting contract at packing and submission."""
    if isinstance(counter, Qwen4ChatTokenCounter):
        return counter.measure_prompt(messages, response_format=response_format)
    serialized = "\n".join(
        f"{message['role']}\n{message['content']}" for message in messages
    )
    canonical = json.dumps(
        {"messages": messages, "response_format": response_format},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return CatalogPromptMeasurement(
        input_tokens=counter.count(serialized)
        + len(messages) * message_overhead_tokens,
        structured_output_tokens=counter.count(
            json.dumps(response_format, sort_keys=True, separators=(",", ":"))
        ),
        prompt_sha256=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        tokenizer_identity=f"{counter.name}:{counter.version}:{counter.encoding}",
    )


def structured_output_overhead_tokens(counter: Any) -> int:
    """Count the JSON-mode response contract sent outside message content."""
    serialized = json.dumps(
        CATALOG_RESPONSE_FORMAT,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return counter.count(serialized)
