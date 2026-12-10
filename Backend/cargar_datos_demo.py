"""Carga los datos de demostración en Oracle y genera el Excel de usuarios y contraseñas.

Uso (con el servidor apagado o encendido, da igual):
    .\\.venv\\Scripts\\python.exe Backend\\cargar_datos_demo.py
    .\\.venv\\Scripts\\python.exe Backend\\cargar_datos_demo.py --reiniciar-solicitudes

Qué hace:
- Pone las cédulas reales de las administradoras (las toma de Backend/crear_admins.py, que
  es local y no se sube a GitHub). No les cambia la contraseña.
- Crea 3 visitantes y 6 cuentas con solicitud de puesto pendiente (para aprobar o rechazar
  en la demostración).
- Registra residentes ficticios con datos realistas.
- Agrega actividad de práctica: asistencia de los últimos 5 días, horas extra pendientes,
  aprobadas y rechazadas, visitas, donaciones y un aviso para visitantes (actividad_demo.py).
- Pregunta si se renuevan las demás cuentas (nunca toca administradores): les pone cédula,
  correo, teléfono y contraseña realistas, y cambia los nombres que no parecen reales.
- Escribe "Usuarios_y_contrasenas.xlsx" en la carpeta del proyecto.

Se puede ejecutar varias veces: no duplica nada (busca por usuario y por cédula).
--reiniciar-solicitudes vuelve a dejar pendientes las 6 solicitudes de la demostración.
"""
import argparse
import getpass
import os
import re
import secrets
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

from werkzeug.security import generate_password_hash

import actividad_demo
import datos_demo as demo
from excel_simple import escribir_xlsx

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVO_EXCEL = RAIZ / 'Usuarios_y_contrasenas.xlsx'
ROL_ADMIN = 'ADMINISTRADOR'
ROL_VISITANTE = 'VISITANTE'
CLAVE_SIN_CAMBIO = 'La que ya usa (no se cambió)'
SUFIJO_ANTERIOR = ' (si no la ha cambiado)'
ESTADOS = {'INACTIVO': 'inactiva', 'BLOQUEADO': 'bloqueada'}
# Para practicar sin enredarse: como máximo 3 visitantes, 3 solicitudes y 3 residentes.
MAXIMO_POR_GRUPO = 3


# ------------------------------------------------------------------ utilidades

def sin_tildes(texto):
    return ''.join(c for c in unicodedata.normalize('NFD', texto) if unicodedata.category(c) != 'Mn')


def correo_de(nombre):
    """nombre.primerapellido@dominio (sin tildes ni espacios)."""
    partes = sin_tildes(nombre).lower().split()
    # Nombres compuestos ("José Pablo", "Ana Lucía"): se usa el primer nombre y el primer apellido.
    apellido = partes[-2] if len(partes) >= 3 else partes[-1]
    return f'{partes[0]}.{apellido}@{demo.DOMINIO}'


def contrasena_nueva(nombre):
    """Contraseña con letras y números (cumple la regla del sistema), p. ej. Mora.4821."""
    partes = nombre.split()
    apellido = sin_tildes(partes[-2] if len(partes) >= 3 else partes[-1]).capitalize()
    return f'{apellido}.{secrets.randbelow(9000) + 1000}'


def columnas(cur, tabla):
    cur.execute('SELECT column_name FROM user_tab_columns WHERE table_name = :t', t=tabla.upper())
    return {fila[0].lower() for fila in cur.fetchall()}


def es_identidad(cur, tabla, columna):
    cur.execute('SELECT 1 FROM user_tab_identity_cols WHERE table_name = :t AND column_name = :c',
                t=tabla.upper(), c=columna.upper())
    return cur.fetchone() is not None


def insertar(cur, tabla, datos, clave):
    """Inserta solo las columnas que existen en la tabla y devuelve el ID nuevo."""
    existentes = columnas(cur, tabla)
    datos = {k: v for k, v in datos.items() if k in existentes}
    if not es_identidad(cur, tabla, clave):
        cur.execute(f'SELECT NVL(MAX({clave}), 0) + 1 FROM {tabla}')
        datos[clave] = cur.fetchone()[0]
    nombres = ', '.join(datos)
    valores = ', '.join(f':{k}' for k in datos)
    nuevo = cur.var(int)
    cur.execute(f'INSERT INTO {tabla} ({nombres}) VALUES ({valores}) RETURNING {clave} INTO :nuevo_id',
                **datos, nuevo_id=nuevo)
    valor = nuevo.getvalue()
    return int(valor[0] if isinstance(valor, list) else valor)


def actualizar(cur, tabla, datos, clave, id_valor):
    existentes = columnas(cur, tabla)
    datos = {k: v for k, v in datos.items() if k in existentes}
    if datos:
        asignaciones = ', '.join(f'{k} = :{k}' for k in datos)
        cur.execute(f'UPDATE {tabla} SET {asignaciones} WHERE {clave} = :id_valor', **datos, id_valor=id_valor)


def id_rol(cur, nombre):
    cur.execute("SELECT id_rol FROM roles WHERE UPPER(nombre_rol) = UPPER(:n) AND estado = 'ACTIVO'", n=nombre)
    fila = cur.fetchone()
    if not fila:
        raise SystemExit(f'Falta el rol "{nombre}" en Oracle. Inicie primero el sistema con iniciar_roles.py.')
    return fila[0]


def asignar_rol(cur, id_usuario, rol):
    cur.execute('DELETE FROM usuarios_roles WHERE id_usuario = :u', u=id_usuario)
    cur.execute('INSERT INTO usuarios_roles (id_usuario, id_rol) VALUES (:u, :r)', u=id_usuario, r=id_rol(cur, rol))


def usuario_por_nombre(cur, usuario):
    cur.execute('SELECT id_usuario FROM usuarios WHERE UPPER(nombre_usuario) = UPPER(:u)', u=usuario)
    fila = cur.fetchone()
    return fila[0] if fila else None


def dato_de_otro(cur, columna, valor, id_usuario):
    cur.execute(f'SELECT nombre_usuario FROM usuarios WHERE UPPER({columna}) = UPPER(:v) AND id_usuario <> :u',
                v=valor, u=id_usuario or 0)
    fila = cur.fetchone()
    return fila[0] if fila else None


# ------------------------------------------------------------------ cuentas

class Registro:
    """Junta lo que irá en el Excel."""

    def __init__(self):
        self.usuarios = []
        self.residentes = []
        self.avisos = []
        self.actividad = {}

    def cuenta(self, tipo, persona, usuario, contrasena, rol, puesto='', nota=''):
        self.usuarios.append([tipo, persona['nombre'], usuario, contrasena, persona['cedula'],
                              persona['correo'], persona['telefono'], rol, puesto, nota])


def guardar_cuenta(cur, persona, usuario, contrasena):
    """Crea o actualiza la cuenta por nombre de usuario. Devuelve (id, creada) o (None, motivo)."""
    id_usuario = usuario_por_nombre(cur, usuario)
    if id_usuario:
        cur.execute('SELECT identificacion FROM usuarios WHERE id_usuario = :u', u=id_usuario)
        if (cur.fetchone()[0] or '') != persona['cedula']:
            # El usuario ya existe y es de otra persona: no se toca.
            return None, f'{usuario}: ese usuario ya pertenece a otra persona. Se omitió.'
    for columna, valor, etiqueta in (('identificacion', persona['cedula'], 'la cédula'),
                                     ('correo', persona['correo'], 'el correo')):
        otro = dato_de_otro(cur, columna, valor, id_usuario)
        if otro:
            return None, f'{usuario}: {etiqueta} {valor} ya pertenece a la cuenta "{otro}". Se omitió.'
    datos = {'nombre_completo': persona['nombre'], 'identificacion': persona['cedula'],
             'correo': persona['correo'], 'telefono': persona['telefono'], 'estado': 'ACTIVO'}
    if contrasena:
        datos['contrasena'] = generate_password_hash(contrasena)
    if id_usuario:
        actualizar(cur, 'usuarios', datos, 'id_usuario', id_usuario)
        return id_usuario, False
    datos['nombre_usuario'] = usuario
    return insertar(cur, 'usuarios', datos, 'id_usuario'), True


def administradoras_locales():
    """Lista de Backend/crear_admins.py (local). Vacía si el archivo no está."""
    try:
        import crear_admins
    except ImportError:
        return []
    return list(getattr(crear_admins, 'ADMINISTRADORAS', []))


def roles_de(cur, id_usuario):
    cur.execute("""SELECT r.nombre_rol FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
        WHERE ur.id_usuario = :u ORDER BY r.nombre_rol""", u=id_usuario)
    return [f[0] for f in cur.fetchall()]


def cargar_administradoras(cur, reg, locales):
    """Cédulas reales de las administradoras y su fila en el Excel (sin cambiar contraseñas)."""
    claves = {}
    for p in locales:
        claves[p['usuario'].lower()] = p.get('contrasena')
        id_usuario = usuario_por_nombre(cur, p['usuario'])
        cedula = (p.get('cedula') or '').strip()
        if not id_usuario or not cedula:
            continue
        otro = dato_de_otro(cur, 'identificacion', cedula, id_usuario)
        if otro:
            reg.avisos.append(f"{p['usuario']}: la cédula {cedula} ya la tiene la cuenta \"{otro}\". No se cambió.")
        else:
            cur.execute('UPDATE usuarios SET identificacion = :c WHERE id_usuario = :u', c=cedula, u=id_usuario)
    cur.execute("""SELECT u.id_usuario, u.nombre_usuario, u.nombre_completo, u.identificacion, u.correo, u.telefono, u.estado
        FROM usuarios u WHERE EXISTS (SELECT 1 FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
            WHERE ur.id_usuario = u.id_usuario AND UPPER(r.nombre_rol) = :admin)
        ORDER BY u.nombre_completo""", admin=ROL_ADMIN)
    for _, usuario, nombre, cedula, correo, telefono, estado in cur.fetchall():
        clave = claves.get(usuario.lower())
        persona = {'nombre': nombre, 'cedula': cedula, 'correo': correo, 'telefono': telefono}
        reg.cuenta('Administración', persona, usuario, (clave + SUFIJO_ANTERIOR) if clave else CLAVE_SIN_CAMBIO,
                   'Administrador', 'Administración', '' if estado == 'ACTIVO' else f'Cuenta {ESTADOS.get(estado, estado.lower())}.')


def clave_estable(p, anteriores):
    """La misma contraseña de la vez anterior (si está en el Excel), para que el Excel siga sirviendo."""
    fila = (anteriores or {}).get(p['usuario'].lower())
    clave = (fila[3] if fila else '').replace(SUFIJO_ANTERIOR, '').strip()
    if clave and clave != CLAVE_SIN_CAMBIO and len(clave) >= 8:
        return clave
    return contrasena_nueva(p['nombre'])


def cantidad_visitantes(cur):
    cur.execute("""SELECT COUNT(DISTINCT ur.id_usuario) FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
        WHERE UPPER(r.nombre_rol) = 'VISITANTE' AND ur.id_usuario NOT IN (
            SELECT id_usuario_creado FROM solicitudes_cuenta WHERE estado = 'PENDIENTE' AND id_usuario_creado IS NOT NULL)""")
    return cur.fetchone()[0]


def cantidad_solicitudes(cur):
    cur.execute("SELECT COUNT(*) FROM solicitudes_cuenta WHERE estado = 'PENDIENTE'")
    return cur.fetchone()[0]


def cargar_visitantes(cur, reg, anteriores=None):
    for p in demo.VISITANTES:
        if not usuario_por_nombre(cur, p['usuario']) and cantidad_visitantes(cur) >= MAXIMO_POR_GRUPO:
            continue  # ya hay suficientes visitantes
        persona = dict(p, correo=correo_de(p['nombre']))
        contrasena = clave_estable(p, anteriores)
        id_usuario, resultado = guardar_cuenta(cur, persona, p['usuario'], contrasena)
        if id_usuario is None:
            reg.avisos.append(resultado)
            continue
        asignar_rol(cur, id_usuario, 'Visitante')
        reg.cuenta('Visitante', persona, p['usuario'], contrasena, 'Visitante', 'Familiar de residente')


def cargar_solicitudes(cur, reg, reiniciar, anteriores=None):
    for p in demo.SOLICITUDES:
        if not usuario_por_nombre(cur, p['usuario']) and cantidad_solicitudes(cur) >= MAXIMO_POR_GRUPO:
            continue  # ya hay suficientes solicitudes
        persona = dict(p, correo=correo_de(p['nombre']))
        contrasena = clave_estable(p, anteriores)
        id_usuario, resultado = guardar_cuenta(cur, persona, p['usuario'], contrasena)
        if id_usuario is None:
            reg.avisos.append(resultado)
            continue
        cur.execute("""SELECT estado FROM solicitudes_cuenta WHERE id_usuario_creado = :u
            ORDER BY fecha_solicitud DESC, id_solicitud DESC""", u=id_usuario)
        ultima = cur.fetchone()
        ya_pendiente = bool(ultima) and ultima[0] == 'PENDIENTE'
        if (ultima is None or reiniciar) and (ya_pendiente or cantidad_solicitudes(cur) < MAXIMO_POR_GRUPO):
            asignar_rol(cur, id_usuario, 'Visitante')
            cur.execute("""UPDATE solicitudes_cuenta SET estado = 'RECHAZADA', fecha_resolucion = SYSTIMESTAMP,
                    observacion = 'Reiniciada para la demostración' WHERE id_usuario_creado = :u AND estado = 'PENDIENTE'""",
                        u=id_usuario)
            cur.execute("""INSERT INTO solicitudes_cuenta (nombre_completo, identificacion, correo, telefono,
                    nombre_usuario, contrasena, rol_solicitado, estado, id_usuario_creado)
                VALUES (:nombre, :cedula, :correo, :telefono, :usuario, :clave, :rol, 'PENDIENTE', :u)""",
                        nombre=persona['nombre'], cedula=persona['cedula'], correo=persona['correo'],
                        telefono=persona['telefono'], usuario=p['usuario'], clave=generate_password_hash(contrasena),
                        rol=p['rol'], u=id_usuario)
            estado = 'PENDIENTE'
        else:
            estado = ultima[0] if ultima else 'Sin solicitud (ya hay 5 pendientes).'
        nota = {'PENDIENTE': 'Solicitud pendiente: aprobar o rechazar en Gestión de usuarios.',
                'APROBADA': 'Solicitud ya aprobada.', 'RECHAZADA': 'Solicitud ya rechazada.'}.get(estado, estado)
        cur.execute("""SELECT r.nombre_rol FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
            WHERE ur.id_usuario = :u""", u=id_usuario)
        roles = ', '.join(f[0] for f in cur.fetchall()) or 'Visitante'
        reg.cuenta('Solicitud de puesto', persona, p['usuario'], contrasena, roles, f"Pidió: {p['rol']}", nota)


def cuentas_para_renovar(cur, administrados):
    """Cuentas que no son de la demostración ni de administradores."""
    cur.execute("""SELECT u.id_usuario, u.nombre_usuario, u.nombre_completo FROM usuarios u
        WHERE NOT EXISTS (
            SELECT 1 FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
            LEFT JOIN roles_permisos rp ON rp.id_rol = r.id_rol
            LEFT JOIN permisos p ON p.id_permiso = rp.id_permiso
            WHERE ur.id_usuario = u.id_usuario
              AND (UPPER(r.nombre_rol) = :admin OR p.nombre_permiso = 'usuarios.roles'))
        ORDER BY u.id_usuario""", admin=ROL_ADMIN)
    return [f for f in cur.fetchall() if f[1].lower() not in administrados]


def ya_renovada(cur, id_usuario):
    cur.execute('SELECT correo FROM usuarios WHERE id_usuario = :u', u=id_usuario)
    correo = (cur.fetchone()[0] or '').lower()
    return correo.endswith('@' + demo.DOMINIO)


def nombre_parece_real(nombre):
    palabras = (nombre or '').split()
    return len(palabras) >= 2 and not re.search(r'prueba|test|demo|usuario|ejemplo|\d', nombre, re.IGNORECASE)


def cedula_nueva(cur):
    """Cédula con el formato de Costa Rica (provincia + tomo + asiento) que nadie usa en el sistema."""
    while True:
        provincia = secrets.choice('1111111234567')
        tomo = 700 + secrets.randbelow(1050)
        asiento = 1 + secrets.randbelow(999)
        cedula = f'{provincia}{tomo:04d}{asiento:04d}'
        if not dato_de_otro(cur, 'identificacion', cedula, 0):
            return cedula


def telefono_nuevo():
    return f'{secrets.choice("678")}{secrets.randbelow(1000):03d}-{secrets.randbelow(10000):04d}'


def correo_libre(cur, nombre, id_usuario):
    base = correo_de(nombre)
    correo, n = base, 2
    while dato_de_otro(cur, 'correo', correo, id_usuario):
        usuario, dominio = base.split('@')
        correo, n = f'{usuario}{n}@{dominio}', n + 1
    return correo


def renovar_cuentas(cur, reg, cuentas):
    """Datos realistas para las cuentas de prueba: cédula, correo, teléfono y contraseña propios."""
    reserva = iter(demo.RESERVA)
    for id_usuario, usuario, nombre in cuentas:
        nombre_nuevo = nombre
        if not nombre_parece_real(nombre):
            nombre_nuevo = next(reserva, None)
            if nombre_nuevo is None:
                reg.avisos.append(f'{usuario}: no quedan nombres de reserva; se conservó "{nombre}".')
                nombre_nuevo = nombre
        cur.execute('SELECT telefono, estado FROM usuarios WHERE id_usuario = :u', u=id_usuario)
        telefono, estado = cur.fetchone()
        digitos = re.sub(r'\D', '', telefono or '')
        if len(digitos) != 8 or digitos.startswith('8800') or len(set(digitos)) <= 2:
            telefono = telefono_nuevo()
        else:
            telefono = f'{digitos[:4]}-{digitos[4:]}'  # mismo número, con el formato usual
        persona = {'nombre': nombre_nuevo, 'cedula': cedula_nueva(cur), 'telefono': telefono,
                   'correo': correo_libre(cur, nombre_nuevo, id_usuario) if nombre_parece_real(nombre_nuevo)
                   else f'{usuario.lower()}@{demo.DOMINIO}'}
        contrasena = contrasena_nueva(nombre_nuevo) if len(nombre_nuevo.split()) >= 2 else f'Fundacion.{secrets.randbelow(9000) + 1000}'
        actualizar(cur, 'usuarios', {
            'nombre_completo': persona['nombre'], 'identificacion': persona['cedula'], 'correo': persona['correo'],
            'telefono': persona['telefono'], 'contrasena': generate_password_hash(contrasena)}, 'id_usuario', id_usuario)
        if 'id_colaborador' in columnas(cur, 'usuarios'):
            cur.execute('SELECT id_colaborador FROM usuarios WHERE id_usuario = :u', u=id_usuario)
            id_colaborador = cur.fetchone()[0]
            if id_colaborador:
                actualizar(cur, 'colaboradores', {
                    'nombre_completo': persona['nombre'], 'identificacion': persona['cedula'],
                    'correo': persona['correo'], 'telefono': persona['telefono']}, 'id_colaborador', id_colaborador)
        cur.execute("""UPDATE solicitudes_cuenta SET nombre_completo = :n, identificacion = :c, correo = :e,
                telefono = :t WHERE id_usuario_creado = :id""",
                    n=persona['nombre'], c=persona['cedula'], e=persona['correo'], t=persona['telefono'], id=id_usuario)
        roles = roles_de(cur, id_usuario)
        puesto = ''
        if 'id_colaborador' in columnas(cur, 'usuarios'):
            cur.execute("""SELECT c.puesto FROM usuarios u JOIN colaboradores c ON c.id_colaborador = u.id_colaborador
                WHERE u.id_usuario = :u""", u=id_usuario)
            fila = cur.fetchone()
            puesto = fila[0] if fila and fila[0] else ''
        tipo = 'Visitante' if roles == ['Visitante'] else ('Personal' if roles else 'Sin rol')
        nota = '' if estado == 'ACTIVO' else f'Cuenta {ESTADOS.get(estado, estado.lower())}.'
        if nombre_nuevo != nombre:
            nota = (nota + f' Antes se llamaba "{nombre}".').strip()
        reg.cuenta(tipo, persona, usuario, contrasena, ', '.join(roles) or 'Sin rol', puesto, nota)


# ------------------------------------------------------------------ residentes

# ------------------------------------------------------------------ personal: horarios y salarios

# Salarios mínimos mensuales del sector privado 2026 (Decreto 45303-MTSS, vigentes desde el 1 de enero).
SALARIOS_MINIMOS_2026 = {
    'no calificado': 373092.30, 'semicalificado': 405710.70, 'calificado': 419755.80,
    'especializado': 487335.00, 'tecnico medio': 496838.17, 'tecnico superior': 542096.58,
    'diplomado': 585484.58, 'bachiller': 664078.07, 'licenciado': 796921.00,
}
# (palabra del puesto, categoría salarial, horario, días laborales 0=lunes)
PUESTOS = [
    ('jef', 'licenciado', '07:00 - 15:00', '0,1,2,3,4'),
    ('administra', 'licenciado', '08:00 - 16:00', '0,1,2,3,4'),
    ('enfermer', 'licenciado', '06:00 - 14:00', '0,1,2,3,4,5'),
    ('terapeuta', 'licenciado', '08:00 - 16:00', '0,1,2,3,4'),
    ('coordinador', 'bachiller', '08:00 - 16:00', '0,1,2,3,4'),
    ('secretari', 'tecnico superior', '08:00 - 16:00', '0,1,2,3,4'),
    ('auxiliar', 'tecnico medio', '06:00 - 14:00', '0,1,2,3,4,5'),
    ('recepcion', 'tecnico medio', '08:00 - 16:00', '0,1,2,3,4'),
    ('chofer', 'calificado', '07:00 - 15:00', '0,1,2,3,4'),
    ('cuidador', 'semicalificado', '14:00 - 21:00', '0,1,2,3,4,5'),
    ('guarda', 'no calificado', '17:00 - 23:00', '0,1,2,3,4,5'),
    ('miscel', 'no calificado', '07:00 - 15:00', '0,1,2,3,4'),
]
PUESTO_GENERAL = ('', 'calificado', '08:00 - 16:00', '0,1,2,3,4')


def datos_de_puesto(puesto):
    texto = sin_tildes(puesto or '').lower()
    return next((p for p in PUESTOS if p[0] in texto), PUESTO_GENERAL)


def preparar_personal(cur, reg, hoy, salarios=False):
    """Cada administradora tiene su ficha de personal (para usar Mi actividad y horas extra) y todo el
    personal activo tiene horario y salario. Con salarios=True se ponen los salarios mínimos 2026."""
    from datetime import timedelta
    existentes = columnas(cur, 'colaboradores')
    if 'id_colaborador' not in existentes:
        return
    cur.execute("""SELECT u.id_usuario, u.nombre_completo, u.identificacion, u.correo, u.telefono
        FROM usuarios u JOIN usuarios_roles ur ON ur.id_usuario = u.id_usuario JOIN roles r ON r.id_rol = ur.id_rol
        WHERE UPPER(r.nombre_rol) = 'ADMINISTRADOR' AND u.id_colaborador IS NULL ORDER BY u.id_usuario""")
    for uid, nombre, cedula, correo, telefono in cur.fetchall():
        cid = None
        if cedula:
            cur.execute('SELECT id_colaborador FROM colaboradores WHERE identificacion = :c', c=cedula)
            fila = cur.fetchone()
            cid = fila[0] if fila else None
        if cid is None:
            if not cedula:
                reg.avisos.append(f'{nombre}: sin cédula, no se le creó ficha de personal.')
                continue
            cid = insertar(cur, 'colaboradores', {
                'nombre_completo': nombre, 'identificacion': cedula, 'correo': correo, 'telefono': telefono,
                'puesto': 'Administración', 'fecha_ingreso': hoy - timedelta(days=400), 'estado': 'ACTIVO',
            }, 'id_colaborador')
        cur.execute('UPDATE usuarios SET id_colaborador = :c WHERE id_usuario = :u', c=cid, u=uid)
    cur.execute("SELECT id_colaborador, puesto, horario, dias_laborales, salario_mensual FROM colaboradores "
                "WHERE estado = 'ACTIVO'")
    for cid, puesto, horario, dias, salario in cur.fetchall():
        _, categoria, horario_puesto, dias_puesto = datos_de_puesto(puesto)
        cambios = {}
        if not horario or not dias:
            cambios.update(horario=horario_puesto, dias_laborales=dias_puesto, horario_desde=hoy - timedelta(days=30))
        if salarios or not salario:
            cambios['salario_mensual'] = SALARIOS_MINIMOS_2026[categoria]
        if cambios:
            actualizar(cur, 'colaboradores', cambios, 'id_colaborador', cid)


def cargar_residentes(cur, reg, hoy):
    if 'nombre_completo' not in columnas(cur, 'adultos_mayores'):
        reg.avisos.append('No existe la tabla ADULTOS_MAYORES; no se cargaron residentes.')
        return
    for r in demo.RESIDENTES:
        nacimiento = date.fromisoformat(r['nacimiento'])
        edad = hoy.year - nacimiento.year - ((hoy.month, hoy.day) < (nacimiento.month, nacimiento.day))
        datos = {
            'nombre_completo': r['nombre'], 'identificacion': r['cedula'], 'fecha_nacimiento': nacimiento,
            'edad': edad, 'genero': r['genero'], 'nacionalidad': r.get('nacionalidad', 'Costarricense'),
            'direccion': r['direccion'], 'telefono': r['telefono'], 'estado_civil': r['civil'],
            'tipo_sangre': r['sangre'], 'estado': r['estado'],
        }
        cur.execute('SELECT codigo_paciente FROM adultos_mayores WHERE identificacion = :c', c=r['cedula'])
        fila = cur.fetchone()
        if not fila:
            cur.execute('SELECT COUNT(*) FROM adultos_mayores')
            if cur.fetchone()[0] >= MAXIMO_POR_GRUPO:
                continue  # ya hay suficientes residentes
        try:
            if fila:
                actualizar(cur, 'adultos_mayores', datos, 'codigo_paciente', fila[0])
            else:
                insertar(cur, 'adultos_mayores', datos, 'codigo_paciente')
        except Exception as error:  # Restricciones propias de la tabla (por ejemplo, valores de estado).
            codigo = getattr(error.args[0], 'code', 0) if error.args else 0
            if codigo != 2290:
                raise
            datos['estado'] = 'ACTIVO'
            datos['genero'] = r['genero'][0]
            if fila:
                actualizar(cur, 'adultos_mayores', datos, 'codigo_paciente', fila[0])
            else:
                insertar(cur, 'adultos_mayores', datos, 'codigo_paciente')
            reg.avisos.append(f"{r['nombre']}: la tabla no acepta el estado o género original; se guardó como "
                              f"{datos['estado']} / {datos['genero']}.")
        reg.residentes.append([r['nombre'], r['cedula'], r['nacimiento'], edad, r['genero'], datos['nacionalidad'],
                               r['civil'], r['sangre'], r['telefono'], r['direccion'], datos['estado']])
    asignar_habitaciones(cur)


def asignar_habitaciones(cur):
    """Da una habitación libre a cada residente (no egresado) que todavía no tiene una."""
    if 'habitacion' not in columnas(cur, 'adultos_mayores'):
        return
    from Residentes.api import HABITACIONES
    cur.execute("""SELECT habitacion FROM adultos_mayores
        WHERE habitacion IS NOT NULL AND UPPER(NVL(estado, 'ACTIVO')) <> 'EGRESADO'""")
    ocupadas = {fila[0] for fila in cur.fetchall()}
    libres = [h for h in HABITACIONES if h not in ocupadas]
    cur.execute("""SELECT codigo_paciente FROM adultos_mayores
        WHERE habitacion IS NULL AND UPPER(NVL(estado, 'ACTIVO')) <> 'EGRESADO'
        ORDER BY codigo_paciente""")
    for (codigo,), habitacion in zip(cur.fetchall(), libres):
        cur.execute('UPDATE adultos_mayores SET habitacion = :h WHERE codigo_paciente = :c', h=habitacion, c=codigo)


# ------------------------------------------------------------------ programa

def filas_anteriores(ruta):
    """Filas de usuarios del Excel anterior (todas las hojas de cuentas), por nombre de usuario."""
    import zipfile
    from xml.sax.saxutils import unescape
    try:
        with zipfile.ZipFile(ruta) as z:
            hojas = [z.read(n).decode('utf-8') for n in sorted(z.namelist())
                     if n.startswith('xl/worksheets/sheet')]
    except (OSError, KeyError, zipfile.BadZipFile):
        return {}
    filas = {}
    for fila in [f for xml in hojas if ENCABEZADOS_USUARIOS[0] in xml.split('</row>')[0]
                 for f in re.findall(r'<row r="\d+">(.*?)</row>', xml)[1:]]:
        celdas = {}
        for columna, contenido in re.findall(r'<c r="([A-Z]+)\d+"[^>]*?(?:/>|>(.*?)</c>)', fila):
            texto = re.search(r'<t xml:space="preserve">(.*?)</t>', contenido or '')
            celdas[columna] = unescape(texto.group(1)) if texto else ''
        valores = [celdas.get(chr(65 + i), '') for i in range(10)]
        if valores[2]:
            filas[valores[2].lower()] = valores
    return filas


ENCABEZADOS_USUARIOS = ['Tipo de cuenta', 'Nombre completo', 'Usuario', 'Contraseña', 'Cédula', 'Correo',
                        'Teléfono', 'Rol actual', 'Puesto', 'Nota']
# Una hoja por rol, en este orden (el nombre del rol en minúscula decide la hoja).
HOJAS_POR_ROL = [('administrador', 'Administración'), ('colaborador', 'Colaboradores'), ('empleado', 'Empleados'),
                 ('secretario', 'Secretaría'), ('funcionario', 'Funcionarios'), ('visitante', 'Visitantes')]
HOJA_SOLICITUDES = 'Solicitudes pendientes'


def hoja_de(fila):
    if fila[0] == 'Solicitud de puesto' and 'pendiente' in (fila[9] or '').lower():
        return HOJA_SOLICITUDES
    rol = (fila[7] or '').split(',')[0].strip().lower()
    return dict(HOJAS_POR_ROL).get(rol, 'Otras cuentas')


def escribir_excel(reg, ruta):
    grupos = {}
    for fila in reg.usuarios:
        grupos.setdefault(hoja_de(fila), []).append(fila)
    orden = [nombre for _, nombre in HOJAS_POR_ROL] + [HOJA_SOLICITUDES, 'Otras cuentas']
    resumen = [[nombre, len(grupos[nombre])] for nombre in orden if grupos.get(nombre)]
    resumen.append(['Residentes', len(reg.residentes)])
    escribir_xlsx(ruta, [('Resumen', ['Hoja', 'Cantidad'], resumen)]
                  + [(nombre, ENCABEZADOS_USUARIOS, grupos[nombre]) for nombre in orden if grupos.get(nombre)] + [
        ('Residentes', ['Nombre completo', 'Cédula', 'Fecha de nacimiento', 'Edad', 'Género', 'Nacionalidad',
                        'Estado civil', 'Tipo de sangre', 'Teléfono', 'Dirección', 'Estado'], reg.residentes),
    ])


def cargar(conexion, reiniciar_solicitudes=False, preguntar=input, hoy=None, admins=None, anteriores=None,
           salarios=False):
    hoy = hoy or datetime.now().date()
    admins = administradoras_locales() if admins is None else admins
    reg = Registro()
    administrados = {p['usuario'].lower() for grupo in (demo.VISITANTES, demo.SOLICITUDES) for p in grupo}
    with conexion.cursor() as cur:
        try:
            cargar_administradoras(cur, reg, admins)
            otras = [c for c in cuentas_para_renovar(cur, administrados) if not ya_renovada(cur, c[0])]
            if otras:
                print(f'\nHay {len(otras)} cuentas que no son de administración:')
                for _, usuario, nombre in otras:
                    print(f'   - {usuario} ({nombre})')
                respuesta = preguntar('¿Darles cédula, correo, teléfono y contraseña realistas? (s/n): ')
                if respuesta.strip().lower() in ('s', 'si', 'sí'):
                    renovar_cuentas(cur, reg, otras)
            cargar_visitantes(cur, reg, anteriores)
            cargar_solicitudes(cur, reg, reiniciar_solicitudes, anteriores)
            cargar_residentes(cur, reg, hoy)
            preparar_personal(cur, reg, hoy, salarios)
            reg.actividad = actividad_demo.cargar_actividad(cur, hoy, reg.avisos)
            # Cuentas renovadas en una vez anterior: se conservan sus filas del Excel anterior.
            presentes = {fila[2].lower() for fila in reg.usuarios}
            for usuario, fila in (anteriores or {}).items():
                if usuario not in presentes and usuario_por_nombre(cur, usuario):
                    reg.usuarios.append(fila)
            conexion.commit()
        except Exception:
            conexion.rollback()
            raise
    orden = {'Administración': 0, 'Personal': 1, 'Visitante': 2, 'Solicitud de puesto': 3}
    reg.usuarios.sort(key=lambda fila: (orden.get(fila[0], 4), fila[1]))
    return reg


def main():
    parser = argparse.ArgumentParser(description='Carga datos de demostración.')
    parser.add_argument('--reiniciar-solicitudes', action='store_true',
                        help='vuelve a dejar pendientes las solicitudes de la demostración')
    parser.add_argument('--reiniciar-practica', action='store_true',
                        help='borra la asistencia, horas extra y permisos y carga solo la cantidad de práctica')
    args = parser.parse_args()

    os.environ.setdefault('DB_USER', 'FUNDACION_MARIA')
    os.environ.setdefault('DB_HOST', '127.0.0.1')
    os.environ.setdefault('DB_PORT', '1521')
    os.environ.setdefault('DB_SERVICE', 'xepdb1')
    if not os.environ.get('DB_PASSWORD'):
        os.environ['DB_PASSWORD'] = getpass.getpass('Contraseña de Oracle FUNDACION_MARIA: ')
    from conexion import obtener_conexion
    from preparar_residentes import preparar_residentes
    preparar_residentes(obtener_conexion)

    with obtener_conexion() as conexion:
        if args.reiniciar_practica:
            print('Se borrará TODA la asistencia, las horas extra y los permisos/vacaciones, y se cargarán')
            print(f'de nuevo solo los de práctica (últimos {actividad_demo.DIAS_ASISTENCIA} días y hoy), junto con')
            print('las visitas, donaciones ofrecidas y avisos. A todo el personal se le pone el salario mínimo 2026.')
            if input('Escriba BORRAR para continuar (cualquier otra cosa lo omite): ').strip() == 'BORRAR':
                with conexion.cursor() as cur:
                    borradas = actividad_demo.reiniciar_practica(cur)
                conexion.commit()
                print('Borrado: ' + (', '.join(f'{t.lower()} {n}' for t, n in sorted(borradas.items()) if n) or 'nada'))
            else:
                print('No se borró la actividad anterior.')
        reg = cargar(conexion, args.reiniciar_solicitudes, anteriores=filas_anteriores(ARCHIVO_EXCEL),
                     salarios=args.reiniciar_practica)
    escribir_excel(reg, ARCHIVO_EXCEL)

    print(f'\nListo: {len(reg.usuarios)} cuentas y {len(reg.residentes)} residentes.')
    a = reg.actividad
    if a:
        print(f"Práctica: asistencia de {a.get('asistencia', 0)} colaboradores, {a.get('horas_extra', 0)} horas extra, "
              f"{a.get('visitas', 0)} visitas, {a.get('ofrecidas', 0)} donaciones ofrecidas, "
              f"{a.get('recibidas', 0)} donaciones recibidas y {a.get('avisos', 0)} aviso.")
    for aviso in reg.avisos:
        print(f'   Aviso: {aviso}')
    print(f'Usuarios y contraseñas: {ARCHIVO_EXCEL}')


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
