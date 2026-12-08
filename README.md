# n8n AI/OCR Finance Workflow Audit (`2025–2026`)

Empirical audit of **65** high-view, free (`price = 0`) AI and OCR finance templates published on `n8n.io/workflows` between `2025-01-01` and `2026-07-13` (audited `2026-12-08`).

**Full write-up:** [Happy-Path Finance: Auditing 65 AI Workflows in n8n](https://savvas.alexandrou.eu/2026/12/08/auditing-65-ai-finance-workflows-in-n8n/?utm_source=github&utm_medium=readme&utm_campaign=n8n-finance-audit)

## Scope & Selection Criteria
- **Source:** `api.n8n.io/api/templates/search` across `Invoice Processing` and finance/accounting/expense/receipt/ERP keyword queries.
- **Exclusions:**
  - Templates created before `2025-01-01` (to reflect modern n8n features: `sendAndWait`, `onError`, and structured output parsers).
  - Crypto, stock trading, and market-ticker workflows.
  - General personal productivity assistants (e.g., `8500`).
  - Purely deterministic sync/ETL workflows (kept strictly to workflows using AI/LLM or OCR nodes).
- **Sample:** Top `65` AI/OCR finance workflows from the top 100 finance templates (`>= 63` search views, up to `34,884` views).

## Files
- [manifest.json](manifest.json) — Selected template IDs, titles, search views, creation dates, authors, and URLs.
- [fetch_templates.py](fetch_templates.py) — Downloads raw template payloads from `api.n8n.io/api/templates/workflows/{id}` into `raw/`.
- [audit_templates.py](audit_templates.py) — Deterministic static analyzer over `raw/*.json`; writes [results.csv](results.csv).
- [results.csv](results.csv) — Per-workflow audit metrics (`65` rows).

## Key Findings (`n = 65`)

| Signal | Count | Share |
| :--- | :--- | :--- |
| **Node-level error handling (`onError` / `continueOnFail`)** | `12 / 65` | `18.5%` (`81.5%` have none) |
| **`settings.errorWorkflow` / `Error Trigger`** | `0 / 65` | `0.0%` *(expected: workspace-specific ID)* |
| **Retry on fail (`retryOnFail`)** | `11 / 65` | `16.9%` |
| **Mentions error handling in setup docs** | `9 / 65` | `13.8%` |
| **Structured output parser / JSON schema** | `23 / 65` | `35.4%` |
| **Dedup / `appendOrUpdate` / unique-key check** | `34 / 65` | `52.3%` |
| **Amount or confidence threshold check** | `15 / 65` | `23.1%` |
| **Domain/error validation node** | `13 / 65` | `20.0%` |
| **Post-hoc Slack / Telegram notifications** | `17 / 65` | `26.2%` |
| **Pre-action human review (`4` approval signals + `2` Gmail drafts)** | `6 / 65` | `9.2%` (`90.8%` have none) |
| — Explicit `sendAndWait` approval gate | `2 / 65` | `3.1%` |

## Follow-Up Findings (`2026-12-08`)

Following [the discussion on r/n8n](https://www.reddit.com/r/n8n/comments/1yfrpjy/comment/19tt29et7337n/), `audit_templates.py` was extended with additive columns (leaving the `n = 65` baseline counts above unchanged):

- **Error-mode split inside the `12/65` (`18.5%`) group:**
  - `onError: continueErrorOutput`: `6 / 65` (`9.2%`)
  - `onError: continueRegularOutput` only: `4 / 65` (`6.2%`)
  - Legacy `continueOnFail: true`: `2 / 65` (`3.1%`)
- **Retries near writes without dedup:** `3 / 11` workflows with `retryOnFail` also append to Google Sheets without a dedup or `appendOrUpdate` check (`11290`, `5451`, `13215`).

## Re-running and Checking Deltas
```bash
# Re-run static audit over cached raw/*.json
python3 audit_templates.py

# Re-download the 65 manifest workflows and inspect upstream template changes
python3 fetch_templates.py --refresh
python3 audit_templates.py
git diff results.csv raw/
```
