"""Datos de demostración de octubre, noviembre y diciembre de 2026 (pocos por mes).

Completa los meses que tenían poca información: donaciones, visitas, avisos, permisos,
vacaciones, horas extra, asistencia y página institucional. Solo AGREGA filas; las que
agregó quedan anotadas en Backend/datos_trimestre.local.json para poder quitarlas después.

Agregar:  .\\.venv\\Scripts\\python.exe Backend\\datos_trimestre.py
Quitar:   .\\.venv\\Scripts\\python.exe Backend\\datos_trimestre.py --quitar
"""
import getpass
import json
import os
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

REGISTRO = Path(__file__).with_name('datos_trimestre.local.json')
LLAVES = {'fm_ofrecimientos': 'id_ofrecimiento', 'fm_donaciones_hist': 'id_historial', 'fm_donaciones': 'id_donacion',
          'fm_donantes': 'id_donante', 'fm_visitas': 'id_visita', 'fm_avisos': 'id_aviso', 'fm_sitio_items': 'id_item',
          'fm_sitio_consultas': 'id_consulta', 'permisos_vacaciones': 'id_permiso', 'horas_extra': 'id_hora_extra',
          'asistencia': 'id_asistencia'}

# Fecha, donante, tipo de donante, monto o None, descripción, método, clasificación, destino
DONACIONES = [
    ('2026-10-05', 'Panadería El Trigal', 'EMPRESA', None, '40 bollos de pan y repostería para la merienda.', 'Entrega física', 'Alimentos', 'Alimentación'),
    ('2026-10-09', 'Familia Rojas Vindas', 'PERSONA', 35000, 'Aporte mensual de la familia.', 'SINPE Móvil', 'Dinero', 'Uso general'),
    ('2026-10-16', 'Farmacia Santa Lucía', 'EMPRESA', None, 'Vitaminas, gasas y suero oral.', 'Entrega física', 'Medicamentos', 'Salud y medicamentos'),
    ('2026-10-22', 'Rotary Club San José', 'PERSONA', 120000, 'Para la reparación de la rampa de ingreso.', 'Transferencia', 'Dinero', 'Infraestructura y mantenimiento'),
    ('2026-10-29', 'Patricia Quirós Barrantes', 'PERSONA', None, '6 paquetes de pañales para adulto talla G.', 'Entrega física', 'Artículos de higiene', 'Higiene y cuidado'),
    ('2026-12-03', 'Farmacia Santa Lucía', 'EMPRESA', None, 'Crema para la piel y alcohol en gel.', 'Entrega física', 'Artículos de higiene', 'Higiene y cuidado'),
    ('2026-12-05', 'Familia Rojas Vindas', 'PERSONA', 45000, 'Para la cena navideña de los residentes.', 'SINPE Móvil', 'Dinero', 'Actividades recreativas'),
    ('2026-12-08', 'Panadería El Trigal', 'EMPRESA', None, '12 queques navideños.', 'Entrega física', 'Alimentos', 'Actividades recreativas'),
]
# Usuario visitante, tipo, monto, descripción, método, fecha de entrega, solicitud. El estado es PENDIENTE.
OFRECIDAS = [
    ('pquiros', 'MATERIAL', None, 'Cobijas nuevas para los residentes.', 'Entrega en recepción', '2026-12-15', '2026-12-08'),
    ('esalas', 'MONETARIA', 30000, 'Para los regalos de Navidad.', 'SINPE Móvil', '2026-12-18', '2026-12-09'),
]
# Usuario, residente, relación, fecha, hora, personas, estado, nota
VISITAS = [
    ('esalas', 'Teresa', 'Familiar', '2026-10-03', '10:00', 2, 'CONFIRMADA', None),
    ('pquiros', 'Francisco', 'Nieto', '2026-10-10', '14:00', 2, 'CONFIRMADA', 'Le llevamos fruta picada.'),
    ('mhernandez', 'Daniel', 'Amigo', '2026-10-17', '11:00', 1, 'CONFIRMADA', None),
    ('esalas', 'Patricia', 'Familiar', '2026-10-21', '15:00', 3, 'RECHAZADA', None),
    ('pquiros', 'Francisco', 'Nieto', '2026-10-31', '10:30', 2, 'CONFIRMADA', 'Visita de cumpleaños.'),
    ('esalas', 'Teresa', 'Familiar', '2026-12-12', '10:00', 2, 'CONFIRMADA', None),
    ('mhernandez', 'Daniel', 'Amigo', '2026-12-16', '15:00', 1, 'PENDIENTE', None),
    ('pquiros', 'Francisco', 'Nieto', '2026-12-19', '14:00', 3, 'PENDIENTE', 'Queremos llevarle un tamal y música navideña.'),
]
# Título, mensaje, desde, hasta
AVISOS = [
    ('Semana de la persona adulta mayor', 'Celebramos con música, juegos de mesa y un café con las familias.', '2026-10-01', '2026-10-07'),
    ('Jornada de vacunación contra la influenza', 'El personal de salud vacunará a los residentes. Ese día no habrá visitas por la mañana.', '2026-10-19', '2026-10-21'),
    ('Posada navideña con las familias', 'Los esperamos el viernes 18 de diciembre a las 2:00 p. m. en el salón principal.', '2026-12-10', '2026-12-18'),
]
# Colaborador, clase, tipo, desde, hasta, días, estado, motivo
PERMISOS = [
    (24, 'PERMISO', 'MEDICO', '2026-10-06', '2026-10-06', 1, 'APROBADO', 'Cita médica en la clínica de la CCSS.'),
    (42, 'VACACIONES', 'VACACIONES', '2026-10-15', '2026-10-16', 2, 'APROBADO', 'Descanso con la familia.'),
    (30, 'PERMISO', 'PERSONAL', '2026-10-20', '2026-10-20', 1, 'RECHAZADO', 'Trámite bancario por la tarde.'),
    (31, 'PERMISO', 'MEDICO', '2026-10-28', '2026-10-28', 1, 'APROBADO', 'Cita de control odontológico.'),
    (32, 'VACACIONES', 'VACACIONES', '2026-10-22', '2026-10-22', 1, 'APROBADO', 'Graduación de un familiar.'),
    (31, 'PERMISO', 'PERSONAL', '2026-12-17', '2026-12-17', 1, 'PENDIENTE', 'Acto de graduación de mi hija.'),
    (30, 'VACACIONES', 'VACACIONES', '2026-12-28', '2026-12-29', 2, 'PENDIENTE', 'Vacaciones de fin de año.'),
]
# Colaborador, fecha, minutos después de su jornada, categoría, motivo, estado
HORAS = [
    (25, '2026-10-07', 120, 'Cobertura de turno', 'Cubrió la salida anticipada de una compañera.', 'APROBADO'),
    (32, '2026-10-13', 90, 'Labores administrativas', 'Ordenó los expedientes para la revisión del mes.', 'APROBADO'),
    (31, '2026-10-19', 120, 'Actividad institucional', 'Apoyó la jornada de vacunación.', 'APROBADO'),
    (42, '2026-10-23', 60, 'Atención de residentes', 'Acompañó a un residente hasta que llegó su familia.', 'RECHAZADO'),
    (30, '2026-10-30', 90, 'Cobertura de turno', 'Esperó el relevo del turno de la noche.', 'APROBADO'),
    (31, '2026-12-02', 120, 'Actividad institucional', 'Decoró el salón principal para Navidad.', 'APROBADO'),
    (32, '2026-12-04', 90, 'Labores administrativas', 'Registró las donaciones recibidas en la semana.', 'APROBADO'),
    (42, '2026-12-08', 60, 'Atención de residentes', 'Acompañó a una residente en la sala de espera del EBAIS.', 'PENDIENTE'),
]
# Semana completa de octubre de cinco personas: minutos de diferencia al entrar por día.
SEMANA_OCTUBRE = date(2026, 10, 26)
ASISTENCIA = {24: (-4, -2, 12, -6, -1), 25: (-8, -3, -5, 0, -2), 30: (-1, 18, -4, -2, -7),
              31: (-5, -6, None, -3, -2), 32: (-2, -9, -1, None, -4)}
JUSTIFICADAS = {31: 'Cita de control odontológico, con comprobante.'}

NOTICIAS = [
    ('2026-10-02', 'Celebramos el mes de la persona adulta mayor', 'Iniciamos octubre con música, juegos de mesa y un café compartido entre residentes, familias y personal.'),
    ('2026-10-12', 'Nuevo espacio de jardín', 'Los residentes sembraron hierbas y flores en el jardín, que ahora cuidan juntos cada mañana.'),
    ('2026-10-20', 'Jornada de vacunación', 'Nuestros residentes recibieron la vacuna contra la influenza con el apoyo del personal de salud.'),
    ('2026-10-30', 'Tarde de mascaradas', 'Cerramos el mes con una tarde de mascaradas y cimarrona en el salón principal.'),
    ('2026-11-06', 'Taller de memoria', 'Comenzamos un taller semanal con fotografías, canciones y juegos para ejercitar la memoria.'),
    ('2026-11-14', 'Gracias por las donaciones de alimentos', 'Los víveres recibidos este mes apoyan la cocina del hogar. Gracias a cada persona que colaboró.'),
    ('2026-11-21', 'Cumpleañeros de noviembre', 'Celebramos a los cumpleañeros del mes con queque, música y la visita de sus familias.'),
    ('2026-11-28', 'Encendimos el árbol de Navidad', 'Residentes y personal decoraron el árbol y el portal del hogar.'),
    ('2026-12-01', 'Abierta la recolección de regalos', 'Durante diciembre recibimos regalos para los residentes en la recepción, en horario de visitas.'),
    ('2026-12-04', 'Tarde de villancicos', 'Un grupo de voluntarios compartió villancicos y rompope sin licor con los residentes.'),
    ('2026-12-08', 'Elaboración de tamales', 'Los residentes compartieron sus recetas y ayudaron a preparar los tamales de la temporada.'),
    ('2026-12-10', 'Los esperamos en la posada navideña', 'Será el viernes 18 de diciembre a las 2:00 p. m. en el salón principal.'),
]
SERVICIOS = [
    ('Cuidado diario', 'Acompañamiento en alimentación, higiene y descanso.'),
    ('Atención de la salud', 'Control de medicamentos y seguimiento de citas médicas.'),
    ('Alimentación', 'Menú balanceado según las necesidades de cada residente.'),
    ('Actividades recreativas', 'Música, manualidades, juegos de mesa y paseos por el jardín.'),
    ('Apoyo a las familias', 'Horario de visitas y comunicación constante con cada familia.'),
]
# Fecha, nombre, correo, asunto, mensaje, estado
CONSULTAS = [
    ('2026-10-08', 'Lorena Castro Arias', 'lorena.castro@correo.test', 'Ingreso de un familiar', 'Buenas tardes, quisiera conocer los requisitos de ingreso para mi papá.', 'ATENDIDA'),
    ('2026-10-24', 'Óscar Jiménez Mora', 'oscar.jimenez@correo.test', 'Voluntariado', 'Me gustaría ayudar los sábados con las actividades recreativas.', 'ATENDIDA'),
    ('2026-11-12', 'Marcela Vega Solís', 'marcela.vega@correo.test', 'Donación de ropa', 'Tengo ropa de abrigo en buen estado. ¿En qué horario la puedo llevar?', 'ATENDIDA'),
    ('2026-11-25', 'Gustavo Araya León', 'gustavo.araya@correo.test', 'Horario de visitas', '¿Puedo visitar a un amigo un sábado en la tarde?', 'ATENDIDA'),
    ('2026-12-07', 'Rebeca Salazar Núñez', 'rebeca.salazar@correo.test', 'Regalos de Navidad', 'Somos un grupo de vecinos y queremos llevar regalos. ¿Cuántos residentes hay?', 'NUEVA'),
]

DIA = date.fromisoformat


def a_las(dia, hora=10, minuto=0):
    return datetime.combine(DIA(dia) if isinstance(dia, str) else dia, time(hora, minuto))


def agregar(cur):
    from HorasExtra import calculo
    ids = {tabla: [] for tabla in LLAVES}

    def insertar(tabla, **valores):
        salida = cur.var(int)
        columnas = ', '.join(valores)
        marcas = ', '.join(f':{c}' for c in valores)
        cur.execute(f'INSERT INTO {tabla} ({columnas}) VALUES ({marcas}) RETURNING {LLAVES[tabla]} INTO :nuevo_id',
                    **valores, nuevo_id=salida)
        nuevo = int(salida.getvalue()[0])
        ids[tabla].append(nuevo)
        return nuevo

    cur.execute("""SELECT MIN(u.id_usuario) FROM usuarios u JOIN usuarios_roles ur ON ur.id_usuario = u.id_usuario
        JOIN roles r ON r.id_rol = ur.id_rol
        WHERE UPPER(r.nombre_rol) = 'ADMINISTRADOR' AND u.estado = 'ACTIVO' AND u.id_colaborador IS NOT NULL""")
    admin = cur.fetchone()[0]
    cur.execute('SELECT LOWER(nombre_usuario), id_usuario FROM usuarios')
    cuentas = dict(cur.fetchall())
    cur.execute("SELECT nombre_completo FROM adultos_mayores WHERE UPPER(NVL(estado, 'ACTIVO')) = 'ACTIVO'")
    residentes = [f[0] for f in cur.fetchall()]
    cur.execute("""SELECT id_colaborador, horario, salario_mensual FROM colaboradores
        WHERE estado = 'ACTIVO' AND horario IS NOT NULL""")
    personal = {f[0]: f for f in cur.fetchall()}

    for fecha, donante, clase, monto, descripcion, metodo, categoria, destino in DONACIONES:
        cur.execute('SELECT MIN(id_donante) FROM fm_donantes WHERE LOWER(nombre) = LOWER(:n)', n=donante)
        codigo = cur.fetchone()[0] or insertar('fm_donantes', nombre=donante, tipo_donante=clase, creado_por=admin,
                                               fecha_registro=a_las(fecha))
        tipo = 'MONETARIA' if monto else 'MATERIAL'
        datos = dict(donante=donante, tipo=tipo, monto=monto, descripcion=descripcion, metodo=metodo,
                     categoria=categoria, destino=destino)
        donacion = insertar('fm_donaciones', **datos, fecha=DIA(fecha), id_donante=codigo, creado_por=admin,
                            fecha_registro=a_las(fecha, 11))
        insertar('fm_donaciones_hist', id_donacion=donacion, accion='REGISTRO', id_usuario=admin,
                 fecha=a_las(fecha, 11), detalle=json.dumps({**datos, 'fecha': fecha}, ensure_ascii=False))

    for usuario, tipo, monto, descripcion, metodo, entrega, solicitud in OFRECIDAS:
        if usuario in cuentas:
            insertar('fm_ofrecimientos', id_usuario=cuentas[usuario], tipo=tipo, monto=monto, descripcion=descripcion,
                     metodo=metodo, fecha_entrega=DIA(entrega), estado='PENDIENTE', fecha_solicitud=a_las(solicitud, 9))

    for usuario, nombre, relacion, fecha, hora, personas, estado, nota in VISITAS:
        residente = next((r for r in residentes if r.startswith(nombre)), None)
        if usuario not in cuentas or not residente:
            continue
        solicitada = min(a_las(DIA(fecha) - timedelta(days=4), 9), a_las('2026-12-09', 16))
        resuelta = estado != 'PENDIENTE'
        insertar('fm_visitas', id_usuario=cuentas[usuario], residente=residente, relacion=relacion, fecha=DIA(fecha),
                 hora=hora, personas=personas, nota=nota, estado=estado, fecha_solicitud=solicitada,
                 resuelto_por=admin if resuelta else None,
                 fecha_resolucion=solicitada + timedelta(hours=3) if resuelta else None,
                 respuesta='Ese día el hogar tiene jornada de vacunación. Por favor escoja otra fecha.'
                 if estado == 'RECHAZADA' else None)

    for titulo, mensaje, desde, hasta in AVISOS:
        insertar('fm_avisos', titulo=titulo, mensaje=mensaje, fecha_inicio=DIA(desde), fecha_fin=DIA(hasta),
                 estado='PUBLICADO', creado_por=admin, fecha_creacion=a_las(desde, 0, 5))

    for cid, clase, tipo, desde, hasta, dias, estado, motivo in PERMISOS:
        if cid not in personal:
            continue
        resuelta = estado != 'PENDIENTE'
        insertar('permisos_vacaciones', id_colaborador=cid, clase_solicitud=clase, tipo_permiso=tipo,
                 fecha_inicio=DIA(desde), fecha_fin=DIA(hasta), dias_solicitados=dias, motivo=motivo,
                 estado_aprobacion=estado, notificacion_leida=1, resuelto_por=admin if resuelta else None,
                 fecha_resolucion=a_las(DIA(desde) - timedelta(days=3), 15) if resuelta else None)

    for cid, fecha, minutos, categoria, motivo, estado in HORAS:
        if cid not in personal:
            continue
        _, horario, salario = personal[cid]
        entrada, salida = (time(*map(int, h.strip().split(':')[:2])) for h in horario.split(' - '))
        _, desde = calculo.periodo(DIA(fecha), entrada, salida)
        hasta = desde + timedelta(minutes=minutos)
        horas = Decimal(str(calculo.horas(calculo.minutos(desde, hasta))))
        pago = calculo.desglose(horas, salario, horario, False) if estado == 'APROBADO' else {}
        resuelta = estado != 'PENDIENTE'
        insertar('horas_extra', id_colaborador=cid, fecha=DIA(fecha), hora_inicio=desde, hora_fin=hasta,
                 tipo_horario=calculo.tipo_jornada(desde, hasta), cantidad_horas=float(horas),
                 categoria_motivo=categoria, motivo=motivo, es_feriado=0, estado_permiso=estado,
                 registrado_por=admin, fecha_registro=hasta, notificacion_leida=1,
                 valor_hora=pago.get('valor_hora'), factor_pago=pago.get('factor'), pago_extra=pago.get('monto'),
                 resuelto_por=admin if resuelta else None,
                 fecha_resolucion=a_las(DIA(fecha) + timedelta(days=1), 9) if resuelta else None,
                 observacion_resolucion='Las horas no se coordinaron antes con la jefatura.' if estado == 'RECHAZADO' else None)

    for cid, diferencias in ASISTENCIA.items():
        if cid not in personal:
            continue
        entrada, salida = (time(*map(int, h.strip().split(':')[:2])) for h in personal[cid][1].split(' - '))
        for n, diferencia in enumerate(diferencias):
            dia = SEMANA_OCTUBRE + timedelta(days=n)
            cur.execute('SELECT COUNT(*) FROM asistencia WHERE id_colaborador = :c AND fecha = :f', c=cid, f=dia)
            if cur.fetchone()[0]:
                continue
            inicio, fin = calculo.periodo(dia, entrada, salida)
            if diferencia is None:
                nota = JUSTIFICADAS.get(cid)
                insertar('asistencia', id_colaborador=cid, fecha=dia,
                         estado_asistencia='JUSTIFICADA' if nota else 'AUSENCIA', observaciones=nota)
            else:
                insertar('asistencia', id_colaborador=cid, fecha=dia, hora_entrada=inicio + timedelta(minutes=diferencia),
                         hora_salida=fin + timedelta(minutes=2 + n), estado_asistencia='TARDANZA' if diferencia > 5 else 'PUNTUAL')

    for fecha, titulo, texto in NOTICIAS:
        insertar('fm_sitio_items', tipo='NOTICIA', titulo=titulo, texto=texto, fecha_publicacion=DIA(fecha), orden=0,
                 estado='ACTIVO', creado_por=admin, fecha_registro=a_las(fecha))
    for orden, (titulo, texto) in enumerate(SERVICIOS, 1):
        insertar('fm_sitio_items', tipo='SERVICIO', titulo=titulo, texto=texto, fecha_publicacion=DIA('2026-10-01'),
                 orden=orden, estado='ACTIVO', creado_por=admin, fecha_registro=a_las('2026-10-01'))
    for fecha, nombre, correo, asunto, mensaje, estado in CONSULTAS:
        atendida = estado == 'ATENDIDA'
        insertar('fm_sitio_consultas', nombre=nombre, correo=correo, asunto=asunto, mensaje=mensaje,
                 fecha=a_las(fecha, 14), estado=estado, atendida_por=admin if atendida else None,
                 fecha_atencion=a_las(DIA(fecha) + timedelta(days=1), 9) if atendida else None)
    return {t: v for t, v in ids.items() if v}


def quitar(cur, ids):
    """Borra únicamente las filas anotadas. Un donante que ya tiene otras donaciones se conserva."""
    total = 0
    for tabla, llave in LLAVES.items():
        for codigo in ids.get(tabla, []):
            if tabla == 'fm_donaciones':  # cambios hechos después sobre esa misma donación
                cur.execute('DELETE FROM fm_donaciones_hist WHERE id_donacion = :c', c=codigo)
            if tabla == 'fm_donantes':
                cur.execute('SELECT COUNT(*) FROM fm_donaciones WHERE id_donante = :c', c=codigo)
                if cur.fetchone()[0]:
                    continue
            cur.execute(f'DELETE FROM {tabla} WHERE {llave} = :c', c=codigo)
            total += cur.rowcount
    return total


def main():
    for clave, valor in (('DB_USER', 'FUNDACION_MARIA'), ('DB_HOST', '127.0.0.1'), ('DB_PORT', '1521'), ('DB_SERVICE', 'xepdb1')):
        os.environ.setdefault(clave, valor)
    if not os.environ.get('DB_PASSWORD'):
        os.environ['DB_PASSWORD'] = getpass.getpass('Contraseña de Oracle FUNDACION_MARIA: ')
    from conexion import obtener_conexion
    borrar = '--quitar' in sys.argv
    if borrar != REGISTRO.exists():
        return print('No hay datos de demostración que quitar.' if borrar else 'Los datos de demostración ya están cargados.')
    con = obtener_conexion()
    try:
        with con.cursor() as cur:
            if borrar:
                print(f"Filas quitadas: {quitar(cur, json.loads(REGISTRO.read_text('utf-8')))}")
            else:
                ids = agregar(cur)
                REGISTRO.write_text(json.dumps(ids, indent=1), 'utf-8')
                print('Filas agregadas:', {t: len(v) for t, v in ids.items()})
        con.commit()
        if borrar:
            REGISTRO.unlink()
    except Exception:
        con.rollback()
        if not borrar:
            REGISTRO.unlink(missing_ok=True)
        raise
    finally:
        con.close()


if __name__ == '__main__':
    main()
