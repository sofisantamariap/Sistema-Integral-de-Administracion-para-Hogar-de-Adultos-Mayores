import pytest

import conexion


@pytest.fixture
def connection_config(tmp_path, monkeypatch):
    path = tmp_path / '.env'
    path.write_text('DB_USER=CUENTA_ARCHIVO\nDB_PASSWORD=clave_archivo\nDB_HOST=localhost\n', encoding='utf-8')
    monkeypatch.setattr(conexion, 'RUTA_ENV', path)
    for name in ('DB_USER', 'DB_PASSWORD', 'DB_HOST', 'DB_PORT', 'DB_SERVICE'):
        monkeypatch.delenv(name, raising=False)
    captured = {}
    monkeypatch.setattr(conexion.oracledb, 'connect', lambda **values: captured.update(values) or captured)
    return captured


def test_configuracion_archivo_sin_variables(connection_config):
    result = conexion.obtener_conexion()
    assert result['user'] == 'CUENTA_ARCHIVO'
    assert result['password'] == 'clave_archivo'


def test_archivo_utf8_con_bom(connection_config):
    conexion.RUTA_ENV.write_text('DB_USER=CUENTA_BOM\nDB_PASSWORD=clave_bom\n', encoding='utf-8-sig')
    assert conexion.obtener_conexion()['user'] == 'CUENTA_BOM'


def test_credenciales_ingresadas_tienen_prioridad(connection_config, monkeypatch):
    monkeypatch.setenv('DB_USER', 'CUENTA_CONSOLA')
    monkeypatch.setenv('DB_PASSWORD', ' clave con espacios ')
    result = conexion.obtener_conexion()
    assert result['user'] == 'CUENTA_CONSOLA'
    assert result['password'] == ' clave con espacios '


def test_clave_vacia_no_usa_una_antigua(connection_config, monkeypatch):
    monkeypatch.setenv('DB_PASSWORD', '')
    with pytest.raises(ValueError, match='Faltan'):
        conexion.obtener_conexion()
    assert connection_config == {}


@pytest.mark.parametrize('value', ['0', '65536', 'texto'])
def test_puerto_invalido(connection_config, monkeypatch, value):
    monkeypatch.setenv('DB_PORT', value)
    with pytest.raises(ValueError, match='puerto'):
        conexion.obtener_conexion()
