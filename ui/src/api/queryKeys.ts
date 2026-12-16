export const queryKeys = {
  healthReady: ["health", "ready"] as const,
  capabilities: ["capabilities"] as const,
  generationSettings: ["settings", "generation"] as const,
  authoringSettings: ["settings", "authoring"] as const,
  computeSettings: ["settings", "compute"] as const,
  workspaces: ["workspaces"] as const,
  workspace: (workspaceId: string) => ["workspace", workspaceId] as const,
  workspaceSources: (workspaceId: string) =>
    ["workspace", workspaceId, "sources"] as const,
  workspaceKnowledge: (workspaceId: string) => ["workspace-knowledge", workspaceId] as const,
  operation: (operationId: string) => ["operation", operationId] as const,
  sourceVersionContent: (params: {
    workspaceId: string;
    sourceId: string;
    version: number;
    workspaceRevision: number;
  }) =>
    [
      "source-version-content",
      params.workspaceId,
      params.sourceId,
      params.version,
      params.workspaceRevision,
    ] as const,
  sourceSemanticProfile: (params: {
    workspaceId: string;
    sourceId: string;
    snapshotId: string;
  }) =>
    [
      "source-semantic-profile",
      params.workspaceId,
      params.sourceId,
      params.snapshotId,
    ] as const,
  sourceInspection: (params: {
    workspaceId: string;
    sourceId: string;
    snapshotId: string;
    workspaceRevision: number;
  }) =>
    [
      "source-inspection",
      params.workspaceId,
      params.sourceId,
      params.snapshotId,
      params.workspaceRevision,
    ] as const,
};
