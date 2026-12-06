import { GoldLabHomePage } from "../pages/GoldLabHomePage";
import { GoldLabPortablePage } from "../pages/GoldLabPortablePage";
import { GoldLabStudiesPage, GoldLabStudyPage } from "../pages/GoldLabStudiesPage";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "../components/AppShell";
import { EngineeringArchitecturePage } from "../pages/EngineeringArchitecturePage";
import { EngineeringEvaluationPage } from "../pages/EngineeringEvaluationPage";
import { EngineeringSummaryPage } from "../pages/EngineeringSummaryPage";
import { GoldLabCalibrationPage } from "../pages/GoldLabCalibrationPage";
import { GoldLabCampaignPage } from "../pages/GoldLabCampaignPage";
import { GoldLabContributionPage } from "../pages/GoldLabContributionPage";
import { GoldLabPage } from "../pages/GoldLabPage";
import { GoldLabQuickPlayPage } from "../pages/GoldLabQuickPlayPage";
import { GoldLabPresentationReviewPage } from "../pages/GoldLabPresentationReviewPage";
import { GoldLabProjectPage } from "../pages/GoldLabProjectPage";
import { GoldLabTrainingPage } from "../pages/GoldLabTrainingPage";
import { GoldLabTrainingScenarioPage } from "../pages/GoldLabTrainingScenarioPage";
import { GoldLabWorkPage } from "../pages/GoldLabWorkPage";
import { GoldLabGuideRoute } from "../features/goldLab/guide/GoldLabGuide";
import { NotFoundPage } from "../pages/NotFoundPage";
import { RootEntryGate } from "../pages/RootEntryGate";
import { SettingsPage } from "../pages/SettingsPage";
import { WelcomePage } from "../pages/WelcomePage";
import { WorkspaceLibraryPage } from "../pages/WorkspaceLibraryPage";
import { WorkspacePage } from "../pages/WorkspacePage";

export function AppRouter() {
  return (
    <Routes>
      <Route path="/welcome" element={<WelcomePage />} />
      <Route element={<AppShell />}>
        <Route index element={<RootEntryGate />} />
        <Route path="workspaces" element={<WorkspaceLibraryPage />} />
        <Route path="workspaces/:workspaceId" element={<WorkspacePage />} />
        <Route element={<GoldLabGuideRoute />}>
          <Route path="gold-lab" element={<GoldLabHomePage />} />
          <Route path="gold-lab/quick-play" element={<GoldLabQuickPlayPage />} />
          <Route path="gold-lab/responses/import" element={<GoldLabHomePage response />} />
          <Route path="gold-lab/assignments" element={<GoldLabPortablePage />} />
          <Route path="gold-lab/studies" element={<GoldLabStudiesPage />} />
          <Route path="gold-lab/studies/:campaignId" element={<GoldLabStudyPage />} />
          <Route path="gold-lab/advanced" element={<GoldLabPage />} />
          <Route
            path="gold-lab/projects/:projectId"
            element={<GoldLabProjectPage />}
          />
          <Route
            path="gold-lab/campaigns/:campaignId"
            element={<GoldLabCampaignPage />}
          />
          <Route
            path="gold-lab/campaigns/:campaignId/work"
            element={<GoldLabWorkPage />}
          />
          <Route
            path="gold-lab/campaigns/:campaignId/presentation-review"
            element={<GoldLabPresentationReviewPage />}
          />
          <Route
            path="gold-lab/campaigns/:campaignId/contribution"
            element={<GoldLabContributionPage />}
          />
          <Route
            path="gold-lab/campaigns/:campaignId/calibration"
            element={<GoldLabCalibrationPage />}
          />
          <Route
            path="gold-lab/campaigns/:campaignId/training"
            element={<GoldLabTrainingPage />}
          />
          <Route
            path="gold-lab/campaigns/:campaignId/training/scenario"
            element={<GoldLabTrainingScenarioPage />}
          />
        </Route>
        <Route
          path="engineering"
          element={<Navigate to="/engineering/summary" replace />}
        />
        <Route
          path="engineering/evaluation"
          element={<Navigate to="/engineering/evidence" replace />}
        />
        <Route
          path="engineering/summary"
          element={<EngineeringSummaryPage />}
        />
        <Route
          path="engineering/evidence"
          element={<EngineeringEvaluationPage />}
        />
        <Route
          path="engineering/architecture"
          element={<EngineeringArchitecturePage />}
        />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
