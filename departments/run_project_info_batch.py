"""Actualiza modelos por proyecto sin borrar el último detalle válido si falla la fuente."""

import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from departments.project_info import get_project_info
from projects.get_projects import project_id

COLUMNS = ["fecha", "medidas", "tipo", "dormitorios", "disponible", "piso",
           "dormitorios_cont", "area", "modelo", "divisa", "precio", "proyecto_link"]


def chunk_dataframe(df, chunk_size=100):
    for start in range(0, len(df), chunk_size):
        yield df.iloc[start:start + chunk_size]


def create_driver():
    options = Options()
    for argument in ("--headless", "--disable-gpu", "--disable-dev-shm-usage", "--no-sandbox"):
        options.add_argument(argument)
    driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(45)
    return driver


def load_previous(data_dir):
    frames = []
    for filename in sorted(data_dir.glob("departments_info_new_*.csv")):
        try:
            frame = pd.read_csv(filename, keep_default_na=False)
        except pd.errors.EmptyDataError:
            print(f"Aviso: se ignora el CSV sin cabecera {filename.name}", flush=True)
            continue
        if not frame.empty:
            if not set(COLUMNS).issubset(frame.columns):
                raise ValueError(f"Esquema inválido en {filename}")
            frames.append(frame)
    by_id = {}
    if frames:
        for row in pd.concat(frames, ignore_index=True).to_dict("records"):
            by_id.setdefault(project_id(row["proyecto_link"]), []).append(row)
    return by_id


def probe(link):
    # Un HTTP 403/404 no debe consumir otros 10 segundos esperando tarjetas en Selenium.
    try:
        with requests.get(link, timeout=30, stream=True) as response:
            return response.status_code
    except requests.RequestException:
        return "error de red"


def select_rows(link, fresh, previous):
    if fresh:
        return [dict(row, proyecto_link=link) for row in fresh], False
    # Mantener la URL actual permite unir modelos históricos al catálogo actualizado.
    return [dict(row, proyecto_link=link) for row in previous.get(project_id(link), [])], True


def main(data_dir=None):
    data_dir = Path(data_dir or ROOT / "data")
    projects = pd.read_csv(data_dir / "projects_data.csv", keep_default_na=False)
    if projects.empty or "proyecto_link" not in projects:
        raise ValueError("El catálogo debe contener proyectos con proyecto_link.")
    previous = load_previous(data_dir)
    outputs = []
    failures = Counter()
    refreshed = retained = missing = total_rows = 0
    print(f"Iniciando procesamiento de {len(projects)} proyectos...", flush=True)
    for i, chunk in enumerate(chunk_dataframe(projects), start=1):
        links = chunk["proyecto_link"].tolist()
        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(probe, links))
        rows = []
        driver = None
        try:
            for link, status in zip(links, statuses):
                fresh = []
                if status == 200:
                    if driver is None:
                        driver = create_driver()
                    fresh = get_project_info(link, driver=driver)
                    if not fresh:
                        failures["sin modelos legibles"] += 1
                else:
                    failures[f"HTTP {status}"] += 1
                selected, fallback = select_rows(link, fresh, previous)
                if fallback:
                    retained += bool(selected)
                    missing += not selected
                else:
                    refreshed += 1
                rows.extend(selected)
        finally:
            if driver is not None:
                driver.quit()
        # Incluso un chunk sin resultados tiene cabecera y puede leerse con pandas.
        temporary = data_dir / f"departments_info_new_{i}.csv.tmp"
        pd.DataFrame(rows, columns=COLUMNS).to_csv(temporary, index=False, encoding="utf-8")
        outputs.append(temporary)
        total_rows += len(rows)
        print(f"Chunk {i}: {len(rows)} modelos; {refreshed} proyectos refrescados, "
              f"{retained} con detalle anterior, {missing} sin detalle", flush=True)
    if total_rows == 0:
        for temporary in outputs:
            temporary.unlink()
        raise RuntimeError("No hay modelos nuevos ni detalle anterior válido; no se publicará un dashboard vacío.")
    for temporary in outputs:
        temporary.replace(temporary.with_suffix(""))
    for old in data_dir.glob("departments_info_new_*.csv"):
        if old not in {temporary.with_suffix("") for temporary in outputs}:
            old.unlink()
    status = {
        "consultado": datetime.now(ZoneInfo("America/Lima")).isoformat(timespec="seconds"),
        "proyectos_consultados": len(projects),
        "proyectos_actualizados": refreshed,
        "proyectos_con_detalle_anterior": retained,
        "proyectos_sin_detalle": missing,
        "errores": dict(failures),
    }
    (data_dir / "scrape_status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n")
    if failures:
        print(f"::warning::Fuente parcialmente disponible: {dict(failures)}. "
              f"Se conserva detalle anterior de {retained} proyectos; {refreshed} actualizados.", flush=True)
    print(f"Total: {total_rows} modelos. Estado de actualización en data/scrape_status.json", flush=True)


if __name__ == "__main__":
    main()
