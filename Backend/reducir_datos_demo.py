"""Deja como máximo 3 personas por grupo para practicar sin enredarse.

Grupos: cada rol (menos Administración), visitantes, solicitudes pendientes, personal
(colaboradores) y residentes. Las cuentas con rol de Administrador NUNCA se tocan.

Se quedan las 3 más recientes de cada grupo (así se conservan las que usted creó hace poco).
Lo que sobra se BORRA para siempre, junto con lo que depende de ello (asistencia, horas
extra, permisos, visitas, donaciones ofrecidas, roles asignados...).

Primero muestra la lista y solo borra si escribe BORRAR. Todo se hace en una sola
transacción: si algo falla, no se borra nada.

Uso:  .\\.venv\\Scripts\\python.exe Backend\\reducir_datos_demo.py
"""
import getpass
import os
import sys
from collections import OrderedDict

MAXIMO = 3
ROL_ADMIN = 'ADMINISTRADOR'

# Columnas que "pertenecen" a una persona: sus filas se borran con ella aunque la
# columna acepte vacíos. Las demás referencias opcionales (aprobado_por, creado_por...)
# solo se dejan vacías.
DUENOS = {
    'USUARIOS': {'USUARIOS_ROLES': 'ID_USUARIO', 'SOLICITUDES_CUENTA': 'ID_USUARIO_CREADO',
                 'FM_VISITAS': 'ID_USUARIO', 'FM_OFRECIMIENTOS': 'ID_USUARIO'},
    'COLABORADORES': {'ASISTENCIA': 'ID_COLABORADOR', 'HORAS_EXTRA': 'ID_COLABORADOR',
                      'PERMISOS_VACACIONES': 'ID_COLABORADOR'},
}
# Referencias que se dejan vacías aunque no tengan llave foránea declarada.
VACIAR = {'COLABORADORES': [('USUARIOS', 'ID_COLABORADOR')]}


# ------------------------------------------------------------------ diccionario de Oracle

def existe_columna(cur, tabla, columna):
    cur.execute('SELECT COUNT(*) FROM user_tab_columns WHERE table_name = :t AND column_name = :c',
                t=tabla, c=columna)
    return cur.fetchone()[0] > 0


def llave_primaria(cur, tabla):
    cur.execute("""SELECT cc.column_name FROM user_constraints c
        JOIN user_cons_columns cc ON cc.constraint_name = c.constraint_name
        WHERE c.table_name = :t AND c.constraint_type = 'P'""", t=tabla)
    columnas = [f[0] for f in cur.fetchall()]
    return columnas[0] if len(columnas) == 1 else None


def hijas(cur, tabla):
    """(tabla_hija, columna_hija, acepta_vacio, columna_padre) de cada llave foránea hacia tabla."""
    cur.execute("""SELECT c.table_name, cc.column_name, col.nullable, pc.column_name
        FROM user_constraints c
        JOIN user_cons_columns cc ON cc.constraint_name = c.constraint_name
        JOIN user_constraints p ON p.constraint_name = c.r_constraint_name
        JOIN user_cons_columns pc ON pc.constraint_name = p.constraint_name AND pc.position = cc.position
        JOIN user_tab_columns col ON col.table_name = c.table_name AND col.column_name = cc.column_name
        WHERE c.constraint_type = 'R' AND p.table_name = :t""", t=tabla)
    return cur.fetchall()


def en_bloques(valores, tamano=500):
    valores = list(valores)
    for i in range(0, len(valores), tamano):
        yield valores[i:i + tamano]


def lista_binds(valores):
    nombres = [f'v{i}' for i in range(len(valores))]
    return ', '.join(':' + n for n in nombres), dict(zip(nombres, valores))


def valores_de(cur, tabla, columna, filtro_columna, filtro_valores):
    salida = []
    for bloque in en_bloques(filtro_valores):
        marcas, binds = lista_binds(bloque)
        cur.execute(f'SELECT {columna} FROM {tabla} WHERE {filtro_columna} IN ({marcas})', **binds)
        salida += [f[0] for f in cur.fetchall() if f[0] is not None]
    return salida


def borrar(cur, tabla, columna, valores, conteo, visitadas=()):
    """Borra las filas de tabla donde columna está en valores, y antes todo lo que depende de ellas."""
    valores = list(dict.fromkeys(v for v in valores if v is not None))
    if not valores or (tabla, columna) in visitadas:
        return
    visitadas = visitadas + ((tabla, columna),)

    # 1) Dueños conocidos (aunque no tengan llave foránea declarada).
    pk = llave_primaria(cur, tabla)
    for hija, col_hija in DUENOS.get(tabla, {}).items():
        if pk and existe_columna(cur, hija, col_hija):
            borrar(cur, hija, col_hija, valores_de(cur, tabla, pk, columna, valores), conteo, visitadas)
    for hija, col_hija in VACIAR.get(tabla, []):
        if pk and existe_columna(cur, hija, col_hija):
            ids = valores_de(cur, tabla, pk, columna, valores)
            for bloque in en_bloques(ids):
                marcas, binds = lista_binds(bloque)
                cur.execute(f'UPDATE {hija} SET {col_hija} = NULL WHERE {col_hija} IN ({marcas})', **binds)

    # 2) Todo lo demás que tenga llave foránea hacia esta tabla.
    for hija, col_hija, acepta_vacio, col_padre in hijas(cur, tabla):
        padres = valores_de(cur, tabla, col_padre, columna, valores)
        if not padres or (hija, col_hija) in visitadas:
            continue
        if acepta_vacio == 'Y' and DUENOS.get(tabla, {}).get(hija) != col_hija:
            for bloque in en_bloques(padres):
                marcas, binds = lista_binds(bloque)
                cur.execute(f'UPDATE {hija} SET {col_hija} = NULL WHERE {col_hija} IN ({marcas})', **binds)
        else:
            borrar(cur, hija, col_hija, padres, conteo, visitadas)

    # 3) Las filas mismas.
    for bloque in en_bloques(valores):
        marcas, binds = lista_binds(bloque)
        cur.execute(f'DELETE FROM {tabla} WHERE {columna} IN ({marcas})', **binds)
        conteo[tabla] = conteo.get(tabla, 0) + cur.rowcount


# ------------------------------------------------------------------ qué se queda y qué se borra

def cuentas(cur):
    """[(id, usuario, nombre, roles, id_colaborador, solicitud_pendiente)] de la más reciente a la más vieja."""
    cur.execute("""SELECT u.id_usuario, u.nombre_usuario, u.nombre_completo, u.id_colaborador
        FROM usuarios u ORDER BY u.id_usuario DESC""")
    filas = cur.fetchall()
    cur.execute("""SELECT ur.id_usuario, UPPER(r.nombre_rol) FROM usuarios_roles ur
        JOIN roles r ON r.id_rol = ur.id_rol ORDER BY r.nombre_rol""")
    roles = {}
    for uid, rol in cur.fetchall():
        roles.setdefault(uid, []).append(rol)
    pendientes = set()
    if existe_columna(cur, 'SOLICITUDES_CUENTA', 'ID_USUARIO_CREADO'):
        cur.execute("SELECT id_usuario_creado FROM solicitudes_cuenta WHERE estado = 'PENDIENTE'")
        pendientes = {f[0] for f in cur.fetchall()}
    return [(uid, usuario, nombre, roles.get(uid, []), colab, uid in pendientes)
            for uid, usuario, nombre, colab in filas]


def grupo_de(roles, pendiente):
    if ROL_ADMIN in roles:
        return None
    if pendiente:  # quien pidió un puesto entra como visitante mientras tanto
        return 'Solicitudes pendientes'
    return roles[0].capitalize() if roles else 'Cuentas sin rol'


def plan(cur):
    grupos = OrderedDict()
    admins_colab = set()
    for uid, usuario, nombre, roles, colab, pendiente in cuentas(cur):
        grupo = grupo_de(roles, pendiente)
        if grupo is None:
            if colab:
                admins_colab.add(colab)
            continue
        grupos.setdefault(grupo, {'quedan': [], 'borran': []})
        destino = 'quedan' if len(grupos[grupo]['quedan']) < MAXIMO else 'borran'
        grupos[grupo][destino].append((uid, usuario, nombre, colab))

    # Personal: el de las administradoras y el de las cuentas que quedan siempre se queda;
    # se completa hasta 3 con el personal más reciente sin cuenta.
    colab_de_cuentas_que_quedan = {c for g in grupos.values() for _, _, _, c in g['quedan'] if c}
    colab_de_cuentas_que_borran = {c for g in grupos.values() for _, _, _, c in g['borran'] if c}
    cur.execute('SELECT id_colaborador, nombre_completo FROM colaboradores ORDER BY id_colaborador DESC')
    personal = {'quedan': [], 'borran': []}
    sin_cuenta = 0
    for cid, nombre in cur.fetchall():
        if cid in admins_colab or cid in colab_de_cuentas_que_quedan:
            personal['quedan'].append((cid, nombre))
        elif cid in colab_de_cuentas_que_borran or sin_cuenta >= MAXIMO:
            personal['borran'].append((cid, nombre))
        else:
            sin_cuenta += 1
            personal['quedan'].append((cid, nombre))

    residentes = {'quedan': [], 'borran': []}
    cur.execute("""SELECT codigo_paciente, nombre_completo FROM adultos_mayores
        ORDER BY codigo_paciente DESC""")
    for codigo, nombre in cur.fetchall():
        residentes['quedan' if len(residentes['quedan']) < MAXIMO else 'borran'].append((codigo, nombre))
    return grupos, personal, residentes


def mostrar(grupos, personal, residentes):
    print('\nCuentas con rol de Administrador: no se tocan.\n')
    for nombre, g in grupos.items():
        print(f'== {nombre}')
        for _, usuario, persona, _ in g['quedan']:
            print(f'   se queda  {usuario:<22} {persona}')
        for _, usuario, persona, _ in g['borran']:
            print(f'   SE BORRA  {usuario:<22} {persona}')
    print('== Personal (Gestión del personal)')
    for _, nombre in personal['quedan']:
        print(f'   se queda  {nombre}')
    for _, nombre in personal['borran']:
        print(f'   SE BORRA  {nombre}')
    print('== Residentes')
    for _, nombre in residentes['quedan']:
        print(f'   se queda  {nombre}')
    for _, nombre in residentes['borran']:
        print(f'   SE BORRA  {nombre}')


def ejecutar(conexion, preguntar=input):
    with conexion.cursor() as cur:
        grupos, personal, residentes = plan(cur)
        usuarios_borrar = [uid for g in grupos.values() for uid, _, _, _ in g['borran']]
        personal_borrar = [cid for cid, _ in personal['borran']]
        residentes_borrar = [cod for cod, _ in residentes['borran']]
        mostrar(grupos, personal, residentes)
        total = len(usuarios_borrar) + len(personal_borrar) + len(residentes_borrar)
        if not total:
            print('\nNo hay nada que borrar: ya hay 3 o menos en cada grupo.')
            return None
        print(f'\nSe borrarán para siempre {len(usuarios_borrar)} cuentas, {len(personal_borrar)} personas del '
              f'personal y {len(residentes_borrar)} residentes, con su asistencia, horas extra, visitas, etc.')
        if preguntar('Escriba BORRAR para continuar (cualquier otra cosa cancela): ').strip() != 'BORRAR':
            print('Cancelado. No se borró nada.')
            return None
        conteo = {}
        try:
            borrar(cur, 'USUARIOS', 'ID_USUARIO', usuarios_borrar, conteo)
            borrar(cur, 'COLABORADORES', 'ID_COLABORADOR', personal_borrar, conteo)
            borrar(cur, 'ADULTOS_MAYORES', 'CODIGO_PACIENTE', residentes_borrar, conteo)
            conexion.commit()
        except Exception:
            conexion.rollback()
            print('\nOcurrió un error y NO se borró nada. Mande una captura de este mensaje:')
            raise
        borrados = {u.lower() for g in grupos.values() for _, u, _, _ in g['borran']}
        return conteo, borrados


def actualizar_excel(conexion, borrados):
    """Quita del Excel las cuentas borradas y vuelve a escribir la hoja de residentes."""
    import cargar_datos_demo as cd
    anteriores = cd.filas_anteriores(cd.ARCHIVO_EXCEL)
    if not anteriores:
        return False
    reg = type('Registro', (), {})()
    reg.usuarios = [fila for usuario, fila in anteriores.items() if usuario not in borrados]
    with conexion.cursor() as cur:
        cur.execute("""SELECT nombre_completo, identificacion, fecha_nacimiento, edad, genero, nacionalidad,
            estado_civil, tipo_sangre, telefono, direccion, estado FROM adultos_mayores ORDER BY nombre_completo""")
        reg.residentes = [[('' if v is None else (v.strftime('%Y-%m-%d') if hasattr(v, 'strftime') else v))
                           for v in fila] for fila in cur.fetchall()]
    cd.escribir_excel(reg, cd.ARCHIVO_EXCEL)
    return True


def main():
    os.environ.setdefault('DB_USER', 'FUNDACION_MARIA')
    os.environ.setdefault('DB_HOST', '127.0.0.1')
    os.environ.setdefault('DB_PORT', '1521')
    os.environ.setdefault('DB_SERVICE', 'xepdb1')
    if not os.environ.get('DB_PASSWORD'):
        os.environ['DB_PASSWORD'] = getpass.getpass('Contraseña de Oracle FUNDACION_MARIA: ')
    from conexion import obtener_conexion
    with obtener_conexion() as conexion:
        resultado = ejecutar(conexion)
        if not resultado:
            return
        conteo, borrados = resultado
        print('\nListo. Filas borradas por tabla:')
        for tabla, cantidad in sorted(conteo.items()):
            if cantidad:
                print(f'   {tabla}: {cantidad}')
        try:
            if actualizar_excel(conexion, borrados):
                print('El Excel Usuarios_y_contrasenas.xlsx quedó actualizado.')
        except Exception as error:  # el borrado ya está hecho; el Excel es secundario
            print(f'No se pudo actualizar el Excel ({error}).')


if __name__ == '__main__':
    sys.exit(main())
