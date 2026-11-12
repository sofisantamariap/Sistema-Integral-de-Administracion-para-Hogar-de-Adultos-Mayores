"""Datos de demostración del sistema (personas ficticias con datos realistas).

Todos los nombres, cédulas, teléfonos y correos de este archivo son inventados: los correos
usan el dominio fundacionmaria.test, que no existe, para que ningún mensaje le llegue a una
persona real. Los datos de las administradoras (personas reales del equipo) están solo en
Backend/crear_admins.py, que no se sube a GitHub.
Las contraseñas NO están aquí: cargar_datos_demo.py las genera al ejecutarse y las anota en
el Excel de usuarios.
"""

DOMINIO = 'fundacionmaria.test'

# Familiares con cuenta de visitante (pueden programar visitas y ofrecer donaciones).
VISITANTES = [
    {'usuario': 'esalas', 'nombre': 'Esteban Salas Montero', 'cedula': '111620934', 'telefono': '8834-5571'},
    {'usuario': 'pquiros', 'nombre': 'Patricia Quirós Barrantes', 'cedula': '108450217', 'telefono': '8749-0362'},
    {'usuario': 'mhernandez', 'nombre': 'Manuel Hernández Calderón', 'cedula': '603280745', 'telefono': '8572-1189'},
]

# Cuentas recién creadas que esperan la aprobación de su puesto (para aprobar o rechazar en vivo).
SOLICITUDES = [
    {'usuario': 'vramirez', 'nombre': 'Valeria Ramírez Soto', 'cedula': '118420695', 'telefono': '8406-7713',
     'rol': 'Empleado'},
    {'usuario': 'abonillag', 'nombre': 'Adrián Bonilla Gamboa', 'cedula': '117690432', 'telefono': '8651-2290',
     'rol': 'Funcionario'},
    {'usuario': 'cmurillo', 'nombre': 'Camila Murillo Alfaro', 'cedula': '119240518', 'telefono': '8738-4406',
     'rol': 'Secretario'},
    {'usuario': 'fporras', 'nombre': 'Fernando Porras Ulloa', 'cedula': '401950826', 'telefono': '8812-9054',
     'rol': 'Empleado'},
    {'usuario': 'sarguedas', 'nombre': 'Silvia Arguedas Vindas', 'cedula': '110870293', 'telefono': '8467-3318',
     'rol': 'Colaborador'},
    {'usuario': 'jcalvo', 'nombre': 'Jorge Calvo Sibaja', 'cedula': '116580147', 'telefono': '8595-6021',
     'rol': 'Funcionario'},
]

# Nombres de reserva para cuentas de prueba cuyo nombre no parece real ("Prueba Uno", "test").
RESERVA = [
    'Daniela Esquivel Mena', 'Luis Diego Araya Zúñiga', 'Melissa Rodríguez Leiva', 'Óscar Méndez Badilla',
    'Paola Sánchez Cubero', 'Adriana Fonseca Jara', 'Mauricio Retana Cerdas', 'Fiorella Céspedes Umaña',
    'Sebastián Monge Elizondo', 'Tatiana Valverde Rojas',
]

# Residentes del hogar (adultos mayores ficticios).
RESIDENTES = [
    {'nombre': 'María Eugenia Solano Rojas', 'cedula': '103120458', 'nacimiento': '1941-05-12', 'genero': 'Femenino',
     'civil': 'Viuda', 'sangre': 'O+', 'telefono': '2253-4170', 'estado': 'ACTIVO',
     'direccion': 'Barrio Escalante, San José'},
    {'nombre': 'José Joaquín Mora Vargas', 'cedula': '102580913', 'nacimiento': '1938-09-03', 'genero': 'Masculino',
     'civil': 'Viudo', 'sangre': 'A+', 'telefono': '2224-8815', 'estado': 'ACTIVO',
     'direccion': 'Moravia centro, San José'},
    {'nombre': 'Carmen Lidia Ureña Chaves', 'cedula': '103870264', 'nacimiento': '1945-02-27', 'genero': 'Femenino',
     'civil': 'Casada', 'sangre': 'B+', 'telefono': '2236-1902', 'estado': 'ACTIVO',
     'direccion': 'San Rafael de Montes de Oca, San José'},
    {'nombre': 'Rafael Ángel Quesada Brenes', 'cedula': '301940582', 'nacimiento': '1936-11-18', 'genero': 'Masculino',
     'civil': 'Casado', 'sangre': 'O-', 'telefono': '2551-7743', 'estado': 'EN OBSERVACIÓN',
     'direccion': 'Paraíso, Cartago'},
    {'nombre': 'Ana Isabel Fernández Mata', 'cedula': '104210637', 'nacimiento': '1947-07-09', 'genero': 'Femenino',
     'civil': 'Soltera', 'sangre': 'A+', 'telefono': '2283-6054', 'estado': 'ACTIVO',
     'direccion': 'Tibás centro, San José'},
    {'nombre': 'Gerardo Antonio Alfaro Salas', 'cedula': '202960148', 'nacimiento': '1940-01-25', 'genero': 'Masculino',
     'civil': 'Divorciado', 'sangre': 'O+', 'telefono': '2443-9218', 'estado': 'ACTIVO',
     'direccion': 'Grecia, Alajuela'},
    {'nombre': 'Flor de María Castro Arce', 'cedula': '103450792', 'nacimiento': '1943-12-01', 'genero': 'Femenino',
     'civil': 'Viuda', 'sangre': 'AB+', 'telefono': '2245-3367', 'estado': 'ACTIVO',
     'direccion': 'Guadalupe, Goicoechea, San José'},
    {'nombre': 'Luis Fernando Jiménez Pacheco', 'cedula': '104680325', 'nacimiento': '1949-04-16', 'genero': 'Masculino',
     'civil': 'Casado', 'sangre': 'B-', 'telefono': '2272-5580', 'estado': 'ACTIVO',
     'direccion': 'Curridabat, San José'},
    {'nombre': 'Rosa María Hidalgo Núñez', 'cedula': '501830476', 'nacimiento': '1937-08-22', 'genero': 'Femenino',
     'civil': 'Viuda', 'sangre': 'O+', 'telefono': '2666-1439', 'estado': 'EN OBSERVACIÓN',
     'direccion': 'Liberia, Guanacaste'},
    {'nombre': 'Carlos Alberto Rojas Picado', 'cedula': '103990815', 'nacimiento': '1944-06-30', 'genero': 'Masculino',
     'civil': 'Viudo', 'sangre': 'A-', 'telefono': '2227-0946', 'estado': 'ACTIVO',
     'direccion': 'San Francisco de Dos Ríos, San José'},
    {'nombre': 'Marta Elena Villalobos Sáenz', 'cedula': '104120569', 'nacimiento': '1946-10-14', 'genero': 'Femenino',
     'civil': 'Casada', 'sangre': 'O+', 'telefono': '2240-7712', 'estado': 'ACTIVO',
     'direccion': 'Coronado, Vázquez de Coronado, San José'},
    {'nombre': 'Juan Bautista Céspedes León', 'cedula': '601720384', 'nacimiento': '1935-03-07', 'genero': 'Masculino',
     'civil': 'Viudo', 'sangre': 'B+', 'telefono': '2661-2258', 'estado': 'ACTIVO',
     'direccion': 'Puntarenas centro, Puntarenas'},
    {'nombre': 'Olga Patricia Granados Vega', 'cedula': '104870213', 'nacimiento': '1950-09-19', 'genero': 'Femenino',
     'civil': 'Divorciada', 'sangre': 'A+', 'telefono': '2234-4891', 'estado': 'ACTIVO',
     'direccion': 'Sabanilla, Montes de Oca, San José'},
    {'nombre': 'Edwin Gerardo Sibaja Cruz', 'cedula': '203410697', 'nacimiento': '1942-02-05', 'genero': 'Masculino',
     'civil': 'Soltero', 'sangre': 'O+', 'telefono': '2430-6625', 'estado': 'ACTIVO',
     'direccion': 'Alajuela centro, Alajuela'},
    {'nombre': 'Teresa de Jesús Montero Alpízar', 'cedula': '103260841', 'nacimiento': '1939-11-28', 'genero': 'Femenino',
     'civil': 'Viuda', 'sangre': 'AB-', 'telefono': '2219-5503', 'estado': 'ACTIVO',
     'direccion': 'Desamparados centro, San José', 'nacionalidad': 'Costarricense'},
    {'nombre': 'Francisco Javier López Duarte', 'cedula': '155812430716', 'nacimiento': '1948-05-23', 'genero': 'Masculino',
     'civil': 'Casado', 'sangre': 'O+', 'telefono': '2258-3374', 'estado': 'ACTIVO',
     'direccion': 'Hatillo, San José', 'nacionalidad': 'Nicaragüense'},
]
