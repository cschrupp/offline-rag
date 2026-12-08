# Two-expert scientific study walkthrough

This guide uses the Find the Evidence study in Gold Lab to collect two independent reviews, inspect their agreement, create a consensus reference when appropriate, and evaluate the recorded retrieval methods.

## Before you begin

Use the same scientist installation that owns the study for both assignment exports and both response imports. Each expert can review on a separate Seneca Offline Review installation. Keep each expert's assignment and returned response paired with its run label. Reviewer labels record attribution. They do not grant access.

The current rehearsal run `Full FTE dress rehearsal — not expert evidence` is assigned to the rehearsal reviewer. For two experts, create two new Review Runs with separate reviewer identities. Do not reuse the rehearsal identity or run.

## Create and export the two assignments

1. Open Gold Lab, then **Scientific studies**, and select **Find the Evidence — Human dress rehearsal**.
2. Open **Review Runs** and choose **New review run**.
3. Create or select the first expert's reviewer identity. Give the run a clear label, such as `Expert 1 — full review`. Leave the group scope at the full study if both experts should review the same population.
4. Choose **Create and export assignment**. Save the downloaded assignment JSON and send it to Expert 1 using your normal file-sharing method.
5. Repeat with a distinct reviewer identity and run label for Expert 2. Export and send that assignment separately.

Each run has its own identity and judgment history. The two reviewers should work independently and should not compare grades before completing their reviews.

## Expert review and response files

On each expert's Seneca Offline Review installation:

1. Open **Gold Lab → My review assignments** and import that expert's assignment file.
2. Read the frozen-question instructions. Question Check asks whether the question is suitable for judging evidence. It does not ask the reviewer to answer the question.
3. Complete Question Check, then grade the displayed source passages for accepted questions. A grade of `0` means the passage does not support the question. It is an explicit judgment and must be submitted like grades `1` and `2`.
4. Use **End session** to pause and resume later. When all assigned work is complete, choose **Complete review** and download the completed response JSON.
5. Return that response file to the scientist who exported the matching assignment.

The reviewer can resume an imported assignment on that installation. The response belongs to the originating scientist's installation and Review Run.

### Rehearse with your own exported assignment

1. In the scientist workspace, open **My review assignments**, select your exported assignment and choose **Import assignment**.
2. When Seneca identifies the run already held in this workspace, choose **Open reviewer environment** beside the message. On a workstation with the desktop launcher registered, confirm the browser prompt if it appears. If your browser cannot open the link, use **Seneca Offline Review** from the application menu.
3. In the **Offline reviewer** workspace, select the same file again. The launch link starts the reviewer app. The file chooser is the point at which you transfer the assignment.
4. Resume from **Your assignments** when returning later. Import the completed response from the original scientist study's **Review Runs** tab when ready.

## Import both responses

For each expert's run, return to the originating study's **Review Runs** tab, find the matching reviewer and run label, and choose **Import response**. Select the returned response file and confirm that it came from the assigned reviewer.

If an import reports that the originating campaign cannot be found, no judgments were imported. Return to the scientist installation that exported that assignment and import the response there. Do not create a replacement run to work around the origin check.

After both imports, verify that both runs show complete progress and the expected reviewer labels. Open each run's task progress before saving it.

## Save the reviews and inspect agreement

1. For each completed run, choose **Evaluate review** and then **Save review and open Results**. This saves an immutable record of that run's completed judgments for reproducible analysis.
2. Open the study's **Scientific Analysis** tab and choose **Measure reviewer agreement**.
3. Select the two saved expert reviews and generate the agreement report.

Review the assigned overlap, jointly judged passages, exclusions, unjudged counts, exact agreement, grade confusion matrix, and linear weighted Cohen's kappa. Agreement measures consistency over the jointly judged evidence. It does not establish that the reviewers are correct. A small overlap limits interpretation, and kappa can be undefined when the overlap or grade distribution does not support its calculation.

## Build a consensus reference when needed

Choose **Build a consensus reference** and select one saved run per reviewer. Unanimous grades in the assigned population can form consensus. Disputed grades require a separate completed adjudication run. Seneca preserves the experts' original judgments and records any adjudication separately. It does not average or replace the original grades.

If the reviews disagree, inspect the disputed question and passages before deciding whether adjudication is warranted. Consensus is a new relevance reference, not an agreement score.

## Evaluate the retrieval methods

Open the study's **Results** tab and select either an individual saved review or a completed consensus review as the relevance reference. For Find the Evidence, select a planned research question:

| Research question | Comparison |
| --- | --- |
| Does query prompting improve dense retrieval? | B compared with A |
| What does hybrid fusion contribute? | C compared with B |
| What does BGE reranking contribute? | D compared with C |
| Does query prompting improve the full retrieval pipeline? | D compared with E |

The baseline and candidate fields should fill from the selected planned comparison. Select **Evaluate candidate against baseline** to run it. The difference is candidate minus baseline.

Read the paired population, comparable depth, successful and failure-adjusted metrics, missing and failed executions, family effects, linked-evidence sensitivity, and comparable recorded costs. An unavailable metric is different from a measured zero. A recommendation recorded from these results is a scientific disposition. It does not change Seneca's live retrieval configuration.

## Save and share the results

Gold Lab saves scientific reviews and analysis records in the scientist installation. Keep the study and reviewer response JSON files with your project records. The current portable workflow exports assignments and reviewer responses. It does not export a Results report as a portable package or import a Results package into another Seneca installation. To share an observed comparison, use the Results page's browser print/save-to-PDF function and retain the study identity, selected review or consensus, and directed contrast with the report.

Calibration in Scientific Analysis compares one review with a saved review explicitly designated as a calibration reference. The approving person's name records responsibility for that designation. Calibration assesses reviewer consistency against that reference. It does not tune the RAG application's retrieval settings.

## Keep test reviews separate

The run `Results UI test only — synthetic grades` contains deliberately synthetic grade patterns used to exercise the Results interface. Do not select it as expert evidence, calibration reference, consensus input, or a basis for retrieval recommendations. Use only the two completed expert runs for the two-expert analysis.
