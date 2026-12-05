import { describe, expect, it } from "vitest";
import { APPROVED_PRESENTATIONS_V1 } from "../features/goldLab/policy/approvedPresentations.v1";
import {
  CHUNK_DUEL_GAME_ID,
  CHUNK_DUEL_PRESENTATION_ID,
  EVIDENCE_SWEEP_GAME_ID,
  EVIDENCE_SWEEP_LINEAR_LIST_PRESENTATION_ID,
  EVIDENCE_SWEEP_PRESENTATION_ID,
  QUESTION_CHECK_GAME_ID,
  QUESTION_CHECK_PRESENTATION_ID,
  RAPID_FIRE_GAME_ID,
  RAPID_FIRE_PRESENTATION_ID,
  candidatePresentationForGame,
  isAllowProduction,
} from "../features/goldLab/policy/presentations";

const QC_RF = [
  {
    game_id: "goldgame_question_check_v1",
    presentation_id: "goldpres_question_check_source_panel_v1",
    disposition: "ALLOW_PRODUCTION",
  },
  {
    game_id: "goldgame_rapid_fire_v1",
    presentation_id: "goldpres_rapid_fire_single_card_v1",
    disposition: "ALLOW_PRODUCTION",
  },
  {
    game_id: "goldgame_evidence_sweep_v1",
    presentation_id: "goldpres_evidence_sweep_spatial_grid_5_v1",
    disposition: "ALLOW_PRODUCTION",
  },
] as const;

describe("16G-I3 approved-presentations policy", () => {
  it("allows spatial Evidence Sweep and denies Chunk Duel while QC and RF are ALLOW_PRODUCTION", () => {
    expect([...APPROVED_PRESENTATIONS_V1]).toEqual([...QC_RF]);
    expect(Object.isFrozen(APPROVED_PRESENTATIONS_V1)).toBe(true);
    expect(Object.isFrozen(APPROVED_PRESENTATIONS_V1[0])).toBe(true);
    expect(Object.isFrozen(APPROVED_PRESENTATIONS_V1[1])).toBe(true);
    expect(
      isAllowProduction(QUESTION_CHECK_GAME_ID, QUESTION_CHECK_PRESENTATION_ID),
    ).toBe(true);
    expect(
      isAllowProduction(RAPID_FIRE_GAME_ID, RAPID_FIRE_PRESENTATION_ID),
    ).toBe(true);
    expect(isAllowProduction(EVIDENCE_SWEEP_GAME_ID, EVIDENCE_SWEEP_PRESENTATION_ID)).toBe(true);
    expect(isAllowProduction(CHUNK_DUEL_GAME_ID, CHUNK_DUEL_PRESENTATION_ID)).toBe(false);
    expect(
      isAllowProduction(
        EVIDENCE_SWEEP_GAME_ID,
        EVIDENCE_SWEEP_LINEAR_LIST_PRESENTATION_ID,
      ),
    ).toBe(false);
  });

  it("exposes frozen I3 candidate identities", () => {
    expect(candidatePresentationForGame("evidence_sweep")).toEqual({
      gameId: EVIDENCE_SWEEP_GAME_ID,
      presentationId: EVIDENCE_SWEEP_PRESENTATION_ID,
    });
    expect(candidatePresentationForGame("chunk_duel")).toEqual({
      gameId: CHUNK_DUEL_GAME_ID,
      presentationId: CHUNK_DUEL_PRESENTATION_ID,
    });
  });
});
