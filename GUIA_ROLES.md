# Roles y permisos

Permite crear y modificar roles, asignar y retirar permisos, activar o desactivar roles y asignarlos a usuarios. Los cambios se guardan en Oracle y quedan en el historial.

## Usar el módulo

- Seleccionar un rol y pulsar Editar datos para cambiar su nombre o descripción.
- Pulsar Modificar permisos, marcar o desmarcar las opciones e indicar el motivo.
- Usar Asignación de roles para asociar roles a usuarios existentes.
- Consultar Historial de cambios para revisar las modificaciones.

La configuración incluye Administrador, Empleado, Secretario, Funcionario y Colaborador. Los roles anteriores se conservan. Un rol inactivo no concede accesos y no se permite retirar al último administrador.

## Código y pruebas

El módulo está en `Backend/roles/`: `service.py` contiene las operaciones, `api.py` las rutas y `policy.py` el catálogo de permisos. La pantalla está en `templates/roles.html`; su diseño y acciones están en `static/`.

```powershell
.\.venv\Scripts\python.exe -m pytest Backend/tests -q
```

## Arranque desde una copia ZIP

En Windows, extraiga el ZIP y abra `Iniciar-Sistema.bat` desde la carpeta
extraída. Ingrese la contraseña del usuario Oracle `FUNDACION_MARIA` de
`localhost:1521/xepdb1`. Este arranque requiere que el esquema base ya exista.
El sistema prepara las tablas adicionales de Donaciones durante el inicio.

Para una presentación con una base de demostración, ejecute en la terminal
`.\Iniciar-Sistema.bat --demo`. El arranque habitual omite la carga de práctica.
