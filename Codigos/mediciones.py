"""
C.A.I. - Sistema de Control de Alertas de Inundaciones
Tecnológico de Monterrey, Campus Querétaro

Ejecutar:
    pip install streamlit pandas plotly sqlalchemy pymysql
    streamlit run cai_dashboard.py

Pon los datos de tu MySQL en la sección CONEXIÓN (más abajo). Las tablas se detectan solas
por el nombre de sus columnas, así que no hace falta escribir sus nombres.
"""

import inspect
import math

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import time
import ollama

# ═════════════════════════ CONFIGURACIÓN ═════════════════════════
# CONEXIÓN A LA BASE DE DATOS (MySQL / phpMyAdmin)
DB_HOST = "localhost"        # servidor de MySQL
DB_PORT = 3306
DB_USER = "root"              # en XAMPP por defecto es root
DB_PASSWORD = ""              # en XAMPP por defecto va vacía
DB_NAME = "monitoreo_canal"   # base de datos conectada

# Con None se usan todos juntos (la línea puede hacer zigzag porque cada sensor mide un punto distinto).
SENSOR_PROFUNDIDAD = None    # columna sensor_id de la tabla de distancia
SENSOR_FLUJO = None          # columna sensor_id de la tabla de flujo
ESTACION_LLUVIA = None       # columna estacion_id de la tabla de lluvia

# Las tablas se buscan solas por sus columnas.
TABLA_PROFUNDIDAD = None     # la que tiene distancia_superficie_m
TABLA_FLUJO = None           # la que tiene caudal_m3_s
TABLA_LLUVIA = None          # la que tiene intensidad_mm_h

# Estado del canal
ALTURA_SENSOR_CM = 49.0     # del fondo de la cubeta al sensor
DESBORDE_CM = 33.0          # sensor a 33 cm del agua = ya está en el borde
UMBRAL_PELIGRO_CM = 2.0     # rojo a 2 cm del borde (sensor en 34 o menos)
MARGEN_PRECAUCION_M = 3.0   # amarillo en los 3 cm siguientes (sensor de 34 a 37)
MIN_ESCALAR_MIN = 60        # si el agua lleva este tiempo en "precaución", pasa a "peligro" (rojo)

# Flujo (m³/s) para describirlo con palabras
CAUDAL_BAJO = 5.0           # L/min (poca agua)
CAUDAL_ALTO = 15.0          # L/min (mucha agua)

ALTO_TARJETA = 470          # alto (px) de las gráficas y tarjetas de cada fila
N_FILAS = 8                 # filas de las tablas de "Últimos registros"

# Colores de estado 
ESTADOS = {
    "SEGURO": dict(icono="✔", fondo="#A8E0BC", borde="#1B7F4F", texto="#062B1A"),
    "PRECAUCIÓN": dict(icono="⚠", fondo="#FFE17A", borde="#8A6A00", texto="#3D2C00"),
    "PELIGRO": dict(icono="✖", fondo="#F7A399", borde="#B3261E", texto="#4A0F0A"),
}
ORDEN = ["SEGURO", "PRECAUCIÓN", "PELIGRO"]

# Un color distinto para cada sección
SECCIONES = {
    "nivel": dict(c="#0B1F3A", t2="#D6DEEC", t="#EEF2F8"),   # azul marino
    "flujo": dict(c="#9A4D00", t2="#FBD9A8", t="#FFF4E4"),   # naranja
    "lluvia": dict(c="#005A8D", t2="#BFDDF1", t="#E8F3FB"),  # azul cielo
}
FLUJO_FILL = "rgba(230,159,0,0.45)"
FLUJO_LINEA = "#8A5A00"
LLUVIA_BARRA = "#0072B2"
LLUVIA_BORDE = "#003A5C"

DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]

st.set_page_config(
    page_title="C.A.I. | Alertas de Inundaciones",
    page_icon="🌊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ═════════════════════════ ESTILOS ═════════════════════════
claves_css = "\n".join(
    f'.st-key-ch_{k} div[data-testid="stPlotlyChart"] {{border-top: 6px solid {v["c"]} !important;}}'
    for k, v in SECCIONES.items()
)
st.markdown(
    f"""

<style>
.stApp {{background: #000000;}}
[data-testid="stToolbar"], [data-testid="stDecoration"], footer {{visibility: hidden !important;}}
header[data-testid="stHeader"] {{background: transparent;}}
.block-container {{padding: 2.6rem 2rem 2rem !important; max-width: 1700px;}}
section[data-testid="stSidebar"] {{background: #141414;}}
section[data-testid="stSidebar"] * {{color: #FFFFFF !important;}}

.cai-logo {{font-size: 6.2rem !important; font-weight: 900 !important; color: #FFFFFF !important;
            line-height: .95 !important; letter-spacing: .01em; margin: 0 !important;}}
.cai-sub {{font-size: 1.15rem !important; color: #EDEDED !important; margin-top: .7rem !important; line-height: 1.4 !important;}}

.estado {{border: 3px solid; border-radius: 16px; padding: 16px 22px;}}
.estado .fila {{display: flex; align-items: center; gap: 18px;}}
.estado .pct {{font-size: 3rem !important; font-weight: 900 !important; line-height: 1;}}
.estado .sep {{width: 3px; height: 2.6rem; background: currentColor; opacity: .6;}}
.estado .lbl {{font-size: 2.3rem !important; font-weight: 900 !important; letter-spacing: .02em; line-height: 1;}}
.estado .barra {{height: 16px; background: #FFFFFF; border: 2px solid #111; border-radius: 10px; overflow: hidden; margin: 12px 0 10px;}}
.estado .barra > div {{height: 100%;}}
.estado .sub {{font-size: 1.02rem !important; font-weight: 600 !important; line-height: 1.45 !important;}}

.card {{background: #FFFFFF; color: #111111; border-radius: 16px; padding: 18px 22px; min-height: {ALTO_TARJETA}px;
        box-sizing: border-box; border-top: 6px solid var(--c);}}
div[data-testid="stPlotlyChart"] {{background: #FFFFFF; border-radius: 16px; overflow: hidden;}}
{claves_css}

.kicker {{font-weight: 800 !important; font-size: .85rem !important; letter-spacing: .12em; color: var(--c); text-transform: uppercase;}}
.titulo {{font-weight: 900 !important; font-size: 2rem !important; line-height: 1.1 !important; margin: .3rem 0 .7rem !important; color: #111111;}}
.desc {{font-size: 1.02rem !important; line-height: 1.5 !important; color: #1A1A1A;}}
.ahora {{margin-top: 1rem; padding: .7rem .9rem; border-radius: 10px; font-weight: 700 !important; font-size: .98rem !important;
         border: 2px solid var(--c); background: var(--t); color: #111111; line-height: 1.5 !important;}}
.chip {{display: inline-block; padding: 0 9px; border-radius: 999px; border: 2px solid; font-weight: 800; white-space: nowrap; line-height: 1.35; font-size: .85rem;}}

.tcard {{padding: 0 !important; overflow: hidden;}}
.tbar {{background: var(--c); color: #FFFFFF; font-weight: 800 !important; padding: .7rem 1rem; font-size: 1.05rem !important;}}
.tabla {{width: 100%; border-collapse: collapse; font-size: .88rem; margin: 0;}}
.tabla th {{background: var(--t2) !important; color: var(--c) !important; padding: .55rem .5rem !important; text-align: left;
            font-weight: 800 !important; white-space: nowrap; border: none !important; line-height: 1.2 !important;}}
.tabla td {{padding: .5rem .5rem !important; border: none !important; border-bottom: 1px solid #DDDDDD !important; color: #111111 !important;
            white-space: nowrap; line-height: 1.2 !important; background: #FFFFFF !important;}}
.tabla tbody tr:nth-child(even) td {{background: var(--t) !important;}}
.tabla tbody tr:first-child td {{font-weight: 800 !important;}}

.ad {{min-height: 0 !important; --c: #5B21B6; --t: #CFE6FA;}}
.ad .caja {{background: #CFE6FA; color: #0B2540; border-radius: 10px; padding: 14px 16px; margin-top: 10px;
            font-size: 1.1rem; line-height: 1.5; font-weight: 600;}}
.pie {{color: #BDBDBD; font-size: .85rem; margin-top: 1rem;}}
/* Estilo para el contenedor de la tarjeta IA */
.st-key-tarjeta_ia {{
    background: #FFFFFF;
    border-radius: 16px;
    padding: 20px 24px;
    border-top: 6px solid #5B21B6;
}}
.st-key-tarjeta_ia button {{
    background-color: #1E1B4B !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
}}
.st-key-tarjeta_ia button:hover {{
    background-color: #4C1D95 !important;
}}
.caja-ia {{
    background: #CFE6FA;
    color: #0B2540;
    border-radius: 10px;
    padding: 16px 18px;
    margin-top: 14px;
    font-size: 1.08rem;
    line-height: 1.55;
    font-weight: 600;
}}

</style>
""",
    unsafe_allow_html=True,
)


# ═════════════════════════ DATOS ═════════════════════════
def _buscar_tabla(motor, columna, forzada):
    if forzada:
        return forzada
    from sqlalchemy import text

    # Buscamos la tabla que tenga la columna indicada
    with motor.connect() as con:
        filas = con.execute(
            text("SELECT table_name FROM information_schema.columns "
                 "WHERE table_schema = :db AND column_name = :col ORDER BY table_name"),
            {"db": DB_NAME, "col": columna},
        ).fetchall()
    if not filas:
        raise LookupError(f"No encontré ninguna tabla con la columna «{columna}» en la base «{DB_NAME}».")
    return filas[0][0]

@st.cache_data(ttl=5, show_spinner=False)
def cargar_datos():
    from sqlalchemy import create_engine
    from sqlalchemy.engine import URL

    # Creamos la URL de conexión a la base de datos
    url = URL.create("mysql+pymysql", username=DB_USER, password=DB_PASSWORD,
                     host=DB_HOST, port=DB_PORT, database=DB_NAME)
    motor = create_engine(url, pool_pre_ping=True)
    t_prof = _buscar_tabla(motor, "distancia_superficie_m", TABLA_PROFUNDIDAD)
    t_flu = _buscar_tabla(motor, "caudal_m3_s", TABLA_FLUJO)
    t_llu = _buscar_tabla(motor, "intensidad_mm_h", TABLA_LLUVIA)
    from sqlalchemy import text

    # Leemos los datos de la tabla indicada, con la columna de filtro opcional
    def leer(columnas, tabla, col_id, valor):
        sql = f"SELECT {columnas}, registrado_en FROM `{tabla}`"
        params = {}
        if valor:
            sql += f" WHERE `{col_id}` = :v"
            params["v"] = valor
        return pd.read_sql(text(sql + " ORDER BY registrado_en"), motor, params=params)

    prof = leer("distancia_superficie_m", t_prof, "sensor_id", SENSOR_PROFUNDIDAD)
    flu = leer("caudal_m3_s, velocidad_m_s", t_flu, "sensor_id", SENSOR_FLUJO)
    llu = leer("lluvia_mm, intensidad_mm_h", t_llu, "estacion_id", ESTACION_LLUVIA)
    for df in (prof, flu, llu):
        df["registrado_en"] = pd.to_datetime(df["registrado_en"])
        for col in df.columns:
            if col != "registrado_en":
                df[col] = pd.to_numeric(df[col], errors="coerce")
    return (prof.dropna().reset_index(drop=True), flu.dropna().reset_index(drop=True),
            llu.dropna().reset_index(drop=True), f"base de datos «{DB_NAME}»")

# Función para cargar o detener la carga de datos
def cargar_o_detener():
    if not DB_NAME:
        st.error("Falta el nombre de la base de datos. Abre cai_dashboard.py y escribe DB_NAME "
                 "(es el nombre que aparece a la izquierda en phpMyAdmin).")
        st.stop()
    try:
        datos = cargar_datos()
    except Exception as err:
        st.error(f"No pude leer tu base de datos: {err}")
        st.info("Revisa DB_HOST, DB_PORT, DB_USER, DB_PASSWORD y DB_NAME al inicio del archivo, "
                "y que MySQL esté encendido (en XAMPP, el botón Start de MySQL).")
        st.stop()
    if any(len(d) == 0 for d in datos[:3]):
        st.warning("Alguna de las tres tablas todavía no tiene registros.")
        st.stop()
    return datos

# ═════════════════════════ LÓGICA ═════════════════════════
def estado_base(distancia, umbral):
    """Distancia = espacio libre entre el agua y el borde del canal."""
    if distancia < umbral:
        return "PELIGRO"
    if distancia < umbral + MARGEN_PRECAUCION_M:
        return "PRECAUCIÓN"
    return "SEGURO"

def calcular_estados(df):
    """Estado de cada lectura. Si el agua lleva mucho tiempo alta (precaución), sube a PELIGRO."""
    estados, inicio_riesgo = [], None
    limite = pd.Timedelta(minutes=MIN_ESCALAR_MIN)
    for t, d, u in zip(df.registrado_en, df.distancia_superficie_m, df.umbral_alerta_m):
        base = estado_base(d, u)
        if base == "SEGURO":
            inicio_riesgo = None
        else:
            inicio_riesgo = inicio_riesgo or t
            if base == "PRECAUCIÓN" and (t - inicio_riesgo) >= limite:
                base = "PELIGRO"
        estados.append(base)
    return estados

# Función para clasificar la intensidad de la lluvia
def clasificar_lluvia(i):
    if i <= 2.5:
        return "débil"
    if i <= 7.6:
        return "moderada"
    if i <= 50:
        return "fuerte"
    return "muy fuerte"

# Función para describir el flujo de agua
def describir_flujo(c):
    if c < CAUDAL_BAJO:
        return "sale poca agua"
    if c < CAUDAL_ALTO:
        return "sale una cantidad normal de agua"
    return "sale mucha agua"

# Función para formatear la duración
def fmt_dur(td):
    m = int(td.total_seconds() // 60)
    if m < 1:
        return "menos de 1 min"
    d, resto = divmod(m, 1440)
    h, mi = divmod(resto, 60)
    partes = []
    if d:
        partes.append(f"{d} d")
    if h:
        partes.append(f"{h} h")
    if mi and not d:
        partes.append(f"{mi} min")
    return " ".join(partes)

# Función para crear un chip de estado
def chip(estado):
    e = ESTADOS[estado]
    return (f'<span class="chip" style="background:{e["fondo"]};color:{e["texto"]};border-color:{e["borde"]}">'
            f'{e["icono"]} {estado.capitalize()}</span>')

def resumir(df, modo, **aggs):
    """Lecturas: cada registro tal cual (últimas 24 h). Hora: agrupa por hora (24 h). Día: agrupa por día (7 días)."""
    # La fecha final es la más reciente de los datos, y la inicial depende del modo
    fin = df.registrado_en.max()
    if modo == "Lecturas":
        ini_v = fin - pd.Timedelta(hours=24)
        d = df[df.registrado_en >= ini_v]
        dif = d.registrado_en.diff().dropna()
        ancho = dif.median() if len(dif) and dif.median() > pd.Timedelta(0) else pd.Timedelta(minutes=15)
        clave = d.registrado_en
    # Si el modo es "Hora", agrupamos por hora y tomamos el máximo de cada hora. Si es "Día", agrupamos por día y tomamos el máximo de cada día.
    elif modo == "Hora":
        ini_v = fin.floor("60min") - pd.Timedelta(hours=23)
        d = df[df.registrado_en >= ini_v]
        ancho = pd.Timedelta(hours=1)
        clave = d.registrado_en.dt.floor("60min")
    # Si no hay datos en la última hora, agregamos un registro con NaN para que la gráfica llegue hasta el final
    else:
        ini_v = fin.normalize() - pd.Timedelta(days=6)
        d = df[df.registrado_en >= ini_v]
        ancho = pd.Timedelta(days=1)
        clave = d.registrado_en.dt.floor("D")
    g = d.groupby(clave).agg(**aggs)
    g.index.name = "momento"
    g = g.reset_index()
    # La gráfica se ajusta a los datos que existen
    return g, max(ini_v, g.momento.min()), g.momento.max(), ancho

# Funciones para crear etiquetas de tiempo en las gráficas y tablas
def etiqueta_corta(ts, modo, primero=False):
    if modo == "Día":
        return f"{DIAS[ts.weekday()]}<br>{ts:%d/%m}"
    txt = f"{ts:%H:%M}"
    return txt + f"<br>{ts:%d/%m}" if (primero or ts.hour == 0) else txt

# Función para crear etiquetas de tiempo en las tablas
def etiqueta_tabla(ts, modo):
    return f"{DIAS[ts.weekday()]} {ts:%d/%m}" if modo == "Día" else f"{ts:%d/%m %H:%M}"

# Función para crear etiquetas de tiempo en las gráficas y tablas
def estilo_figura(fig, titulo, ini, fin_b, ancho, modo, con_leyenda=False):
    if modo == "Día":
        tv = pd.date_range(ini, fin_b, freq="D")
    # Si el modo es "Hora", agrupamos por hora y tomamos el máximo de cada hora. Si es "Día", agrupamos por día y tomamos el máximo de cada día.
    else:
        horas = max((fin_b - ini) / pd.Timedelta(hours=1), 1)
        paso_h = max(1, math.ceil(horas / 8))
        tv = pd.date_range(ini.ceil("60min"), fin_b, freq=f"{paso_h * 60}min")
        if len(tv) == 0:
            tv = pd.DatetimeIndex([ini])
    tt = [etiqueta_corta(t, modo, i == 0) for i, t in enumerate(tv)]
    fig.update_layout(
        height=ALTO_TARJETA, margin=dict(l=24, r=24, t=96 if con_leyenda else 62, b=20),
        font=dict(size=14, color="#111111"),
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        title=dict(text=f"<b>{titulo}</b>", x=0.0, xanchor="left", y=0.97, yanchor="top", font=dict(size=17), pad=dict(l=22, t=6)),
        hovermode="x unified", hoverlabel=dict(bgcolor="#FFFFFF", font=dict(color="#111111", size=14)),
        showlegend=con_leyenda,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, font=dict(size=14)),
    )
    fig.update_xaxes(
        tickvals=list(tv.to_pydatetime()), ticktext=tt, tickfont=dict(size=13),
        range=[(ini - ancho / 2).to_pydatetime(), (fin_b + ancho / 2).to_pydatetime()],
        showgrid=False, linecolor="#222222", linewidth=2, automargin=True,
    )
    fig.update_yaxes(gridcolor="#DDDDDD", linecolor="#222222", linewidth=2, zeroline=False,
                     tickfont=dict(size=13), automargin=True)
    return fig

# Función para mostrar la figura en Streamlit
_USA_WIDTH = "width" in inspect.signature(st.plotly_chart).parameters
# 
def mostrar(fig, clave):
    cfg = {"displayModeBar": False}
    with st.container(key=f"ch_{clave}"):
        if _USA_WIDTH:
            st.plotly_chart(fig, width="stretch", config=cfg, theme=None, key=f"g_{clave}")
        else:
            st.plotly_chart(fig, use_container_width=True, config=cfg, theme=None, key=f"g_{clave}")

# Función para crear una tabla HTML
def tabla_html(clave, columnas, filas):
    s = SECCIONES[clave]
    cab = "".join(f"<th>{c}</th>" for c in columnas)
    cuerpo = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in f) + "</tr>" for f in filas)
    return (f'<div class="card tcard" style="--c:{s["c"]};--t2:{s["t2"]};--t:{s["t"]}">'
            f'<div class="tbar">Últimos registros</div>'
            f'<table class="tabla"><thead><tr>{cab}</tr></thead><tbody>{cuerpo}</tbody></table></div>')

# Función para crear una tarjeta de texto HTML
def tarjeta_texto(clave, kicker, titulo, descripcion, ahora_html):
    s = SECCIONES[clave]
    return (f'<div class="card" style="--c:{s["c"]};--t:{s["t"]}"><div class="kicker">{kicker}</div>'
            f'<div class="titulo">{titulo}</div><div class="desc">{descripcion}</div>'
            f'<div class="ahora">{ahora_html}</div></div>')

# ═════════════════════════ BARRA LATERAL ═════════════════════════
with st.sidebar:
    st.markdown("### Cambiar vista")
    modo = st.radio(
        "Ver gráficas y tablas por",
        ["Lecturas", "Hora", "Día"],
        captions=["Cada lectura de los sensores, últimas 24 horas",
                  "Lo más alto de cada hora, últimas 24 horas",
                  "Resumen de cada día, últimos 7 días"],
        index=0,
    )

# ═════════════════════════ CARGA Y CÁLCULOS ═════════════════════════
# Cargamos los datos de la base de datos y calculamos los estados
prof, flu, llu, origen = cargar_o_detener()
prof["distancia_superficie_m"] = prof["distancia_superficie_m"] - DESBORDE_CM
prof["altura_bordo_m"] = ALTURA_SENSOR_CM - DESBORDE_CM
prof["umbral_alerta_m"] = UMBRAL_PELIGRO_CM

# Calculamos el nivel del agua y el estado de cada lectura
bordo = float(prof.altura_bordo_m.iloc[-1])
umbral = float(prof.umbral_alerta_m.iloc[-1])
prof["nivel_agua_m"] = prof.altura_bordo_m - prof.distancia_superficie_m
prof["estado"] = calcular_estados(prof)
prof["rank"] = prof.estado.map(ORDEN.index)

# Calculamos el estado actual y el riesgo
ult_p, ult_f, ult_l = prof.iloc[-1], flu.iloc[-1], llu.iloc[-1]
estado_ahora = ult_p.estado
base_ahora = estado_base(ult_p.distancia_superficie_m, umbral)
riesgo = max(0, min(100, (UMBRAL_PELIGRO_CM + MARGEN_PRECAUCION_M - ult_p.distancia_superficie_m) / (UMBRAL_PELIGRO_CM + MARGEN_PRECAUCION_M) * 100))

# Cuánto lleva en el estado actual
i = len(prof) - 1
while i > 0 and prof.estado.iloc[i - 1] == estado_ahora:
    i -= 1
desde = prof.registrado_en.iloc[i]
duracion = prof.registrado_en.iloc[-1] - desde
if duracion.total_seconds() < 60:
    txt_duracion = "Acaba de cambiar a este estado"
else:
    cuando = f"{desde:%H:%M}" if desde.date() == ult_p.registrado_en.date() else f"{desde:%d/%m %H:%M}"
    txt_duracion = f"Lleva {fmt_dur(duracion)}{'+' if i == 0 else ''} en este estado (desde {cuando})"

# ═════════════════════════ ENCABEZADO + ESTADO ═════════════════════════
col_logo, col_estado = st.columns([1.15, 2.85], gap="large", vertical_alignment="center")
with col_logo:
    st.markdown('<div class="cai-logo">C.A.I.</div>'
                '<div class="cai-sub">Sistema de Control de Alertas de Inundaciones para '
                'el Tecnológico de Monterrey Campus Querétaro</div>', unsafe_allow_html=True)

with col_estado:
    e = ESTADOS[estado_ahora]
    mensajes = {
        "SEGURO": "Todo en orden: el agua está lejos del borde del canal.",
        "PRECAUCIÓN": "El agua se acerca al borde del canal. Mantente atento.",
        "PELIGRO": "El agua está muy cerca de desbordarse. Actúa según el protocolo.",
    }
    extra = ""
    if estado_ahora == "PELIGRO" and base_ahora == "PRECAUCIÓN":
        extra = f"<br>⚠ Pasó a PELIGRO porque el agua lleva más de {MIN_ESCALAR_MIN} min alta."
    if ult_p.distancia_superficie_m <= 0:
        mensajes["PELIGRO"] = "🚨 ¡YA SE DESBORDÓ! El agua llegó al borde del canal. Actúa según el protocolo."
    atraso = pd.Timestamp.now() - ult_p.registrado_en
    if atraso > pd.Timedelta(minutes=2):
        extra += f"<br>⚠ Sin lecturas nuevas desde hace {fmt_dur(atraso)}. Revisa el sensor."
    st.markdown(
        f'<div class="estado" role="status" aria-live="polite" '
        f'style="background:{e["fondo"]};border-color:{e["borde"]};color:{e["texto"]}">'
        f'<div class="fila"><span class="pct">{riesgo:.0f}% <span style="font-size:1.4rem">riesgo</span></span><span class="sep"></span>'
        f'<span class="lbl">{e["icono"]} {estado_ahora}</span></div>'
        f'<div class="barra" role="progressbar" aria-valuenow="{riesgo:.0f}" aria-valuemin="0" aria-valuemax="100" '
        f'aria-label="Nivel de riesgo"><div style="width:{riesgo:.0f}%;background:{e["borde"]}"></div></div>'
        f'<div class="sub">{mensajes[estado_ahora]} {txt_duracion}. Última lectura: {ult_p.registrado_en:%d/%m %H:%M}.{extra}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

st.write("")
ETIQ = "Día" if modo == "Día" else "Hora"
ANCHOS = [5.0, 3.9, 3.4]

# ───────── 1. NIVEL DEL AGUA ─────────
g, ini, fin_b, ancho = resumir(
    prof, modo,
    nivel=("nivel_agua_m", "max"), libre=("distancia_superficie_m", "min"), rank=("rank", "max"),
)
g["estado"] = g["rank"].map(lambda r: ORDEN[int(r)])
ancho_ms = ancho.total_seconds() * 1000

# Creamos la figura de nivel del agua con barras de color según el estado y una línea para el nivel
fig = go.Figure()
for est in ORDEN:
    cfg = ESTADOS[est]
    fig.add_trace(go.Bar(
        x=g.momento, y=[bordo if s == est else None for s in g.estado], width=ancho_ms,
        name=est.capitalize(), hoverinfo="skip",
        marker=dict(color=cfg["fondo"], line=dict(width=0)),
    ))

# Agregamos la línea de nivel del agua con puntos y hover personalizado
fig.add_trace(go.Scatter(
    x=g.momento, y=g.nivel, name="Nivel del agua", mode="lines+markers", showlegend=False,
    line=dict(color="#0B1F3A", width=4),
    marker=dict(size=9, color="#0B1F3A", line=dict(color="#FFFFFF", width=2)),
    customdata=g.libre,
    hovertemplate="Agua a %{y:.2f} cm · quedan %{customdata:.2f} cm libres<extra></extra>",
))

# Icono al inicio de cada tramo de color (para quien no distingue colores)
ini_seg = 0
for k in range(1, len(g) + 1):
    if k == len(g) or g.estado.iloc[k] != g.estado.iloc[ini_seg]:
        centro = g.momento.iloc[ini_seg] + (g.momento.iloc[k - 1] - g.momento.iloc[ini_seg]) / 2
        ce = ESTADOS[g.estado.iloc[ini_seg]]
        fig.add_annotation(x=centro, y=bordo, yanchor="top", yshift=-6, text=f"<b>{ce['icono']}</b>",
                           showarrow=False, font=dict(size=16, color=ce["texto"]))
        ini_seg = k
fig.add_hline(y=bordo - umbral, line=dict(color="#111111", width=2, dash="dash"))
fig.add_annotation(xref="paper", x=0.01, y=bordo - umbral, yanchor="bottom", xanchor="left", showarrow=False,
                   text="<b>Nivel de alerta</b>", font=dict(size=12, color="#111111"),
                   bgcolor="rgba(255,255,255,0.85)")
fig.update_layout(barmode="overlay", bargap=0)
estilo_figura(fig, "Altura del agua en el canal (centímetros)", ini, fin_b, ancho, modo, con_leyenda=True)
fig.update_yaxes(range=[0, bordo], dtick=2, tickformat=".0f")

filas = [[etiqueta_tabla(r.momento, modo), f"{r.nivel:.2f}", chip(r.estado)]
         for _, r in g.tail(N_FILAS).iloc[::-1].iterrows()]
c1, c2, c3 = st.columns(ANCHOS, gap="medium")
with c1:
    mostrar(fig, "nivel")
with c2:
    st.markdown(tabla_html("nivel", [ETIQ, "Nivel (cm)", "Estado"], filas), unsafe_allow_html=True)
with c3:
    txt_corto = txt_duracion.replace(" en este estado", "")
    ahora = (f"{chip(estado_ahora)} {txt_corto}.<br>"
            f"El agua está a {ult_p.distancia_superficie_m:.2f} cm del borde.")
    st.markdown(tarjeta_texto(
        "nivel", "Nivel del agua", "Qué tan lleno está el canal",
        "Muestra qué tan lleno está el canal: si la línea sube, hay más agua. El fondo es verde cuando todo está "
        "bien, amarillo cuando el agua está alta y rojo cuando es peligroso. Si el agua se queda alta mucho "
        "tiempo, también pasa a rojo.",
        ahora), unsafe_allow_html=True)

st.write("")

# ───────── 2. FLUJO DEL AGUA ─────────
# Resumimos el flujo por el modo seleccionado, calculando la media de caudal y velocidad
g, ini, fin_b, ancho = resumir(flu, modo, caudal=("caudal_m3_s", "mean"), vel=("velocidad_m_s", "mean"))
fig = go.Figure(go.Scatter(
    x=g.momento, y=g.caudal, name="Agua que sale", mode="lines+markers", fill="tozeroy",
    fillcolor=FLUJO_FILL, line=dict(color=FLUJO_LINEA, width=3),
    marker=dict(size=8, color=FLUJO_LINEA, symbol="diamond", line=dict(color="#FFFFFF", width=1.5)),
    customdata=g.vel,
    hovertemplate="%{y:.1f} L/min · velocidad %{customdata:.2f} m/s<extra></extra>",
))
estilo_figura(fig, "Agua que sale del canal (L/min)", ini, fin_b, ancho, modo)
fig.update_yaxes(rangemode="tozero")

# Creamos las filas de la tabla con la etiqueta de tiempo, el caudal y la velocidad
filas = [[etiqueta_tabla(r.momento, modo), f"{r.caudal:.1f}", f"{r.vel:.2f}"]
         for _, r in g.tail(N_FILAS).iloc[::-1].iterrows()]
c1, c2, c3 = st.columns(ANCHOS, gap="medium")
with c1:
    mostrar(fig, "flujo")
with c2:
    st.markdown(tabla_html("flujo", [ETIQ, "Sale (L/min)", "Veloc. (m/s)"], filas), unsafe_allow_html=True)
with c3:
    ahora = f"Ahora {describir_flujo(ult_f.caudal_m3_s)}: {ult_f.caudal_m3_s:.1f} L/min."
    if estado_ahora != "SEGURO" and ult_f.caudal_m3_s < CAUDAL_BAJO:
        ahora += "<br>⚠ Posible taponamiento: el agua está alta pero casi no sale."
    st.markdown(tarjeta_texto(
        "flujo", "Flujo del agua", "Cuánta agua está saliendo",
        "Muestra cuánta agua está logrando salir del canal en cada momento. Si el nivel del canal sube pero el "
        "flujo baja, el agua se está quedando atorada y puede haber un taponamiento.",
        ahora), unsafe_allow_html=True)

st.write("")

# ───────── 3. PRECIPITACIÓN ─────────
# Resumimos la lluvia por el modo seleccionado, calculando la suma de milímetros y la máxima intensidad
g, ini, fin_b, ancho = resumir(llu, modo, mm=("lluvia_mm", "sum"), inten=("intensidad_mm_h", "max"))
fig = go.Figure(go.Bar(
    x=g.momento, y=g.inten, width=ancho.total_seconds() * 1000 * 0.75, name="Fuerza de la lluvia",
    marker=dict(color=LLUVIA_BARRA, line=dict(color=LLUVIA_BORDE, width=1.5)),
    customdata=g.mm,
    hovertemplate="Lluvia %{y:.1f} mm/h · cayeron %{customdata:.1f} mm<extra></extra>",
))
estilo_figura(fig, "Fuerza de la lluvia (milímetros por hora)", ini, fin_b, ancho, modo)
fig.update_yaxes(rangemode="tozero")

# Creamos las filas de la tabla con la etiqueta de tiempo, la cantidad de lluvia y la intensidad clasificada
filas = [[etiqueta_tabla(r.momento, modo), f"{r.mm:.1f}", f"{r.inten:.1f} · {clasificar_lluvia(r.inten)}"]
         for _, r in g.tail(N_FILAS).iloc[::-1].iterrows()]
c1, c2, c3 = st.columns(ANCHOS, gap="medium")
with c1:
    mostrar(fig, "lluvia")
with c2:
    st.markdown(tabla_html("lluvia", [ETIQ, "Lluvia (mm)", "Fuerza (mm/h)"], filas), unsafe_allow_html=True)
with c3:
    cls = clasificar_lluvia(ult_l.intensidad_mm_h)
    aviso = ("El canal podría subir en los próximos minutos." if cls in ("fuerte", "muy fuerte")
             else "Por ahora la lluvia no es fuerte.")
    st.markdown(tarjeta_texto(
        "lluvia", "Precipitación", "Qué tanto está lloviendo",
        "Muestra qué tan fuerte está lloviendo. Las barras altas avisan que el nivel del canal subirá en los "
        "próximos minutos.",
        f"Ahora llueve {cls} ({ult_l.intensidad_mm_h:.1f} mm/h).<br>{aviso}"), unsafe_allow_html=True)


# ═════════════════════════ ASISTENTE DE RECOMENDACIONES (C.A.I.) ═════════════════════════
MODELO = "llama3.2"

# Prompt del sistema
BASE_SYSTEM_PROMPT = """
Eres C.A.I. Asistente, un copiloto técnico integrado en el Sistema de Control de Alertas de Inundaciones
del Tecnológico de Monterrey, Campus Querétaro.

Reglas de comportamiento:
- Responde siempre en español, de forma clara, directa y con recomendaciones accionables.
- Basa tus recomendaciones estrictamente en los datos en tiempo real del canal proporcionados abajo.
- Si detectas nivel alto con flujo bajo, advierte sobre posible taponamiento.
- Si la lluvia es fuerte o muy fuerte, recomienda vigilancia preventiva.
"""

# Inicializamos la variable de sesión para almacenar la respuesta del asistente
if "respuesta_cai" not in st.session_state:
    st.session_state.respuesta_cai = "Selecciona una de las opciones de arriba para obtener un análisis y recomendación en tiempo real."

# Función para construir el contexto del asistente con los datos actuales del canal
def construir_contexto_cai() -> str:
    return (
        "\n--- DATOS EN VIVO DEL CANAL ---\n"
        f"- Estado general: {estado_ahora} (margen de seguridad: {margen:.0f}%)\n"
        f"- Tiempo en estado actual: {txt_duracion}\n"
        f"- Distancia libre al borde: {ult_p.distancia_superficie_m:.2f} cm "
        f"(nivel de agua: {ult_p.nivel_agua_m:.2f} cm, umbral de alerta: {umbral:.2f} cm, borde: {bordo:.2f} cm)\n"
        f"- Flujo actual: {ult_f.caudal_m3_s:.1f} L/min ({describir_flujo(ult_f.caudal_m3_s)}), "
        f"velocidad: {ult_f.velocidad_m_s:.2f} m/s\n"
        f"- Lluvia actual: {ult_l.intensidad_mm_h:.1f} mm/h "
        f"({clasificar_lluvia(ult_l.intensidad_mm_h)}), acumulado: {ult_l.lluvia_mm:.1f} mm\n"
        f"- Última lectura registrada: {ult_p.registrado_en:%d/%m/%Y %H:%M}\n"
    )

# Función para consultar al modelo de lenguaje Ollama con la pregunta del usuario y el contexto actual
def consultar_ollama(pregunta: str) -> str:
    system_dinamico = BASE_SYSTEM_PROMPT + construir_contexto_cai()
    respuesta = ollama.chat(
        model=MODELO,
        messages=[
            {"role": "system", "content": system_dinamico},
            {"role": "user", "content": pregunta},
        ],
    )
    return respuesta["message"]["content"]

# ───────── TARJETA CON LOS 3 BOTONES Y RESPUESTA ─────────
st.write("")
with st.container(key="tarjeta_ia"):
    st.markdown(
        '<div class="kicker" style="color:#5B21B6; font-size:1.1rem; margin-bottom:12px;">'
        '🤖 Asistente de Recomendaciones (C.A.I.)</div>',
        unsafe_allow_html=True,
    )

    prompts_rapidos = [
        "¿Cuál es el estado actual del canal y qué recomiendas hacer?",
        "¿Hay riesgo de taponamiento con el flujo actual?",
        "Evalúa el riesgo según la lluvia y el nivel del agua.",
    ]

    cols_sug = st.columns(len(prompts_rapidos), gap="medium")
    for idx, texto_sug in enumerate(prompts_rapidos):
        with cols_sug[idx]:
            if st.button(texto_sug, key=f"sug_{idx}", use_container_width=True):
                with st.spinner("Analizando datos del canal..."):
                    try:
                        st.session_state.respuesta_cai = consultar_ollama(texto_sug)
                    except Exception as e:
                        st.session_state.respuesta_cai = (
                            f"⚠️ No pude conectar con Ollama ({MODELO}). "
                            f"Verifica que Ollama esté abierto. Detalle: {e}"
                        )

    respuesta_html = st.session_state.respuesta_cai.replace("\n", "<br>")
    st.markdown(f'<div class="caja-ia">{respuesta_html}</div>', unsafe_allow_html=True)

# Pie de página con la fuente de los datos y la vista seleccionada
vista = {"Lecturas": "de cada lectura (últimas 24 h)", "Hora": "por hora (últimas 24 h)", "Día": "por día (últimos 7 días)"}[modo]
st.markdown(f'<div class="pie">Fuente: {origen} · Vista {vista} · Se actualiza cada 5 segundos.</div>', unsafe_allow_html=True)

# Esperamos 5 segundos antes de volver a ejecutar
time.sleep(5)
st.rerun()