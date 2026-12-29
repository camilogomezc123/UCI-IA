> Ejemplo con el tablero **sintético** de `datos_prueba/tablero.py` (ningún paciente es real). Generado con `python -m uci_control camas --tablero t.xlsx`.

# Egresos y traslados pendientes · 27/10/2026

Fuente: tablero de ORBIT sintético del 27/10/2026. 4 pacientes en la lista: 2 con traslado pendiente y 2 solo por llevar más de 5 días en UCI. 0 con algún plazo vencido.

Lista de trabajo para la ronda y el comité de camas. Cada egreso y cada traslado los decide el equipo médico. Plazos propuestos por el agente, pendientes de acuerdo en el comité de camas.

| Cama | Días UCI | Motivo | Causa de la demora | Responsable | Fecha límite | Plazo |
|---|---|---|---|---|---|---|
| U74 | 3 | ORBIT con criterio de hospitalización o alta | Sin barrera registrada | Médico UCI | 27/10 | Vence hoy |
| U75 | 1 | ORBIT con criterio de hospitalización o alta | Sin barrera registrada | Médico UCI | 27/10 | Vence hoy |
| U63 | 17 | 17 días en UCI (más de 5) | Estancia prolongada sin fecha esperada de egreso (además: Estudio o procedimiento pendiente) | Médico UCI | 27/10 | Vence hoy |
| U73 | 15 | 15 días en UCI (más de 5) | Estancia prolongada sin fecha esperada de egreso (además: Valoración de especialista pendiente) | Médico UCI | 27/10 | Vence hoy |

## Qué hacer con cada causa

- **U74** · Médico UCI: Definir el egreso en la ronda de la mañana o registrar la barrera (desde el 27/10, límite 27/10).
- **U75** · Médico UCI: Definir el egreso en la ronda de la mañana o registrar la barrera (desde el 27/10, límite 27/10).
- **U63** · Médico UCI: Revisar en la ronda el plan del paciente y registrar la fecha esperada de egreso (desde el 27/10, límite 27/10).
- **U63** · Médico UCI: Pedir hora confirmada hoy o hacerlo desde hospitalización (desde el 27/10, límite 28/10).
- **U73** · Médico UCI: Revisar en la ronda el plan del paciente y registrar la fecha esperada de egreso (desde el 27/10, límite 27/10).
- **U73** · Coordinación médica: Llamar al especialista; la valoración puede seguir en piso (desde el 27/10, límite 28/10).

## Por verificar

- **U75**: ORBIT tiene criterio de piso pero registra ventilación invasiva y vasoactivo: verificar el registro antes de gestionar el traslado
