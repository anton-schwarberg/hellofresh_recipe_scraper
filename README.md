# recipe_scraper

Bulk-scrape German HelloFresh recipes through rotating TorGuard SOCKS5 proxies and write one JSON file per recipe.

## Requirements

- Python 3.14 (see `.python-version`)
- A [TorGuard](https://torguard.net/) account with SOCKS5 proxy access
- A JSON file listing the recipes to scrape (see [Input](#input))

## Setup

```bash
pip install -r requirements.txt

cp .env.example .env                            # then fill in TG_USERNAME / TG_PASSWORD
cp torguard_list.example.txt torguard_list.txt  # then paste your TorGuard server hostnames
```

`torguard_list.txt` and `.env` are gitignored — they contain account-specific data.

## Usage

```bash
python scraper.py --check-proxies                # validate torguard_list.txt -> working_proxies.txt
python scraper.py recipes.json --real            # bulk scrape into data2/
python scraper.py recipes.json out.json          # scrape the first URL only, write to out.json
```

Run `--check-proxies` once before scraping (and again whenever the working set degrades).

## Input

A JSON list of objects, each with a `Hellofresh_url` field:

```json
[
  {"Hellofresh_url": "https://www.hellofresh.de/recipes/..."},
  {"Hellofresh_url": "https://www.hellofresh.de/recipes/..."}
]
```

A single object (not wrapped in a list) is also accepted.

## Output

One file per recipe at `data2/<slug>.json`, where the slug is the final URL segment. Output keys are German (`Name`, `Zutaten`, `Zubereitungsschritte`, `Naehrwerte`, …) — see `templates/recipe_template.json`.

Failed URLs are written to `data2/failed_urls.json` at the end of a run. Reruns skip recipes that already have an output file, so partial runs are resumable.

## Architecture

See [CLAUDE.md](CLAUDE.md) for the data flow, parser internals, and known gotchas.
