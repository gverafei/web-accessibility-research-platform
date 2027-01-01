# Local HTML datasets

Version 1.1.0 does not upload local HTML files or ZIP archives. **New acquisition** accepts **Web URLs** and **Tranco sample** only.

## Measuring your own pages

Publish the pages and their resources at a public HTTP(S) address and acquire those URLs with the [URL workflow](acquisition.md). Publish only material that you may make available. Record a digest of the files you published so that each observation can be traced to its source.

Remediation creates candidates separately from the stored original.

## Packages that contain a local dataset

**Import** refuses a `.warp` evaluation that holds a local HTML dataset, because this platform acquires live URLs and Tranco samples only. Evaluations without one can be imported; see [import and export](exchange.md).

## Stored pages and isolation

The internal dataset server serves stored pages inside the Docker network and is not published to the host. See [storage](../technical/storage.md) and [security](../technical/security.md).
