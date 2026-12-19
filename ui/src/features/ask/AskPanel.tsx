import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { Link } from "react-router-dom";
import type {
  ConversationActionLanguage,
  ConversationActionOperation,
  WorkspaceCitation,
} from "../../api/types";
import { AnswerMarkdown } from "../../components/AnswerMarkdown";
import { Button } from "../../components/Button";
import { TextArea } from "../../components/Field";
import { QuestionBankPanel } from "../training/QuestionBankPanel";
import {
  HIDDEN_REVEAL,
  type RevealMap,
  type TurnRevealState,
} from "../training/revealState";
import type { SavedTrainingPrompt } from "../training/trainingPrompts";
import { ClaimAnswer } from "./ClaimAnswer";
import {
  AbstentionRecovery,
  FailedTurnRecovery,
} from "./ConversationRecovery";
import { assistantPresentationText, technicalFailureMessage } from "./assistantPresentation";
import {
  buildConversationTimeline,
  snapshotBadge,
  sourceScopeLabel,
  type ConversationHistoryEntry,
  type IncompleteUserTurn,
} from "./conversationState";
import { ExportConversationMenu } from "./ExportConversationMenu";

const ANSWER_ACTION_MENU_ITEM_COUNT = 6;
const MEMORY_CAPTURE_COPY = {
  captured: "Saved to this workspace’s Knowledge.",
  already_captured: "This discussion is already in workspace Knowledge.",
  paused: "Knowledge memory is paused, so this answer was not saved.",
  not_captured: "This answer had no verified source citation to save.",
  unavailable: "The answer is available, but saving it to Knowledge failed.",
} as const;

type Props = {
  question: string;
  onQuestionChange: (value: string) => void;
  onAsk: () => void;
  onRetryQuestion?: (turn: IncompleteUserTurn) => void;
  canRetryQuestion?: (turn: IncompleteUserTurn) => boolean;
  onInspectFailedTurn?: (turn: IncompleteUserTurn) => void;
  onConversationAction: (
    entryId: string,
    operation: ConversationActionOperation,
    targetLanguage?: ConversationActionLanguage,
  ) => void;
  onSummarizeRecentConversation: () => void;
  canSummarizeRecentConversation: boolean;
  actionableEntryIds: ReadonlySet<string>;
  actionPending: boolean;
  pendingActionEntryId: string | null;
  pendingActionOperation: ConversationActionOperation | null;
  actionError: string | null;
  onNewConversation: () => void;
  askDisabled: boolean;
  askPending: boolean;
  selectedCount: number;
  totalCount: number;
  askError: string | null;
  conflictHint: string | null;
  activeEntry: ConversationHistoryEntry | null;
  history: ConversationHistoryEntry[];
  incompleteTurns: IncompleteUserTurn[];
  selectedEvidenceUnitId: string | null;
  onSelectCitation: (
    citation: WorkspaceCitation,
    entry: ConversationHistoryEntry,
  ) => void;
  onSelectHistory: (entry: ConversationHistoryEntry) => void;
  currentSnapshotId: string | null;
  settingsHint?: boolean;
  trainingMode?: boolean;
  revealMap?: RevealMap;
  onRevealChange?: (entryId: string, patch: Partial<TurnRevealState>) => void;
  workspaceId?: string;
  workspaceTitle?: string;
  workspaceRevision?: number;
  savedPrompts?: SavedTrainingPrompt[];
  onSavePrompt?: () => void;
  onPromptsChange?: (prompts: SavedTrainingPrompt[]) => void;
  onSelectPrompt?: (prompt: SavedTrainingPrompt) => void;
  onDeletePrompt?: (promptId: string) => void;
  drawersOpen?: boolean;
  onCreateStudyMaterial?: (entry: ConversationHistoryEntry) => void;
  onStudyAnswerTopic?: (entry: ConversationHistoryEntry) => void;
};

function statusLabel(status: string): string {
  switch (status) {
    case "answered":
      return "Answered";
    case "insufficient_evidence":
      return "Not enough evidence";
    case "model_abstain":
      return "Abstained";
    case "clarification_required":
      return "Clarification needed";
    default:
      return status;
  }
}

export function AskPanel({
  question,
  onQuestionChange,
  onAsk,
  onRetryQuestion,
  canRetryQuestion,
  onInspectFailedTurn,
  onConversationAction,
  onSummarizeRecentConversation,
  canSummarizeRecentConversation,
  actionableEntryIds,
  actionPending,
  pendingActionEntryId,
  pendingActionOperation,
  actionError,
  onNewConversation,
  askDisabled,
  askPending,
  selectedCount,
  totalCount,
  askError,
  conflictHint,
  activeEntry,
  history,
  incompleteTurns,
  selectedEvidenceUnitId,
  onSelectCitation,
  onSelectHistory,
  currentSnapshotId,
  settingsHint,
  trainingMode = false,
  revealMap = {},
  onRevealChange,
  workspaceId = "",
  workspaceTitle = "workspace",
  workspaceRevision = 0,
  savedPrompts = [],
  onSavePrompt,
  onPromptsChange,
  onSelectPrompt,
  onDeletePrompt,
  drawersOpen = false,
  onCreateStudyMaterial,
  onStudyAnswerTopic,
}: Props) {
  const composerRef = useRef<HTMLFormElement>(null);
  const canEditQuestion = !askPending && !question.trim();
  function editQuestion(previousQuestion: string) {
    if (!canEditQuestion) return;
    onQuestionChange(previousQuestion);
    composerRef.current?.querySelector("textarea")?.focus();
  }

  const [openAnswerActionsEntryId, setOpenAnswerActionsEntryId] = useState<
    string | null
  >(null);
  const [activeAnswerActionIndex, setActiveAnswerActionIndex] = useState(0);
  const answerActionTriggerRefs = useRef(
    new Map<string, HTMLButtonElement>(),
  );
  const answerActionMenuRefs = useRef(new Map<string, HTMLDivElement>());

  useEffect(() => {
    if (askPending) return;
    const el = document.getElementById("ask-question");
    if (el instanceof HTMLTextAreaElement) {
      el.focus();
    }
  }, [askPending, history.length, incompleteTurns.length]);

  useEffect(() => {
    if (openAnswerActionsEntryId === null) return;
    if (
      askPending ||
      actionPending ||
      !actionableEntryIds.has(openAnswerActionsEntryId)
    ) {
      return;
    }

    function onPointerDown(event: PointerEvent) {
      const target = event.target;
      if (!(target instanceof Node)) return;
      if (
        answerActionMenuRefs.current
          .get(openAnswerActionsEntryId)
          ?.contains(target) ||
        answerActionTriggerRefs.current
          .get(openAnswerActionsEntryId)
          ?.contains(target)
      ) {
        return;
      }
      setOpenAnswerActionsEntryId(null);
    }

    function onDocumentKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setOpenAnswerActionsEntryId(null);
      answerActionTriggerRefs.current
        .get(openAnswerActionsEntryId)
        ?.focus();
    }

    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onDocumentKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onDocumentKeyDown);
    };
  }, [
    actionPending,
    actionableEntryIds,
    askPending,
    openAnswerActionsEntryId,
  ]);

  useEffect(() => {
    if (openAnswerActionsEntryId === null) return;
    answerActionMenuRefs.current
      .get(openAnswerActionsEntryId)
      ?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')[
        activeAnswerActionIndex
      ]
      ?.focus();
  }, [activeAnswerActionIndex, openAnswerActionsEntryId]);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setOpenAnswerActionsEntryId(null);
    onAsk();
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      if (!askDisabled && !askPending) onAsk();
    }
  }

  function onAnswerActionsMenuKeyDown(
    event: KeyboardEvent<HTMLDivElement>,
  ) {
    if (
      event.key !== "ArrowDown" &&
      event.key !== "ArrowUp" &&
      event.key !== "Home" &&
      event.key !== "End"
    ) {
      return;
    }

    event.preventDefault();
    if (event.key === "ArrowDown") {
      setActiveAnswerActionIndex(
        (index) => (index + 1) % ANSWER_ACTION_MENU_ITEM_COUNT,
      );
    } else if (event.key === "ArrowUp") {
      setActiveAnswerActionIndex(
        (index) =>
          (index - 1 + ANSWER_ACTION_MENU_ITEM_COUNT) %
          ANSWER_ACTION_MENU_ITEM_COUNT,
      );
    } else if (event.key === "Home") {
      setActiveAnswerActionIndex(0);
    } else if (event.key === "End") {
      setActiveAnswerActionIndex(ANSWER_ACTION_MENU_ITEM_COUNT - 1);
    }
  }

  function onAnswerActionsTriggerKeyDown(
    event: KeyboardEvent<HTMLButtonElement>,
    entryId: string,
  ) {
    if (event.key !== "ArrowDown") return;
    event.preventDefault();
    setActiveAnswerActionIndex(0);
    setOpenAnswerActionsEntryId(entryId);
  }

  function runAnswerAction(
    entryId: string,
    operation: ConversationActionOperation,
    targetLanguage?: ConversationActionLanguage,
  ) {
    setOpenAnswerActionsEntryId(null);
    answerActionTriggerRefs.current.get(entryId)?.focus();
    onConversationAction(entryId, operation, targetLanguage);
  }

  const timeline = buildConversationTimeline(history, incompleteTurns);
  const hasThread = timeline.length > 0;
  const answerActionsMenuOpen =
    openAnswerActionsEntryId !== null &&
    !askPending &&
    !actionPending &&
    actionableEntryIds.has(openAnswerActionsEntryId);

  return (
    <section
      className={
        trainingMode
          ? "ask-panel conversation-panel training-conversation"
          : "ask-panel conversation-panel"
      }
      aria-labelledby="ask-heading"
    >
      <div className="row conversation-panel-header">
        <h2 id="ask-heading" style={{ margin: 0 }}>
          {trainingMode ? "Training conversation" : "Conversation"}
        </h2>
        <div className="row conversation-panel-actions">
          <ExportConversationMenu
            workspace={{
              workspace_id: workspaceId,
              title: workspaceTitle,
              revision: workspaceRevision,
              current_snapshot_id: currentSnapshotId,
            }}
            history={history.filter((entry) => !entry.response.memory_recall)}
            incompleteTurns={incompleteTurns}
            exportedFromView={trainingMode ? "training" : "normal"}
            askPending={askPending}
          />
          <Button
            type="button"
            variant="secondary"
            onClick={onNewConversation}
            disabled={askPending || !hasThread}
          >
            + New conversation
          </Button>
        </div>
      </div>
      <p className="muted" style={{ margin: 0 }}>
        {trainingMode
          ? `Using ${selectedCount} of ${totalCount} sources. Training questions use the same grounded conversation path as Seneca.`
          : `Using ${selectedCount} of ${totalCount} sources. Follow-ups use conversation context for wording only — answers still come from selected sources.`}
      </p>

      <div className="conversation-thread stack" aria-live="polite">
        {!hasThread ? (
          <p className="muted" style={{ margin: 0 }}>
            {trainingMode
              ? "Enter a training question or select a saved question."
              : "Ask a question about your selected sources."}
          </p>
        ) : null}

        {timeline.map((item) => {
          if (item.kind === "incomplete") {
            const turn = item.turn;
            return (
              <article
                key={turn.pairId}
                className="conversation-turn stack"
                aria-busy={turn.status === "pending"}
              >
                <div className="conversation-user-turn">
                  <p className="conversation-role">You</p>
                  <p className="conversation-user-text">{turn.question}</p>
                </div>
                <div className="conversation-assistant-turn">
                  <p className="conversation-role">Seneca</p>
                  {turn.status === "pending" ? (
                    <p className="muted" role="status">
                      Searching your selected sources. When conditional recovery
                      is enabled, an initial insufficient-support result can
                      trigger one additional search before this turn returns a
                      single final answer.
                    </p>
                  ) : (
                    <>
                      <p className="error-box" role="alert">
                        {technicalFailureMessage(turn.failure?.code) ?? turn.errorMessage ??
                          "This turn did not complete. Your question is still shown above."}
                      </p>
                      <FailedTurnRecovery
                        turn={turn}
                        canEdit={canEditQuestion}
                        onEdit={editQuestion}
                        onRetry={canRetryQuestion?.(turn) ? () => onRetryQuestion?.(turn) : undefined}
                      />
                      {turn.failure?.traceId && onInspectFailedTurn ? (
                        <Button
                          variant="secondary"
                          onClick={() => onInspectFailedTurn(turn)}
                        >
                          View retrieval diagnostics
                        </Button>
                      ) : null}
                    </>
                  )}
                </div>
              </article>
            );
          }

          const entry = item.entry;
          const badge = snapshotBadge(
            entry.response.snapshot_id,
            currentSnapshotId,
          );
          const active = activeEntry?.entryId === entry.entryId;
          const assistantText = assistantPresentationText(entry.response);
          const isAnswered = entry.response.status === "answered";
          const isConversationOrigin =
            entry.response.answer_origin === "conversation";
          const hasConversationActions =
            !trainingMode &&
            isAnswered &&
            actionableEntryIds.has(entry.entryId);
          const pendingThisAction = pendingActionEntryId === entry.entryId;
          const mappedReveal = revealMap[entry.entryId];
          const reveal = trainingMode
            ? (mappedReveal ??
              (isAnswered
                ? HIDDEN_REVEAL
                : { answer: true, citations: true, evidence: true }))
            : { answer: true, citations: true, evidence: true };

          return (
            <article
              key={entry.entryId}
              className={
                active
                  ? "conversation-turn stack conversation-turn-active"
                  : "conversation-turn stack"
              }
            >
              <div className="conversation-user-turn">
                <p className="conversation-role">You</p>
                <p className="conversation-user-text">{entry.question}</p>
              </div>
              <div className="conversation-assistant-turn stack">
                <div className="conversation-assistant-header">
                  <p className="conversation-role" style={{ margin: 0 }}>
                    Seneca
                  </p>
                  <div className="conversation-assistant-header-actions">
                    {!isConversationOrigin ? (
                      <button
                        type="button"
                        className={
                          badge === "current"
                            ? "snapshot-badge snapshot-badge-current"
                            : "snapshot-badge snapshot-badge-historical"
                        }
                        onClick={() => onSelectHistory(entry)}
                        aria-pressed={active}
                      >
                        {badge === "current"
                          ? "Current snapshot"
                          : "Historical snapshot"}
                      </button>
                    ) : null}
                    {hasConversationActions ? (
                      <div className="conversation-answer-actions">
                        <button
                          ref={(node) => {
                            if (node) {
                              answerActionTriggerRefs.current.set(
                                entry.entryId,
                                node,
                              );
                            } else {
                              answerActionTriggerRefs.current.delete(
                                entry.entryId,
                              );
                            }
                          }}
                          type="button"
                          className="conversation-answer-actions-trigger"
                          aria-label="Answer actions"
                          title="Answer actions"
                          aria-haspopup="menu"
                          aria-expanded={
                            answerActionsMenuOpen &&
                            openAnswerActionsEntryId === entry.entryId
                          }
                          aria-controls={`conversation-answer-actions-menu-${entry.entryId}`}
                          disabled={askPending || actionPending}
                          onKeyDown={(event) =>
                            onAnswerActionsTriggerKeyDown(event, entry.entryId)
                          }
                          onClick={() => {
                            setActiveAnswerActionIndex(0);
                            setOpenAnswerActionsEntryId((current) =>
                              current === entry.entryId ? null : entry.entryId,
                            );
                          }}
                        >
                          ⋯
                        </button>
                        <div
                          ref={(node) => {
                            if (node) {
                              answerActionMenuRefs.current.set(
                                entry.entryId,
                                node,
                              );
                            } else {
                              answerActionMenuRefs.current.delete(
                                entry.entryId,
                              );
                            }
                          }}
                          id={`conversation-answer-actions-menu-${entry.entryId}`}
                          role="menu"
                          aria-label="Answer actions"
                          className="conversation-answer-actions-menu"
                          hidden={
                            !answerActionsMenuOpen ||
                            openAnswerActionsEntryId !== entry.entryId
                          }
                          onKeyDown={onAnswerActionsMenuKeyDown}
                        >
                          <button
                            type="button"
                            role="menuitem"
                            tabIndex={activeAnswerActionIndex === 0 ? 0 : -1}
                            disabled={askPending || actionPending}
                            onClick={() =>
                              runAnswerAction(entry.entryId, "summarize_answer")
                            }
                          >
                            Summarize
                          </button>
                          <button
                            type="button"
                            role="menuitem"
                            tabIndex={activeAnswerActionIndex === 1 ? 0 : -1}
                            disabled={askPending || actionPending}
                            onClick={() =>
                              runAnswerAction(entry.entryId, "simplify_answer")
                            }
                          >
                            Simplify
                          </button>
                          <div
                            className="conversation-answer-actions-divider"
                            aria-hidden="true"
                          />
                          <button
                            type="button"
                            role="menuitem"
                            tabIndex={activeAnswerActionIndex === 2 ? 0 : -1}
                            disabled={askPending || actionPending}
                            onClick={() =>
                              runAnswerAction(
                                entry.entryId,
                                "translate_answer",
                                "en",
                              )
                            }
                          >
                            Translate to English
                          </button>
                          <button
                            type="button"
                            role="menuitem"
                            tabIndex={activeAnswerActionIndex === 3 ? 0 : -1}
                            disabled={askPending || actionPending}
                            onClick={() =>
                              runAnswerAction(
                                entry.entryId,
                                "translate_answer",
                                "es",
                              )
                            }
                          >
                            Translate to Spanish
                          </button>
                          <div
                            className="conversation-answer-actions-divider"
                            aria-hidden="true"
                          />
                          <button
                            type="button"
                            role="menuitem"
                            tabIndex={activeAnswerActionIndex === 4 ? 0 : -1}
                            disabled={askPending || actionPending || !onCreateStudyMaterial}
                            onClick={() => onCreateStudyMaterial?.(entry)}
                          >
                            Create study material
                          </button>
                          <button
                            type="button"
                            role="menuitem"
                            tabIndex={activeAnswerActionIndex === 5 ? 0 : -1}
                            disabled={askPending || actionPending || !onStudyAnswerTopic}
                            onClick={() => onStudyAnswerTopic?.(entry)}
                          >
                            Study this topic in Training Mode
                          </button>
                        </div>
                      </div>
                    ) : null}
                  </div>
                </div>
                <p className="muted" style={{ margin: 0, fontSize: "0.875rem" }}>
                  {statusLabel(String(entry.response.status))} ·{" "}
                  {entry.response.memory_recall
                    ? "From workspace learning history"
                    : isConversationOrigin
                      ? "From this conversation — not re-checked against your sources"
                      : sourceScopeLabel(entry)}
                </p>
                {entry.response.recovery_notice ? (
                  <p className="muted" role="status" aria-live="polite">
                    {entry.response.recovery_notice}
                  </p>
                ) : null}

                {trainingMode && isAnswered ? (
                  <div
                    className="training-reveal-controls row"
                    role="group"
                    aria-label="Training reveal controls"
                  >
                    <Button
                      type="button"
                      variant="secondary"
                      aria-expanded={reveal.answer}
                      aria-controls={`training-answer-${entry.entryId}`}
                      onClick={() =>
                        onRevealChange?.(entry.entryId, {
                          answer: !reveal.answer,
                        })
                      }
                    >
                      {reveal.answer ? "Hide answer" : "Reveal answer"}
                    </Button>
                    {!isConversationOrigin ? (
                      <>
                        <Button
                          type="button"
                          variant="secondary"
                          aria-expanded={reveal.citations}
                          onClick={() =>
                            onRevealChange?.(entry.entryId, {
                              citations: !reveal.citations,
                            })
                          }
                        >
                          {reveal.citations
                            ? "Hide citations"
                            : "Reveal citations"}
                        </Button>
                        <Button
                          type="button"
                          variant="secondary"
                          aria-expanded={reveal.evidence}
                          onClick={() =>
                            onRevealChange?.(entry.entryId, {
                              evidence: !reveal.evidence,
                            })
                          }
                        >
                          {reveal.evidence ? "Hide evidence" : "Reveal evidence"}
                        </Button>
                      </>
                    ) : null}
                  </div>
                ) : null}

                {isAnswered ? (
                  trainingMode && !reveal.answer ? (
                    <div
                      id={`training-answer-${entry.entryId}`}
                      className="training-answer-hidden"
                      role="status"
                    >
                      <p style={{ margin: 0 }}>Answer hidden</p>
                      <Button
                        type="button"
                        variant="secondary"
                        aria-expanded={false}
                        onClick={() =>
                          onRevealChange?.(entry.entryId, { answer: true })
                        }
                      >
                        Reveal answer
                      </Button>
                    </div>
                  ) : (
                    <div
                      id={
                        trainingMode
                          ? `training-answer-${entry.entryId}`
                          : undefined
                      }
                      className="answer-body"
                    >
                      {isConversationOrigin ? (
                        <div className="conversation-transform-answer">
                          <AnswerMarkdown text={entry.response.answer ?? ""} />
                        </div>
                      ) : (
                        <ClaimAnswer
                          blocks={entry.response.answer_blocks}
                          citations={entry.response.citations}
                          selectedEvidenceUnitId={
                            active ? selectedEvidenceUnitId : null
                          }
                          citationsVisible={!trainingMode || reveal.citations}
                          onSelectCitation={(citation) => {
                            onSelectCitation(citation, entry);
                          }}
                        />
                      )}
                    </div>
                  )
                ) : (
                  <p className="abstention-callout" role="status">
                    {assistantText}
                  </p>
                )}
                {!isAnswered && !isConversationOrigin ? (
                  <AbstentionRecovery
                    entry={entry}
                    canEdit={canEditQuestion}
                    onEdit={editQuestion}
                  />
                ) : null}
                {entry.response.memory_capture_status ? (
                  <p className="muted" role="status">
                    {MEMORY_CAPTURE_COPY[entry.response.memory_capture_status]}
                  </p>
                ) : null}
                {entry.response.memory_contributors?.length ? (
                  <details>
                    <summary>Contributing discussions</summary>
                    <p>Learning history reflects prior discussions. Ask a separate source question for current guidance.</p>
                    <ul>{entry.response.memory_contributors.map((item) => (
                      <li key={item.record_id}>
                        {item.origin === "user_provided" ? "Learner correction" : item.prior_publication ? "Prior publication" : "Saved discussion"}
                        {" · "}Revision {item.revision} · <code>{item.record_id}</code>
                      </li>
                    ))}</ul>
                  </details>
                ) : null}
                {pendingThisAction && pendingActionOperation ? (
                  <p className="muted" role="status" aria-live="polite">
                    {pendingActionOperation === "summarize_answer" ||
                    pendingActionOperation === "summarize_recent_conversation"
                      ? "Summarizing…"
                      : pendingActionOperation === "simplify_answer"
                        ? "Simplifying…"
                        : "Translating…"}
                  </p>
                ) : null}
              </div>
            </article>
          );
        })}
      </div>

      <form
        ref={composerRef}
        className="stack conversation-composer"
        onSubmit={onSubmit}
      >
        <TextArea
          id="ask-question"
          label={trainingMode ? "Training question" : "Ask a follow-up"}
          value={question}
          onChange={(event) => onQuestionChange(event.target.value)}
          onKeyDown={onKeyDown}
          rows={3}
          disabled={askPending}
        />
        <div className="row conversation-composer-actions">
          <Button type="submit" disabled={askDisabled || askPending}>
            Send
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={onSummarizeRecentConversation}
            disabled={
              askPending ||
              actionPending ||
              trainingMode ||
              !canSummarizeRecentConversation
            }
          >
            Summarize recent conversation
          </Button>
          {trainingMode ? (
            <>
              <Button
                type="button"
                variant="secondary"
                onClick={() => onSavePrompt?.()}
                disabled={askPending || question.trim().length === 0}
              >
                Save question
              </Button>
              <QuestionBankPanel
                workspaceId={workspaceId}
                workspaceTitle={workspaceTitle}
                savedPrompts={savedPrompts}
                askPending={askPending}
                drawersOpen={drawersOpen}
                onPromptsChange={(prompts) => onPromptsChange?.(prompts)}
                onSelectPrompt={(prompt) => onSelectPrompt?.(prompt)}
                onDeletePrompt={(promptId) => onDeletePrompt?.(promptId)}
              />
            </>
          ) : null}
        </div>
        {!trainingMode ? (
          <>
            <p className="muted" style={{ margin: 0 }}>
              To summarize, simplify or translate an answer, use its ⋯ menu.
            </p>
            <p className="muted" style={{ margin: 0 }}>
              Recent summaries use only the latest six completed exchanges, up
              to 12,000 characters.
            </p>
          </>
        ) : null}
        {actionPending && pendingActionEntryId === null ? (
          <p className="muted" role="status" aria-live="polite">
            Summarizing…
          </p>
        ) : null}
        {actionError ? (
          <p className="error-box" role="alert">
            {actionError}
          </p>
        ) : null}
      </form>

      {conflictHint ? (
        <p className="error-box" role="alert">
          {conflictHint}
        </p>
      ) : null}

      {askError && settingsHint ? (
        <p className="muted" style={{ margin: 0 }}>
          <Link to="/settings">Open Settings</Link>
        </p>
      ) : null}
    </section>
  );
}
