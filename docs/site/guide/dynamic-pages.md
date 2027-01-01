# Dynamic-page acquisition

Modern pages often reveal content only after script execution, delayed network requests or scrolling. A11yResearch uses a bounded acquisition policy to expose more of that content before retaining HTML, screenshots and the frozen copy.

## Acquisition sequence

The browser workflow combines navigation/load observation, bounded network-idle attempts, bidirectional lazy-load scrolling, a DOM-stability observation and a final settling period. It then retains the rendered evidence available from that visit.

These controls make a visit more repeatable; they are not a general-purpose user journey that automatically signs in, solves challenges or clicks every interactive state.

| Environment variable | Default | Purpose |
| --- | ---: | --- |
| `PAGE_LOAD_TIMEOUT_MS` | 60,000 ms | Navigation budget |
| `NETWORK_IDLE_TIMEOUT_MS` | 15,000 ms | Bounded network-idle observation |
| `PAGE_SETTLE_DELAY_MS` | 2,000 ms | Wait before final capture |
| `DOM_STABILITY_WINDOW_MS` | 1,500 ms | Observe stabilization |
| `DOM_STABILITY_TIMEOUT_MS` | 10,000 ms | Bound the stability wait |
| `SCROLL_STEP_PX` | 700 px | Scroll increment |
| `SCROLL_DELAY_MS` | 400 ms | Allow loading between steps |
| `MAX_SCROLL_STEPS` | 30 | Bound traversal |

Values are in milliseconds, pixels or steps. Lazy-load scrolling is always on. Set these variables in `.env` (see `.env.example`) and run `docker compose up -d` to apply them. Inspect the stored acquisition metadata for what actually happened in a particular run. Browser errors or early exits can prevent a complete sequence.

The screen size and WCAG version are chosen for each acquisition.

## Tune through a pilot

1. Choose examples representing long pages, lazy images and script-heavy layouts.
2. Acquire them and compare the screenshots with an ordinary browser visit.
3. Inspect captured HTML and load metadata for missing regions or unfinished loading.
4. Change the relevant timing/scroll control only if there is a defensible reason.
5. Record the selected policy and hold it fixed during the main study.

Increasing every timeout can substantially increase cost and duration without revealing content hidden behind authentication or a required interaction. Treat a blank/error/challenge page as an acquisition issue, not an automatically accessible page.

## Tool independence

Axe, IBM Equal Access and Lighthouse can observe different browser states. Interpret their outputs with their tool versions and capture context, not as interchangeable measurements of a guaranteed identical DOM.

The extension uses this same backend acquisition behavior. It submits the page URL, not the current tab's live state. See [Browser extension](extension.md) and [Evaluation pipeline](../technical/evaluation.md).
