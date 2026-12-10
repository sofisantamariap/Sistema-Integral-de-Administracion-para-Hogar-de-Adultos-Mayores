# Ambiente de prueba

El sistema se puede abrir en la nube con GitHub Codespaces, sin instalar nada. Trae su propia base de datos Oracle con datos de ejemplo (residentes, personal, donaciones, visitas, horas extra y asistencia de octubre a diciembre de 2026). No usa la base real de la fundación.

## Cómo abrirlo

1. Inicie sesión en GitHub.
2. En la página del repositorio, pulse el botón verde **Code**, pestaña **Codespaces**, y luego **Create codespace on main**.
3. Espere a que termine de prepararse. La primera vez tarda entre 5 y 10 minutos, porque instala Oracle y carga los datos.
4. Cuando el sistema esté listo se abre solo en una pestaña nueva. Si no se abre, vaya a la pestaña **Ports** (abajo), busque "Sistema Fundación María" (puerto 5000) y pulse el ícono del globo.

Si cierra el Codespace, puede volver a abrirlo desde **Code → Codespaces**; los datos se mantienen.

## Usuarios

| Rol | Usuario | Contraseña |
|---|---|---|
| Administrador | profe.admin | Admin2026 |
| Secretario | profe.secretario | Secre2026 |
| Funcionario | profe.funcionario | Funcio2026 |
| Colaborador | profe.colaborador | Colab2026 |
| Empleado | profe.empleado | Emple2026 |
| Visitante | profe.visitante | Visita2026 |

Estas cuentas existen solo en este ambiente de prueba.

## Si algo falla

Si al abrir el sistema aparece "HTTP ERROR 502":

1. Espere un par de minutos y vuelva a cargar la página. El sistema puede estar terminando de prepararse.
2. Si sigue igual, en el editor abra la pestaña **Puertos** (Ports, abajo), haga clic derecho sobre el 5000 y elija **Detener enrutamiento de puerto** (Stop Forwarding Port).
3. Pulse **Agregar puerto** (Add Port), escriba `5000` y pulse Enter.
4. Haga clic derecho sobre el 5000 y elija **Abrir en el navegador** (Open in Browser).

En la terminal del Codespace se puede ver el registro con `cat /tmp/sistema.log`. Para volver a empezar con los datos de ejemplo, elimine el Codespace y cree uno nuevo.
