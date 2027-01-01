# A11yResearch evaluator

The internal service has these endpoints: `/evaluate` acquires a page and measures it with Axe, IBM Equal Access and Lighthouse; `/harness/capture` acquires bounded public-page evidence; `/harness/origin-snapshot` measures a frozen replay of captured evidence; `/harness/validate` performs independent HTML syntax validation. IBM uses the same WCAG version and level as Axe (`ibm_equal_access.js`). `/health` reports tool versions and source hashes. A campaign freezes this fingerprint and interrupts on drift. No endpoint is published to the host.

Captures keep response and rendered HTML, a viewport screenshot, attributed bounded resource bodies, HTTP status and acquisition limitations. `/harness/capture` blocks private addresses; HTTP errors and verified interstitials remain explicit failures. Replayed pages use captured assets and a common CSP. Multiple captured CSP headers remain separate CDP response headers or an equivalent comma-separated policy list for route fulfillment. They cannot contain a newline inside one CDP header; all policies remain enforced. Unacquired interactions and server-side actions remain unverified. Capturing or evaluating a page does not establish preserved task semantics.

Selected acquired DOM states suspend inherited application initializers during frozen replay; new repair scripts remain executable. Media observations record source objects, buffered ranges and native dimensions without inferring playback. Browser child processes receive only browser-policy settings, excluding provider credentials.

Each browser audit executes in its own supervised Node process. Lighthouse has a 180-second outer deadline; Axe's deadline includes cleanup. Buffer overflow, tool errors and timeouts remain failures. The supervisor tracks owned Linux descendants by PID/start time, including detached Chromium, and closes only those processes. `init: true` reaps terminated orphans.

The image uses exact direct package versions and `npm ci` with its lockfile. Actual Chromium/Axe/IBM/Lighthouse/HTML-validator versions are evidence; changing them requires a new frozen comparison configuration. Rebuild after evaluator source or dependency changes.

Build with Compose, then run the tests in a disposable container from the repository root. The image holds the evaluator sources of the last build:

```sh
docker compose build
docker run --rm --init --tmpfs /results -v "$PWD/web:/web:ro" \
  a11yresearch-evaluator sh -c 'node --test --test-concurrency=4 tests/*.test.js'
```

The local replay fixture runs actual browser auditors against synthetic HTML without paid calls. Process cleanup tests cover success, failure and timeout. These are software verification fixtures, not study observations.

## Comparators after the audits

`keyboard_traversal.js` records the Tab stops of the measured document. `text_legibility.js` measures text recolored by the added repair styles against the pixels painted behind it, with those styles off and on in the same frozen document; checkers compute backgrounds from CSS colors and ignore gradients and images. Both run after Axe, Lighthouse and IBM, within the remaining process time, and change none of their results.

## Frozen evidence boundary

Source replay preserves recorded resources, native controls, paused animation/media state and initialized DOM under versioned adapters. Evidence inspection uses inert DOM copies; unknown resources remain blocked. Media reproduction uses real observed bytes and decoder checks, never invented readiness. Limits and adapter versions live in executable modules and immutable capture metadata.

Compare capture/replay phase identities and audits on the same document. Drift, missing bodies, decoding errors and ambiguous identities stay explicit instrument diagnostics. Recovery uses recorded evidence and cannot grant new acquisitions. Technical browser regressions remain engineering checks; task success and complete accessibility require separate study evidence.

Visible-image settlement uses `visible_images.js` to respect CSS visibility, ancestor clipping and viewport intersection. It waits again when scrolling reveals a pending image; it does not rewrite media or authored loading attributes. Browser fixtures cover visibility, clipping, scroll restoration and native lazy loading.
