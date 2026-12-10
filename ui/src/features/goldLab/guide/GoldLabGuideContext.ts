import {
  createContext,
  useContext,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";

export type GoldLabGuideKey =
  | "quick_play_ready"
  | "quick_play_loading"
  | "quick_play_generating"
  | "quick_play_error"
  | "quick_play_empty"
  | "quick_play_playable"
  | "quick_play_complete"
  | "question_check_active"
  | "question_check_frozen"
  | "question_check_saving"
  | "question_check_saved"
  | "evidence_sweep_active"
  | "rapid_fire_active"
  | "rapid_fire_saving"
  | "rapid_fire_saved"
  | "session_preparing"
  | "session_error"
  | "session_complete"
  | "session_closed"
  | "scientific_study"
  | "gold_home"
  | "study_list"
  | "study_held"
  | "study_empty"
  | "study_review_ready"
  | "study_awaiting_response"
  | "study_analysis_blocked"
  | "study_runs"
  | "study_analysis"
  | "study_calibration"
  | "study_consensus"
  | "study_analysis_report"
  | "study_results"
  | "offline_assignments"
  | "offline_review"
  | "offline_complete"
  | "response_import"
  | "advanced_home"
  | "project"
  | "campaign"
  | "presentation_review"
  | "contribution"
  | "calibration"
  | "training"
  | "training_scenario"
  | "unavailable_game";

type GuideContextValue = {
  guideKey: GoldLabGuideKey;
  setGuideKey: Dispatch<SetStateAction<GoldLabGuideKey>>;
  quickPlayContribution: ReactNode;
  setQuickPlayContribution: Dispatch<SetStateAction<ReactNode>>;
};

const NOOP_GUIDE_CONTEXT: GuideContextValue = {
  guideKey: "advanced_home",
  setGuideKey: () => undefined,
  quickPlayContribution: null,
  setQuickPlayContribution: () => undefined,
};

export const GoldLabGuideContext = createContext<GuideContextValue | null>(null);

export function useGoldLabGuide(): GuideContextValue {
  return useContext(GoldLabGuideContext) ?? NOOP_GUIDE_CONTEXT;
}
