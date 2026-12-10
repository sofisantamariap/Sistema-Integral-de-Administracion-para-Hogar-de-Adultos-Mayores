"""Actividad de práctica para la demostración: asistencia del mes, horas extra,
visitas, donaciones y un aviso para visitantes.

Lo usa cargar_datos_demo.py. Todo es repetible: si ya hay actividad de práctica, no se duplica.
Los valores se eligen de forma fija a partir del colaborador y la fecha, para que cada vez que
se cargue salgan los mismos resultados.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import zlib

from HorasExtra import calculo

DIAS_ASISTENCIA = 10          # si el mes recién empieza: días hacia atrás con asistencia
DIAS_HORAS_EXTRA = 12         # ventana para las horas extra de práctica
MAX_COLABORADORES_HORAS = 6   # cuántos colaboradores reciben horas extra de práctica
MARCA = 'Registro de práctica'


def _dado(*partes):
    """Número fijo entre 0 y 99 a partir de los datos (siempre el mismo para lo mismo)."""
    return zlib.crc32('|'.join(map(str, partes)).encode()) % 100


def _hora(texto):
    h, m = texto.strip().split(':')[:2]
    return time(int(h), int(m))


def _fecha(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, str) and len(valor) >= 10:
        return date.fromisoformat(valor[:10])
    return valor


def _dias(texto):
    return {int(d) for d in (texto or '').split(',') if d.strip().isdigit()}


def _filas(cur, sql, **params):
    cur.execute(sql, **params)
    nombres = [d[0].lower() for d in cur.description]
    return [dict(zip(nombres, f)) for f in cur.fetchall()]


def _existe_tabla(cur, tabla):
    cur.execute('SELECT 1 FROM user_tables WHERE table_name = :t', t=tabla.upper())
    return cur.fetchone() is not None


def _administrador(cur):
    cur.execute("""SELECT MIN(ur.id_usuario) FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
        WHERE UPPER(r.nombre_rol) = 'ADMINISTRADOR'""")
    fila = cur.fetchone()
    return fila[0] if fila else None


# ------------------------------------------------------------------ asistencia

def inicio_asistencia(hoy):
    """Desde el día 1 del mes; si el mes recién empieza, los últimos DIAS_ASISTENCIA días."""
    desde = hoy.replace(day=1)
    return desde if (hoy - desde).days >= 7 else hoy - timedelta(days=DIAS_ASISTENCIA)


JUSTIFICACIONES = ['Cita médica en la CCSS (presentó comprobante).', 'Incapacidad de un día por gripe.',
                   'Trámite personal coordinado con la jefatura.', 'Atención de un familiar enfermo.']


def _tiene_columna(cur, tabla, columna):
    cur.execute('SELECT column_name FROM user_tab_columns WHERE table_name = :t', t=tabla.upper())
    return columna.upper() in {f[0].upper() for f in cur.fetchall()}


def cargar_asistencia(cur, hoy, avisos):
    """Asistencia del mes, día por día: la mayoría puntual (algunos llegan temprano), algunas
    tardanzas, pocas ausencias y algunas ausencias justificadas.

    Las ausencias automáticas (las que pone el cierre cuando no había nada) se reemplazan por la
    práctica; lo que Administración registró o justificó a mano no se toca.
    """
    desde = inicio_asistencia(hoy)
    observaciones = _tiene_columna(cur, 'asistencia', 'observaciones')
    colaboradores = _filas(cur, """SELECT id_colaborador, horario, dias_laborales, horario_desde, fecha_ingreso
        FROM colaboradores WHERE estado = 'ACTIVO' AND horario IS NOT NULL AND dias_laborales IS NOT NULL""")
    cargados = 0
    for c in colaboradores:
        cid = c['id_colaborador']
        ingreso = _fecha(c['fecha_ingreso'])
        inicio = max(desde, ingreso) if ingreso else desde
        if inicio >= hoy:
            continue
        cur.execute(f"""DELETE FROM asistencia WHERE id_colaborador = :c AND fecha >= :d AND fecha < :h
            AND estado_asistencia = 'AUSENCIA' AND hora_entrada IS NULL
            {"AND observaciones IS NULL" if observaciones else ""}""", c=cid, d=inicio, h=hoy)
        vigente = _fecha(c['horario_desde'])
        if vigente is None or vigente > inicio:
            # El horario rige desde el primer día con asistencia de práctica.
            cur.execute('UPDATE colaboradores SET horario_desde = :d WHERE id_colaborador = :c', d=inicio, c=cid)
        try:
            entrada, salida = (_hora(x) for x in c['horario'].split(' - '))
        except ValueError:
            continue
        cur.execute('SELECT fecha FROM asistencia WHERE id_colaborador = :c AND fecha >= :d AND fecha < :h',
                    c=cid, d=inicio, h=hoy)
        con_registro = {_fecha(f[0]) for f in cur.fetchall()}
        dias = _dias(c['dias_laborales'])
        dia, nuevos = inicio, 0
        while dia < hoy:
            if dia.weekday() in dias and dia not in con_registro:
                suerte = _dado(cid, dia)
                inicio_turno, fin = calculo.periodo(dia, entrada, salida)
                if suerte < 4:
                    cur.execute("""INSERT INTO asistencia (id_colaborador, fecha, estado_asistencia)
                        VALUES (:c, :f, 'AUSENCIA')""", c=cid, f=dia)
                elif suerte < 8 and observaciones:
                    cur.execute("""INSERT INTO asistencia (id_colaborador, fecha, estado_asistencia, observaciones)
                        VALUES (:c, :f, 'JUSTIFICADA', :o)""", c=cid, f=dia, o=JUSTIFICACIONES[suerte % 4])
                else:
                    tarde = suerte >= 82
                    temprano = suerte % 16 if suerte < 40 else suerte % 6   # algunos llegan hasta 15 min antes
                    llegada = inicio_turno + timedelta(minutes=(6 + suerte % 22) if tarde else -temprano)
                    retiro = fin + timedelta(minutes=suerte % 11)
                    cur.execute("""INSERT INTO asistencia (id_colaborador, fecha, hora_entrada, hora_salida, estado_asistencia)
                        VALUES (:c, :f, :e, :s, :estado)""", c=cid, f=dia, e=llegada, s=retiro,
                                estado='TARDANZA' if tarde else 'PUNTUAL')
                nuevos += 1
            dia += timedelta(days=1)
        cargados += bool(nuevos)
    return cargados


def cargar_asistencia_hoy(cur, ahora, avisos):
    """Marcas de hoy variadas: puntuales, tardanzas y personas que todavía no han marcado.

    Solo marca a quien ya debía haber entrado a esta hora; nunca inventa marcas futuras.
    """
    hoy = ahora.date()
    colaboradores = _filas(cur, """SELECT id_colaborador, horario, dias_laborales, horario_desde, fecha_ingreso
        FROM colaboradores WHERE estado = 'ACTIVO' AND horario IS NOT NULL AND dias_laborales IS NOT NULL""")
    marcados = 0
    for c in colaboradores:
        cid = c['id_colaborador']
        if hoy.weekday() not in _dias(c['dias_laborales']):
            continue
        ingreso, vigente = _fecha(c['fecha_ingreso']), _fecha(c['horario_desde'])
        if (ingreso and ingreso > hoy) or (vigente and vigente > hoy):
            continue
        cur.execute('SELECT COUNT(*) FROM asistencia WHERE id_colaborador = :c AND fecha >= :d AND fecha < :h',
                    c=cid, d=hoy, h=hoy + timedelta(days=1))
        if cur.fetchone()[0]:
            continue
        try:
            entrada, salida = (_hora(x) for x in c['horario'].split(' - '))
        except ValueError:
            continue
        inicio, fin = calculo.periodo(hoy, entrada, salida)
        suerte = _dado('hoy', cid, hoy)
        if suerte < 8:
            continue  # todavía no ha marcado
        tarde = suerte >= 78
        llegada = inicio + timedelta(minutes=(9 + suerte % 21) if tarde else -(suerte % 10))
        if llegada > ahora:
            continue  # su turno aún no empieza
        retiro = fin + timedelta(minutes=suerte % 8) if fin + timedelta(minutes=10) <= ahora else None
        cur.execute("""INSERT INTO asistencia (id_colaborador, fecha, hora_entrada, hora_salida, estado_asistencia)
            VALUES (:c, :f, :e, :s, :estado)""", c=cid, f=hoy, e=llegada, s=retiro,
                    estado='TARDANZA' if tarde else 'PUNTUAL')
        marcados += 1
    return marcados


# ------------------------------------------------------------------ permisos y vacaciones

# (clase, tipo, días desde hoy para empezar, duración en días, estado, motivo)
SOLICITUDES_EQUIPO = [
    ('PERMISO', 'MEDICO', 3, 1, 'PENDIENTE', 'Cita de control en la clínica de la CCSS a las 9:00 a. m.'),
    ('PERMISO', 'PERSONAL', 6, 1, 'PENDIENTE', 'Trámite de renovación de cédula en el Registro Civil.'),
    ('PERMISO', 'MEDICO', -4, 1, 'APROBADO', 'Incapacidad por gripe, presentó el comprobante médico.'),
    ('VACACIONES', 'VACACIONES', 20, 3, 'PENDIENTE', 'Vacaciones programadas con la familia.'),
    ('VACACIONES', 'VACACIONES', 14, 5, 'PENDIENTE', 'Vacaciones de fin de año.'),
    ('VACACIONES', 'VACACIONES', 35, 2, 'APROBADO', 'Viaje familiar fuera del país.'),
    ('VACACIONES', 'VACACIONES', 9, 4, 'RECHAZADO', 'Vacaciones en la semana de la actividad institucional.'),
    ('PERMISO', 'OTRO', 2, 1, 'PENDIENTE', 'Reunión en la escuela de mi hijo a las 2:00 p. m.'),
    ('PERMISO', 'MEDICO', 8, 1, 'PENDIENTE', 'Examen de laboratorio en el EBAIS.'),
    ('VACACIONES', 'VACACIONES', 27, 3, 'PENDIENTE', 'Celebración familiar de fin de año.'),
    ('PERMISO', 'PERSONAL', -9, 1, 'RECHAZADO', 'Trámite bancario (se pidió el mismo día).'),
]


def cargar_solicitudes_equipo(cur, hoy, avisos):
    motivos = {f'm{i}': m for i, (*_, m) in enumerate(SOLICITUDES_EQUIPO)}
    cur.execute(f"SELECT motivo FROM permisos_vacaciones WHERE motivo IN ({', '.join(':' + k for k in motivos)})",
                **motivos)
    ya_estan = {f[0] for f in cur.fetchall()}
    colaboradores = _filas(cur, """SELECT id_colaborador, dias_laborales FROM colaboradores
        WHERE estado = 'ACTIVO' AND dias_laborales IS NOT NULL ORDER BY id_colaborador""")
    if not colaboradores:
        return 0
    admin = _administrador(cur)
    creadas = 0
    for indice, (clase, tipo, desde, duracion, estado, motivo) in enumerate(SOLICITUDES_EQUIPO):
        if motivo in ya_estan:
            continue  # ya existe (quizá ya se aprobó o rechazó): no se repite
        c = colaboradores[(indice * 3) % len(colaboradores)]
        dias = _dias(c['dias_laborales'])
        inicio = hoy + timedelta(days=desde)
        while inicio.weekday() not in dias:
            inicio += timedelta(days=1)
        fin, habiles, dia = inicio, 0, inicio
        while habiles < duracion:
            if dia.weekday() in dias:
                habiles += 1
                fin = dia
            dia += timedelta(days=1)
        resuelta = estado != 'PENDIENTE'
        cur.execute("""INSERT INTO permisos_vacaciones (id_colaborador, clase_solicitud, tipo_permiso, fecha_inicio,
                fecha_fin, motivo, estado_aprobacion, dias_solicitados, fecha_resolucion, resuelto_por, notificacion_leida)
            VALUES (:c, :clase, :tipo, :inicio, :fin, :motivo, :estado, :dias, :resuelta, :admin, 1)""",
                    c=c['id_colaborador'], clase=clase, tipo=tipo, inicio=inicio, fin=fin, motivo=motivo,
                    estado=estado, dias=duracion, resuelta=datetime.combine(hoy, time(9, 0)) if resuelta else None,
                    admin=admin if resuelta else None)
        if estado == 'APROBADO':
            cur.execute("""UPDATE asistencia SET estado_asistencia = 'JUSTIFICADA'
                WHERE id_colaborador = :c AND fecha >= :i AND fecha < :f AND estado_asistencia = 'AUSENCIA'""",
                        c=c['id_colaborador'], i=inicio, f=fin + timedelta(days=1))
        creadas += 1
    return creadas


# ------------------------------------------------------------------ horas extra

MOTIVOS = [
    ('Cobertura de turno', 'Cubrió el turno de un compañero que se reportó enfermo.'),
    ('Atención de residentes', 'Acompañó a un residente a una cita médica fuera del horario.'),
    ('Actividad institucional', 'Apoyó la organización de la actividad con las familias.'),
    ('Emergencia', 'Atendió una emergencia de salud de un residente al cierre del turno.'),
]
RECHAZO = 'Las horas no se coordinaron previamente con la jefatura.'


def cargar_horas_extra(cur, hoy, avisos):
    cur.execute('SELECT COUNT(*) FROM horas_extra WHERE observaciones = :m', m=MARCA)
    if cur.fetchone()[0]:
        return 0
    admin = _administrador(cur)
    colaboradores = _filas(cur, f"""SELECT id_colaborador, horario, dias_laborales, salario_mensual, fecha_ingreso
        FROM colaboradores WHERE estado = 'ACTIVO' AND horario IS NOT NULL AND salario_mensual IS NOT NULL
        ORDER BY id_colaborador FETCH FIRST {MAX_COLABORADORES_HORAS} ROWS ONLY""")
    feriados = set()
    if _existe_tabla(cur, 'feriados'):
        cur.execute("SELECT fecha FROM feriados WHERE estado = 'ACTIVO' AND pago_obligatorio = 1")
        feriados = {_fecha(f[0]) for f in cur.fetchall()}
    creadas = 0
    for n, c in enumerate(colaboradores):
        try:
            entrada, salida = (_hora(x) for x in c['horario'].split(' - '))
        except ValueError:
            continue
        dias = _dias(c['dias_laborales'])
        # Un día laboral reciente: las horas extra empiezan al terminar su jornada.
        candidatos = [hoy - timedelta(days=k) for k in range(2, DIAS_HORAS_EXTRA)
                      if (hoy - timedelta(days=k)).weekday() in dias]
        if not candidatos:
            continue
        dia = candidatos[n % len(candidatos)]
        _, fin_turno = calculo.periodo(dia, entrada, salida)
        duracion = 90 + 30 * (n % 3)
        desde, hasta = fin_turno, fin_turno + timedelta(minutes=duracion)
        horas = Decimal(str(calculo.horas(calculo.minutos(desde, hasta))))
        feriado = dia in feriados
        estado = ('PENDIENTE', 'APROBADO', 'PENDIENTE', 'RECHAZADO', 'PENDIENTE', 'APROBADO')[n % 6]
        categoria, motivo = MOTIVOS[n % len(MOTIVOS)]
        valores = {
            'c': c['id_colaborador'], 'fecha': dia, 'inicio': desde, 'fin': hasta,
            'tipo': calculo.tipo_jornada(desde, hasta), 'horas': float(horas), 'categoria': categoria,
            'motivo': motivo, 'marca': MARCA, 'feriado': int(feriado), 'estado': estado,
            'usuario': admin, 'registro': desde + timedelta(hours=1),
        }
        valor = factor = pago = observacion = resuelto = fecha_resolucion = None
        if estado == 'APROBADO':
            detalle = calculo.desglose(horas, c['salario_mensual'], c['horario'], feriado)
            valor, factor, pago = detalle['valor_hora'], detalle['factor'], detalle['monto']
        if estado != 'PENDIENTE':
            resuelto, fecha_resolucion = admin, desde + timedelta(days=1)
            observacion = RECHAZO if estado == 'RECHAZADO' else None
        cur.execute("""INSERT INTO horas_extra (id_colaborador, fecha, hora_inicio, hora_fin, tipo_horario,
                cantidad_horas, categoria_motivo, motivo, observaciones, es_feriado, estado_permiso,
                registrado_por, fecha_registro, notificacion_leida, valor_hora, factor_pago, pago_extra,
                observacion_resolucion, resuelto_por, fecha_resolucion)
            VALUES (:c, :fecha, :inicio, :fin, :tipo, :horas, :categoria, :motivo, :marca, :feriado, :estado,
                :usuario, :registro, 1, :valor, :factor, :pago, :observacion, :resuelto, :fecha_resolucion)""",
                    valor=valor, factor=factor, pago=pago, observacion=observacion, resuelto=resuelto,
                    fecha_resolucion=fecha_resolucion, **valores)
        creadas += 1
    return creadas


# ------------------------------------------------------------------ visitas y donaciones

VISITAS = [
    # (usuario, residente n.º (de los que hay), relación, días desde hoy, hora, personas, estado, nota)
    ('esalas', 0, 'Hijo', 2, '10:00', 2, 'PENDIENTE', 'Vamos con mi esposa.'),
    ('mhernandez', 1, 'Familiar', 4, '11:00', 1, 'PENDIENTE', ''),
    ('pquiros', 2, 'Nieto', 3, '15:00', 3, 'CONFIRMADA', 'Le llevamos fotos de la familia.'),
    ('esalas', 0, 'Hijo', 9, '14:00', 2, 'CONFIRMADA', 'Visita de cumpleaños.'),
    ('pquiros', 1, 'Sobrina', 6, '10:30', 2, 'PENDIENTE', 'Queremos llevarle un almuerzo casero.'),
    ('mhernandez', 2, 'Amigo', 1, '16:00', 1, 'CONFIRMADA', ''),
]
OFRECIDAS = [
    # (usuario, tipo, monto, descripción, método, días desde hoy)
    ('pquiros', 'MONETARIA', 25000, 'Para la compra de medicamentos.', 'SINPE Móvil', 1),
    ('mhernandez', 'MATERIAL', None, '2 paquetes de pañales para adulto talla M y 5 kg de arroz.', 'Entrega en recepción', 3),
    ('esalas', 'MATERIAL', None, 'Una silla de ruedas en buen estado.', 'Entrega en recepción', 5),
]
RECIBIDAS = [
    # (donante, tipo, monto, descripción, método, días atrás)
    ('Supermercado La Esquina', 'MATERIAL', None, 'Víveres para la cocina: arroz, frijoles, aceite y café.', 'Entrega en recepción', 9),
    ('Rotary Club San José', 'MONETARIA', 150000, 'Aporte para mantenimiento de las instalaciones.', 'Transferencia', 7),
    ('Familia Quesada Brenes', 'MONETARIA', 40000, '', 'SINPE Móvil', 4),
    ('Iglesia Santa Teresita', 'MATERIAL', None, 'Cobijas y ropa de cama.', 'Entrega en recepción', 2),
    ('Anónimo', 'MONETARIA', 20000, '', 'Efectivo', 1),
]
AVISO = ('Celebremos juntos los cumpleaños del mes',
         'Este sábado a las 10:00 a. m. celebraremos en el salón principal a los residentes que cumplen años '
         'este mes. Habrá música, queque y un rato para compartir en familia. ¡Los esperamos!')


def _id_usuario(cur, usuario):
    """La cuenta de práctica; si ya no existe, otra cuenta de visitante (para que siempre haya datos)."""
    cur.execute('SELECT id_usuario, nombre_completo FROM usuarios WHERE UPPER(nombre_usuario) = UPPER(:u)', u=usuario)
    fila = cur.fetchone()
    if fila:
        return fila
    cur.execute("""SELECT u.id_usuario, u.nombre_completo FROM usuarios u JOIN usuarios_roles ur ON ur.id_usuario = u.id_usuario
        JOIN roles r ON r.id_rol = ur.id_rol WHERE UPPER(r.nombre_rol) = 'VISITANTE' ORDER BY u.id_usuario""")
    visitantes = cur.fetchall()
    if not visitantes:  # sin cuentas de visitante: cualquier cuenta que no sea de administración
        cur.execute("""SELECT u.id_usuario, u.nombre_completo FROM usuarios u WHERE u.id_usuario NOT IN (
            SELECT ur.id_usuario FROM usuarios_roles ur JOIN roles r ON r.id_rol = ur.id_rol
            WHERE UPPER(r.nombre_rol) = 'ADMINISTRADOR') ORDER BY u.id_usuario""")
        visitantes = cur.fetchall()
    return visitantes[zlib.crc32(usuario.encode()) % len(visitantes)] if visitantes else None


def _dia_de_visita(cur, desde):
    cur.execute('SELECT dias FROM fm_visitas_horario WHERE id_horario = 1')
    fila = cur.fetchone()
    dias = _dias(fila[0]) if fila else set(range(7))
    dia = desde
    while dia.weekday() not in dias:
        dia += timedelta(days=1)
    return dia


def cargar_visitas_y_donaciones(cur, hoy, avisos):
    if not _existe_tabla(cur, 'fm_visitas'):
        avisos.append('Faltan las tablas de visitas; inicie el sistema una vez y vuelva a cargar.')
        return {}
    # El aviso de práctica se publica una sola vez: si Administración lo elimina, no vuelve a salir.
    cur.execute('SELECT COUNT(*) FROM fm_visitas')
    primera_vez = not cur.fetchone()[0]
    ahora = datetime.combine(hoy, time(8, 0))
    hechas = {'visitas': 0, 'ofrecidas': 0, 'recibidas': 0, 'avisos': 0}
    cur.execute("""SELECT nombre_completo FROM adultos_mayores WHERE UPPER(NVL(estado, 'ACTIVO')) <> 'EGRESADO'
        ORDER BY codigo_paciente""")
    residentes = [f[0] for f in cur.fetchall()]
    for usuario, numero, relacion, dias, hora, personas, estado, nota in VISITAS:
        cuenta = _id_usuario(cur, usuario)
        if not cuenta or not residentes:
            continue
        residente = residentes[numero % len(residentes)]
        cur.execute('SELECT COUNT(*) FROM fm_visitas WHERE id_usuario = :u AND estado = :e AND hora = :h',
                    u=cuenta[0], e=estado, h=hora)
        if cur.fetchone()[0]:
            continue
        cur.execute("""INSERT INTO fm_visitas (id_usuario, residente, relacion, fecha, hora, personas, nota, estado,
                fecha_solicitud) VALUES (:u, :r, :rel, :f, :h, :p, :n, :e, :s)""",
                    u=cuenta[0], r=residente, rel=relacion, f=_dia_de_visita(cur, hoy + timedelta(days=dias)),
                    h=hora, p=personas, n=nota or None, e=estado, s=ahora)
        hechas['visitas'] += 1
    for usuario, tipo, monto, descripcion, metodo, dias in OFRECIDAS:
        cuenta = _id_usuario(cur, usuario)
        if not cuenta:
            continue
        cur.execute('SELECT COUNT(*) FROM fm_ofrecimientos WHERE descripcion = :d', d=descripcion)
        if cur.fetchone()[0]:
            continue
        cur.execute("""INSERT INTO fm_ofrecimientos (id_usuario, tipo, monto, descripcion, metodo, fecha_entrega,
                estado, fecha_solicitud) VALUES (:u, :t, :m, :d, :me, :f, 'PENDIENTE', :s)""",
                    u=cuenta[0], t=tipo, m=monto, d=descripcion, me=metodo, f=hoy + timedelta(days=dias), s=ahora)
        hechas['ofrecidas'] += 1
    admin = _administrador(cur)
    if admin and _existe_tabla(cur, 'fm_donaciones'):
        for donante, tipo, monto, descripcion, metodo, dias in RECIBIDAS:
            cur.execute('SELECT COUNT(*) FROM fm_donaciones WHERE donante = :d', d=donante)
            if cur.fetchone()[0]:
                continue
            cur.execute("""INSERT INTO fm_donaciones (donante, tipo, monto, descripcion, fecha, metodo, creado_por)
                VALUES (:d, :t, :m, :de, :f, :me, :a)""", d=donante, t=tipo, m=monto, de=descripcion or None,
                        f=hoy - timedelta(days=dias), me=metodo, a=admin)
            hechas['recibidas'] += 1
    if admin and primera_vez and _existe_tabla(cur, 'fm_avisos'):
        cur.execute('SELECT COUNT(*) FROM fm_avisos WHERE titulo = :t', t=AVISO[0])
        if not cur.fetchone()[0]:
            cur.execute("""INSERT INTO fm_avisos (titulo, mensaje, fecha_inicio, fecha_fin, estado, creado_por)
                VALUES (:t, :m, :d, :h, 'PUBLICADO', :a)""", t=AVISO[0], m=AVISO[1], d=hoy,
                        h=hoy + timedelta(days=6), a=admin)
            hechas['avisos'] += 1
    return hechas


# Tablas de la actividad de práctica que se vacían con --reiniciar-practica.
TABLAS_PRACTICA = ('ASISTENCIA', 'HORAS_EXTRA', 'PERMISOS_VACACIONES', 'FM_VISITAS', 'FM_OFRECIMIENTOS', 'FM_AVISOS')


def reiniciar_practica(cur):
    """Borra la asistencia, las horas extra y los permisos (y lo que dependa de ellos)
    para volver a cargar solo la cantidad de práctica. Devuelve las filas borradas por tabla."""
    import reducir_datos_demo as red
    conteo = {}
    for tabla in TABLAS_PRACTICA:
        if not _existe_tabla(cur, tabla.lower()):
            continue
        pk = red.llave_primaria(cur, tabla)
        if not pk:
            continue
        cur.execute(f'SELECT {pk} FROM {tabla}')
        red.borrar(cur, tabla, pk, [f[0] for f in cur.fetchall()], conteo)
    return conteo


def cargar_actividad(cur, hoy, avisos):
    resumen = {}
    resumen['asistencia'] = cargar_asistencia(cur, hoy, avisos) if _existe_tabla(cur, 'asistencia') else 0
    if _existe_tabla(cur, 'asistencia'):
        ahora = datetime.now()
        resumen['marcas_hoy'] = cargar_asistencia_hoy(cur, ahora if ahora.date() == hoy else datetime.combine(hoy, time(23, 59)), avisos)
    if _existe_tabla(cur, 'permisos_vacaciones'):
        resumen['solicitudes_equipo'] = cargar_solicitudes_equipo(cur, hoy, avisos)
    resumen['horas_extra'] = cargar_horas_extra(cur, hoy, avisos) if _existe_tabla(cur, 'horas_extra') else 0
    resumen.update(cargar_visitas_y_donaciones(cur, hoy, avisos))
    return resumen
