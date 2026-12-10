# zw-test: releases en netwerk vanuit een cloudsessie (proef, 2026-12-10)

Proef, geen productierun. Niets veranderd aan main, `backend/`, `cloud/` of de lijsten; alleen dit bestand, op de tak `zw-test` (vanaf main 427c1a8).

## 1. Machine

| | |
|---|---|
| nproc | 4 |
| geheugen (`free -g`) | 15 GB totaal, 15 GB vrij, geen swap |
| vrije schijf (`df -h ~`) | 60 GB vrij (schijf 252 GB, 9,1 GB gebruikt) |
| Python | 3.13.18 |

## 2. GitHub-toegang

- `gh`: ja, 2.89.0 (`/usr/local/bin/gh`).
- `gh auth status`: meldt de sleutel als ongeldig:
  ```
  X Failed to log in to github.com using token (GH_TOKEN)
  - The token in GH_TOKEN is invalid.
  ```
  Dat zegt hier weinig: in deze sessies werkt alleen `gh api` (REST), en dat werkt wel.
- `GH_TOKEN` gezet: ja. `GITHUB_TOKEN` gezet: ja. (Waarden niet afgedrukt.)
- `gh api repos/MeindertvV/digitalrivet-transcriptie`: werkt, permissions admin/push = true. `gh api .../releases` (lezen): werkt, 0 releases.
- GitHub-MCP met release-gereedschap: nee, niet in deze sessie.
- Inloggegevens uit git-instellingen of proxy: niet geprobeerd (zoals gevraagd).

## 3. Release: geweigerd

`gh api -X POST repos/MeindertvV/digitalrivet-transcriptie/releases -f tag_name=zw-test -f target_commitish=<main> -f name=zw-test -F prerelease=true -F draft=false` gaf, woordelijk:

```
{"message":"Creating, editing, or deleting releases is not permitted for this session type.","documentation_url":"https://docs.anthropic.com/en/docs/claude-code/github-actions"}gh: Creating, editing, or deleting releases is not permitted for this session type. (HTTP 403)
```

De weigering komt van de sessie (de GitHub-toegang van de cloudsessie), niet van de repo-rechten: de sleutel heeft admin. Er is dus geen nette weg: geen release `zw-test`, geen assets, geen upload- of downloadmeting via de API (3b–3d niet uitgevoerd). Er staat ook geen tag `zw-test` op GitHub; de server kan er niets mee ophalen.

Welke weg werkte: lezen via `gh api` (REST, met de sessiesleutel) ja; release maken via gh/sleutel nee; MCP niet beschikbaar.

## 4. Download

```
curl -sS -A digitalrivet-transcriptie/1.0 -o /tmp/proef.pdf "$PDF_BASE/W01802_Daneau_Commentarii_Lamberti_Danae_in_Prophetas_Minores_1586.pdf"
```

- HTTP 200, 300 131 290 bytes (begint met `%PDF-1.4`)
- tijd 30,3 s, eerste byte na 0,66 s
- **9,9 MB/s** (9,4 MiB/s, ~79 Mbit/s)

## Samenvatting

| | |
|---|---|
| release maken | nee: HTTP 403, "not permitted for this session type" |
| upload | niet gemeten (geen release mogelijk) |
| download (`$PDF_BASE`, 300 MB) | 9,9 MB/s |
