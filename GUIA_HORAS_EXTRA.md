# Horas extra (Sprint 2)

Permite que cada colaborador registre sus horas extra y que Administración las revise, apruebe o rechace. El pago se calcula según el Código de Trabajo de Costa Rica y cada resolución queda notificada al colaborador.

## Pantallas

| Pantalla | Uso | Permisos |
|---|---|---|
| `paginas/horas-extra-registro.html` | El colaborador registra, edita o elimina sus horas pendientes; consulta su historial, el total mensual, las notificaciones y sus comprobantes. | `horas.propias.*` |
| `paginas/horas-extra.html` | Administración revisa las solicitudes por pestaña (pendientes, aprobadas, rechazadas, historial), filtra, aprueba o rechaza, registra horas para un colaborador, ve el detalle por colaborador y exporta a Excel (CSV). | `horas.consultar`, `horas.modificar`, `horas.desactivar`, `horas.aprobar`, `horas.reportar` |
| `paginas/horas-extra-comprobante.html?id=N` | Comprobante imprimible de horas aprobadas. | `horas.propias.exportar` o `horas.reportar` |
| `paginas/reportes-estadisticas.html` | Tarjeta "Horas extra del mes", tendencia de seis meses y exportación de las horas aprobadas del mes. | `horas.consultar` o `horas.reportar` |

Para registrar horas propias, la cuenta debe estar vinculada a un colaborador desde Gestión del personal.

## Reglas aplicadas

- **Tipo de hora extra:** diurna (5:00 a 19:00), nocturna (19:00 a 5:00) o mixta (incluye hasta 3 h 30 min nocturnas). Se asigna automáticamente según el horario.
- **Límite diario:** la jornada ordinaria del colaborador más sus horas extra no puede superar 12 horas por día.
- **Feriados:** el sistema decide si una fecha es feriado con el catálogo que registra Administración en `calculo-salarial.html` (pestaña Feriados). El formulario solo muestra el aviso; al aprobar se vuelve a revisar el catálogo.
- **Duplicados:** no se permite registrar un horario que coincida con otro registro pendiente o aprobado, ni con la jornada ordinaria del colaborador.
- **Fechas:** no se aceptan fechas futuras, horas que todavía no han ocurrido ni fechas anteriores al ingreso. El registro mínimo es de 15 minutos.
- **Edición y eliminación:** solo mientras el registro está pendiente.
- **Aprobación:** nadie puede aprobar sus propias horas. Para rechazar, la observación es obligatoria.
- **Cálculo salarial:** valor de la hora = salario mensual ÷ 30 ÷ horas de la jornada ordinaria (8 diurna, 7 mixta, 6 nocturna).
  - Hora extra: valor de la hora × 1,5 (tiempo y medio).
  - Hora extra en feriado: valor de la hora × 3.
  - El monto se guarda al aprobar, así que un cambio posterior de salario no modifica pagos ya aprobados.
- **Montos visibles:** el colaborador siempre ve los suyos; en la vista del equipo solo los ve quien tiene `horas.aprobar` o `personal.sensible`.

El salario mensual se registra en "Detalle por colaborador" (clic en el nombre dentro de `horas-extra.html`) y requiere `horas.aprobar` y `personal.sensible`.

## Base de datos

`Backend/sql/actualizar_horas_extra.sql` agrega lo que falta sin borrar registros:

- En `COLABORADORES`: la columna `SALARIO_MENSUAL`.
- En `HORAS_EXTRA`: las columnas de motivo, observaciones, feriado, datos de pago, revisión y notificación.
- Las validaciones de estado y tipo.
- Un índice por colaborador y fecha.

El script se aplica solo al iniciar con `Iniciar-Sistema.bat` o `iniciar_roles.py`. También se puede ejecutar manualmente en SQL Developer con F5.

## Código y pruebas

- `Backend/HorasExtra/calculo.py`: reglas de jornada y pago.
- `Backend/HorasExtra/api.py`: rutas `/api/horas-extra`.
- `assets/js/horas-extra-comun.js`: utilidades compartidas por las pantallas.

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest Backend/tests/test_horas_extra.py -q
```

# Cálculo salarial (Sprint 2: asistencia y cálculos)

`paginas/calculo-salarial.html` reúne el cálculo del mes a partir de lo que ya registra el sistema: asistencia, permisos, horas extra aprobadas y feriados.

| Pestaña | Uso | Permisos |
|---|---|---|
| Planilla del equipo | Salario bruto de cada colaborador activo, totales del mes, detalle imprimible y exportación a Excel (CSV). | `horas.aprobar` y `personal.sensible` |
| Mi cálculo | El colaborador consulta e imprime su propio cálculo. | `horas.propias.consultar` y cuenta vinculada |
| Feriados | Catálogo de feriados por año. Cualquiera lo consulta; solo Administración agrega o quita. | Gestión: `horas.aprobar` y `personal.sensible` |
| Recargo nocturno | Porcentaje adicional definido por la Fundación, con historial de cambios. | `horas.aprobar` y `personal.sensible` |

## Reglas del cálculo

- Salario diario = salario mensual ÷ 30. Si la persona ingresó durante el mes, solo se pagan los días desde su ingreso.
- **Ausencias:** cada ausencia injustificada descuenta un salario diario. No se descuentan las justificadas (permiso o vacaciones aprobadas) ni las que caen en feriado de pago obligatorio.
- **Feriado laborado:** un feriado de pago obligatorio trabajado se paga doble (Código de Trabajo, art. 152): se suma un salario diario adicional.
- **Recargo nocturno:** el Código de Trabajo compensa la jornada nocturna con una jornada más corta (6 h). La Fundación puede definir un porcentaje adicional; se aplica sobre las horas ordinarias laboradas entre las 19:00 y las 5:00 según las marcaciones. La política inicial es 0 %.
- **Horas extra:** se suma el monto guardado al aprobarlas (tiempo y medio, o triple en feriado).
- **Tardanzas:** se informan (cantidad y minutos); no generan rebajo.
- El resultado es **bruto**: no incluye cargas sociales ni impuesto sobre la renta.
- El cierre automático de asistencia ya no genera ausencias en feriados de pago obligatorio.

## Base de datos

`Backend/sql/actualizar_calculo_salarial.sql` crea, sin borrar nada, las tablas `FERIADOS` y `POLITICA_SALARIAL` (con la política inicial de 0 %). Se aplica solo al iniciar con `Iniciar-Sistema.bat` o `iniciar_roles.py`; también se puede ejecutar en SQL Developer con F5.

## Código y pruebas

- `Backend/Planilla/calculo.py`: reglas del cálculo mensual.
- `Backend/Planilla/feriados.py`: consulta del catálogo (la usan Horas extra y el cierre de asistencia).
- `Backend/Planilla/api.py`: rutas `/api/calculo-salarial`.

```powershell
.\.venv\Scripts\python.exe -m pytest Backend/tests/test_calculo_salarial.py Backend/tests/test_horas_extra.py Backend/tests/test_personal_asistencia.py -q
```
