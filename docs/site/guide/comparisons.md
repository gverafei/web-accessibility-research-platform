# Paired comparisons

A comparison places stored pages into labeled groups. It helps inspect changes while keeping the identity of each source. Unmatched group means are not paired evidence.

## Create a comparison

Open **Comparisons** and add pages from the evaluations and accepted remediations of the current project. Give pages a group and select **Save new comparison**.

Each member has a name, Group 1, Group 2, a Pair ID and a Baseline mark. Pages with the same Pair ID form a pair when exactly one of them is the baseline. Use a pair for each original and its remediated version. For a stratified study, use one group field for the stratum.

## Measures

| Measure | Interpretation |
| --- | --- |
| Group mean | Description of that group's available measurements |
| Axe and IBM improvement | Baseline minus candidate |
| Lighthouse improvement | Candidate minus baseline |

The report shows group summaries, distributions, an original–remediated matrix by group and URL-level measurements. Check how many pages have each measurement before interpreting a mean.

Automated measurements support comparison; they do not establish conformance by themselves.

## Warnings are part of the comparison

A retained candidate can have valid measurements and still miss a target. Decide the inclusion rule for runs completed with warnings before comparing.

## Editing a study

Names, groups, Pair IDs, baseline and order can be edited without changing raw measurements. Drag rows to reorder them. Adding or removing pages changes the analysis.

The page list can be filtered by name, URL or Pair ID and shows 5–500 rows. Filtering does not remove pages from the analysis. Press Enter to save an edit, then select **Update charts**.

The comparison routes are in `web/app/routes/platform_comparisons.py`. See [statistics](statistics.md) for distribution summaries and [storage](../technical/storage.md) for record links.
