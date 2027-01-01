# Changes

## 1.1.0

### Added

- Projects: separate studies in one installation.
- IBM Equal Access as a third evaluator.
- Frozen copies that reproduce each acquired page without the live site.
- Optional verification of acquired and remediated interfaces with a decision model.
- Six intervention policies (P0–P5), including one in which a decision model selects each step.
- WCAG version, level and screen size for each acquisition.
- Checks of content, keyboard reach and legibility before a candidate is retained.
- Limits of cost, time and candidates for each page, and an activity log of the model calls.

### Changed

- The Compose project is named `a11yresearch` and has its own database. Data of 1.0.0 is not converted: export it as `.warp` and import it.
- The browser extension asks for a project and keeps one panel per tab. Replace the extension of 1.0.0.

### Removed

- WAVE, remediation templates and local HTML datasets. Use 1.0.0 if you need them. Packages with a local dataset cannot be imported in 1.1.0.

## 1.0.0

Version described in the SoftwareX article.
