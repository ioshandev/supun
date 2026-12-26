# A/L Marks & Z-Score Analyzer
Static, no build. Deploy: copy `z-analyzer/` to the repo root, enable GitHub Pages, open `/z-analyzer/`.
Tests: `node --test` inside `z-analyzer/`.

## Limitations
- No verified official subject mean/SD: Z from marks is a user-assumption estimate only.
- Grade distributions not extracted. Official PDFs are linked, not bundled.
- cutoffs.json comes from a third-party transcription; only sample values were checked. Confirm in the official PDF.
- PDF tool previews the first 5 pages (needs internet); no automatic import. Not offline-installable.

## Update data
Replace `data/cutoffs.json` each admission year and update `data/sources.json`.

## Privacy
Records stay in this browser (localStorage). No login, no keys.
