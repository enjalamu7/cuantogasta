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
    nav = [("/", "⚡", "Hoy"), ("/pvpc-o-tarifa-fija/", "⚖️", "¿PVPC o fija?"), ("/cuanto-consume/", "🔌", "Aparatos"),
           ("/comparar/", "🆚", "Comparar"),
           ("/electrodomesticos-que-menos-gastan/", "🏆", "Los que menos gastan"),
           ("/que-calefaccion-gasta-menos/", "🔥", "Calefacción")]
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
<link rel="stylesheet" href="{url('/static/estilo.css')}?v=18">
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
<script src="{url('/static/app.js')}?v=18" defer></script>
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
    generar_comparativas(precio_ref)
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



if __name__ == "__main__":
    if "--sin-red" not in sys.argv:
        actualizar_datos()
    generar_paginas(cargar_datos())
