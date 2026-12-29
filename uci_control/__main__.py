"""Línea de comandos.

    python -m uci_control informe --fecha 2026-10-26 --orbit censo.csv --correos carpeta/ --costos cargos.csv
    python -m uci_control riesgo --tablero Reporte_TableroControlUCI1.xlsx --salida salida/
    python -m uci_control diario --gmail-token token.json --enviar coordinacion@clinica.co
    python -m uci_control seguimiento marcar A1B2C3D4 hecho --nota "traqueostomía programada"
    python -m uci_control datos-prueba --salida datos_prueba/
    python -m uci_control modelo-trayectoria --egresos egresos_uci.xlsx --salida modelos/
    python -m uci_control modelo-ocupacion --egresos egresos_uci.xlsx --camas-totales 66 --salida modelos/
    python -m uci_control historial-entregas --gmail-token token.json --desde 2026-10-01 --historial historial_camas.sqlite
    python -m uci_control modelo-estado --historial historial_camas.sqlite
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

from .conectores import CarpetaCorreos, leer_cargos, leer_censo_orbit, parsear_entrega
from .informe import a_json, a_markdown
from .orquestador import Orquestador


def config_camas() -> int:
    from . import config

    return config.CAMAS_UCI_TOTAL


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="uci_control", description="UCI CONTROL AI")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("informe", help="Concilia las fuentes y genera el informe diario")
    p.add_argument("--fecha", required=True, type=date.fromisoformat)
    p.add_argument("--orbit", required=True, type=Path, help="Exportación CSV del censo de ORBIT")
    p.add_argument("--correos", required=True, type=Path, help="Carpeta con las entregas de turno (.eml)")
    p.add_argument("--costos", type=Path, help="CSV de cargos de facturación")
    p.add_argument("--tablero", type=Path, help="Tablero ORBIT (.xlsx) para sumar riesgo y sugerencias por paciente")
    p.add_argument("--salida", type=Path, default=Path("salida"))
    p.add_argument("--sin-ia", action="store_true", help="No consultar a Claude; solo reglas")
    p.add_argument("--esfuerzo", default="high", choices=["low", "medium", "high", "xhigh", "max"])

    r = sub.add_parser("riesgo", help="Riesgo y sugerencias de gestión por paciente desde el tablero de ORBIT")
    r.add_argument("--tablero", required=True, type=Path, help="Reporte_TableroControlUCI1<fecha>.xlsx")
    r.add_argument("--salida", type=Path, default=Path("salida"))

    dia = sub.add_parser("diario", help="Corrida diaria: lee el buzón, genera el informe, actualiza el seguimiento y lo envía")
    dia.add_argument("--fecha", type=date.fromisoformat, default=None, help="Por defecto, hoy")
    origen = dia.add_mutually_exclusive_group(required=True)
    origen.add_argument("--gmail-token", type=Path, help="Token OAuth de Gmail (gmail.readonly, y gmail.send si se usa --enviar)")
    origen.add_argument("--correos", type=Path, help="Carpeta con correos .eml (entregas y tableros adjuntos)")
    dia.add_argument("--orbit", type=Path, help="Exportación CSV del censo; si falta, el censo sale del tablero")
    dia.add_argument("--costos", type=Path, help="CSV de cargos de facturación")
    dia.add_argument("--seguimiento", type=Path, default=Path("seguimiento.sqlite"), help="Base del seguimiento de sugerencias")
    dia.add_argument("--salida", type=Path, default=Path("salida"))
    dia.add_argument("--enviar", nargs="+", metavar="CORREO", help="Destinatarios del informe (requiere --gmail-token)")
    dia.add_argument("--con-ia", action="store_true", help="Pedir a Claude el resumen y las prioridades")
    dia.add_argument("--historial-camas", type=Path, help="Historial diario del tablero (por defecto junto a la base de seguimiento)")
    dia.add_argument("--camas-totales", type=int, help="Camas UCI habilitadas (por defecto, config)")
    dia.add_argument("--demanda", type=float, help="Ingresos esperados hoy (por defecto, solicitudes diarias por la proporción admitible)")

    cm = sub.add_parser("camas", help="Plan de camas y egresos del día desde uno o varios tableros de ORBIT")
    cm.add_argument("--tablero", type=Path, nargs="+", required=True)
    cm.add_argument("--historial", type=Path, default=Path("historial_camas.sqlite"))
    cm.add_argument("--camas-totales", type=int)
    cm.add_argument("--demanda", type=float)
    cm.add_argument("--salida", type=Path, default=Path("salida"))

    sg = sub.add_parser("seguimiento", help="Marcar sugerencias y ver la adherencia")
    sg.add_argument("--base", type=Path, default=Path("seguimiento.sqlite"))
    sgs = sg.add_subparsers(dest="accion", required=True)
    m = sgs.add_parser("marcar", help="Marcar una sugerencia por su código")
    m.add_argument("codigo")
    m.add_argument("estado", choices=["hecho", "no_aplica", "pendiente"])
    m.add_argument("--nota")
    imp = sgs.add_parser("importar", help="Leer el CSV de pendientes con la columna estado diligenciada")
    imp.add_argument("archivo", type=Path)
    exp = sgs.add_parser("exportar", help="Escribir los pendientes en CSV para diligenciar en Excel")
    exp.add_argument("archivo", type=Path)
    sgs.add_parser("resumen", help="Adherencia por servicio")

    mt = sub.add_parser("modelo-trayectoria", help="Entrena y valida los modelos de destino y estancia con el consolidado de egresos")
    mt.add_argument("--egresos", required=True, type=Path, help="Consolidado de egresos UCI (.xlsx o .csv), una fila por ingreso")
    mt.add_argument("--salida", type=Path, default=Path("salida"), help="Carpeta del informe y los modelos (fuera del repositorio)")
    mt.add_argument("--corte", help="Fecha de inicio de la prueba temporal (por defecto, el último 30%% del periodo)")
    mt.add_argument("--inicio", help="Primer ingreso a usar (por defecto, el mes del egreso más antiguo)")
    mt.add_argument("--fin", help="Último ingreso a usar (por defecto, tres meses antes del último egreso)")
    mt.add_argument("--modelo-ocupacion", type=Path, help="modelo_ocupacion.joblib, para sumar a la calculadora la salida día a día")

    mo = sub.add_parser("modelo-ocupacion", help="Entrena el modelo de egreso diario y valida el pronóstico de ocupación a 7 días")
    mo.add_argument("--egresos", required=True, type=Path, help="Consolidado de egresos UCI (.xlsx o .csv)")
    mo.add_argument("--salida", type=Path, default=Path("salida"), help="Carpeta del informe y el modelo (fuera del repositorio)")
    mo.add_argument("--camas-totales", type=int, help="Camas UCI habilitadas, para la probabilidad de llenar la unidad")
    mo.add_argument("--corte", help="Inicio de la prueba temporal")
    mo.add_argument("--fin", help="Último día a usar (por defecto, tres meses antes del último egreso)")

    he = sub.add_parser("historial-entregas", help="Carga al historial el estado diario de las entregas y tableros ya recibidos")
    origen_h = he.add_mutually_exclusive_group(required=True)
    origen_h.add_argument("--gmail-token", type=Path, help="Token OAuth de Gmail (gmail.readonly)")
    origen_h.add_argument("--correos", type=Path, help="Carpeta con correos .eml")
    he.add_argument("--desde", required=True, type=date.fromisoformat)
    he.add_argument("--hasta", type=date.fromisoformat, default=None, help="Por defecto, hoy")
    he.add_argument("--historial", type=Path, default=Path("historial_camas.sqlite"))

    me = sub.add_parser("modelo-estado", help="Entrena y valida ya el modelo que aprende del estado diario")
    me.add_argument("--historial", type=Path, default=Path("historial_camas.sqlite"))

    d = sub.add_parser("datos-prueba", help="Genera datos sintéticos para probar el agente")
    d.add_argument("--salida", type=Path, default=Path("datos_prueba"))

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.comando == "datos-prueba":
        from datos_prueba.generar import generar

        from datos_prueba.tablero import generar_correo_tablero, generar_tablero

        generar(args.salida)
        generar_tablero(args.salida / "tablero_orbit.xlsx")
        generar_correo_tablero(args.salida / "correos")
        print(f"Datos de prueba en {args.salida}")
        return 0

    if args.comando == "modelo-trayectoria":
        import json

        from .prediccion import trayectoria

        modelos, inf = trayectoria.entrenar_desde_archivo(args.egresos, args.corte, args.fin, args.inicio)
        args.salida.mkdir(parents=True, exist_ok=True)
        (args.salida / "modelo_trayectoria.md").write_text(trayectoria.a_markdown(inf), encoding="utf-8")
        (args.salida / "modelo_trayectoria.json").write_text(json.dumps(inf, ensure_ascii=False, indent=1, default=str),
                                                            encoding="utf-8")
        for juego, modelo in modelos.items():
            modelo.guardar(args.salida / f"modelo_trayectoria_{juego}.joblib")
        crudo = trayectoria.leer_egresos(args.egresos)
        etiquetas = trayectoria.etiquetas_diagnostico(crudo, modelos["tablero"].niveles["dx3"])
        egreso = None
        if args.modelo_ocupacion:
            from .prediccion.ocupacion import ModeloEgresoDiario

            egreso = ModeloEgresoDiario.cargar(args.modelo_ocupacion)
        (args.salida / "calculadora_trayectoria.html").write_text(
            trayectoria.calculadora_html(modelos["tablero"], inf, etiquetas, egreso), encoding="utf-8")
        print(f"Informe y modelos en {args.salida}. Para usarlo en el agente: "
              f"UCI_MODELO_TRAYECTORIA={args.salida / 'modelo_trayectoria_tablero.joblib'}")
        return 0

    if args.comando == "modelo-ocupacion":
        import json

        from .prediccion import ocupacion

        camas = args.camas_totales or config_camas()
        modelo, inf = ocupacion.entrenar_desde_archivo(args.egresos, args.corte, args.fin, camas)
        args.salida.mkdir(parents=True, exist_ok=True)
        (args.salida / "modelo_ocupacion.md").write_text(ocupacion.a_markdown(inf), encoding="utf-8")
        (args.salida / "modelo_ocupacion.json").write_text(json.dumps(inf, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        modelo.guardar(args.salida / "modelo_ocupacion.joblib")
        print(f"Informe y modelo en {args.salida}. Para usarlo en el plan de camas: "
              f"UCI_MODELO_OCUPACION={args.salida / 'modelo_ocupacion.joblib'}")
        return 0

    if args.comando == "historial-entregas":
        from .camas import aprendizaje
        from .conectores.gmail import GmailAPI

        fuente = GmailAPI(servicio_gmail(args.gmail_token)) if args.gmail_token else CarpetaCorreos(args.correos)
        dias = aprendizaje.cargar_historico(fuente, args.desde, args.hasta or date.today(), args.historial)
        for d in dias:
            print(f"{d['fecha']:%d/%m/%Y}: {d['pacientes']} pacientes ({d['camas_entrega']} camas de {d['estaciones']} "
                  f"estaciones en las entregas, {d['camas_tablero']} en el tablero)")
        estados = aprendizaje.EstadosDiarios(args.historial)
        try:
            r = estados.resumen()
        finally:
            estados.cerrar()
        print(f"Historial: {r['dias']} mañanas, {r['dias_paciente']} días-paciente, {r['etiquetados']} con desenlace y {r['egresos']} egresos. "
              f"Para entrenar: python -m uci_control modelo-estado --historial {args.historial}")
        if not dias:
            print("No se encontraron entregas con camas en el formato estructurado ni tableros en esas fechas.")
        return 0

    if args.comando == "modelo-estado":
        from .camas import aprendizaje

        print(aprendizaje.actualizar(args.historial, date.today(), forzar=True))
        ruta = aprendizaje.ruta_modelo(args.historial)
        if ruta.exists():
            print(f"Informe: {ruta.with_suffix('.md')}\nModelo: {ruta} (el plan de camas lo toma de ahí; "
                  "UCI_MODELO_EGRESO_ESTADO cambia la ruta)")
        return 0

    if args.comando == "seguimiento":
        from .seguimiento import BaseSeguimiento

        base = BaseSeguimiento(args.base)
        try:
            if args.accion == "marcar":
                ok = base.marcar(args.codigo, args.estado, date.today(), args.nota)
                print("Marcada." if ok else f"No existe la sugerencia {args.codigo}.")
                return 0 if ok else 1
            if args.accion == "importar":
                print(f"{base.importar(args.archivo, date.today())} sugerencias actualizadas.")
            elif args.accion == "exportar":
                print(f"{base.exportar(args.archivo)} pendientes en {args.archivo}")
            else:
                for d in base.adherencia():
                    print(f"{d['servicio']}: {d['total']} sugerencias, {d['gestionadas_pct']}% gestionadas, {d['pendiente']} pendientes")
        finally:
            base.cerrar()
        return 0

    if args.comando == "diario":
        from .conectores.gmail import GmailAPI
        from .diario import correr_dia

        fecha = args.fecha or date.today()
        gmail = GmailAPI(servicio_gmail(args.gmail_token)) if args.gmail_token else None
        if args.enviar and not gmail:
            parser.error("--enviar requiere --gmail-token")
        r = correr_dia(fecha, gmail or CarpetaCorreos(args.correos), args.salida, args.seguimiento,
                       censo_csv=args.orbit, costos_csv=args.costos, usar_ia=args.con_ia,
                       historial_camas=args.historial_camas, camas_totales=args.camas_totales, demanda_esperada=args.demanda)
        for aviso in r.avisos:
            logging.warning(aviso)
        print(f"{r.camas_tablero} camas del tablero, {r.entregas} entregas, {r.sugerencias} sugerencias.")
        if r.aprendizaje:
            print(r.aprendizaje)
        for clave, ruta in r.archivos.items():
            print(f"{clave}: {ruta}")
        if args.enviar:
            gmail.enviar(args.enviar, f"UCI CONTROL AI · {fecha:%d/%m/%Y}", r.html_correo,
                         {r.archivos["html"].name: r.archivos["html"].read_bytes()})
            print(f"Enviado a {', '.join(args.enviar)}")
        return 0

    if args.comando == "camas":
        import json
        from dataclasses import asdict

        from .camas import gestionar_camas
        from .diario import leer_tableros

        pacientes = leer_tableros([(r.name, r.read_bytes()) for r in args.tablero])
        if not pacientes:
            parser.error("Los tableros no traen pacientes")
        fecha = max(p.fecha for p in pacientes)
        plan = gestionar_camas(fecha, pacientes, args.historial, args.camas_totales, args.demanda)
        args.salida.mkdir(parents=True, exist_ok=True)
        ruta = args.salida / f"camas_{fecha.isoformat()}.json"
        ruta.write_text(json.dumps(asdict(plan), ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"Nivel {plan.nivel} ({plan.nivel_nombre}). {plan.libres} libres + {plan.egresos_esperados} egresos esperados "
              f"- {plan.demanda_esperada} ingresos esperados = brecha {plan.brecha:+}.")
        if plan.fuente_egresos != "criterios de alta":
            print(f"Los egresos esperados salen del {plan.fuente_egresos}; según los criterios de alta serían {plan.egresos_esperados_reglas}.")
        if plan.egresos_esperados_historico is not None:
            print(f"Egresos esperados hoy según los egresos de la clínica: {plan.egresos_esperados_historico}.")
        for p in plan.pacientes:
            if p.estado != "no":
                print(f"  {p.cama}: {p.estado} -> {p.destino}; {', '.join(b['nombre'] for b in p.barreras)}")
        if plan.ocupacion_7d:
            from .prediccion.ocupacion import _DIAS

            print("Ocupación esperada al comenzar cada día (intervalo 80%, probabilidad de llenar):")
            for d in plan.ocupacion_7d:
                lleno = f", {d['probabilidad_llena']:.0%}" if d["probabilidad_llena"] is not None else ""
                print(f"  {_DIAS[d['fecha'].weekday()]} {d['fecha']:%d/%m}: {d['esperados']:.0f} ({d['p10']}-{d['p90']}{lleno})")
        from .camas import lista_egresos as le

        fuente = f"tablero de ORBIT del {fecha:%d/%m/%Y}"
        md = args.salida / f"egresos_pendientes_{fecha.isoformat()}.md"
        md.write_text(le.a_markdown(plan.egresos_pendientes, fecha, fuente), encoding="utf-8")
        hoja = le.a_csv(plan.egresos_pendientes, fecha, fuente, args.salida / f"egresos_pendientes_{fecha.isoformat()}.csv")
        traslados = sum(i["traslado_pendiente"] for i in plan.egresos_pendientes)
        print(f"Egresos y traslados pendientes: {len(plan.egresos_pendientes)} pacientes ({traslados} con traslado pendiente).")
        for i in plan.egresos_pendientes:
            print(f"  {i['cama']}: {i['dias_uci']} d en UCI; {i['causas'][0]['nombre']} -> {i['responsable']}, {i['estado_plazo'].lower()}")
        print(f"Datos: {ruta}\nLista: {md} y {hoja}")
        return 0

    if args.comando == "riesgo":
        from .conectores import leer_tablero
        from .informe_riesgo import a_json as riesgo_json, a_markdown as riesgo_md

        pacientes = leer_tablero(args.tablero)
        fecha = pacientes[0].fecha.isoformat() if pacientes else "sin_fecha"
        args.salida.mkdir(parents=True, exist_ok=True)
        md = args.salida / f"riesgo_{fecha}.md"
        js = args.salida / f"riesgo_{fecha}.json"
        md.write_text(riesgo_md(pacientes), encoding="utf-8")
        js.write_text(riesgo_json(pacientes), encoding="utf-8")
        print(f"Riesgo y sugerencias: {md}\nDatos: {js}")
        return 0

    censo = leer_censo_orbit(args.orbit, args.fecha)
    entregas = []
    for correo in CarpetaCorreos(args.correos).entregas(args.fecha):
        entrega = parsear_entrega(correo.texto, fuente=correo.id, fecha_referencia=args.fecha)
        for adjunto in correo.adjuntos_sin_leer:
            entrega.alertas.append(f"Adjunto sin leer (formato no soportado): {adjunto}")
        entregas.append(entrega)
    cargos = leer_cargos(args.costos, args.fecha) if args.costos else []

    informe = Orquestador(usar_ia=not args.sin_ia, esfuerzo=args.esfuerzo).ejecutar(args.fecha, censo, entregas, cargos)

    args.salida.mkdir(parents=True, exist_ok=True)
    md = args.salida / f"informe_{args.fecha.isoformat()}.md"
    js = args.salida / f"informe_{args.fecha.isoformat()}.json"
    texto = a_markdown(informe)
    if args.tablero:
        from .conectores import leer_tablero
        from .informe_riesgo import a_json as riesgo_json, a_markdown as riesgo_md

        pacientes = leer_tablero(args.tablero)
        texto += "\n" + riesgo_md(pacientes).replace("# Riesgo", "## Riesgo", 1).replace("\n## ", "\n### ")
        (args.salida / f"riesgo_{args.fecha.isoformat()}.json").write_text(riesgo_json(pacientes), encoding="utf-8")
    md.write_text(texto, encoding="utf-8")
    js.write_text(a_json(informe), encoding="utf-8")
    print(f"Informe: {md}\nDatos: {js}")
    return 0


def servicio_gmail(token: Path):
    """Servicio de la API de Gmail desde un token OAuth guardado (ver docs/OPERACION.md)."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    credenciales = Credentials.from_authorized_user_file(str(token))
    if credenciales.expired and credenciales.refresh_token:
        credenciales.refresh(Request())
        token.write_text(credenciales.to_json(), encoding="utf-8")
    return build("gmail", "v1", credentials=credenciales, cache_discovery=False)


if __name__ == "__main__":
    sys.exit(main())
