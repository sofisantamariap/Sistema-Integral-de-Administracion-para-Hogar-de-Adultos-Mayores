"""Permite probar roles sin iniciar toda la aplicación."""
import os
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta
from flask import Flask, request, session, redirect, render_template
from werkzeug.security import check_password_hash, generate_password_hash
from conexion import obtener_conexion
from roles.api import register_roles
from roles.service import rows


def create_app(connection_factory=obtener_conexion):
    app = Flask(__name__, template_folder='roles/templates', static_folder=None)
    app.config.update(SECRET_KEY=os.environ.get('FLASK_SECRET_KEY') or secrets.token_hex(32),
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Strict',
                      SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE') == '1',
                      PERMANENT_SESSION_LIFETIME=timedelta(minutes=30), MAX_CONTENT_LENGTH=32768)
    register_roles(app, connection_factory)
    attempts = defaultdict(deque)
    dummy_hash = generate_password_hash(secrets.token_hex(24))

    @app.get('/')
    def root():
        return redirect('/roles/' if session.get('id_usuario') else '/login')

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        session.setdefault('login_csrf', secrets.token_urlsafe(32))
        error = None
        if request.method == 'POST':
            if not secrets.compare_digest(session['login_csrf'].encode(), request.form.get('csrf', '').encode()):
                return render_template('login.html', error='Recargue la página e intente nuevamente.'), 403
            key = request.remote_addr or 'local'
            now = time.monotonic()
            bucket = attempts[key]
            while bucket and now - bucket[0] > 300:
                bucket.popleft()
            if len(bucket) >= 5:
                return render_template('login.html', error='Espere cinco minutos antes de volver a intentar.'), 429
            bucket.append(now)
            username = request.form.get('usuario', '').strip()[:50]
            password = request.form.get('contrasena', '')
            try:
                with connection_factory() as connection, connection.cursor() as cursor:
                    users = rows(cursor, 'SELECT id_usuario,contrasena,estado FROM usuarios WHERE nombre_usuario=:nombre', nombre=username)
                user = users[0] if users else None
                hashed = user['contrasena'] if user else dummy_hash
                try:
                    valid = check_password_hash(hashed, password)
                except (ValueError, TypeError):
                    valid = False
                if valid and user and user['estado'] == 'ACTIVO':
                    session.clear()
                    session['id_usuario'] = int(user['id_usuario'])
                    session['roles_csrf'] = secrets.token_urlsafe(32)
                    session.permanent = True
                    attempts.pop(key, None)
                    return redirect('/roles/')
                error = 'Usuario o contraseña incorrectos, o cuenta inactiva.'
            except Exception:
                app.logger.error('No fue posible consultar Oracle durante el inicio de sesión.')
                return render_template('login.html', error='Oracle no está disponible. Revise la conexión local.'), 503
        return render_template('login.html', error=error)

    @app.post('/logout')
    def logout():
        token = session.get('roles_csrf', '')
        if not token or not secrets.compare_digest(token.encode(), request.headers.get('X-CSRF-Token', '').encode()):
            return {'error': 'Recargue la página.'}, 403
        session.clear()
        return {'ok': True}

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        return response

    return app


if __name__ == '__main__':
    create_app().run(host='127.0.0.1', port=5000, debug=False)
