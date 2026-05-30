import requests
import os
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv()
USERNAME = os.getenv("TG_USERNAME")
PASSWORD = os.getenv("TG_PASSWORD")

def main():
    # 1. Proxies laden
    try:
        with open("torguard_list.txt", "r") as f:
            proxy_liste = f.read().splitlines()
    except FileNotFoundError:
        print("Fehler: torguard_list.txt nicht gefunden!")
        return

    print(f"Lade {len(proxy_liste)} Proxies zum Testen...\n")

    working_proxies = []

    # 2. Proxies testen per Iteration
    # tqdm sorgt für den Fortschrittsbalken
    for server in tqdm(proxy_liste, desc="Teste Proxies", unit="Proxy"):
        success = False
        
        # Teste wie in main.py die verschiedenen Ports für TorGuard
        for port in [1080, 1085, 1090]:
            proxy_url = f"socks5h://{USERNAME}:{PASSWORD}@{server}:{port}"
            proxies = {
                "http": proxy_url,
                "https": proxy_url
            }

            try:
                # Connection: close, damit wirklich jeder Request isoliert ist
                headers = {"Connection": "close"}
                response = requests.get("https://api.ipify.org", proxies=proxies, headers=headers, timeout=10)
                
                if response.status_code == 200:
                    success = True
                    break  # Sobald ein Port funktioniert, brechen wir die Port-Suche ab
            except requests.exceptions.RequestException:
                pass  # Fehler ignorieren und nächsten Port/Proxy probieren
        
        # 3. Bei Erfolg in Liste aufnehmen
        if success:
            working_proxies.append(server)

    # 4. Ergebnisse in Datei schreiben
    print(f"\nTest beendet! {len(working_proxies)} von {len(proxy_liste)} Proxies funktionieren.")
    
    with open("working_proxies.txt", "w") as f:
        for p in working_proxies:
            f.write(p + "\n")
            
    print("Die funktionierenden Proxies wurden in 'working_proxies.txt' gespeichert.")

if __name__ == "__main__":
    main()