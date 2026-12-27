"""Configuration loading with explicit precedence and no network access.

Precedence (later wins):
  built-in defaults < YAML < Seneca product settings (generation / authoring /
  compute) < environment/operator overrides < explicit programmatic overrides

Generation Settings mode ``user`` reverses only generation ownership:
  defaults < YAML < generation environment bootstrap < product settings
  < explicit programmatic overrides

Authoring Settings mode ``user`` applies the same precedence to authoring fields
owned by the Gold Lab Settings API. Other authoring environment overrides remain
operator-controlled.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from offline_rag.config.deployment_profile import (
    DEPLOYMENT_PROFILE_ENV,
    PORTFOLIO_OPENROUTER_PROFILE,
    DeploymentProfileError,
    apply_deployment_profile_overlay,
)
from offline_rag.config.models import AppSettings
from offline_rag.core.ids import canonical_config_hash
from offline_rag.domain.evaluation import ExperimentConfig

ENV_PREFIX = "OFFLINE_RAG_"

_GENERATION_OVERRIDE_LOCK_MAP: dict[str, str] = {
    "enabled": "enabled",
    "base_url": "base_url",
    "approved_endpoints": "base_url",
    "model": "model",
    "approved_models": "model",
    "timeout_seconds": "timeout_seconds",
    "api_key": "api_key",
}

_AUTHORING_OVERRIDE_LOCK_MAP: dict[str, str] = {
    "enabled": "enabled",
    "base_url": "base_url",
    "approved_endpoints": "base_url",
    "model": "model",
    "approved_models": "model",
    "api_key": "api_key",
    "network_policy": "network_policy",
    "timeout_seconds": "timeout_seconds",
}

_AUTHORING_PRODUCT_SETTING_FIELDS = frozenset(_AUTHORING_OVERRIDE_LOCK_MAP)

# Nested field paths for direct environment overrides.
_ENV_FIELD_MAP: dict[str, tuple[str, ...]] = {
    "STRICT_OFFLINE": ("project", "strict_offline"),
    "DEPLOYMENT_PROFILE": ("deployment", "profile"),
    "LLM_BASE_URL": ("generation", "base_url"),
    "LLM_MODEL": ("generation", "model"),
    "LLM_TIMEOUT_SECONDS": ("generation", "timeout_seconds"),
    "LLM_API_KEY": ("generation", "api_key"),
    "APPROVED_LLM_MODELS": ("generation", "approved_models"),
    "APPROVED_LLM_ENDPOINTS": ("generation", "approved_endpoints"),
    "AUTHORING_ENABLED": ("authoring", "enabled"),
    "AUTHORING_PROVIDER": ("authoring", "provider"),
    "AUTHORING_ADAPTER_CONTRACT": ("authoring", "adapter_contract"),
    "AUTHORING_BASE_URL": ("authoring", "base_url"),
    "AUTHORING_MODEL": ("authoring", "model"),
    "AUTHORING_API_KEY": ("authoring", "api_key"),
    "AUTHORING_NETWORK_POLICY": ("authoring", "network_policy"),
    "AUTHORING_TEMPERATURE": ("authoring", "temperature"),
    "AUTHORING_MAX_OUTPUT_TOKENS": ("authoring", "max_output_tokens"),
    "AUTHORING_TIMEOUT_SECONDS": ("authoring", "timeout_seconds"),
    "AUTHORING_APPROVED_ENDPOINTS": ("authoring", "approved_endpoints"),
    "AUTHORING_APPROVED_MODELS": ("authoring", "approved_models"),
    "RAW_DATA": ("paths", "raw_data"),
    "MANIFESTS": ("paths", "manifests"),
    "PROCESSED": ("paths", "processed"),
    "CORPORA": ("paths", "corpora"),
    "CHUNKS": ("paths", "chunks"),
    "CHUNK_MANIFESTS": ("paths", "chunk_manifests"),
    "EMBEDDINGS": ("paths", "embeddings"),
    "INDEX_MANIFESTS": ("paths", "index_manifests"),
    "LEXICAL_INDEXES": ("paths", "lexical_indexes"),
    "LEXICAL_INDEX_MANIFESTS": ("paths", "lexical_index_manifests"),
    "QDRANT_DIR": ("paths", "qdrant_storage"),
    "TRACES": ("paths", "traces"),
    "STAGING": ("paths", "staging"),
    "LOCKS": ("paths", "locks"),
    "LOGS": ("paths", "logs"),
    "DOCLING_ARTIFACTS_PATH": ("paths", "docling_artifacts"),
    "TOKENIZER_ARTIFACTS_PATH": ("paths", "tokenizer_artifacts"),
    "EMBEDDING_ARTIFACTS_PATH": ("paths", "embedding_artifacts"),
    "EMBEDDING_DEVICE": ("indexing", "embedding", "device"),
    "EMBEDDING_PRECISION": ("indexing", "embedding", "precision"),
    "EMBEDDING_BATCH_SIZE": ("indexing", "embedding", "batch_size"),
    "RERANKER_ARTIFACTS_PATH": ("paths", "reranker_artifacts"),
    "RERANKER_BATCHING_STRATEGY": ("reranker", "batching_strategy"),
    "EVAL_RESULTS": ("paths", "eval_results"),
    "LOG_LEVEL": ("logging", "level"),
    "LOG_STRUCTURED": ("logging", "structured"),
    "DIAGNOSTICS_CAPTURE_REJECTED_GENERATION_OUTPUT": (
        "diagnostics",
        "capture_rejected_generation_output",
    ),
    "PDF_OCR_ENABLED": ("parsing", "pdf", "ocr_enabled"),
    "HTTP_HOST": ("api", "http_host"),
    "HTTP_PORT": ("api", "http_port"),
    "ALLOW_NON_LOOPBACK": ("api", "allow_non_loopback"),
    "MAX_QUESTION_CHARS": ("api", "max_question_chars"),
    "MAX_FILES_PER_INGEST": ("api", "max_files_per_ingest"),
    "MAX_BYTES_PER_DOCUMENT": ("api", "max_bytes_per_document"),
    "MAX_PDF_BYTES_PER_DOCUMENT": ("api", "max_pdf_bytes_per_document"),
    "MAX_TOTAL_UPLOAD_BYTES": ("api", "max_total_upload_bytes"),
    "MAX_ACTIVE_SOURCE_BYTES_PER_WORKSPACE": (
        "api",
        "max_active_source_bytes_per_workspace",
    ),
    "MAX_ACTIVE_SOURCES_PER_WORKSPACE": ("api", "max_active_sources_per_workspace"),
    "MAX_SEARCHABLE_CHILD_CHUNKS_PER_WORKSPACE": (
        "api",
        "max_searchable_child_chunks_per_workspace",
    ),
    "QUERY_DEADLINE_SECONDS": ("api", "query_deadline_seconds"),
    "INGEST_DEADLINE_SECONDS": ("api", "ingest_deadline_seconds"),
    "MAX_CONCURRENT_QUERY": ("api", "max_concurrent_query"),
    "MAX_CONCURRENT_INGEST": ("api", "max_concurrent_ingest"),
    "MAX_CONCURRENT_GOLD_BOOTSTRAP": ("api", "max_concurrent_gold_bootstrap"),
    "GOLD_BOOTSTRAP_STAGING_RETENTION_HOURS": (
        "api",
        "gold_bootstrap_staging_retention_hours",
    ),
    "SHUTDOWN_GRACE_SECONDS": ("api", "shutdown_grace_seconds"),
    "TRACE_RETENTION_DAYS": ("api", "trace_retention_days"),
    "TRACE_RETENTION_MAX_COUNT": ("api", "trace_retention_max_count"),
}


class ConfigError(ValueError):
    """Raised when configuration cannot be loaded or validated."""


def _deep_merge(
    base: MutableMapping[str, Any], overlay: Mapping[str, Any]
) -> dict[str, Any]:
    merged: dict[str, Any] = dict(base)
    for key, value in overlay.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(existing, value)
        else:
            merged[key] = value
    return merged


def _set_path(data: MutableMapping[str, Any], path: Sequence[str], value: Any) -> None:
    cursor: MutableMapping[str, Any] = data
    for part in path[:-1]:
        next_value = cursor.get(part)
        if not isinstance(next_value, dict):
            next_value = {}
            cursor[part] = next_value
        cursor = next_value
    cursor[path[-1]] = value


def _parse_env_value(raw: str) -> Any:
    lowered = raw.strip().lower()
    if lowered in {"true", "1", "yes", "on"}:
        return True
    if lowered in {"false", "0", "no", "off"}:
        return False
    if "," in raw:
        return [part.strip() for part in raw.split(",") if part.strip()]
    try:
        if raw.isdigit() or (raw.startswith("-") and raw[1:].isdigit()):
            return int(raw)
        return float(raw)
    except ValueError:
        return raw


def _coerce_list_env_fields(overrides: MutableMapping[str, Any]) -> None:
    """Ensure comma-oriented env list fields remain lists for single values."""
    for section_name in ("generation", "authoring"):
        section = overrides.get(section_name)
        if not isinstance(section, dict):
            continue
        for key in ("approved_models", "approved_endpoints"):
            value = section.get(key)
            if isinstance(value, str):
                section[key] = [value]


def _load_yaml_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"configuration file not found: {path}")
    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = yaml.safe_load(handle)
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ConfigError(f"configuration root must be a mapping in {path}")
    return payload


def _apply_data_dir(data: MutableMapping[str, Any], data_dir: str) -> None:
    root = Path(data_dir)
    paths = data.setdefault("paths", {})
    if not isinstance(paths, dict):
        raise ConfigError("paths must be a mapping when applying OFFLINE_RAG_DATA_DIR")
    paths["raw_data"] = str(root / "raw")
    paths["manifests"] = str(root / "manifests")
    paths["processed"] = str(root / "processed")
    paths["corpora"] = str(root / "corpora")
    paths["chunks"] = str(root / "chunks")
    paths["chunk_manifests"] = str(root / "chunk-manifests")
    paths["embeddings"] = str(root / "embeddings")
    paths["index_manifests"] = str(root / "index-manifests")
    paths["lexical_indexes"] = str(root / "lexical-indexes")
    paths["lexical_index_manifests"] = str(root / "lexical-index-manifests")
    paths["qdrant_storage"] = str(root / "qdrant")
    paths["traces"] = str(root / "traces")
    paths["staging"] = str(root / "staging")
    paths["locks"] = str(root / "locks")
    paths["workspaces"] = str(root / "workspaces")
    paths["gold_lab"] = str(root / "gold-lab")
    paths["product_settings"] = str(root / "settings")
    paths["logs"] = str(root / "logs")
    paths["eval_results"] = str(root / "eval" / "results")


def _apply_models_dir(data: MutableMapping[str, Any], models_dir: str) -> None:
    """Rebase provisioned non-generator asset roots under OFFLINE_RAG_MODELS_DIR."""
    root = Path(models_dir)
    paths = data.setdefault("paths", {})
    if not isinstance(paths, dict):
        raise ConfigError(
            "paths must be a mapping when applying OFFLINE_RAG_MODELS_DIR"
        )
    paths["retrieval_models"] = str(root)
    paths["docling_artifacts"] = str(root / "docling")
    paths["tokenizer_artifacts"] = str(root / "tokenizers" / "tiktoken")
    paths["embedding_artifacts"] = str(root / "embeddings")
    paths["reranker_artifacts"] = str(root / "rerankers")


def _rebase_models_prefixed_path(value: Any, models_root: Path) -> str | None:
    """Rebase relative ``models/...`` paths onto ``OFFLINE_RAG_MODELS_DIR``.

    Absolute paths and non-``models/`` relative paths are left unchanged.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    path = Path(text)
    if path.is_absolute():
        return None
    parts = path.parts
    if not parts or parts[0] != "models":
        return None
    return str(models_root.joinpath(*parts[1:]))


def _rebase_runtime_model_paths(
    payload: MutableMapping[str, Any], models_dir: str
) -> None:
    """Ensure runtime model_path values follow OFFLINE_RAG_MODELS_DIR.

    ``dense.model_path`` / ``reranker.model.model_path`` often come from YAML as
    relative ``models/...`` paths. Those must not keep resolving against the
    process CWD after MODELS_DIR rebases ``paths.*_artifacts``.
    """
    root = Path(models_dir)
    dense = payload.get("dense")
    if isinstance(dense, dict):
        rebased = _rebase_models_prefixed_path(dense.get("model_path"), root)
        if rebased is not None:
            dense["model_path"] = rebased

    reranker = payload.get("reranker")
    if isinstance(reranker, dict):
        model = reranker.get("model")
        if isinstance(model, dict):
            rebased = _rebase_models_prefixed_path(model.get("model_path"), root)
            if rebased is not None:
                model["model_path"] = rebased


def env_overrides(environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Translate OFFLINE_RAG_* environment variables into nested overrides."""
    env = environ if environ is not None else os.environ
    overrides: dict[str, Any] = {}

    data_dir = env.get(f"{ENV_PREFIX}DATA_DIR")
    if data_dir:
        _apply_data_dir(overrides, data_dir)

    models_dir = env.get(f"{ENV_PREFIX}MODELS_DIR")
    if models_dir:
        _apply_models_dir(overrides, models_dir)

    for suffix, path in _ENV_FIELD_MAP.items():
        key = f"{ENV_PREFIX}{suffix}"
        if key not in env:
            continue
        _set_path(overrides, path, _parse_env_value(env[key]))
    return overrides


def _reject_legacy_sparse_config(payload: Mapping[str, Any]) -> None:
    """Fail closed on renamed sparse: config (no silent alias)."""
    if "sparse" not in payload:
        return
    if "lexical" in payload:
        raise ConfigError(
            'Configuration keys "sparse" and "lexical" must not both be present. '
            'Remove "sparse:" and keep only "lexical:".'
        )
    raise ConfigError(
        'Configuration key "sparse" has been renamed to "lexical".\n'
        "Replace:\n\n"
        "  sparse:\n\n"
        "with:\n\n"
        "  lexical:"
    )


def load_settings(
    *,
    yaml_paths: Sequence[Path | str] | None = None,
    environ: Mapping[str, str] | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> AppSettings:
    """Load and validate settings using documented precedence."""
    env = environ if environ is not None else os.environ
    payload: dict[str, Any] = AppSettings().model_dump(mode="python")

    if yaml_paths is None:
        configured = env.get(f"{ENV_PREFIX}CONFIG")
        paths: list[Path | str] = [Path(configured)] if configured else []
    else:
        paths = list(yaml_paths)

    for yaml_path in paths:
        overlay = _load_yaml_file(Path(yaml_path))
        _reject_legacy_sparse_config(overlay)
        payload = _deep_merge(payload, overlay)

    # Rebase durable paths under DATA_DIR before reading the Seneca product
    # overlay so YAML < product < env uses the effective settings directory.
    data_dir = env.get(f"{ENV_PREFIX}DATA_DIR")
    if data_dir:
        _apply_data_dir(payload, data_dir)

    deployment = payload.get("deployment")
    deployment_profile = (
        str(deployment.get("profile", "")) if isinstance(deployment, Mapping) else ""
    )
    if DEPLOYMENT_PROFILE_ENV in env:
        deployment_profile = env[DEPLOYMENT_PROFILE_ENV].strip()
    override_deployment = (overrides or {}).get("deployment")
    if isinstance(override_deployment, Mapping) and "profile" in override_deployment:
        deployment_profile = str(override_deployment["profile"]).strip()

    # Seneca product overlays sit between YAML and environment authority.
    # Resolve effective strict_offline (YAML then env) before validating the
    # product endpoint so tampered public endpoints fail closed under policy.
    from offline_rag.app.authoring_product_settings import (
        authoring_overlay_from_product_settings,
        authoring_settings_mode,
    )
    from offline_rag.app.compute_product_settings import (
        compute_overlay_from_product_settings,
    )
    from offline_rag.app.product_settings import (
        generation_overlay_from_product_settings,
        generation_settings_mode,
        resolve_product_settings_dir,
    )

    try:
        generation_mode = generation_settings_mode(
            env, deployment_profile=deployment_profile
        )
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    try:
        authoring_mode = authoring_settings_mode(
            env, deployment_profile=deployment_profile
        )
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc

    strict_offline = bool(
        (payload.get("project") or {}).get("strict_offline", True)
        if isinstance(payload.get("project"), dict)
        else True
    )
    env_strict = env.get(f"{ENV_PREFIX}STRICT_OFFLINE")
    if env_strict is not None:
        parsed_strict = _parse_env_value(env_strict)
        if isinstance(parsed_strict, bool):
            strict_offline = parsed_strict

    if deployment_profile == PORTFOLIO_OPENROUTER_PROFILE:
        # The profile overlay is applied last. This early effective policy is
        # only used so lower-priority saved Settings values cannot reject or
        # prevent the authoritative profile from loading.
        strict_offline = False

    env_payload = env_overrides(env)
    _coerce_list_env_fields(env_payload)
    _reject_legacy_sparse_config(env_payload)
    if generation_mode == "user":
        # Environment generation values seed first-run settings. A persisted
        # product selection then owns generation fields on subsequent starts.
        environment_generation = env_payload.pop("generation", None)
        if isinstance(environment_generation, dict):
            payload = _deep_merge(payload, {"generation": environment_generation})

    if authoring_mode == "user":
        # Editable authoring environment fields seed first-run config. The
        # product overlay later takes precedence after a save. Provider,
        # adapter, and generation parameters outside the Settings UI remain
        # operator-owned environment overrides.
        environment_authoring = env_payload.get("authoring")
        if isinstance(environment_authoring, dict):
            authoring_bootstrap = {
                field: environment_authoring.pop(field)
                for field in tuple(environment_authoring)
                if field in _AUTHORING_PRODUCT_SETTING_FIELDS
            }
            if not environment_authoring:
                env_payload.pop("authoring", None)
            if authoring_bootstrap:
                payload = _deep_merge(payload, {"authoring": authoring_bootstrap})

    product_dir = resolve_product_settings_dir(payload, environ=env)
    try:
        product_overlay = generation_overlay_from_product_settings(
            product_dir, strict_offline=strict_offline
        )
    except ValueError as exc:
        raise ConfigError(f"invalid Seneca product settings: {exc}") from exc
    if product_overlay:
        payload = _deep_merge(payload, product_overlay)

    try:
        authoring_overlay = authoring_overlay_from_product_settings(
            product_dir, strict_offline=strict_offline
        )
    except ValueError as exc:
        raise ConfigError(f"invalid Seneca authoring product settings: {exc}") from exc
    if authoring_overlay:
        payload = _deep_merge(payload, authoring_overlay)

    try:
        compute_overlay = compute_overlay_from_product_settings(product_dir)
    except ValueError as exc:
        raise ConfigError(f"invalid Seneca compute product settings: {exc}") from exc
    if compute_overlay:
        payload = _deep_merge(payload, compute_overlay)

    payload = _deep_merge(payload, env_payload)
    models_dir = env.get(f"{ENV_PREFIX}MODELS_DIR")
    if models_dir:
        # After YAML+env path roots merge: rebase conventional models/... model_path
        # values so runtime resolvers honor MODELS_DIR. Explicit overrides still win.
        _rebase_runtime_model_paths(payload, models_dir)
    if overrides:
        override_payload = dict(overrides)
        _reject_legacy_sparse_config(override_payload)
        payload = _deep_merge(payload, override_payload)

    try:
        apply_deployment_profile_overlay(payload, environ=env)
    except DeploymentProfileError as exc:
        raise ConfigError(str(exc)) from exc

    try:
        settings = AppSettings.model_validate(payload)
    except ValidationError as exc:
        raise ConfigError(f"invalid configuration: {exc}") from exc

    if isinstance(overrides, Mapping):
        generation_overrides = overrides.get("generation")
        if isinstance(generation_overrides, Mapping):
            settings._explicit_generation_override_fields = frozenset(
                _GENERATION_OVERRIDE_LOCK_MAP[field]
                for field in generation_overrides
                if field in _GENERATION_OVERRIDE_LOCK_MAP
            )
        authoring_overrides = overrides.get("authoring")
        if isinstance(authoring_overrides, Mapping):
            settings._explicit_authoring_override_fields = frozenset(
                field
                for field in authoring_overrides
                if field in _AUTHORING_OVERRIDE_LOCK_MAP
            )
    return settings


def experiment_config_from_settings(settings: AppSettings) -> ExperimentConfig | None:
    """Build a domain ExperimentConfig when an experiment section is present."""
    if settings.experiment is None:
        return None
    canonical = settings.to_canonical_dict()
    config_hash = canonical_config_hash(canonical)
    return ExperimentConfig(
        experiment_id=config_hash,
        name=settings.experiment.name,
        config_hash=config_hash,
        parameters={
            "dense": canonical["dense"],
            "lexical": canonical["lexical"],
            "fusion": canonical["fusion"],
            "retrieval_quality": canonical["retrieval_quality"],
            "reranker": canonical["reranker"],
            "context": canonical["context"],
            "retrieval_recovery": canonical["retrieval_recovery"],
            "abstention": canonical["abstention"],
            "generation": {
                "enabled": canonical["generation"]["enabled"],
                "model": canonical["generation"]["model"],
                "temperature": canonical["generation"]["temperature"],
            },
        },
    )


def load_dotenv(
    path: Path | None = None, *, environ: MutableMapping[str, str] | None = None
) -> Path | None:
    """Load KEY=VALUE pairs from a local ``.env`` into the process environment.

    Existing environment variables win (are not overwritten). Returns the path
    loaded, or ``None`` when the file is absent.
    """
    env_path = Path(path) if path is not None else Path.cwd() / ".env"
    if not env_path.is_file():
        return None
    target: MutableMapping[str, str] = environ if environ is not None else os.environ
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key or key in target:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        target[key] = value
    return env_path


__all__ = [
    "ConfigError",
    "env_overrides",
    "experiment_config_from_settings",
    "load_dotenv",
    "load_settings",
]
