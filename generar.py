"""Genera la web estática de CuántoGasta.

1. Descarga de Red Eléctrica (REE) los precios PVPC hora a hora que falten y los guarda en data/historico.
2. Genera todas las páginas en dist/ (precio de hoy, mañana, histórico, calculadoras y una página por aparato).

Uso:  python generar.py            (descarga + genera)
      python generar.py --sin-red  (solo genera con los datos ya guardados)
"""
import datetime as dt
import functools
import html
import json
import math
import os
import shutil
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from aparatos import APARATOS, CATEGORIAS, ECO, GADGETS, ICONOS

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
SITEMAP: list = []


def cap(s: str) -> str:
    return s[0].upper() + s[1:]


def ico(slug: str) -> str:
    return ICONOS.get(slug, "🔌")


def btn_amazon(q: str, texto: str = "Ver en Amazon", clase: str = "amz-btn") -> str:
    return f'<a class="{clase}" href="{amazon(q)}" rel="sponsored nofollow noopener" target="_blank">{texto}</a>'


def pagina(ruta: str, titulo: str, desc: str, cuerpo: str, jsonld=None) -> None:
    canon = f"{SITE_URL}{ruta}"
    ld = ""
    for j in (jsonld if isinstance(jsonld, list) else [jsonld] if jsonld else []):
        ld += f'<script type="application/ld+json">{json.dumps(j, ensure_ascii=False)}</script>\n'
    nav = [("/", "⚡", "Hoy"), ("/placas-solares/", "☀️", "Placas solares"), ("/aerotermia/", "❄️", "Aerotermia"), ("/bateria-sin-placas/", "🔋", "Baterías"), ("/pvpc-o-tarifa-fija/", "⚖️", "¿PVPC o fija?"), ("/cuanto-consume/", "🔌", "Aparatos"),
           ("/comparar/", "🆚", "Comparar"), ("/electrodomesticos-que-menos-gastan/", "🏆", "Los que menos gastan")]
    nav_html = "".join(f'<a href="{url(r)}"{" aria-current=page" if r == ruta else ""}><span>{i}</span>{t}</a>' for r, i, t in nav)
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
<meta name="theme-color" content="#0b1f1c">
<link rel="icon" href="{url('/static/icono.svg')}" type="image/svg+xml">
<link rel="stylesheet" href="{url('/static/estilo.css')}?v=22">
{ld}</head>
<body>
<header class="top"><div class="wrap top-in">
<a class="logo" href="{url('/')}"><img src="{url('/static/icono.svg')}" alt="" width="28" height="28">{NOMBRE}</a>
<nav>{nav_html}</nav>
</div></header>
<main class="wrap">
{cuerpo}
</main>
<footer><div class="wrap">
<p>⚡ <strong>{NOMBRE}</strong> · Precios oficiales de <a href="https://www.ree.es/es/apidatos" rel="noopener">Red Eléctrica</a>, actualizados solos cada día. Costes orientativos.</p>
<p class="afil">En calidad de Afiliado de Amazon, obtenemos ingresos por las compras adscritas que cumplen los requisitos aplicables.</p>
<p><a href="{url('/precio-luz-manana/')}">Precio de mañana</a> · <a href="{url('/calculadora-consumo-electrico/')}">Calculadora</a> · <a href="{url('/precio-luz/')}">Histórico</a> · <a href="{url('/aviso-legal/')}">Aviso legal y privacidad</a></p>
</div></footer>
<script src="{url('/static/app.js')}?v=22" defer></script>
</body>
</html>
"""
    destino = DIST / ruta.lstrip("/") / "index.html" if ruta.endswith("/") else DIST / ruta.lstrip("/")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(doc, encoding="utf-8")
    SITEMAP.append(canon)


# --------------------------------------------------------------------------- bloques
NIVEL_TXT = {"bajo": "🟢 Barata", "medio": "🟠 Normal", "alto": "🔴 Cara"}


def grafico(precios: list, fecha: str) -> str:
    """Gráfico de barras: al tocar o pasar por una barra, el detalle de esa hora aparece arriba."""
    alto, ancho_barra, hueco = 150, 26, 6
    pmax = max(precios) * 1.05
    barras = []
    for h, p in enumerate(precios):
        x = h * (ancho_barra + hueco)
        alt = p / pmax * alto
        nv = nivel(p, precios)
        barras.append(
            f'<g class="b {nv}" data-hora="{h}" data-sin="{dec(kwh(p), 4)}" data-con="{dec(kwh(p) * IMP, 3)}" data-nivel="{nv}" tabindex="0" role="button" '
            f'aria-label="{franja(h)}: {dec(kwh(p), 4)} €/kWh">'
            f'<rect class="zona" x="{x - hueco / 2}" y="0" width="{ancho_barra + hueco}" height="{alto}"/>'
            f'<rect class="barra-h" x="{x}" y="{alto - alt:.1f}" width="{ancho_barra}" height="{alt:.1f}" rx="6"/>'
            + '</g>')
    ancho = len(precios) * (ancho_barra + hueco) - hueco
    fi, _ = mejor_ventana(precios, FRANJA)
    banda = (f'<rect class="franja" x="{fi * (ancho_barra + hueco) - hueco / 2}" y="0" '
             f'width="{FRANJA * (ancho_barra + hueco)}" height="{alto}" rx="8"/>')
    hm = min(range(len(precios)), key=precios.__getitem__)
    pm = precios[hm]
    return (f'<div class="card grafico" data-fecha="{fecha}">'
            f'<div class="det"><div><span class="det-h">{hm:02d}:00 – {(hm + 1) % 24:02d}:00</span>'
            f'<strong class="det-p">{dec(kwh(pm), 4)}</strong><small>€/kWh · <b class="det-c">{dec(kwh(pm) * IMP, 3)}</b> € con impuestos</small></div>'
            f'<span class="det-n {nivel(pm, precios)}">{NIVEL_TXT[nivel(pm, precios)]}</span></div>'
            f'<div class="ejes franja-fila"><span class="franja-lab" style="grid-column:{fi + 1}/span {FRANJA}">🟢 Mejor franja {fi}–{fi + FRANJA} h</span></div>'
            f'<svg viewBox="0 0 {ancho} {alto}" preserveAspectRatio="none" role="group" aria-label="Precio de la luz por horas el {fecha_larga(fecha)}">{banda}{"".join(barras)}</svg>'
            f'<div class="ejes">{"".join(f'<span style="grid-column:{h + 1}">{h}h</span>' for h in range(0, len(precios), 3))}</div>'
            + '<p class="pista-txt">👆 Toca una barra para ver el precio de esa hora</p>'
            + compensa_esperar(precios) + '</div>')


DURACION = {"lavadora": 2, "lavavajillas": 3, "secadora": 2, "termo-electrico": 3, "coche-electrico": 5}


FRANJA = 3  # horas de la "mejor franja" que se marca en el gráfico


def energia(a: dict) -> float:
    """kWh de un uso típico (un lavado, 100 km, el termo de un día...)."""
    if a["modo"] == "uso":
        return a["kwh_uso"]
    return a["w"] / 1000 * a["factor"] * a.get("horas", 1)


def compensa_esperar(precios: list) -> str:
    """Cuánto se ahorra cada aparato programable si espera a su franja barata.
    El servidor compara con la media del día; en la página de hoy, el navegador compara con la hora actual."""
    media = sum(precios) / len(precios)
    filas = []
    for a in APARATOS:
        if not a.get("desplazable"):
            continue
        n = DURACION.get(a["slug"], 2)
        h, m = mejor_ventana(precios, n)
        e = energia(a)
        ahorro = e * kwh(media - m) * IMP
        uso = a["uso"] if a["modo"] == "uso" else "día"
        filas.append(
            f'<a class="esp" href="{url("/cuanto-consume/" + a["slug"] + "/")}" data-kwh="{e:.3f}" data-n="{n}" data-ini="{h}" data-mejor="{kwh(m):.5f}">'
            f'<span class="i">{ico(a["slug"])}</span><span class="esp-n"><b>{cap(a["nombre"])}</b><small>por {uso} · mejor de {h} a {h + n} h</small></span>'
            f'<span class="esp-a"><strong>{eur(ahorro)}</strong><small>de ahorro</small></span></a>')
    return (f'<div class="esperar"><p class="plan-tit">⏳ ¿Compensa esperar? <small class="esp-ref">frente a ponerlo a cualquier hora</small></p>'
            f'{"".join(filas)}</div>')


def tile_aparato(a: dict, precio_kwh: float, con_precio: bool = True) -> str:
    c, lab = coste_unidad(a, precio_kwh)
    precio = f'<strong>{eur(c, 2 if c >= 0.1 else 3)}</strong><small>/{lab.replace("hora de uso", "hora")}</small>' if con_precio else ""
    return (f'<a class="tile" href="{url("/cuanto-consume/" + a["slug"] + "/")}"><span class="i">{ico(a["slug"])}</span>'
            f'<span class="n">{cap(a["nombre"])}</span>{precio}</a>')


MESES_USO = {"Calefacción": 5, "Climatización": 3}  # meses al año que se usa de verdad


def ahorro_anual(a: dict, precio_kwh: float) -> float:
    return coste_mes(a, precio_kwh) * MESES_USO.get(a["cat"], 12) * ECO[a["slug"]]["ahorro"]


def tarjeta_eco(a: dict, precio_kwh: float, grande: bool = False) -> str:
    e = ECO[a["slug"]]
    ah = ahorro_anual(a, precio_kwh)
    ahorro_txt = f'Ahorras ~{eur(ah, 0)}/año' if ah >= 1 else f'Ahorra {e["ahorro"] * 100:.0f} %'
    if grande:
        titulo = "🏆 Alternativa que gasta menos" if e.get("alt") else "🏆 La opción que menos gasta"
    else:
        titulo = ("En vez de " if e.get("alt") else "") + cap(a["nombre"])
    return (f'<div class="eco{" eco-grande" if grande else ""}"><span class="i">{ico(a["slug"])}</span>'
            f'<div class="eco-txt"><small>{titulo}</small>'
            f'<strong>{e["que"]}</strong><span class="ahorro">💚 {ahorro_txt}</span></div>'
            f'{btn_amazon(e["q"])}</div>')


def bloque_gadgets(n: int = 8) -> str:
    items = "".join(f'<a class="gadget" href="{amazon(q)}" rel="sponsored nofollow noopener" target="_blank"><span class="i">{i}</span>'
                    f'<strong>{t}</strong><small>{d}</small><em>Ver en Amazon →</em></a>' for i, t, d, q in GADGETS[:n])
    return f'<h2>🛒 Pequeñas compras que ahorran</h2><div class="rejilla gadgets">{items}</div>'


def faq_html(faq: list) -> str:
    return ('<details class="card plegable"><summary>❓ Preguntas frecuentes</summary>'
            + "".join(f"<h3>{esc(q)}</h3><p>{esc(r)}</p>" for q, r in faq) + "</details>")


def faq_ld(faq: list) -> dict:
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": r}} for q, r in faq]}


def top_eco(precio_kwh: float, n: int) -> list:
    return sorted(APARATOS, key=lambda a: -ahorro_anual(a, precio_kwh))[:n]


# --------------------------------------------------------------------------- páginas
def pagina_dia(ruta: str, fecha: str, precios: list, titulo: str, h1: str, extra: str = "", jsonld=None):
    r = resumen(precios)
    pm = kwh(r["media"]) * IMP
    destacados = ["calefactor", "radiador-de-aceite", "bomba-de-calor", "manta-electrica", "lavadora", "secadora", "horno", "termo-electrico"]
    cuerpo = f"""
<section class="hero" data-fecha="{fecha}">
<p class="fecha">{cap(fecha_larga(fecha))}</p>
<h1>{h1}</h1>
<p class="ahora-lab">📊 Media del día</p>
<div class="hero-precio"><strong class="ahora-precio">{dec(kwh(r['media']), 4)}</strong><span>€/kWh<em class="ahora-imp">{dec(pm, 3)} € con impuestos</em></span></div>
<div class="chips">
<span class="chip chip-media" hidden>📊 Media del día <b>{dec(kwh(r['media']), 4)}</b></span>
<span class="chip bajo">🟢 Más barata <b>{r['hmin']}–{(r['hmin'] + 1) % 24} h</b></span>
<span class="chip alto">🔴 Más cara <b>{r['hmax']}–{(r['hmax'] + 1) % 24} h</b></span>
</div>
</section>
{grafico(precios, fecha)}
{TEASER_SOL}
<h2>🎯 Decide y ahorra</h2>
<div class="decide">
<a class="card dec" href="{url('/pvpc-o-tarifa-fija/')}"><span class="i">⚖️</span><b>¿PVPC o tarifa fija?</b><small>Con precios reales del último mes</small></a>
<a class="card dec" href="{url('/que-calefaccion-gasta-menos/')}"><span class="i">🔥</span><b>¿Qué calefacción gasta menos?</b><small>Pon tus metros y compara</small></a>
<a class="card dec" href="{url('/comparar/')}"><span class="i">🆚</span><b>¿Radiador o calefactor?</b><small>Comparativas cara a cara</small></a>
<a class="card dec" href="{url('/electrodomesticos-que-menos-gastan/')}"><span class="i">🏆</span><b>Los que menos gastan</b><small>Qué comprar para ahorrar</small></a>
</div>
<h2>💶 Lo que cuesta encender…</h2>
<div class="rejilla">{''.join(tile_aparato(next(a for a in APARATOS if a['slug'] == s), pm) for s in destacados)}</div>
<p class="mas"><a href="{url('/cuanto-consume/')}">Ver los {len(APARATOS)} aparatos →</a></p>
<h2>🏆 Cambia y ahorra</h2>
<div class="lista-eco">{''.join(tarjeta_eco(a, pm) for a in top_eco(pm, 4))}</div>
<p class="mas"><a href="{url('/electrodomesticos-que-menos-gastan/')}">Ver todos los que menos gastan →</a></p>
{bloque_gadgets(4)}
{extra}
"""
    pagina(ruta, titulo, f"Precio de la luz el {fecha_larga(fecha)}: media {dec(pm, 3)} €/kWh con impuestos. Hora más barata {franja(r['hmin'])}, más cara {franja(r['hmax'])}. Cuánto cuesta cada aparato.",
           cuerpo, jsonld)


TEASER_SOL = ""


def teaser_solar() -> str:
    filas = datos_solares()
    m = filas[0]
    return (f'<a class="card teaser-sol" href="{url("/placas-solares/")}">'
            f'<div class="t-txt"><span class="nuevo">☀️ NUEVO</span><h2>Mapa Solar de España</h2>'
            f'<p>El sol de los 8.000 pueblos y ciudades de España. Busca el tuyo y mira en cuántos años se pagan las placas.</p>'
            f'<p class="t-dato">🥇 {m["nombre"]}: <b>{dec(m["r"]["anos"], 1)} años</b></p><span class="btn-sol">Buscar mi pueblo →</span></div>'
            f'{mapa_vivo(mini=True) if F_MUNI.exists() else mapa_svg(filas, "mapa teaser", enlaces=False)}</a>')


def generar_paginas(datos: dict):
    global TEASER_SOL
    TEASER_SOL = teaser_solar()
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
    pasadas = [f for f in fechas if f <= hoy]
    f_hoy = hoy if hoy in datos else (pasadas[-1] if pasadas else fechas[-1])
    p_hoy = datos[f_hoy]
    precio_ref = kwh(resumen(p_hoy)["media"]) * IMP

    rh = resumen(p_hoy)
    faq_home = [
        ("¿A qué hora es más barata la luz hoy?", f"Hoy, {fecha_larga(f_hoy)}, la hora más barata es de {franja(rh['hmin'])}, a {dec(kwh(rh['pmin']) * IMP, 3)} €/kWh con impuestos."),
        ("¿Estos precios valen para mi tarifa?", "Son los precios de la tarifa regulada PVPC (2.0TD), que cambia cada hora. Con una tarifa fija de mercado libre pagas siempre lo mismo, salvo que tenga discriminación horaria."),
        ("¿Cuándo se publica el precio de mañana?", "Red Eléctrica lo publica hacia las 20:30. Esta web se actualiza sola poco después."),
    ]
    pagina_dia("/", f_hoy, p_hoy, f"Precio de la luz hoy {fecha_corta(f_hoy)} por horas y cuánto gasta cada aparato | {NOMBRE}",
               "Precio de la luz hoy", faq_html(faq_home),
               jsonld=[{"@context": "https://schema.org", "@type": "WebSite", "name": NOMBRE, "url": SITE_URL + "/", "inLanguage": "es-ES"}, faq_ld(faq_home)])

    if manana in datos:
        pagina_dia("/precio-luz-manana/", manana, datos[manana], f"Precio de la luz mañana {fecha_corta(manana)} por horas | {NOMBRE}",
                   "Precio de la luz mañana")
    else:
        pagina("/precio-luz-manana/", f"Precio de la luz mañana por horas | {NOMBRE}",
               "Precio de la luz PVPC de mañana hora a hora. Se publica cada día hacia las 20:30.",
               f"""<section class="hero"><h1>Precio de la luz mañana</h1>
<p class="sub">⏰ Sale cada día hacia las <b>20:30</b>. Esta página se actualiza sola.</p>
<p><a class="btn" href="{url('/')}">Ver el precio de hoy →</a></p></section>""")

    filas = []
    for f in sorted(fechas, reverse=True):
        r = resumen(datos[f])
        ruta = f"/precio-luz/{f}/"
        pagina_dia(ruta, f, datos[f], f"Precio de la luz el {fecha_larga(f)} por horas | {NOMBRE}",
                   f"Precio de la luz el {fecha_corta(f)} de {f[:4]}")
        filas.append(f'<tr><td><a href="{url(ruta)}">{cap(fecha_larga(f))}</a></td><td>{dec(kwh(r["media"]) * IMP, 3)}</td>'
                     f'<td>{r["hmin"]}–{(r["hmin"] + 1) % 24} h</td><td>{r["hmax"]}–{(r["hmax"] + 1) % 24} h</td></tr>')
    pagina("/precio-luz/", f"Histórico del precio de la luz por días | {NOMBRE}",
           "Precio medio de la luz PVPC de cada día, con la hora más barata y la más cara.",
           f"""<section class="hero"><h1>📈 Histórico</h1><p class="sub">Precio medio de cada día, con impuestos.</p></section>
<div class="card"><table class="horas"><thead><tr><th>Día</th><th>€/kWh</th><th>🟢 Barata</th><th>🔴 Cara</th></tr></thead><tbody>{''.join(filas)}</tbody></table></div>""")

    generar_aparatos(p_hoy, f_hoy, precio_ref)
    generar_ranking(precio_ref)
    generar_pvpc_fija(datos, precio_ref)
    generar_bateria(datos)
    generar_comparativas(precio_ref)
    filas_sol = generar_solar()
    generar_calculadora(precio_ref)
    generar_calefaccion(precio_ref)
    generar_legal()

    pagina("/404.html", f"Página no encontrada | {NOMBRE}", "Página no encontrada",
           f'<section class="hero"><h1>🤷 No encontramos esa página</h1><p><a class="btn" href="{url("/")}">Ir al precio de hoy</a></p></section>')
    SITEMAP.remove(f"{SITE_URL}/404.html")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    hoy_iso = dt.date.today().isoformat()
    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{u}</loc><lastmod>{hoy_iso}</lastmod></url>\n" for u in SITEMAP) + "</urlset>\n", encoding="utf-8")
    (DIST / ".nojekyll").write_text("")
    print(f"Generadas {len(SITEMAP)} paginas en {DIST}")


def form_calc(a: dict, precio_ref: float, fijo: float, barato: float) -> str:
    if a["modo"] == "hora":
        campos = (f'<label>⚡ Vatios<input name="w" type="number" min="1" value="{a["w"]}"></label>'
                  f'<label>⏱️ Horas/día<input name="horas" type="number" min="0" step="0.25" value="{a["horas"]}"></label>'
                  f'<input name="factor" type="hidden" value="{a["factor"] * 100:.0f}">')
    elif a["modo"] == "uso":
        campos = (f'<label>⚡ kWh/{a["uso"]}<input name="kwh" type="number" min="0" step="0.01" value="{a["kwh_uso"]}"></label>'
                  f'<label>🔁 Veces/semana<input name="usos" type="number" min="0" value="{a["usos_semana"]}"></label>')
    else:
        campos = f'<label>⚡ kWh/día<input name="kwh" type="number" min="0" step="0.05" value="{a["kwh_dia"]}"></label>'
    return (f'<form class="card calc" data-modo="{a["modo"]}" onsubmit="return false"><div class="campos">{campos}'
            f'<label>💶 €/kWh<input name="precio" type="number" min="0" step="0.001" value="{precio_ref:.4f}"></label></div>'
            f'<div class="preset"><button type="button" data-precio="{precio_ref:.4f}">PVPC hoy</button><button type="button" data-precio="{fijo:.4f}">Tarifa fija</button><button type="button" data-precio="{barato:.4f}">Hora barata</button></div>'
            '<output class="res"></output></form>')


def generar_aparatos(p_hoy: list, f_hoy: str, precio_ref: float):
    fijo = TARIFA_FIJA * IMP
    r = resumen(p_hoy)
    barato = kwh(r["pmin"]) * IMP
    for a in APARATOS:
        nombre, art = a["nombre"], a["art"]
        c_ref, lab = coste_unidad(a, precio_ref)
        c_fijo, _ = coste_unidad(a, fijo)
        mes_ref, mes_fijo = coste_mes(a, precio_ref), coste_mes(a, fijo)
        ruta = f"/cuanto-consume/{a['slug']}/"
        lab_c = lab.replace("hora de uso", "hora")
        if a["modo"] == "hora":
            kwh_txt, kwh_lab = dec(a["w"] * a["factor"] / 1000, 2), "kWh/hora"
            filas = [(f"{h} h/día", a["w"] / 1000 * a["factor"] * h * 30) for h in ([0.25, 0.5, 1, 2] if a["horas"] < 1 else [1, 2, 4, 6, 8])]
        elif a["modo"] == "uso":
            kwh_txt, kwh_lab = dec(a["kwh_uso"], 2), f"kWh/{a['uso']}"
            filas = [(f"{n}/semana", a["kwh_uso"] * n * 30 / 7) for n in [1, 3, 5, 7, 14]]
        else:
            kwh_txt, kwh_lab = dec(a["kwh_dia"], 2), "kWh/día"
            filas = [(f"{k} kWh/día", k * 30) for k in [0.3, 0.5, 0.8, 1.2, 2]]
        tabla = "".join(f"<tr><td>{t}</td><td>{eur(k * precio_ref)}</td><td>{eur(k * fijo)}</td></tr>" for t, k in filas)

        hora_chip = ""
        if a.get("desplazable"):
            n = DURACION.get(a["slug"], 2)
            h, m = mejor_ventana(p_hoy, n)
            hora_chip = f'<a class="chip bajo grande" href="{url("/")}">🕑 Hoy, mejor de <b>{h} a {(h + n) % 24} h</b> · {eur(coste_unidad(a, kwh(m) * IMP)[0], 3)}/{lab_c}</a>'

        faq = [
            (f"¿Cuánto cuesta {'una hora de ' + nombre if a['modo'] == 'hora' else 'cada ' + lab + ' de ' + nombre if a['modo'] == 'uso' else 'al día ' + art + ' ' + nombre}?",
             f"Con el precio medio PVPC de hoy ({dec(precio_ref, 3)} €/kWh con impuestos) unos {eur(c_ref, 3)}; con una tarifa fija típica ({dec(fijo, 3)} €/kWh), unos {eur(c_fijo, 3)}."),
            (f"¿Cuánto gasta al mes {art} {nombre}?",
             f"Con un uso típico de {uso_tipico(a)}, unos {eur(mes_ref)} al mes con el PVPC de hoy o {eur(mes_fijo)} con una tarifa fija típica."),
            (f"¿Qué {nombre} gasta menos?", f"{ECO[a['slug']]['que']}. Puede ahorrar alrededor de un {ECO[a['slug']]['ahorro'] * 100:.0f} % frente a un modelo corriente o antiguo."),
        ]
        mismos = [x for x in APARATOS if x["cat"] == a["cat"] and x is not a]
        otros = (mismos + [x for x in APARATOS if x["cat"] != a["cat"]])[:6]
        cuerpo = f"""
<p class="miga"><a href="{url('/cuanto-consume/')}">Aparatos</a> › {a['cat']}</p>
<section class="hero hero-ap">
<span class="i-grande">{ico(a['slug'])}</span>
<div><h1>¿Cuánto gasta {art} {nombre}?</h1><p class="sub">{a['intro']}</p></div>
</section>
<div class="stats">
<div class="stat"><span>💶 Por {lab_c} hoy</span><strong>{eur(c_ref, 3)}</strong></div>
<div class="stat"><span>📆 Al mes</span><strong>{eur(mes_ref)}</strong><small>{uso_tipico(a)}</small></div>
<div class="stat"><span>⚡ Consumo</span><strong>{kwh_txt}</strong><small>{kwh_lab}</small></div>
</div>
{hora_chip}
{tarjeta_eco(a, precio_ref, grande=True)}
<h2>🧮 Calcula el tuyo</h2>
{form_calc(a, precio_ref, fijo, barato)}
<h2>💡 Trucos para gastar menos</h2>
<ul class="trucos">{''.join(f'<li>{c}</li>' for c in a['consejos'])}</ul>
{bloque_gadgets(4)}
<details class="card plegable"><summary>📊 Gasto al mes según el uso</summary>
<table class="horas"><thead><tr><th>Uso</th><th>PVPC hoy</th><th>Tarifa fija</th></tr></thead><tbody>{tabla}</tbody></table></details>
{faq_html(faq)}
<h2>Otros aparatos</h2>
<div class="rejilla">{''.join(tile_aparato(x, precio_ref) for x in otros)}</div>
"""
        pagina(ruta, f"¿Cuánto gasta {art} {nombre}? Coste por {lab} hoy y cuál gasta menos | {NOMBRE}",
               f"{cap(art)} {nombre} cuesta {eur(c_ref, 3)} por {lab} con la luz de hoy (~{eur(mes_ref)}/mes). Calculadora y modelos que gastan menos.",
               cuerpo, faq_ld(faq))

    secciones = "".join(
        f"<h2>{c}</h2><div class='rejilla'>{''.join(tile_aparato(a, precio_ref) for a in APARATOS if a['cat'] == c)}</div>"
        for c in CATEGORIAS if any(a["cat"] == c for a in APARATOS))
    pagina("/cuanto-consume/", f"Cuánto gasta cada electrodoméstico (precio de hoy) | {NOMBRE}",
           "Lo que cuesta usar la calefacción, la lavadora, la secadora, el horno o la nevera con el precio de la luz de hoy.",
           f"<section class='hero'><h1>🔌 ¿Cuánto gasta cada aparato?</h1><p class='sub'>Con el precio de hoy: {dec(precio_ref, 3)} €/kWh</p></section>{secciones}")


def generar_ranking(precio_ref: float):
    orden = sorted(APARATOS, key=lambda a: -ahorro_anual(a, precio_ref))
    total = sum(ahorro_anual(a, precio_ref) for a in orden[:8])
    faq = [("¿Qué electrodomésticos gastan más luz?", "La calefacción eléctrica, el termo, la secadora, el horno y la nevera (por estar siempre encendida)."),
           ("¿Qué electrodoméstico conviene cambiar primero?", f"El que más ahorro da al año: con los precios de hoy, {orden[0]['nombre']} ({ECO[orden[0]['slug']]['que'].lower()}).")]
    cuerpo = f"""
<section class="hero"><h1>🏆 Electrodomésticos que menos gastan</h1>
<p class="sub">Ordenados por lo que ahorras al año. Cambiando los 8 primeros: <b>~{eur(total, 0)}/año</b>.</p></section>
<div class="lista-eco">{''.join(tarjeta_eco(a, precio_ref) for a in orden)}</div>
<p class="nota">Ahorro estimado con un uso típico y el precio de la luz de hoy, frente a un modelo corriente o antiguo. Orientativo.</p>
{bloque_gadgets(8)}
{faq_html(faq)}
"""
    pagina("/electrodomesticos-que-menos-gastan/", f"Electrodomésticos que menos gastan: cuánto ahorras con cada uno | {NOMBRE}",
           "Los electrodomésticos que menos luz gastan y cuánto ahorras al año con cada uno, con el precio de la luz de hoy.",
           cuerpo, faq_ld(faq))


def generar_calculadora(precio_ref: float):
    fijo = TARIFA_FIJA * IMP
    opciones = "".join(f'<option value="{a["w"]}">{ico(a["slug"])} {a["nombre"]} ({a["w"]} W)</option>' for a in APARATOS if a["modo"] == "hora")
    cuerpo = f"""
<section class="hero"><h1>🧮 Calculadora de consumo</h1><p class="sub">Vatios × horas × precio. Así de fácil.</p></section>
<form class="card calc" data-modo="hora" onsubmit="return false">
<div class="campos">
<label>🔌 Aparato<select name="preset"><option value="">Elige uno…</option>{opciones}</select></label>
<label>⚡ Vatios<input name="w" type="number" min="1" value="1000"></label>
<label>⏱️ Horas/día<input name="horas" type="number" min="0" step="0.25" value="3"></label>
<label>💶 €/kWh<input name="precio" type="number" min="0" step="0.001" value="{precio_ref:.4f}"></label>
<input name="factor" type="hidden" value="100">
</div>
<div class="preset"><button type="button" data-precio="{precio_ref:.4f}">PVPC hoy</button><button type="button" data-precio="{fijo:.4f}">Tarifa fija</button></div>
<output class="res"></output>
</form>
<div class="card info"><span class="i">💡</span><p>Los vatios vienen en la etiqueta del aparato. Para saber el consumo <b>real</b>, usa un medidor de enchufe.</p>{btn_amazon("medidor consumo electrico enchufe")}</div>
{bloque_gadgets(8)}
"""
    pagina("/calculadora-consumo-electrico/", f"Calculadora de consumo eléctrico: cuánto cuesta cada aparato | {NOMBRE}",
           "Calcula gratis lo que cuesta un electrodoméstico por hora, día, mes y año con el precio de la luz de hoy o el de tu tarifa.", cuerpo)


SISTEMAS = [("❄️", "Bomba de calor", "termico/3", "aire acondicionado inverter bomba de calor"),
            ("🔥", "Radiador de aceite", "termico", "radiador de aceite termostato"),
            ("♨️", "Emisor térmico", "termico", "emisor termico programable"),
            ("🌬️", "Calefactor", "termico", "calefactor ceramico termostato"),
            ("🔆", "Estufa halógena", "directo", "estufa halogena"),
            ("🛌", "Manta eléctrica", "manta", "manta electrica")]


def generar_calefaccion(precio_ref: float):
    fijo = TARIFA_FIJA * IMP
    filas = "".join(f'<div class="fila-cal" data-tipo="{t}"><span class="i">{i}</span><span class="nom">{n}</span><div class="pista"><div class="barra"></div></div>'
                    f'<strong class="val">–</strong>{btn_amazon(q, "Amazon", "amz-mini")}</div>' for i, n, t, q in SISTEMAS)
    faq = [
        ("¿Qué calefacción eléctrica gasta menos?", "La bomba de calor: da 3-4 kWh de calor por cada kWh de luz. Radiadores, calefactores y emisores dan 1 kWh por kWh: gastan lo mismo por grado de calor."),
        ("¿Los radiadores de bajo consumo gastan menos?", "No producen más calor por euro. Ahorran por el termostato y la programación, que evitan tenerlos encendidos de más."),
        ("¿Qué es lo más barato para no pasar frío?", "Calentarte a ti y no a toda la casa: una manta eléctrica de 100 W cuesta céntimos por noche."),
    ]
    cuerpo = f"""
<section class="hero"><h1>🔥 ¿Qué calefacción gasta menos?</h1><p class="sub">Pon tus metros y compara al momento.</p></section>
<form class="card calc-cal" onsubmit="return false">
<div class="campos">
<label>📐 m²<input name="m2" type="number" min="4" value="15"></label>
<label>🏠 Aislamiento<select name="ais"><option value="60">Bueno</option><option value="90" selected>Normal</option><option value="120">Malo</option></select></label>
<label>⏱️ Horas/día<input name="horas" type="number" min="0" step="0.5" value="5"></label>
<label>💶 €/kWh<input name="precio" type="number" min="0" step="0.001" value="{precio_ref:.4f}"></label>
</div>
<div class="preset"><button type="button" data-precio="{precio_ref:.4f}">PVPC hoy</button><button type="button" data-precio="{fijo:.4f}">Tarifa fija</button></div>
<p class="cal-tit">Coste al mes</p>
<div class="comparativa">{filas}</div>
</form>
<h2>🧠 En 3 claves</h2>
<div class="rejilla claves">
<div class="card clave"><span class="i">⚖️</span><b>Todas las resistencias gastan igual</b><small>Radiador, calefactor o emisor: 1 kWh de luz = 1 kWh de calor.</small></div>
<div class="card clave"><span class="i">🌡️</span><b>El ahorro está en el termostato</b><small>Que se apague solo cuando llega a la temperatura.</small></div>
<div class="card clave"><span class="i">❄️</span><b>La bomba de calor cuesta un tercio</b><small>Saca calor del aire de fuera: 3 kWh de calor por cada kWh.</small></div>
</div>
<div class="lista-eco">{''.join(tarjeta_eco(a, precio_ref) for a in APARATOS if a['cat'] == 'Calefacción')}</div>
{bloque_gadgets(8)}
{faq_html(faq)}
"""
    pagina("/que-calefaccion-gasta-menos/", f"¿Qué calefacción eléctrica gasta menos? Comparador con el precio de hoy | {NOMBRE}",
           "Compara lo que cuesta calentar tu casa con radiador de aceite, calefactor, emisor térmico, bomba de calor o manta eléctrica con el precio de la luz de hoy.",
           cuerpo, faq_ld(faq))


def generar_legal():
    cuerpo = f"""<section class="hero"><h1>Aviso legal y privacidad</h1></section><div class="card texto">
<h2>Qué es esta web</h2>
<p>{NOMBRE} es una web informativa y gratuita que muestra el precio de la luz de la tarifa regulada (PVPC) y estima lo que cuesta usar cada aparato. Los cálculos son orientativos: el consumo real depende de cada aparato, de cómo se use y de tu tarifa.</p>
<h2>Fuente de los datos</h2>
<p>API pública de Red Eléctrica (REE), indicador «PVPC 2.0TD», actualizada automáticamente cada día. Los precios con impuestos añaden el impuesto especial sobre la electricidad (5,11 %) y el IVA (21 %).</p>
<h2>Enlaces de afiliado</h2>
<p>En calidad de Afiliado de Amazon, obtenemos ingresos por las compras adscritas que cumplen los requisitos aplicables. Si compras a través de nuestros enlaces, Amazon nos paga una pequeña comisión sin que tú pagues más.</p>
<h2>Privacidad y cookies</h2>
<p>Esta web no usa cookies propias ni recoge datos personales. Los cálculos se hacen en tu navegador. Amazon puede usar sus propias cookies si sigues un enlace.</p>
</div>"""
    pagina("/aviso-legal/", f"Aviso legal y privacidad | {NOMBRE}", f"Aviso legal, fuente de los datos y privacidad de {NOMBRE}.", cuerpo)


# --------------------------------------------------------------------------- ¿PVPC o tarifa fija?
# Reparto típico del consumo de un hogar a lo largo del día (se normaliza a 1).
PERFIL_BASE = [3.5, 3.0, 2.7, 2.6, 2.6, 2.7, 3.0, 3.8, 4.2, 4.2, 4.1, 4.1,
               4.2, 4.5, 4.5, 4.0, 3.8, 4.0, 4.6, 5.3, 5.8, 6.0, 5.5, 4.5]


def generar_pvpc_fija(datos: dict, precio_ref: float):
    dias = sorted(datos)[-31:]
    hoy = dt.datetime.now(TZ).date().isoformat()
    dias = [d for d in dias if d <= hoy][-30:]
    serie = []
    for d in dias:
        p = datos[d][:24] + [datos[d][-1]] * (24 - len(datos[d][:24]))  # días de cambio de hora
        serie.append([round(kwh(x), 5) for x in p])
    perfil = [x / sum(PERFIL_BASE) for x in PERFIL_BASE]
    media_pond = sum(sum(w * p for w, p in zip(perfil, dia)) for dia in serie) / len(serie)
    kwh_mes = 250
    c_pvpc, c_fija = kwh_mes * media_pond * IMP, kwh_mes * TARIFA_FIJA * IMP
    gana = "PVPC" if c_pvpc < c_fija else "tarifa fija"
    datos_js = json.dumps({"dias": dias, "precios": serie, "perfil": perfil, "imp": IMP}, separators=(",", ":"))
    faq = [
        ("¿Qué es mejor, PVPC o tarifa fija?", f"Depende del precio de tu tarifa fija y de a qué horas consumes. Con los precios reales de los últimos {len(serie)} días y un consumo típico de {kwh_mes} kWh al mes, el PVPC habría costado unos {eur(c_pvpc)} de energía y una tarifa fija de {dec(TARIFA_FIJA, 3)} €/kWh unos {eur(c_fija)}."),
        ("¿Qué incluye el cálculo?", "Solo el término de energía con impuesto eléctrico e IVA. El término de potencia y el alquiler del contador se pagan igual en las dos opciones, así que no cambian la comparación."),
        ("¿Dónde veo mi precio fijo?", "En tu factura, en el apartado «término de energía» o «precio del kWh». Si tiene varios periodos (punta, llano, valle), usa una media."),
        ("¿Puedo cambiarme al PVPC?", "Sí. El PVPC solo lo ofrecen las comercializadoras de referencia y es necesario para pedir el bono social. Para comparar todas las ofertas del mercado, el comparador oficial de la CNMC es gratuito."),
    ]
    cuerpo = f"""
<section class="hero"><h1>⚖️ ¿PVPC o tarifa fija?</h1>
<p class="sub">Calculado con los precios <b>reales</b> de cada hora de los últimos {len(serie)} días y tu forma de consumir.</p></section>
<form class="card calc-pf" onsubmit="return false">
<div class="campos">
<label>🔌 kWh al mes<input name="kwh" type="number" min="10" value="{kwh_mes}"></label>
<label>💶 Tu precio fijo €/kWh<input name="fijo" type="number" min="0" step="0.001" value="{TARIFA_FIJA:.3f}"></label>
<label>🏠 ¿Cuándo gastas más?<select name="perfil"><option value="normal">Como la mayoría</option><option value="tarde">Por la tarde-noche</option><option value="dia">De día (teletrabajo)</option><option value="noche">De madrugada (programo todo)</option></select></label>
<label>⏳ Lo que pasas a horas baratas<select name="mueve"><option value="0">Nada</option><option value="0.15">Un poco (15 %)</option><option value="0.3">Bastante (30 %)</option></select></label>
</div>
<p class="nota">El precio fijo sin impuestos viene en tu factura («término de energía»). Si no lo sabes, 0,14 € es lo típico hoy.</p>
<div class="veredicto"></div>
<div class="pf-graf"></div>
</form>
<script id="datos-pf" type="application/json">{datos_js}</script>
<h2>🧠 Lo que conviene saber</h2>
<div class="rejilla claves">
<div class="card clave"><span class="i">📉</span><b>El PVPC sube y baja</b><small>En invierno y en olas de frío suele ser más caro; en primavera, mucho más barato.</small></div>
<div class="card clave"><span class="i">🔒</span><b>La fija da tranquilidad</b><small>Pagas lo mismo a cualquier hora, pero suele llevar permanencia o revisiones de precio.</small></div>
<div class="card clave"><span class="i">⏰</span><b>Mover consumo ayuda</b><small>Con el PVPC, poner lavadora, termo o coche en horas baratas abarata todo el mes.</small></div>
</div>
<div class="card info"><span class="i">🏛️</span><p>¿Quieres comparar todas las ofertas del mercado? El comparador oficial de la CNMC es gratuito y neutral.</p><a class="amz-btn" href="https://comparador.cnmc.gob.es/" rel="noopener" target="_blank">Comparador CNMC</a></div>
<div class="card info"><span class="i">⏱️</span><p>Con el PVPC, un enchufe programable pone el termo o la lavadora en la hora barata sin que te acuerdes.</p>{btn_amazon("enchufe inteligente programable consumo")}</div>
{faq_html(faq)}
"""
    pagina("/pvpc-o-tarifa-fija/", f"¿PVPC o tarifa fija? Calcula cuál te sale más barato con precios reales | {NOMBRE}",
           f"Compara el PVPC con tu tarifa fija usando los precios reales de cada hora de los últimos {len(serie)} días. Este mes ganaría la {gana} con un consumo típico.",
           cuerpo, faq_ld(faq))


# --------------------------------------------------------------------------- comparativas
PARES = [
    ("radiador-de-aceite", "calefactor"), ("emisor-termico", "radiador-de-aceite"), ("bomba-de-calor", "radiador-de-aceite"),
    ("bomba-de-calor", "calefactor"), ("manta-electrica", "calefactor"), ("estufa-halogena", "radiador-de-aceite"),
    ("emisor-termico", "bomba-de-calor"), ("freidora-de-aire", "horno"), ("microondas", "horno"),
    ("aire-acondicionado", "ventilador"), ("ordenador", "pc-gaming"), ("deshumidificador", "calefactor"),
]

NOTAS_PAR = {
    ("radiador-de-aceite", "calefactor"): "Por cada kWh dan el mismo calor. El radiador gasta menos porque su termostato lo apaga a ratos y conserva el calor; el calefactor calienta más rápido.",
    ("emisor-termico", "radiador-de-aceite"): "Los dos son resistencias: misma energía, mismo calor. El emisor gana si lo programas bien; el radiador es más barato de comprar.",
    ("bomba-de-calor", "radiador-de-aceite"): "La bomba de calor da 3-4 kWh de calor por cada kWh de luz. Para calentar la misma habitación cuesta alrededor de un tercio.",
    ("bomba-de-calor", "calefactor"): "El calefactor da 1 kWh de calor por kWh; la bomba de calor, 3 o 4. Para horas largas, la bomba de calor gana con diferencia.",
    ("manta-electrica", "calefactor"): "La manta calienta a la persona, no la habitación: gasta 20 veces menos. Para el sofá o la cama es lo más barato.",
    ("estufa-halogena", "radiador-de-aceite"): "La halógena calienta a quien tiene delante y no tiene termostato. Para una habitación entera, el radiador sale más a cuenta.",
    ("emisor-termico", "bomba-de-calor"): "El emisor es fácil de instalar, pero la bomba de calor produce tres veces más calor por kWh.",
    ("freidora-de-aire", "horno"): "La freidora de aire calienta mucho menos espacio, así que para raciones pequeñas gasta bastante menos que el horno.",
    ("microondas", "horno"): "Para calentar o cocinar raciones pequeñas, el microondas gasta una fracción de lo que gasta el horno.",
    ("aire-acondicionado", "ventilador"): "El ventilador no enfría el aire, pero gasta unas 15-20 veces menos. Combinados (aire a 26 ºC + ventilador) se ahorra mucho.",
    ("ordenador", "pc-gaming"): "Un PC gaming jugando gasta 2-3 veces más que uno de oficina. En reposo la diferencia es mucho menor.",
    ("deshumidificador", "calefactor"): "Quitar humedad hace que la casa se sienta más cálida con menos grados, y el deshumidificador gasta mucho menos que un calefactor.",
}


def ap(slug: str) -> dict:
    return next(a for a in APARATOS if a["slug"] == slug)


def generar_comparativas(precio_ref: float):
    enlaces = []
    for sa, sb in PARES:
        a, b = ap(sa), ap(sb)
        ca, la = coste_unidad(a, precio_ref)
        cb, lb = coste_unidad(b, precio_ref)
        ma, mb = coste_mes(a, precio_ref), coste_mes(b, precio_ref)
        # Si se miden igual (por hora, por uso...), se compara con el mismo uso; si no, con el uso típico de cada uno
        if la == lb:
            ma, mb = ca * a.get("horas", 1) * 30, cb * a.get("horas", 1) * 30
        barato, caro = (a, b) if ma <= mb else (b, a)
        mbar, mcar = min(ma, mb), max(ma, mb)
        pct = (1 - mbar / mcar) * 100 if mcar else 0
        ruta = f"/comparar/{sa}-o-{sb}/"
        titulo_corto = f"¿{cap(a['nombre'])} o {b['nombre']}?"
        enlaces.append(f'<a class="tile comp" href="{url(ruta)}"><span class="i">{ico(sa)} <small>vs</small> {ico(sb)}</span>'
                       f'<span class="n">{titulo_corto}</span><small>Gana: {barato["nombre"]}</small></a>')

        uso_mismo = f"usando los dos {uso_tipico(a)}"

        def col(x, c, lab, m):
            gana = x is barato
            return (f'<div class="card lado{" gana" if gana else ""}">{"<span class=corona>🏆 Gasta menos</span>" if gana else ""}'
                    f'<span class="i-grande sm">{ico(x["slug"])}</span><h3>{cap(x["nombre"])}</h3>'
                    f'<div class="cifra"><small>Por {lab.replace("hora de uso", "hora")}</small><strong>{eur(c, 3)}</strong></div>'
                    f'<div class="cifra"><small>Al mes</small><strong>{eur(m)}</strong></div>'
                    f'<small class="uso">{uso_mismo if la == lb else uso_tipico(x)}</small>'
                    f'{btn_amazon(ECO[x["slug"]]["q"], "Ver modelos en Amazon")}</div>')
        faq = [(f"¿Qué gasta menos, {a['nombre']} o {b['nombre']}?",
                f"Con un uso típico y el precio de la luz de hoy, {barato['nombre']} gasta unos {eur(mbar)} al mes y {caro['nombre']} unos {eur(mcar)}: un {pct:.0f} % menos."),
               (f"¿Merece la pena cambiar de {caro['nombre']} a {barato['nombre']}?",
                f"Ahorrarías unos {eur(mcar - mbar)} al mes con el mismo uso. {NOTAS_PAR.get((sa, sb), '')}")]
        cuerpo = f"""
<p class="miga"><a href="{url('/comparar/')}">Comparativas</a></p>
<section class="hero"><h1>{titulo_corto} ¿Cuál gasta menos?</h1>
<p class="sub">Con el precio de la luz de hoy ({dec(precio_ref, 3)} €/kWh con impuestos).</p></section>
<div class="versus">{col(a, ca, la, ma)}<span class="vs">VS</span>{col(b, cb, lb, mb)}</div>
<div class="card veredicto-fijo"><span class="i">💡</span><div><b>{cap(barato['nombre'])} gasta un {pct:.0f} % menos</b> (~{eur(mcar - mbar)} al mes).<br><small>{NOTAS_PAR.get((sa, sb), '')}</small></div></div>
{tarjeta_eco(barato, precio_ref, grande=True)}
{bloque_gadgets(4)}
{faq_html(faq)}
<h2>Más comparativas</h2>
<div class="rejilla">{''.join(f'<a class="tile" href="{url(f"/comparar/{x}-o-{y}/")}"><span class="i">{ico(x)}{ico(y)}</span><span class="n">¿{cap(ap(x)["nombre"])} o {ap(y)["nombre"]}?</span></a>' for x, y in PARES if (x, y) != (sa, sb))}</div>
"""
        pagina(ruta, f"{titulo_corto} Cuál gasta menos luz (comparativa con el precio de hoy) | {NOMBRE}",
               f"{cap(a['nombre'])} o {b['nombre']}: {barato['nombre']} gasta un {pct:.0f} % menos ({eur(mbar)} frente a {eur(mcar)} al mes con la luz de hoy).",
               cuerpo, faq_ld(faq))
    pagina("/comparar/", f"Comparativas: qué aparato gasta menos luz | {NOMBRE}",
           "Radiador o calefactor, bomba de calor o radiador, freidora de aire u horno: cuál gasta menos con el precio de la luz de hoy.",
           f"<section class='hero'><h1>🆚 ¿Cuál gasta menos?</h1><p class='sub'>Cara a cara, con el precio de la luz de hoy.</p></section><div class='rejilla'>{''.join(enlaces)}</div>{bloque_gadgets(8)}")



# --------------------------------------------------------------------------- placas solares
from solar import PROVINCIAS, F_SOLAR, F_MAPA  # noqa: E402

SOL_DEF = dict(consumo=3500, compra=0.18, excedente=0.06, coste_kwp=1300)
DIAS_MES = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MES_CORTO = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


@functools.lru_cache(maxsize=None)
def forma_solar(lat: float, mes: int) -> list:
    """Reparto de la producción de un día a lo largo de las 24 horas (hora oficial española)."""
    n = sum(DIAS_MES[:mes]) + 15
    decl = math.radians(23.44) * math.sin(2 * math.pi * (284 + n) / 365)
    x = max(-1.0, min(1.0, -math.tan(math.radians(lat)) * math.tan(decl)))
    largo = 24 / math.pi * math.acos(x)
    mediodia = 14.25 if 3 <= mes <= 9 else 13.5
    ini, fin = mediodia - largo / 2, mediodia + largo / 2
    f = []
    for h in range(24):
        t = h + 0.5
        f.append(math.sin(math.pi * (t - ini) / largo) ** 2 if ini < t < fin else 0.0)
    s = sum(f) or 1
    return [v / s for v in f]


def simular(prov: dict, lat: float, consumo: float, kwp: float, compra: float, excedente: float, coste_kwp: float) -> dict:
    perfil = [x / sum(PERFIL_BASE) for x in PERFIL_BASE]
    cons_h = [consumo / 365 * p for p in perfil]
    auto = prod = ahorro = 0.0
    meses = []
    for m in range(12):
        dias = DIAS_MES[m]
        prod_m = prov["meses"][m] * kwp
        forma = forma_solar(round(lat, 1), m)
        auto_m = dias * sum(min(prod_m / dias * forma[h], cons_h[h]) for h in range(24))
        exc_m = prod_m - auto_m
        imp_m = consumo / 365 * dias - auto_m
        ahorro += auto_m * compra + min(exc_m * excedente, imp_m * compra / IMP) * IMP
        auto += auto_m
        prod += prod_m
        meses.append((prod_m, consumo / 365 * dias))
    coste = kwp * coste_kwp
    vida = sum(0.995 ** a for a in range(25))
    return dict(prod=prod, auto=auto, pct_auto=auto / prod if prod else 0, cubre=auto / consumo, ahorro=ahorro,
                coste=coste, anos=coste / ahorro if ahorro else 99, neto25=ahorro * vida - coste, meses=meses)


def kwp_sugerido(prov: dict, consumo: float) -> float:
    return max(1.5, min(10.0, round(consumo / prov["anual"] * 2) / 2))


def datos_solares():
    sol = json.loads(F_SOLAR.read_text(encoding="utf-8"))
    mapa = json.loads(F_MAPA.read_text(encoding="utf-8"))
    filas = []
    for cod, (nombre, slug, capital, lat, lon) in PROVINCIAS.items():
        p = sol[cod]
        kwp = kwp_sugerido(p, SOL_DEF["consumo"])
        r = simular(p, lat, SOL_DEF["consumo"], kwp, SOL_DEF["compra"], SOL_DEF["excedente"], SOL_DEF["coste_kwp"])
        filas.append(dict(cod=cod, nombre=nombre, slug=slug, capital=capital, lat=lat, kwp=kwp, sol=p, r=r, path=mapa.get(cod, "")))
    filas.sort(key=lambda f: f["r"]["anos"])
    fijar_cortes(filas)
    for i, f in enumerate(filas, 1):
        f["pos"] = i
    return filas


COLORES_SOL = ["#15803d", "#22c55e", "#84cc16", "#eab308", "#f59e0b", "#f97316", "#ef4444"]
CORTES_SOL = [6.5, 6.7, 6.9, 7.1, 7.5, 8.3]


def fijar_cortes(filas: list):
    """Cortes por cuantiles: cada color agrupa un número parecido de provincias."""
    anos = sorted(f["r"]["anos"] for f in filas)
    CORTES_SOL[:] = [round(anos[len(anos) * i // 7], 1) for i in range(1, 7)]


def color_anos(a: float) -> str:
    return next((c for lim, c in zip(CORTES_SOL, COLORES_SOL) if a < lim), COLORES_SOL[-1])


def mapa_svg(filas: list, clase: str = "mapa", enlaces: bool = True, destacar: str = "") -> str:
    trazos = []
    for f in filas:
        if not f["path"]:
            continue
        t = (f'<path d="{f["path"]}" fill="{color_anos(f["r"]["anos"])}" data-cod="{f["cod"]}" class="{"dest" if f["slug"] == destacar else ""}">'
             f'<title>{f["nombre"]}: se pagan en {dec(f["r"]["anos"], 1)} años</title></path>')
        trazos.append(f'<a href="{url("/placas-solares/" + f["slug"] + "/")}">{t}</a>' if enlaces else t)
    marco = '<rect x="8" y="605" width="310" height="148" rx="10" class="marco-canarias"/>'
    return f'<svg class="{clase}" viewBox="0 0 800 760" role="img" aria-label="Mapa de España: años para amortizar placas solares por provincia">{marco}{"".join(trazos)}</svg>'


def leyenda_mapa() -> str:
    c = [dec(x, 1) for x in CORTES_SOL]
    txt = [f"< {c[0]}"] + [f"{c[i]}-{c[i + 1]}" for i in range(5)] + [f"> {c[5]}"]
    return '<div class="ley-mapa"><span>Años en pagarse:</span>' + "".join(f'<i style="background:{col}"></i>{t}' for col, t in zip(COLORES_SOL, txt)) + "</div>"


def grafico_meses(r: dict) -> str:
    mx = max(max(p, c) for p, c in r["meses"]) * 1.1
    barras = []
    for i, (p, c) in enumerate(r["meses"]):
        x = i * 50
        hp, hc = p / mx * 140, c / mx * 140
        barras.append(f'<rect x="{x + 8}" y="{150 - hp:.1f}" width="18" height="{hp:.1f}" rx="4" fill="#f59e0b"><title>{MES_CORTO[i]}: producción {p:.0f} kWh</title></rect>'
                      f'<rect x="{x + 27}" y="{150 - hc:.1f}" width="18" height="{hc:.1f}" rx="4" fill="#94a3b8"><title>{MES_CORTO[i]}: consumo {c:.0f} kWh</title></rect>'
                      f'<text x="{x + 26}" y="168" text-anchor="middle">{MES_CORTO[i]}</text>')
    return (f'<div class="card"><p class="plan-tit">☀️ Producción frente a consumo, mes a mes</p><svg class="meses" viewBox="0 0 600 175">{"".join(barras)}</svg>'
            '<div class="leyenda"><span class="ley" style="background:#f59e0b"></span>Producen tus placas<span class="ley" style="background:#94a3b8"></span>Consumes</div></div>')


def form_solar(filas: list, sel: dict) -> str:
    opciones = "".join(f'<option value="{f["cod"]}"{" selected" if f is sel else ""}>{f["nombre"]}</option>'
                       for f in sorted(filas, key=lambda f: f["nombre"]))
    return f"""<form class="card calc-sol" onsubmit="return false">
<div class="campos">
<label>📍 Provincia<select name="prov">{opciones}</select></label>
<label>🔌 Consumo al año (kWh)<input name="consumo" type="number" min="500" step="100" value="{SOL_DEF['consumo']}"></label>
<label>☀️ Potencia (kWp)<input name="kwp" type="number" min="0.5" max="20" step="0.5" value="{sel['kwp']}"></label>
<label>💶 Pagas la luz a (€/kWh)<input name="compra" type="number" min="0" step="0.01" value="{SOL_DEF['compra']}"></label>
<label>↩️ Te pagan excedentes (€/kWh)<input name="excedente" type="number" min="0" step="0.01" value="{SOL_DEF['excedente']}"></label>
<label>🧾 Precio instalación (€/kWp)<input name="coste" type="number" min="300" step="50" value="{SOL_DEF['coste_kwp']}"></label>
</div>
<p class="nota">Tu consumo anual viene en la factura (o súmalo de 12 meses). El precio por kWp es orientativo: pide siempre 2-3 presupuestos.</p>
<div class="sol-res"></div>
</form>"""


def generar_solar():
    filas = datos_solares()
    lista = municipios_solares(filas)
    if lista:
        exportar_puntos(lista)
    js = {f["cod"]: dict(n=f["nombre"], s=f["slug"], lat=f["lat"], a=f["sol"]["anual"], m=f["sol"]["meses"]) for f in filas}
    datos_js = f'<script id="datos-sol" type="application/json">{json.dumps(dict(p=js, perfil=[x / sum(PERFIL_BASE) for x in PERFIL_BASE], imp=IMP), separators=(",", ":"))}</script>'
    mejor, peor = filas[0], filas[-1]
    media_anos = sum(f["r"]["anos"] for f in filas) / len(filas)
    ranking = "".join(
        f'<tr><td>{f["pos"]}</td><td><a href="{url("/placas-solares/" + f["slug"] + "/")}">{f["nombre"]}</a></td>'
        f'<td>{f["sol"]["anual"]:.0f}</td><td>{eur(f["r"]["ahorro"], 0)}</td><td><b style="color:{color_anos(f["r"]["anos"])}">{dec(f["r"]["anos"], 1)}</b></td></tr>'
        for f in filas)
    faq = [
        ("¿Dónde compensan más las placas solares en España?", f"Con los datos de radiación de PVGIS y una vivienda tipo, donde antes se amortizan es en {mejor['nombre']} ({dec(mejor['r']['anos'], 1)} años) y donde más tardan, en {peor['nombre']} ({dec(peor['r']['anos'], 1)} años). La media es de {dec(media_anos, 1)} años."),
        ("¿Cuánto se ahorra con placas solares?", f"Una vivienda que gasta {SOL_DEF['consumo']} kWh al año ahorra, según la provincia, entre {eur(min(f['r']['ahorro'] for f in filas), 0)} y {eur(max(f['r']['ahorro'] for f in filas), 0)} al año con una instalación de 2-3 kWp."),
        ("¿De dónde salen los datos?", "La producción solar de cada provincia viene de PVGIS, la herramienta de la Comisión Europea (Joint Research Centre), con paneles orientados al sur e inclinación óptima. El ahorro se calcula hora a hora cruzando esa producción con un perfil de consumo típico."),
        ("¿Qué no incluye el cálculo?", "Baterías, subvenciones, bonificaciones del IBI o del ICIO ni deducciones en el IRPF. Todas ellas mejorarían la amortización. Consulta las de tu ayuntamiento y tu comunidad."),
    ]
    cuerpo = f"""
<section class="hero hero-sol"><p class="fecha">☀️ Nuevo · datos reales de la Comisión Europea</p>
<h1>Mapa Solar de España</h1>
<p class="sub">El sol de los 8.000 municipios de España, punto a punto. Busca tu pueblo y mira en cuántos años se pagan las placas.</p>
{chips_muni(lista)}<div class="chips"><span class="chip">🥇 {mejor['nombre']}: <b>{dec(mejor['r']['anos'], 1)} años</b></span><span class="chip">🐢 {peor['nombre']}: <b>{dec(peor['r']['anos'], 1)} años</b></span><span class="chip">🇪🇸 Media: <b>{dec(media_anos, 1)} años</b></span></div>
</section>
{mapa_vivo() if lista else ""}
<div class="card mapa-card">{mapa_svg(filas)}{leyenda_mapa()}<p class="nota">Vivienda tipo: {SOL_DEF['consumo']} kWh/año, instalación de 2-3 kWp a {SOL_DEF['coste_kwp']} €/kWp, luz a {dec(SOL_DEF['compra'], 2)} €/kWh y excedentes a {dec(SOL_DEF['excedente'], 2)} €/kWh. Canarias, abajo a la izquierda.</p></div>
<h2>🧮 Calcula tu casa</h2>
{form_solar(filas, next(f for f in filas if f['slug'] == 'madrid'))}
{datos_js}
<div class="decide" style="margin-top:14px">
<a class="card dec" href="{url('/placas-solares/kit-balcon/')}"><span class="i">🏢</span><b>¿Vives en un piso?</b><small>Calcula un kit solar de balcón</small></a>
<a class="card dec" href="{url('/pvpc-o-tarifa-fija/')}"><span class="i">⚖️</span><b>¿PVPC o tarifa fija?</b><small>Con precios reales</small></a>
</div>
<h2>🏆 Ranking de provincias</h2>
<div class="card"><table class="horas"><thead><tr><th>#</th><th>Provincia</th><th>kWh/kWp</th><th>Ahorro/año</th><th>Años</th></tr></thead><tbody>{ranking}</tbody></table></div>
{caja_solar_amazon()}
{faq_html(faq)}
"""
    pagina("/placas-solares/", f"Mapa Solar de España: en cuántos años se pagan las placas solares en tu provincia | {NOMBRE}",
           f"Mapa interactivo con datos reales de la Comisión Europea: las placas solares se pagan en {dec(mejor['r']['anos'], 1)} años en {mejor['nombre']} y en {dec(peor['r']['anos'], 1)} en {peor['nombre']}. Calcula tu ahorro.",
           cuerpo, faq_ld(faq))

    for f in filas:
        r = f["r"]
        vecinas = [x for x in filas if x is not f]
        vecinas.sort(key=lambda x: (x["lat"] - f["lat"]) ** 2 + (PROVINCIAS[x["cod"]][4] - PROVINCIAS[f["cod"]][4]) ** 2)
        faq_p = [
            (f"¿Compensan las placas solares en {f['nombre']}?",
             f"Sí: en {f['nombre']} cada kWp produce unos {f['sol']['anual']:.0f} kWh al año. Una vivienda tipo con {dec(f['kwp'], 1)} kWp ahorraría unos {eur(r['ahorro'], 0)} al año y amortizaría la instalación en unos {dec(r['anos'], 1)} años."),
            (f"¿Cuántas placas necesito en {f['nombre']}?",
             f"Para un consumo de {SOL_DEF['consumo']} kWh al año, alrededor de {dec(f['kwp'], 1)} kWp, unas {math.ceil(f['kwp'] * 1000 / 450)} placas de 450 W. Inclinación óptima: {f['sol']['inclinacion']}º mirando al sur."),
            (f"¿Cuánto produce una placa solar en {f['nombre']}?",
             f"Una placa de 450 W produce unos {f['sol']['anual'] * 0.45:.0f} kWh al año en {f['capital']}: de {min(f['sol']['meses']) * 0.45:.0f} kWh en el peor mes a {max(f['sol']['meses']) * 0.45:.0f} kWh en el mejor."),
        ]
        cuerpo = f"""
<p class="miga"><a href="{url('/placas-solares/')}">Mapa Solar</a> › {f['nombre']}</p>
<section class="hero hero-sol"><p class="fecha">☀️ #{f['pos']} de {len(filas)} provincias</p>
<h1>¿Compensan las placas solares en {f['nombre']}?</h1>
<div class="hero-precio"><strong>{dec(r['anos'], 1)}</strong><span>años<em>en pagarse (vivienda tipo)</em></span></div>
<div class="chips"><span class="chip">☀️ <b>{f['sol']['anual']:.0f} kWh</b> por kWp al año</span><span class="chip">💶 Ahorro <b>{eur(r['ahorro'], 0)}/año</b></span><span class="chip">📈 <b>{eur(r['neto25'], 0)}</b> en 25 años</span></div>
</section>
<div class="stats">
<div class="stat"><span>☀️ Instalación tipo</span><strong>{dec(f['kwp'], 1)} kWp</strong><small>~{math.ceil(f['kwp'] * 1000 / 450)} placas de 450 W</small></div>
<div class="stat"><span>🏠 Cubre de tu consumo</span><strong>{r['cubre'] * 100:.0f} %</strong><small>{r['pct_auto'] * 100:.0f} % de lo producido lo usas tú</small></div>
<div class="stat"><span>🧾 Inversión</span><strong>{eur(r['coste'], 0)}</strong><small>a {SOL_DEF['coste_kwp']} €/kWp</small></div>
</div>
{grafico_meses(r)}
<h2>🧮 Calcula tu casa en {f['nombre']}</h2>
{form_solar(filas, f)}
{datos_js}
<div class="card mapa-card mini">{mapa_svg(filas, "mapa mini", destacar=f['slug'])}<p class="nota">{f['nombre']} es la #{f['pos']} de {len(filas)}. <a href="{url('/placas-solares/')}">Ver el mapa completo →</a></p></div>
{bloque_municipios_prov(f, lista)}
{caja_solar_amazon()}
{faq_html(faq_p)}
<h2>Provincias cercanas</h2>
<div class="rejilla">{''.join(f'<a class="tile" href="{url("/placas-solares/" + v["slug"] + "/")}"><span class="n">{v["nombre"]}</span><strong>{dec(v["r"]["anos"], 1)} años</strong><small>{v["sol"]["anual"]:.0f} kWh/kWp</small></a>' for v in vecinas[:6])}</div>
"""
        pagina(f"/placas-solares/{f['slug']}/", f"¿Compensan las placas solares en {f['nombre']}? Ahorro y amortización con datos reales | {NOMBRE}",
               f"En {f['nombre']} cada kWp produce {f['sol']['anual']:.0f} kWh/año. Una vivienda tipo ahorra {eur(r['ahorro'], 0)}/año y amortiza las placas en {dec(r['anos'], 1)} años (#{f['pos']} de {len(filas)}).",
               cuerpo, faq_ld(faq_p))

    if lista:
        generar_municipios(filas, lista)
        generar_aerotermia(municipios_aero(lista))
    generar_kit_balcon(filas, datos_js)
    return filas


def chips_muni(lista: list) -> str:
    if not lista:
        return ""
    a, b = lista[0], lista[-1]
    return (f'<div class="chips"><span class="chip">☀️ Más sol: <b>{html.escape(a["n"])}</b> ({a["kwh"]} kWh/kWp)</span>'
            f'<span class="chip">☁️ Menos sol: <b>{html.escape(b["n"])}</b> ({b["kwh"]})</span></div>')


def caja_solar_amazon() -> str:
    items = [("🏢", "Kit solar de balcón 800 W", "Enchufable, para pisos", "kit solar balcon 800w microinversor"),
             ("🔋", "Batería solar doméstica", "Guarda lo que sobra de día", "bateria solar litio autoconsumo"),
             ("📊", "Medidor de consumo de cuadro", "Mide tu consumo real por horas", "medidor consumo electrico wifi cuadro"),
             ("🧽", "Kit de limpieza de placas", "Paneles limpios producen más", "kit limpieza paneles solares")]
    return ('<h2>🛒 Para empezar con el autoconsumo</h2><div class="rejilla gadgets">' + "".join(
        f'<a class="gadget" href="{amazon(q)}" rel="sponsored nofollow noopener" target="_blank"><span class="i">{i}</span><strong>{t}</strong><small>{d}</small><em>Ver en Amazon →</em></a>'
        for i, t, d, q in items) + "</div>")


def generar_kit_balcon(filas: list, datos_js: str):
    madrid = next(f for f in filas if f["slug"] == "madrid")
    faq = [
        ("¿Es legal un kit solar de balcón en España?", "Los kits de hasta 800 W que no vierten excedentes a la red se consideran autoconsumo sin excedentes según el Real Decreto 244/2019, pero hay interpretaciones distintas sobre los trámites. Antes de instalarlo, consulta con tu distribuidora, tu comunidad autónoma y la comunidad de vecinos, y usa un kit homologado con microinversor con protección antiisla."),
        ("¿Cuánto ahorra un kit de balcón de 800 W?", "Depende de la orientación y de cuánto consumas mientras hay sol. Colgado en vertical produce bastante menos que en un tejado; la calculadora de esta página lo tiene en cuenta."),
        ("¿Qué necesito para instalarlo?", "Una toma de corriente con toma de tierra, un diferencial de 30 mA y un sitio orientado al sur, sureste o suroeste sin sombras."),
    ]
    cuerpo = f"""
<p class="miga"><a href="{url('/placas-solares/')}">Mapa Solar</a> › Kit de balcón</p>
<section class="hero hero-sol"><p class="fecha">🏢 Para pisos y alquileres</p><h1>¿Compensa un kit solar de balcón?</h1>
<p class="sub">Placas enchufables de 800 W: calcula en cuántos años se pagan en tu provincia.</p></section>
<form class="card calc-balcon" onsubmit="return false">
<div class="campos">
<label>📍 Provincia<select name="prov">{''.join(f'<option value="{f["cod"]}"{" selected" if f is madrid else ""}>{f["nombre"]}</option>' for f in sorted(filas, key=lambda f: f["nombre"]))}</select></label>
<label>⚡ Potencia del kit (W)<input name="w" type="number" min="100" max="2000" step="50" value="800"></label>
<label>🧭 Dónde lo pones<select name="pos"><option value="0.95">Tejado o terraza, inclinado al sur</option><option value="0.7" selected>Balcón en vertical, al sur</option><option value="0.55">Balcón en vertical, este u oeste</option></select></label>
<label>🔌 Consumo al año (kWh)<input name="consumo" type="number" min="500" step="100" value="3000"></label>
<label>💶 Pagas la luz a (€/kWh)<input name="compra" type="number" min="0" step="0.01" value="{SOL_DEF['compra']}"></label>
<label>🧾 Precio del kit (€)<input name="precio" type="number" min="100" step="10" value="600"></label>
</div>
<div class="sol-res"></div>
</form>
{datos_js}
<div class="card info"><span class="i">⚠️</span><p>Un kit de balcón sin baterías solo ahorra lo que consumes <b>mientras produce</b> (nevera, router, standby, lo que uses de día). Lo que sobre no te lo pagan.</p></div>
<h2>🛒 Kits de balcón en Amazon</h2>
<div class="lista-eco">
<div class="eco"><span class="i">🏢</span><div class="eco-txt"><small>Lo más vendido</small><strong>Kit solar de balcón 800 W con microinversor</strong><span class="ahorro">💚 Enchufar y listo</span></div>{btn_amazon("kit solar balcon 800w microinversor")}</div>
<div class="eco"><span class="i">🔋</span><div class="eco-txt"><small>Para aprovechar más</small><strong>Kit de balcón con batería</strong><span class="ahorro">💚 Guarda lo que sobra para la noche</span></div>{btn_amazon("kit solar balcon con bateria")}</div>
<div class="eco"><span class="i">📐</span><div class="eco-txt"><small>Para producir más</small><strong>Soporte inclinable para placas</strong><span class="ahorro">💚 Hasta un 30 % más que en vertical</span></div>{btn_amazon("soporte placa solar balcon inclinable")}</div>
</div>
{faq_html(faq)}
"""
    pagina("/placas-solares/kit-balcon/", f"¿Compensa un kit solar de balcón de 800 W? Calculadora por provincia | {NOMBRE}",
           "Calcula cuánto ahorra un kit de placas solares de balcón enchufable de 800 W en tu provincia y en cuántos años se paga. Con datos reales de radiación.",
           cuerpo, faq_ld(faq))



# --------------------------------------------------------------------------- placas solares por municipio
from solar import F_MUNI  # noqa: E402
import unicodedata  # noqa: E402

POB_PAGINA = 2000  # municipios con página propia


def slugify(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return "-".join("".join(c if c.isalnum() else " " for c in t).split())


def proyectar(lat: float, lon: float) -> tuple:
    """Misma proyección que el mapa de provincias (800 de ancho, Canarias en recuadro)."""
    k = math.cos(math.radians(40))
    esc = 800 / ((4.6 + 9.5) * k)
    if lon < -12:
        lon, lat = lon + 9.2, lat + 6.3
    return round((lon + 9.5) * k * esc, 1), round((44.0 - lat) * esc, 1)


def municipios_solares(filas: list) -> list:
    if not F_MUNI.exists():
        return []
    d = json.loads(F_MUNI.read_text(encoding="utf-8"))
    prov = {f["cod"]: f for f in filas}
    lista = []
    for ine, v in d.items():
        if "kwh" not in v or ine[:2] not in prov:
            continue
        t = dict(ine=ine, n=v["n"], lat=v["lat"], lon=v["lon"], pob=v["pob"], kwh=v["kwh"], m=v["m"], inc=v["inc"], prov=prov[ine[:2]])
        sol = {"anual": t["kwh"], "meses": t["m"]}
        t["kwp"] = kwp_sugerido(sol, SOL_DEF["consumo"])
        t["r"] = simular(sol, t["lat"], SOL_DEF["consumo"], t["kwp"], SOL_DEF["compra"], SOL_DEF["excedente"], SOL_DEF["coste_kwp"])
        lista.append(t)
    # posición en España y en su provincia (por sol)
    lista.sort(key=lambda t: -t["kwh"])
    for i, t in enumerate(lista, 1):
        t["pos_es"] = i
    por_prov: dict = {}
    for t in lista:
        por_prov.setdefault(t["ine"][:2], []).append(t)
    for ts in por_prov.values():
        for i, t in enumerate(ts, 1):
            t["pos_prov"] = i
            t["n_prov"] = len(ts)
    # rutas (solo municipios grandes tienen página)
    usados = set()
    for t in lista:
        t["ruta"] = ""
        if t["pob"] >= POB_PAGINA:
            s = slugify(t["n"].split("/")[0]) or t["ine"]
            ruta = f"/placas-solares/{t['prov']['slug']}/{s}/"
            if ruta in usados:
                ruta = f"/placas-solares/{t['prov']['slug']}/{s}-{t['ine']}/"
            usados.add(ruta)
            t["ruta"] = ruta
    return lista


def exportar_puntos(lista: list):
    """JSON compacto para el mapa de puntos: lo descarga el navegador solo cuando el mapa se ve."""
    mapa = json.loads(F_MAPA.read_text(encoding="utf-8"))
    pts = []
    for t in sorted(lista, key=lambda t: t["pob"]):
        x, y = proyectar(t["lat"], t["lon"])
        pts.append([t["n"], t["ine"][:2], x, y, t["kwh"], t["pob"], t["ruta"][len("/placas-solares/"):] if t["ruta"] else ""])
    (DIST / "datos").mkdir(parents=True, exist_ok=True)
    (DIST / "datos" / "sol-municipios.json").write_text(
        json.dumps({"prov": mapa, "base": url("/placas-solares/"), "p": pts}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def mapa_vivo(foco: str = "", mini: bool = False, alto: str = "") -> str:
    """Mapa de puntos en canvas: un punto por municipio, color = sol. Lo dibuja app.js."""
    controles = "" if mini else (
        '<div class="mv-barra"><div class="mv-buscar"><input type="search" placeholder="🔎 Busca tu pueblo o ciudad…" aria-label="Buscar municipio" autocomplete="off">'
        '<ul class="mv-sug" hidden></ul></div>'
        '<div class="mv-zoom"><button type="button" data-z="1" aria-label="Acercar">+</button><button type="button" data-z="-1" aria-label="Alejar">−</button>'
        '<button type="button" data-z="0" aria-label="Ver toda España">⟲</button></div></div>')
    ley = ('<div class="mv-ley"><span>Menos sol</span><i></i><span>Más sol</span><small>kWh que produce cada kWp al año</small></div>')
    return (f'<div class="mapa-vivo{" mv-mini" if mini else ""}" data-src="{url("/datos/sol-municipios.json")}" data-foco="{foco}"{f" style=\"--alto:{alto}\"" if alto else ""}>'
            f'{controles}<div class="mv-lienzo"><canvas aria-label="Mapa de España con la producción solar de cada municipio" role="img"></canvas>'
            f'<div class="mv-tip" hidden></div><div class="mv-carga">☀️ Cargando 8.000 municipios…</div></div>{"" if mini else ley}</div>')


def datos_sol_json(filas: list, extra: dict = None) -> str:
    js = {f["cod"]: dict(n=f["nombre"], s=f["slug"], lat=f["lat"], a=f["sol"]["anual"], m=f["sol"]["meses"]) for f in filas}
    if extra:
        js["t"] = extra
    return f'<script id="datos-sol" type="application/json">{json.dumps(dict(p=js, perfil=[x / sum(PERFIL_BASE) for x in PERFIL_BASE], imp=IMP), ensure_ascii=False, separators=(",", ":"))}</script>'


def form_solar_muni(filas: list, t: dict) -> str:
    f = form_solar(filas, t["prov"])
    return f.replace('<select name="prov">', f'<select name="prov"><option value="t" selected>{html.escape(t["n"])}</option>', 1).replace(
        f'<option value="{t["prov"]["cod"]}" selected>', f'<option value="{t["prov"]["cod"]}">', 1).replace(
        f'name="kwp" type="number" min="0.5" max="20" step="0.5" value="{t["prov"]["kwp"]}"', f'name="kwp" type="number" min="0.5" max="20" step="0.5" value="{t["kwp"]}"', 1)


def bloque_municipios_prov(f: dict, lista: list) -> str:
    ts = [t for t in lista if t["ine"][:2] == f["cod"]]
    if not ts:
        return ""
    con = [t for t in ts if t["ruta"]]
    top = ts[:8]
    def nombre(t):
        return f'<a href="{url(t["ruta"])}">{html.escape(t["n"])}</a>' if t["ruta"] else html.escape(t["n"])

    filas_t = "".join(
        f'<tr><td>{t["pos_prov"]}</td><td>{nombre(t)}</td>'
        f'<td>{t["kwh"]}</td><td><b style="color:{color_anos(t["r"]["anos"])}">{dec(t["r"]["anos"], 1)}</b></td></tr>' for t in top)
    todos = "".join(f'<a href="{url(t["ruta"])}">{html.escape(t["n"])}</a>' for t in sorted(con, key=lambda t: slugify(t["n"])))
    return (f'<h2>☀️ Los municipios con más sol de {f["nombre"]}</h2>'
            f'<div class="card"><table class="horas"><thead><tr><th>#</th><th>Municipio</th><th>kWh/kWp</th><th>Años</th></tr></thead><tbody>{filas_t}</tbody></table>'
            f'<p class="nota">{len(ts)} municipios analizados. El que más sol recibe es {html.escape(ts[0]["n"])} y el que menos, {html.escape(ts[-1]["n"])}.</p></div>'
            + (f'<details class="card todos-muni"><summary>📍 Ver los {len(con)} municipios con ficha</summary><div class="lista-muni">{todos}</div></details>' if con else ""))


_TEMPS_INE: set = set()


def enlace_aero(t: dict) -> str:
    if not _TEMPS_INE and F_TEMP.exists():
        _TEMPS_INE.update(json.loads(F_TEMP.read_text(encoding="utf-8")).keys())
    if t["ine"] not in _TEMPS_INE:
        return ""
    return (f'<a class="card teaser-frio" href="{url(t["ruta"].replace("/placas-solares/", "/aerotermia/", 1))}"><span class="i">❄️</span>'
            f'<div><b>¿Y la calefacción en {html.escape(t["n"])}?</b><small>Mira cuánto ahorrarías con aerotermia con el clima real del municipio →</small></div></a>')


def generar_municipios(filas: list, lista: list):
    media_es = sum(t["kwh"] for t in lista) / len(lista)
    total = len(lista)
    por_prov: dict = {}
    for t in lista:
        por_prov.setdefault(t["ine"][:2], []).append(t)
    for t in lista:
        if not t["ruta"]:
            continue
        r, p = t["r"], t["prov"]
        n = html.escape(t["n"])
        media_p = sum(x["kwh"] for x in por_prov[t["ine"][:2]]) / len(por_prov[t["ine"][:2]])
        dif_p = (t["kwh"] / media_p - 1) * 100
        dif_es = (t["kwh"] / media_es - 1) * 100
        cerca = sorted((x for x in lista if x["ruta"] and x is not t), key=lambda x: (x["lat"] - t["lat"]) ** 2 + ((x["lon"] - t["lon"]) * 0.77) ** 2)[:6]

        def frase_dif(d, donde):
            return f"<b>{abs(d):.0f} % más</b> sol que la media de {donde}" if d >= 0.5 else (
                f"<b>{abs(d):.0f} % menos</b> sol que la media de {donde}" if d <= -0.5 else f"el mismo sol que la media de {donde}")

        extra = dict(n=t["n"], s=p["slug"], lat=t["lat"], a=t["kwh"], m=t["m"])
        faq = [
            (f"¿Compensan las placas solares en {t['n']}?",
             f"En {t['n']} cada kWp instalado produce unos {t['kwh']} kWh al año (datos PVGIS de la Comisión Europea). Una vivienda tipo con {dec(t['kwp'], 1)} kWp ahorraría unos {eur(r['ahorro'], 0)} al año y recuperaría la inversión en unos {dec(r['anos'], 1)} años."),
            (f"¿Cuántas placas solares necesito en {t['n']}?",
             f"Para un consumo de {SOL_DEF['consumo']} kWh al año, unos {dec(t['kwp'], 1)} kWp: unas {math.ceil(t['kwp'] * 1000 / 450)} placas de 450 W orientadas al sur con una inclinación de unos {t['inc']}º."),
            (f"¿Cuánto produce una placa solar en {t['n']}?",
             f"Una placa de 450 W produce unos {t['kwh'] * 0.45:.0f} kWh al año: unos {min(t['m']) * 0.45:.0f} kWh en el peor mes y {max(t['m']) * 0.45:.0f} kWh en el mejor."),
        ]
        cuerpo = f"""
<p class="miga"><a href="{url('/placas-solares/')}">Mapa Solar</a> › <a href="{url('/placas-solares/' + p['slug'] + '/')}">{p['nombre']}</a> › {n}</p>
<section class="hero hero-sol"><p class="fecha">☀️ #{t['pos_es']} de {f'{total:,}'.replace(',', '.')} municipios de España por horas de sol</p>
<h1>¿Compensan las placas solares en {n}?</h1>
<div class="hero-precio"><strong>{dec(r['anos'], 1)}</strong><span>años<em>en pagarse (vivienda tipo)</em></span></div>
<div class="chips"><span class="chip">☀️ <b>{t['kwh']} kWh</b> por kWp al año</span><span class="chip">💶 Ahorro <b>{eur(r['ahorro'], 0)}/año</b></span><span class="chip">📈 <b>{eur(r['neto25'], 0)}</b> en 25 años</span></div>
</section>
<div class="card info"><span class="i">📍</span><p>{n} recibe {frase_dif(dif_p, p['nombre'])} y {frase_dif(dif_es, 'España')}. Es el municipio nº {t['pos_prov']} de {t['n_prov']} de su provincia.</p></div>
<div class="stats">
<div class="stat"><span>☀️ Instalación tipo</span><strong>{dec(t['kwp'], 1)} kWp</strong><small>~{math.ceil(t['kwp'] * 1000 / 450)} placas de 450 W</small></div>
<div class="stat"><span>📐 Inclinación ideal</span><strong>{t['inc']}º</strong><small>mirando al sur</small></div>
<div class="stat"><span>🧾 Inversión</span><strong>{eur(r['coste'], 0)}</strong><small>a {SOL_DEF['coste_kwp']} €/kWp</small></div>
</div>
{grafico_meses(r)}
{mapa_vivo(foco=t['ruta'][len('/placas-solares/'):], alto='380px')}
<h2>🧮 Calcula tu casa en {n}</h2>
{form_solar_muni(filas, t)}
{datos_sol_json(filas, extra)}
{enlace_aero(t)}
{caja_solar_amazon()}
{faq_html(faq)}
<h2>Municipios cercanos</h2>
<div class="rejilla">{''.join(f'<a class="tile" href="{url(c["ruta"])}"><span class="n">{html.escape(c["n"])}</span><strong>{dec(c["r"]["anos"], 1)} años</strong><small>{c["kwh"]} kWh/kWp</small></a>' for c in cerca)}</div>
"""
        pagina(t["ruta"], f"¿Compensan las placas solares en {t['n']}? Ahorro y años de amortización | {NOMBRE}",
               f"En {t['n']} ({p['nombre']}) cada kWp produce {t['kwh']} kWh al año. Una vivienda tipo ahorra {eur(r['ahorro'], 0)} al año y amortiza las placas en {dec(r['anos'], 1)} años.",
               cuerpo, faq_ld(faq))


# --------------------------------------------------------------------------- aerotermia por municipio
from solar import F_TEMP  # noqa: E402

AERO = dict(m2=90, h90=0.17, acs=1800, coste=10000, luz=0.18)
# sistema: (nombre, icono, precio €/kWh de combustible, rendimiento)
SIS_AERO = {
    "gas": ("Caldera de gas natural", "🔵", 0.08, 0.92),
    "gasoil": ("Caldera de gasóleo", "🛢️", 0.10, 0.88),
    "electrico": ("Radiadores eléctricos", "🔌", 0.18, 1.0),
    "butano": ("Bombona de butano", "🟠", 0.11, 0.9),
}


def miles(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def _normal_esp(base: float, mu: float, sd: float = 3.5) -> float:
    """E[max(0, base - T)] con T ~ Normal(mu, sd): grados-día medios por día."""
    z = (base - mu) / sd
    return (base - mu) * 0.5 * (1 + math.erf(z / math.sqrt(2))) + sd * math.exp(-z * z / 2) / math.sqrt(2 * math.pi)


def calor(temps: list, m2: float = 90, aisl: float = 1.0) -> dict:
    """Demanda de calefacción y ACS mes a mes y consumo eléctrico de la aerotermia."""
    h = AERO["h90"] * m2 / 90 * aisl
    meses, gd, elec = [], 0.0, 0.0
    for i, t in enumerate(temps):
        g = DIAS_MES[i] * _normal_esp(15, t)
        q = h * g * 24
        acs = AERO["acs"] / 12
        cop = max(1.8, min(4.6, 3.3 + 0.08 * (t - 7)))
        cop_acs = max(2.0, min(3.6, 2.8 + 0.04 * (t - 10)))
        e = q / cop + acs / cop_acs
        meses.append((q, acs, e))
        gd += g
        elec += e
    cal = sum(m[0] for m in meses)
    tot = cal + AERO["acs"]
    return dict(gd=gd, cal=cal, total=tot, elec=elec, scop=tot / elec if elec else 0, meses=meses)


def comparar_aero(c: dict) -> dict:
    aero = c["elec"] * AERO["luz"]
    res = {}
    for k, (n, i, p, r) in SIS_AERO.items():
        coste = c["total"] / r * p
        ah = coste - aero
        res[k] = dict(coste=coste, ahorro=ah, anos=AERO["coste"] / ah if ah > 0 else 99)
    return dict(aero=aero, sis=res)


def municipios_aero(lista: list) -> list:
    if not F_TEMP.exists():
        return []
    temps = json.loads(F_TEMP.read_text(encoding="utf-8"))
    out = []
    for t in lista:
        if t["ine"] not in temps or not t["ruta"]:
            continue
        a = dict(t)
        a["temps"] = temps[t["ine"]]
        a["c"] = calor(a["temps"])
        a["cmp"] = comparar_aero(a["c"])
        a["ruta_a"] = t["ruta"].replace("/placas-solares/", "/aerotermia/", 1)
        out.append(a)
    out.sort(key=lambda a: -a["c"]["cal"])
    for i, a in enumerate(out, 1):
        a["pos_frio"] = i
    return out


def exportar_puntos_aero(aero: list):
    mapa = json.loads(F_MAPA.read_text(encoding="utf-8"))
    pts = []
    for a in sorted(aero, key=lambda a: a["pob"]):
        x, y = proyectar(a["lat"], a["lon"])
        pts.append([a["n"], a["ine"][:2], x, y, round(a["c"]["cal"]), a["pob"], a["ruta_a"][len("/aerotermia/"):],
                    round(a["cmp"]["sis"]["gas"]["ahorro"]), round(a["cmp"]["sis"]["gasoil"]["ahorro"]), round(a["cmp"]["sis"]["electrico"]["ahorro"])])
    vals = sorted(p[4] for p in pts)
    meta = dict(modo="frio", min=vals[len(vals) // 50], max=vals[-len(vals) // 50], base=url("/aerotermia/"))
    (DIST / "datos").mkdir(parents=True, exist_ok=True)
    (DIST / "datos" / "frio-municipios.json").write_text(
        json.dumps({"prov": mapa, "base": url("/aerotermia/"), "meta": meta, "p": pts}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def mapa_frio(foco: str = "", mini: bool = False) -> str:
    m = mapa_vivo(foco=foco, mini=mini).replace(url("/datos/sol-municipios.json"), url("/datos/frio-municipios.json"))
    m = m.replace('class="mapa-vivo', 'class="mapa-vivo mv-frio', 1).replace("☀️ Cargando 8.000 municipios…", "❄️ Cargando el frío de cada municipio…")
    return m.replace('<div class="mv-ley"><span>Menos sol</span><i></i><span>Más sol</span><small>kWh que produce cada kWp al año</small></div>',
                     '<div class="mv-ley"><span>Templado</span><i></i><span>Frío</span><small>Energía para calentar una vivienda tipo de 90 m² al año</small></div>')


def grafico_frio(a: dict) -> str:
    ms = a["c"]["meses"]
    mx = max(q + acs for q, acs, e in ms) * 1.1 or 1
    b = []
    for i, (q, acs, e) in enumerate(ms):
        x = i * 50
        hq, he = (q + acs) / mx * 140, e / mx * 140
        b.append(f'<rect x="{x + 8}" y="{150 - hq:.1f}" width="18" height="{hq:.1f}" rx="4" fill="#60a5fa"><title>{MES_CORTO[i]}: necesitas {q + acs:.0f} kWh de calor</title></rect>'
                 f'<rect x="{x + 27}" y="{150 - he:.1f}" width="18" height="{he:.1f}" rx="4" fill="#f59e0b"><title>{MES_CORTO[i]}: la aerotermia gasta {e:.0f} kWh de luz</title></rect>'
                 f'<text x="{x + 26}" y="168" text-anchor="middle">{MES_CORTO[i]} {a["temps"][i]:.0f}º</text>')
    return (f'<div class="card"><p class="plan-tit">❄️ Calor que necesitas frente a la luz que gasta la aerotermia</p><svg class="meses" viewBox="0 0 600 175">{"".join(b)}</svg>'
            '<div class="leyenda"><span class="ley" style="background:#60a5fa"></span>Calor que necesita la casa (calefacción + agua caliente)<span class="ley" style="background:#f59e0b"></span>Luz que gasta la aerotermia</div></div>')


def form_aero(temps: list, nombre: str) -> str:
    ops = "".join(f'<option value="{k}"{" selected" if k == "gas" else ""}>{i} {n}</option>' for k, (n, i, p, r) in SIS_AERO.items())
    precios = json.dumps({k: p for k, (n, i, p, r) in SIS_AERO.items()})
    rend = json.dumps({k: r for k, (n, i, p, r) in SIS_AERO.items()})
    return f"""<form class="card calc-aero" onsubmit="return false" data-temps='{json.dumps(temps)}' data-precios='{precios}' data-rend='{rend}' data-acs="{AERO['acs']}" data-h="{AERO['h90']}">
<div class="campos">
<label>🏠 Metros de la vivienda<input name="m2" type="number" min="30" max="400" step="5" value="{AERO['m2']}"></label>
<label>🧱 Aislamiento<select name="aisl"><option value="0.6">Bueno (casa nueva o reformada)</option><option value="1" selected>Normal</option><option value="1.4">Malo (casa antigua)</option></select></label>
<label>🔥 Lo que tienes ahora<select name="sis">{ops}</select></label>
<label>💶 Precio de tu combustible (€/kWh)<input name="pc" type="number" min="0" step="0.01" value="0.08"></label>
<label>⚡ Precio de la luz (€/kWh)<input name="luz" type="number" min="0" step="0.01" value="{AERO['luz']}"></label>
<label>🧾 Precio de la aerotermia (€)<input name="coste" type="number" min="1000" step="500" value="{AERO['coste']}"></label>
</div>
<p class="nota">Clima real de {html.escape(nombre)} (temperaturas medias 2014-2023, PVGIS). Incluye calefacción y agua caliente.</p>
<div class="sol-res aero-res"></div>
</form>"""


def generar_aerotermia(aero: list):
    if not aero:
        return
    exportar_puntos_aero(aero)
    por_prov: dict = {}
    for a in aero:
        por_prov.setdefault(a["prov"]["slug"], []).append(a)
    frio, templado = aero[0], aero[-1]
    capitales = {}
    for s, ts in por_prov.items():
        capitales[s] = max(ts, key=lambda a: a["pob"])
    mad = capitales.get("madrid") or aero[len(aero) // 2]
    tabla = "".join(
        f'<tr><td><a href="{url("/aerotermia/" + s + "/")}">{ts[0]["prov"]["nombre"]}</a></td><td>{len(ts)}</td>'
        f'<td>{eur(sum(a["cmp"]["sis"]["gas"]["ahorro"] for a in ts) / len(ts), 0)}</td><td>{eur(sum(a["cmp"]["sis"]["gasoil"]["ahorro"] for a in ts) / len(ts), 0)}</td></tr>'
        for s, ts in sorted(por_prov.items(), key=lambda kv: kv[1][0]["prov"]["nombre"]))
    faq = [
        ("¿Compensa la aerotermia frente al gas natural?",
         f"Depende mucho del clima y del precio de la luz. Con una vivienda tipo de 90 m², frente a una caldera de gas se ahorra entre {eur(min(a['cmp']['sis']['gas']['ahorro'] for a in aero), 0)} y {eur(max(a['cmp']['sis']['gas']['ahorro'] for a in aero), 0)} al año según el municipio. Frente a gasóleo o radiadores eléctricos el ahorro es mucho mayor."),
        ("¿Dónde compensa más la aerotermia?",
         f"Donde más frío hace, porque hay más calefacción que ahorrar, aunque la bomba de calor rinde algo menos. En {frio['n']} una vivienda tipo necesita {miles(frio['c']['cal'])} kWh de calefacción al año; en {templado['n']}, solo {miles(templado['c']['cal'])}."),
        ("¿Cómo se calcula?",
         "Con la temperatura media de cada mes de 2014 a 2023 en cada municipio (PVGIS, Comisión Europea) se calculan los grados-día de calefacción. El rendimiento de la bomba de calor (COP) baja cuando hace más frío, y se calcula mes a mes. Los precios y el tamaño de la casa se pueden cambiar en la calculadora."),
        ("¿Qué no incluye?", "Subvenciones, deducciones en el IRPF, bonificaciones del IBI ni el coste de cambiar radiadores. Tampoco el término fijo de gas que dejarías de pagar, que mejora el ahorro de la aerotermia."),
    ]
    cuerpo = f"""
<section class="hero hero-frio"><p class="fecha">❄️ Nuevo · clima real de {miles(len(aero))} municipios</p>
<h1>¿Compensa la aerotermia en tu pueblo?</h1>
<p class="sub">El frío de cada municipio de España y lo que ahorrarías cambiando tu calefacción por aerotermia.</p>
<div class="chips"><span class="chip">🥶 Más frío: <b>{html.escape(frio['n'])}</b></span><span class="chip">🌴 Más templado: <b>{html.escape(templado['n'])}</b></span></div>
</section>
{mapa_frio()}
<h2>🧮 Calcula tu casa</h2>
<p class="nota">Con el clima de {html.escape(mad['n'])}. Para el de tu pueblo, búscalo en el mapa y abre su ficha.</p>
{form_aero(mad['temps'], mad['n'])}
<h2>📍 Por provincias</h2>
<div class="card"><table class="horas"><thead><tr><th>Provincia</th><th>Municipios</th><th>Ahorro vs gas</th><th>Ahorro vs gasóleo</th></tr></thead><tbody>{tabla}</tbody></table>
<p class="nota">Ahorro medio al año de una vivienda tipo de 90 m² con aislamiento normal.</p></div>
<div class="decide" style="margin-top:14px">
<a class="card dec" href="{url('/placas-solares/')}"><span class="i">☀️</span><b>Mapa Solar</b><small>¿Se pagan las placas en tu pueblo?</small></a>
<a class="card dec" href="{url('/que-calefaccion-gasta-menos/')}"><span class="i">🔥</span><b>Calefacción eléctrica</b><small>Qué aparato gasta menos</small></a>
</div>
{caja_aero_amazon()}
{faq_html(faq)}
"""
    pagina("/aerotermia/", f"¿Compensa la aerotermia en tu pueblo? Mapa del frío y calculadora con clima real | {NOMBRE}",
           f"Mapa interactivo con el clima real de {miles(len(aero))} municipios: cuánto ahorrarías con aerotermia frente a gas, gasóleo o radiadores eléctricos y en cuántos años se paga.",
           cuerpo, faq_ld(faq))

    for s, ts in por_prov.items():
        p = ts[0]["prov"]
        cap = capitales[s]
        filas_t = "".join(
            f'<tr><td><a href="{url(a["ruta_a"])}">{html.escape(a["n"])}</a></td><td>{miles(a["c"]["cal"])}</td><td>{eur(a["cmp"]["sis"]["gas"]["ahorro"], 0)}</td><td>{eur(a["cmp"]["sis"]["gasoil"]["ahorro"], 0)}</td></tr>'
            for a in sorted(ts, key=lambda a: -a["c"]["cal"]))
        cuerpo = f"""
<p class="miga"><a href="{url('/aerotermia/')}">Aerotermia</a> › {p['nombre']}</p>
<section class="hero hero-frio"><h1>¿Compensa la aerotermia en {p['nombre']}?</h1>
<p class="sub">{len(ts)} municipios de {p['nombre']} con su clima real.</p></section>
<h2>🧮 Calcula tu casa en {html.escape(cap['n'])}</h2>
{form_aero(cap['temps'], cap['n'])}
<h2>❄️ Municipios de {p['nombre']}, del más frío al más templado</h2>
<div class="card"><table class="horas"><thead><tr><th>Municipio</th><th>Calefacción (kWh/año)</th><th>Ahorro vs gas</th><th>Ahorro vs gasóleo</th></tr></thead><tbody>{filas_t}</tbody></table></div>
{caja_aero_amazon()}
"""
        pagina(f"/aerotermia/{s}/", f"Aerotermia en {p['nombre']}: ahorro por municipio con clima real | {NOMBRE}",
               f"Cuánto ahorra la aerotermia en los {len(ts)} municipios de {p['nombre']} frente a gas, gasóleo o radiadores eléctricos, con temperaturas reales.",
               cuerpo)

    for a in aero:
        n = html.escape(a["n"])
        p = a["prov"]
        cm = a["cmp"]
        g, go, el = cm["sis"]["gas"], cm["sis"]["gasoil"], cm["sis"]["electrico"]
        cerca = sorted((x for x in aero if x is not a), key=lambda x: (x["lat"] - a["lat"]) ** 2 + ((x["lon"] - a["lon"]) * 0.77) ** 2)[:6]
        anos_txt = lambda x: "no se paga" if x >= 40 else f"{dec(x, 1)} años"  # noqa: E731
        filas_s = "".join(
            f'<tr><td>{SIS_AERO[k][1]} {SIS_AERO[k][0]}</td><td>{eur(v["coste"], 0)}</td><td><b>{eur(v["ahorro"], 0)}</b></td><td>{anos_txt(v["anos"])}</td></tr>'
            for k, v in cm["sis"].items())
        veredicto = ("✅ Sí compensa si ahora usas gasóleo, butano o radiadores eléctricos." if go["anos"] < 15 else "🤔 Solo compensa frente a radiadores eléctricos.")
        if g["anos"] < 12:
            veredicto = "✅ Compensa incluso frente al gas natural."
        faq = [
            (f"¿Compensa la aerotermia en {a['n']}?",
             f"En {a['n']} una vivienda tipo de 90 m² necesita unos {miles(a['c']['cal'])} kWh al año de calefacción. Con aerotermia gastaría unos {eur(cm['aero'], 0)} al año en luz; frente a una caldera de gas ahorraría {eur(g['ahorro'], 0)} al año y frente a gasóleo, {eur(go['ahorro'], 0)}."),
            (f"¿Cuánto rinde una bomba de calor en {a['n']}?",
             f"Con el clima de {a['n']}, el rendimiento medio de la temporada (SCOP) sale en torno a {dec(a['c']['scop'], 1)}: por cada kWh de luz da {dec(a['c']['scop'], 1)} kWh de calor."),
            (f"¿Cuánto frío hace en invierno en {a['n']}?",
             f"La temperatura media de enero de 2014 a 2023 fue de {dec(a['temps'][0], 1)} ºC y la de julio, de {dec(a['temps'][6], 1)} ºC. Suma unos {miles(a['c']['gd'])} grados-día de calefacción al año."),
        ]
        cuerpo = f"""
<p class="miga"><a href="{url('/aerotermia/')}">Aerotermia</a> › <a href="{url('/aerotermia/' + p['slug'] + '/')}">{p['nombre']}</a> › {n}</p>
<section class="hero hero-frio"><p class="fecha">❄️ #{a['pos_frio']} de {miles(len(aero))} municipios por frío</p>
<h1>¿Compensa la aerotermia en {n}?</h1>
<div class="hero-precio"><strong>{eur(go['ahorro'], 0)}</strong><span>al año<em>de ahorro frente a gasóleo</em></span></div>
<div class="chips"><span class="chip">🔵 Frente a gas: <b>{eur(g['ahorro'], 0)}/año</b></span><span class="chip">🔌 Frente a radiadores: <b>{eur(el['ahorro'], 0)}/año</b></span><span class="chip">🌡️ Enero: <b>{dec(a['temps'][0], 1)} ºC</b></span></div>
</section>
<div class="card info"><span class="i">💡</span><p>{veredicto} Vivienda tipo de 90 m² con aislamiento normal; cambia los datos en la calculadora.</p></div>
<div class="card"><table class="horas"><thead><tr><th>Ahora tienes</th><th>Gastas al año</th><th>Ahorro con aerotermia</th><th>Se paga en</th></tr></thead><tbody>{filas_s}</tbody></table>
<p class="nota">Con aerotermia gastarías unos <b>{eur(cm['aero'], 0)}</b> al año de luz. Instalación aire-agua con agua caliente: {eur(AERO['coste'], 0)}.</p></div>
{grafico_frio(a)}
<h2>🧮 Calcula tu casa en {n}</h2>
{form_aero(a['temps'], a['n'])}
{mapa_frio(foco=a['ruta_a'][len('/aerotermia/'):])}
<div class="decide" style="margin-top:14px">
<a class="card dec" href="{url(a['ruta'])}"><span class="i">☀️</span><b>Placas solares en {n}</b><small>¿En cuántos años se pagan?</small></a>
<a class="card dec" href="{url('/aerotermia/' + p['slug'] + '/')}"><span class="i">📍</span><b>Más municipios de {p['nombre']}</b><small>Del más frío al más templado</small></a>
</div>
{caja_aero_amazon()}
{faq_html(faq)}
<h2>Municipios cercanos</h2>
<div class="rejilla">{''.join(f'<a class="tile" href="{url(c["ruta_a"])}"><span class="n">{html.escape(c["n"])}</span><strong>{eur(c["cmp"]["sis"]["gas"]["ahorro"], 0)}/año</strong><small>ahorro frente a gas</small></a>' for c in cerca)}</div>
"""
        pagina(a["ruta_a"], f"¿Compensa la aerotermia en {a['n']}? Ahorro real con su clima | {NOMBRE}",
               f"En {a['n']} ({p['nombre']}) la aerotermia ahorra unos {eur(g['ahorro'], 0)} al año frente a gas y {eur(go['ahorro'], 0)} frente a gasóleo en una vivienda de 90 m², con temperaturas reales.",
               cuerpo, faq_ld(faq))


def caja_aero_amazon() -> str:
    items = [("🌡️", "Termostato inteligente", "Ahorra hasta un 10-15 % de calefacción", "termostato inteligente wifi calefaccion"),
             ("🪟", "Burletes y aislante de ventanas", "Lo más barato para perder menos calor", "burlete ventanas aislante"),
             ("♨️", "Válvulas termostáticas", "Cada habitación a su temperatura", "valvula termostatica radiador"),
             ("🌀", "Bomba de calor aire-aire", "Split con bomba de calor A+++", "aire acondicionado bomba de calor inverter a+++")]
    return ('<h2>🛒 Para gastar menos en calefacción</h2><div class="rejilla gadgets">' + "".join(
        f'<a class="gadget" href="{amazon(q)}" rel="sponsored nofollow noopener" target="_blank"><span class="i">{i}</span><strong>{t}</strong><small>{d}</small><em>Ver en Amazon →</em></a>'
        for i, t, d, q in items) + "</div>")


# --------------------------------------------------------------------------- batería para cargar en horas baratas
def bateria_dia(precios: list, perfil: list, cons_dia: float, cap: float, pot: float, ef: float = 0.9) -> float:
    """Ahorro de un día (€/día sin impuestos): carga en las horas más baratas, descarga en las más caras de tu consumo."""
    orden_caro = sorted(range(24), key=lambda h: -precios[h])
    restante, ganado, usado = cap * ef, 0.0, 0.0
    for h in orden_caro:
        if restante <= 0:
            break
        e = min(cons_dia * perfil[h], pot, restante)
        ganado += e * precios[h]
        usado += e
        restante -= e
    carga = usado / ef
    baratas = sorted(precios)
    n, coste, falta = 0, 0.0, carga
    while falta > 1e-9 and n < 24:
        e = min(pot, falta)
        coste += e * baratas[n]
        falta -= e
        n += 1
    return ganado - coste


def generar_bateria(datos: dict):
    dias = [d for d in sorted(datos) if d <= dt.datetime.now(TZ).date().isoformat()][-30:]
    serie = [[round(kwh(x), 5) for x in (datos[d][:24] + [datos[d][-1]] * (24 - len(datos[d][:24])))] for d in dias]
    perfil = [x / sum(PERFIL_BASE) for x in PERFIL_BASE]
    casos = [("🔋", "Estación portátil 2 kWh", 2, 1.0, 1000, "estacion energia portatil 2kwh lifepo4"),
             ("🏠", "Batería doméstica 5 kWh", 5, 2.5, 3500, "bateria litio 5kwh lifepo4 casa"),
             ("🏡", "Batería doméstica 10 kWh", 10, 5.0, 6000, "bateria litio 10kwh lifepo4")]
    filas = []
    for i, n, cap, pot, precio, q in casos:
        ah = sum(bateria_dia(p, perfil, 3500 / 365, cap, pot) for p in serie) / len(serie) * 365 * IMP
        filas.append((i, n, cap, pot, precio, q, ah))
    datos_js = json.dumps({"dias": dias, "precios": serie, "perfil": perfil, "imp": IMP}, separators=(",", ":"))
    tabla = "".join(f'<tr><td>{i} {n}</td><td>{eur(ah, 0)}</td><td>{eur(precio, 0)}</td><td><b>{"más de 30 años" if ah <= 0 or precio / ah > 30 else dec(precio / ah, 1) + " años"}</b></td></tr>'
                    for i, n, cap, pot, precio, q, ah in filas)
    mejor = max(filas, key=lambda f: f[6] / f[4])
    faq = [
        ("¿Compensa una batería sin placas solares?",
         f"Con los precios reales del PVPC de los últimos {len(serie)} días y una casa que gasta 3.500 kWh al año, una batería que carga en las horas baratas y se descarga en las caras ahorra entre {eur(min(f[6] for f in filas), 0)} y {eur(max(f[6] for f in filas), 0)} al año, según su tamaño. Solo tiene sentido con PVPC o con una tarifa por horas, porque con precio fijo no hay diferencia que aprovechar."),
        ("¿Qué ha cambiado en 2026?",
         "El Real Decreto 1063/2026, publicado en el BOE a finales de noviembre, crea una modalidad de autoconsumo con baterías sin paneles solares. Consulta con tu comercializadora qué condiciones aplica."),
        ("¿Qué no incluye el cálculo?",
         "El desgaste de la batería, las subvenciones ni la potencia contratada. Una batería de litio LiFePO4 suele aguantar entre 3.000 y 6.000 ciclos."),
    ]
    cuerpo = f"""
<section class="hero hero-bat"><p class="fecha">🔋 Nuevo · con precios reales de cada hora</p>
<h1>¿Compensa una batería para cargar en las horas baratas?</h1>
<p class="sub">Cargas cuando la luz está barata y la usas cuando está cara. Calculado con el PVPC real de los últimos {len(serie)} días.</p></section>
<div class="card"><table class="horas"><thead><tr><th>Batería</th><th>Ahorro al año</th><th>Precio aprox.</th><th>Se paga en</th></tr></thead><tbody>{tabla}</tbody></table>
<p class="nota">Casa de 3.500 kWh al año con PVPC. Una carga y descarga al día, 90 % de rendimiento. Precios orientativos.</p></div>
<h2>🧮 Calcula la tuya</h2>
<form class="card calc-bat" onsubmit="return false">
<div class="campos">
<label>🔌 Consumo al año (kWh)<input name="consumo" type="number" min="500" step="100" value="3500"></label>
<label>🔋 Capacidad (kWh)<input name="cap" type="number" min="0.5" max="40" step="0.5" value="{mejor[2]}"></label>
<label>⚡ Potencia (kW)<input name="pot" type="number" min="0.3" max="15" step="0.1" value="{mejor[3]}"></label>
<label>🧾 Precio de la batería (€)<input name="precio" type="number" min="100" step="50" value="{mejor[4]}"></label>
</div>
<div class="sol-res bat-res"></div>
<script id="datos-bat" type="application/json">{datos_js}</script>
</form>
<div class="card info"><span class="i">⚠️</span><p>Con tarifa de precio fijo una batería no ahorra nada si no tienes placas: todas las horas cuestan lo mismo. Mira antes si te compensa el <a href="{url('/pvpc-o-tarifa-fija/')}">PVPC o una tarifa fija</a>.</p></div>
<h2>🛒 Baterías en Amazon</h2>
<div class="lista-eco">{''.join(f'<div class="eco"><span class="i">{i}</span><div class="eco-txt"><small>{cap} kWh · {dec(pot, 1)} kW</small><strong>{n}</strong><span class="ahorro">💚 Ahorra ~{eur(ah, 0)}/año</span></div>{btn_amazon(q)}</div>' for i, n, cap, pot, precio, q, ah in filas)}</div>
<div class="decide" style="margin-top:14px">
<a class="card dec" href="{url('/placas-solares/')}"><span class="i">☀️</span><b>Mapa Solar</b><small>Placas en tu pueblo</small></a>
<a class="card dec" href="{url('/aerotermia/')}"><span class="i">❄️</span><b>Aerotermia</b><small>Con el clima de tu pueblo</small></a>
</div>
{faq_html(faq)}
"""
    pagina("/bateria-sin-placas/", f"¿Compensa una batería sin placas solares? Calculadora con precios reales del PVPC | {NOMBRE}",
           f"Cuánto ahorra una batería que carga en las horas baratas y descarga en las caras, con los precios reales del PVPC de los últimos {len(serie)} días.",
           cuerpo, faq_ld(faq))


if __name__ == "__main__":
    if "--sin-red" not in sys.argv:
        actualizar_datos()
    generar_paginas(cargar_datos())
