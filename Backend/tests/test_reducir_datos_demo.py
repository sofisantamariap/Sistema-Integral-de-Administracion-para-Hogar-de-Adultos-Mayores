"""Reducir los datos de práctica a 5 por grupo (sin tocar Administración)."""
import sqlite3

import pytest

import reducir_datos_demo as red


class Cur:
    """Cursor de SQLite con la misma forma de llamar que oracledb (parámetros con nombre)."""

    def __init__(self, con):
        self.c = con.cursor()

    def execute(self, sql, **params):
        self.c.execute(sql, params)

    def fetchall(self):
        return self.c.fetchall()

    def fetchone(self):
        return self.c.fetchone()

    @property
    def rowcount(self):
        return self.c.rowcount

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Conexion:
    def __init__(self, con):
        self.con = con

    def cursor(self):
        return Cur(self.con)

    def commit(self):
        self.con.commit()

    def rollback(self):
        self.con.rollback()


PK = {'USUARIOS': 'ID_USUARIO', 'COLABORADORES': 'ID_COLABORADOR', 'ADULTOS_MAYORES': 'CODIGO_PACIENTE',
      'FM_VISITAS': 'ID_VISITA', 'ASISTENCIA': 'ID_ASISTENCIA', 'SOLICITUDES_CUENTA': 'ID_SOLICITUD'}
# Llaves foráneas declaradas: (hija, columna, acepta vacío, columna del padre)
FK = {'USUARIOS': [('FM_VISITAS', 'RESUELTO_POR', 'Y', 'ID_USUARIO')]}


@pytest.fixture
def base(monkeypatch):
    con = sqlite3.connect(':memory:')
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, nombre_usuario TEXT, nombre_completo TEXT, id_colaborador INTEGER);
        CREATE TABLE roles (id_rol INTEGER PRIMARY KEY, nombre_rol TEXT);
        CREATE TABLE usuarios_roles (id_usuario INTEGER, id_rol INTEGER);
        CREATE TABLE solicitudes_cuenta (id_solicitud INTEGER PRIMARY KEY, id_usuario_creado INTEGER, estado TEXT);
        CREATE TABLE colaboradores (id_colaborador INTEGER PRIMARY KEY, nombre_completo TEXT);
        CREATE TABLE asistencia (id_asistencia INTEGER PRIMARY KEY, id_colaborador INTEGER);
        CREATE TABLE fm_visitas (id_visita INTEGER PRIMARY KEY, id_usuario INTEGER, resuelto_por INTEGER);
        CREATE TABLE adultos_mayores (codigo_paciente INTEGER PRIMARY KEY, nombre_completo TEXT);
        INSERT INTO roles VALUES (1, 'Administrador'), (2, 'Visitante'), (3, 'Empleado');
    ''')
    # Administradora (con ficha de personal 1)
    con.execute("INSERT INTO usuarios VALUES (1, 'admin', 'Administradora', 1)")
    con.execute('INSERT INTO usuarios_roles VALUES (1, 1)')
    con.execute("INSERT INTO colaboradores VALUES (1, 'Administradora')")
    # 8 visitantes: 2..9
    for i in range(2, 10):
        con.execute('INSERT INTO usuarios VALUES (?, ?, ?, NULL)', (i, f'visitante{i}', f'Visitante {i}'))
        con.execute('INSERT INTO usuarios_roles VALUES (?, 2)', (i,))
    # 7 empleados: 10..16, cada uno con su ficha de personal 2..8
    for i in range(10, 17):
        con.execute("INSERT INTO colaboradores VALUES (?, ?)", (i - 8, f'Empleado {i}'))
        con.execute('INSERT INTO usuarios VALUES (?, ?, ?, ?)', (i, f'empleado{i}', f'Empleado {i}', i - 8))
        con.execute('INSERT INTO usuarios_roles VALUES (?, 3)', (i,))
        con.execute('INSERT INTO asistencia (id_colaborador) VALUES (?)', (i - 8,))
    # 7 personas del personal sin cuenta: 9..15
    for c in range(9, 16):
        con.execute("INSERT INTO colaboradores VALUES (?, ?)", (c, f'Personal {c}'))
    # 2 solicitudes pendientes (entran como visitantes)
    for i in (17, 18):
        con.execute('INSERT INTO usuarios VALUES (?, ?, ?, NULL)', (i, f'solicitud{i}', f'Solicitud {i}'))
        con.execute('INSERT INTO usuarios_roles VALUES (?, 2)', (i,))
        con.execute("INSERT INTO solicitudes_cuenta (id_usuario_creado, estado) VALUES (?, 'PENDIENTE')", (i,))
    # Visitas: la del visitante 2 (se borra con él) y una del visitante 9 resuelta por el empleado 10
    con.execute('INSERT INTO fm_visitas VALUES (1, 2, NULL)')
    con.execute('INSERT INTO fm_visitas VALUES (2, 9, 10)')
    for c in range(1, 9):
        con.execute('INSERT INTO adultos_mayores VALUES (?, ?)', (c, f'Residente {c}'))
    con.commit()

    def existe(cur, tabla, columna):
        cur.c.execute(f'PRAGMA table_info({tabla})')
        return columna.lower() in [f[1].lower() for f in cur.c.fetchall()]

    monkeypatch.setattr(red, 'MAXIMO', 5)  # la prueba usa 5 por grupo
    monkeypatch.setattr(red, 'existe_columna', existe)
    monkeypatch.setattr(red, 'llave_primaria', lambda cur, tabla: PK.get(tabla))
    monkeypatch.setattr(red, 'hijas', lambda cur, tabla: FK.get(tabla, []))
    return con


def ids(con, sql):
    return sorted(f[0] for f in con.execute(sql).fetchall())


def test_deja_cinco_por_grupo_y_no_toca_administracion(base, capsys):
    resultado = red.ejecutar(Conexion(base), preguntar=lambda texto: 'BORRAR')
    assert resultado is not None
    # Administradora intacta, con su ficha.
    assert 1 in ids(base, 'SELECT id_usuario FROM usuarios') and 1 in ids(base, 'SELECT id_colaborador FROM colaboradores')
    # Visitantes: quedan los 5 más recientes.
    assert ids(base, 'SELECT id_usuario FROM usuarios_roles WHERE id_rol = 2 AND id_usuario < 17') == [5, 6, 7, 8, 9]
    # Las solicitudes pendientes se cuentan aparte (no se confunden con visitantes).
    assert {17, 18} <= set(ids(base, 'SELECT id_usuario FROM usuarios'))
    # Empleados: quedan 12..16; se borran 10 y 11 con su ficha y su asistencia.
    assert ids(base, 'SELECT id_usuario FROM usuarios_roles WHERE id_rol = 3') == [12, 13, 14, 15, 16]
    assert not {2, 3} & set(ids(base, 'SELECT id_colaborador FROM colaboradores'))
    assert ids(base, 'SELECT id_colaborador FROM asistencia') == [4, 5, 6, 7, 8]
    # Personal sin cuenta: quedan los 5 más recientes.
    assert ids(base, 'SELECT id_colaborador FROM colaboradores WHERE id_colaborador >= 9') == [11, 12, 13, 14, 15]
    # La visita del visitante borrado se borra; la que resolvió el empleado borrado queda, sin ese dato.
    assert base.execute('SELECT id_visita, resuelto_por FROM fm_visitas').fetchall() == [(2, None)]
    # Residentes: los 5 más recientes.
    assert ids(base, 'SELECT codigo_paciente FROM adultos_mayores') == [4, 5, 6, 7, 8]
    # Sin roles huérfanos.
    assert not base.execute('SELECT 1 FROM usuarios_roles WHERE id_usuario NOT IN (SELECT id_usuario FROM usuarios)').fetchall()


def test_sin_confirmacion_no_borra_nada(base):
    antes = base.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0]
    assert red.ejecutar(Conexion(base), preguntar=lambda texto: 'no') is None
    assert base.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0] == antes


def test_reiniciar_practica_vacia_asistencia(base, monkeypatch):
    import actividad_demo
    monkeypatch.setattr(actividad_demo, '_existe_tabla', lambda cur, tabla: tabla.upper() == 'ASISTENCIA')
    with Conexion(base).cursor() as cur:
        conteo = actividad_demo.reiniciar_practica(cur)
    assert conteo == {'ASISTENCIA': 7}
    assert base.execute('SELECT COUNT(*) FROM asistencia').fetchone()[0] == 0
    assert base.execute('SELECT COUNT(*) FROM colaboradores').fetchone()[0] == 15  # el personal no se toca
