# WNN Arrests Log

The live-facing page reads **reviewed** records from `data.json`. The 14-town picker is not a claim that all 14 towns have feeds.

## Source audit, December 15, 2026

- **Pilot import tested:** Bristol, Cheshire and Southington. Official PDFs produced private review candidates. This does not certify every report or date window.
- **Manual review (official log, report or dashboard located):** Middlebury, Naugatuck, Watertown/Oakville. Watertown’s programmatic run did not read a usable log.
- **Manual review (agency link, selected releases, mapping or records requests only):** Plymouth/Terryville, Prospect, Southbury, Thomaston, Torrington, Waterbury, Wolcott and Woodbury. No automated arrest feed was verified for these towns.
- GoDaddy mobile preview displays the existing source directory. The draft branch is not connected to that page. Do not replace the current directory or publish the redesign until the reviewed feed is ready.

## Review workflow

1. Install `requirements.txt` in a virtual environment, then run `python scrape.py --output /tmp/wnn-intake.json` on a private machine. The output is not a public feed. The script respects source restrictions; a source it cannot read remains unavailable. The dashboard scripts are separate and not run by the public workflow.
2. Cross-check against the current official source and apply WNN editorial review, including adulthood, current charge wording and correction/erasure checks. Do not publish addresses, birth dates, notes, referrals, pending records, or juvenile records.
3. Add only records explicitly cleared for public publication to `approved.json`. Required fields: `town`, `name`, ISO `date`, `charges` (array), `source` (direct HTTPS official source), `status: "APPROVED"`, and `adult_verified: true`. Both this file and the public feed are public on this repository: never commit a private review file or material that should not be public. Initially the file is empty because no entries were verified for publication in this change.
4. Generate the feed locally with `python publish_reviewed.py` and preview. The Actions job regenerates the feed and commits only `data.json`, not the raw candidate file, debug material, or dashboard screenshots. Use the existing GoDaddy embed only after confirming the release URL and checking the public page.

The listed date range is a rolling 30 Eastern calendar days. Removing an item stops it appearing in newly generated feeds but cannot erase already published Git history, copied links, or third-party caches. The workflow no longer commits debug output. Remove any previously tracked snapshots separately without assuming that removal erases Git history.

Tests: `python -m unittest discover -s tests`. Live extraction and deployment should be verified separately.
