"""Datos de práctica automáticos al iniciar el sistema (para la demostración).

Al iniciar con iniciar_roles.py --demo o ejecutar este archivo directamente:
- Las administradoras quedan con su ficha de personal.
- Todo el personal activo tiene horario y salario.
- Se completa la asistencia del mes (hasta hoy), las solicitudes del equipo, horas extra,
  visitas, donaciones por recibir y un aviso, SOLO si todavía no existen.

No borra nada y no repite datos: si ya están, los deja como estén (por ejemplo, si una
solicitud se aprobó en la presentación, sigue aprobada).
"""
from datetime import date


def asegurar_datos_practica(factory, hoy=None):
    import actividad_demo
    import cargar_datos_demo as carga
    hoy = hoy or date.today()
    reg = carga.Registro()
    try:
        with factory() as conexion:
            with conexion.cursor() as cur:
                carga.preparar_personal(cur, reg, hoy)
                resumen = actividad_demo.cargar_actividad(cur, hoy, reg.avisos)
            conexion.commit()
    except Exception as error:  # nunca impide que el sistema arranque
        print(f'No se pudieron completar los datos de práctica: {error}')
        return None
    hechos = ', '.join(f'{k}: {v}' for k, v in resumen.items() if v)
    print('Datos de práctica al día.' + (f' Nuevos -> {hechos}' if hechos else ' No hacía falta agregar nada.'))
    for aviso in reg.avisos:
        print('  - ' + aviso)
    return resumen


if __name__ == '__main__':
    import getpass
    import os
    os.environ.setdefault('DB_USER', 'FUNDACION_MARIA')
    os.environ.setdefault('DB_HOST', '127.0.0.1')
    os.environ.setdefault('DB_PORT', '1521')
    os.environ.setdefault('DB_SERVICE', 'xepdb1')
    if not os.environ.get('DB_PASSWORD'):
        os.environ['DB_PASSWORD'] = getpass.getpass('Contraseña de Oracle FUNDACION_MARIA: ')
    from conexion import obtener_conexion
    asegurar_datos_practica(obtener_conexion)
