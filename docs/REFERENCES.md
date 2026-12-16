# Seneca — research and design references

**Updated:** 2026-12-16

**Repository baseline examined:** `2746f1376cebaa356f57f0c61b98b0735a257361`

**Status:** Annotated research catalog; not implementation authorization or scientific acceptance.

## Scope and use

This catalog consolidates references for Gold Lab's Guided Scientific Workflow (GSW01–GSW07), independent Review Runs, portable human review and retrieval evaluation. It also includes foundational IR/RAG literature relevant to the existing pipeline. It is a targeted bibliography, not an exhaustive audit of every Seneca dependency, model, or historical design decision.

External product documentation establishes observable interaction patterns, not empirical proof that those patterns work in Seneca. HCI guidance and scientific literature inform the design; Seneca-specific recommendations below are derived design hypotheses. Existing accepted contracts, artifact custody and Human Authority remain controlling. Links and bibliographic metadata were checked against public documentation or publication records on the update date; this is not a claim of full-text review of every paper or firsthand testing of every product.

## 1. Comparable scientific and annotation applications

| ID | Reference | Documented pattern | Proposed application to Seneca |
| --- | --- | --- | --- |
| UX-01 | Covidence, [How to get an overview of progress in your review](https://support.covidence.org/knowledge_base/topics/review-dashboard-updated). | Review dashboard organized into research stages. | Study-level progress, outstanding work, meaningful stage entry points (GSW01). |
| UX-02 | Covidence, [How to oversee a review and setup who does what](https://support.covidence.org/help/team-settings). | Team progress and individual reviewer contributions. | Distinguish overall study coverage from a particular run's progress (GSW01, GSW03). |
| UX-03 | Covidence, [Can I export the voting history and/or records of conflicts?](https://support.covidence.org/knowledge_base/topics/can-i-export-voting-history-slash-records-of-conflicts). | Review history and inter-rater reliability export. | Inspect independent judgments and agreement provenance; retain original history (GSW05). |
| UX-04 | Rayyan, [Getting Started with Rayyan](https://help.rayyan.ai/hc/en-us/articles/22697630697617-Getting-Started-with-Rayyan). | Import-to-export review workflow. | Explain the whole scientific collaboration loop on the landing page and study overview (GSW01–03). |
| UX-05 | Rayyan, [How to Use Blind Mode in Rayyan](https://help.rayyan.ai/hc/en-us/articles/17460918624145-How-to-Use-Blind-Mode-in-Rayyan) and [How to Resolve Screening Conflicts in Rayyan](https://help.rayyan.ai/hc/en-us/articles/25316026225041-How-to-Resolve-Screening-Conflicts-in-Rayyan). | Separate independent screening from conflict reconciliation. | Keep reviewers blind; explain agreement and adjudication to the scientist after collection (GSW04–05). |
| UX-06 | Argilla, [Annotate datasets](https://docs.argilla.io/latest/how_to_guides/annotate/). | Expandable annotation guidelines, progress, compact layout, keyboard shortcuts. | Restore contextual guidance; support long-duration annotation without navigating away from evidence (GSW02, GSW06). |
| UX-07 | Label Studio, [Label and annotate data](https://labelstud.io/guide/labeling/) and [Project settings](https://labelstud.io/guide/project_settings). | Continuous labeling stream and configurable project instructions. | Guide reviewers to eligible tasks with visible rubric, saved feedback and resumption (GSW02, GSW04, GSW06). |
| UX-08 | MLflow, [ML Experiment Tracking](https://mlflow.org/docs/latest/ml/tracking/) and [Tracking Quickstart](https://mlflow.org/docs/latest/ml/getting-started/quickstart/). | Experiment/run organization, logged metrics, parameters and artifacts. | Make Results begin with the selected scientific reference, comparison and reproducible provenance (GSW05). |

Do not copy the domain-specific screening rules, permission models, scoring algorithms, or cloud architecture of these applications. Covidence and Rayyan address literature selection, while Seneca evaluates relevance of candidate evidence for frozen questions. The analogies are about workflow and information architecture.

## 2. Human-computer interaction and accessibility

| ID | Reference | Design relevance |
| --- | --- | --- |
| HCI-01 | Nielsen Norman Group, [10 Usability Heuristics for User Interface Design](https://www.nngroup.com/articles/ten-usability-heuristics/). | Visible system status, recognition over recall, user language, error recovery, contextual documentation. |
| HCI-02 | Nielsen Norman Group, [8 Design Guidelines for Complex Applications](https://www.nngroup.com/articles/complex-application-design/). | Reduce unnecessary complexity without removing professional functionality. |
| HCI-03 | Nielsen Norman Group, [10 Usability Heuristics Applied to Complex Applications](https://www.nngroup.com/articles/usability-heuristics-complex-applications/). | Apply usability principles to domain-specific expert workflows; make actions understandable in context. |
| HCI-04 | Nielsen Norman Group, [Help and Documentation (Usability Heuristic #10)](https://www.nngroup.com/articles/help-and-documentation/) and [Onboarding Tutorials vs. Contextual Help](https://www.nngroup.com/articles/onboarding-tutorials/). | Prefer concise help during the relevant activity; provide revisitable guidance rather than reliance on mandatory tours. |
| HCI-05 | Nielsen Norman Group, [Designing Empty States in Complex Applications: 3 Guidelines](https://www.nngroup.com/articles/empty-state-interface-design/). | Explain why Results or analysis are not yet available and offer a meaningful recovery/next action. |
| HCI-06 | GOV.UK Design System, [Complete multiple tasks](https://design-system.service.gov.uk/patterns/complete-multiple-tasks/) and [Task list](https://design-system.service.gov.uk/components/task-list/). | Organize multisession work with visible task status and grouped activities. Prefer a dependency-aware dashboard to a forced wizard. |
| HCI-07 | IBM Carbon Design System, [Progress indicator — Guidelines](https://www.carbondesignsystem.com/building-blocks/core/components/progress-indicator/guidelines) and [Tabs — Guidelines](https://www.carbondesignsystem.com/building-blocks/core/components/tabs/guidelines). | Distinguish truly linear flows from independent content sections. Do not imply that consensus or calibration is mandatory before individual evaluation. |
| HCI-08 | GOV.UK Design System, [Error message](https://design-system.service.gov.uk/components/error-message/) and [Error summary](https://design-system.service.gov.uk/components/error-summary/). | Actionable input errors with accessible feedback. Distinguish wrong-instance/custody problems from invalid input and do not imply a refresh resolves ownership. |
| HCI-09 | Polson, P. G., Lewis, C., Rieman, J., & Wharton, C. (1992). [Cognitive walkthroughs: a method for theory-based evaluation of user interfaces](https://www.sciencedirect.com/science/article/pii/002073739290039N). *International Journal of Man-Machine Studies*. | Foundational task-based evaluation of learning through exploration. |
| HCI-10 | Wharton, C., Rieman, J., Lewis, C., & Polson, P. (1994). The cognitive walkthrough method: A practitioner's guide. See [Usability Body of Knowledge — Cognitive Walkthrough](https://www.usabilitybok.org/cognitive-walkthrough/) for bibliographic context and method. | At each task step examine goal, action visibility, association with goal, and feedback. |
| HCI-11 | Nielsen Norman Group, [Evaluate Interface Learnability with Cognitive Walkthroughs](https://www.nngroup.com/articles/cognitive-walkthroughs/). | Practical inspection method; complements, rather than replaces, novice-user observation. |
| HCI-12 | W3C (2023), [Web Content Accessibility Guidelines (WCAG) 2.2](https://www.w3.org/TR/2023/REC-WCAG22-20231005/). | Target keyboard access (2.1.1), reflow (1.4.10), focus order (2.4.3), focus visibility (2.4.7), focus not obscured (2.4.11), consistent help (3.2.6), error identification/suggestion (3.3.1/3.3.3), and status messages (4.1.3). This is a design target, not a conformance claim. |
| HCI-13 | W3C, [Understanding Reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow) and [Understanding Focus Not Obscured (Minimum)](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum). | A sticky guide must not cover content or focus; support compact/drawer presentation at narrow widths. |

## 3. Human review and scientific evaluation methodology

| ID | Reference | Relevance and limits |
| --- | --- | --- |
| SCI-01 | Cochrane Handbook, [Chapter 4: Searching for and selecting studies](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-04). | Independent decisions, documented eligibility and disagreement handling. Methodological analogue, not a requirement to apply medical review standards verbatim to IR. |
| SCI-02 | Cohen, J. (1968). Weighted kappa: nominal scale agreement with provision for scaled disagreement or partial credit. *Psychological Bulletin*, 70(4), 213–220. [DOI](https://doi.org/10.1037/h0026256). | Foundation for weighted Cohen's kappa. Seneca's existing linear ordinal weights are a separately specified contract. |
| SCI-03 | Artstein, R., & Poesio, M. (2008). [Inter-Coder Agreement for Computational Linguistics](https://aclanthology.org/J08-4004/). *Computational Linguistics*, 34(4). | Agreement measurement, assumptions and interpretation; agreement is not proof of correctness. |
| SCI-04 | [Analyzing Dataset Annotation Quality Management in the Wild](https://aclanthology.org/2024.cl-3.1/) (2024), *Computational Linguistics*. | Empirical study of annotation management, agreement, adjudication and validation reporting. Useful for methodological instructions and reviewer qualification. |
| SCI-05 | [Counting on Consensus: Selecting the Right Inter-Annotator Agreement Metric for NLP Annotation and Evaluation](https://aclanthology.org/2026.lrec-1.347/) (2026), LREC. | Recent discussion of metric choice, transparent reporting and disagreement analysis. Reading for future evaluation; no change to accepted metrics is implied. |
| SCI-06 | [Who Annotates in NLP? A Large-scale Assessment of Human Annotation Reporting between 2018 and 2025](https://aclanthology.org/2026.emnlp-main.396/) (2026), EMNLP. | Recent evidence of reporting gaps in reviewer expertise, training, adjudication and agreement; informs scientist-side provenance and study documentation. No new personal-data collection is mandated. |
| IR-01 | NIST, [TREC Data — English Relevance Judgements](https://trec.nist.gov/data/reljudge_eng.html). | Pooled relevance judgments provide precedent for frozen candidate assessment. Pooled evidence is not exhaustive ground truth for an entire corpus. |
| IR-02 | Järvelin, K., & Kekäläinen, J. (2002). Cumulated gain-based evaluation of IR techniques. *ACM TOIS*, 20(4), 422–446. [DOI](https://doi.org/10.1145/582415.582418). | Graded relevance and rank-sensitive cumulative-gain measures; foundation for nDCG reporting. |
| IR-03 | Buckley, C., & Voorhees, E. M. (2004). Retrieval Evaluation with Incomplete Information. *SIGIR 2004*. [NIST publication record](https://www.nist.gov/publications/retrieval-evaluation-incomplete-information); [DOI](https://doi.org/10.1145/1008992.1009000). | Incomplete relevance assessments require careful interpretation. Preserve explicit zeros, unjudged candidates and evaluation populations; do not silently claim exhaustive recall. |
| IR-04 | Thakur, N., Reimers, N., Rücklé, A., Srivastava, A., & Gurevych, I. (2021). [BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models](https://datasets-benchmarks-proceedings.neurips.cc/paper_files/paper/2021/hash/65b9eea6e1cc6bb9f0cd2a47751a186f-Abstract-round2.html). NeurIPS Datasets and Benchmarks. | Comparative retrieval evaluation across heterogeneous datasets. Does not establish generalizability from one ICS study. |
| IR-05 | Robertson, S., & Zaragoza, H. (2009). The Probabilistic Relevance Framework: BM25 and Beyond. [DOI](https://doi.org/10.1561/1500000019). | Lexical retrieval foundation; context for the hybrid retrieval contrast. |
| IR-06 | Cormack, G. V., Clarke, C. L. A., & Büttcher, S. (2009). Reciprocal rank fusion outperforms condorcet and individual rank learning methods. *SIGIR 2009*. [DOI](https://doi.org/10.1145/1571941.1572114). | Rank-fusion foundation; not a claim that RRF wins in Seneca's frozen experiment. |
| IR-07 | Lewis, P., et al. (2020). [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://papers.nips.cc/paper/2020/hash/6b493230205f780e1bc26945df7481e5-Abstract.html). NeurIPS 33. | Foundational RAG research; contextualizes retrieval as a component of grounded generation, not proof of Seneca's generation performance. |

## 4. Research-to-design traceability

These are proposed design implications, not new scientific authority or completed UX qualification.

| Finding / proposed correction | References | Observable acceptance evidence |
| --- | --- | --- |
| GSW01: Objective-oriented study dashboard | UX-01, UX-02, UX-04, HCI-01–03, HCI-06–07 | Research question, current study state, required/optional activities and next action are clear from Overview. Individual evaluation remains available without mandatory consensus. |
| GSW02: Contextual guide | UX-06–07, HCI-04–05, HCI-12–13 | Existing guide reused on every ordinary Gold Lab route; content varies with role, activity and state; essential eligibility restrictions remain in main content even when collapsed. |
| GSW03: Clear scientific concepts and transfer | UX-01–04, HCI-01, HCI-08 | User can explain study/run/assignment/response; distinguish local review from portable transfer; identify the originating instance and recover from wrong-instance import without violating custody. |
| GSW04: Role-aware workflows | UX-05–07, SCI-01, SCI-04 | Reviewer sees only authorized assigned evidence and rubric, not retrieval arms or other reviewers' decisions; scientist can manage scope and inspect provenance. |
| GSW05: Analysis and Results | UX-03, UX-08, SCI-02–06, IR-01–04 | Individual, agreement, calibration and consensus paths state prerequisites and outputs. Results identify selected reference, comparison direction, depth and paired population. Distinguish incomplete/unknown observations from measured zero. |
| GSW06: Long-duration review | UX-06–07, HCI-01, HCI-12–13 | Progress separately identifies Question Check, judgments, exclusions and pending work. Save/resume and correction behavior remain canonical; completing a review is distinct from ending a session. |
| GSW07: Cognitive walkthrough | HCI-09–13 | For each scientist/reviewer task, record intended goal, discoverable action, goal-action association and interpretable feedback. Record unassisted completion, help requests, misnavigation and recovery; verify keyboard and narrow-screen behavior. |

## 5. Seneca-specific implementation evidence and guardrails

At the examined integrated revision, [GoldLabGuide.tsx](https://github.com/cschrupp/offline-rag/blob/2746f1376cebaa356f57f0c61b98b0735a257361/ui/src/features/goldLab/guide/GoldLabGuide.tsx#L608-L614) deliberately hides the existing guide on Gold Lab home, scientific studies, offline assignments, response import and the reviewer-facing campaign overview. [GoldLabGuideContext.ts](https://github.com/cschrupp/offline-rag/blob/2746f1376cebaa356f57f0c61b98b0735a257361/ui/src/features/goldLab/guide/GoldLabGuideContext.ts) already supplies contextual guide state. Extend these existing seams rather than build another help framework.

- [Review Run qualification](evidence/gold-lab-review-runs/QUALIFICATION.md): independent run identity, scoped judgments, agreement, consensus and lifecycle custody.
- [Portable Review qualification](evidence/gold-lab-portable-review/QUALIFICATION.md): assignment/response custody, offline runtime, Human walkthrough, integration limitations.
- [Portable Review walkthrough](evidence/gold-lab-portable-review/WALKTHROUGH.md): current file exchange and installed-workstation launch procedure. It is a description of the accepted implementation, not the proposed GSW UX.
- [Gold Lab Games pedagogy design](slice16g_gold_lab_games_pedagogy_design.md) and [BETA-GAME-02 experience](beta_game_02_experience.md): historical UI and scientific task contracts. Current accepted presentation policy and later scoped qualification control actual availability.
- [Benchmark methodology](benchmark_methodology.md), [retrieval evaluation](slice9_retrieval_evaluation.md), [human review](slice9e_human_review.md), and [dataset guidelines](dataset_guidelines.md): existing methodology.
- [Backlog](BACKLOG.md) and [roadmap](../ROADMAP.md): authoritative planning/status records. This bibliography changes neither.

The Human dress rehearsal displays 43 frozen review groups and 1,995 candidate evidence judgments (2,038 initial tasks including Question Check). Use this actual workload to assess interface comprehension and resumption. Do not prepopulate or treat rehearsal labels as expert evidence. The frozen experiment remains the authority for objectives, configurations and planned comparisons; absent metadata must be marked unavailable rather than invented. Guidance should not reveal the scientist's retrieval arm information to blinded reviewers.

Use canonical task/ledger/seal state to derive UI progress. Do not add an independent workflow database, change scientific metrics, bypass assignment-origin checks, or automatically register consensus. Reference inclusion does not authorize implementation, merge, deployment, release packaging, or modification of any study artifact.

## 6. Maintenance convention

Use stable IDs above in design proposals and qualification reports. Prefer primary standards, original publications and first-party product documentation. Add access date for living documents, DOI or stable publication identifier where available, and a concise note distinguishing documented evidence from proposed adaptation. Keep superseded links with their historical context if necessary; do not silently rewrite accepted design authority. Add future research here when it materially informs a Seneca decision, rather than indiscriminately collecting papers.

## 7. Semantic profile redesign — technical document discovery and terminology (2026-12-13)

Research informing the discovery-first profile redesign. These are annotated references, not a systematic review, production authority, or proof of Seneca efficacy. External benchmark results remain study-specific. Living documentation is linked at its public source; this bibliography does not imply a new full-text audit of all publications.

| ID | Reference | Relevance and limits |
| --- | --- | --- |
| SSC-REF-01 | DCMI, [Application Profile Guidelines](https://www.dublincore.org/specifications/dublin-core/application-profile-guidelines/) and [Metadata Terms](https://www.dublincore.org/specifications/dublin-core/dcmi-terms/). | Functional resource description and metadata usage rules. |
| SSC-REF-02 | NASA, [NASA Thesaurus](https://sti.nasa.gov/nasa-thesaurus/) and NTRS examples [19930008045](https://ntrs.nasa.gov/citations/19930008045), [20000056724](https://ntrs.nasa.gov/citations/20000056724). | Separate scientific resource descriptions and controlled vocabulary. |
| SSC-REF-03 | W3C, [SKOS Reference](https://www.w3.org/TR/skos-reference/) (2009). | Concept identities, preferred/alternative labels and typed semantic relations. |
| SSC-REF-04 | ISO, [ISO 25964-1:2011](https://www.iso.org/standard/53657.html). | Thesauri for information retrieval; published standard description, not a compliance assessment. |
| SSC-REF-05 | NLM, [MeSH](https://www.nlm.nih.gov/mesh/meshhome.html), [MEDLINE indexing](https://www.nlm.nih.gov/bsd/indexing/index.html). | Controlled subject descriptors and indexing; medical analogy, not an oilfield vocabulary. |
| SSC-REF-06 | OASIS, [DITA 1.3 short description](https://docs.oasis-open.org/dita/dita/v1.3/csprd01/part1-base/langRef/base/shortdesc.html). | Concise topic purpose; 50-word guidance is specific to the DITA element. |
| SSC-REF-07 | [S1000D](https://s1000d.org/?page_id=101). | Technical content separated from identification, status and applicability. |
| SSC-REF-08 | Energistics, [PWLS v4.0](https://energistics.org/practical-well-log-standard), [Curve Catalog](https://curves.energistics.org/), [Baker Hughes curves](https://curves.energistics.org/catalog/Baker_Hughes/curves/) and [curves within tools](https://curves.energistics.org/catalog/Baker_Hughes/curves_within_tools/). | Distinguish normative PWLS v4.0 from the separate informative community-maintained Curve Catalog. Pin standard version and catalog revision/content digest for future mappings; do not assume full coverage of legacy mnemonics or acquisition parameters. |
| SSC-REF-09 | Elastic, [GenAI for Customer Support — Part 2: Building a Knowledge Library](https://www.elastic.co/search-labs/blog/genai-customer-support-building-a-knowledge-library) (2024). | Semantic title/summary retrieval plus lexical source content; deployed architecture, not controlled Seneca evidence. |
| SSC-REF-10 | Anthropic, [Contextual Retrieval](https://www.anthropic.com/research/contextual-retrieval) (2024). | Short chunk-specific contextualization, distinct from shared section concatenation. |
| SSC-REF-11 | [DAPR](https://aclanthology.org/2024.acl-long.236/) (ACL 2024). | Non-generative document-aware passage representation comparator. Do not assume title/section context resolves every retrieval failure; compare against unchanged-passage and matched representation controls. |
| SSC-REF-12 | [MC-indexing](https://aclanthology.org/2024.findings-emnlp.150/) (EMNLP Findings 2024). | Independent text, keyword and summary views. |
| SSC-REF-13 | [When do Generative Query and Document Expansions Fail?](https://aclanthology.org/2024.findings-eacl.134/) (EACL Findings 2024). | Expansion may degrade strong retrievers; assess discriminative utility. |
| SSC-REF-14 | [KPEval](https://aclanthology.org/2024.findings-acl.117/) (ACL Findings 2024). | Reference agreement, faithfulness, diversity and utility of keyphrases. |
| SSC-REF-15 | [Structural Information Representation for Retrieval over Hierarchical Technical Documents](https://doi.org/10.3390/electronics15184190) (Electronics 2026). | Technical standards: document, section and passage representation tradeoffs. |
| SSC-REF-16 | [TechDocRAG](https://doi.org/10.3390/ai7050161) (AI 2026). | Architectural reference for technical-document relations and evidence. The reported generator comparison uses Gemini-3.1-Flash-Lite-Preview; implementation and derived materials are available from the authors on request and are not an independently runnable Seneca baseline here. The identifier-corruption result (including deterioration beyond roughly 10% in that study) is setup-specific, not a universal parsing threshold. |
| SSC-REF-17 | [RAPTOR](https://arxiv.org/abs/2401.18059) (2024). | Hierarchical abstraction; optional future comparison. |
| SSC-REF-18 | [Late Chunking](https://arxiv.org/abs/2409.04701) (2024). | Explicit research comparator for contextual embeddings without generated descriptions. First verify that the selected embedding adapter exposes token-level representations and supports pooling over original passage spans; otherwise document a bounded feasibility deferral. |
| SSC-REF-19 | Microsoft, [GraphRAG indexing](https://microsoft.github.io/graphrag/index/overview/). | Entity and relationship indexing; remains deferred absent independent evidence that simpler source-native and retrieval baselines are insufficient. |
| SSC-REF-20 | Elastic, [Combined fields query](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-combined-fields-query). | Explicit field-aware lexical scoring; avoid altering original BM25 indiscriminately. |
| SSC-REF-21 | DLF, [Metadata Assessment Framework](https://dlfmetadataassessment.github.io/projects/framework/). | Evaluate accuracy, consistency, completeness and discovery fitness. |
| SSC-REF-22 | Liu et al., [Lost in the Middle](https://arxiv.org/abs/2307.03172) (TACL 2024). | Context capacity is not equivalent to effective information use. |
| SSC-REF-23 | [JSONSchemaBench](https://arxiv.org/abs/2501.10868) (2025). | Qualification of actual structured-output constraints, schema coverage and efficiency; grammar acceptance does not establish semantic validity. |
| SSC-REF-24 | Docling, [Heading hierarchy](https://docling-project.github.io/docling/usage/heading_levels/). | Upstream heading-hierarchy capability to monitor. Confirm the installed/locked version before consuming it; no dependency upgrade is implied. |

Retain IR-01–07 as existing retrieval foundations. External vocabulary mapping is a distinct, versioned activity; source-only metadata comparisons must not silently introduce external definitions. No source-specific proprietary text or model output belongs in this bibliography.
