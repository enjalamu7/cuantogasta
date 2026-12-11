"""Datos solares por provincia (PVGIS, Comisión Europea) y geometría del mapa de España.

Uso (solo hace falta una vez; el resultado se guarda en data/):
    python solar.py                       -> descarga la producción solar de las 52 provincias
    python solar.py --mapa provincias.geojson -> convierte el mapa a trazados SVG
"""
import json
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).parent
F_SOLAR = RAIZ / "data" / "solar.json"
F_MAPA = RAIZ / "data" / "mapa_provincias.json"

# código INE: (nombre, slug, capital, lat, lon)
PROVINCIAS = {
    "01": ("Álava", "alava", "Vitoria", 42.85, -2.67), "02": ("Albacete", "albacete", "Albacete", 38.99, -1.86),
    "03": ("Alicante", "alicante", "Alicante", 38.35, -0.48), "04": ("Almería", "almeria", "Almería", 36.84, -2.46),
    "05": ("Ávila", "avila", "Ávila", 40.66, -4.70), "06": ("Badajoz", "badajoz", "Badajoz", 38.88, -6.97),
    "07": ("Baleares", "baleares", "Palma", 39.57, 2.65), "08": ("Barcelona", "barcelona", "Barcelona", 41.39, 2.17),
    "09": ("Burgos", "burgos", "Burgos", 42.34, -3.70), "10": ("Cáceres", "caceres", "Cáceres", 39.47, -6.37),
    "11": ("Cádiz", "cadiz", "Cádiz", 36.53, -6.29), "12": ("Castellón", "castellon", "Castellón", 39.99, -0.05),
    "13": ("Ciudad Real", "ciudad-real", "Ciudad Real", 38.99, -3.93), "14": ("Córdoba", "cordoba", "Córdoba", 37.89, -4.78),
    "15": ("A Coruña", "a-coruna", "A Coruña", 43.36, -8.41), "16": ("Cuenca", "cuenca", "Cuenca", 40.07, -2.13),
    "17": ("Girona", "girona", "Girona", 41.98, 2.82), "18": ("Granada", "granada", "Granada", 37.18, -3.60),
    "19": ("Guadalajara", "guadalajara", "Guadalajara", 40.63, -3.17), "20": ("Gipuzkoa", "gipuzkoa", "San Sebastián", 43.32, -1.98),
    "21": ("Huelva", "huelva", "Huelva", 37.26, -6.95), "22": ("Huesca", "huesca", "Huesca", 42.14, -0.41),
    "23": ("Jaén", "jaen", "Jaén", 37.77, -3.79), "24": ("León", "leon", "León", 42.60, -5.57),
    "25": ("Lleida", "lleida", "Lleida", 41.62, 0.62), "26": ("La Rioja", "la-rioja", "Logroño", 42.47, -2.45),
    "27": ("Lugo", "lugo", "Lugo", 43.01, -7.56), "28": ("Madrid", "madrid", "Madrid", 40.42, -3.70),
    "29": ("Málaga", "malaga", "Málaga", 36.72, -4.42), "30": ("Murcia", "murcia", "Murcia", 37.99, -1.13),
    "31": ("Navarra", "navarra", "Pamplona", 42.81, -1.65), "32": ("Ourense", "ourense", "Ourense", 42.34, -7.86),
    "33": ("Asturias", "asturias", "Oviedo", 43.36, -5.85), "34": ("Palencia", "palencia", "Palencia", 42.01, -4.53),
    "35": ("Las Palmas", "las-palmas", "Las Palmas de Gran Canaria", 28.12, -15.43), "36": ("Pontevedra", "pontevedra", "Pontevedra", 42.43, -8.64),
    "37": ("Salamanca", "salamanca", "Salamanca", 40.97, -5.66), "38": ("Santa Cruz de Tenerife", "santa-cruz-de-tenerife", "Santa Cruz de Tenerife", 28.46, -16.25),
    "39": ("Cantabria", "cantabria", "Santander", 43.46, -3.80), "40": ("Segovia", "segovia", "Segovia", 40.95, -4.12),
    "41": ("Sevilla", "sevilla", "Sevilla", 37.39, -5.98), "42": ("Soria", "soria", "Soria", 41.76, -2.46),
    "43": ("Tarragona", "tarragona", "Tarragona", 41.12, 1.25), "44": ("Teruel", "teruel", "Teruel", 40.34, -1.11),
    "45": ("Toledo", "toledo", "Toledo", 39.86, -4.02), "46": ("Valencia", "valencia", "Valencia", 39.47, -0.38),
    "47": ("Valladolid", "valladolid", "Valladolid", 41.65, -4.72), "48": ("Bizkaia", "bizkaia", "Bilbao", 43.26, -2.93),
    "49": ("Zamora", "zamora", "Zamora", 41.50, -5.75), "50": ("Zaragoza", "zaragoza", "Zaragoza", 41.65, -0.89),
    "51": ("Ceuta", "ceuta", "Ceuta", 35.89, -5.32), "52": ("Melilla", "melilla", "Melilla", 35.29, -2.94),
}


def descargar_pvgis():
    datos = json.loads(F_SOLAR.read_text(encoding="utf-8")) if F_SOLAR.exists() else {}
    for cod, (nombre, slug, cap, lat, lon) in PROVINCIAS.items():
        if cod in datos:
            continue
        url = (f"https://re.jrc.ec.europa.eu/api/v5_3/PVcalc?lat={lat}&lon={lon}&peakpower=1&loss=14"
               "&optimalangles=1&outputformat=json")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cuantogasta/1.0"}), timeout=60) as r:
                d = json.load(r)
            fx = d["outputs"]["totals"]["fixed"]
            datos[cod] = {
                "anual": round(fx["E_y"], 1),
                "meses": [round(m["E_m"], 1) for m in d["outputs"]["monthly"]["fixed"]],
                "inclinacion": d["inputs"]["mounting_system"]["fixed"]["slope"]["value"],
                "orientacion": d["inputs"]["mounting_system"]["fixed"]["azimuth"]["value"],
            }
            print(cod, nombre, datos[cod]["anual"])
        except Exception as e:
            print("ERROR", cod, nombre, e, file=sys.stderr)
        time.sleep(1.2)
    F_SOLAR.parent.mkdir(parents=True, exist_ok=True)
    F_SOLAR.write_text(json.dumps(datos, ensure_ascii=False, indent=0), encoding="utf-8")


def convertir_mapa(ruta_geojson: str):
    """GeoJSON de provincias -> trazados SVG (ancho 800). Canarias se dibuja en un recuadro abajo a la izquierda."""
    g = json.loads(Path(ruta_geojson).read_text(encoding="utf-8"))
    k = math.cos(math.radians(40))
    lon0, lat_max = -9.5, 44.0
    esc = 800 / ((4.6 - lon0) * k)

    def proy(lon, lat):
        if lon < -12:  # Canarias -> recuadro
            lon, lat = lon + 9.2, lat + 6.3
        return round((lon - lon0) * k * esc, 1), round((lat_max - lat) * esc, 1)

    salida = {}
    for f in g["features"]:
        cod = f["properties"]["cod_prov"]
        geom = f["geometry"]
        polis = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        partes = []
        for poli in polis:
            anillo = poli[0]
            pts, ultimo = [], None
            for lon, lat in anillo[::2] if len(anillo) > 400 else anillo:
                p = proy(lon, lat)
                p = (round(p[0]), round(p[1]))
                if p != ultimo:
                    pts.append(p)
                    ultimo = p
            if len(pts) >= 3:
                partes.append("M" + "L".join(f"{x},{y}" for x, y in pts) + "Z")
        salida[cod] = "".join(partes)
    F_MAPA.write_text(json.dumps(salida), encoding="utf-8")
    print("mapa:", len(salida), "provincias,", F_MAPA.stat().st_size // 1024, "KB")


F_MUNI = RAIZ / "data" / "municipios.json"


def importar_municipios(ruta_csv: str):
    """CSV de Wikidata (ine,nombre,coord,p) -> data/municipios.json sin datos solares todavía."""
    import csv
    previos = json.loads(F_MUNI.read_text(encoding="utf-8")) if F_MUNI.exists() else {}
    d = {}
    for x in csv.DictReader(open(ruta_csv, encoding="utf-8")):
        c = x["ine"].strip()
        if not c.isdigit() or len(c) > 5:
            continue
        c = c.zfill(5)
        if c[:2] not in PROVINCIAS:
            continue
        lon, lat = (float(v) for v in x["coord"].replace("Point(", "").replace(")", "").split())
        if not (27 < lat < 44.5 and -18.5 < lon < 4.5):
            continue
        p = int(float(x["p"] or 0))
        if c not in d or p > d[c]["pob"]:
            d[c] = {"n": x["nombre"], "lat": round(lat, 4), "lon": round(lon, 4), "pob": p}
    for c, v in d.items():
        if c in previos and "kwh" in previos[c]:
            v.update({k: previos[c][k] for k in ("kwh", "m", "inc")})
    F_MUNI.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("municipios:", len(d))


def descargar_municipios(hilos: int = 12):
    """Producción PVGIS de cada municipio (1 kWp, inclinación óptima). Reanudable."""
    from concurrent.futures import ThreadPoolExecutor
    import threading
    d = json.loads(F_MUNI.read_text(encoding="utf-8"))
    pendientes = [c for c, v in d.items() if "kwh" not in v]
    print("pendientes:", len(pendientes), flush=True)
    lock = threading.Lock()
    hechos = [0]

    def uno(c):
        v = d[c]
        url = (f"https://re.jrc.ec.europa.eu/api/v5_3/PVcalc?lat={v['lat']}&lon={v['lon']}&peakpower=1&loss=14"
               "&optimalangles=1&outputformat=json")
        for intento in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cuantogasta/1.0"}), timeout=60) as r:
                    j = json.load(r)
                with lock:
                    v["kwh"] = round(j["outputs"]["totals"]["fixed"]["E_y"])
                    v["m"] = [round(m["E_m"]) for m in j["outputs"]["monthly"]["fixed"]]
                    v["inc"] = j["inputs"]["mounting_system"]["fixed"]["slope"]["value"]
                    hechos[0] += 1
                    if hechos[0] % 500 == 0:
                        F_MUNI.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                        print("hechos", hechos[0], flush=True)
                return
            except urllib.error.HTTPError as e:
                if e.code == 400:  # punto sin datos (mar, etc.)
                    return
                time.sleep(3 * (intento + 1))
            except Exception:
                time.sleep(3 * (intento + 1))
        time.sleep(0.25)

    with ThreadPoolExecutor(hilos) as ex:
        list(ex.map(uno, pendientes))
    F_MUNI.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("FIN. con datos:", sum(1 for v in d.values() if "kwh" in v), "de", len(d), flush=True)


F_TEMP = RAIZ / "data" / "temperaturas.json"


def descargar_temperaturas(pob_min: int = 2000, hilos: int = 6):
    """Temperatura media mensual 2014-2023 (PVGIS MRcalc) de los municipios con página. Reanudable."""
    from concurrent.futures import ThreadPoolExecutor
    import threading
    muni = json.loads(F_MUNI.read_text(encoding="utf-8"))
    temp = json.loads(F_TEMP.read_text(encoding="utf-8")) if F_TEMP.exists() else {}
    pend = [c for c, v in muni.items() if v["pob"] >= pob_min and c not in temp]
    print("pendientes:", len(pend), flush=True)
    lock = threading.Lock()

    def uno(c):
        v = muni[c]
        u = (f"https://re.jrc.ec.europa.eu/api/v5_3/MRcalc?lat={v['lat']}&lon={v['lon']}&horirrad=1&avtemp=1"
             "&startyear=2014&endyear=2023&outputformat=json")
        for intento in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "cuantogasta/1.0"}), timeout=60) as r:
                    j = json.load(r)
                meses = [[] for _ in range(12)]
                for x in j["outputs"]["monthly"]:
                    meses[x["month"] - 1].append(x["T2m"])
                with lock:
                    temp[c] = [round(sum(m) / len(m), 1) for m in meses]
                    if len(temp) % 300 == 0:
                        F_TEMP.write_text(json.dumps(temp, separators=(",", ":")), encoding="utf-8")
                        print("hechos", len(temp), flush=True)
                return
            except urllib.error.HTTPError as e:
                if e.code == 400:
                    return
                time.sleep(3 * (intento + 1))
            except Exception:
                time.sleep(3 * (intento + 1))

    with ThreadPoolExecutor(hilos) as ex:
        list(ex.map(uno, pend))
    F_TEMP.write_text(json.dumps(temp, separators=(",", ":")), encoding="utf-8")
    print("FIN temperaturas:", len(temp), flush=True)


if __name__ == "__main__":
    if "--importar" in sys.argv:
        importar_municipios(sys.argv[sys.argv.index("--importar") + 1])
    elif "--temperaturas" in sys.argv:
        descargar_temperaturas()
    elif "--municipios" in sys.argv:
        descargar_municipios()
    elif "--mapa" in sys.argv:
        convertir_mapa(sys.argv[sys.argv.index("--mapa") + 1])
    else:
        descargar_pvgis()
