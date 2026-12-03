"""
Web crawler de anime -> CSV
Columnas: titulo, resena, resumen, genero, url, urls_similares

Flujo:
  1. Páginas de género (semillas) -> links a títulos (con paginación)
  2. Cada título -> extrae datos + links a títulos similares
  3. Los similares entran a la cola (BFS, sin duplicados) hasta MAX_TITULOS

Uso:
  pip install requests beautifulsoup4
  python crawler_anime.py

Para otro sitio: solo cambia el bloque CONFIG (abre la página en el navegador,
clic derecho > Inspeccionar, y copia el selector CSS de cada campo).
"""

import csv
import re
import time
import random
from collections import deque
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

# ======================= CONFIG =======================
# Valores de ejemplo para MyAnimeList. Verifícalos con "Inspeccionar"
# porque los sitios cambian su HTML.
CONFIG = {
    "base": "https://myanimelist.net",
    "semillas_genero": [
        "https://myanimelist.net/anime/genre/1/Action",
        "https://myanimelist.net/anime/genre/4/Comedy",
        "https://myanimelist.net/anime/genre/8/Drama",
        "https://myanimelist.net/anime/genre/10/Fantasy",
        "https://myanimelist.net/anime/genre/22/Romance",
        "https://myanimelist.net/anime/genre/24/Sci-Fi",
    ],
    # En la página de género:
    "sel_links_titulo": "h2.h2_anime_title a.link-title",
    "param_pagina": "page",          # ?page=2, ?page=3 ...
    "max_paginas_por_genero": 4,
    # En la página de cada título:
    "sel_titulo": "h1.title-name",
    "sel_resumen": "p[itemprop='description']",
    "sel_genero": "span[itemprop='genre']",
    "sel_resena": "div.review-element div.text",   # primera reseña
    "sel_similares": "#anime_recommendation li.btn-anime a.link",
    # Filtro (regex sobre el path) para que solo se encolen URLs de títulos;
    # el grupo 1 es el id, usado para no repetir títulos con/sin slug:
    "patron_url_titulo": r"^/anime/(\d+)(/|$)",
}

MAX_TITULOS = 1000
DELAY = (2.0, 3.5)          # segundos aleatorios entre requests
SALIDA = "anime.csv"
HEADERS = {"User-Agent": "Mozilla/5.0 (crawler escolar)"}
# ======================================================

session = requests.Session()
session.headers.update(HEADERS)
robots = RobotFileParser()
robots.parse(session.get(CONFIG["base"] + "/robots.txt", timeout=15).text.splitlines())


def get(url, reintentos=3):
    if not robots.can_fetch(HEADERS["User-Agent"], url):
        print(f"  robots.txt prohíbe {url}")
        return None
    for i in range(reintentos):
        try:
            r = session.get(url, timeout=15)
            if r.status_code == 429:            # demasiadas peticiones
                espera = 30 * (i + 1)
                print(f"  429 -> esperando {espera}s")
                time.sleep(espera)
                continue
            r.raise_for_status()
            return BeautifulSoup(r.text, "html.parser")
        except requests.RequestException as e:
            print(f"  error {e} ({i+1}/{reintentos})")
            time.sleep(5)
        finally:
            time.sleep(random.uniform(*DELAY))
    return None


def texto(soup, selector):
    el = soup.select_one(selector) if selector else None
    return " ".join(el.get_text(" ", strip=True).split()) if el else ""


def normalizar(url):
    u = urlparse(urljoin(CONFIG["base"], url))
    return f"{u.scheme}://{u.netloc}{u.path}".rstrip("/")


def id_titulo(url):
    m = re.match(CONFIG["patron_url_titulo"], urlparse(url).path)
    return m.group(1) if m else None


def es_titulo(url):
    return id_titulo(url) is not None


def links_de_generos():
    urls = []
    for semilla in CONFIG["semillas_genero"]:
        for p in range(1, CONFIG["max_paginas_por_genero"] + 1):
            url = f"{semilla}?{CONFIG['param_pagina']}={p}"
            print(f"[género] {url}")
            soup = get(url)
            if not soup:
                break
            encontrados = [normalizar(a["href"])
                           for a in soup.select(CONFIG["sel_links_titulo"])
                           if a.get("href")]
            if not encontrados:
                break
            urls.extend(encontrados)
    return urls


def extraer(url, soup):
    canon = soup.select_one("link[rel='canonical']")
    if canon and es_titulo(canon.get("href", "")):
        url = normalizar(canon["href"])
    actual = id_titulo(url)
    generos = [g.get_text(strip=True) for g in soup.select(CONFIG["sel_genero"])]
    similares = []
    for a in soup.select(CONFIG["sel_similares"]):
        if a.get("href"):
            u = normalizar(a["href"])
            # MAL enlaza el par: /recommendations/anime/<id1>-<id2> -> el otro id
            m = re.search(r"/recommendations/anime/(\d+)-(\d+)", u)
            if m:
                otro = m.group(2) if m.group(1) == actual else m.group(1)
                u = f"{CONFIG['base']}/anime/{otro}"
            if es_titulo(u) and u not in similares:
                similares.append(u)
    return {
        "titulo": texto(soup, CONFIG["sel_titulo"]),
        "resena": texto(soup, CONFIG["sel_resena"]),
        "resumen": texto(soup, CONFIG["sel_resumen"]),
        "genero": ", ".join(dict.fromkeys(generos)),
        "url": url,
        "urls_similares": " | ".join(similares),
    }, similares


def main():
    cola = deque(u for u in dict.fromkeys(links_de_generos()) if es_titulo(u))
    vistos = {id_titulo(u) for u in cola}
    print(f"\n{len(cola)} títulos iniciales desde géneros\n")

    campos = ["titulo", "resena", "resumen", "genero", "url", "urls_similares"]
    total = 0
    with open(SALIDA, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        while cola and total < MAX_TITULOS:
            url = cola.popleft()
            soup = get(url)
            if not soup:
                continue
            fila, similares = extraer(url, soup)
            if not fila["titulo"]:
                continue
            w.writerow(fila)
            f.flush()                       # si se corta, no pierdes lo avanzado
            total += 1
            print(f"[{total}/{MAX_TITULOS}] {fila['titulo']}")
            vistos.add(id_titulo(fila["url"]))
            for s in similares:
                if id_titulo(s) not in vistos:
                    vistos.add(id_titulo(s))
                    cola.append(s)

    print(f"\nListo: {total} títulos en {SALIDA}")


if __name__ == "__main__":
    main()
