# Diseño previo del agente y lo que se incorporó

Antes de este repositorio, la coordinación diseñó el agente en ChatGPT con el nombre **UCI Control AI**: reglas, subagentes y un prototipo web con datos simulados. En diciembre de 2026 se revisaron esas conversaciones (solo lectura) y se resumieron en un documento privado de la coordinación. Este archivo compara ese diseño con lo que ya hace el código, dice qué se incorporó y qué queda pendiente.

Aquí no hay cifras institucionales, nombres de personas ni datos de pacientes. Las cifras de referencia del resumen salieron de informes guardados en ChatGPT y no se han verificado en ORBIT, SIIS ni Finanzas, así que no entran al código.

## Reglas del diseño previo frente al código

| Regla del diseño previo | Estado en el código | Dónde |
|---|---|---|
| El agente informa y propone; el coordinador decide | Ya estaba | `orquestador.py` (instrucciones a Claude y verificación de cada prioridad) |
| Cada dato con su fuente y su fecha de corte | **Nuevo**: sección «Fuentes y corte» en el informe Markdown, JSON y HTML | `pendientes.py`, `informe.py` |
| Decir qué falta en lugar de inventarlo | **Nuevo**: sección «Datos por confirmar». Sin archivo de cargos, R12, R13 y R16 ya no se evalúan y sus cifras quedan «sin calcular», no en cero (antes cada cama salía «sin cargo de estancia») | `pendientes.py`, `conciliacion/`, `indicadores.py` |
| Egreso proyectado no es cama libre | Ya separados en el plan de camas: camas libres y egresos esperados son campos distintos, y la brecha del día se presenta como pronóstico. Ahora también es regla explícita para Claude | `camas/capacidad.py`, `orquestador.py` |
| Productividad, facturación, ingreso reconocido, recaudo y costo no son intercambiables | **Nuevo**: cada cifra financiera dice su naturaleza (costo estimado, facturación no registrada, facturación expuesta a glosa) | `indicadores.py` (`financiero.naturaleza`), `informe.py` |
| Calcular con código y después interpretar | Ya estaba: indicadores y reglas determinísticos, Claude solo redacta y ordena | `indicadores.py`, `conciliacion/` |
| Rechazar un censo incoherente (por ejemplo 22 pacientes en 20 camas) | **Nuevo**: regla R18. Cama repetida o más pacientes que camas habilitadas: alerta crítica y la ocupación no se calcula. Si la capacidad no está confirmada, superarla es un aviso para confirmarla | `coherencia.py` |
| No ordenar interconsultas, antibióticos, líquidos, diálisis ni traslados | Ya estaba («no das órdenes médicas»); ahora con la lista explícita | `orquestador.py` |
| No liberar camas ni modificar ORBIT o SIIS | Ya se cumplía (los conectores solo leen); ahora también es regla explícita | `conectores/`, `orquestador.py` |
| Sin nombres ni cédulas en informes | Ya estaba | `privacidad.py`, seudónimo con sal en `orbit_tablero.py` |
| No guardar contraseñas | Ya estaba (R17 descarta las líneas y alerta) | `conectores/entregas.py` |
| No mostrar probabilidades de modelos sin validar con datos propios | Los modelos de trayectoria y egreso diario se validan con los egresos de la clínica. **Ajuste**: la mortalidad por SOFA se rotula como referencia de la literatura, sin calibrar localmente | `prediccion/riesgo.py`, `prediccion/sugerencias.py` |

## Subagentes del diseño previo frente a los módulos

| Subagente | Módulo actual | Qué falta |
|---|---|---|
| Orquestador | `orquestador.py`, `diario.py` | Nada estructural |
| Ocupación | `camas/`, `prediccion/ocupacion.py`, `coherencia.py` | Capacidad habilitada confirmada, por unidad (P01) |
| Egresos | `camas/` (criterios de alta, barreras, plan del día) | Línea base de demoras de egreso para medir la meta |
| Calidad | `conciliacion/` (R01 a R18) | Indicadores de adherencia (ICU Liberation, Código Sepsis) y CAM (P06) |
| Financiero | `conectores/costos.py`, `indicadores.py` | Productividad, ingreso reconocido, recaudo y presupuesto no tienen conector. Hoy solo se leen cargos |
| Predicción clínica | `prediccion/` | Mortalidad necesita el estado al egreso; deterioro y reingreso necesitan desenlaces |

El formato de salida pedido (resumen ejecutivo, indicadores calculados, problemas, acciones con responsable y datos por confirmar) queda completo con la sección «Datos por confirmar».

## Contradicciones y pendientes

El agente no los resuelve: los lista. Los de la tabla están en `PENDIENTES_INSTITUCIONALES` (`uci_control/pendientes.py`).

| Id | Tema | Qué hay que confirmar | Quién |
|---|---|---|---|
| P01 | Capacidad | 66 camas (caso de negocio), 68 operativas (Torre) o 74 (censo ORBIT e inventario). El código usa 66 y la marca «por confirmar» | Coordinación médica |
| P02 | Meta de estancia media | 5 a 6 días o 5 a 7 | Coordinación / Calidad |
| P03 | Cifras financieras | Las de referencia no están verificadas en la fuente; en el repositorio son ilustrativas | Finanzas |
| P04 | Periodo de productividad | El filtro de fechas del reporte salió vacío | Facturación / Sistemas |
| P05 | Criterio UCI en ORBIT | No aparece diligenciado: sin él no hay indicador de pertinencia | Coordinación / ORBIT |
| P06 | Delirium (CAM) | No visible para la mayoría de pacientes | Enfermería |
| P07 | Autorización de uso de datos | Falta para que un agente procese datos clínicos reales | Gerencia / Jurídica |
| P08 | Responsables | Titular y suplente por proyecto | Coordinación médica |

Otras contradicciones del resumen que no afectan el código hoy: número de consolas de ECMO, nombre del programa post-UCI (PosUCI 360 o RECUPERA-UCI) y el valor del aporte de un patrocinador al curso.

## Cómo cargar la capacidad confirmada

En el JSON de `UCI_PARAMETROS`, fuera del repositorio:

```json
{
  "CAMAS_UCI_TOTAL": 0,
  "CAPACIDAD_CONFIRMADA": true,
  "FUENTE_CAPACIDAD": "documento y fecha de corte",
  "CAMAS_POR_UNIDAD": {"NOMBRE DE LA UNIDAD": 0}
}
```

Con `CAPACIDAD_CONFIRMADA` en `true`, un censo que supere la capacidad deja de ser un aviso y pasa a alerta crítica.

## Lo que no se revisó

Faltaron 53 conversaciones por un bloqueo temporal de ChatGPT, entre ellas las de costos y rentabilidad, manual de ORBIT, mortalidad, turnos y glosas. Pueden cambiar la tabla del subagente financiero y la de pendientes.
