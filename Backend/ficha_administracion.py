"""Ficha de personal para las administradoras.

Una administradora también es parte del personal: marca asistencia, pide permisos y registra
horas extra. Si su cuenta todavía no tiene ficha, se le crea una (puesto "Administración",
horario de lunes a viernes de 8:00 a 16:00 y salario mínimo de licenciatura 2026) y se vincula.
Así nunca le aparece "Su cuenta no está vinculada".
"""
from datetime import date, timedelta

HORARIO = '08:00 - 16:00'
DIAS = '0,1,2,3,4'
SALARIO = 796921.00   # salario mínimo 2026, licenciatura universitaria (Decreto 45303-MTSS)


def _uno(cur, sql, **params):
    cur.execute(sql, **params)
    return cur.fetchone()


def es_administradora(cur, id_usuario):
    return bool(_uno(cur, """SELECT 1 FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
        WHERE ur.id_usuario = :u AND UPPER(r.nombre_rol) = 'ADMINISTRADOR'""", u=id_usuario))


def ficha_de_administradora(cur, id_usuario, hoy=None):
    """Devuelve el id_colaborador de una administradora (creando la ficha si falta) o None."""
    if not es_administradora(cur, id_usuario):
        return None
    usuario = _uno(cur, """SELECT id_colaborador, nombre_completo, identificacion, correo, telefono
        FROM usuarios WHERE id_usuario = :u""", u=id_usuario)
    if not usuario:
        return None
    if usuario[0]:
        return int(usuario[0])
    _, nombre, cedula, correo, telefono = usuario
    hoy = hoy or date.today()
    fila = _uno(cur, 'SELECT id_colaborador FROM colaboradores WHERE identificacion = :c', c=cedula) if cedula else None
    if fila:
        cid = int(fila[0])
    else:
        cur.execute("SELECT LOWER(column_name) FROM user_tab_columns WHERE table_name = 'COLABORADORES'")
        existentes = {f[0] for f in cur.fetchall()}
        datos = {'nombre_completo': nombre, 'identificacion': cedula or f'ADM-{id_usuario}', 'correo': correo,
                 'telefono': telefono, 'puesto': 'Administración', 'fecha_ingreso': hoy - timedelta(days=400),
                 'estado': 'ACTIVO', 'horario': HORARIO, 'dias_laborales': DIAS,
                 'horario_desde': hoy.replace(day=1), 'salario_mensual': SALARIO}
        datos = {k: v for k, v in datos.items() if k in existentes}
        automatico = _uno(cur, """SELECT 1 FROM user_tab_identity_cols
            WHERE table_name = 'COLABORADORES' AND column_name = 'ID_COLABORADOR'""")
        if not automatico:
            datos['id_colaborador'] = int(_uno(cur, 'SELECT NVL(MAX(id_colaborador), 0) + 1 FROM colaboradores')[0])
        nuevo = cur.var(int)
        cur.execute(f"INSERT INTO colaboradores ({', '.join(datos)}) VALUES ({', '.join(':' + k for k in datos)}) "
                    'RETURNING id_colaborador INTO :nuevo_id', **datos, nuevo_id=nuevo)
        valor = nuevo.getvalue()
        cid = int(valor[0] if isinstance(valor, list) else valor)
    cur.execute('UPDATE usuarios SET id_colaborador = :c WHERE id_usuario = :u', c=cid, u=id_usuario)
    cur.connection.commit()
    return cid
