# Gold Lab portable review walkthrough

The scientist and reviewer use separate local Seneca instances and separate data directories. The scientist's instance owns the study, saved retrieval observations and canonical seals. The reviewer receives only the assigned questions and candidate excerpts. Use a disposable study for rehearsal.

## Scientist

1. Open **Gold Lab → Scientific studies**, select the study and open **Review Runs**.
2. Select or create a reviewer identity. Enter a distinct run label and choose the full study or complete review groups.
3. Open the run and select **Export assignment** under **Offline collaboration** before making any local decisions. Send that file to the intended reviewer using your approved file-transfer method. Repeat with a separate run for each reviewer.
4. After receiving a response, reopen the originating run. Choose **Review response file**, attest that it came from the assigned reviewer and select **Import response**.
5. A progress response can be followed by a later file containing an exact extension of the same history. For a completed response, select **Mark review complete**, confirm, then select **Register scientific seal**. The seal identifies the exact judgments used by scientific operations.
6. Back in the study, **Scientific Analysis** supports agreement, consensus and calibration. Select the saved runs and explicitly approve a reference before calibration. Resolve a disputed overlap through a completed adjudication run when required.
7. In **Results**, open an individual run or a saved consensus. Select a completed seal and a baseline. **Compare all arms to baseline** shows directed comparisons with their paired denominators. Select a candidate or **Inspect** a comparison for family effects, linked-evidence sensitivity, completeness, costs and requirement-level observations. Use the saved agreement analysis for reviewer overlap and sensitivity.

## Reviewer

1. Open **Gold Lab → Offline review assignments**, select the assignment file and choose **Import assignment**.
2. Open **Question Check**. Decide whether each frozen question is suitable as written. The absence of a source seed is intentional. Keep intentionally unsupported controls when the question is suitable.
3. Judge excerpts in **Rapid Fire** or the approved **Evidence Sweep** presentation. Grade 0 means irrelevant, 1 means supporting and 2 means direct evidence. Use **Correct judgment** after a submission to preserve the original entry and its correction.
4. Resume through **Offline review assignments → Open or resume review** after closing the browser or restarting Seneca. A progress response can be exported before finishing.
5. After all assigned work is complete, choose **Mark review complete**, confirm and select **Download completed response**. Return that file to the scientist.

## Review-only startup for the local operator

Use the matching candidate frontend and backend. From an installed application directory, launch the standard Seneca server with a separate data directory and a free loopback port. Configure the launcher once so reviewer actions are browser-only.

```bash
OFFLINE_RAG_REVIEW_ONLY=1 \
OFFLINE_RAG_DATA_DIR=/absolute/path/to/separate-review-data \
OFFLINE_RAG_HTTP_HOST=127.0.0.1 \
OFFLINE_RAG_HTTP_PORT=48672 \
OFFLINE_RAG_UI_DIR=/absolute/path/to/matching/ui/dist \
.venv/bin/python -m offline_rag.api.server
```

Open `http://127.0.0.1:48672/gold-lab/assignments`. Review-only startup opens no embedding, reranking, generation or vector-index resources and restricts Gold Lab calls to imported assignments. Keep the review data directory to resume.

The assignment contains source excerpts. Treat both exchange files as study data. Their manifests detect file drift and bind the returned history to the issued assignment. Reviewer attribution for this workflow comes from the originating run and the scientist's explicit attestation.
