import csv
from dataclasses import replace
from datetime import date, timedelta

import pytest

from datos_prueba.tablero import generar_tablero
from uci_control.__main__ import main
from uci_control.camas import gestionar_camas
from uci_control.camas.lista_egresos import a_csv, a_markdown
from uci_control.conectores import leer_tablero

HOY = date(2026, 10, 27)


@pytest.fixture(scope="module")
def tablero(tmp_path_factory):
    base = {p.cama: p for p in leer_tablero(generar_tablero(tmp_path_factory.mktemp("t") / "t.xlsx"))}
    # Variantes sintéticas: un paciente con criterio de piso que espera cama y otro en espera de remisión.
    base["U80"] = replace(base["U74"], cama="U80", seudonimo="S80", pendientes=["PENDIENTE CAMA EN PISO"], dias_hospitalizacion=2)
    base["U81"] = replace(base["U63"], cama="U81", seudonimo="S81", pendientes=["REMISION A OTRA INSTITUCION"], dias_hospitalizacion=3)
    return base


def _dia(tablero, h, fecha, camas):
    lista = [replace(tablero[c], fecha=fecha) for c in camas]
    return {i["cama"]: i for i in gestionar_camas(fecha, lista, h, camas_totales=10, demanda_esperada=3).egresos_pendientes}


def test_quien_entra_y_por_que(tablero, tmp_path):
    l = _dia(tablero, tmp_path / "h.sqlite", HOY, list(tablero))
    # U74: criterio de piso en ORBIT, sin barrera escrita, 3 días: traslado pendiente.
    assert l["U74"]["traslado_pendiente"] and l["U74"]["causas"][0]["codigo"] == "B00"
    # U80: espera cama en piso, responsable el gestor de camas, plazo de un día.
    assert l["U80"]["causas"][0]["codigo"] == "B01" and l["U80"]["responsable"] == "Gestor de camas"
    assert l["U80"]["fecha_limite"] == (HOY + timedelta(days=1)).isoformat()
    # U81 sigue con VMI pero tiene una remisión escrita: traslado pendiente sin decidir nada clínico.
    assert l["U81"]["traslado_pendiente"] and l["U81"]["causas"][0]["codigo"] == "B03"
    # U63: 17 días con VMI y vasopresor, sin traslado: revisión de la estancia y el TAC pendiente.
    assert not l["U63"]["traslado_pendiente"]
    assert [c["codigo"] for c in l["U63"]["causas"]] == ["E00", "B04"] and l["U63"]["estado_plazo"] == "Vence hoy"
    # U75: criterio de piso con VMI y vasopresor: entra, pero con el registro por verificar.
    assert any("verificar el registro" in a for a in l["U75"]["alertas"])
    # U73 (15 días, criterio intermedio) entra por estancia.
    assert any("15 días en UCI" in m for m in l["U73"]["motivos"])


def test_plazo_vencido_con_historial(tablero, tmp_path):
    h = tmp_path / "h.sqlite"
    for d in (3, 2, 1, 0):
        l = _dia(tablero, h, HOY - timedelta(days=d), ["U80", "U63"])
    u80 = l["U80"]
    assert u80["causas"][0]["desde"] == (HOY - timedelta(days=3)).isoformat()
    assert u80["estado_plazo"] == "Vencido hace 2 día(s)" and u80["dias_en_espera"] == 3
    assert next(iter(l)) == "U80"  # los vencidos van primero


def test_sin_pacientes_que_listar(tablero, tmp_path):
    corto = replace(tablero["U63"], dias_hospitalizacion=1, pendientes=[])
    plan = gestionar_camas(HOY, [corto], tmp_path / "h.sqlite", camas_totales=10, demanda_esperada=3)
    assert plan.egresos_pendientes == []
    assert "Ningún paciente" in a_markdown([], HOY, "tablero sintético")


def test_markdown_y_csv(tablero, tmp_path):
    lista = [replace(tablero[c], fecha=HOY) for c in tablero]
    items = gestionar_camas(HOY, lista, tmp_path / "h.sqlite", camas_totales=10, demanda_esperada=3).egresos_pendientes
    md = a_markdown(items, HOY, "tablero sintético")
    assert "decide el equipo médico" in md and "Plazos propuestos" in md and "| U80 |" in md
    ruta = a_csv(items, HOY, "tablero sintético", tmp_path / "l.csv")
    with open(ruta, encoding="utf-8-sig") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    assert len(filas) == sum(len(i["causas"]) for i in items)
    assert all(f["decision_equipo"] == "" for f in filas)
    assert not any("SINT-" in v or "PACIENTE SINTETICO" in v for f in filas for v in f.values())


def test_comando_camas_escribe_la_lista(tmp_path, capsys):
    t = generar_tablero(tmp_path / "t.xlsx")
    assert main(["camas", "--tablero", str(t), "--historial", str(tmp_path / "h.sqlite"), "--salida", str(tmp_path / "s")]) == 0
    assert "Egresos y traslados pendientes" in capsys.readouterr().out
    assert (tmp_path / "s" / "egresos_pendientes_2026-10-27.csv").exists()
