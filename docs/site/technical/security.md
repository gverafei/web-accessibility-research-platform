# Security and deployment boundaries

The supplied installation is a local research platform. It lacks a production multi-user authorization boundary and should not be exposed directly to an untrusted network.

## Service ports and requests

The supplied Compose file publishes only the web application, on `127.0.0.1`. The evaluator, MySQL, dataset server and Qdrant are reachable only inside the Docker network. Keep it that way, and do not widen the web mapping without adding access control.

The extension API accepts JSON requests from browser-extension origins, and clients that send no `Origin` header. Many form and script routes require a CSRF token, but not every state-changing route does. Neither is authentication. A shared server needs authentication and authorization, consistent origin and CSRF controls, HTTPS, rate limits and an ingress policy. A reverse proxy alone does not supply all of these.

## Untrusted web content

Captured HTML and model output are untrusted. The evaluator can reach network locations from the container network. Its frozen-evidence capture blocks private addresses, but this is not a full SSRF defense, and ordinary acquisition accepts any HTTP(S) URL. Restrict access to internal infrastructure and cloud metadata endpoints at the network layer when evaluating untrusted URL lists.

## Stored pages

Stored candidates are served through the dataset server and the web application with Content Security Policy restrictions that depend on the resource policy. CSP does not make all active content safe. Review candidates before opening them outside the research environment.

## Model boundaries

Before applying generated changes, A11yResearch validates the proposed operations or complete HTML against the policy and preservation requirements. Run settings determine budgets and change scope. Tool records and source links identify the measurements and retrieved examples used during processing.

Cloud prompts can contain captured page content and, for supported workflows, screenshot evidence. Provider data-handling terms and authorization to share that content are relevant when choosing local or cloud processing.

## Secrets and backups

`.env`, API keys, database dumps and credential-bearing settings belong in private storage. The static GitHub Pages site serves documentation; the application, database and captured evidence run in the researcher's installation.

Captured websites retain their own copyright and privacy conditions, separately from the software license. These conditions affect which artifacts can be shared in a dataset release.

## Responsible maintenance

Backups and a scheduling pause protect active research state during storage maintenance. Removing Docker volumes deletes persistent data. Security issues involving sensitive reproduction data can be reported privately to the maintainer.
