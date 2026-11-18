"""Carga de datos de demostración sobre SQLite: cuentas, solicitudes, residentes y Excel."""
import re
import sqlite3
import zipfile
from datetime import date, datetime

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

import cargar_datos_demo as carga
import datos_demo as demo


class Var:
    def __init__(self):
        self.valor = None

    def getvalue(self):
        return [self.valor]


class Cursor:
    """Imita lo necesario de oracledb, incluido el catálogo de columnas de Oracle."""

    def __init__(self, con):
        self.con = con
        self.raw = con.cursor()
        self.siguiente = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def var(self, _tipo):
        return Var()

    def execute(self, sql, **params):
        if 'user_tab_columns' in sql:
            tabla = params['t'].lower()
            self.siguiente = [(f[1].upper(),) for f in self.con.execute(f'PRAGMA table_info({tabla})')]
            return
        if 'FROM user_tables' in sql:
            existe = self.con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (params['t'].lower(),)).fetchone()
            self.siguiente = [(1,)] if existe else []
            return
        if 'user_tab_identity_cols' in sql:
            self.siguiente = [(1,)] if params['c'] in ('ID_USUARIO', 'ID_COLABORADOR') else []
            return
        self.siguiente = None
        sql = sql.replace('SYSTIMESTAMP', 'CURRENT_TIMESTAMP').replace('NVL(', 'IFNULL(')
        sql = re.sub(r'FETCH FIRST (\d+) ROWS ONLY', r'LIMIT \1', sql)
        destino = None
        coincide = re.search(r'RETURNING\s+(\w+)\s+INTO\s+:(\w+)', sql)
        if coincide:
            destino = params.pop(coincide.group(2))
            sql = sql[:coincide.start()]
        params = {k: (v.isoformat(sep=' ') if isinstance(v, datetime) else v.isoformat() if isinstance(v, date) else v)
                  for k, v in params.items()}
        self.raw.execute(sql, params)
        if destino is not None:
            destino.valor = self.raw.lastrowid

    @property
    def description(self):
        return self.raw.description

    def fetchone(self):
        if self.siguiente is not None:
            return self.siguiente[0] if self.siguiente else None
        return self.raw.fetchone()

    def fetchall(self):
        if self.siguiente is not None:
            return self.siguiente
        return self.raw.fetchall()


class Conexion:
    def __init__(self, raw):
        self.raw = raw

    def cursor(self):
        return Cursor(self.raw)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def base(tmp_path):
    con = sqlite3.connect(tmp_path / 'demo.sqlite')
    con.executescript('''
        CREATE TABLE usuarios (id_usuario INTEGER PRIMARY KEY, nombre_completo TEXT, identificacion TEXT UNIQUE,
            correo TEXT UNIQUE, telefono TEXT, nombre_usuario TEXT UNIQUE, contrasena TEXT, estado TEXT,
            id_colaborador INTEGER);
        CREATE TABLE roles (id_rol INTEGER PRIMARY KEY, nombre_rol TEXT, estado TEXT);
        CREATE TABLE usuarios_roles (id_usuario INTEGER, id_rol INTEGER);
        CREATE TABLE permisos (id_permiso INTEGER PRIMARY KEY, nombre_permiso TEXT);
        CREATE TABLE roles_permisos (id_rol INTEGER, id_permiso INTEGER);
        CREATE TABLE solicitudes_cuenta (id_solicitud INTEGER PRIMARY KEY, nombre_completo TEXT, identificacion TEXT,
            correo TEXT, telefono TEXT, nombre_usuario TEXT, contrasena TEXT, rol_solicitado TEXT,
            estado TEXT, fecha_solicitud TEXT DEFAULT CURRENT_TIMESTAMP, fecha_resolucion TEXT, observacion TEXT,
            id_usuario_creado INTEGER);
        CREATE TABLE colaboradores (id_colaborador INTEGER PRIMARY KEY, nombre_completo TEXT, identificacion TEXT,
            fecha_nacimiento TEXT, direccion TEXT, telefono TEXT, correo TEXT, puesto TEXT, fecha_ingreso TEXT,
            estado TEXT, horario TEXT, dias_laborales TEXT, horario_desde TEXT, salario_mensual REAL);
        CREATE TABLE adultos_mayores (codigo_paciente INTEGER, nombre_completo TEXT, identificacion TEXT,
            fecha_nacimiento TEXT, edad INTEGER, genero TEXT, nacionalidad TEXT, direccion TEXT, telefono TEXT,
            correo TEXT, fotografia TEXT, estado_civil TEXT, tipo_sangre TEXT, estado TEXT);
        INSERT INTO roles VALUES (1, 'Administrador', 'ACTIVO'), (2, 'Colaborador', 'ACTIVO'), (3, 'Empleado', 'ACTIVO'),
            (4, 'Secretario', 'ACTIVO'), (5, 'Funcionario', 'ACTIVO'), (6, 'Visitante', 'ACTIVO');
        INSERT INTO permisos VALUES (1, 'usuarios.roles');
        INSERT INTO roles_permisos VALUES (1, 1);
    ''')
    # Administradoras (cédulas temporales), personal de prueba "quemado" y una cuenta de prueba.
    clave = generate_password_hash('Clave1234')
    con.executemany("INSERT INTO usuarios VALUES (?, ?, ?, ?, NULL, ?, ?, 'ACTIVO', NULL)", [
        (1, 'Alice Alvarado González', '118320284', 'alice@ufide.ac.cr', 'aalvarado', clave),
        (2, 'Sofía Santamaría Portuguez', '000000001', 'sofi@ufide.ac.cr', 'ssantamaria', clave),
    ])
    con.execute("INSERT INTO colaboradores (id_colaborador, nombre_completo, identificacion, correo, telefono, puesto, estado) "
                "VALUES (7, 'Daniela Alfaro Quesada', '000100006', 'dalfaro@ejemplo.com', '88000006', 'Enfermera', 'ACTIVO')")
    con.execute("INSERT INTO usuarios VALUES (3, 'Daniela Alfaro Quesada', '000100006', 'dalfaro@ejemplo.com', '88000006', "
                "'dalfaro', 'x', 'ACTIVO', 7)")
    con.execute("INSERT INTO usuarios VALUES (4, 'Prueba Uno', '1111', 'p1@x.com', NULL, 'prueba1', 'x', 'INACTIVO', NULL)")
    con.execute("INSERT INTO usuarios VALUES (5, 'Otra Persona', '999999999', 'otra@x.com', NULL, 'esalas', 'x', 'ACTIVO', NULL)")
    con.executemany('INSERT INTO usuarios_roles VALUES (?, ?)', [(1, 1), (2, 1), (3, 3), (4, 5), (5, 6)])
    con.commit()
    yield con
    con.close()


ADMINS = [{'usuario': 'ssantamaria', 'cedula': '119680253', 'contrasena': 'Fundacion.Sofia26'},
          {'usuario': 'aalvarado', 'cedula': '118320284', 'contrasena': 'Fundacion.Alice26'}]


def test_carga_completa_y_repetible(base, tmp_path):
    respuestas = []
    reg = carga.cargar(Conexion(base), preguntar=lambda texto: respuestas.append(texto) or 's',
                       hoy=date(2026, 11, 11), admins=ADMINS)
    roles = dict(base.execute('''SELECT u.nombre_usuario, r.nombre_rol FROM usuarios u
        JOIN usuarios_roles ur ON ur.id_usuario = u.id_usuario JOIN roles r ON r.id_rol = ur.id_rol'''))
    filas = {fila[2]: fila for fila in reg.usuarios}

    # Administradoras: cédula real, sin cambiar su contraseña ni sus demás datos.
    assert base.execute("SELECT identificacion FROM usuarios WHERE id_usuario = 2").fetchone()[0] == '119680253'
    assert check_password_hash(base.execute("SELECT contrasena FROM usuarios WHERE id_usuario = 2").fetchone()[0], 'Clave1234')
    assert filas['ssantamaria'][0] == 'Administración' and filas['ssantamaria'][3] == 'Fundacion.Sofia26 (si no la ha cambiado)'
    assert base.execute("SELECT correo FROM usuarios WHERE id_usuario = 1").fetchone()[0] == 'alice@ufide.ac.cr'

    # Personal "quemado": conserva nombre, usuario y puesto; recibe cédula, correo, teléfono y clave realistas.
    usuario, colaborador = base.execute('''SELECT u.identificacion || '|' || u.correo || '|' || u.telefono,
        c.identificacion || '|' || c.correo || '|' || c.telefono FROM usuarios u
        JOIN colaboradores c ON c.id_colaborador = u.id_colaborador WHERE u.id_usuario = 3''').fetchone()
    cedula, correo, telefono = usuario.split('|')
    assert usuario == colaborador  # la ficha de colaborador queda igual que la cuenta
    assert re.fullmatch(r'[1-7]\d{8}', cedula) and correo == 'daniela.alfaro@fundacionmaria.test'
    assert re.fullmatch(r'[678]\d{3}-\d{4}', telefono)
    assert filas['dalfaro'][0] == 'Personal' and filas['dalfaro'][8] == 'Enfermera'
    assert check_password_hash(base.execute("SELECT contrasena FROM usuarios WHERE id_usuario = 3").fetchone()[0],
                               filas['dalfaro'][3])
    # Nombre que no parece real: se cambia por uno de reserva y conserva su estado.
    renovada = base.execute('SELECT nombre_completo, estado FROM usuarios WHERE id_usuario = 4').fetchone()
    assert renovada == (demo.RESERVA[0], 'INACTIVO') and 'Antes se llamaba "Prueba Uno"' in filas['prueba1'][9]

    # Un usuario de la demostración que ya pertenece a otra persona no se toca.
    assert base.execute("SELECT nombre_completo FROM usuarios WHERE id_usuario = 5").fetchone()[0] == 'Otra Persona'
    assert any('esalas' in aviso for aviso in reg.avisos)
    assert roles['pquiros'] == 'Visitante'

    # 6 solicitudes pendientes, cada cuenta con rol Visitante mientras tanto.
    pendientes = base.execute("SELECT nombre_usuario FROM solicitudes_cuenta WHERE estado = 'PENDIENTE'").fetchall()
    assert len(pendientes) == carga.MAXIMO_POR_GRUPO and all(roles[u] == 'Visitante' for (u,) in pendientes)

    # Residentes con edad calculada.
    assert base.execute('SELECT COUNT(*) FROM adultos_mayores').fetchone()[0] == carga.MAXIMO_POR_GRUPO
    assert base.execute("SELECT edad FROM adultos_mayores WHERE identificacion = '103120458'").fetchone()[0] == 85

    claves = {fila[2]: fila[3] for fila in reg.usuarios if fila[0] != 'Administración'}
    assert all(re.search(r'[A-Za-z]', c) and re.search(r'\d', c) and len(c) >= 8 for c in claves.values())
    assert [fila[0] for fila in reg.usuarios][:2] == ['Administración', 'Administración']  # ordenado por tipo

    ruta = tmp_path / 'usuarios.xlsx'
    carga.escribir_excel(reg, ruta)
    with zipfile.ZipFile(ruta) as z:
        libro = z.read('xl/workbook.xml').decode()
        hojas = [z.read(n).decode() for n in sorted(z.namelist()) if n.startswith('xl/worksheets/')]
    # Una hoja por rol: resumen, administración, empleados, funcionarios, visitantes, solicitudes y residentes.
    for nombre in ('Resumen', 'Administración', 'Empleados', 'Visitantes', 'Solicitudes pendientes', 'Residentes'):
        assert f'name="{nombre}"' in libro
    empleados = next(h for h in hojas if 'dalfaro' in h)
    assert claves['dalfaro'] in empleados and 'vramirez' not in empleados

    # Segunda vez: no duplica, no vuelve a renovar y conserva las filas del Excel anterior.
    base.execute("UPDATE solicitudes_cuenta SET estado = 'RECHAZADA' WHERE nombre_usuario = 'vramirez'")
    base.commit()
    preguntas = []
    reg2 = carga.cargar(Conexion(base), preguntar=lambda t: preguntas.append(t) or 's', hoy=date(2026, 11, 12),
                        admins=ADMINS, anteriores=carga.filas_anteriores(ruta))
    assert not preguntas  # ya no quedan cuentas de prueba por renovar
    assert cedula == base.execute("SELECT identificacion FROM usuarios WHERE id_usuario = 3").fetchone()[0]
    assert {fila[2]: fila[3] for fila in reg2.usuarios}['dalfaro'] == claves['dalfaro']
    assert base.execute('SELECT COUNT(*) FROM adultos_mayores').fetchone()[0] == carga.MAXIMO_POR_GRUPO
    assert base.execute("SELECT COUNT(*) FROM solicitudes_cuenta WHERE estado = 'PENDIENTE'").fetchone()[0] == carga.MAXIMO_POR_GRUPO

    # --reiniciar-solicitudes las deja pendientes otra vez.
    carga.cargar(Conexion(base), reiniciar_solicitudes=True, preguntar=lambda texto: 'n', admins=ADMINS)
    assert base.execute("SELECT COUNT(*) FROM solicitudes_cuenta WHERE estado = 'PENDIENTE'").fetchone()[0] == carga.MAXIMO_POR_GRUPO


def test_actividad_de_practica(base):
    base.executescript('''
        CREATE TABLE asistencia (id_asistencia INTEGER PRIMARY KEY, id_colaborador INTEGER, fecha TEXT, hora_entrada TEXT,
            hora_salida TEXT, estado_asistencia TEXT);
        CREATE TABLE horas_extra (id_hora_extra INTEGER PRIMARY KEY, id_colaborador INTEGER, fecha TEXT, hora_inicio TEXT,
            hora_fin TEXT, tipo_horario TEXT, cantidad_horas REAL, categoria_motivo TEXT, motivo TEXT, observaciones TEXT,
            es_feriado INTEGER, estado_permiso TEXT, registrado_por INTEGER, fecha_registro TEXT, notificacion_leida INTEGER,
            valor_hora REAL, factor_pago REAL, pago_extra REAL, observacion_resolucion TEXT, resuelto_por INTEGER,
            fecha_resolucion TEXT);
        CREATE TABLE fm_visitas (id_visita INTEGER PRIMARY KEY, id_usuario INTEGER, residente TEXT, relacion TEXT, fecha TEXT,
            hora TEXT, personas INTEGER, nota TEXT, estado TEXT, fecha_solicitud TEXT);
        CREATE TABLE fm_visitas_horario (id_horario INTEGER PRIMARY KEY, dias TEXT);
        INSERT INTO fm_visitas_horario VALUES (1, '5,6');
        CREATE TABLE fm_ofrecimientos (id_ofrecimiento INTEGER PRIMARY KEY, id_usuario INTEGER, tipo TEXT, monto REAL,
            descripcion TEXT, metodo TEXT, fecha_entrega TEXT, estado TEXT, fecha_solicitud TEXT);
        CREATE TABLE fm_donaciones (id_donacion INTEGER PRIMARY KEY, donante TEXT, tipo TEXT, monto REAL, descripcion TEXT,
            fecha TEXT, metodo TEXT, creado_por INTEGER);
        CREATE TABLE fm_avisos (id_aviso INTEGER PRIMARY KEY, titulo TEXT, mensaje TEXT, fecha_inicio TEXT, fecha_fin TEXT,
            estado TEXT, creado_por INTEGER);
        INSERT INTO colaboradores (id_colaborador, nombre_completo, identificacion, estado, horario, dias_laborales,
            horario_desde, salario_mensual, fecha_ingreso)
            VALUES (20, 'Ana Prueba', '1', 'ACTIVO', '07:00 - 15:00', '0,1,2,3,4', '2026-11-11', 650000, '2020-01-01'),
                   (21, 'Luis Prueba', '2', 'ACTIVO', '22:00 - 06:00', '0,1,2,3,4,5,6', NULL, 735000, '2020-01-01'),
                   (22, 'Sin Horario', '3', 'ACTIVO', NULL, NULL, NULL, NULL, '2020-01-01');
    ''')
    base.commit()
    reg = carga.cargar(Conexion(base), preguntar=lambda t: 'n', hoy=date(2026, 11, 11), admins=[])
    asistencia = base.execute('SELECT id_colaborador, fecha, estado_asistencia FROM asistencia ORDER BY fecha').fetchall()
    ana = [f for f in asistencia if f[0] == 20 and f[1] < '2026-11-11']
    assert [f[1] for f in ana] == ['2026-11-02', '2026-11-03', '2026-11-04', '2026-11-05', '2026-11-06',
                                   '2026-11-09', '2026-11-10']  # desde el día 1, solo sus días laborales
    assert len([f for f in asistencia if f[0] == 21 and f[1] < '2026-11-11']) == 10
    # Quien no tenía horario recibe uno según su puesto (y salario mínimo), y ya tiene asistencia.
    assert base.execute('SELECT horario, salario_mensual FROM colaboradores WHERE id_colaborador = 22').fetchone() == ('08:00 - 16:00', 419755.8)
    # Hoy: unos marcaron (puntual o tarde) y otros todavía no; nunca marcas futuras.
    hoy = [f for f in asistencia if f[1] == '2026-11-11']
    assert all(f[2] in ('PUNTUAL', 'TARDANZA') for f in hoy)
    assert base.execute('SELECT horario_desde FROM colaboradores WHERE id_colaborador = 20').fetchone()[0] == '2026-11-01'
    horas = base.execute('SELECT estado_permiso, pago_extra, observacion_resolucion FROM horas_extra ORDER BY id_colaborador').fetchall()
    estados = [h[0] for h in horas]
    assert estados.count('PENDIENTE') >= 3 and all(h[1] > 0 for h in horas if h[0] == 'APROBADO')
    visitas = base.execute('SELECT fecha, estado FROM fm_visitas').fetchall()
    assert visitas and all(date.fromisoformat(f).weekday() in (5, 6) for f, _ in visitas)  # en días de visita
    assert base.execute('SELECT COUNT(*) FROM fm_ofrecimientos').fetchone()[0] == 3
    assert base.execute('SELECT COUNT(*) FROM fm_donaciones').fetchone()[0] == 5
    assert base.execute("SELECT COUNT(*) FROM fm_avisos WHERE estado = 'PUBLICADO'").fetchone()[0] == 1
    assert reg.actividad['horas_extra'] == len(horas)
    # Repetible: la segunda vez no duplica nada.
    carga.cargar(Conexion(base), preguntar=lambda t: 'n', hoy=date(2026, 11, 11), admins=[])
    assert base.execute('SELECT COUNT(*) FROM asistencia').fetchone()[0] == len(asistencia)
    # Al iniciar el sistema tampoco se duplica nada.
    from datos_practica_auto import asegurar_datos_practica
    visitas_antes = base.execute('SELECT COUNT(*) FROM fm_visitas').fetchone()[0]
    assert asegurar_datos_practica(lambda: Conexion(base), hoy=date(2026, 11, 11)) is not None
    assert base.execute('SELECT COUNT(*) FROM asistencia').fetchone()[0] == len(asistencia)
    assert base.execute('SELECT COUNT(*) FROM horas_extra').fetchone()[0] == len(horas)
    assert base.execute('SELECT COUNT(*) FROM fm_visitas').fetchone()[0] == visitas_antes
    assert base.execute('SELECT COUNT(*) FROM horas_extra').fetchone()[0] == len(horas)
    assert base.execute('SELECT COUNT(*) FROM fm_donaciones').fetchone()[0] == 5


def test_contrasenas_de_visitantes_se_mantienen(base, tmp_path):
    ruta = tmp_path / 'u.xlsx'
    reg = carga.cargar(Conexion(base), preguntar=lambda t: 'n', hoy=date(2026, 11, 11), admins=[])
    carga.escribir_excel(reg, ruta)
    antes = {f[2]: f[3] for f in reg.usuarios}
    reg2 = carga.cargar(Conexion(base), reiniciar_solicitudes=True, preguntar=lambda t: 'n', hoy=date(2026, 11, 12),
                        admins=[], anteriores=carga.filas_anteriores(ruta))
    despues = {f[2]: f[3] for f in reg2.usuarios}
    for usuario in ('pquiros', 'vramirez', 'cmurillo'):
        assert despues[usuario] == antes[usuario]  # el Excel anterior sigue sirviendo
    clave = base.execute("SELECT contrasena FROM usuarios WHERE nombre_usuario = 'pquiros'").fetchone()[0]
    assert check_password_hash(clave, antes['pquiros'])
