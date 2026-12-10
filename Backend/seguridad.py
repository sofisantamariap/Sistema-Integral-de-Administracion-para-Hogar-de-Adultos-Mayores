"""Protecciones generales de la aplicación.

- Límite de intentos (inicio de sesión y recuperación de contraseña) para frenar
  ataques de fuerza bruta.
- Encabezados de seguridad en todas las respuestas.
- Páginas: solo se abren las que el rol de la persona permite.
- Errores de la API sin detalles internos.
"""
import threading
import time
from collections import defaultdict, deque

from flask import jsonify, request


class LimiteIntentos:
    """Cuenta intentos fallidos por clave dentro de una ventana de tiempo (en memoria)."""

    def __init__(self, maximo, segundos):
        self.maximo = maximo
        self.segundos = segundos
        self._intentos = defaultdict(deque)
        self._candado = threading.Lock()

    def _limpiar(self, clave, ahora):
        cola = self._intentos[clave]
        while cola and ahora - cola[0] > self.segundos:
            cola.popleft()
        if not cola:
            self._intentos.pop(clave, None)
        return cola

    def bloqueado(self, clave):
        with self._candado:
            return len(self._limpiar(clave, time.monotonic())) >= self.maximo

    def fallo(self, clave):
        with self._candado:
            ahora = time.monotonic()
            self._limpiar(clave, ahora)
            self._intentos[clave].append(ahora)

    def reiniciar(self, clave):
        with self._candado:
            self._intentos.pop(clave, None)

    def vaciar(self):
        with self._candado:
            self._intentos.clear()


def ip_cliente():
    return request.remote_addr or 'local'


ENCABEZADOS = {
    'X-Content-Type-Options': 'nosniff',
    'X-Frame-Options': 'DENY',
    'Referrer-Policy': 'same-origin',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
    'Cross-Origin-Opener-Policy': 'same-origin',
}


def init_app(app):
    @app.after_request
    def encabezados_seguridad(respuesta):
        for nombre, valor in ENCABEZADOS.items():
            respuesta.headers.setdefault(nombre, valor)
        if request.path.startswith('/api/'):
            # Los datos personales no se guardan en la caché del navegador.
            respuesta.headers['Cache-Control'] = 'no-store'
        return respuesta

    def error_api(codigo, mensaje):
        def manejar(error):
            if request.path.startswith('/api/'):
                return jsonify(ok=False, error=mensaje), codigo
            return error
        return manejar

    def no_encontrado(error):
        if request.path.startswith('/api/'):
            return jsonify(ok=False, error='No se encontró lo solicitado.'), 404
        # Páginas: una pantalla en español con el estilo del sistema.
        from flask import render_template
        return render_template('no_encontrado.html'), 404

    app.register_error_handler(404, no_encontrado)
    app.register_error_handler(405, error_api(405, 'Operación no permitida.'))
    app.register_error_handler(413, error_api(413, 'La información enviada es demasiado grande.'))

    @app.errorhandler(500)
    def error_interno(error):
        app.logger.error('Error interno en %s', request.path)
        if request.path.startswith('/api/'):
            return jsonify(ok=False, error='Ocurrió un error inesperado. Intente de nuevo.'), 500
        return 'Ocurrió un error inesperado. Vuelva a intentarlo.', 500
