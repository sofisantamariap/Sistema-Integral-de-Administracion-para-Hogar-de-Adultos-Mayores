"""Donaciones y donantes: permisos vigentes, CSRF y transacciones Oracle.

Cubre: registro, edición y anulación de donaciones (dinero o en especie), donantes,
clasificación y destino, usuario responsable, historial legible, totales por período,
exportación a Excel y datos para el comprobante imprimible.
"""
import json
import re
import secrets
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import oracledb
from flask import Blueprint, jsonify, request, session, current_app

from HorasExtra.api import db, protected, permit
from excel_simple import respuesta_xlsx
from roles.api import body
from roles.service import DomainError, rows

bp = Blueprint('donaciones', __name__, url_prefix='/api/donaciones')
TZ = ZoneInfo('America/Costa_Rica')

METODOS_DINERO = ('Transferencia', 'Efectivo', 'SINPE Móvil', 'MercadoPago')
METODO_ESPECIE = 'Entrega física'
CATEGORIA_DINERO = 'Dinero'
CATEGORIAS_ESPECIE = ('Alimentos', 'Medicamentos', 'Artículos de higiene', 'Ropa y calzado',
                      'Mobiliario y equipo', 'Otro')
DESTINOS = ('Uso general', 'Alimentación', 'Salud y medicamentos', 'Higiene y cuidado',
            'Infraestructura y mantenimiento', 'Actividades recreativas', 'Otro')
TIPOS_DONANTE = ('PERSONA', 'EMPRESA')
PATRON_CORREO = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

VER = ('donaciones.consultar', 'donantes.gestionar', 'donaciones.crear')
EXPORTAR = ('reportes.exportar', 'reportes.donaciones')
COMPROBANTE = ('donaciones.comprobantes', 'donaciones.consultar')

CONSULTA = """SELECT d.*, u.nombre_completo AS responsable
    FROM fm_donaciones d LEFT JOIN usuarios u ON u.id_usuario = d.creado_por"""


def hoy():
    return datetime.now(TZ).date()


# ------------------------------------------------------------------ validación

def _texto(data, key, limit, required=True, etiqueta=None):
    value = data.get(key, '')
    if value is None:
        value = ''
    if not isinstance(value, str):
        raise DomainError('Campo inválido: ' + (etiqueta or key))
    value = value.strip()
    if required and not value:
        raise DomainError(f'Complete el campo {etiqueta or key}.')
    if len(value) > limit:
        raise DomainError(f'El campo {etiqueta or key} admite máximo {limit} caracteres.')
    return value


def validar(data):
    tipo = _texto(data, 'tipo', 10, etiqueta='tipo')
    if tipo not in ('MONETARIA', 'MATERIAL'):
        raise DomainError('Seleccione un tipo válido.')
    try:
        fecha = date.fromisoformat(_texto(data, 'fecha', 10, etiqueta='fecha'))
    except ValueError:
        raise DomainError('Ingrese una fecha válida.') from None
    if fecha > hoy():
        raise DomainError('La fecha no puede ser futura.')
    monto = None
    if tipo == 'MONETARIA':
        try:
            monto = Decimal(str(data.get('monto', '')))
            if not monto.is_finite() or monto <= 0 or monto >= Decimal('1000000000000') or monto != monto.quantize(Decimal('.01')):
                raise ValueError()
        except (ValueError, InvalidOperation):
            raise DomainError('Ingrese un monto positivo con máximo dos decimales.') from None
    descripcion = _texto(data, 'descripcion', 1000, tipo == 'MATERIAL', 'descripción')
    metodo = _texto(data, 'metodo', 30, etiqueta='método')
    if (tipo == 'MATERIAL' and metodo != METODO_ESPECIE) or (tipo == 'MONETARIA' and metodo not in METODOS_DINERO):
        raise DomainError('Seleccione un método acorde al tipo de donación.')
    if tipo == 'MONETARIA':
        categoria = CATEGORIA_DINERO
    else:
        categoria = _texto(data, 'categoria', 40, etiqueta='clasificación')
        if categoria not in CATEGORIAS_ESPECIE:
            raise DomainError('Seleccione la clasificación de lo donado.')
    destino = _texto(data, 'destino', 60, False, 'destino') or 'Uso general'
    if destino not in DESTINOS:
        raise DomainError('Seleccione un destino válido.')
    id_donante = data.get('id_donante')
    if id_donante in ('', None):
        id_donante = None
    else:
        try:
            id_donante = int(id_donante)
            if id_donante < 1:
                raise ValueError()
        except (TypeError, ValueError):
            raise DomainError('Seleccione un donante válido.') from None
    donante = _texto(data, 'donante', 150, id_donante is None, 'donante')
    return dict(donante=donante, tipo=tipo, fecha=fecha, monto=monto, descripcion=descripcion or None,
                metodo=metodo, categoria=categoria, destino=destino, id_donante=id_donante)


def validar_donante(data):
    nombre = _texto(data, 'nombre', 150, etiqueta='nombre del donante')
    if len(nombre) < 2:
        raise DomainError('Escriba el nombre del donante.')
    tipo = (_texto(data, 'tipo_donante', 10, False) or 'PERSONA').upper()
    if tipo not in TIPOS_DONANTE:
        raise DomainError('Seleccione si es persona o empresa.')
    correo = _texto(data, 'correo', 150, False, 'correo').lower()
    if correo and not PATRON_CORREO.match(correo):
        raise DomainError('Escriba un correo válido o deje el campo vacío.')
    telefono = _texto(data, 'telefono', 20, False, 'teléfono')
    if telefono and not re.fullmatch(r'[0-9+\s-]{8,20}', telefono):
        raise DomainError('Escriba un teléfono válido o deje el campo vacío.')
    return dict(nombre=nombre, tipo_donante=tipo, identificacion=_texto(data, 'identificacion', 30, False) or None,
                telefono=telefono or None, correo=correo or None,
                direccion=_texto(data, 'direccion', 200, False, 'dirección') or None,
                notas=_texto(data, 'notas', 500, False) or None)


# ------------------------------------------------------------------ utilidades

def _valor(v):
    if hasattr(v, 'read'):
        return v.read()
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def serial(row):
    return {k: _valor(v) for k, v in row.items()}


def ve_privados(actor):
    return bool({'donantes.sensible', 'donantes.gestionar'} & actor['permisos'])


def serial_donante(row, actor):
    datos = serial(row)
    if not ve_privados(actor):
        for clave in ('identificacion', 'telefono', 'correo', 'direccion', 'notas'):
            datos.pop(clave, None)
    return datos


def historial(cur, id, accion, actor, data):
    cur.execute("INSERT INTO fm_donaciones_hist (id_donacion, accion, id_usuario, detalle) VALUES (:id, :accion, :actor, :detalle)",
                id=id, accion=accion, actor=actor['id_usuario'], detalle=json.dumps(data, default=str, ensure_ascii=False))


ETIQUETAS = {'donante': 'Donante', 'tipo': 'Tipo', 'monto': 'Monto', 'descripcion': 'Descripción', 'fecha': 'Fecha',
             'metodo': 'Método', 'categoria': 'Clasificación', 'destino': 'Destino'}


def _corto(v):
    if v is None or v == '':
        return 'vacío'
    texto = str(v)[:10] if re.fullmatch(r'\d{4}-\d{2}-\d{2}.*', str(v)) else str(v)
    return texto if len(texto) <= 60 else texto[:57] + '…'


def resumen_historial(accion, detalle):
    """Convierte el detalle guardado en una frase que cualquiera entiende."""
    try:
        datos = json.loads(detalle) if isinstance(detalle, str) else (detalle or {})
    except ValueError:
        datos = {}
    if accion == 'REGISTRO':
        return 'Registró la donación.'
    if accion == 'ANULACION':
        return 'Anuló la donación. Motivo: ' + (datos.get('motivo') or 'sin motivo')
    if accion == 'EDICION':
        antes, despues = datos.get('antes') or {}, datos.get('despues') or {}
        cambios = []
        for clave, etiqueta in ETIQUETAS.items():
            a, d = antes.get(clave), despues.get(clave)
            if clave == 'monto':
                try:
                    a = None if a in (None, '') else float(a)
                    d = None if d in (None, '') else float(d)
                except (TypeError, ValueError):
                    pass
            if clave == 'fecha':
                a, d = (str(a)[:10] if a else a), (str(d)[:10] if d else d)
            if clave in despues and (a or None) != (d or None):
                cambios.append(f'{etiqueta}: {_corto(a)} → {_corto(d)}')
        return 'Editó la donación. ' + ('; '.join(cambios) if cambios else 'Sin cambios en los datos.')
    return accion.capitalize()


def _resolver_donante(cur, actor, data):
    """Vincula la donación a un donante registrado. Si el nombre es nuevo, lo registra."""
    if data['id_donante']:
        filas = rows(cur, 'SELECT id_donante, nombre FROM fm_donantes WHERE id_donante = :id', id=data['id_donante'])
        if not filas:
            raise DomainError('El donante seleccionado no existe.', 404)
        data['donante'] = filas[0]['nombre']
        return data
    # Un donante inactivo también cuenta como registrado: crear otro igual duplicaría su historial.
    filas = rows(cur, """SELECT id_donante, nombre FROM fm_donantes WHERE LOWER(nombre) = :n
        ORDER BY CASE WHEN estado = 'ACTIVO' THEN 0 ELSE 1 END, id_donante""", n=data['donante'].lower())
    if filas:
        data['id_donante'], data['donante'] = filas[0]['id_donante'], filas[0]['nombre']
        return data
    out = cur.var(oracledb.NUMBER)
    cur.execute("""INSERT INTO fm_donantes (nombre, tipo_donante, creado_por)
        VALUES (:nombre, 'PERSONA', :actor) RETURNING id_donante INTO :out""",
                nombre=data['donante'], actor=actor['id_usuario'], out=out)
    data['id_donante'] = int(out.getvalue()[0])
    return data


def _filtros(args):
    clauses, params = [], {}
    q = args.get('q', '').strip()
    if q:
        # Sin tildes en ambos lados: "quiros" encuentra "Quirós".
        sin_tildes = "TRANSLATE(LOWER({}), 'áéíóúü', 'aeiouu')"
        clauses.append('(' + sin_tildes.format('d.donante') + ' LIKE :q OR '
                       + sin_tildes.format("COALESCE(d.descripcion, ' ')") + ' LIKE :q)')
        params['q'] = '%' + q.lower()[:100].translate(str.maketrans('áéíóúü', 'aeiouu')) + '%'
    for key, validos in (('tipo', ('MONETARIA', 'MATERIAL')), ('estado', ('ACTIVA', 'ANULADA')),
                         ('categoria', (CATEGORIA_DINERO,) + CATEGORIAS_ESPECIE), ('destino', DESTINOS)):
        value = args.get(key)
        if value == 'SIN' and key in ('categoria', 'destino'):
            clauses.append(f'd.{key} IS NULL')
        elif value:
            if value not in validos:
                raise DomainError('Filtro inválido.')
            clauses.append(f'd.{key} = :{key}')
            params[key] = value
    donante = args.get('id_donante')
    if donante:
        if not donante.isdigit():
            raise DomainError('Filtro inválido.')
        clauses.append('d.id_donante = :id_donante')
        params['id_donante'] = int(donante)
    for key, operator in (('desde', '>='), ('hasta', '<=')):
        value = args.get(key)
        if value:
            try:
                params[key] = date.fromisoformat(value)
            except ValueError:
                raise DomainError('Fecha de filtro inválida.') from None
            clauses.append(f'd.fecha {operator} :{key}')
    if params.get('desde') and params.get('hasta') and params['desde'] > params['hasta']:
        raise DomainError('La fecha "desde" debe ser anterior a la fecha "hasta".')
    return (' WHERE ' + ' AND '.join(clauses) if clauses else ''), params


def _consultar(cur, args=None):
    where, params = _filtros(request.args if args is None else args)
    return rows(cur, CONSULTA + where + ' ORDER BY d.fecha DESC, d.id_donacion DESC', **params)


def _numero(v):
    return float(v or 0)


def calcular_resumen(items):
    activas = [i for i in items if i['estado'] == 'ACTIVA']
    dinero = [i for i in activas if i['tipo'] == 'MONETARIA']
    total = sum(_numero(i['monto']) for i in dinero)
    por_categoria, por_destino = {}, {}
    for i in activas:
        cat = i.get('categoria') or 'Sin clasificar'
        des = i.get('destino') or 'Sin destino'
        for grupo, clave in ((por_categoria, cat), (por_destino, des)):
            g = grupo.setdefault(clave, {'cantidad': 0, 'monto': 0.0})
            g['cantidad'] += 1
            g['monto'] += _numero(i['monto'])
    orden = lambda d: [dict(nombre=k, **v) for k, v in sorted(d.items(), key=lambda kv: -kv[1]['cantidad'])]
    return {'total_monetario': total, 'cantidad': len(activas), 'monetarias': len(dinero),
            'materiales': len(activas) - len(dinero), 'promedio': total / len(dinero) if dinero else 0,
            'anuladas': len(items) - len(activas), 'donantes': len({i['donante'].lower() for i in activas}),
            'por_categoria': orden(por_categoria), 'por_destino': orden(por_destino)}


# ------------------------------------------------------------------ rutas

@bp.errorhandler(oracledb.Error)
def fallo(error):
    current_app.logger.exception('Error Oracle en donaciones')
    return jsonify(error='No se pudo acceder a Donaciones. Revise la conexión y ejecute preparar_donaciones.py.'), 503


@bp.get('/sesion')
@protected
def sesion():
    with db() as (cur, actor):
        permit(actor, *VER)
        session.setdefault('roles_csrf', secrets.token_urlsafe(32))
        return jsonify(csrf=session['roles_csrf'], permisos=sorted(actor['permisos']),
                       nombre=actor.get('nombre_completo'))


@bp.get('/catalogo')
@protected
def catalogo():
    return jsonify(metodos_dinero=list(METODOS_DINERO), metodo_especie=METODO_ESPECIE,
                   categorias=list(CATEGORIAS_ESPECIE), destinos=list(DESTINOS), tipos_donante=list(TIPOS_DONANTE))


@bp.get('')
@protected
def listar():
    with db() as (cur, actor):
        permit(actor, *VER)
        return jsonify(items=[serial(i) for i in _consultar(cur)])


@bp.get('/resumen')
@protected
def resumen():
    """Totales del período filtrado (por defecto, el mes en curso)."""
    args = request.args.to_dict()
    if not args.get('desde') and not args.get('hasta'):
        args.update(desde=hoy().replace(day=1).isoformat(), hasta=hoy().isoformat())
    with db() as (cur, actor):
        permit(actor, *VER, *EXPORTAR)
        datos = calcular_resumen(_consultar(cur, args))
        datos.update(desde=args.get('desde'), hasta=args.get('hasta'))
        return jsonify(datos)


@bp.get('/exportar')
@protected
def exportar():
    with db() as (cur, actor):
        permit(actor, *EXPORTAR)
        items = _consultar(cur)
    encabezados = ['N.º', 'Fecha', 'Donante', 'Tipo', 'Clasificación', 'Destino', 'Monto (CRC)', 'Descripción',
                   'Método', 'Estado', 'Registrado por']
    filas = [[f"DON-{i['id_donacion']:05d}", str(_valor(i['fecha']))[:10], i['donante'],
              'Dinero' if i['tipo'] == 'MONETARIA' else 'En especie', i.get('categoria') or 'Sin clasificar',
              i.get('destino') or '', _numero(i['monto']) if i['monto'] is not None else '',
              _valor(i['descripcion']) or '', i['metodo'], 'Activa' if i['estado'] == 'ACTIVA' else 'Anulada',
              i.get('responsable') or ''] for i in items]
    res = calcular_resumen(items)
    resumen_filas = [['Total en dinero (CRC)', res['total_monetario']], ['Donaciones activas', res['cantidad']],
                     ['En dinero', res['monetarias']], ['En especie', res['materiales']],
                     ['Donantes distintos', res['donantes']], ['Anuladas', res['anuladas']]]
    resumen_filas += [['Clasificación: ' + c['nombre'], c['cantidad']] for c in res['por_categoria']]
    resumen_filas += [['Destino: ' + c['nombre'], c['cantidad']] for c in res['por_destino']]
    sufijo = '-'.join(filter(None, [request.args.get('desde'), request.args.get('hasta')])) or hoy().isoformat()
    return respuesta_xlsx(f'donaciones-{sufijo}.xlsx',
                          [('Donaciones', encabezados, filas), ('Resumen', ['Concepto', 'Valor'], resumen_filas)])


@bp.get('/<int:id>')
@protected
def detalle(id):
    """Datos de una donación para el comprobante imprimible."""
    with db() as (cur, actor):
        permit(actor, *COMPROBANTE)
        filas = rows(cur, CONSULTA + ' WHERE d.id_donacion = :id', id=id)
        if not filas:
            raise DomainError('Donación no encontrada.', 404)
        datos = serial(filas[0])
        datos['numero'] = f'DON-{id:05d}'
        datos['emitido'] = datetime.now(TZ).replace(tzinfo=None).isoformat(timespec='minutes')
        datos['emitido_por'] = actor.get('nombre_completo')
        if datos.get('id_donante'):
            donante = rows(cur, 'SELECT * FROM fm_donantes WHERE id_donante = :id', id=datos['id_donante'])
            datos['donante_datos'] = serial_donante(donante[0], actor) if donante else None
        return jsonify(datos)


@bp.post('')
@protected
def crear():
    data = validar(body())
    with db(write=True) as (cur, actor):
        permit(actor, 'donaciones.crear')
        data = _resolver_donante(cur, actor, data)
        out = cur.var(oracledb.NUMBER)
        cur.execute("""INSERT INTO fm_donaciones (donante, tipo, monto, descripcion, fecha, metodo, categoria, destino,
                id_donante, creado_por)
            VALUES (:donante, :tipo, :monto, :descripcion, :fecha, :metodo, :categoria, :destino, :id_donante, :actor)
            RETURNING id_donacion INTO :out""", **data, actor=actor['id_usuario'], out=out)
        id = int(out.getvalue()[0])
        historial(cur, id, 'REGISTRO', actor, data)
        return jsonify(ok=True, id=id), 201


@bp.put('/<int:id>')
@protected
def editar(id):
    data = validar(body())
    with db(write=True) as (cur, actor):
        permit(actor, 'donaciones.modificar')
        old = rows(cur, 'SELECT * FROM fm_donaciones WHERE id_donacion = :id FOR UPDATE', id=id)
        if not old:
            raise DomainError('Donación no encontrada.', 404)
        if old[0]['estado'] != 'ACTIVA':
            raise DomainError('No se puede editar una donación anulada.', 409)
        data = _resolver_donante(cur, actor, data)
        cur.execute("""UPDATE fm_donaciones SET donante = :donante, tipo = :tipo, monto = :monto, descripcion = :descripcion,
                fecha = :fecha, metodo = :metodo, categoria = :categoria, destino = :destino, id_donante = :id_donante
            WHERE id_donacion = :id""", **data, id=id)
        historial(cur, id, 'EDICION', actor, dict(antes=serial(old[0]), despues=data))
        return jsonify(ok=True)


@bp.post('/<int:id>/anular')
@protected
def anular(id):
    motivo = body().get('motivo', '')
    if not isinstance(motivo, str) or not 5 <= len(motivo.strip()) <= 500:
        raise DomainError('Indique un motivo de anulación de 5 a 500 caracteres.')
    with db(write=True) as (cur, actor):
        permit(actor, 'donaciones.desactivar')
        cur.execute("UPDATE fm_donaciones SET estado = 'ANULADA' WHERE id_donacion = :id AND estado = 'ACTIVA'", id=id)
        if not cur.rowcount:
            raise DomainError('Donación inexistente o ya anulada.', 409)
        historial(cur, id, 'ANULACION', actor, dict(motivo=motivo.strip()))
        return jsonify(ok=True)


@bp.get('/<int:id>/historial')
@protected
def consultar_historial(id):
    with db() as (cur, actor):
        permit(actor, *VER)
        items = rows(cur, """SELECT h.accion, h.id_usuario, h.fecha, h.detalle, u.nombre_completo AS usuario
            FROM fm_donaciones_hist h LEFT JOIN usuarios u ON u.id_usuario = h.id_usuario
            WHERE h.id_donacion = :id ORDER BY h.id_historial""", id=id)
        salida = []
        for i in items:
            dato = serial(i)
            dato['resumen'] = resumen_historial(i['accion'], dato.pop('detalle'))
            salida.append(dato)
        return jsonify(items=salida)


# ------------------------------------------------------------------ donantes

@bp.get('/donantes')
@protected
def listar_donantes():
    with db() as (cur, actor):
        permit(actor, *VER)
        clauses, params = [], {}
        q = request.args.get('q', '').strip()
        if q:
            clauses.append('LOWER(n.nombre) LIKE :q')
            params['q'] = '%' + q.lower()[:100] + '%'
        if request.args.get('estado') in ('ACTIVO', 'INACTIVO'):
            clauses.append('n.estado = :estado')
            params['estado'] = request.args['estado']
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        items = rows(cur, f"""SELECT n.*,
                (SELECT COUNT(*) FROM fm_donaciones d WHERE d.id_donante = n.id_donante AND d.estado = 'ACTIVA') AS donaciones,
                (SELECT COALESCE(SUM(d.monto), 0) FROM fm_donaciones d
                    WHERE d.id_donante = n.id_donante AND d.estado = 'ACTIVA') AS total_monetario,
                (SELECT MAX(d.fecha) FROM fm_donaciones d WHERE d.id_donante = n.id_donante AND d.estado = 'ACTIVA') AS ultima
            FROM fm_donantes n{where} ORDER BY n.nombre""", **params)
        return jsonify(items=[serial_donante(i, actor) for i in items], ve_privados=ve_privados(actor))


@bp.post('/donantes')
@protected
def crear_donante():
    data = validar_donante(body())
    with db(write=True) as (cur, actor):
        permit(actor, 'donantes.gestionar', 'donaciones.crear')
        if rows(cur, 'SELECT 1 AS x FROM fm_donantes WHERE LOWER(nombre) = :n', n=data['nombre'].lower()):
            raise DomainError('Ya existe un donante con ese nombre.', 409)
        out = cur.var(oracledb.NUMBER)
        cur.execute("""INSERT INTO fm_donantes (nombre, tipo_donante, identificacion, telefono, correo, direccion, notas, creado_por)
            VALUES (:nombre, :tipo_donante, :identificacion, :telefono, :correo, :direccion, :notas, :actor)
            RETURNING id_donante INTO :out""", **data, actor=actor['id_usuario'], out=out)
        return jsonify(ok=True, id=int(out.getvalue()[0])), 201


@bp.put('/donantes/<int:id>')
@protected
def editar_donante(id):
    data = validar_donante(body())
    estado = body().get('estado', 'ACTIVO')
    if estado not in ('ACTIVO', 'INACTIVO'):
        raise DomainError('Estado inválido.')
    with db(write=True) as (cur, actor):
        permit(actor, 'donantes.gestionar')
        if not rows(cur, 'SELECT 1 AS x FROM fm_donantes WHERE id_donante = :id', id=id):
            raise DomainError('Donante no encontrado.', 404)
        if rows(cur, 'SELECT 1 AS x FROM fm_donantes WHERE LOWER(nombre) = :n AND id_donante <> :id',
                n=data['nombre'].lower(), id=id):
            raise DomainError('Ya existe otro donante con ese nombre.', 409)
        cur.execute("""UPDATE fm_donantes SET nombre = :nombre, tipo_donante = :tipo_donante, identificacion = :identificacion,
                telefono = :telefono, correo = :correo, direccion = :direccion, notas = :notas, estado = :estado
            WHERE id_donante = :id""", **data, estado=estado, id=id)
        # El nombre visible de sus donaciones sigue al donante.
        cur.execute('UPDATE fm_donaciones SET donante = :nombre WHERE id_donante = :id', nombre=data['nombre'], id=id)
        return jsonify(ok=True)


def init_app(app):
    app.register_blueprint(bp)
