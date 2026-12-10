"""Product application boundary (Slice 15).

Public names remain available for existing adapters. They are resolved lazily
so a review-only installation does not import scientist ingestion or retrieval
dependencies merely by importing an application error or runtime type.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORT_MODULES = {
    "ERROR_CATALOG": "errors",
    "PRODUCT_MODE_GROUNDED_V1": "snapshot",
    "AppError": "errors",
    "ApplicationRuntime": "runtime",
    "CanonicalSnapshotManifest": "snapshot",
    "ConstructionCounters": "runtime",
    "CorpusMutationLease": "leases",
    "CorpusReadSnapshot": "snapshot",
    "ErrorCode": "errors",
    "ErrorResponse": "errors",
    "IngestCapacityGate": "ingest_capacity",
    "ProcessResources": "runtime",
    "ProductIngestHooks": "ingest_hooks",
    "ProductIngestResult": "ingest",
    "ProductPublicationRegistry": "publication",
    "ResourceFactories": "runtime",
    "RuntimeState": "runtime",
    "SafeErrorDetails": "errors",
    "ValidationFieldDetail": "errors",
    "app_error_from_validation_errors": "validation",
    "compute_snapshot_id": "snapshot",
    "corpus_lease_path": "leases",
    "default_resource_factories": "runtime",
    "ensure_data_directories": "paths",
    "error_response_from_app_error": "errors",
    "http_status_for": "errors",
    "project_validation_errors": "validation",
    "recover_abandoned_candidates": "candidate_recovery",
    "required_data_directories": "paths",
    "retryable_for": "errors",
    "run_product_replace_ingest": "ingest",
    "sanitize_error_details": "errors",
    "validate_global_startup_requirements": "startup_validation",
    "validate_product_corpus_name": "corpus",
}

__all__ = [
    "ERROR_CATALOG",
    "PRODUCT_MODE_GROUNDED_V1",
    "AppError",
    "ApplicationRuntime",
    "CanonicalSnapshotManifest",
    "ConstructionCounters",
    "CorpusMutationLease",
    "CorpusReadSnapshot",
    "ErrorCode",
    "ErrorResponse",
    "IngestCapacityGate",
    "ProcessResources",
    "ProductIngestHooks",
    "ProductIngestResult",
    "ProductPublicationRegistry",
    "ResourceFactories",
    "RuntimeState",
    "SafeErrorDetails",
    "ValidationFieldDetail",
    "app_error_from_validation_errors",
    "compute_snapshot_id",
    "corpus_lease_path",
    "default_resource_factories",
    "ensure_data_directories",
    "error_response_from_app_error",
    "http_status_for",
    "project_validation_errors",
    "recover_abandoned_candidates",
    "required_data_directories",
    "retryable_for",
    "run_product_replace_ingest",
    "sanitize_error_details",
    "validate_global_startup_requirements",
    "validate_product_corpus_name",
]


def __getattr__(name: str) -> Any:
    """Load an application export only when a caller requests it."""
    module_name = _EXPORT_MODULES.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(f"{__name__}.{module_name}")
    value = getattr(module, name)
    globals()[name] = value
    return value
