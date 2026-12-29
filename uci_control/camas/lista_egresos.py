"""Lista diaria de egresos y traslados pendientes.

Cada mañana, con el tablero de ORBIT, junta en una sola lista a los pacientes que:

- tienen un traslado pendiente: ORBIT ya tiene criterio de hospitalización o alta, el paciente
  cumple los criterios de alta del agente o un pendiente escrito pide cama en piso o remisión; o
- llevan más de `config.DIAS_LISTA_EGRESOS` días en la UCI.

De cada uno dice la causa de la demora, quién la resuelve (un rol, no una persona), desde cuándo
está y la fecha límite según el plazo de esa causa. Es una lista de trabajo para la ronda y el
comité de camas: el agente no decide egresos ni traslados, eso lo hace el equipo médico, y los
plazos son una propuesta hasta que la coordinación los acuerde.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .. import config
from ..conectores.orbit_tablero import PacienteTablero
from .barreras import SIN_BARRERA, Barrera, barreras
from .capacidad import PacientePlan
from .historial import Historial

_TRASLADO = {"B01", "B03"}  # barreras que por sí solas dicen que hay un traslado pendiente
REVISION_ESTANCIA = Barrera("E00", "Estancia prolongada sin fecha esperada de egreso", "Médico UCI",
                            "Revisar en la ronda el plan del paciente y registrar la fecha esperada de egreso")


@dataclass
class Causa:
    codigo: str
    nombre: str
    responsable: str
    accion: str
    desde: date
    fecha_limite: date
    dias_vencida: int  # 0 si aún no vence


@dataclass
class ItemEgreso:
    fecha: date
    cama: str
    dias_uci: int
    motivos: list[str]
    traslado_pendiente: bool
    criterio_orbit: str
    estado_alta: str
    destino: str
    dias_en_espera: int  # desde que apareció el traslado pendiente; 0 si no hay traslado
    causas: list[Causa] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)

    @property
    def principal(self) -> Causa:
        return min(self.causas, key=lambda c: (c.fecha_limite, c.codigo))

    @property
    def estado_plazo(self) -> str:
        return _estado_plazo(self.principal, self.fecha)


def _estado_plazo(c: Causa, hoy: date) -> str:
    if c.dias_vencida:
        return f"Vencido hace {c.dias_vencida} día(s)"
    if c.fecha_limite == hoy:
        return "Vence hoy"
    return f"Vence el {c.fecha_limite:%d/%m}"


def _motivos_traslado(p: PacienteTablero, plan: PacientePlan, codigos: set[str]) -> list[str]:
    motivos = []
    if p.criterio == "OTROS":
        motivos.append("ORBIT con criterio de hospitalización o alta")
    elif plan.estado == "listo":
        motivos.append("Cumple criterios de alta del agente (confirmar en la ronda)")
    if codigos & _TRASLADO:
        motivos.append("Pendiente de cama en piso o remisión registrado en ORBIT")
    return motivos


def lista_egresos(fecha: date, pacientes: list[PacienteTablero], plan: list[PacientePlan], h: Historial,
                  dias_minimos: int | None = None) -> list[ItemEgreso]:
    """`plan` viene de gestionar_camas (mismo orden que `pacientes`); la foto de hoy ya debe estar
    guardada en `h`, para que la racha de cada causa cuente el día de hoy."""
    dias_minimos = config.DIAS_LISTA_EGRESOS if dias_minimos is None else dias_minimos
    por_cama = {pp.cama: pp for pp in plan}
    lista = []
    for p in pacientes:
        pp = por_cama.get(p.cama)
        if pp is None:
            continue
        clave = p.seudonimo or p.cama
        escritas = [b for b in barreras(p) if b is not SIN_BARRERA]
        codigos = {b.codigo for b in escritas}
        motivos = _motivos_traslado(p, pp, codigos)
        traslado = bool(motivos)
        if pp.dias_uci > dias_minimos:
            motivos.append(f"{pp.dias_uci} días en UCI (más de {dias_minimos})")
        if not motivos:
            continue

        inicio_traslado = fecha
        if p.criterio == "OTROS":
            inicio_traslado = h.desde_cuando(clave, fecha, criterio="OTROS") or fecha
        if traslado:
            causas_b = escritas or [SIN_BARRERA]
        else:
            # Sigue necesitando la UCI según los criterios: lo que se revisa es la estancia. Los
            # pendientes escritos (un TAC, una valoración) también la alargan y se listan.
            causas_b = [REVISION_ESTANCIA] + escritas
        causas = []
        for b in causas_b:
            if b.codigo == "E00":
                desde, plazo = fecha, config.PLAZO_DIAS_REVISION_ESTANCIA
            else:
                desde = h.desde_cuando(clave, fecha, barrera=b.codigo) or (inicio_traslado if traslado else fecha)
                plazo = config.PLAZO_DIAS_BARRERA.get(b.codigo, 1)
            limite = desde + timedelta(days=plazo)
            causas.append(Causa(b.codigo, b.nombre, b.responsable, b.escalamiento, desde, limite, max((fecha - limite).days, 0)))

        alertas = []
        if p.criterio == "OTROS" and (p.vmi or p.vasoactivo):
            soportes = " y ".join(s for s, v in (("ventilación invasiva", p.vmi), ("vasoactivo", p.vasoactivo)) if v)
            alertas.append(f"ORBIT tiene criterio de piso pero registra {soportes}: verificar el registro antes de gestionar el traslado")
        if pp.dias_listo_sin_salir:
            alertas.append(f"Lleva {pp.dias_listo_sin_salir} día(s) cumpliendo criterios de alta sin salir")
        lista.append(ItemEgreso(
            fecha=fecha, cama=p.cama, dias_uci=pp.dias_uci, motivos=motivos, traslado_pendiente=traslado, criterio_orbit=p.criterio,
            estado_alta=pp.estado, destino=pp.destino, dias_en_espera=(fecha - inicio_traslado).days if traslado else 0,
            causas=causas, alertas=alertas))
    return sorted(lista, key=lambda i: (-i.principal.dias_vencida, not i.traslado_pendiente, i.principal.fecha_limite,
                                        -i.dias_uci, i.cama))


def a_dict(items: list[ItemEgreso]) -> list[dict]:
    """Para el JSON del día y la página del informe."""
    return [{"cama": i.cama, "dias_uci": i.dias_uci, "motivos": i.motivos, "traslado_pendiente": i.traslado_pendiente,
             "criterio_orbit": i.criterio_orbit, "estado_alta": i.estado_alta, "destino": i.destino,
             "dias_en_espera": i.dias_en_espera, "responsable": i.principal.responsable,
             "fecha_limite": i.principal.fecha_limite.isoformat(), "estado_plazo": i.estado_plazo,
             "causas": [{"codigo": c.codigo, "nombre": c.nombre, "responsable": c.responsable, "accion": c.accion,
                         "desde": c.desde.isoformat(), "fecha_limite": c.fecha_limite.isoformat(), "dias_vencida": c.dias_vencida}
                        for c in sorted(i.causas, key=lambda c: (c.fecha_limite, c.codigo))],
             "alertas": i.alertas} for i in items]


def _nota_plazos() -> str:
    return ("Plazos propuestos por el agente, pendientes de acuerdo en el comité de camas." if config.PLAZOS_PROPUESTOS
            else "Plazos acordados por la coordinación.")


def _fecha(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(v)


def _plazo_dict(c: dict, hoy: date) -> str:
    return _estado_plazo(Causa(c["codigo"], c["nombre"], c["responsable"], c["accion"], _fecha(c["desde"]),
                               _fecha(c["fecha_limite"]), c["dias_vencida"]), hoy)


def a_markdown(items: list[dict], fecha: date, fuente: str) -> str:
    """`items` en la forma de a_dict (la que guarda el plan de camas)."""
    traslados = sum(i["traslado_pendiente"] for i in items)
    vencidos = sum(any(c["dias_vencida"] for c in i["causas"]) for i in items)
    l = [f"# Egresos y traslados pendientes · {fecha:%d/%m/%Y}", "",
         f"Fuente: {fuente}. {len(items)} pacientes en la lista: {traslados} con traslado pendiente y "
         f"{len(items) - traslados} solo por llevar más de {config.DIAS_LISTA_EGRESOS} días en UCI. {vencidos} con algún plazo vencido.", "",
         "Lista de trabajo para la ronda y el comité de camas. Cada egreso y cada traslado los decide el equipo médico. "
         + _nota_plazos(), ""]
    if not items:
        l.append("Ningún paciente cumple hoy las condiciones de la lista.")
        return "\n".join(l) + "\n"
    l += ["| Cama | Días UCI | Motivo | Causa de la demora | Responsable | Fecha límite | Plazo |",
          "|---|---|---|---|---|---|---|"]
    for i in items:
        c = min(i["causas"], key=lambda x: (x["fecha_limite"], x["codigo"]))
        otras = [x["nombre"] for x in i["causas"] if x is not c]
        causa = c["nombre"] + (f" (además: {', '.join(otras)})" if otras else "")
        l.append(f"| {i['cama']} | {i['dias_uci']} | {'; '.join(i['motivos'])} | {causa} | {c['responsable']} | "
                 f"{_fecha(c['fecha_limite']):%d/%m} | {_plazo_dict(c, fecha)} |")
    l += ["", "## Qué hacer con cada causa", ""]
    for i in items:
        for x in i["causas"]:
            l.append(f"- **{i['cama']}** · {x['responsable']}: {x['accion']} "
                     f"(desde el {_fecha(x['desde']):%d/%m}, límite {_fecha(x['fecha_limite']):%d/%m}).")
    alertas = [(i["cama"], a) for i in items for a in i["alertas"]]
    if alertas:
        l += ["", "## Por verificar", ""] + [f"- **{c}**: {a}" for c, a in alertas]
    return "\n".join(l) + "\n"


COLUMNAS_CSV = ["fecha", "cama", "dias_uci", "motivo", "traslado_pendiente", "criterio_orbit", "criterios_alta_agente",
                "destino_sugerido", "dias_en_espera", "causa", "responsable", "accion", "desde", "fecha_limite", "plazo",
                "por_verificar", "decision_equipo", "fuente"]


def a_csv(items: list[dict], fecha: date, fuente: str, ruta: str | Path) -> Path:
    """Una fila por causa, separada por punto y coma para abrirla en Excel. La columna
    decision_equipo queda vacía para que el equipo la diligencie."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLUMNAS_CSV)
        for i in items:
            for c in i["causas"]:
                w.writerow([fecha.isoformat(), i["cama"], i["dias_uci"], "; ".join(i["motivos"]),
                            "sí" if i["traslado_pendiente"] else "no", i["criterio_orbit"], i["estado_alta"], i["destino"],
                            i["dias_en_espera"], c["nombre"], c["responsable"], c["accion"], c["desde"], c["fecha_limite"],
                            _plazo_dict(c, fecha), " | ".join(i["alertas"]), "", fuente])
    return ruta
