"""Crear cuenta: validación y consultas compartidas por el login y Gestión de usuarios.

Cualquier persona puede crear su cuenta desde la pantalla "Crear cuenta". Entra de una vez
con el rol básico "Visitante", que no da acceso a información interna. La persona no elige
su puesto: queda una solicitud "Por asignar" y un Administrador decide el rol al aprobarla.
"""
import re

ROL_BASICO = 'VISITANTE'
ROL_RESERVADO = 'ADMINISTRADOR'
# Valor guardado en SOLICITUDES_CUENTA.ROL_SOLICITADO cuando la persona se registra:
# el puesto lo elige Administración al aprobar.
PUESTO_POR_ASIGNAR = 'Por asignar'
PATRON_CORREO = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
PATRON_USUARIO = re.compile(r'^[A-Za-z0-9._-]{3,40}$')
REGLA_USUARIO = 'El usuario debe tener de 3 a 40 caracteres, sin espacios (letras, números, punto o guion).'
PATRON_IDENTIFICACION = re.compile(r'^\d(?:-?\d){8,11}$')
REGLA_IDENTIFICACION = 'Escriba una identificación válida: de 9 a 12 números (con o sin guiones).'
PATRON_TELEFONO = re.compile(r'^[0-9+\s-]{8,20}$')
# Nombres de personas: letras (con tildes y ñ), espacios, apóstrofo, punto y guion. Sin símbolos como < > { }.
PATRON_NOMBRE = re.compile(r"^[^\W\d_]+(?:[ '.\-]+[^\W\d_]+)*\.?$")
MENSAJE_NOMBRE = 'El nombre solo puede tener letras, espacios, apóstrofo, punto o guion.'


def error_nombre(nombre):
    """None si el nombre de la persona es válido; si no, el mensaje para mostrar."""
    return None if PATRON_NOMBRE.match(nombre or '') else MENSAJE_NOMBRE
MIN_CONTRASENA = 8
REGLA_CONTRASENA = f'Mínimo {MIN_CONTRASENA} caracteres, con letras y números.'


def error_contrasena(clave):
    """Regla única de contraseñas (crear cuenta y recuperar contraseña). None si es válida."""
    if (len(clave) < MIN_CONTRASENA or len(clave) > 128
            or not re.search(r'[A-Za-z]', clave) or not re.search(r'\d', clave)):
        return f'La contraseña debe tener al menos {MIN_CONTRASENA} caracteres, con letras y números.'
    return None


def validar_solicitud(datos):
    """Devuelve (datos limpios, None) o (None, mensaje de error en lenguaje sencillo).

    La persona no elige su puesto al registrarse: lo asigna Administración, así que la
    solicitud siempre queda como PUESTO_POR_ASIGNAR (se ignora cualquier "rol" enviado).
    """
    limpio = {
        'nombre_completo': (datos.get('nombre_completo') or '').strip(),
        'identificacion': (datos.get('identificacion') or '').strip(),
        'correo': (datos.get('correo') or '').strip().lower(),
        'telefono': (datos.get('telefono') or '').strip(),
        'nombre_usuario': (datos.get('nombre_usuario') or '').strip(),
        'contrasena': datos.get('contrasena') or '',
        'confirmacion': datos.get('confirmacion') or '',
    }
    if not 3 <= len(limpio['nombre_completo']) <= 120:
        return None, 'Escriba su nombre completo.'
    if error_nombre(limpio['nombre_completo']):
        return None, error_nombre(limpio['nombre_completo'])
    if not PATRON_IDENTIFICACION.match(limpio['identificacion']):
        return None, REGLA_IDENTIFICACION
    if not PATRON_CORREO.match(limpio['correo']) or len(limpio['correo']) > 150:
        return None, 'Escriba un correo electrónico válido.'
    if limpio['telefono'] and not PATRON_TELEFONO.match(limpio['telefono']):
        return None, 'Escriba un teléfono válido o deje el campo vacío.'
    if not PATRON_USUARIO.match(limpio['nombre_usuario']):
        return None, REGLA_USUARIO
    clave = limpio['contrasena']
    if error_contrasena(clave):
        return None, error_contrasena(clave)
    if clave != limpio['confirmacion']:
        return None, 'Las contraseñas no coinciden.'
    limpio['rol'] = PUESTO_POR_ASIGNAR
    limpio['telefono'] = limpio['telefono'] or None
    del limpio['confirmacion']
    return limpio, None


def dato_en_uso(cursor, columna, valor):
    """True si el valor ya pertenece a un usuario o a una solicitud pendiente."""
    assert columna in ('NOMBRE_USUARIO', 'CORREO', 'IDENTIFICACION')
    cursor.execute(f'SELECT 1 FROM usuarios WHERE UPPER({columna}) = UPPER(:v)', v=valor)
    if cursor.fetchone():
        return True
    cursor.execute(f"""SELECT 1 FROM solicitudes_cuenta
        WHERE estado = 'PENDIENTE' AND UPPER({columna}) = UPPER(:v)""", v=valor)
    return cursor.fetchone() is not None


def solicitud_de(cursor, identificador):
    """Última solicitud SIN cuenta (de la versión anterior) de un usuario o correo, para el login."""
    cursor.execute("""SELECT id_solicitud, nombre_completo, identificacion, correo, telefono, nombre_usuario,
            contrasena, estado, observacion FROM solicitudes_cuenta
        WHERE estado IN ('PENDIENTE', 'RECHAZADA') AND id_usuario_creado IS NULL
          AND (UPPER(nombre_usuario) = UPPER(:i) OR UPPER(correo) = UPPER(:i))
        ORDER BY fecha_solicitud DESC, id_solicitud DESC""", i=identificador)
    fila = cursor.fetchone()
    if not fila:
        return None
    claves = ('id', 'nombre_completo', 'identificacion', 'correo', 'telefono', 'nombre_usuario',
              'contrasena', 'estado', 'observacion')
    return dict(zip(claves, fila))


def rol_basico(cursor):
    """ID del rol "Visitante", con el que entra toda cuenta nueva."""
    cursor.execute("SELECT id_rol FROM roles WHERE UPPER(nombre_rol) = :r AND estado = 'ACTIVO'", r=ROL_BASICO)
    fila = cursor.fetchone()
    return fila[0] if fila else None


def solicitud_de_usuario(cursor, id_usuario):
    """Última solicitud de puesto de un usuario, para mostrarle en qué va."""
    cursor.execute("""SELECT rol_solicitado, estado, observacion, fecha_resolucion FROM solicitudes_cuenta
        WHERE id_usuario_creado = :u ORDER BY fecha_solicitud DESC, id_solicitud DESC""", u=id_usuario)
    fila = cursor.fetchone()
    if not fila:
        return None
    resuelta = fila[3].isoformat() if hasattr(fila[3], 'isoformat') else fila[3]
    return {'rol': fila[0], 'estado': fila[1], 'observacion': fila[2], 'fecha_resolucion': resuelta}


def dato_en_uso_por_usuario(cursor, columna, valor):
    """True si el valor ya pertenece a un usuario (sin contar solicitudes)."""
    assert columna in ('NOMBRE_USUARIO', 'CORREO', 'IDENTIFICACION')
    cursor.execute(f'SELECT 1 FROM usuarios WHERE UPPER({columna}) = UPPER(:v)', v=valor)
    return cursor.fetchone() is not None
