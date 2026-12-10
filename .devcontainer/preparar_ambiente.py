"""Prepara el ambiente de prueba (Codespaces) y arranca el sistema.

1. Espera a que Oracle del contenedor esté listo.
2. Si la base está vacía, crea las tablas y los catálogos (.devcontainer/db).
3. Carga personal, residentes, visitantes y actividad de demostración (datos ficticios).
4. Crea las cuentas de prueba, una por rol.
5. Inicia el sistema en el puerto 5000.

Se puede ejecutar varias veces: si la base ya tiene datos, solo arranca el sistema.
"""
import os
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BACKEND = RAIZ / 'Backend'
DB = Path(__file__).resolve().parent / 'db'
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

for clave, valor in (('DB_USER', 'FUNDACION_MARIA'), ('DB_PASSWORD', 'FundacionDemo2026'),
                     ('DB_HOST', 'db'), ('DB_PORT', '1521'), ('DB_SERVICE', 'XEPDB1')):
    os.environ.setdefault(clave, valor)

import oracledb  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from conexion import obtener_conexion  # noqa: E402

# Cuentas para revisar el sistema. Son de este ambiente de prueba, con datos ficticios.
CUENTAS = [
    # usuario, contraseña, rol, nombre, cédula, id de ficha de personal (None = sin ficha)
    ('profe.admin', 'Admin2026', 'Administrador', 'Laura Méndez Arias', '114560321', 24),
    ('profe.secretario', 'Secre2026', 'Secretario', 'Andrea Calderón Pérez', '115230478', 25),
    ('profe.funcionario', 'Funcio2026', 'Funcionario', 'Marco Esquivel Rojas', '113870265', 30),
    ('profe.colaborador', 'Colab2026', 'Colaborador', 'Ana Chaves Solís', '116340917', 31),
    ('profe.empleado', 'Emple2026', 'Empleado', 'Pablo Navarro Vargas', '117450682', 32),
    ('profe.visitante', 'Visita2026', 'Visitante', 'Rosa Jiménez Brenes', '118290534', None),
]
# Personal: id, nombre, cédula, puesto, ingreso, salario
PERSONAL = [
    (24, 'Laura Méndez Arias', '114560321', 'Administración', '2024-02-05', 650000),
    (25, 'Andrea Calderón Pérez', '115230478', 'Secretaria', '2024-06-17', 480000),
    (30, 'Marco Esquivel Rojas', '113870265', 'Encargado de mantenimiento', '2023-09-04', 410000),
    (31, 'Ana Chaves Solís', '116340917', 'Coordinadora de cuidado', '2022-11-14', 560000),
    (32, 'Pablo Navarro Vargas', '117450682', 'Auxiliar de enfermería', '2025-01-20', 470000),
    (42, 'Karla Vindas Mora', '119080243', 'Cocinera', '2024-03-11', 400000),
]
# Residentes extra para las visitas de demostración (datos_trimestre busca por nombre).
RESIDENTES_EXTRA = [
    ('Teresa Arias Cordero', '105230418', '1942-04-14', 'Femenino', 'Viuda', 'O+'),
    ('Francisco Solís Mena', '204180365', '1939-08-22', 'Masculino', 'Casado', 'A+'),
    ('Daniel Rosales Ulate', '106450231', '1944-12-02', 'Masculino', 'Soltero', 'B+'),
    ('Patricia Escobar Lobo', '303920817', '1946-03-30', 'Femenino', 'Divorciada', 'O-'),
]

# Datos de noviembre con el mismo formato de Backend/datos_trimestre.py.
NOVIEMBRE = {
    'DONACIONES': [
        ('2026-11-03', 'Supermercado La Esquina', 'EMPRESA', None, 'Arroz, frijoles, aceite y café para la cocina.', 'Entrega física', 'Alimentos', 'Alimentación'),
        ('2026-11-08', 'Familia Rojas Vindas', 'PERSONA', 35000, 'Aporte mensual de la familia.', 'SINPE Móvil', 'Dinero', 'Uso general'),
        ('2026-11-14', 'Iglesia San Rafael', 'EMPRESA', None, 'Cobijas y ropa de abrigo.', 'Entrega física', 'Ropa y calzado', 'Higiene y cuidado'),
        ('2026-11-20', 'Gabriela Montero Solano', 'PERSONA', 25000, 'Para la compra de medicamentos.', 'Transferencia', 'Dinero', 'Salud y medicamentos'),
        ('2026-11-27', 'Farmacia Santa Lucía', 'EMPRESA', None, 'Pañales para adulto y toallas húmedas.', 'Entrega física', 'Artículos de higiene', 'Higiene y cuidado'),
    ],
    'VISITAS': [
        ('esalas', 'Teresa', 'Familiar', '2026-11-07', '10:00', 2, 'CONFIRMADA', None),
        ('pquiros', 'Francisco', 'Nieto', '2026-11-14', '14:00', 2, 'CONFIRMADA', None),
        ('mhernandez', 'Daniel', 'Amigo', '2026-11-21', '11:00', 1, 'CONFIRMADA', 'Le llevo el periódico.'),
        ('esalas', 'Patricia', 'Familiar', '2026-11-28', '15:00', 2, 'RECHAZADA', None),
    ],
    'PERMISOS': [
        (25, 'PERMISO', 'MEDICO', '2026-11-10', '2026-11-10', 1, 'APROBADO', 'Control en el EBAIS.'),
        (32, 'VACACIONES', 'VACACIONES', '2026-11-23', '2026-11-24', 2, 'APROBADO', 'Viaje familiar.'),
    ],
    'HORAS': [
        (30, '2026-11-06', 60, 'Cobertura de turno', 'Esperó el relevo de la tarde.', 'APROBADO'),
        (31, '2026-11-18', 90, 'Actividad institucional', 'Apoyó el taller de memoria.', 'APROBADO'),
        (42, '2026-11-25', 60, 'Atención de residentes', 'Preparó la cena especial de cumpleaños.', 'PENDIENTE'),
    ],
    'OFRECIDAS': [], 'AVISOS': [], 'ASISTENCIA': {}, 'NOTICIAS': [], 'SERVICIOS': [], 'CONSULTAS': [],
}


def esperar_oracle(intentos=90):
    for _ in range(intentos):
        try:
            with obtener_conexion() as con, con.cursor() as cur:
                cur.execute('SELECT 1 FROM dual')
                return
        except oracledb.Error:
            time.sleep(5)
    raise RuntimeError('Oracle no respondió a tiempo.')


def sentencias(archivo):
    texto = archivo.read_text('utf-8')
    texto = '\n'.join(l for l in texto.splitlines() if not l.startswith(('SET ', '--')))
    for parte in re.split(r';\s*$', texto, flags=re.M):
        parte = parte.strip()
        if parte:
            yield parte


def crear_estructura(cur):
    for archivo in ('01_esquema.sql', '02_catalogos.sql'):
        for sql in sentencias(DB / archivo):
            cur.execute(sql)
    # Las tablas con identificador automático siguen después de los ids ya cargados.
    cur.execute("SELECT table_name, column_name FROM user_tab_identity_cols")
    for tabla, columna in cur.fetchall():
        cur.execute(f'ALTER TABLE "{tabla}" MODIFY "{columna}" GENERATED BY DEFAULT AS IDENTITY (START WITH LIMIT VALUE)')


def base_vacia(cur):
    cur.execute("SELECT COUNT(*) FROM user_tables WHERE table_name = 'USUARIOS'")
    return cur.fetchone()[0] == 0


def cargar_personal_y_cuentas(cur, hoy):
    for cid, nombre, cedula, puesto, ingreso, salario in PERSONAL:
        partes = nombre.lower().split()
        cur.execute("""INSERT INTO colaboradores (id_colaborador, nombre_completo, identificacion, correo, telefono,
                puesto, fecha_ingreso, estado, salario_mensual, horario_desde)
            VALUES (:id, :n, :c, :correo, :t, :p, :ing, 'ACTIVO', :s, :desde)""",
                    id=cid, n=nombre, c=cedula, correo=f'{partes[0]}.{partes[1]}@fundacionmaria.test',
                    t=f'8{cid:03d}-{cid * 37 % 10000:04d}', p=puesto, ing=date.fromisoformat(ingreso), s=salario,
                    desde=hoy - timedelta(days=90))
    for tabla, columna in (('COLABORADORES', 'ID_COLABORADOR'),):
        cur.execute(f'ALTER TABLE "{tabla}" MODIFY "{columna}" GENERATED BY DEFAULT AS IDENTITY (START WITH LIMIT VALUE)')
    for usuario, clave, rol, nombre, cedula, cid in CUENTAS:
        salida = cur.var(int)
        cur.execute("""INSERT INTO usuarios (nombre_completo, identificacion, correo, telefono, nombre_usuario,
                contrasena, estado, id_colaborador)
            VALUES (:n, :c, :correo, '8800-0000', :u, :h, 'ACTIVO', :cid) RETURNING id_usuario INTO :sal""",
                    n=nombre, c=cedula, correo=f'{usuario}@fundacionmaria.test', u=usuario,
                    h=generate_password_hash(clave), cid=cid, sal=salida)
        uid = int(salida.getvalue()[0])
        cur.execute("""INSERT INTO usuarios_roles (id_usuario, id_rol)
            SELECT :u, id_rol FROM roles WHERE nombre_rol = :r""", u=uid, r=rol)


def preparar_tablas_del_sistema():
    from roles.migrations import ensure_schema, migrate_policy
    ensure_schema(obtener_conexion)
    migrate_policy(obtener_conexion)
    from preparar_personal import preparar_personal
    from preparar_horas_extra import preparar_horas_extra
    from preparar_calculo_salarial import preparar_calculo_salarial
    from preparar_cuentas import preparar_cuentas
    from preparar_visitantes import preparar_visitantes
    from preparar_donaciones import preparar_donaciones
    from preparar_sitio import preparar_sitio
    from preparar_residentes import preparar_residentes
    for paso in (preparar_personal, preparar_horas_extra, preparar_calculo_salarial, preparar_cuentas,
                 preparar_visitantes, preparar_donaciones, preparar_sitio, preparar_residentes):
        paso(obtener_conexion)


def cargar_demostracion(hoy):
    import cargar_datos_demo
    with obtener_conexion() as con:
        cargar_datos_demo.cargar(con, preguntar=lambda _texto: 'n', hoy=hoy, admins=[], anteriores={})
        with con.cursor() as cur:
            for nombre, cedula, nacimiento, genero, civil, sangre in RESIDENTES_EXTRA:
                nac = date.fromisoformat(nacimiento)
                edad = hoy.year - nac.year - ((hoy.month, hoy.day) < (nac.month, nac.day))
                cur.execute("""INSERT INTO adultos_mayores (nombre_completo, identificacion, fecha_nacimiento, edad,
                        genero, nacionalidad, estado_civil, tipo_sangre, estado)
                    VALUES (:n, :c, :f, :e, :g, 'Costarricense', :ec, :ts, 'ACTIVO')""",
                            n=nombre, c=cedula, f=nac, e=edad, g=genero, ec=civil, ts=sangre)
            cargar_datos_demo.asignar_habitaciones(cur)
        con.commit()
    import datos_trimestre
    con = obtener_conexion()
    try:
        with con.cursor() as cur:
            datos_trimestre.agregar(cur)
            # Noviembre, que en la base original ya tenía datos y aquí estaría vacío.
            for nombre, valor in NOVIEMBRE.items():
                setattr(datos_trimestre, nombre, valor)
            datos_trimestre.agregar(cur)
        con.commit()
    finally:
        con.close()


def main():
    print('Esperando a Oracle...', flush=True)
    esperar_oracle()
    hoy = date.today()
    with obtener_conexion() as con, con.cursor() as cur:
        nueva = base_vacia(cur)
        if nueva:
            print('Creando tablas y catálogos...', flush=True)
            crear_estructura(cur)
            con.commit()
    preparar_tablas_del_sistema()
    if nueva:
        with obtener_conexion() as con, con.cursor() as cur:
            cargar_personal_y_cuentas(cur, hoy)
            con.commit()
        print('Cargando datos de demostración...', flush=True)
        cargar_demostracion(hoy)
    if '--solo-preparar' in sys.argv:
        return
    from app import app
    from Personal.cierre import iniciar_cierre
    iniciar_cierre(app)
    print('\nSistema listo en el puerto 5000.', flush=True)
    app.run(host='0.0.0.0', port=5000, debug=False)


if __name__ == '__main__':
    main()
