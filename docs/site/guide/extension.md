# Browser extension

The extension starts an A11yResearch remediation from the active tab. The backend does the acquisition, measurement and repair, so a run does not depend on the side panel staying open.

## Install from source

1. Start A11yResearch at `http://localhost`.
2. Open `chrome://extensions` (or the equivalent in your Chromium browser).
3. Enable Developer mode.
4. Choose **Load unpacked** and select the repository's `browser_extension` directory.
5. Open a public HTTP(S) page and click the A11yResearch icon.

The extension uses Manifest V3 and the side panel API. Chrome and Edge are the target browsers. To use a platform at another address, build a copy with `scripts/build_extension.sh` followed by that address.

## Controls

The panel shows the active URL, the repair model slider, the P0–P5 policies (default P2), **Use RAG-ACT** and **Use stored results**. Under P5 the model is not chosen in the panel. The settings button selects the project, language (English or Spanish) and theme. With several projects and none selected, nothing can be sent. Each tab keeps its own run.

## What happens after submission

The URL follows the same path as **New remediation**: a verified live acquisition at 1920×1080 and then the repair, with limits of US$2, 10 candidates and 900 seconds per URL, and no targets. The platform needs a default ACT corpus and verification model; otherwise the panel says what is missing.

**Use stored results** is on by default. It reuses the verified cache, follows an identical request that is still running, or takes an earlier run of the same project, policy, RAG setting and model (any model under P5) with a retained candidate. A stored acquisition is reused only if all its frozen evidence is on disk. Turn it off to acquire the page again and repeat the repair, which can incur model charges.

On completion, the panel compares original and remediated Axe issues, IBM violations, IBM status and Lighthouse scores. **View full report** opens the run. Only the retained candidate is applied; if the original was retained, nothing is injected.

## Capture scope

The extension sends the **URL**, not the session, cookies or DOM of the tab. Content behind your login can differ from what the backend acquires.

A retained candidate replaces the HTML in the original tab, keeping its address and origin. **Return to original website** reloads the remote page. Browser-based checkers can inspect the document in the tab; remote services given the URL see the original website.

This is a temporary view, not a change to the website or a security sandbox. Replacing the HTML does not create a new JavaScript environment, so earlier timers or scripts can interfere. Check the run's status and the relevant interactions before using a candidate in a user study.

## Update and diagnose

After changing extension files, reload the extension and reopen the side panel. Check that the A11yResearch service is reachable and the chosen model is configured. An idle service worker is normal.

The extension requests broad HTTP(S) permissions to work on the active page. Review them and the [security boundaries](../technical/security.md) before managed deployment. The [HTTP interface](../technical/api.md) documents the backend requests.
