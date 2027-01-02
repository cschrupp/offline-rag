export type WorkspaceStatus = "active" | "empty" | "tombstoned";
export type NativeStructureCapturePolicy =
  | "disabled"
  | "fresh_pdf_conversion";

export type Workspace = {
  workspace_id: string;
  title: string;
  description: string;
  revision: number;
  status: WorkspaceStatus;
  current_snapshot_id: string | null;
  source_count: number;
  created_at: string;
  updated_at: string;
};

export type Source = {
  non_searchable_reason?: "ocr_required" | null;
  source_id: string;
  version: number;
  display_name: string;
  content_type: string;
  byte_size: number;
  content_hash: string;
  document_id: string | null;
  created_at: string;
  active_from_revision: number;
  active_from_snapshot_id: string | null;
};

export type SourceListResponse = {
  workspace_id: string;
  revision: number;
  sources: Source[];
};

export type WorkspaceQueryObservedCandidate = {
  chunk_id: string;
  document_id: string;
  rank: number;
  score: number;
  parent_chunk_id: string | null;
  section_path: string[];
  page_start: number | null;
  page_end: number | null;
  dense_rank: number | null;
  dense_score: number | null;
  lexical_rank: number | null;
  lexical_score: number | null;
  selection_reason:
    | "direct"
    | "section_nomination"
    | "direct_refill"
    | "original_retained"
    | null;
};

export type WorkspaceQueryEvidenceObservation = {
  evidence_unit_id: string;
  source_chunk_id: string;
  document_id: string;
  kind: "parent" | "child";
  section_path: string[];
  page_start: number | null;
  page_end: number | null;
  clipped: boolean;
  token_count: number;
};

export type WorkspaceQueryRetrievalAttempt = {
  attempt_id: string;
  role: "initial" | "recovery";
  retrieval_question_sha256: string;
  dense_candidates: WorkspaceQueryObservedCandidate[];
  lexical_candidates: WorkspaceQueryObservedCandidate[];
  fused_candidates: WorkspaceQueryObservedCandidate[];
  reranker_input: WorkspaceQueryObservedCandidate[];
  original_retained_candidates: WorkspaceQueryObservedCandidate[];
  nominated_candidates: WorkspaceQueryObservedCandidate[];
  displaced_candidates: WorkspaceQueryObservedCandidate[];
  reranked_candidates: Array<{
    chunk_id: string;
    rank: number;
    score: number;
  }>;
  reranker_survivors: string[];
  contextual_metadata_token_counts: Record<string, number>;
  effective_fusion_config_hash: string | null;
  effective_reranker_config_hash: string | null;
  complementary_evidence?: {
    policy: string;
    source_document_ids: string[];
    direct_chunk_ids: string[];
    nominations: Array<{
      chunk_id: string;
      document_id: string;
      local_rank: number;
      dense_rank: number | null;
      lexical_rank: number | null;
      outcome: "direct_overlap" | "assembled" | "nonfit" | "direct_budget_stop";
    }>;
    direct_tokens: number;
    total_tokens: number;
    token_limit: number;
    acquisition_ms: number;
  } | null;
  assembled_evidence: WorkspaceQueryEvidenceObservation[];
  context_latency_ms: number | null;
  rewrite_latency_ms: number | null;
  generation_latency_ms: number | null;
  generation_status: string | null;
  abstention_reason: string | null;
  failure_stage: string | null;
  failure_class: string | null;
  observation_truncated: boolean;
  stage_latency_ms: Record<string, number>;
};

export type WorkspaceQueryDiagnosticsSource = {
  source_id: string;
  source_version: number;
  document_id: string | null;
  display_name: string;
  selected_for_query: boolean;
  parent_chunk_count: number | null;
  child_chunk_count: number | null;
};

export type WorkspaceQueryEffectiveConfiguration = {
  dense_query_strategy: string;
  dense_query_contract: string;
  dense_model: string;
  dense_depth: number;
  lexical_depth: number;
  fusion_method: string;
  fusion_contract: string;
  rrf_k: number;
  fused_candidate_limit: number;
  reranker_model: string;
  reranker_revision: string;
  reranker_input_contract: string;
  reranker_input_limit: number;
  reranker_output_limit: number;
  reranker_sequence_limit: number;
  context_anchor_limit: number;
  context_token_limit: number;
  recovery_enabled: boolean;
  recovery_strategy: string | null;
  candidate_nomination_enabled: boolean;
  candidate_depth: number | null;
  nomination_policy_id: string | null;
  contextual_reranking_enabled: boolean;
  contextual_metadata_max_tokens: number;
  contextual_input_contract: string;
  complementary_policy_id?: string | null;
  treatment_config_sha256: string;
};

export type WorkspaceQueryConditionalRecovery = {
  trigger: string;
  strategy: "r1" | "r2";
  rewrite_calls: number;
  rewriter_provider_submission_count: number;
  rewrite_latency_ms: number | null;
  retrieval_attempts: number;
  additional_generation_submissions: number;
  attempt_id: string | null;
  rewritten_query: string | null;
  rewritten_query_sha256: string | null;
  skip_reason: string | null;
  outcome: string | null;
  failure_stage: string | null;
  failure_class: string | null;
  rewriter_provider: string | null;
  rewriter_model: string | null;
  rewriter_config_hash: string | null;
  provider_http_status: number | null;
  generation_attempts: Array<{
    attempt: number;
    outcome: "completed" | "provider_error";
    failure_class: string | null;
    http_status: number | null;
    error_type: string | null;
    error_code: string | null;
    safe_detail: string | null;
    prompt_tokens: number | null;
    completion_tokens: number | null;
    finish_reason: string | null;
    latency_ms: number;
  }>;
};

export type WorkspaceQueryDiagnostics = {
  schema_version: "workspace-query-diagnostics-v1";
  workspace_id: string;
  trace_id: string;
  workspace_revision: number;
  snapshot_id: string;
  product_mode_id: string;
  created_at: string;
  query_sha256: string;
  query_char_count: number;
  source_scope: {
    workspace_id: string;
    workspace_revision: number;
    mode: "all_active" | "selected";
    source_ids: string[];
    document_ids: string[];
  };
  identity: {
    corpus_id: string;
    chunk_set_id: string;
    dense_index_id: string;
    lexical_index_id: string;
    fusion_config_hash: string;
    reranker_config_hash: string;
    context_config_hash: string;
    generation_config_hash: string;
  };
  status: string | null;
  error_code: string | null;
  failure: {
    stage: string;
    failure_class: string;
    exception_type: string;
    causal_exception_types: string[];
    cuda_related: boolean;
    cuda_failure_class: string | null;
  } | null;
  diagnostics_available: boolean;
  missing_reason: "observation_not_retained" | "capture_unavailable" | null;
  effective_configuration: WorkspaceQueryEffectiveConfiguration | null;
  sources: WorkspaceQueryDiagnosticsSource[];
  sources_omitted: number;
  indexed_parent_chunk_count: number | null;
  indexed_child_chunk_count: number | null;
  attempts: WorkspaceQueryRetrievalAttempt[];
  conditional_recovery: WorkspaceQueryConditionalRecovery | null;
  citation_evidence_unit_ids: string[];
  citation_document_ids: string[];
  citation_chunk_ids: string[];
  citation_count: number;
  generation: {
    provider: string | null;
    model: string | null;
    output_contract_id: string | null;
    prompt_tokens: number | null;
    completion_tokens: number | null;
    total_tokens: number | null;
    max_output_tokens: number | null;
    finish_reason: string | null;
    answer_generation_dispatch_count: number;
    rewriter_dispatch_count: number;
    total_latency_ms: number | null;
  } | null;
};

export type SourceNavigationSection = {
  section_id: string;
  label: string;
  section_number: string | null;
  origin: "pdf_outline" | "parsed_heading" | "native_heading";
  source_observation_ids: string[];
  parent_section_id: string | null;
  parent_status: "root" | "resolved" | "ambiguous" | "unresolved";
  parent_basis:
    | "root"
    | "authored_outline"
    | "section_number"
    | "native_structure"
    | "unresolved";
  child_section_ids: string[];
  physical_page_number: number | null;
  printed_page_label: string | null;
  heading_block_id: string | null;
  heading_binding_status:
    | "unique_exact"
    | "ambiguous"
    | "conflicting"
    | "unmatched"
    | "not_applicable";
  observed_parsed_section_path: string[] | null;
  direct_block_ids: string[];
  descendant_block_ids: string[];
  direct_coverage_status: "reconciled" | "partial" | "ambiguous" | "unavailable";
  descendant_coverage_status:
    | "reconciled"
    | "partial"
    | "ambiguous"
    | "unavailable";
  parser_path_conflict_block_ids: string[];
  conflict_observation_ids: string[];
};

export type SourceNativeNavigationProjection = {
  schema_version: "source-native-navigation-projection-v2";
  projection_id: string;
  implementation: string;
  source_binding: {
    workspace_id: string;
    workspace_revision: number;
    snapshot_id: string;
    source_id: string;
    source_version: number;
    source: {
      document_id: string;
      source_sha256: string;
      parsed_artifact_id: string;
      parsed_sha256: string;
      parse_config_hash: string;
      parser_name: string;
      parser_version: string;
    };
    native_structure_sidecar_id: string | null;
    native_structure_sidecar_sha256: string | null;
  };
  page_count: number;
  outline_status: "present" | "absent" | "unavailable";
  availability: "available" | "partial" | "unavailable";
  heading_observation_status: "complete" | "partial" | "unavailable";
  hierarchy_status: "resolved" | "partial" | "unavailable";
  block_coverage_status: "established" | "partial" | "unavailable";
  completeness_basis: "bound_source_observations";
  expected_heading_block_count: number;
  represented_heading_block_ids: string[];
  omitted_heading_block_ids: string[];
  outline_observations: Array<{
    observation_id: string;
    ordinal: number;
    level: number;
    authored_label: string;
    authored_original_label: string | null;
    authored_marker: string | null;
    parent_observation_id: string | null;
    physical_page_number: number | null;
    destination_status: "resolved" | "missing" | "invalid";
    destination_kind: string | null;
    destination_x: number | null;
    destination_y: number | null;
    section_number: string | null;
    heading_binding_status:
      | "unique_exact"
      | "ambiguous_exact"
      | "number_conflict"
      | "exact_other_page"
      | "unmatched"
      | "page_only"
      | "invalid_destination"
      | "missing_destination";
    heading_block_id: string | null;
    section_id: string;
  }>;
  sections: SourceNavigationSection[];
  limitations: string[];
};

export type SourceNativeTerminologyProjection = {
  schema_version: "source-native-terminology-projection-v2";
  projection_id: string;
  source_binding: SourceNativeNavigationProjection["source_binding"];
  native_structure_status: "available" | "unavailable" | "invalid";
  native_structure_sidecar_id: string | null;
  native_structure_sidecar_sha256: string | null;
  dictionary_detection_status:
    | "candidate_header_scan_complete"
    | "native_structure_unavailable";
  native_table_count_inspected: number;
  dictionary_candidate_count: number;
  dictionary_unresolved_count: number;
  dictionary_records: Array<{
    record_id: string;
    navigation_projection_id: string | null;
    section_scope_status: "inherited" | "ambiguous" | "unavailable";
    inherited_section_ids: string[];
    dictionary_kind:
      | "acronym_dictionary"
      | "mnemonic_dictionary"
      | "curve_dictionary"
      | "identifier_dictionary";
    table_ref: string;
    row_index: number | null;
    physical_pages: number[];
    parsed_section_path: string[] | null;
    section_heading_evidence: Array<Record<string, unknown>>;
    identifier_header: string | null;
    description_header: string | null;
    mode_header: string | null;
    observed_identifier: string | null;
    source_description: string | null;
    explicit_row_mode: string | null;
    applicability_status: "explicit" | "unknown" | "ambiguous";
    support_state: "parser_observed_candidate" | "unresolved";
    table_block_binding_status:
      | "exact_block_bound"
      | "ambiguous"
      | "unmapped";
    cell_association_status: "available" | "unavailable" | "ambiguous";
    flattened_text_correspondence: "exact" | "ambiguous" | "unmapped";
    cell_locators: Record<
      string,
      {
        native_structure_sidecar_id: string;
        table_ref: string;
        cell_ref: string;
        row_start: number | null;
        // Native table coordinates are optional when the parser omitted them.
        row_end: number | null;
        column_start: number | null;
        column_end: number | null;
        row_span: number | null;
        column_span: number | null;
        native_text: string;
        physical_pages: number[];
        bbox: Record<string, unknown> | null;
        source_block_id: string | null;
        block_binding_status:
          | "exact_block_bound"
          | "ambiguous"
          | "unmapped";
        literal_span_status: "exact" | "ambiguous" | "unmapped";
        literal_span_locators: Array<Record<string, unknown>>;
        cell_position_status: "available" | "unavailable" | "invalid";
        cell_position_issue: string | null;
      }
    >;
    continuation_candidates: Array<Record<string, unknown>>;
    unresolved_reason: string | null;
  }>;
  logical_dictionary_continuations: Array<{
    continuation_id: string;
    review_record_sha256: string;
    source_sha256: string;
    native_structure_sidecar_id: string;
    earlier_table_ref: string;
    later_table_ref: string;
    earlier_physical_pages: number[];
    later_physical_pages: number[];
    status: "source_confirmed";
  }>;
  parsed_blocks_scanned_for_abbreviations: number;
  abbreviation_candidates: Array<{
    occurrence_id: string;
    observed_spelling: string;
    normalized_lookup_label: string;
    candidate_expansion: string;
    occurrence_locator: Record<string, unknown>;
    expansion_locator: Record<string, unknown>;
    contextual_section_path: string[];
    derivation: "schwartz_hearst_candidate";
    support_state: "candidate_not_reviewed";
  }>;
  limitations: string[];
};

export type SourceNativeInspection = {
  schema_version: "source-native-inspection-v2" | "source-native-inspection-v3";
  inspection_id: string;
  inspection_companion_id?: string | null;
  inspection_companion_status?:
    | "available"
    | "unavailable"
    | "invalid"
    | "conflict";
  navigation: SourceNativeNavigationProjection;
  terminology: SourceNativeTerminologyProjection;
};

export type OperationStatus =
  | "pending"
  | "preparing"
  | "running"
  | "succeeded"
  | "failed"
  | "interrupted";

export type ProgressStage =
  | "preparing"
  | "processing"
  | "building_indexes"
  | "proposing"
  | "pooling"
  | "prelabeling"
  | "publishing"
  | "finalizing"
  | "ready";

export type OperationKind =
  | "workspace_create"
  | "workspace_metadata_patch"
  | "workspace_context_republish"
  | "workspace_delete"
  | "source_add"
  | "source_remove"
  | "source_replace"
  | "source_metadata_patch"
  | "empty_transition"
  | "gold_lab_baseline_bootstrap";

export type OperationError = {
  code: string;
  message: string;
  retryable: boolean;
  details?: Record<string, unknown> | null;
};

export type OperationProgressStep =
  | "parsing_documents"
  | "chunking_documents"
  | "embedding_chunks"
  | "materializing_dense_index"
  | "analyzing_lexical_chunks"
  | "materializing_lexical_index"
  | "proposing_questions"
  | "pooling_cases"
  | "prelabeling_candidates"
  | "publishing"
  | "finalizing"
  | string;

export type OperationProgressUnit =
  | "documents"
  | "chunks"
  | "questions"
  | "cases"
  | "candidates"
  | "model_calls"
  | string;

export type OperationProgressTelemetry = {
  step: OperationProgressStep;
  current: number;
  total: number | null;
  unit: OperationProgressUnit;
  started_at: string;
};

export type OperationWorklistPhase =
  | "pending"
  | "parsing"
  | "parsed"
  | "chunking"
  | "chunked"
  | "indexing"
  | "indexed"
  | "removed"
  | "failed"
  | "requires_ocr";

export type OperationWorklistDocument = {
  document_id: string;
  display_name: string;
  phase: OperationWorklistPhase;
  child_chunk_count?: number | null;
  embeddings_generated?: number | null;
  embeddings_reused?: number | null;
};

export type OperationWorklist = {
  total_document_count: number;
  pending_count: number;
  completed_count?: number | null;
  remaining_count?: number | null;
  documents: OperationWorklistDocument[];
  active_documents: OperationWorklistDocument[];
};

export type OperationDenseExecution = {
  device?: string | null;
  dtype?: string | null;
  batch_size?: number | null;
  configured_batch_size?: number | null;
  attention_backend?: string | null;
  embedding_dimension?: number | null;
  profile_id?: string | null;
  representation_id?: string | null;
  backend?: string | null;
  provider?: string | null;
  resolved_precision?: string | null;
};

export type OperationStageDurations = {
  parsing_ms?: number | null;
  chunking_ms?: number | null;
  dense_generation_ms?: number | null;
  dense_materialization_ms?: number | null;
  lexical_ms?: number | null;
  publication_ms?: number | null;
  finalization_ms?: number | null;
  total_ms?: number | null;
};

export type OperationLexicalFacts = {
  searchable_units_contract?: string | null;
  chunk_set_child_count?: number | null;
  zero_term_excluded_count?: number | null;
  eligible_child_count?: number | null;
  indexed_child_count?: number | null;
};

export type OperationMetrics = {
  requested_document_count?: number | null;
  pre_active_source_count?: number | null;
  post_active_source_count?: number | null;
  uploaded_raw_bytes?: number | null;
  parsed_searchable_document_count?: number | null;
  child_chunk_count?: number | null;
  oversized_unsplittable_count?: number | null;
  parsed_artifacts_generated?: number | null;
  parsed_artifacts_reused?: number | null;
  chunk_artifacts_generated?: number | null;
  chunk_artifacts_reused?: number | null;
  embeddings_generated?: number | null;
  embeddings_reused?: number | null;
  embeddings_failed?: number | null;
  dense_failure_classification?: string | null;
  dense_execution?: OperationDenseExecution | null;
  generated_chunks_per_sec?: number | null;
  model_input_tokens_per_sec?: number | null;
  stage_durations?: OperationStageDurations | null;
  lexical?: OperationLexicalFacts | null;
};

export type Operation = {
  operation_id: string;
  kind: OperationKind | string;
  workspace_id: string;
  expected_revision: number | null;
  status: OperationStatus | string;
  progress_stage: ProgressStage | string | null;
  progress?: OperationProgressTelemetry | null;
  metrics?: OperationMetrics | null;
  worklist?: OperationWorklist | null;
  created_at: string;
  updated_at: string;
  result: Record<string, unknown> | null;
  error: OperationError | null;
};

export type HealthReady = {
  status: string;
};

export type Capabilities = {
  source_prioritization?: boolean;
  product: {
    name: string;
    descriptor: string;
  };
  transport_limits?: {
    max_files_per_upload_request: number;
    max_bytes_per_uploaded_file: number;
    max_bytes_per_upload_request: number;
  };
  workspace_capacity?: {
    max_active_sources: number | null;
    max_searchable_child_chunks: number | null;
    max_active_source_bytes?: number | null;
  };
  large_pdf?: {
    policy_supported: boolean;
    policy_max_bytes: number;
    qualified_profile: string;
    reference_host_memory_bytes: number;
    reference_host_available_memory_bytes: number;
    runtime_eligible: boolean;
    effective_max_bytes: number;
    unavailable_reason: string | null;
  };
  /** Legacy projection: bytes are transport; max_active_sources is workspace or null. */
  source_limits: {
    max_active_sources: number | null;
    max_bytes_per_source: number;
    max_active_source_bytes: number;
  };
  generation: {
    enabled: boolean;
    provider: string;
    base_url: string;
    model: string;
    timeout_seconds: number;
  };
  authoring?: {
    enabled: boolean;
    provider: string;
    base_url: string;
    model: string | null;
    timeout_seconds: number;
    ready: boolean;
    reason_codes: string[];
    api_key_configured?: boolean;
  };
  embedding?: {
    model: string;
    configured_device: string;
    active_device: string | null;
    batch_size: number;
    cuda_available: boolean | null;
    torch_cuda_build: string | null;
    selection_reason: string | null;
  };
};

export type EmbeddingDevicePolicy = "auto" | "cpu" | "cuda";

export type ComputeSettingsSnapshot = {
  embedding_device: EmbeddingDevicePolicy;
};

export type ComputeSettingsLocks = {
  embedding_device: boolean;
};

export type ComputeRuntimeView = {
  active_device: string | null;
  cuda_available: boolean | null;
  torch_cuda_build: string | null;
  selection_reason: string | null;
  configured_device?: string | null;
  configured_precision?: string | null;
  resolved_device?: string | null;
  resolved_precision?: string | null;
  profile_id?: string | null;
  representation_id?: string | null;
  embedding_state?: string | null;
  backend?: string | null;
  provider?: string | null;
  model?: string | null;
  model_revision?: string | null;
  embedding_dimension?: number | null;
  failure_reason?: string | null;
};

export type ComputeAvailabilityEntry = {
  available: boolean;
  reason?: string | null;
};

export type ComputeAvailability = {
  auto: ComputeAvailabilityEntry;
  cpu: ComputeAvailabilityEntry;
  cuda: { available: boolean; reason: string | null };
};

export type ComputeSettingsState = {
  active: ComputeSettingsSnapshot;
  pending: ComputeSettingsSnapshot | null;
  restart_required: boolean;
  locks: ComputeSettingsLocks;
  runtime: ComputeRuntimeView;
  availability: ComputeAvailability;
};

export type GenerationSettingsSnapshot = {
  enabled: boolean;
  provider: string;
  base_url: string;
  model: string;
  timeout_seconds: number;
  api_key_configured: boolean;
};

export type GenerationSettingsLocks = {
  enabled: boolean;
  base_url: boolean;
  model: boolean;
  timeout_seconds: boolean;
  api_key: boolean;
};

export type GenerationSettingsState = {
  active: GenerationSettingsSnapshot;
  pending: GenerationSettingsSnapshot | null;
  restart_required: boolean;
  locks: GenerationSettingsLocks;
  strict_offline: boolean;
};

export type GenerationSettingsCandidate = {
  enabled: boolean;
  base_url: string;
  model: string;
  timeout_seconds: number;
  api_key_action: "keep" | "set" | "clear";
  api_key?: string | null;
};

export type GenerationProbeResult = {
  ok: boolean;
  reason?: string | null;
  available_models?: string[] | null;
};

export type AuthoringSettingsSnapshot = {
  enabled: boolean;
  provider: string;
  base_url: string;
  model: string | null;
  timeout_seconds: number;
  network_policy: string;
  api_key_configured: boolean;
};

export type AuthoringSettingsLocks = {
  enabled: boolean;
  base_url: boolean;
  model: boolean;
  timeout_seconds: boolean;
  api_key: boolean;
  network_policy: boolean;
};

export type AuthoringReadinessView = {
  ready: boolean;
  reason_codes: string[];
  enabled: boolean;
  endpoint_configured: boolean;
  endpoint_approved: boolean;
  model_configured: boolean;
  model_approved: boolean;
  network_policy_satisfied: boolean;
  api_key_configured: boolean;
};

export type AuthoringSettingsState = {
  active: AuthoringSettingsSnapshot;
  pending: AuthoringSettingsSnapshot | null;
  restart_required: boolean;
  locks: AuthoringSettingsLocks;
  strict_offline: boolean;
  readiness: AuthoringReadinessView;
};

export type AuthoringProbeResult = {
  ok: boolean;
  reason?: string | null;
  available_models?: string[] | null;
};

export type ErrorEnvelope = {
  error: {
    code: string;
    message: string;
  };
  retryable: boolean;
  trace_id?: string | null;
  details?: Record<string, unknown> | null;
};

export type WorkspaceCitationKind = "parent" | "child";

export type WorkspaceCitation = {
  evidence_unit_id: string;
  document_id: string;
  source_chunk_id: string;
  kind: WorkspaceCitationKind | string;
  section_path: string[];
  page_start: number | null;
  page_end: number | null;
  line_start: number | null;
  line_end: number | null;
  clipped: boolean;
  source_id: string;
  source_version: number;
  source_display_name: string;
  citation_ref: string;
  excerpt: string;
  excerpt_clipped: boolean;
};

export type AnswerBlock = {
  text: string;
  citation_refs: string[];
};

export type AbstentionReason =
  | "no_evidence"
  | "insufficient_support"
  | "conflicting_evidence"
  | "model_declined"
  | string;

export type WorkspaceQueryStatus =
  | "answered"
  | "insufficient_evidence"
  | "model_abstain";

export type WorkspaceQueryResponse = {
  workspace_id: string;
  workspace_revision: number;
  snapshot_id: string;
  product_mode_id: string;
  trace_id: string;
  status: WorkspaceQueryStatus | string;
  answer: string | null;
  citations: WorkspaceCitation[];
  answer_blocks: AnswerBlock[];
  abstention_reason: AbstentionReason | null;
};

export type ConversationTurnStatus =
  | WorkspaceQueryStatus
  | "clarification_required";

export type ConversationPriorTurn = {
  role: "user" | "assistant";
  text: string;
};

export type ConversationRecoveryDiagnostics = {
  source_count?: number;
  evidence_unit_count?: number;
  generator_invoked?: boolean;
  conditional_recovery?: {
    trigger?: "empty-context-v1" | "validated-insufficient-support-v1";
    strategy?: "r1" | "r2";
    rewrite_calls?: number;
    retrieval_attempts?: number;
    additional_generation_submissions?: number;
    skip_reason?: string;
    outcome?: string;
  };
};

export type RetrievedEvidenceLead = {
  evidence_unit_id: string;
  source_chunk_id: string;
  document_id: string;
  source_id: string;
  source_version: number;
  source_display_name: string;
  workspace_revision: number;
  page_start: number | null;
  page_end: number | null;
  line_start: number | null;
  line_end: number | null;
  section_path: string[];
  clipped: boolean;
  excerpt: string;
  excerpt_clipped: boolean;
};

/** POST /v1/workspaces/{id}/conversation/turn response (A2-D05). */
export type ConversationTurnResponse = {
  workspace_id: string;
  workspace_revision: number;
  snapshot_id: string;
  product_mode_id: string;
  conversation_trace_id: string;
  query_trace_id: string | null;
  status: ConversationTurnStatus | string;
  abstention_reason: AbstentionReason | null;
  question: string;
  retrieval_question: string | null;
  context_used: boolean;
  answer: string | null;
  citations: WorkspaceCitation[];
  answer_blocks: AnswerBlock[];
  recovery_diagnostics?: ConversationRecoveryDiagnostics;
  conditional_recovery?: ConversationRecoveryDiagnostics["conditional_recovery"];
  recovery_notice?: string;
  retrieved_leads?: RetrievedEvidenceLead[];
  memory_capture_status?: "captured" | "already_captured" | "paused" | "not_captured" | "unavailable";
  memory_recall?: boolean;
  memory_contributors?: {
    record_id: string;
    revision: number;
    origin: string;
    prior_publication: boolean;
  }[];
  /** Missing in historical session entries; absence means source-origin. */
  answer_origin?: "sources" | "conversation";
};

export type ConversationActionOperation =
  | "summarize_answer"
  | "simplify_answer"
  | "translate_answer"
  | "summarize_recent_conversation";

export type ConversationActionLanguage = "en" | "es";
