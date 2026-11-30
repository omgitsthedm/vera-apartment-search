# VERA engine agent rules

- Canonical engine: `/Users/davidmarsh/Code/Personal/vera-apartment-search`, GitHub `omgitsthedm/vera-apartment-search`, branch `main`.
- Canonical public application: `/Users/davidmarsh/Code/LiFi NYC/Little Fight NYC Business/Website/littlefightnyc-website/app/public/vera`, GitHub `omgitsthedm/littlefightnyc-website`.
- Ownership: VERA is David's internal Little Fight NYC product and public demo, not a client. Canonical URL: `https://littlefightnyc.com/vera/`. Operational business identity: `hello@littlefightnyc.com`.
- This engine checkout remains separate so raw/private hunt data never enters the public website repository or Netlify property. Do not casually relocate it; active LaunchAgents use this path.
- The scheduled GitHub Actions cloud sweep publishes only sanitized `public.json`, `archive.json`, and `meta.json` to the orphan `feed` branch. Little Fight exposes them through first-party `/vera/data/*` rewrites.
- The website stays public and is the product. The iPhone app (`/Users/davidmarsh/Code/Personal/vera-ios`) reads the same public feed. VERA has no accounts and no private service; do not add a second publication target or a publisher credential.
- Release order for the 1.5.0 coverage and building-record change: engine first, then website, then app. See `VERA-HANDOFF.md`.
- The former dashboard is retained only in archived private GitHub repository `omgitsthedm/vera-dashboard`; its local checkout is not a work target. The `vera-pipeline` Netlify project is deleted. Never restore, sync, publish, or deploy either surface.
- Never run pipeline, schedule-installation, or cloud-publishing workflows without clear production authorization.
- Never read, stage, expose, or copy `.env*`, raw/private listing data, personal notes, contact details, preferences, or production logs.
- Do not change search criteria or scoring weights without David's approval.
- This system discovers and ranks listings only; it must not contact landlords or submit applications.

Use `SOURCE_OF_TRUTH.md` for stable routing, `VERA-HANDOFF.md` for cross-repository recovery and dated live evidence, and `README.md` for engine orientation. Reverify every point-in-time value in the handoff before a release action. Preserve unrelated work and distinguish source changes from scheduled generated output.

## Shared VERA changelog

- Before starting any VERA task, read [VERA’s Desktop changelog](</Users/davidmarsh/Desktop/VERA-App-Changelog.md>), including **Current state** and the latest entries. Follow **Updating this file together** when taking on shared files.
- Before finishing that VERA task, re-read the latest entries and append a dated handoff with your name, what changed or what you found, checks and results, and any remaining work or next step. Refresh **Current state** if it changed and preserve the other agent’s entries.
