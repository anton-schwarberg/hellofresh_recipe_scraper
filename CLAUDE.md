# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
pip install -r requirements.txt                  # uses .python-version for the Python version
cp .env.example .env                             # then fill in TG_USERNAME / TG_PASSWORD
cp torguard_list.example.txt torguard_list.txt   # then paste your TorGuard servers

python scraper.py --check-proxies                # writes working_proxies.txt from torguard_list.txt
python scraper.py <input.json> --real            # bulk scrape into data2/
python scraper.py <input.json> <out.json>        # single-recipe mode (uses first URL in input)
```

Optional flag: `--hfresh-data-file <path>` points the scraper at a separate JSON whose entries enrich the active recipe with sibling variants (matched by URL slug).

There are no tests, lint, or build steps.

## Architecture

Single-file scraper in `scraper.py`. The data flow is:

1. **Input** — `read_recipe_entries()` parses a JSON list (or single object) where each entry has a `Hellofresh_url` field.
2. **Proxy rotation** — `get_vpn_servers()` loads `working_proxies.txt`; `build_proxy_config()` constructs a `socks5h://TG_USERNAME:TG_PASSWORD@<server>:1080` URL per request. The `--check-proxies` mode (same file) validates raw `torguard_list.txt` servers (probing ports 1080/1085/1090 against api.ipify.org) and emits the verified list — run it before scraping. `torguard_list.txt` is gitignored (account-specific); see `torguard_list.example.txt` for the format.
3. **Fetch** — random User-Agent picked from four device profiles (`REQUEST_HEADERS`); retries are *not* per-URL — a failure is recorded and the loop moves on. After 20 consecutive failures (`MAX_CONSECUTIVE_FAILURES`) the run aborts.
4. **Parse** — the scraper does *not* read visible HTML. `scrape_hellofresh()` pulls the `<script id="__NEXT_DATA__">` blob and walks it via `find_recipe_data()` looking for a dict with a `recipe.recipeId` key. If HelloFresh restructures their Next.js payload, the parser breaks even when the page renders fine.
5. **Output** — one file per recipe at `data2/<slug>.json` (slug = last URL segment). `data2/` is auto-created and gitignored. Failed URLs are dumped to `data2/failed_urls.json` at end of run. Output keys are German (see `templates/recipe_template.json`): `Name`, `Dauer`, `Schwierigkeit`, `Zutaten`, `Zubereitungsschritte`, `Naehrwerte`, `Varianten`, etc.

**Resumability:** `count_existing_recipe_files()` reads `data2/` at startup; URLs whose output file already exists are skipped. A re-run after partial completion continues where it left off — there is no separate checkpoint file.

**Rate limiting:** randomized 10–70 s sleep between requests (`AVERAGE_DELAY_SECONDS=40`, `DELAY_JITTER_SECONDS=30`). Tune at the top of `scraper.py`.

## Gotchas

- `REAL_OUTPUT_DIR = "data2"` is hardcoded (scraper.py:20); the `--real` mode ignores the positional `output_file` arg.
- The scraper port is fixed at 1080 (`build_proxy_config`); `check_proxies.py` tests 1080/1085/1090 but only the server hostname is persisted, so 1085/1090-only proxies that pass validation will fail at scrape time.
- ISO 8601 duration parsing (`parse_iso8601_duration`) handles only `H` and `M` — no seconds, no days.
- `_archive/` (gitignored) holds prior scraped datasets (`data/`, `data2/`), the original EC2 deployment (`recipe_scraper_cruft/infra/`), the legacy 2020 scraper (`recipe_scraper_cruft/old_scraper/`), planning docs (`Baupläne/`, `Infrastructure.md`), an MCP server (`mcp/`), and a Streamlit UI (`old_scripts/streamlit/`). Treat it as read-only history — none of it is on the published path.
