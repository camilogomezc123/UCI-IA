"""Fuentes con su corte y datos por confirmar del informe diario.

Reglas que vienen del diseño previo del agente (UCI Control AI en ChatGPT) y que el código
hace cumplir aquí:
- Cada dato lleva su fuente y su fecha de corte.
- Una fuente que no llegó se dice que no llegó; nunca se cuenta como cero.
- Lo que no está confirmado se lista como "por confirmar" en lugar de suponerlo.

Los pendientes institucionales son preguntas abiertas para la coordinación. No llevan cifras
institucionales: esas viven fuera del repositorio (UCI_PARAMETROS).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from . import config
from .modelos import CargoCosto, EntregaEstacion, RegistroOrbit


@dataclass(frozen=True)
class PendienteInstitucional:
    id: str
    tema: str
    pregunta: str
    confirma: str


PENDIENTES_INSTITUCIONALES: list[PendienteInstitucional] = [
    PendienteInstitucional("P01", "Capacidad por unidad", "El total es 74 camas desde diciembre de 2026 (confirmado por la coordinación). Falta cuántas tiene cada unidad, y la capacidad de meses anteriores (las fuentes daban 66 y 68).", "Coordinación médica"),
    PendienteInstitucional("P02", "Meta de estancia media", "¿La meta es 5 a 6 días o 5 a 7? La presentación y la ficha de indicadores no coinciden.", "Coordinación médica / Calidad"),
    PendienteInstitucional("P03", "Cifras financieras", "Las cifras de referencia vienen de informes previos y no se han verificado en la fuente (SIIS, Finanzas).", "Finanzas"),
    PendienteInstitucional("P04", "Periodo de productividad", "El periodo de la productividad por cargos no está confirmado: el filtro de fechas del reporte salió vacío.", "Facturación / Sistemas"),
    PendienteInstitucional("P05", "Criterio UCI en ORBIT", "El criterio UCI no aparece diligenciado en el panel: sin él, el indicador de pertinencia no se puede calcular.", "Coordinación médica / ORBIT"),
    PendienteInstitucional("P06", "Delirium (CAM)", "La mayoría de pacientes no tenía CAM visible en ORBIT: confirmar dónde se registra.", "Enfermería"),
    PendienteInstitucional("P07", "Autorización de uso de datos", "Falta la autorización institucional para que un agente procese datos clínicos reales.", "Gerencia / Jurídica / Protección de datos"),
    PendienteInstitucional("P08", "Responsables", "Faltan titular y suplente por proyecto para asignar las acciones del agente.", "Coordinación médica"),
]


def fuentes_del_dia(fecha: date, censo: list[RegistroOrbit], entregas: list[EntregaEstacion], cargos: list[CargoCosto]) -> list[dict]:
    """Una fila por fuente: cuántos registros trajo para la fecha y el corte que declara."""
    censo_dia = [r for r in censo if r.fecha == fecha]
    fechas_entrega = sorted({e.fecha for e in entregas if e.fecha})
    cargos_dia = [c for c in cargos if c.fecha == fecha]

    def fila(fuente, n, unidad, corte):
        return {"fuente": fuente, "registros": n, "unidad": unidad, "corte": corte,
                "estado": "recibida" if n else "no llegó (no es cero)"}

    return [
        fila("ORBIT, censo", len(censo_dia), "camas", fecha.isoformat() if censo_dia else None),
        fila("Entregas de turno", sum(len(e.camas) for e in entregas), f"camas en {len(entregas)} entrega(s)",
             ", ".join(f.isoformat() for f in fechas_entrega) or None),
        fila("Facturación, cargos", len(cargos_dia), "cargos", fecha.isoformat() if cargos_dia else None),
    ]


def datos_por_confirmar(fuentes: list[dict], fecha: date | None = None) -> list[str]:
    """Lo que el informe de hoy no puede afirmar, en frases para el coordinador."""
    l = []
    for f in fuentes:
        if not f["registros"]:
            l.append(f"{f['fuente']}: no llegó. Las cifras que dependen de ella quedan sin calcular, no en cero.")
    cap = config.capacidad(fecha)
    if not cap["confirmada"]:
        l.append(f"Capacidad: se usan {cap['camas']} camas, pero el número no está confirmado (P01).")
    elif not config.CAMAS_POR_UNIDAD:
        l.append(f"Capacidad por unidad: el total ({cap['camas']} camas) está confirmado, la distribución por unidad no (P01).")
    if not config.PARAMETROS_INSTITUCIONALES:
        l.append("Cifras en pesos: son ilustrativas. Las institucionales se cargan con UCI_PARAMETROS (P03).")
    return l
