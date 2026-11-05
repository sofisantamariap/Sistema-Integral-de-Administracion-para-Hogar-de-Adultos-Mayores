"""Ejecutar desde Backend: python actualizar_roles.py"""
from conexion import obtener_conexion
from roles.migrations import ensure_schema, migrate_policy

if __name__ == '__main__':
    ensure_schema(obtener_conexion)
    changed = migrate_policy(obtener_conexion)
    print('Roles actualizados: ' + ', '.join(changed) if changed else 'La actualización ya estaba aplicada.')
    print('Cierre sesión y vuelva a entrar para actualizar el menú.')
