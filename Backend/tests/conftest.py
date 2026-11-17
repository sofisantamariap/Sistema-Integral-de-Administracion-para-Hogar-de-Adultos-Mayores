import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


@pytest.fixture(autouse=True)
def _limites_limpios():
    """Cada prueba empieza sin intentos fallidos ni códigos de recuperación guardados."""
    try:
        import auth
    except Exception:
        yield
        return
    for limite in (auth.LIMITE_LOGIN_CUENTA, auth.LIMITE_LOGIN_EQUIPO,
                   auth.LIMITE_CODIGOS_CUENTA, auth.LIMITE_CODIGOS_EQUIPO):
        limite.vaciar()
    auth._CODIGOS.clear()
    yield
