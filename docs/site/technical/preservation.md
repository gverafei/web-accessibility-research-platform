# Preservation measurements

Accessibility gains can accompany undesirable content, structure or interaction changes. A11yResearch records several preservation measures so a researcher can inspect that trade-off. None is a complete semantic or usability proof.

## Indicators and their roles

Source means the stored original; candidate means an evaluated repair. Counts
of tags, model tokens and pixels describe different things and must not be
treated as interchangeable.

| Indicator | What it measures | How it is calculated | What it is used for |
| --- | --- | --- | --- |
| Axe WCAG issues | Automated violation instances | Counts affected elements for each failed WCAG rule; excludes Best Practices. | Targets and acceptance. |
| Lighthouse score | Accessibility audits | Lighthouse's weighted accessibility score, 0 to 100. | Targets and acceptance. |
| IBM violations and status | IBM Equal Access findings | Violation count, and the share of checked elements without violations or items to review. | Targets and acceptance. |
| Text retention | Original words preserved | Words of the original's distinct texts found in the candidate; a repeated text counts once. | Preservation and candidate ranking. |
| Link retention | Original destinations preserved | Share of unique original link destinations present in the candidate. | Preservation and candidate ranking. |
| Image retention | Original images preserved | Share of unique original image URLs present; static size or encoding variants count as matches. | Preservation and candidate ranking. |
| Media/banner retention | Captured media preserved | Share of rendered media found in the candidate. | Preservation and candidate ranking. |
| Overall content retention | Combined summary | Averages the available text, link and image percentages; media is listed separately. | Report summary only. |
| Matching structural units | Shared HTML structure | Each opening and closing tag is one unit; units are matched in order. Attributes such as role and alt affect matching, not the count. | Input to DOM divergence. |
| DOM divergence | Unmatched structural units | Unmatched share across both pages. | Describes structural change, not content loss. |
| RGB visual similarity | Screenshot color resemblance | Crops and resizes both captures; averages color differences between corresponding pixels. | Tie-break for patching policies. |
| Axe and IBM violation reduction | Change against the original | Decrease as a percentage of the original count; an increase is negative. | Showing improvement or regression. |
| Lighthouse gap recovered | Points recovered towards 100 | Score gain as a percentage of the original shortfall. | Showing progress. |
| Distance to targets (internal) | Remaining shortfall | Excess over each limit, scaled. With limits of 5 issues and 90, results of 8 and 85 give 3/5 + 5/100 = 0.65. | Candidate ranking. |
| Time, cost and tokens | Resource use | Durations, provider charges and input/output tokens. | Accounting and limits. |

Missing measurements are not zero scores. See [evaluation metrics](evaluation.md) and [agent runtime](agent-runtime.md) for ranking and acceptance.

## Structural comparison

`dom_distance()` in `web/app/harness/html_tools.py` uses Python `SequenceMatcher`
with `autojunk=False`. Each opening or closing tag is one unit. Role, type,
ARIA naming/description/live attributes, alt, for and name are attached to
those units for matching; they do not add units. These sequence lengths are
the report's HTML structure counts, not a separate preservation score or the
evaluator's number of DOM element nodes.

For example, sequences of 1,816 and 1,604 units with 1,398 matches leave 418
and 206 unmatched units. Together, 624 of 3,420 units do not match: 18.25%
DOM divergence. The lengths alone cannot determine it. This compares ordered
sequences, not DOM tree-edit operations. `dom_change_summary()` separately
describes added/removed tags and accessibility attributes.

## Content and screenshot details

Word matching uses normalized words; it is not a visibility or meaning check.
Unique resource URLs avoid counting responsive duplicates twice. An empty set of
original resources gives 100% retention. A retained URL does not prove that the
resource loads, and retained words do not prove usable navigation. Inspect forms,
navigation, media and controls as well as percentages.

RGB comparison crops both images to their common upper region, at most 1,200
pixels high, converts to RGB and resizes to 128×96. It compares corresponding
pixels in these reduced images, not every full-resolution page pixel. The
mean absolute channel difference is scaled against the maximum difference of
255 to obtain a similarity percentage. Missing or unreadable screenshots have
no similarity value. It is not a trained perceptual metric or an interaction
test.

Dynamic resources and native forms can add warnings and refinement evidence.
Inspect each iteration rather than applying one content threshold to every run.

## Captured-widget replay

Rendered HTML can contain widget wrappers created by JavaScript, but it does not
retain the plugin's in-memory instance. Re-executing a content loader against
that populated HTML can duplicate slides or overwrite captured media.

`prepare_frozen_widget_replay()` in `web/app/remediation_content_contract.py`
handles recognized widgets. For a captured DOM it keeps the initialized state and
suspends the page's boot scripts. For response HTML it applies bounded adapters;
the carousel adapter is in `web/app/frozen_carousel_replay.py` with its
JavaScript file.

Ambiguous structures are left unchanged. Adapter use and warnings appear in
iteration evidence. This does not cover every widget library and does not measure
interaction equivalence. Inspect the candidate's controls and content as well as
its scores.

## Interpretation

Use measured target changes, content/destination retention, DOM changes, screenshots and manual inspection together. A small divergence can conceal a broken action; a regenerated layout can differ substantially while retaining the relevant information. Keep the intervention policy and recorded warnings visible when making comparisons.
