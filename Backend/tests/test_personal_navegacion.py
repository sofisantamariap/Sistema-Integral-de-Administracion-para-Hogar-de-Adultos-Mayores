"""Prueba opcional de navegador contra la base aislada de personal."""
import json
import os
from pathlib import Path
import subprocess
from threading import Thread

import pytest
from flask import send_from_directory, session
from werkzeug.serving import make_server
from test_personal_asistencia import personal
from test_personal_vacaciones import vacaciones
from roles.navigation import allowed_pages


@pytest.mark.skipif(not os.getenv('PERSONAL_BROWSER_TESTS'), reason='Navegador opcional')
def test_personal_browser(vacaciones, tmp_path):
    personal = vacaciones
    client, _, _ = personal
    app = client.application
    root = Path(__file__).resolve().parents[2]
    app.add_url_rule('/paginas/<path:filename>', 'pages',
                     lambda filename: send_from_directory(root / 'paginas', filename))
    app.add_url_rule('/assets/<path:filename>', 'assets',
                     lambda filename: send_from_directory(root / 'assets', filename))
    app.add_url_rule('/api/sesion', 'test_session', lambda: dict(
        ok=True, nombre_completo='Cuenta de la prueba aislada', rol='Administrador',
        permisos=sorted(personal[2][session['id_usuario']]),
        paginas=allowed_pages(personal[2][session['id_usuario']])))
    own_cookie = client.get_cookie('session').value
    with client.session_transaction() as state:
        state['id_usuario'] = 1
    admin_cookie = client.get_cookie('session').value
    server = make_server('127.0.0.1', 0, app, threaded=True)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        settings = dict(url=f'http://127.0.0.1:{server.server_port}', ownCookie=own_cookie,
                        adminCookie=admin_cookie, output=str(tmp_path))
        result = subprocess.run([os.environ['PERSONAL_NODE'], str(Path(__file__).with_name('personal_navegacion.cjs'))],
                                input=json.dumps(settings), text=True, encoding='utf-8',
                                capture_output=True, timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        thread.join(timeout=5)
