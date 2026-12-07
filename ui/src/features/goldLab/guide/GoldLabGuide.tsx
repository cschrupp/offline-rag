import {
  useCallback,
  useId,
  useMemo,
  useState,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";
import { Outlet, useLocation } from "react-router-dom";
import {
  GoldLabGuideContext,
  type GoldLabGuideKey,
} from "./GoldLabGuideContext";

type GuideContent = {
  goal: string;
  steps: string[];
  tip?: string;
};

const GUIDE_CONTENT: Record<GoldLabGuideKey, GuideContent> = {
  gold_home: {
    goal: "Choose what you want to do in Gold Lab.",
    steps: ["Open Scientific studies to manage independent reviews and evaluate retrieval.", "Open My review assignments to work on an assignment. Use Import response to return judgments to the scientist."],
  },
  study_list: {
    goal: "Find the experiment you want to review or evaluate.",
    steps: ["Open a study to inspect its scope, review runs and results.", "A held study can be inspected while its review actions are unavailable."],
  },
  study_held: {
    goal: "Inspect this study while it is held for qualification.",
    steps: ["Review the recorded scope and frozen observations.", "Review Run creation becomes available when the study is released."],
  },
  study_empty: {
    goal: "Start independent review of this study.",
    steps: ["Create a Review Run and choose a reviewer and scope.", "Review locally or export an assignment before entering local judgments."],
  },
  study_review_ready: {
    goal: "Evaluate a completed independent review.",
    steps: [
      "Choose an available Evaluate action to save that run for retrieval comparison.",
      "You can also continue collecting other independent reviews.",
    ],
  },
  study_awaiting_response: {
    goal: "Bring offline review judgments back to the originating run.",
    steps: [
      "Use the import action for the run whose assignment you issued.",
      "Import a completed response when the reviewer finishes. A progress response can be extended.",
    ],
  },
  study_analysis_blocked: {
    goal: "Prepare the inputs for your selected operation.",
    steps: [
      "Read the prerequisite beside the action. Open Review Runs if you need to save another completed review.",
      "Individual evaluation can begin with one saved review. Agreement, calibration and consensus require additional inputs.",
    ],
  },
  study_runs: {
    goal: "Collect independent judgments for the frozen experiment.",
    steps: ["Choose a run to start, resume, export or import a response.", "A completed run can be evaluated on its own."],
  },
  study_analysis: {
    goal: "Measure agreement over jointly judged evidence.",
    steps: ["Choose distinct runs. Compare runs by the same reviewer for repeatability or different reviewers for consistency.", "Check the overlap before interpreting exact agreement or weighted kappa."],
  },
  study_calibration: {
    goal: "Compare a saved review against a designated reference.",
    steps: ["Choose a distinct approved reference. If none is available, designate an appropriate saved review first.", "Interpret agreement in light of the overlap and the quality of the reference."],
  },
  study_consensus: {
    goal: "Create a shared relevance reference.",
    steps: ["Use one saved run per reviewer. Select a separate completed adjudication run if there are disagreements to resolve.", "Open Results once the shared reference is saved."],
  },
  study_analysis_report: {
    goal: "Interpret the human judgment report.",
    steps: ["Check which reviews contributed and how much evidence they share.", "Inspect disagreements and exclusions. Open Results to evaluate retrieval against a saved individual or consensus reference."],
  },
  study_results: {
    goal: "Interpret a retrieval comparison for the selected saved review.",
    steps: ["Select a saved individual or consensus review, then choose a baseline and candidate.", "Check comparable depth, denominators, missing observations and timing provenance."],
  },
  offline_assignments: {
    goal: "Open or resume an offline assignment.",
    steps: ["Import the assignment file from the scientist or open a previously imported assignment.", "Review the frozen questions and passages, then return your exported response."],
  },
  offline_review: {
    goal: "Complete the assigned question decisions and evidence judgments.",
    steps: ["Check question suitability and grade passages for accepted questions.", "End the session to pause. Complete the review when all eligible tasks are finished."],
  },
  offline_complete: {
    goal: "Return your completed review.",
    steps: ["Download the completed response and send the file to the scientist who issued the assignment."],
  },
  response_import: {
    goal: "Return judgments to the Review Run that issued the assignment.",
    steps: ["Choose the response file and confirm it came from the assigned reviewer.", "A progress response can be extended later. Use the originating scientist installation."],
  },
  quick_play_ready: {
    goal: "Create a small activity deck from this workspace’s published sources.",
    steps: [
      "Choose the workspace whose documents you want to review.",
      "Generate a deck, or resume one that is already available.",
      "Choose an available game and start reviewing.",
    ],
    tip: "Your contributions are expert judgments, not quiz scores.",
  },
  quick_play_loading: {
    goal: "Seneca is checking this workspace’s published sources and saved deck.",
    steps: [
      "Wait for the deck state to load.",
      "Refresh and return here if you need to reconnect.",
      "Choose an available action after the current state appears.",
    ],
  },
  quick_play_generating: {
    goal: "Seneca is proposing questions and gathering candidate passages.",
    steps: [
      "Let the operation continue; its progress is saved.",
      "You can refresh and return to this operation.",
      "When the deck is ready, choose a game.",
    ],
    tip: "No judgments are finalized until you review them.",
  },
  quick_play_error: {
    goal: "Review the reported problem before starting another generation.",
    steps: [
      "Read the specific error or source-readiness message.",
      "Use Retry only after the underlying issue is resolved.",
      "Check the deck state again if an operation may still be reconciling.",
    ],
    tip: "A failed generation does not replace the published workspace or saved judgments.",
  },
  quick_play_empty: {
    goal: "Make sure this workspace has published, readable source text.",
    steps: [
      "Open the workspace and add or update supported sources.",
      "Publish the workspace changes.",
      "Return here and check the deck again.",
    ],
  },
  quick_play_playable: {
    goal: "Choose an available activity and review its questions or evidence.",
    steps: [
      "Resume the suggested game, or choose another available game.",
      "Read the task and its displayed source material.",
      "Save your judgment before moving to another task.",
    ],
    tip: "Only eligible work for this published snapshot is shown.",
  },
  quick_play_complete: {
    goal: "This deck has no more eligible tasks.",
    steps: [
      "Resume another available game if one has pending work.",
      "Replenish when you want Seneca to prepare another activity set.",
      "Previously saved judgments remain recorded.",
    ],
  },
  question_check_active: {
    goal: "Decide whether this proposed question is clear and supported by its displayed source.",
    steps: [
      "Read the question and source excerpt.",
      "Accept if suitable, Edit to improve it, or Reject if unusable.",
      "Save your choice, then continue to the next question.",
    ],
    tip: "You are evaluating the question, not answering it.",
  },
  question_check_frozen: {
    goal: "Decide whether the question is suitable for this study as written.",
    steps: [
      "Read the frozen wording. This check does not show candidate evidence.",
      "Accept a suitable question, including an intentional unsupported control. Reject only to exclude it from the study.",
      "After acceptance, grade candidate passages in Evidence Sweep or Rapid Fire.",
    ],
    tip: "Accepting a question records its suitability, not an evidence relevance decision.",
  },
  question_check_saving: {
    goal: "Seneca is saving your Question Check judgment.",
    steps: [
      "Wait for the save to finish before continuing.",
      "If the result is uncertain, follow the reconciliation message on screen.",
      "Continue or correct only after Seneca confirms the saved state.",
    ],
    tip: "A pending save is not shown as a completed judgment.",
  },
  question_check_saved: {
    goal: "Your judgment was recorded.",
    steps: [
      "Continue to the next question, or correct this judgment.",
      "End the session when you are ready to return.",
    ],
    tip: "The confirmation reflects a saved judgment, not a correctness grade.",
  },
  evidence_sweep_active: {
    goal: "Judge each passage in the batch against its question.",
    steps: [
      "Use the same 0–2 relevance rubric as Rapid Fire.",
      "A saved grade counts immediately. Resolve the batch to open the next one.",
      "Return to your review to pause. Saved grades remain available when you resume.",
    ],
    tip: "A zero is a saved judgment. A passage without a grade remains unjudged.",
  },
  rapid_fire_active: {
    goal: "Judge how strongly this passage supports the question.",
    steps: [
      "Choose 0 — Irrelevant when it does not support the question.",
      "Choose 1 — Supporting evidence when it helps but does not directly establish the answer.",
      "Choose 2 — Direct evidence when the passage directly supports the question.",
    ],
    tip: "For example, background context may support a question; a passage stating the requested fact is direct evidence. Judge this passage alone.",
  },
  rapid_fire_saving: {
    goal: "Seneca is saving your relevance judgment.",
    steps: [
      "Wait for the save to finish before continuing.",
      "If the result is uncertain, follow the reconciliation message on screen.",
      "Continue or correct only after Seneca confirms the saved state.",
    ],
    tip: "A pending save is not shown as a completed judgment.",
  },
  rapid_fire_saved: {
    goal: "Your relevance judgment was recorded.",
    steps: [
      "Continue to the next passage, or correct this judgment.",
      "End the session when you are ready to return.",
    ],
    tip: "The confirmation reflects a saved judgment, not a correctness grade.",
  },
  session_preparing: {
    goal: "Seneca is loading the next eligible task for this game.",
    steps: [
      "Wait for the task or status message to appear.",
      "If an error appears, read it before retrying.",
      "Use End session when no task is being saved.",
    ],
  },
  session_error: {
    goal: "Resolve or reconcile the reported state before continuing.",
    steps: [
      "Read the error and any recovery instruction.",
      "If a submission is unresolved, use the provided retry or reload action.",
      "Continue only after Seneca confirms the saved state.",
    ],
    tip: "An uncertain submission is not shown as successful.",
  },
  session_complete: {
    goal: "There are no more eligible tasks in this work session.",
    steps: [
      "Return to Quick Play or the campaign to choose another activity.",
      "Saved judgments remain recorded.",
    ],
    tip: "Completion reports progress, not correctness.",
  },
  session_closed: {
    goal: "This campaign is closed, so new judgments cannot be started.",
    steps: [
      "Return to Quick Play or the campaign overview.",
      "Review existing campaign information there.",
    ],
  },
  scientific_study: {
    goal: "Manage independent reviews against a frozen scientific study.",
    steps: [
      "Create a review run and choose its reviewer and groups.",
      "Open the run to review questions and grade passages.",
      "After review, select completed seals for analysis and reopen saved reports in Results.",
    ],
  },
  advanced_home: {
    goal: "Advanced Gold Lab manages projects, baselines, and campaigns.",
    steps: [
      "Create or open a project for a workspace.",
      "Review eligible authoring baselines before creating a campaign.",
      "Use Quick Play for a streamlined expert-review workflow.",
    ],
  },
  project: {
    goal: "A project organizes Gold campaigns for one workspace.",
    steps: [
      "Review its status and eligible pristine authoring baselines.",
      "Create a campaign only when an eligible baseline is available.",
      "Archive only when you intend to stop creating campaigns here.",
    ],
    tip: "Archiving is a project lifecycle action; existing campaigns remain readable.",
  },
  campaign: {
    goal: "A campaign groups expert review work against a fixed baseline.",
    steps: [
      "Review task availability and the selected game or workload.",
      "Start Question Check or Rapid Fire when eligible work is available.",
      "Use campaign management actions only when you intend to change its lifecycle.",
    ],
    tip: "Gold judgments are expert labels; the interface does not grade them.",
  },
  presentation_review: {
    goal: "Inspect how a candidate presentation displays a task and its source.",
    steps: [
      "Review the presentation and its task context.",
      "Use the preview controls to inspect the experience.",
      "Return to the campaign when you are done.",
    ],
    tip: "Presentation review is a preview and does not write Gold judgments.",
  },
  contribution: {
    goal: "Review contribution summaries for this campaign.",
    steps: [
      "Use the displayed totals to understand recorded activity.",
      "Open Calibration only when you intend to inspect a registered dataset.",
      "Return to the campaign to continue eligible review work.",
    ],
    tip: "Summary counts describe activity; they are not correctness scores.",
  },
  calibration: {
    goal: "Inspect a registered dataset using local calibration evidence.",
    steps: [
      "Choose a registered dataset when one is available.",
      "Review the shown material and calibration output.",
      "Return to the campaign when finished.",
    ],
    tip: "Calibration is observational and does not mutate Gold judgments.",
  },
  training: {
    goal: "Practice with an immutable registered training dataset.",
    steps: [
      "Choose a registered dataset.",
      "Read each exercise and use its practice controls.",
      "Review the debrief when available.",
    ],
    tip: "Training does not write Gold judgments or durable learner progress.",
  },
  training_scenario: {
    goal: "Work through a practice scenario from a registered dataset.",
    steps: [
      "Read the exercise instructions and displayed evidence.",
      "Use the practice controls to explore the scenario.",
      "Review the debrief before returning to Training.",
    ],
    tip: "This practice view does not reveal hidden Gold labels or create production judgments.",
  },
  unavailable_game: {
    goal: "This presentation is not enabled for production Gold work.",
    steps: [
      "Return to the campaign or Quick Play.",
      "Choose Question Check or Rapid Fire when eligible work is available.",
    ],
    tip: "This help panel does not grant access to additional games.",
  },
};

const GUIDE_RAIL_STORAGE_KEY = "offline-rag.gold-lab.guide-rail-expanded.v1";
const CONTRIBUTION_RAIL_STORAGE_KEY =
  "offline-rag.gold-lab.quick-play-contribution-rail-expanded.v1";
const MOBILE_GUIDE_STORAGE_KEY = "offline-rag.gold-lab.mobile-guide-expanded.v1";
const MOBILE_CONTRIBUTION_STORAGE_KEY =
  "offline-rag.gold-lab.mobile-contribution-expanded.v1";

function readGuideRailExpanded(): boolean {
  try {
    return localStorage.getItem(GUIDE_RAIL_STORAGE_KEY) !== "false";
  } catch {
    return true;
  }
}

function readContributionRailExpanded(): boolean {
  try {
    return localStorage.getItem(CONTRIBUTION_RAIL_STORAGE_KEY) !== "false";
  } catch {
    return true;
  }
}

function readStoredBoolean(key: string, fallback: boolean): boolean {
  try {
    const value = localStorage.getItem(key);
    return value === null ? fallback : value === "true";
  } catch {
    return fallback;
  }
}

function guideKeyForPath(pathname: string): GoldLabGuideKey {
  const routePath = pathname.replace(/\/+$/, "") || "/";
  if (routePath === "/gold-lab/quick-play") return "quick_play_ready";
  if (routePath === "/gold-lab") return "gold_home";
  if (routePath === "/gold-lab/assignments") return "offline_assignments";
  if (routePath === "/gold-lab/responses/import") return "response_import";
  if (routePath === "/gold-lab/studies") return "study_list";
  if (routePath.startsWith("/gold-lab/studies/")) return "scientific_study";
  if (routePath === "/gold-lab/advanced") return "advanced_home";
  if (routePath.includes("/training/scenario")) return "training_scenario";
  if (routePath.endsWith("/presentation-review")) return "presentation_review";
  if (routePath.endsWith("/contribution")) return "contribution";
  if (routePath.endsWith("/calibration")) return "calibration";
  if (routePath.endsWith("/training")) return "training";
  if (routePath.endsWith("/work")) return "session_preparing";
  if (routePath.includes("/campaigns/")) return "campaign";
  if (routePath.includes("/projects/")) return "project";
  return "advanced_home";
}

function GuideText({ content }: { content: GuideContent }) {
  return (
    <div className="gold-lab-guide-content">
      <h3>Your goal</h3>
      <p>{content.goal}</p>
      <h3>What to do</h3>
      <ol>
        {content.steps.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      {content.tip ? (
        <p className="gold-lab-guide-tip">
          <strong>Tip:</strong> {content.tip}
        </p>
      ) : null}
    </div>
  );
}

export function GoldLabGuideLayout({
  guideKey,
  children,
  quickPlayContribution,
  guideExpanded,
  onGuideExpandedChange,
  contributionExpanded,
  onContributionExpandedChange,
  mobileGuideExpanded = false,
  onMobileGuideExpandedChange,
  mobileContributionExpanded = false,
  onMobileContributionExpandedChange,
  isQuickPlay = false,
}: {
  guideKey: GoldLabGuideKey;
  children: ReactNode;
  quickPlayContribution?: ReactNode;
  guideExpanded?: boolean;
  onGuideExpandedChange?: (expanded: boolean) => void;
  contributionExpanded?: boolean;
  onContributionExpandedChange?: (expanded: boolean) => void;
  mobileGuideExpanded?: boolean;
  onMobileGuideExpandedChange?: (expanded: boolean) => void;
  mobileContributionExpanded?: boolean;
  onMobileContributionExpandedChange?: (expanded: boolean) => void;
  isQuickPlay?: boolean;
}) {
  const id = useId();
  const content = GUIDE_CONTENT[guideKey];
  const analysisGuide = (["study_analysis", "study_analysis_blocked", "study_calibration", "study_consensus", "study_analysis_report"] as GoldLabGuideKey[]).includes(guideKey);
  const guideTitle = analysisGuide ? "Scientific Analysis Guide" : guideKey === "study_results" ? "Results Guide" : "How to play";
  const guideIsExpanded = guideExpanded ?? true;
  const contributionIsExpanded = contributionExpanded ?? true;
  const setGuideExpanded = onGuideExpandedChange ?? (() => undefined);
  const setContributionExpanded =
    onContributionExpandedChange ?? (() => undefined);
  const setMobileGuideExpanded =
    onMobileGuideExpandedChange ?? (() => undefined);
  const setMobileContributionExpanded =
    onMobileContributionExpandedChange ?? (() => undefined);

  return (
    <div
      className={[
        "gold-lab-guide-layout",
        isQuickPlay ? "gold-lab-guide-layout-quick-play" : "",
        isQuickPlay && !quickPlayContribution ? "quick-play-rail-loading" : "",
        guideIsExpanded ? "guide-rail-expanded" : "guide-rail-collapsed",
        contributionIsExpanded
          ? "contribution-rail-expanded"
          : "contribution-rail-collapsed",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      {isQuickPlay ? (
        <aside
          className="gold-lab-contribution-rail"
          aria-label="Contribution"
        >
          {contributionIsExpanded ? (
            <>
              <div className="gold-lab-rail-heading">
                <span className="gold-lab-rail-title">Your contribution</span>
                <button
                  type="button"
                  className="gold-lab-rail-toggle"
                  aria-expanded={true}
                  aria-controls={`${id}-contribution-content`}
                  aria-label="Collapse Contribution"
                  onClick={() => setContributionExpanded(false)}
                >
                  «
                </button>
              </div>
              <div id={`${id}-contribution-content`}>
                {quickPlayContribution}
              </div>
            </>
          ) : (
            <>
              <button
                type="button"
                className="gold-lab-rail-toggle gold-lab-rail-toggle-collapsed"
                aria-expanded={false}
                aria-controls={`${id}-contribution-content`}
                aria-label="Expand Contribution"
                onClick={() => setContributionExpanded(true)}
              >
                Contribution
              </button>
              <div id={`${id}-contribution-content`} hidden>
                {quickPlayContribution}
              </div>
            </>
          )}
        </aside>
      ) : null}
      <div className="gold-lab-guide-main">
        {isQuickPlay ? (
          <button
            type="button"
            className="gold-lab-rail-mobile-toggle"
            aria-expanded={mobileContributionExpanded}
            aria-controls={`${id}-mobile-contribution`}
            onClick={() =>
              setMobileContributionExpanded(!mobileContributionExpanded)
            }
          >
            Your contribution
          </button>
        ) : null}
        {isQuickPlay && mobileContributionExpanded ? (
          <section
            className="gold-lab-guide-mobile-content"
            id={`${id}-mobile-contribution`}
            aria-label="Quick Play contribution"
          >
            {quickPlayContribution}
          </section>
        ) : isQuickPlay ? (
          <section
            className="gold-lab-guide-mobile-content"
            id={`${id}-mobile-contribution`}
            aria-label="Quick Play contribution"
            hidden
          >
            {quickPlayContribution}
          </section>
        ) : null}
        <details
          className="gold-lab-guide-mobile"
          open={mobileGuideExpanded}
          onToggle={(event) => {
            const expanded = event.currentTarget.open;
            if (expanded !== mobileGuideExpanded) {
              setMobileGuideExpanded(expanded);
            }
          }}
        >
          <summary>
            {isQuickPlay || guideTitle !== "How to play" ? guideTitle : "How to play / What do I do here?"}
          </summary>
          <section
            aria-label="Gold Lab instructions"
            id={`${id}-mobile-content`}
          >
            <GuideText content={content} />
          </section>
        </details>
        {children}
      </div>
      <aside
        className="gold-lab-guide-desktop"
        aria-label={guideTitle}
      >
        {guideIsExpanded ? (
          <>
            <div className="gold-lab-rail-heading">
              <h2 id={`${id}-heading`}>{guideTitle}</h2>
              <button
                type="button"
                className="gold-lab-rail-toggle"
                aria-expanded={true}
                aria-controls={`${id}-guide-content`}
                aria-label={`Collapse ${guideTitle}`}
                onClick={() => setGuideExpanded(false)}
              >
                «
              </button>
            </div>
            <div id={`${id}-guide-content`}>
              <GuideText content={content} />
            </div>
          </>
        ) : (
          <>
            <button
              type="button"
              className="gold-lab-rail-toggle gold-lab-rail-toggle-collapsed"
              aria-expanded={false}
              aria-controls={`${id}-guide-content`}
              aria-label={`Expand ${guideTitle}`}
              onClick={() => setGuideExpanded(true)}
            >
              {guideTitle}
            </button>
            <div id={`${id}-guide-content`} hidden>
              <GuideText content={content} />
            </div>
          </>
        )}
      </aside>
    </div>
  );
}

export function GoldLabGuideRoute() {
  const location = useLocation();
  const [quickPlayContribution, setQuickPlayContribution] = useState<ReactNode>(null);
  const [guideExpanded, setGuideExpanded] = useState(readGuideRailExpanded);
  const [contributionExpanded, setContributionExpanded] = useState(
    readContributionRailExpanded,
  );
  const [mobileGuideExpanded, setMobileGuideExpanded] = useState(() =>
    readStoredBoolean(MOBILE_GUIDE_STORAGE_KEY, false),
  );
  const [mobileContributionExpanded, setMobileContributionExpanded] =
    useState(() => readStoredBoolean(MOBILE_CONTRIBUTION_STORAGE_KEY, false));
  const [override, setOverride] = useState<{
    locationKey: string;
    guideKey: GoldLabGuideKey;
  } | null>(null);
  const guideKey =
    override?.locationKey === location.key
      ? override.guideKey
      : guideKeyForPath(location.pathname);
  const setGuideKey = useCallback<
    Dispatch<SetStateAction<GoldLabGuideKey>>
  >(
    (nextKey) => {
      setOverride((current) => {
        const currentKey =
          current?.locationKey === location.key
            ? current.guideKey
            : guideKeyForPath(location.pathname);
        return {
          locationKey: location.key,
          guideKey:
            typeof nextKey === "function" ? nextKey(currentKey) : nextKey,
        };
      });
    },
    [location.key, location.pathname],
  );
  const value = useMemo(
    () => ({
      guideKey,
      setGuideKey,
      quickPlayContribution,
      setQuickPlayContribution,
    }),
    [guideKey, setGuideKey, quickPlayContribution],
  );

  function updateGuideExpanded(expanded: boolean) {
    setGuideExpanded(expanded);
    try {
      localStorage.setItem(GUIDE_RAIL_STORAGE_KEY, String(expanded));
    } catch {
      // The guide remains usable when browser storage is unavailable.
    }
  }

  function updateContributionExpanded(expanded: boolean) {
    setContributionExpanded(expanded);
    try {
      localStorage.setItem(CONTRIBUTION_RAIL_STORAGE_KEY, String(expanded));
    } catch {
      // The contribution rail remains usable when browser storage is unavailable.
    }
  }

  function updateStoredBoolean(
    key: string,
    setter: Dispatch<SetStateAction<boolean>>,
    expanded: boolean,
  ) {
    setter(expanded);
    try {
      localStorage.setItem(key, String(expanded));
    } catch {
      // Mobile disclosures remain operable when browser storage is unavailable.
    }
  }

  return (
    <GoldLabGuideContext.Provider value={value}>
      <GoldLabGuideLayout
        guideKey={guideKey}
        quickPlayContribution={quickPlayContribution}
        guideExpanded={guideExpanded}
        onGuideExpandedChange={updateGuideExpanded}
        contributionExpanded={contributionExpanded}
        onContributionExpandedChange={updateContributionExpanded}
        mobileGuideExpanded={mobileGuideExpanded}
        onMobileGuideExpandedChange={(expanded) =>
          updateStoredBoolean(MOBILE_GUIDE_STORAGE_KEY, setMobileGuideExpanded, expanded)
        }
        mobileContributionExpanded={mobileContributionExpanded}
        onMobileContributionExpandedChange={(expanded) =>
          updateStoredBoolean(
            MOBILE_CONTRIBUTION_STORAGE_KEY,
            setMobileContributionExpanded,
            expanded,
          )
        }
        isQuickPlay={location.pathname === "/gold-lab/quick-play"}
      >
        <Outlet />
      </GoldLabGuideLayout>
    </GoldLabGuideContext.Provider>
  );
}
