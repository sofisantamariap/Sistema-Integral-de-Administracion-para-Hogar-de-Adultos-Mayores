"""Procesa días terminados mientras el servidor está activo."""
from datetime import timedelta
from threading import Event, Thread

from conexion import obtener_conexion
from .api import close_days, now


def cerrar_pendientes():
    with obtener_conexion() as conexion:
        try:
            with conexion.cursor() as cursor:
                total = close_days(cursor, now().date() - timedelta(days=1))
            conexion.commit()
            return total
        except Exception:
            conexion.rollback()
            raise


def iniciar_cierre(app):
    if 'personal_cierre' in app.extensions:
        return
    cerrar_pendientes()
    stop = Event()

    def ejecutar():
        ultimo_dia = now().date()
        while not stop.wait(60):
            dia = now().date()
            if dia == ultimo_dia:
                continue
            try:
                cerrar_pendientes()
                ultimo_dia = dia
            except Exception:
                app.logger.exception('No se completó el cierre de asistencia. Se reintentará.')

    thread = Thread(target=ejecutar, name='cierre-asistencia', daemon=True)
    app.extensions['personal_cierre'] = stop
    thread.start()
