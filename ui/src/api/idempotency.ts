/** One opaque key represents one user intent (S16-D14). */
export function createIdempotencyKey(): string {
  const webCrypto = globalThis.crypto;

  if (typeof webCrypto.randomUUID === "function") {
    return webCrypto.randomUUID();
  }

  const bytes = webCrypto.getRandomValues(new Uint8Array(16));

  // RFC 4122 / UUID v4 version and variant bits.
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;

  const hex = Array.from(
    bytes,
    (byte) => byte.toString(16).padStart(2, "0"),
  ).join("");

  return [
    hex.slice(0, 8),
    hex.slice(8, 12),
    hex.slice(12, 16),
    hex.slice(16, 20),
    hex.slice(20),
  ].join("-");
}

/**
 * Holds an idempotency key bound to a canonical client-request fingerprint.
 *
 * - Same fingerprint after transport ambiguity → reuse key
 * - Changed fingerprint → new key
 * - Terminal backend success/failure → reset for the next user action
 * - Network ambiguity → keep current key + fingerprint
 */
export class IntentHandle {
  private key: string;
  private boundFingerprint: string | null;

  constructor(key: string = createIdempotencyKey()) {
    this.key = key;
    this.boundFingerprint = null;
  }

  static newIntent(): IntentHandle {
    return new IntentHandle();
  }

  /** Current key (may be unbound until prepare). Prefer prepare(). */
  get currentKey(): string {
    return this.key;
  }

  get fingerprint(): string | null {
    return this.boundFingerprint;
  }

  /**
   * Bind or reuse a key for the canonical request fingerprint about to be sent.
   */
  prepare(fingerprint: string): string {
    if (this.boundFingerprint === null) {
      this.boundFingerprint = fingerprint;
      return this.key;
    }
    if (this.boundFingerprint === fingerprint) {
      return this.key;
    }
    this.key = createIdempotencyKey();
    this.boundFingerprint = fingerprint;
    return this.key;
  }

  /** Terminal success or terminal backend failure → next action is a new intent. */
  reset(): void {
    this.key = createIdempotencyKey();
    this.boundFingerprint = null;
  }
}

export function fingerprintCreateWorkspace(
  title: string,
  description: string,
): string {
  return JSON.stringify({
    op: "create_workspace",
    title,
    description,
  });
}

export function fingerprintPatchWorkspace(params: {
  workspaceId: string;
  revision: number;
  title: string;
  description: string;
}): string {
  return JSON.stringify({
    op: "patch_workspace",
    workspace_id: params.workspaceId,
    expected_revision: params.revision,
    title: params.title,
    description: params.description,
  });
}

export function fingerprintDeleteWorkspace(params: {
  workspaceId: string;
  revision: number;
}): string {
  return JSON.stringify({
    op: "delete_workspace",
    workspace_id: params.workspaceId,
    expected_revision: params.revision,
  });
}

export type FileIdentity = {
  name: string;
  size: number;
  lastModified: number;
  type: string;
};

export function fileIdentity(file: File): FileIdentity {
  return {
    name: file.name,
    size: file.size,
    lastModified: file.lastModified,
    type: file.type,
  };
}

export function fingerprintAddSources(params: {
  workspaceId: string;
  revision: number;
  files: File[];
  nativeStructureCapturePolicy?: "disabled" | "fresh_pdf_conversion";
}): string {
  const fingerprint: Record<string, unknown> = {
    op: "add_sources",
    workspace_id: params.workspaceId,
    expected_revision: params.revision,
    files: params.files.map(fileIdentity),
  };
  if (params.nativeStructureCapturePolicy === "fresh_pdf_conversion") {
    fingerprint.native_structure_capture_policy =
      params.nativeStructureCapturePolicy;
  }
  return JSON.stringify(fingerprint);
}

export function fingerprintRenameSource(params: {
  workspaceId: string;
  sourceId: string;
  revision: number;
  displayName: string;
}): string {
  return JSON.stringify({
    op: "rename_source",
    workspace_id: params.workspaceId,
    source_id: params.sourceId,
    expected_revision: params.revision,
    display_name: params.displayName,
  });
}

export function fingerprintReplaceSource(params: {
  workspaceId: string;
  sourceId: string;
  revision: number;
  file: File;
  nativeStructureCapturePolicy?: "disabled" | "fresh_pdf_conversion";
}): string {
  const fingerprint: Record<string, unknown> = {
    op: "replace_source",
    workspace_id: params.workspaceId,
    source_id: params.sourceId,
    expected_revision: params.revision,
    file: fileIdentity(params.file),
  };
  if (params.nativeStructureCapturePolicy === "fresh_pdf_conversion") {
    fingerprint.native_structure_capture_policy =
      params.nativeStructureCapturePolicy;
  }
  return JSON.stringify(fingerprint);
}

export function fingerprintRemoveSource(params: {
  workspaceId: string;
  sourceId: string;
  revision: number;
}): string {
  return JSON.stringify({
    op: "remove_source",
    workspace_id: params.workspaceId,
    source_id: params.sourceId,
    expected_revision: params.revision,
  });
}
