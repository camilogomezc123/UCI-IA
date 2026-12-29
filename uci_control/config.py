"""Parámetros del agente.

Las cifras financieras de este archivo son ILUSTRATIVAS y redondeadas. Las de la institución
viven fuera del repositorio, en un JSON cuya ruta se da en la variable de entorno
UCI_PARAMETROS (las claves son los mismos nombres de este módulo). Las variables de entorno
UCI_COSTO_DIA, UCI_TARIFA_CAMA y UCI_CONTRIBUCION_DIA también sirven para esos tres valores.
"""

import json
import os

# Modelo de Claude que usa el orquestador.
MODELO_CLAUDE = os.environ.get("UCI_MODELO_CLAUDE", "claude-opus-5-5")

# Cifras financieras de referencia por día-cama de la unidad, en pesos (ilustrativas).
COSTO_DIA_UCI = float(os.environ.get("UCI_COSTO_DIA", 2_000_000))
TARIFA_CAMA_UCI = float(os.environ.get("UCI_TARIFA_CAMA", 1_200_000))
CONTRIBUCION_DIA_UCI = float(os.environ.get("UCI_CONTRIBUCION_DIA", 1_700_000))

# Umbrales de las reglas de conciliación.
DIAS_DISPOSITIVO_REVISAR = 7
DIAS_DISPOSITIVO_CRITICO = 30
HORAS_PENDIENTE_MAX = 72
HORAS_AUTORIZACION_MAX = 24
DIAS_TOLERANCIA_FECHA_INGRESO = 1

# Conceptos de facturación que cuentan como cargo de estancia.
PALABRAS_CARGO_ESTANCIA = ("ESTANCIA", "DERECHO DE CAMA", "DIA CAMA", "DÍA CAMA")
PALABRAS_ESTANCIA_UCI = ("UCI", "CUIDADO INTENSIVO", "INTENSIVA")

# Valor facturado por día-cama según agrupador diagnóstico (ilustrativo). Se usa para estimar
# el valor en juego de cada día de estancia según el diagnóstico principal. Los valores
# reales salen del libro de costo medio de la UCI y se cargan desde UCI_PARAMETROS.
VALOR_DIA_POR_AGRUPADOR = {
    "CARDIOVASCULAR": 2_000_000, "ONCO-HEMATO": 3_000_000, "RESPIRATORIO": 3_000_000,
    "INFECCIOSO": 3_500_000, "GASTRO": 2_700_000, "METABOLICO": 2_400_000, "TRAUMA": 2_800_000,
    "RENAL": 2_400_000, "OBSTETRICO": 1_500_000, "MUSCULOESQUELETICO": 2_800_000,
    "MENTAL": 2_500_000, "PIEL": 2_600_000, "CONGENITO": 1_300_000, "NEUROLOGICO": 3_400_000,
    "OTROS": 2_600_000,
}
VALOR_DIA_UCI_PROMEDIO = 2_500_000
VALOR_EPISODIO_PROMEDIO = 16_000_000
ESTANCIA_MEDIA_UCI = 6.0

# Umbrales del motor de sugerencias.
DIAS_ANTIBIOTICO_REVISAR = 7
DIAS_VMI_TRAQUEOSTOMIA = 10
DIAS_ESTANCIA_PROLONGADA = 14

# Gestión de camas (ilustrativos; los reales por UCI_PARAMETROS).
# Capacidad por vigencia. Antes de la primera vigencia se usa CAMAS_UCI_TOTAL: 66 camas,
# confirmadas por la coordinación para antes de diciembre de 2026 (sin reparto por unidad).
# Las fechas anteriores a una vigencia no se recalculan con ella. Ver docs/BASE_CONOCIMIENTO.md (P01).
CAMAS_UCI_TOTAL = 66
CAPACIDAD_CONFIRMADA = True
FUENTE_CAPACIDAD = "Coordinación médica, 29/12/2026: 66 camas antes de diciembre de 2026"
CAPACIDAD_VIGENCIAS: list = [
    {"desde": "2026-12-01", "camas": 74, "confirmada": True,
     "fuente": "Coordinación médica, 29/12/2026: 74 camas desde diciembre de 2026",
     "por_unidad": {"TORRE B": 20, "GENERAL": 11, "TORRE C": 8, "NEUROVASCULAR": 8,
                    "QUIRURGICA": 8, "CARDIOVASCULAR": 7, "RESPIRATORIA": 6, "UCIN": 6}},
]
# Camas por unidad para fechas sin vigencia que las traiga. Vacío = sin dato (no se valida por unidad).
CAMAS_POR_UNIDAD: dict = {}
SOLICITUDES_CAMA_DIA = 14.0  # demanda media diaria de solicitudes de cama UCI
PROPORCION_SOLICITUDES_ADMITIBLES = 0.7  # parte de las solicitudes que termina en ingreso si hay cama
DIAS_PACIENTE_ESTANCADO = 7  # "stranded" (NHS)
DIAS_PACIENTE_MUY_ESTANCADO = 21  # "super-stranded" (NHS)
SWIFT_UMBRAL_ALTO = 15  # riesgo alto de reingreso a UCI; ajustar con datos locales
HORA_LIMITE_EGRESO = 16  # egresos después de esta hora se asocian a más mortalidad y reingreso
# Lista diaria de egresos y traslados pendientes (camas/lista_egresos.py).
DIAS_LISTA_EGRESOS = 5  # entra a la lista quien lleve más de estos días en UCI
# Días para resolver cada causa de demora, contados desde el primer día en que aparece. Son una
# propuesta para el comité de camas, no un acuerdo institucional: ajustar por UCI_PARAMETROS.
PLAZOS_PROPUESTOS = True
PLAZO_DIAS_BARRERA = {"B00": 0, "B01": 1, "B02": 1, "B03": 2, "B04": 1, "B05": 1, "B06": 2, "B07": 1, "B08": 1}
PLAZO_DIAS_REVISION_ESTANCIA = 0  # paciente de estancia larga sin traslado pendiente: revisar en la ronda del día


def capacidad(fecha=None) -> dict:
    """Camas habilitadas vigentes en `fecha`: {"camas", "confirmada", "fuente", "desde"}."""
    from datetime import date

    vigente = {"camas": CAMAS_UCI_TOTAL, "confirmada": CAPACIDAD_CONFIRMADA, "fuente": FUENTE_CAPACIDAD,
               "desde": None, "por_unidad": dict(CAMAS_POR_UNIDAD or {})}
    if fecha is None:
        fecha = date.today()
    for v in sorted(CAPACIDAD_VIGENCIAS, key=lambda v: v["desde"]):
        if date.fromisoformat(v["desde"]) <= fecha:
            vigente = {"camas": int(v["camas"]), "confirmada": bool(v.get("confirmada")),
                       "fuente": v.get("fuente", ""), "desde": v["desde"],
                       "por_unidad": dict(v.get("por_unidad") or CAMAS_POR_UNIDAD or {})}
    return vigente


# Verdadero cuando las cifras salen del JSON institucional y no de los valores ilustrativos.
PARAMETROS_INSTITUCIONALES = False


def _cargar_parametros() -> None:
    global PARAMETROS_INSTITUCIONALES
    ruta = os.environ.get("UCI_PARAMETROS")
    if not ruta:
        return
    with open(ruta, encoding="utf-8") as f:
        valores = json.load(f)
    for nombre, valor in valores.items():
        if nombre.isupper() and nombre in globals():
            globals()[nombre] = valor
    PARAMETROS_INSTITUCIONALES = True


_cargar_parametros()
