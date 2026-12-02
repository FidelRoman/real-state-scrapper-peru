"""Lee el catálogo público completo, sin depender del antiguo API con token."""

import json
import re
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://nexoinmobiliario.pe"
DISTRICTS = {str(code) for code in range(150101, 150145)}
PHASES = {"1": "En Planos", "2": "En Construcción", "3": "Entrega Inmediata"}


def project_id(link):
    """Identifica el mismo proyecto en las URLs antiguas y las nuevas."""
    text = str(link).split("?")[0].rstrip("/")
    old = re.search(r"/proyecto/(?:venta-de-[^-]+-)?(\d+)(?:-|$)", text)
    current = re.search(r"-(\d+)$", text)
    return (old or current).group(1) if (old or current) else text


def create_session():
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(
        total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504]
    )))
    return session


def parse_catalog(html):
    # search_data contiene solo 24 tarjetas; search_all_data es el catálogo del mapa.
    match = re.search(r"var\s+search_all_data\s*=\s*", html)
    if match is None:
        raise ValueError("El listado no contiene search_all_data; no se reemplazarán los datos.")
    records, _ = json.JSONDecoder().raw_decode(html[match.end():])
    total = re.search(r"const\s+totalProyectos\s*=\s*(\d+)", html)
    if not isinstance(records, list) or total is None or len(records) != int(total.group(1)):
        raise ValueError("El catálogo público está incompleto o cambió su formato.")
    return records


def normalize_project(item):
    return {
        "inmobiliaria_nombre": item["builder_name"],
        "inmobiliaria_imagen": item.get("logo_empresa"),
        "proyecto_nombre": item["name"],
        "proyecto_etapa": PHASES.get(str(item["project_phase"]), "Sin etapa"),
        "proyecto_precio": item.get("min_price_soles") or item.get("min_price"),
        "proyecto_direccion": item.get("direccion"),
        "proyecto_link": BASE_URL + "/" + item["full_slug"],
        "proyecto_imagen": "https://e.nexoinmobiliario.pe/customers/" + item["image"],
        "proyecto_distrito": item["distrito"],
        "ubigeo_id": str(item["distrito_ubigeo"]),
        "latitude": item.get("coord_lat"),
        "longitude": item.get("long"),
    }


def main():
    projects = {}
    with create_session() as session:
        for category in ("departamentos", "oficinas", "casas", "lotes"):
            response = session.get(f"{BASE_URL}/{category}/lima", timeout=45)
            response.raise_for_status()
            records = parse_catalog(response.text)
            for item in records:
                if str(item["distrito_ubigeo"]) in DISTRICTS:
                    projects[str(item["project_id"])] = normalize_project(item)
            print(f"  {category}: {len(records)} proyectos en el listado público", flush=True)
    if not projects:
        raise RuntimeError("No se encontraron proyectos de Lima; se conserva el CSV anterior.")
    output = ROOT / "data" / "projects_data.csv"
    output.parent.mkdir(exist_ok=True)
    temporary = output.with_suffix(".tmp")
    pd.DataFrame(projects.values()).to_csv(temporary, index=False, encoding="utf-8")
    temporary.replace(output)
    print(f"Catálogo actualizado: {len(projects)} proyectos en {output}")


if __name__ == "__main__":
    main()
