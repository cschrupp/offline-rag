import { Navigate, useNavigate, useLocation } from "react-router-dom";
import { useGoldLabRole } from "../features/goldLab/useGoldLabRole";
import { Button } from "../components/Button";
import { GoldResponseImport } from "../features/goldLab/shell/GoldResponseImport";

export function GoldLabHomePage({ response = false }: { response?: boolean }) {
  const navigate = useNavigate();
  const { search } = useLocation();
  const mode = useGoldLabRole();
  if (mode.isPending) return <p role="status">Opening Gold Lab…</p>;
  if (mode.data?.review_only) return <Navigate to="/gold-lab/assignments" replace />;
  if (!response && new URLSearchParams(search).has("workspace")) {
    return <Navigate to={`/gold-lab/quick-play${search}`} replace />;
  }
  return <div className="stack gold-lab-page">
    {response ? <section className="card stack">
      <Button variant="secondary" to="/gold-lab">Back to Gold Lab</Button>
      <h1>Import response</h1>
      <p>Choose the file returned by the reviewer. Seneca matches it to the originating review run.</p>
      <GoldResponseImport onImported={(result) => navigate(
        `/gold-lab/studies/${result.study_id}`, { state: { imported: result } },
      )} />
    </section> : <>
      <h1>Gold Lab</h1>
      <p>Scientific evaluation and expert review</p>
      <section className="card stack">
        <h2>Organize a scientific study</h2>
        <p>Manage independent reviews and evaluate their results.</p>
        <div className="row">
          <Button to="/gold-lab/studies">Scientific studies</Button>
          <Button variant="secondary" to="/gold-lab/responses/import">Import response</Button>
        </div>
      </section>
      <section className="card stack">
        <h2>Review an assignment</h2>
        <div className="row">
          <Button to="/gold-lab/assignments">My review assignments</Button>
          <Button variant="secondary" to="/gold-lab/assignments#import-assignment">Import assignment</Button>
        </div>
      </section>
      <div className="row">
        <Button variant="secondary" to="/gold-lab/quick-play">Quick Play</Button>
        <Button variant="secondary" to="/gold-lab/advanced">Advanced Gold Lab</Button>
      </div>
    </>}
  </div>;
}
