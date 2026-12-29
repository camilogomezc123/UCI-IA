"""Coherencia del censo antes de calcular indicadores (regla R18).

Un censo incoherente, por ejemplo 22 pacientes en una unidad de 20 camas o la misma cama dos
veces, no se corrige ni se promedia: se señala y la ocupación del día queda sin calcular hasta
que alguien lo revise en ORBIT. Si la capacidad no está confirmada, superarla es un aviso para
confirmar la capacidad, no un error del censo.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

from . import config
from .modelos import Categoria, Discrepancia, RegistroOrbit, Severidad


def _norm(unidad: str) -> str:
    return " ".join((unidad or "").upper().split())


def revisar_censo(censo: list[RegistroOrbit], fecha: date) -> list[Discrepancia]:
    del_dia = [r for r in censo if r.fecha == fecha and r.cama]
    hallazgos: list[Discrepancia] = []

    for cama, n in sorted(Counter(r.cama for r in del_dia).items()):
        if n > 1:
            hallazgos.append(Discrepancia(
                regla="R18", titulo="Cama repetida en el censo", severidad=Severidad.CRITICA,
                categoria=Categoria.DATOS, cama=cama, fuentes=["orbit"],
                detalle=f"La cama aparece {n} veces en el censo de ORBIT del {fecha:%d/%m}. Solo se usó la última fila.",
            ))

    ocupadas = Counter(_norm(r.unidad) for r in del_dia if r.ocupada)
    capacidad = {_norm(u): int(n) for u, n in (config.CAMAS_POR_UNIDAD or {}).items()}
    for unidad, n in sorted(ocupadas.items()):
        tope = capacidad.get(unidad)
        if tope is not None and n > tope:
            hallazgos.append(Discrepancia(
                regla="R18", titulo="Censo incoherente con la capacidad de la unidad", severidad=Severidad.CRITICA,
                categoria=Categoria.DATOS, fuentes=["orbit", "parametros"],
                detalle=f"{unidad.title()}: {n} pacientes ocupando {tope} camas habilitadas. La ocupación no se calcula hasta revisar el censo.",
            ))

    total = sum(ocupadas.values())
    if total > config.CAMAS_UCI_TOTAL:
        if config.CAPACIDAD_CONFIRMADA:
            hallazgos.append(Discrepancia(
                regla="R18", titulo="Censo incoherente con la capacidad total", severidad=Severidad.CRITICA,
                categoria=Categoria.DATOS, fuentes=["orbit", "parametros"],
                detalle=f"{total} pacientes ocupando {config.CAMAS_UCI_TOTAL} camas habilitadas. La ocupación no se calcula hasta revisar el censo.",
            ))
        else:
            hallazgos.append(Discrepancia(
                regla="R18", titulo="El censo supera la capacidad configurada, que no está confirmada", severidad=Severidad.MEDIA,
                categoria=Categoria.DATOS, fuentes=["orbit", "parametros"],
                detalle=(f"ORBIT trae {total} camas ocupadas y la capacidad configurada es {config.CAMAS_UCI_TOTAL}. "
                         "Confirmar cuántas camas están habilitadas antes de usar la ocupación."),
            ))
    return hallazgos


def censo_coherente(discrepancias: list[Discrepancia]) -> bool:
    return not any(d.regla == "R18" and d.severidad == Severidad.CRITICA for d in discrepancias)
