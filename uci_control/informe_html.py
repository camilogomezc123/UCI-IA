"""Informe en HTML: una página interactiva (adjunto) y un resumen estático para el cuerpo del correo.

Los clientes de correo no ejecutan JavaScript, por eso el cuerpo lleva solo tablas con estilos
en línea y la página completa va adjunta.
"""

from __future__ import annotations

import json
from html import escape
from importlib import resources

from .orquestador import InformeDiario, pesos

_CABECERA = '<!doctype html>\n<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n'


def pagina(datos: dict) -> str:
    """`datos` = {"informe": dict, "riesgo": list, "adherencia": list, "demo": bool}."""
    plantilla = resources.files("uci_control").joinpath("plantillas/informe.html").read_text(encoding="utf-8")
    carga = json.dumps(datos, ensure_ascii=False, default=str).replace("</", "<\\/")
    return _CABECERA + plantilla.replace("/*DATOS*/null", carga) + "\n</html>\n"


_COLOR = {"inmediata": "#b3261e", "inmediato": "#b3261e", "hoy": "#c25e00", "48h": "#8a6d00", "semana": "#2e6b3a",
          "critica": "#b3261e", "alta": "#c25e00"}


def _ddmm(valor) -> str:
    """Fecha como dd/mm, venga como date o como texto ISO (el plan pasa por JSON)."""
    from datetime import date as _date

    d = valor if isinstance(valor, _date) else _date.fromisoformat(str(valor)[:10])
    return f"{d:%d/%m}"


def correo(inf: InformeDiario, riesgo: list[dict], adherencia: list[dict], camas: dict | None = None) -> str:
    """Resumen para el cuerpo del correo: indicadores, alertas, prioridades inmediatas y sugerencias de hoy."""
    ind = inf.indicadores
    td = 'style="padding:6px 10px;border-bottom:1px solid #dfe5e4;vertical-align:top"'
    th = 'style="padding:6px 10px;border-bottom:2px solid #dfe5e4;text-align:left;font-size:12px;color:#5b6b69"'

    def tabla(encabezados, filas):
        cab = "".join(f"<th {th}>{escape(h)}</th>" for h in encabezados)
        cuerpo = "".join("<tr>" + "".join(f"<td {td}>{c}</td>" for c in f) + "</tr>" for f in filas)
        return f'<table style="border-collapse:collapse;font-size:14px;width:100%">{cab and "<tr>" + cab + "</tr>"}{cuerpo}</table>'

    def etiqueta(t):
        return f'<b style="color:{_COLOR.get(t, "#5b6b69")}">{escape(t)}</b>'

    partes = [
        '<div style="font-family:Arial,Helvetica,sans-serif;color:#14211f;max-width:760px">',
        f'<h2 style="margin:0 0 4px">UCI CONTROL AI · {inf.fecha:%d/%m/%Y}</h2>',
        f'<p style="margin:0 0 12px">{escape(inf.resumen)}</p>',
        tabla([], [[f"<b>{ind['camas_ocupadas']}/{ind['camas_en_censo']}</b> ocupadas",
                    f"<b>{ind['condicion']['PISO']}</b> en condición piso",
                    f"<b>{ind['ventilacion_invasiva']}</b> en VMI",
                    f"<b>{ind['soporte_vasoactivo']}</b> con vasoactivo",
                    f"<b>{escape(pesos(ind['financiero']['costo_estancia_evitable_dia_cop']))}</b> estancia evitable"]]),
    ]
    if camas:
        color = {1: "#2e6b3a", 2: "#8a6d00", 3: "#c25e00", 4: "#b3261e"}[camas["nivel"]]
        partes.append(f'<h3 style="margin:16px 0 6px">Plan de camas · <span style="color:{color}">nivel {camas["nivel"]} ({escape(camas["nivel_nombre"])})</span></h3>')
        fuente = "" if camas.get("fuente_egresos", "criterios de alta") == "criterios de alta" else f' ({escape(camas["fuente_egresos"])})'
        partes.append(f'<p style="margin:0 0 6px">{camas["libres"]} camas libres + {camas["egresos_esperados"]} egresos esperados{fuente} − '
                      f'{camas["demanda_esperada"]} ingresos esperados = <b>brecha {camas["brecha"]:+}</b>. '
                      f'{camas["listos"]} pacientes listos para salir ({camas["listos_sin_salir_mas_de_un_dia"]} desde ayer o antes); '
                      f'{escape(pesos(camas["valor_bloqueado_hoy"]))} en días-cama UCI de pacientes que ya pueden salir.</p>')
        if camas.get("ocupacion_7d"):
            dias = camas["ocupacion_7d"]
            pico = max(dias, key=lambda d: d["esperados"])
            riesgo = [d for d in dias if (d.get("probabilidad_llena") or 0) >= 0.2]
            partes.append(f'<p style="margin:0 0 6px">Ocupación esperada mañana: <b>{dias[0]["esperados"]:.0f}</b> pacientes '
                          f'({dias[0]["p10"]}-{dias[0]["p90"]}); pico de la semana {pico["esperados"]:.0f} el {_ddmm(pico["fecha"])}. '
                          + (f'Riesgo de llenar la unidad (20% o más) el {", ".join(_ddmm(d["fecha"]) for d in riesgo)}.'
                             if riesgo else "Sin riesgo alto de llenar la unidad en los próximos 7 días.") + "</p>")
        salir = [p for p in camas["pacientes"] if p["estado"] in ("listo", "casi")]
        if salir:
            partes.append(tabla(["Cama", "Estado", "Destino", "Barrera", "Primera acción"], [
                [escape(p["cama"]), f'<b>{escape(p["estado"])}</b>' + (f' · {p["dias_listo_sin_salir"]} d sin salir' if p["dias_listo_sin_salir"] else ""),
                 escape(p["destino"]), escape(", ".join(b["nombre"] for b in p["barreras"])), escape(p["acciones"][0] if p["acciones"] else "")]
                for p in salir]))
        partes.append('<p style="margin:6px 0 0;font-size:13px">' + " · ".join(escape(a) for a in camas["acciones_nivel"]) + "</p>")
        pend = camas.get("egresos_pendientes") or []
        if pend:
            traslados = sum(i["traslado_pendiente"] for i in pend)
            partes.append(f'<h3 style="margin:16px 0 6px">Egresos y traslados pendientes · {len(pend)} pacientes ({traslados} con traslado pendiente)</h3>')
            partes.append(tabla(["Cama", "Días UCI", "Causa de la demora", "Responsable", "Plazo"], [
                [escape(i["cama"]), str(i["dias_uci"]), escape(i["causas"][0]["nombre"]), escape(i["responsable"]),
                 (f'<b style="color:#b3261e">{escape(i["estado_plazo"])}</b>' if i["estado_plazo"].startswith("Vencido") else escape(i["estado_plazo"]))]
                for i in pend]))
            partes.append('<p style="margin:6px 0 0;font-size:13px">Lista de trabajo: cada egreso y traslado lo decide el equipo médico. '
                          'Plazos propuestos, por acordar en el comité de camas.</p>')
    if inf.alertas:
        partes.append('<h3 style="margin:16px 0 6px;color:#b3261e">Alertas críticas</h3>')
        partes.append(tabla([], [[escape(a["mensaje"]) + (f" ({escape(', '.join(a['camas']))})" if a["camas"] else "")] for a in inf.alertas]))
    inmediatas = [p for p in inf.prioridades if p["plazo"] == "inmediato"]
    if inmediatas:
        partes.append('<h3 style="margin:16px 0 6px">Prioridades inmediatas</h3>')
        partes.append(tabla(["Cama", "Acción", "Responsable"], [[escape(p["cama"]), escape(p["accion"]), escape(p["responsable"].replace("_", " "))] for p in inmediatas]))
    hoy = [s for p in riesgo for s in p["sugerencias"] if s["prioridad"] in ("inmediata", "hoy")]
    if hoy:
        partes.append(f'<h3 style="margin:16px 0 6px">Sugerencias para hoy ({len(hoy)})</h3>')
        partes.append(tabla(["Cama", "Servicio", "Acción", "Código"], [
            [escape(s["cama"]), escape(s["servicio"]), f'{etiqueta(s["prioridad"])} {escape(s["accion"])}<br><span style="color:#5b6b69;font-size:13px">{escape(s["motivo"])}</span>',
             escape(s["seguimiento"]["id"]) + (f'<br><span style="color:#b3261e;font-size:12px">{s["seguimiento"]["dias_abierta"]} d abierta</span>' if s.get("seguimiento") and s["seguimiento"]["dias_abierta"] >= 2 else "") if s.get("seguimiento") else ""]
            for s in hoy]))
    if adherencia:
        partes.append('<h3 style="margin:16px 0 6px">Adherencia por servicio (acumulada)</h3>')
        partes.append(tabla(["Servicio", "Total", "Gestionadas", "Pendientes"], [[escape(d["servicio"]), d["total"], f'{d["gestionadas_pct"]}%', d["pendiente"]] for d in adherencia]))
    partes.append('<p style="color:#5b6b69;font-size:12px;margin-top:16px">El informe completo va adjunto. Las sugerencias apoyan la gestión; la decisión clínica es del médico tratante. Pacientes identificados solo por cama.</p></div>')
    return "\n".join(partes)
