"""Reglas que vienen del diseño previo del agente: censo coherente, fuente faltante no es cero,
fuentes con corte y datos por confirmar."""

import json
from dataclasses import replace

from uci_control import config
from uci_control.conciliacion import conciliar
from uci_control.indicadores import calcular
from uci_control.informe import a_json, a_markdown
from uci_control.modelos import RegistroOrbit
from uci_control.orquestador import Orquestador

from .conftest import FECHA


def _cama(cama, unidad="TORRE B", ocupada=True):
    return RegistroOrbit(cama=cama, unidad=unidad, fecha=FECHA, ocupada=ocupada)


def test_censo_con_mas_pacientes_que_camas_se_rechaza(monkeypatch):
    monkeypatch.setattr(config, "CAMAS_POR_UNIDAD", {"Torre B": 2})
    censo = [_cama("B1"), _cama("B2"), _cama("B3")]
    resultado = conciliar(FECHA, censo, [], [])
    r18 = [d for d in resultado.discrepancias if d.regla == "R18"]
    assert r18 and r18[0].severidad.value == "critica"
    ind = calcular(resultado)
    assert ind["censo_coherente"] is False
    assert ind["ocupacion_pct"] is None


def test_cama_repetida_en_el_censo(monkeypatch):
    resultado = conciliar(FECHA, [_cama("B1"), _cama("B1")], [], [])
    assert any(d.regla == "R18" and d.cama == "B1" for d in resultado.discrepancias)
    assert calcular(resultado)["ocupacion_pct"] is None


def test_superar_capacidad_no_confirmada_es_aviso(monkeypatch):
    monkeypatch.setattr(config, "CAMAS_UCI_TOTAL", 2)
    monkeypatch.setattr(config, "CAPACIDAD_CONFIRMADA", False)
    resultado = conciliar(FECHA, [_cama("B1"), _cama("B2"), _cama("B3")], [], [])
    r18 = [d for d in resultado.discrepancias if d.regla == "R18"]
    assert [d.severidad.value for d in r18] == ["media"]
    assert calcular(resultado)["censo_coherente"] is True

    monkeypatch.setattr(config, "CAPACIDAD_CONFIRMADA", True)
    resultado = conciliar(FECHA, [_cama("B1"), _cama("B2"), _cama("B3")], [], [])
    assert calcular(resultado)["censo_coherente"] is False


def test_sin_cargos_la_facturacion_no_se_evalua_ni_vale_cero(dia):
    censo, entregas, _ = dia
    resultado = conciliar(FECHA, censo, entregas, [])
    assert not [d for d in resultado.discrepancias if d.regla in ("R12", "R13", "R16")]
    fin = calcular(resultado)["financiero"]
    assert fin["derecho_cama_sin_cargar_cop"] is None
    assert fin["estancia_uci_en_riesgo_de_glosa_cop"] is None
    assert "no llegó" in fin["fuente_facturacion"]


def test_el_informe_trae_fuentes_corte_y_datos_por_confirmar(dia):
    censo, entregas, _ = dia
    inf = Orquestador(usar_ia=False).ejecutar(FECHA, censo, entregas, [])
    md = a_markdown(inf)
    assert "## Fuentes y corte" in md and "## Datos por confirmar" in md
    assert "no llegó (no es cero)" in md
    assert "sin calcular" in md
    datos = json.loads(a_json(inf))
    assert {f["fuente"] for f in datos["fuentes"]} == {"ORBIT, censo", "Entregas de turno", "Facturación, cargos"}
    assert any("Capacidad" in d for d in datos["datos_por_confirmar"])
    assert set(datos["indicadores"]["financiero"]["naturaleza"]) >= {"derecho_cama_sin_cargar_cop", "costo_estancia_evitable_dia_cop"}


def test_informe_con_censo_incoherente_no_muestra_ocupacion(dia, monkeypatch):
    censo, entregas, cargos = dia
    primera = censo[0]
    inf = Orquestador(usar_ia=False).ejecutar(FECHA, censo + [replace(primera)], entregas, cargos)
    assert inf.indicadores["ocupacion_pct"] is None
    assert "incoherente" in inf.resumen
    assert any(p["accion"].startswith("Revisar el censo") for p in inf.prioridades)


def test_capacidad_por_vigencia():
    from datetime import date

    antes = config.capacidad(date(2026, 11, 30))
    assert antes["camas"] == config.CAMAS_UCI_TOTAL and antes["confirmada"] is False
    desde = config.capacidad(date(2026, 12, 1))
    assert desde["camas"] == 74 and desde["confirmada"] is True


def test_en_diciembre_75_pacientes_es_censo_incoherente():
    from datetime import date

    dic = date(2026, 12, 29)
    censo = [RegistroOrbit(cama=f"{u}{i}", unidad=u, fecha=dic, ocupada=True)
             for u, n in config.capacidad(dic)["por_unidad"].items() for i in range(n)]
    assert len(censo) == 74
    assert calcular(conciliar(dic, censo, [], []))["censo_coherente"] is True
    extra = RegistroOrbit(cama="X1", unidad="SIN UNIDAD", fecha=dic, ocupada=True)
    assert calcular(conciliar(dic, censo + [extra], [], []))["censo_coherente"] is False


def test_en_diciembre_se_valida_cada_unidad():
    from datetime import date

    dic = date(2026, 12, 29)
    assert sum(config.capacidad(dic)["por_unidad"].values()) == 74
    censo = [RegistroOrbit(cama=f"Q{i}", unidad="UCI Quirúrgica", fecha=dic, ocupada=True) for i in range(9)]
    resultado = conciliar(dic, censo, [], [])
    assert any("Quirurgica: 9 pacientes ocupando 8" in d.detalle for d in resultado.discrepancias)
    assert calcular(resultado)["censo_coherente"] is False
    assert calcular(conciliar(dic, censo[:8], [], []))["censo_coherente"] is True
