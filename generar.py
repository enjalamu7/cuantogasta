"""Genera la web estática de CuántoGasta.

1. Descarga de Red Eléctrica (REE) los precios PVPC hora a hora que falten y los guarda en data/historico.
2. Genera todas las páginas en dist/ (precio de hoy, mañana, histórico, calculadoras y una página por aparato).

Uso:  python generar.py            (descarga + genera)
      python generar.py --sin-red  (solo genera con los datos ya guardados)
"""
import datetime as dt
import html
import json
import os
import shutil
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from aparatos import APARATOS, CATEGORIAS

RAIZ = Path(__file__).parent
DATOS = RAIZ / "data" / "historico"
DIST = RAIZ / "dist"
ESTATICOS = RAIZ / "static"

SITE_URL = os.environ.get("SITE_URL", "https://enjalamu7.github.io/cuantogasta").rstrip("/")
BASE = urllib.parse.urlparse(SITE_URL).path.rstrip("/")  # "/cuantogasta" o "" con dominio propio
TAG = os.environ.get("AMAZON_TAG", "mamimami-21")
NOMBRE = "CuántoGasta"
TZ = ZoneInfo("Europe/Madrid")

# Impuesto eléctrico (5,11269632 %) + IVA 21 %. No incluye término de potencia ni alquiler de contador.
IMP = 1.0511269632 * 1.21
TARIFA_FIJA = 0.14  # €/kWh sin impuestos, precio típico de una tarifa fija de mercado libre (editable por el usuario)
DIAS_HISTORICO = 45

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

esc = html.escape


# --------------------------------------------------------------------------- datos
def descargar(desde: dt.date, hasta: dt.date) -> dict:
    """Devuelve {fecha_iso: [precio €/MWh de cada hora]} del PVPC 2.0TD (sin impuestos)."""
    url = ("https://apidatos.ree.es/es/datos/mercados/precios-mercados-tiempo-real?"
           f"start_date={desde.isoformat()}T00:00&end_date={hasta.isoformat()}T23:59&time_trunc=hour")
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "cuantogasta-generador/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    serie = next(i for i in d["included"] if i["type"] == "PVPC")["attributes"]["values"]
    por_dia: dict = {}
    for v in serie:
        s = v["datetime"]  # 2026-12-11T00:00:00.000+01:00 (hora local española)
        fecha, hora = s[:10], int(s[11:13])
        por_dia.setdefault(fecha, {}).setdefault(hora, []).append(v["value"])
    salida = {}
    for fecha, horas in por_dia.items():
        salida[fecha] = [round(sum(vs) / len(vs), 2) for _, vs in sorted(horas.items())]
    return salida


def actualizar_datos():
    DATOS.mkdir(parents=True, exist_ok=True)
    hoy = dt.datetime.now(TZ).date()
    inicio = hoy - dt.timedelta(days=DIAS_HISTORICO)
    faltan = [inicio + dt.timedelta(days=i) for i in range((hoy - inicio).days + 2)
              if not (DATOS / f"{(inicio + dt.timedelta(days=i)).isoformat()}.json").exists()]
    if not faltan:
        return
    a = faltan[0]
    while a <= faltan[-1]:
        b = min(a + dt.timedelta(days=14), faltan[-1])
        try:
            datos = descargar(a, b)
        except Exception as e:  # la web se genera igualmente con lo que haya
            print(f"Aviso: no se pudo descargar {a}..{b}: {e}", file=sys.stderr)
            datos = {}
        for fecha, precios in datos.items():
            if len(precios) >= 23:
                (DATOS / f"{fecha}.json").write_text(json.dumps({"fecha": fecha, "precios": precios}), encoding="utf-8")
                print("guardado", fecha)
        a = b + dt.timedelta(days=1)
        time.sleep(1)


def cargar_datos() -> dict:
    out = {}
    for f in sorted(DATOS.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        out[d["fecha"]] = d["precios"]
    return out


# --------------------------------------------------------------------------- utilidades
def fecha_larga(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"


def fecha_corta(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day} de {MESES[d.month - 1]}"


def dec(x: float, d: int) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def eur(x: float, dec: int = 2) -> str:
    s = f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} €"


def kwh(p_mwh: float) -> float:
    return p_mwh / 1000


def url(ruta: str) -> str:
    return f"{BASE}{ruta}"


def amazon(q: str) -> str:
    return f"https://www.amazon.es/s?k={urllib.parse.quote_plus(q)}&tag={TAG}"


def franja(h: int, n: int = 1) -> str:
    return f"{h:02d}:00 – {(h + n) % 24:02d}:00"


def mejor_ventana(precios: list, n: int):
    """Ventana de n horas consecutivas más barata: (hora_inicio, media €/MWh)."""
    n = max(1, min(n, len(precios)))
    mejores = [(sum(precios[i:i + n]) / n, i) for i in range(len(precios) - n + 1)]
    media, h = min(mejores)
    return h, media


def resumen(precios: list) -> dict:
    media = sum(precios) / len(precios)
    hmin = min(range(len(precios)), key=precios.__getitem__)
    hmax = max(range(len(precios)), key=precios.__getitem__)
    return dict(media=media, hmin=hmin, hmax=hmax, pmin=precios[hmin], pmax=precios[hmax])


def nivel(p: float, precios: list) -> str:
    orden = sorted(precios)
    t1, t2 = orden[len(orden) // 3], orden[2 * len(orden) // 3]
    return "bajo" if p < t1 else ("medio" if p < t2 else "alto")


def coste_unidad(a: dict, precio_kwh: float) -> tuple:
    """(coste, etiqueta) de una unidad de uso del aparato con un precio €/kWh con impuestos."""
    if a["modo"] == "hora":
        return a["w"] / 1000 * a["factor"] * precio_kwh, "hora de uso"
    if a["modo"] == "uso":
        return a["kwh_uso"] * precio_kwh, a["uso"]
    return a["kwh_dia"] * precio_kwh, "día"


def coste_mes(a: dict, precio_kwh: float) -> float:
    if a["modo"] == "hora":
        return a["w"] / 1000 * a["factor"] * a["horas"] * 30 * precio_kwh
    if a["modo"] == "uso":
        return a["kwh_uso"] * a["usos_semana"] * 30 / 7 * precio_kwh
    return a["kwh_dia"] * 30 * precio_kwh


def uso_tipico(a: dict) -> str:
    if a["modo"] == "hora":
        h = a["horas"]
        if h < 1:
            return f"{round(h * 60)} minutos al día"
        return f"{str(h).replace('.', ',')} horas al día"
    if a["modo"] == "uso":
        return f"{a['usos_semana']} {a['uso']}{'s' if a['usos_semana'] != 1 and not a['uso'].endswith('s') and ' ' not in a['uso'] else ''} a la semana"
    return "encendido las 24 horas"


# --------------------------------------------------------------------------- plantilla
def pagina(ruta: str, titulo: str, desc: str, cuerpo: str, jsonld=None, h_titulo=None) -> None:
    canon = f"{SITE_URL}{ruta}"
    ld = ""
    for j in (jsonld if isinstance(jsonld, list) else [jsonld] if jsonld else []):
        ld += f'<script type="application/ld+json">{json.dumps(j, ensure_ascii=False)}</script>\n'
    nav = [("/", "Precio hoy"), ("/precio-luz-manana/", "Mañana"), ("/cuanto-consume/", "Aparatos"),
           ("/que-calefaccion-gasta-menos/", "Calefacción"), ("/calculadora-consumo-electrico/", "Calculadora")]
    nav_html = "".join(f'<a href="{url(r)}"{" aria-current=page" if r == ruta else ""}>{t}</a>' for r, t in nav)
    doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titulo)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{canon}">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(titulo)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{canon}">
<meta property="og:locale" content="es_ES">
<meta name="theme-color" content="#0f766e">
<link rel="icon" href="{url('/static/icono.svg')}" type="image/svg+xml">
<link rel="stylesheet" href="{url('/static/estilo.css')}?v=3">
{ld}</head>
<body>
<header class="top"><div class="wrap">
<a class="logo" href="{url('/')}"><span class="rayo">⚡</span>{NOMBRE}</a>
<nav>{nav_html}</nav>
</div></header>
<main class="wrap">
{cuerpo}
</main>
<footer><div class="wrap">
<p><strong>{NOMBRE}</strong> calcula lo que cuesta encender cada aparato con el precio real de la luz en España. Precios del PVPC 2.0TD publicados por <a href="https://www.ree.es/es/apidatos" rel="noopener">Red Eléctrica</a>, actualizados a diario de forma automática. Los costes son estimaciones orientativas.</p>
<p class="afil">En calidad de Afiliado de Amazon, obtenemos ingresos por las compras adscritas que cumplen los requisitos aplicables. Algunos enlaces de esta web son de afiliado: a ti no te cuestan nada más.</p>
<p><a href="{url('/precio-luz/')}">Histórico de precios</a> · <a href="{url('/aviso-legal/')}">Aviso legal y privacidad</a></p>
</div></footer>
<script src="{url('/static/app.js')}?v=3" defer></script>
</body>
</html>
"""
    destino = DIST / ruta.lstrip("/") / "index.html" if ruta.endswith("/") else DIST / ruta.lstrip("/")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(doc, encoding="utf-8")
    SITEMAP.append(canon)


SITEMAP: list = []


# --------------------------------------------------------------------------- bloques
def grafico(precios: list, fecha: str) -> str:
    alto, ancho_barra, hueco = 160, 26, 6
    pmax = max(precios) * 1.08
    barras = []
    for h, p in enumerate(precios):
        x = h * (ancho_barra + hueco)
        alt = p / pmax * alto
        barras.append(
            f'<g class="b {nivel(p, precios)}" data-hora="{h}"><rect x="{x}" y="{alto - alt:.1f}" width="{ancho_barra}" height="{alt:.1f}" rx="4">'
            f'<title>{franja(h)}: {dec(kwh(p), 4)} €/kWh</title></rect>'
            f'<text x="{x + ancho_barra / 2}" y="{alto + 16}" text-anchor="middle">{h}</text></g>')
    ancho = len(precios) * (ancho_barra + hueco) - hueco
    return (f'<figure class="grafico" data-fecha="{fecha}"><svg viewBox="0 0 {ancho} {alto + 22}" role="img" '
            f'aria-label="Precio de la luz por horas el {fecha_larga(fecha)}">{"".join(barras)}</svg>'
            f'<figcaption><span class="ley bajo"></span>Barato <span class="ley medio"></span>Medio <span class="ley alto"></span>Caro · Precio PVPC sin impuestos</figcaption></figure>')


def tabla_horas(precios: list, fecha: str) -> str:
    filas = []
    for h, p in enumerate(precios):
        filas.append(f'<tr class="{nivel(p, precios)}" data-hora="{h}"><td>{franja(h)}</td>'
                     f'<td><strong>{dec(kwh(p), 4)}</strong></td><td>{dec(kwh(p) * IMP, 4)}</td></tr>')
    return (f'<table class="horas" data-fecha="{fecha}"><thead><tr><th>Hora</th><th>€/kWh sin impuestos</th><th>€/kWh con impuestos*</th></tr></thead>'
            f'<tbody>{"".join(filas)}</tbody></table>'
            '<p class="nota">* Con impuesto eléctrico (5,11 %) e IVA (21 %). No incluye el término de potencia ni el alquiler del contador, que se pagan aparte aunque no consumas.</p>')


def tarjetas_resumen(precios: list) -> str:
    r = resumen(precios)
    return f"""<div class="tarjetas">
<div class="t"><span>Precio medio</span><strong>{dec(kwh(r['media']), 4)} €/kWh</strong><small>{dec(kwh(r['media']) * IMP, 3)} € con impuestos</small></div>
<div class="t bajo"><span>Hora más barata</span><strong>{franja(r['hmin'])}</strong><small>{dec(kwh(r['pmin']), 4)} €/kWh</small></div>
<div class="t alto"><span>Hora más cara</span><strong>{franja(r['hmax'])}</strong><small>{dec(kwh(r['pmax']), 4)} €/kWh</small></div>
</div>"""


DURACION = {"lavadora": 2, "lavavajillas": 3, "secadora": 2, "termo-electrico": 3, "coche-electrico": 5}


def bloque_mejores_horas(precios: list) -> str:
    items = []
    for a in APARATOS:
        if not a.get("desplazable"):
            continue
        n = DURACION.get(a["slug"], 2)
        h, m = mejor_ventana(precios, n)
        ahorro = 1 - m / max(sum(precios[i:i + n]) / n for i in range(len(precios) - n + 1))
        items.append(f'<li><a href="{url("/cuanto-consume/" + a["slug"] + "/")}"><strong>{a["nombre"].capitalize()}</strong></a>: '
                     f'de {franja(h, n)} <span class="pill bajo">{ahorro * 100:.0f} % más barato que en la peor franja</span></li>')
    return "<ul class='mejores'>" + "".join(items) + "</ul>"


def bloque_ahora(precio_kwh: float, slugs: list) -> str:
    celdas = []
    for s in slugs:
        a = next(x for x in APARATOS if x["slug"] == s)
        c, lab = coste_unidad(a, precio_kwh)
        celdas.append(f'<a class="ap" href="{url("/cuanto-consume/" + s + "/")}"><span>{a["nombre"].capitalize()}</span>'
                      f'<strong>{eur(c, 2 if c >= 0.1 else 3)}</strong><small>por {lab}</small></a>')
    return f'<div class="rejilla">{"".join(celdas)}</div>'


def caja_amazon(q: str, texto: str) -> str:
    return (f'<aside class="amz"><p>{texto}</p><a class="btn" href="{amazon(q)}" rel="sponsored nofollow noopener" target="_blank">'
            f'Ver modelos en Amazon →</a><small>Enlace de afiliado</small></aside>')


# --------------------------------------------------------------------------- páginas
def pagina_dia(ruta: str, fecha: str, precios: list, titulo: str, h1: str, intro: str, extra: str = "", jsonld=None):
    r = resumen(precios)
    pm = kwh(r["media"]) * IMP
    cuerpo = f"""
<section class="hero">
<p class="fecha">{fecha_larga(fecha).capitalize()}</p>
<h1>{h1}</h1>
<p class="lead">{intro}</p>
{tarjetas_resumen(precios)}
</section>
{grafico(precios, fecha)}
<p class="ahora-txt" data-fecha="{fecha}" hidden></p>
<h2>Cuándo poner los electrodomésticos</h2>
<p>Las franjas más baratas del día para los aparatos que puedes programar:</p>
{bloque_mejores_horas(precios)}
<h2>¿Cuánto cuesta encender cada aparato?</h2>
<p>Con el precio medio de este día ({dec(pm, 3)} €/kWh con impuestos):</p>
{bloque_ahora(pm, ["calefactor", "radiador-de-aceite", "bomba-de-calor", "manta-electrica", "lavadora", "secadora", "horno", "termo-electrico"])}
<p><a href="{url('/cuanto-consume/')}">Ver los {len(APARATOS)} aparatos →</a></p>
{extra}
<h2>Precio de la luz hora a hora</h2>
{tabla_horas(precios, fecha)}
"""
    pagina(ruta, titulo, f"Precio de la luz PVPC el {fecha_larga(fecha)}: media {dec(kwh(r['media']), 4)} €/kWh. Hora más barata {franja(r['hmin'])}, más cara {franja(r['hmax'])}. Cuánto cuesta cada aparato.",
           cuerpo, jsonld)


def generar_paginas(datos: dict):
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    shutil.copytree(ESTATICOS, DIST / "static")
    for f in (RAIZ / "raiz").glob("*"):
        shutil.copy(f, DIST / f.name)

    ahora = dt.datetime.now(TZ)
    hoy, manana = ahora.date().isoformat(), (ahora.date() + dt.timedelta(days=1)).isoformat()
    fechas = sorted(datos)
    if not fechas:
        raise SystemExit("No hay datos de precios")
    f_hoy = hoy if hoy in datos else max(f for f in fechas if f <= hoy) if any(f <= hoy for f in fechas) else fechas[-1]
    p_hoy = datos[f_hoy]
    precio_ref = kwh(resumen(p_hoy)["media"]) * IMP
    aviso_hoy = "" if f_hoy == hoy else f'<p class="aviso">Todavía no tenemos los datos de hoy; mostramos los del {fecha_larga(f_hoy)}.</p>'

    # --- portada
    faq_home = [
        ("¿A qué hora es más barata la luz hoy?", f"Hoy, {fecha_larga(f_hoy)}, la hora más barata es de {franja(resumen(p_hoy)['hmin'])}, a {dec(kwh(resumen(p_hoy)['pmin']), 4)} €/kWh sin impuestos."),
        ("¿Estos precios valen para mi tarifa?", "Son los precios de la tarifa regulada PVPC (2.0TD), que cambia cada hora. Si tienes una tarifa de mercado libre con precio fijo, pagas siempre lo mismo y la hora no importa, salvo que tengas discriminación horaria."),
        ("¿Cuándo se publica el precio de mañana?", "Red Eléctrica publica el precio del día siguiente hacia las 20:30. Esta web se actualiza sola poco después."),
    ]
    pagina_dia("/", f_hoy, p_hoy,
               f"Precio de la luz hoy {fecha_corta(f_hoy)} por horas y cuánto gasta cada aparato | {NOMBRE}",
               "Precio de la luz hoy, hora a hora",
               "Consulta cuándo es más barata la luz, a qué hora poner la lavadora y cuánto te cuesta de verdad encender la calefacción, el horno o la secadora con el precio de hoy.",
               aviso_hoy + faq_html(faq_home) + caja_amazon("enchufe inteligente programable consumo", "Un enchufe inteligente con medidor de consumo te deja programar el termo o la lavadora en las horas baratas y ver cuánto gasta cada aparato de verdad."),
               jsonld=[{"@context": "https://schema.org", "@type": "WebSite", "name": NOMBRE, "url": SITE_URL + "/", "inLanguage": "es-ES"}, faq_ld(faq_home)])
    hoy_alias = f_hoy

    # --- mañana
    if manana in datos:
        pagina_dia("/precio-luz-manana/", manana, datos[manana],
                   f"Precio de la luz mañana {fecha_corta(manana)} por horas | {NOMBRE}",
                   "Precio de la luz mañana, hora a hora",
                   "Planifica mañana: las horas más baratas para poner la lavadora, el lavavajillas o cargar el coche, y cuánto te costará cada aparato.")
    else:
        pagina("/precio-luz-manana/", f"Precio de la luz mañana por horas | {NOMBRE}",
               "Precio de la luz PVPC de mañana hora a hora. Se publica cada día hacia las 20:30.",
               f"""<section class="hero"><h1>Precio de la luz mañana</h1>
<p class="lead">Red Eléctrica publica los precios de mañana cada día hacia las <strong>20:30</strong>. Esta página se actualiza sola en cuanto salen.</p>
<p><a class="btn" href="{url('/')}">Ver el precio de hoy →</a></p></section>""")

    # --- histórico
    filas = []
    for f in sorted(fechas, reverse=True):
        r = resumen(datos[f])
        ruta = f"/precio-luz/{f}/"
        pagina_dia(ruta, f, datos[f], f"Precio de la luz el {fecha_larga(f)} por horas | {NOMBRE}",
                   f"Precio de la luz el {fecha_corta(f)} de {f[:4]}",
                   f"Precio PVPC hora a hora del {fecha_larga(f)}, con la hora más barata y la más cara del día.")
        filas.append(f'<tr><td><a href="{url(ruta)}">{fecha_larga(f).capitalize()}</a></td><td>{dec(kwh(r["media"]), 4)}</td>'
                     f'<td>{franja(r["hmin"])}</td><td>{franja(r["hmax"])}</td></tr>')
    pagina("/precio-luz/", f"Histórico del precio de la luz por días | {NOMBRE}",
           "Precio medio de la luz PVPC de cada día, con la hora más barata y la más cara.",
           f"""<h1>Histórico del precio de la luz</h1><p class="lead">Precio PVPC sin impuestos de cada día. Pulsa en un día para verlo hora a hora.</p>
<table class="horas"><thead><tr><th>Día</th><th>Media €/kWh</th><th>Más barata</th><th>Más cara</th></tr></thead><tbody>{''.join(filas)}</tbody></table>""")

    # --- aparatos
    generar_aparatos(p_hoy, f_hoy, precio_ref)
    generar_calculadora(precio_ref, f_hoy)
    generar_calefaccion(precio_ref, f_hoy)
    generar_legal()

    # --- 404, robots, sitemap, datos para el JS
    pagina("/404.html", f"Página no encontrada | {NOMBRE}", "Página no encontrada",
           f'<h1>No encontramos esa página</h1><p><a class="btn" href="{url("/")}">Ir al precio de la luz de hoy</a></p>')
    SITEMAP.remove(f"{SITE_URL}/404.html")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    hoy_iso = dt.date.today().isoformat()
    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{u}</loc><lastmod>{hoy_iso}</lastmod></url>\n" for u in SITEMAP) + "</urlset>\n", encoding="utf-8")
    (DIST / "static" / "precios.json").write_text(json.dumps({"hoy": hoy_alias, "precios": {f: datos[f] for f in fechas[-3:]}, "imp": IMP}), encoding="utf-8")
    (DIST / ".nojekyll").write_text("")
    print(f"Generadas {len(SITEMAP)} páginas en {DIST}")


def faq_html(faq: list) -> str:
    return "<h2>Preguntas frecuentes</h2>" + "".join(f"<details><summary>{esc(q)}</summary><p>{esc(r)}</p></details>" for q, r in faq)


def faq_ld(faq: list) -> dict:
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": r}} for q, r in faq]}


def generar_aparatos(p_hoy: list, f_hoy: str, precio_ref: float):
    fijo = TARIFA_FIJA * IMP
    r = resumen(p_hoy)
    barato, caro = kwh(r["pmin"]) * IMP, kwh(r["pmax"]) * IMP
    tarjetas = {c: [] for c in CATEGORIAS}
    for a in APARATOS:
        nombre, art = a["nombre"], a["art"]
        Nombre = nombre[0].upper() + nombre[1:]
        c_ref, lab = coste_unidad(a, precio_ref)
        c_fijo, _ = coste_unidad(a, fijo)
        c_bar, _ = coste_unidad(a, barato)
        c_car, _ = coste_unidad(a, caro)
        mes_ref, mes_fijo = coste_mes(a, precio_ref), coste_mes(a, fijo)
        ruta = f"/cuanto-consume/{a['slug']}/"
        tarjetas[a["cat"]].append(f'<a class="ap" href="{url(ruta)}"><span>{Nombre}</span><strong>{eur(c_ref, 2 if c_ref >= 0.1 else 3)}</strong><small>por {lab}</small></a>')

        if a["modo"] == "hora":
            consumo_txt = (f"{art.capitalize()} {nombre} tiene una potencia típica de <strong>{a['w']:,} W</strong>".replace(",", ".")
                           + (f", aunque con termostato funciona de media alrededor del {a['factor'] * 100:.0f} % del tiempo: unos <strong>{dec(a['w'] * a['factor'] / 1000, 2)} kWh por hora</strong>." if a["factor"] < 1 else f": consume <strong>{dec(a['w'] / 1000, 2)} kWh por cada hora</strong> encendido."))
            tabla_filas = "".join(
                f"<tr><td>{h} h/día</td><td>{eur(a['w'] / 1000 * a['factor'] * h * 30 * precio_ref)}</td><td>{eur(a['w'] / 1000 * a['factor'] * h * 30 * fijo)}</td></tr>"
                for h in ([0.25, 0.5, 1, 2] if a["horas"] < 1 else [1, 2, 4, 6, 8]))
            calc = (f'<form class="calc" data-modo="hora" onsubmit="return false"><div class="campos">'
                    f'<label>Potencia (W)<input name="w" type="number" min="1" value="{a["w"]}"></label>'
                    f'<label>% del tiempo funcionando<input name="factor" type="number" min="1" max="100" value="{a["factor"] * 100:.0f}"></label>'
                    f'<label>Horas al día<input name="horas" type="number" min="0" step="0.25" value="{a["horas"]}"></label>')
        elif a["modo"] == "uso":
            consumo_txt = f"Cada {a['uso']} con {art} {nombre} consume de media unos <strong>{str(a['kwh_uso']).replace('.', ',')} kWh</strong>."
            tabla_filas = "".join(
                f"<tr><td>{n} a la semana</td><td>{eur(a['kwh_uso'] * n * 30 / 7 * precio_ref)}</td><td>{eur(a['kwh_uso'] * n * 30 / 7 * fijo)}</td></tr>"
                for n in [1, 3, 5, 7, 14])
            calc = (f'<form class="calc" data-modo="uso" onsubmit="return false"><div class="campos">'
                    f'<label>kWh por {a["uso"]}<input name="kwh" type="number" min="0" step="0.01" value="{a["kwh_uso"]}"></label>'
                    f'<label>Usos a la semana<input name="usos" type="number" min="0" value="{a["usos_semana"]}"></label>')
        else:
            consumo_txt = f"{art.capitalize()} {nombre} consume de media unos <strong>{str(a['kwh_dia']).replace('.', ',')} kWh al día</strong> ({a['kwh_dia'] * 365:.0f} kWh al año)."
            tabla_filas = "".join(
                f"<tr><td>{k} kWh/día</td><td>{eur(k * 30 * precio_ref)}</td><td>{eur(k * 30 * fijo)}</td></tr>" for k in [0.3, 0.5, 0.8, 1.2, 2])
            calc = (f'<form class="calc" data-modo="dia" onsubmit="return false"><div class="campos">'
                    f'<label>kWh al día<input name="kwh" type="number" min="0" step="0.05" value="{a["kwh_dia"]}"></label>')
        calc += (f'<label>Precio €/kWh<input name="precio" type="number" min="0" step="0.001" value="{precio_ref:.4f}"></label></div>'
                 f'<div class="preset"><button type="button" data-precio="{precio_ref:.3f}">PVPC hoy</button><button type="button" data-precio="{fijo:.3f}">Tarifa fija típica</button><button type="button" data-precio="{barato:.3f}">Hora más barata hoy</button></div>'
                 '<output class="res"></output></form>')

        desplazable = ""
        if a.get("desplazable"):
            n = DURACION.get(a["slug"], 2)
            h, m = mejor_ventana(p_hoy, n)
            desplazable = (f"<h2>La mejor hora para usar {art} {nombre} hoy</h2><p>Con el PVPC, hoy {fecha_larga(f_hoy)} la franja de {n} horas más barata es "
                           f"<strong>de {franja(h, n)}</strong>, a una media de {dec(kwh(m) * IMP, 3)} €/kWh con impuestos. "
                           f"<a href='{url('/')}'>Ver todas las horas de hoy</a>.</p>")

        faq = [
            (f"¿Cuánto cuesta {'una hora de ' + nombre if a['modo'] == 'hora' else 'cada ' + lab + ' de ' + nombre if a['modo'] == 'uso' else 'al día ' + art + ' ' + nombre}?",
             f"Con el precio medio de la luz PVPC de hoy ({dec(precio_ref, 3)} €/kWh con impuestos) cuesta unos {eur(c_ref, 3)}. Con una tarifa fija típica de {dec(fijo, 3)} €/kWh, unos {eur(c_fijo, 3)}."),
            (f"¿Cuánto gasta al mes {art} {nombre}?",
             f"Con un uso típico de {uso_tipico(a)}, unos {eur(mes_ref)} al mes con el PVPC de hoy o {eur(mes_fijo)} con una tarifa fija típica."),
        ]
        if a["modo"] == "hora":
            faq.append((f"¿Cuántos kWh consume {art} {nombre}?",
                        f"Unos {dec(a['w'] * a['factor'] / 1000, 2)} kWh por hora de uso real, con una potencia nominal de {a['w']} W."))
        cuerpo = f"""
<p class="miga"><a href="{url('/cuanto-consume/')}">Aparatos</a> › {a['cat']}</p>
<section class="hero">
<h1>¿Cuánto consume {art} {nombre}?</h1>
<p class="lead">{a['intro']}</p>
<div class="tarjetas">
<div class="t"><span>Por {lab}, PVPC hoy</span><strong>{eur(c_ref, 3)}</strong><small>{dec(precio_ref, 3)} €/kWh con impuestos</small></div>
<div class="t"><span>Al mes (uso típico)</span><strong>{eur(mes_ref)}</strong><small>{uso_tipico(a)}</small></div>
<div class="t"><span>Por {lab}, tarifa fija</span><strong>{eur(c_fijo, 3)}</strong><small>{dec(fijo, 3)} €/kWh con impuestos</small></div>
</div>
</section>
<h2>Calcula tu gasto</h2>
<p>Cambia los datos por los de tu aparato (la potencia viene en la etiqueta o en el manual) y por el precio de tu factura.</p>
{calc}
<h2>Consumo {'de ' + art if art == 'un' else 'de ' + art} {nombre}</h2>
<p>{consumo_txt}</p>
<p>La hora en que lo uses importa si tienes el PVPC: hoy, en la hora más barata cuesta <strong>{eur(c_bar, 3)}</strong> por {lab} y en la más cara <strong>{eur(c_car, 3)}</strong>.</p>
<table class="horas"><thead><tr><th>Uso</th><th>Al mes (PVPC hoy)</th><th>Al mes (tarifa fija)</th></tr></thead><tbody>{tabla_filas}</tbody></table>
{desplazable}
<h2>Cómo gastar menos</h2>
<ul>{''.join(f'<li>{c}</li>' for c in a['consejos'])}</ul>
{caja_amazon(a['amazon'], f"¿Buscas {art} {nombre} que gaste menos? Fíjate en la etiqueta energética y en el consumo en kWh que indica el fabricante.")}
{faq_html(faq)}
<h2>Otros aparatos</h2>
<div class="rejilla">{''.join(otros(a))}</div>
"""
        pagina(ruta, f"¿Cuánto consume {art} {nombre}? Coste por {lab} y al mes hoy | {NOMBRE}",
               f"Cuánto gasta {art} {nombre}: {eur(c_ref, 3)} por {lab} con el precio de la luz de hoy y unos {eur(mes_ref)} al mes. Calculadora con tu potencia y tu tarifa.",
               cuerpo, faq_ld(faq))

    secciones = "".join(f"<h2>{c}</h2><div class='rejilla'>{''.join(t)}</div>" for c, t in tarjetas.items() if t)
    pagina("/cuanto-consume/", f"Cuánto consume cada electrodoméstico (coste actualizado hoy) | {NOMBRE}",
           "Lo que cuesta usar la calefacción, la lavadora, la secadora, el horno o la nevera con el precio de la luz de hoy.",
           f"<h1>¿Cuánto consume cada aparato?</h1><p class='lead'>Coste con el precio medio PVPC de hoy ({dec(precio_ref, 3)} €/kWh con impuestos). Pulsa en un aparato para calcularlo con tus datos.</p>{secciones}")


def otros(a: dict) -> list:
    mismos = [x for x in APARATOS if x["cat"] == a["cat"] and x is not a]
    resto = [x for x in APARATOS if x["cat"] != a["cat"]]
    sel = (mismos + resto)[:6]
    return [f'<a class="ap" href="{url("/cuanto-consume/" + x["slug"] + "/")}"><span>{x["nombre"][0].upper() + x["nombre"][1:]}</span></a>' for x in sel]


def generar_calculadora(precio_ref: float, f_hoy: str):
    fijo = TARIFA_FIJA * IMP
    opciones = "".join(f'<option value="{a["w"]}">{a["nombre"]} ({a["w"]} W)</option>' for a in APARATOS if a["modo"] == "hora")
    cuerpo = f"""
<section class="hero"><h1>Calculadora de consumo eléctrico</h1>
<p class="lead">Calcula cuánto te cuesta cualquier aparato por hora, al día, al mes y al año. Solo necesitas la potencia (en vatios, viene en la etiqueta) y las horas que lo usas.</p></section>
<form class="calc" data-modo="hora" onsubmit="return false">
<div class="campos">
<label>Aparato (opcional)<select name="preset"><option value="">— Elige uno o escribe la potencia —</option>{opciones}</select></label>
<label>Potencia (W)<input name="w" type="number" min="1" value="1000"></label>
<label>% del tiempo funcionando<input name="factor" type="number" min="1" max="100" value="100"></label>
<label>Horas al día<input name="horas" type="number" min="0" step="0.25" value="3"></label>
<label>Precio €/kWh<input name="precio" type="number" min="0" step="0.001" value="{precio_ref:.4f}"></label>
</div>
<div class="preset"><button type="button" data-precio="{precio_ref:.3f}">PVPC hoy</button><button type="button" data-precio="{fijo:.3f}">Tarifa fija típica</button></div>
<output class="res"></output>
</form>
<h2>Cómo se calcula</h2>
<p><strong>Coste = potencia (kW) × horas × precio del kWh.</strong> Un aparato de 2.000 W encendido una hora consume 2 kWh. Si el kWh te cuesta {dec(precio_ref, 3)} €, esa hora te cuesta {eur(2 * precio_ref)}.</p>
<p>Los aparatos con termostato (radiadores, hornos, neveras) no funcionan a tope todo el tiempo: por eso puedes indicar el porcentaje del tiempo que funcionan de verdad. Si no lo sabes, un 60 % es una buena estimación para un radiador con termostato.</p>
<p>¿De dónde sale el precio? El precio por defecto es la media de hoy de la tarifa regulada (PVPC) con impuestos. Si tienes una tarifa de mercado libre, mira en tu factura el precio del «término de energía» y súmale aproximadamente un 27 % de impuestos.</p>
{caja_amazon("medidor consumo electrico enchufe", "¿No sabes cuánto gasta de verdad tu aparato? Un medidor de consumo de enchufe (unos 10-15 €) te dice los vatios y los kWh reales.")}
"""
    pagina("/calculadora-consumo-electrico/", f"Calculadora de consumo eléctrico: cuánto cuesta cada aparato | {NOMBRE}",
           "Calcula gratis lo que cuesta un electrodoméstico por hora, día, mes y año con el precio de la luz de hoy o el de tu tarifa.", cuerpo)


def generar_calefaccion(precio_ref: float, f_hoy: str):
    fijo = TARIFA_FIJA * IMP
    faq = [
        ("¿Qué calefacción eléctrica gasta menos?", "La bomba de calor (aire acondicionado en modo calor), porque produce 3-4 kWh de calor por cada kWh de luz. Todos los radiadores, calefactores y emisores de resistencia producen 1 kWh de calor por cada kWh: cuestan lo mismo por grado de calor."),
        ("¿Los radiadores de bajo consumo gastan menos?", "No producen más calor por euro. Lo que ahorran es gracias al termostato y la programación, que evitan que estén encendidos más tiempo del necesario. Un radiador de aceite con termostato y un emisor térmico con termostato gastan prácticamente lo mismo para calentar la misma habitación."),
        ("¿Qué es lo más barato para no pasar frío?", "Calentar a la persona en lugar de toda la casa: una manta eléctrica de 100 W cuesta céntimos por noche. Para calentar la vivienda, una bomba de calor."),
    ]
    cuerpo = f"""
<section class="hero"><h1>¿Qué calefacción eléctrica gasta menos?</h1>
<p class="lead">Compara cuánto te costaría calentar tu habitación con un radiador, un calefactor, un emisor térmico, una bomba de calor o una manta eléctrica, con el precio de la luz de hoy.</p></section>
<form class="calc-cal" onsubmit="return false">
<div class="campos">
<label>Metros cuadrados<input name="m2" type="number" min="4" value="15"></label>
<label>Aislamiento<select name="ais"><option value="60">Bueno (casa nueva)</option><option value="90" selected>Normal</option><option value="120">Malo (casa antigua)</option></select></label>
<label>Horas al día<input name="horas" type="number" min="0" step="0.5" value="5"></label>
<label>Precio €/kWh<input name="precio" type="number" min="0" step="0.001" value="{precio_ref:.4f}"></label>
</div>
<div class="preset"><button type="button" data-precio="{precio_ref:.3f}">PVPC hoy</button><button type="button" data-precio="{fijo:.3f}">Tarifa fija típica</button></div>
<div class="comparativa"></div>
</form>
<p class="nota">Estimación: la necesidad de calor se calcula como metros cuadrados × vatios por m² según el aislamiento, y se supone que, una vez caliente la habitación, el aparato funciona de media el 60 % del tiempo. La bomba de calor se calcula con un rendimiento (COP) de 3. La manta eléctrica no calienta la habitación, solo a la persona.</p>
<h2>La verdad sobre los radiadores «de bajo consumo»</h2>
<p>Un radiador de aceite, un calefactor, un emisor térmico y una estufa halógena tienen algo en común: son <strong>resistencias eléctricas</strong>. Todas convierten 1 kWh de electricidad en 1 kWh de calor, ni más ni menos. Por eso, para calentar la misma habitación a la misma temperatura, <strong>gastan lo mismo</strong>.</p>
<p>Las diferencias reales están en otra parte:</p>
<ul>
<li><strong>Termostato y programación:</strong> evitan que el aparato esté encendido cuando no hace falta. Aquí está el ahorro de verdad.</li>
<li><strong>Velocidad:</strong> el calefactor calienta en minutos (bueno para un rato); el radiador de aceite tarda pero conserva el calor.</li>
<li><strong>Bomba de calor:</strong> es la única que «multiplica» la energía: saca calor del aire exterior y da 3-4 kWh de calor por cada kWh de luz. Por eso cuesta un tercio.</li>
</ul>
{caja_amazon("aire acondicionado portatil bomba de calor", "Si no puedes instalar un split, existen aires acondicionados portátiles con bomba de calor. Rinden menos que un split, pero más que una resistencia.")}
{faq_html(faq)}
<h2>Coste de cada aparato</h2>
<div class="rejilla">{''.join(f'<a class="ap" href="{url("/cuanto-consume/" + a["slug"] + "/")}"><span>{a["nombre"][0].upper() + a["nombre"][1:]}</span><strong>{eur(coste_unidad(a, precio_ref)[0], 3)}</strong><small>por hora</small></a>' for a in APARATOS if a["cat"] == "Calefacción")}</div>
"""
    pagina("/que-calefaccion-gasta-menos/", f"¿Qué calefacción eléctrica gasta menos? Comparador con el precio de hoy | {NOMBRE}",
           "Compara lo que cuesta calentar tu casa con radiador de aceite, calefactor, emisor térmico, bomba de calor o manta eléctrica con el precio de la luz de hoy.",
           cuerpo, faq_ld(faq))


def generar_legal():
    cuerpo = f"""<h1>Aviso legal y privacidad</h1>
<h2>Qué es esta web</h2>
<p>{NOMBRE} es una web informativa y gratuita que muestra el precio de la luz de la tarifa regulada (PVPC) y estima lo que cuesta usar cada aparato. Los cálculos son orientativos: el consumo real depende de cada aparato, de cómo se use y de tu tarifa. No sustituyen a tu factura ni a la información de tu comercializadora.</p>
<h2>Fuente de los datos</h2>
<p>Los precios proceden de la API pública de Red Eléctrica (REE), indicador «PVPC 2.0TD», y se actualizan automáticamente cada día. Los precios con impuestos se calculan añadiendo el impuesto especial sobre la electricidad (5,11 %) y el IVA (21 %).</p>
<h2>Enlaces de afiliado</h2>
<p>En calidad de Afiliado de Amazon, obtenemos ingresos por las compras adscritas que cumplen los requisitos aplicables. Algunos enlaces llevan a Amazon.es: si compras a través de ellos, Amazon nos paga una pequeña comisión sin que tú pagues más. Esto ayuda a mantener la web gratuita.</p>
<h2>Privacidad y cookies</h2>
<p>Esta web no usa cookies propias, no tiene formularios de registro y no recoge datos personales. Los cálculos se hacen en tu navegador. Si sigues un enlace a Amazon, Amazon puede usar sus propias cookies según su política de privacidad.</p>
"""
    pagina("/aviso-legal/", f"Aviso legal y privacidad | {NOMBRE}", f"Aviso legal, fuente de los datos y política de privacidad de {NOMBRE}.", cuerpo)


if __name__ == "__main__":
    if "--sin-red" not in sys.argv:
        actualizar_datos()
    generar_paginas(cargar_datos())
