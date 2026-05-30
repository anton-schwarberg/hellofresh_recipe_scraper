import argparse
import json
import logging
import os
import random
import re
import time

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from tqdm import tqdm
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
load_dotenv()

USERNAME = os.getenv("TG_USERNAME")
PASSWORD = os.getenv("TG_PASSWORD")
REAL_OUTPUT_DIR = "data2"
LOG_FILE = "hellofresh_scraper.log"
AVERAGE_DELAY_SECONDS = 40
DELAY_JITTER_SECONDS = 30
MAX_CONSECUTIVE_FAILURES = 20
TORGUARD_LIST_FILE = "torguard_list.txt"
WORKING_PROXIES_FILE = "working_proxies.txt"
PROXY_CHECK_PORTS = (1080, 1085, 1090)
PROXY_CHECK_URL = "https://api.ipify.org"
PROXY_CHECK_TIMEOUT = 10

REQUEST_HEADERS = {
    "desktop_chrome_windows": {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/91.0.4472.124 Safari/537.36"
        ),
        "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    },
    "desktop_safari_macos": {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/17.5 Safari/605.1.15"
        ),
        "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    },
    "mobile_safari_iphone": {
        "User-Agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) "
            "Version/17.5 Mobile/15E148 Safari/604.1"
        ),
        "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    },
    "mobile_chrome_android": {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Mobile Safari/537.36"
        ),
        "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    },
}


logger = logging.getLogger("hellofresh_scraper")


def setup_logging():
    """Configure console and file logging for scraper runs."""
    if logger.handlers:
        return

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")

    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    logger.propagate = False


def get_vpn_servers(proxy_file=WORKING_PROXIES_FILE):
    """Load verified TorGuard SOCKS5 proxy servers."""
    try:
        with open(proxy_file, "r", encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        logger.error("Proxy file not found: %s", proxy_file)
        return []


def probe_proxy_server(server):
    """Return True if any of the candidate SOCKS5 ports on `server` reach the public internet."""
    if not USERNAME or not PASSWORD:
        raise ValueError("TG_USERNAME or TG_PASSWORD is not set.")

    for port in PROXY_CHECK_PORTS:
        proxy_url = f"socks5h://{USERNAME}:{PASSWORD}@{server}:{port}"
        proxies = {"http": proxy_url, "https": proxy_url}
        try:
            response = requests.get(
                PROXY_CHECK_URL,
                proxies=proxies,
                headers={"Connection": "close"},
                timeout=PROXY_CHECK_TIMEOUT,
            )
            if response.status_code == 200:
                return True
        except requests.exceptions.RequestException:
            continue
    return False


def check_proxies(input_file=TORGUARD_LIST_FILE, output_file=WORKING_PROXIES_FILE):
    """Validate TorGuard SOCKS5 servers and write the working subset to disk."""
    try:
        with open(input_file, "r", encoding="utf-8") as f:
            candidates = [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        logger.error("Proxy list not found: %s", input_file)
        return 1

    logger.info("Testing %s candidate proxies from %s", len(candidates), input_file)

    working = []
    for server in tqdm(candidates, desc="Testing proxies", unit="proxy"):
        if probe_proxy_server(server):
            working.append(server)

    with open(output_file, "w", encoding="utf-8") as f:
        for server in working:
            f.write(server + "\n")

    logger.info(
        "%s of %s proxies are working. Saved to %s",
        len(working),
        len(candidates),
        output_file,
    )
    return 0


def build_proxy_config(server):
    """Build requests proxy configuration for a TorGuard SOCKS5 proxy."""
    if not USERNAME or not PASSWORD:
        raise ValueError("TG_USERNAME or TG_PASSWORD is not set.")

    proxy_url = f"socks5h://{USERNAME}:{PASSWORD}@{server}:1080"
    return {
        "http": proxy_url,
        "https": proxy_url,
    }


def extract_slug_from_url(url):
    """Extract the final path segment from a recipe URL."""
    return url.rstrip("/").split("/")[-1]


def compute_delay_seconds():
    """Return a randomized delay around 40 seconds with +/- 30 seconds jitter."""
    return max(0, random.uniform(AVERAGE_DELAY_SECONDS - DELAY_JITTER_SECONDS, AVERAGE_DELAY_SECONDS + DELAY_JITTER_SECONDS))


def count_existing_recipe_files(output_dir):
    """Return existing recipe output filenames in the target directory."""
    if not os.path.isdir(output_dir):
        return set()
    return {
        name for name in os.listdir(output_dir)
        if name.endswith(".json") and name != "failed_urls.json"
    }


def parse_iso8601_duration(duration_str):
    """Parses ISO 8601 duration string like 'PT45M' or 'PT1H15M' into minutes."""
    if not duration_str:
        return 0
    hours = 0
    minutes = 0
    match_h = re.search(r'(\d+)H', duration_str)
    if match_h:
        hours = int(match_h.group(1))
    match_m = re.search(r'(\d+)M', duration_str)
    if match_m:
        minutes = int(match_m.group(1))
    return hours * 60 + minutes


def find_recipe_data(obj):
    """Recursively search for the 'recipe' key in a nested dictionary/list."""
    if isinstance(obj, dict):
        if 'recipe' in obj and isinstance(obj['recipe'], dict) and 'recipeId' in obj['recipe']:
            return obj['recipe']
        for key, value in obj.items():
            result = find_recipe_data(value)
            if result:
                return result
    elif isinstance(obj, list):
        for item in obj:
            result = find_recipe_data(item)
            if result:
                return result
    return None


def html_to_plain_text(html_fragment):
    """Convert HTML fragments to plain text with normalized whitespace."""
    if not html_fragment:
        return ""

    fragment_soup = BeautifulSoup(html_fragment, 'html.parser')
    text = fragment_soup.get_text(separator=' ', strip=True)
    return re.sub(r'\s+', ' ', text).strip()


def read_hellofresh_url(input_file):
    """Read the HelloFresh URL from a JSON file."""
    with open(input_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    if isinstance(data, list):
        if not data:
            raise ValueError("Input JSON list is empty.")
        data = data[0]

    if not isinstance(data, dict):
        raise ValueError("Input JSON must contain an object or a list of objects.")

    url = data.get("Hellofresh_url")
    if not url:
        raise ValueError("Input JSON does not contain 'Hellofresh_url'.")

    return url


def read_recipe_entries(input_file):
    """Read recipe entries from a JSON file."""
    with open(input_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    if isinstance(data, dict):
        data = [data]

    if not isinstance(data, list):
        raise ValueError("Input JSON must contain an object or a list of objects.")

    entries = []
    for item in data:
        if not isinstance(item, dict):
            continue
        url = item.get("Hellofresh_url")
        if not url:
            continue
        entries.append(item)

    if not entries:
        raise ValueError("Input JSON does not contain any entries with 'Hellofresh_url'.")

    return entries


def scrape_hellofresh(html_content, hfresh_data_path=None):
    soup = BeautifulSoup(html_content, 'html.parser')
    
    # Extract data from __NEXT_DATA__ script tag
    script_tag = soup.find('script', id='__NEXT_DATA__')
    if not script_tag:
        logger.error("Could not find __NEXT_DATA__ script tag.")
        return None
    
    try:
        next_data = json.loads(script_tag.string)
    except Exception as e:
        logger.exception("Error parsing JSON from __NEXT_DATA__: %s", e)
        return None
    
    # Locate the recipe object in the NEXT_DATA structure
    recipe = find_recipe_data(next_data)
            
    if not recipe:
        logger.error("Could not find recipe data in __NEXT_DATA__.")
        return None
        
    # 1. Basic Information
    name = recipe.get('name')
    url = recipe.get('canonicalLink') or recipe.get('websiteUrl')
    duration = parse_iso8601_duration(recipe.get('prepTime'))
    difficulty = recipe.get('difficulty')
    
    # Cuisine
    cuisine_list = recipe.get('cuisines', [])
    cuisine = cuisine_list[0].get('name') if cuisine_list else ""
    
    # 2. Categories (Allergens and Utensils)
    # Prefer allergensNew if available, else allergens
    allergens_raw = recipe.get('allergensNew') or recipe.get('allergens', [])
    allergens = []
    for a in allergens_raw:
        a_name = a.get('name')
        if a_name:
            # Clean up potential duplicates or specific strings if needed
            if a_name not in allergens:
                allergens.append(a_name)
    
    utensils = [u.get('name') for u in recipe.get('utensils', []) if u.get('name')]
    
    # 3. Ingredients (Zutaten)
    # Match ingredients with their amounts for a specific yield (default 2 servings)
    ingredients_dict = {i['id']: i for i in recipe.get('ingredients', [])}
    yields = recipe.get('yields', [])
    
    # We look for the yield that corresponds to 2 people, or just the first one
    selected_yield = next((y for y in yields if y.get('yields') == 2), yields[0] if yields else None)
    
    zutaten = []
    if selected_yield:
        for ing_amount in selected_yield.get('ingredients', []):
            ing_id = ing_amount.get('id')
            if ing_id in ingredients_dict:
                ing_data = ingredients_dict[ing_id]
                amount = ing_amount.get('amount')
                unit = ing_amount.get('unit')
                
                # Handle "nach Geschmack" (usually amount 0)
                if amount == 0 and unit == "nach Geschmack":
                    amount = None
                
                zutaten.append({
                    "Bild_url": f"https://img.hellofresh.com/w_96,q_auto,f_auto,c_limit,fl_lossy/hellofresh_s3{ing_data.get('imagePath')}",
                    "Name": ing_data.get('name'),
                    "Menge": amount,
                    "Einheit": unit
                })
                
    # 4. Preparation Steps (Zubereitungsschritte)
    zubereitungsschritte = []
    for step in recipe.get('steps', []):
        img_data = (step.get('images') or [{}])[0]
        zubereitungsschritte.append({
            "Schritt": step.get('index'),
            "Text": html_to_plain_text(step.get('instructions')),
            "Bild_url": f"https://img.hellofresh.com/f_auto,fl_lossy,q_auto,w_340/hellofresh_s3{img_data.get('path')}" if img_data.get('path') else "",
            "Bild_alt": img_data.get('caption', "")
        })
        
    # 5. Nutritional Values (Naehrwerte)
    naehrwerte = {}
    for n in recipe.get('nutrition', []):
        n_name = n.get('name')
        if n_name:
            naehrwerte[n_name] = {
                "Wert": float(n.get('amount', 0)),
                "Einheit": n.get('unit')
            }
            
    # 6. Variants (Varianten) from external file
    varianten = []
    if hfresh_data_path and os.path.exists(hfresh_data_path):
        try:
            with open(hfresh_data_path, 'r', encoding='utf-8') as f:
                all_recipes = json.load(f)
                # Filter variants by title
                varianten = [r for r in all_recipes if r.get('Titel') == name]
        except Exception as e:
            logger.warning("Could not load variants from %s: %s", hfresh_data_path, e)

    # Assemble final JSON structure
    result = {
        "Name": name,
        "URL": url,
        "Dauer": duration,
        "Schwierigkeit": difficulty,
        "Cuisine": cuisine,
        "Kategorien": {
            "Allergene": allergens,
            "Küchenutensilien": utensils
        },
        "Zutaten": zutaten,
        "Zubereitungsschritte": zubereitungsschritte,
        "Naehrwerte": naehrwerte,
        "Varianten": varianten
    }
    
    return result


def fetch_recipe_html(url, proxies=None):
    """Fetches the HTML content from a HelloFresh URL."""
    header_name, headers = random.choice(list(REQUEST_HEADERS.items()))
    try:
        response = requests.get(url, headers=headers, proxies=proxies, timeout=15, verify=False)
        response.raise_for_status()
        return response.text
    except Exception as e:
        logger.warning("Error fetching URL %s with header %s: %s", url, header_name, e)
        return None


def run_single(args):
    try:
        recipe_url = read_hellofresh_url(args.input_file)
    except Exception as e:
        logger.error("Error reading input file %s: %s", args.input_file, e)
        return 1

    if not args.output_file:
        logger.error("output_file is required unless --real is used.")
        return 1

    logger.info("Fetching from URL: %s", recipe_url)
    html_content = fetch_recipe_html(recipe_url)

    if not html_content:
        return 1

    recipe_data = scrape_hellofresh(html_content, args.hfresh_data_file)
    if not recipe_data:
        return 1

    with open(args.output_file, 'w', encoding='utf-8') as f:
        json.dump(recipe_data, f, indent=4, ensure_ascii=False)

    logger.info("Successfully extracted data to %s", args.output_file)
    logger.info("Recipe: %s", recipe_data['Name'])
    logger.info("Ingredients: %s", len(recipe_data['Zutaten']))
    logger.info("Steps: %s", len(recipe_data['Zubereitungsschritte']))
    logger.info("Variants found: %s", len(recipe_data['Varianten']))
    return 0


def run_real(args):
    try:
        entries = read_recipe_entries(args.input_file)
    except Exception as e:
        logger.error("Error reading input file %s: %s", args.input_file, e)
        return 1

    proxy_servers = get_vpn_servers()
    if not proxy_servers:
        return 1

    os.makedirs(REAL_OUTPUT_DIR, exist_ok=True)
    existing_files = count_existing_recipe_files(REAL_OUTPUT_DIR)
    failed_urls = []
    consecutive_failures = 0

    pbar = tqdm(entries, desc="Scrape Rezepte")
    pbar.set_postfix(done=len(existing_files), failed=0)

    for entry in pbar:
        recipe_url = entry["Hellofresh_url"]
        slug = extract_slug_from_url(recipe_url)
        output_filename = f"{slug}.json"
        output_path = os.path.join(REAL_OUTPUT_DIR, output_filename)

        if output_filename in existing_files or os.path.exists(output_path):
            continue

        server = random.choice(proxy_servers)
        try:
            proxies = build_proxy_config(server)
        except Exception as e:
            logger.error("Error building proxy configuration: %s", e)
            return 1

        pbar.set_postfix(done=len(existing_files), failed=len(failed_urls), proxy=server)
        logger.info("Fetching recipe %s via proxy %s", recipe_url, server)
        tqdm.write(f"Fetching: {recipe_url}")
        html_content = fetch_recipe_html(recipe_url, proxies=proxies)
        if not html_content:
            failed_urls.append(recipe_url)
            consecutive_failures += 1
            pbar.set_postfix(done=len(existing_files), failed=len(failed_urls), proxy=server)
            delay = compute_delay_seconds()
            logger.warning(
                "Fetch failed for %s | consecutive failures: %s/%s | sleeping %.1fs",
                output_filename,
                consecutive_failures,
                MAX_CONSECUTIVE_FAILURES,
                delay,
            )
            tqdm.write(f"Fetch failed for {output_filename} | sleeping {delay:.1f}s")
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                logger.error(
                    "Aborting after %s consecutive failures. Last URL: %s",
                    consecutive_failures,
                    recipe_url,
                )
                break
            time.sleep(delay)
            continue

        recipe_data = scrape_hellofresh(html_content, args.hfresh_data_file)
        if not recipe_data:
            failed_urls.append(recipe_url)
            consecutive_failures += 1
            pbar.set_postfix(done=len(existing_files), failed=len(failed_urls), proxy=server)
            delay = compute_delay_seconds()
            logger.warning(
                "Parse failed for %s | consecutive failures: %s/%s | sleeping %.1fs",
                output_filename,
                consecutive_failures,
                MAX_CONSECUTIVE_FAILURES,
                delay,
            )
            tqdm.write(f"Parse failed for {output_filename} | sleeping {delay:.1f}s")
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                logger.error(
                    "Aborting after %s consecutive failures. Last URL: %s",
                    consecutive_failures,
                    recipe_url,
                )
                break
            time.sleep(delay)
            continue

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(recipe_data, f, indent=4, ensure_ascii=False)

        existing_files.add(output_filename)
        consecutive_failures = 0
        pbar.set_postfix(done=len(existing_files), failed=len(failed_urls), proxy=server)

        delay = compute_delay_seconds()
        logger.info("Saved %s | sleeping %.1fs", output_filename, delay)
        tqdm.write(f"Saved: {output_filename} | sleeping {delay:.1f}s")
        time.sleep(delay)

    pbar.close()

    if failed_urls:
        failed_output = os.path.join(REAL_OUTPUT_DIR, "failed_urls.json")
        with open(failed_output, "w", encoding="utf-8") as f:
            json.dump(failed_urls, f, ensure_ascii=False, indent=4)
        logger.warning("Finished with %s failed URLs. Saved to %s", len(failed_urls), failed_output)
    else:
        logger.info("Finished without failed URLs.")

    return 0


def main():
    setup_logging()
    parser = argparse.ArgumentParser(description="Extract recipe data from HelloFresh and manage TorGuard proxies.")
    parser.add_argument("input_file", nargs="?", help="Path to the input JSON file (not used with --check-proxies).")
    parser.add_argument("output_file", nargs="?", help="Path to the output JSON file.")
    parser.add_argument(
        "--hfresh-data-file",
        default="hfresh_r2.json",
        help="Optional path to the variants JSON file.",
    )
    parser.add_argument(
        "--real",
        action="store_true",
        help="Scrape all entries from the input JSON and store one file per recipe in data2/.",
    )
    parser.add_argument(
        "--check-proxies",
        action="store_true",
        help=f"Validate {TORGUARD_LIST_FILE} and write working entries to {WORKING_PROXIES_FILE}.",
    )
    args = parser.parse_args()

    if args.check_proxies:
        return check_proxies()

    if not args.input_file:
        parser.error("input_file is required unless --check-proxies is used.")
    if not os.path.exists(args.input_file):
        logger.error("Input file not found: %s", args.input_file)
        return 1
    if args.real:
        return run_real(args)
    return run_single(args)

if __name__ == "__main__":
    raise SystemExit(main())
