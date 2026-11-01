"""Donaciones: permisos vigentes, CSRF y transacciones Oracle."""
import json
import secrets
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
import oracledb
from flask import Blueprint, jsonify, request, session, current_app
from HorasExtra.api import db, protected, permit
from roles.api import body
from roles.service import DomainError, rows

bp = Blueprint('donaciones', __name__, url_prefix='/api/donaciones')

def validar(data):
    def texto(key, limit, required=True):
        value = data.get(key, '')
        if not isinstance(value, str):
            raise DomainError('Campo inválido: ' + key)
        value = value.strip()
        if (required and not value) or len(value) > limit:
            raise DomainError('Revise el campo ' + key)
        return value
    tipo = texto('tipo', 10)
    if tipo not in ('MONETARIA', 'MATERIAL'):
        raise DomainError('Seleccione un tipo válido.')
    try:
        fecha = date.fromisoformat(texto('fecha', 10))
    except ValueError:
        raise DomainError('Ingrese una fecha válida.') from None
    if fecha > datetime.now(ZoneInfo('America/Costa_Rica')).date():
        raise DomainError('La fecha no puede ser futura.')
    monto = None
    if tipo == 'MONETARIA':
        try:
            monto = Decimal(str(data.get('monto', '')))
            if not monto.is_finite() or monto <= 0 or monto >= Decimal('1000000000000') or monto != monto.quantize(Decimal('.01')):
                raise ValueError()
        except (ValueError, InvalidOperation):
            raise DomainError('Ingrese un monto positivo con máximo dos decimales.') from None
    descripcion = texto('descripcion', 1000, tipo == 'MATERIAL')
    metodo = texto('metodo', 30)
    if (tipo == 'MATERIAL' and metodo != 'Entrega física') or (tipo == 'MONETARIA' and metodo not in ('Transferencia', 'Efectivo', 'SINPE Móvil', 'MercadoPago')):
        raise DomainError('Seleccione un método acorde al tipo de donación.')
    return dict(donante=texto('donante', 150), tipo=tipo, fecha=fecha, monto=monto,
                descripcion=descripcion, metodo=metodo)

def serial(row):
    return {k: (v.read() if hasattr(v, 'read') else v.isoformat() if isinstance(v, (date, datetime)) else str(v) if isinstance(v, Decimal) else v) for k,v in row.items()}

def historial(cur, id, accion, actor, data):
    cur.execute("INSERT INTO fm_donaciones_hist (id_donacion, accion, id_usuario, detalle) VALUES (:id, :accion, :actor, :detalle)",
                id=id, accion=accion, actor=actor['id_usuario'], detalle=json.dumps(data, default=str, ensure_ascii=False))

@bp.errorhandler(oracledb.Error)
def fallo(error):
    current_app.logger.exception('Error Oracle en donaciones')
    return jsonify(error='No se pudo acceder a Donaciones. Revise la conexión y ejecute preparar_donaciones.py.'), 503

@bp.get('/sesion')
@protected
def sesion():
    with db() as (cur, actor):
        permit(actor, 'donaciones.consultar', 'donantes.gestionar')
        session.setdefault('roles_csrf', secrets.token_urlsafe(32))
        return jsonify(csrf=session['roles_csrf'], permisos=sorted(actor['permisos']))

@bp.get('')
@protected
def listar():
    with db() as (cur, actor):
        permit(actor, 'donaciones.consultar', 'donantes.gestionar')
        clauses=[]; params={}
        q=request.args.get('q', '').strip()
        if q:
            clauses.append('LOWER(donante) LIKE :q'); params['q']='%'+q.lower()+'%'
        for key in ('tipo','estado'):
            value=request.args.get(key)
            if value:
                if value not in (('MONETARIA','MATERIAL') if key=='tipo' else ('ACTIVA','ANULADA')):
                    raise DomainError('Filtro inválido.')
                clauses.append(key+' = :'+key); params[key]=value
        for key,operator in (('desde','>='),('hasta','<=')):
            value=request.args.get(key)
            if value:
                try: params[key]=date.fromisoformat(value)
                except ValueError: raise DomainError('Fecha de filtro inválida.') from None
                clauses.append('fecha '+operator+' :'+key)
        if params.get('desde') and params.get('hasta') and params['desde']>params['hasta']:
            raise DomainError('El rango de fechas es inválido.')
        where=' WHERE '+' AND '.join(clauses) if clauses else ''
        items=rows(cur, 'SELECT * FROM fm_donaciones'+where+' ORDER BY fecha DESC, id_donacion DESC', **params)
        return jsonify(items=[serial(i) for i in items])

@bp.post('')
@protected
def crear():
    data=validar(body())
    with db(write=True) as (cur, actor):
        permit(actor, 'donaciones.crear')
        out=cur.var(oracledb.NUMBER)
        cur.execute("""INSERT INTO fm_donaciones (donante,tipo,monto,descripcion,fecha,metodo,creado_por)
            VALUES (:donante,:tipo,:monto,:descripcion,:fecha,:metodo,:actor) RETURNING id_donacion INTO :out""", **data, actor=actor['id_usuario'], out=out)
        id=int(out.getvalue()[0]); historial(cur,id,'REGISTRO',actor,data)
        return jsonify(ok=True,id=id),201

@bp.put('/<int:id>')
@protected
def editar(id):
    data=validar(body())
    with db(write=True) as (cur, actor):
        permit(actor, 'donaciones.modificar')
        old=rows(cur,'SELECT * FROM fm_donaciones WHERE id_donacion=:id FOR UPDATE',id=id)
        if not old: raise DomainError('Donación no encontrada.',404)
        if old[0]['estado']!='ACTIVA': raise DomainError('No se puede editar una donación anulada.',409)
        cur.execute("""UPDATE fm_donaciones SET donante=:donante,tipo=:tipo,monto=:monto,descripcion=:descripcion,fecha=:fecha,metodo=:metodo WHERE id_donacion=:id""",**data,id=id)
        historial(cur,id,'EDICION',actor,dict(antes=old[0],despues=data))
        return jsonify(ok=True)

@bp.post('/<int:id>/anular')
@protected
def anular(id):
    motivo=body().get('motivo','')
    if not isinstance(motivo,str) or not 5<=len(motivo.strip())<=500:
        raise DomainError('Indique un motivo de anulación de 5 a 500 caracteres.')
    with db(write=True) as (cur, actor):
        permit(actor,'donaciones.desactivar')
        cur.execute("UPDATE fm_donaciones SET estado='ANULADA' WHERE id_donacion=:id AND estado='ACTIVA'",id=id)
        if not cur.rowcount: raise DomainError('Donación inexistente o ya anulada.',409)
        historial(cur,id,'ANULACION',actor,dict(motivo=motivo.strip()))
        return jsonify(ok=True)

@bp.get('/<int:id>/historial')
@protected
def consultar_historial(id):
    with db() as (cur,actor):
        permit(actor,'donaciones.consultar','donantes.gestionar')
        items=rows(cur,'SELECT accion,id_usuario,fecha,detalle FROM fm_donaciones_hist WHERE id_donacion=:id ORDER BY id_historial',id=id)
        return jsonify(items=[serial(i) for i in items])

def init_app(app):
    app.register_blueprint(bp)
