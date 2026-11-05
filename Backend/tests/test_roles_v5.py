from test_roles import setup
from roles.policy import DEFAULTS, CLINICAL
from roles.migrations import migrate_policy
from roles.service import role_fields, RolesService
import pytest

def test_scope():
    assert set(DEFAULTS)=={'Administrador','Colaborador','Empleado','Secretario','Funcionario'}
    for name in DEFAULTS: assert role_fields({'nombre':name})[0]==name
    assert 'horas.modificar' in DEFAULTS['Colaborador']
    assert 'horas.aprobar' not in DEFAULTS['Colaborador']
    assert 'horas.aprobar' in DEFAULTS['Administrador']
    assert not CLINICAL & DEFAULTS['Administrador']
    assert CLINICAL <= DEFAULTS['Empleado']
    for name in ('Empleado','Secretario','Funcionario'):
        assert 'horas.modificar' not in DEFAULTS[name]
        assert 'horas.propias.solicitar' in DEFAULTS[name]

def prepare(factory):
    with factory() as c:
        c.raw.execute('CREATE TABLE roles_migraciones(version TEXT PRIMARY KEY)')
        c.commit()

def test_preserves_accounts_and_custom_permissions(setup):
    service,factory=setup;prepare(factory)
    with factory() as c:
        c.raw.execute('DELETE FROM roles_permisos WHERE id_rol=2')
        c.raw.execute("INSERT INTO roles_permisos SELECT 2,id_permiso FROM permisos WHERE nombre_permiso='donaciones.consultar'")
        c.commit()
    assert len(migrate_policy(factory))==5
    assert {'horas.modificar','donaciones.consultar'} <= set(service.identity(2)['permisos'])
    with factory() as c:
        assert c.raw.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0]==3
        assert c.raw.execute('SELECT COUNT(*) FROM usuarios_roles').fetchone()[0]==2
    assert migrate_policy(factory)==[]

def test_alias_preserves_id(setup):
    _,factory=setup;prepare(factory)
    with factory() as c:
        c.raw.execute("UPDATE roles SET nombre_rol='Enfermeria' WHERE id_rol=2")
        c.commit()
    migrate_policy(factory)
    with factory() as c:
        assert c.raw.execute('SELECT nombre_rol FROM roles WHERE id_rol=2').fetchone()[0]=='Empleado'
        assert c.raw.execute('SELECT id_rol FROM usuarios_roles WHERE id_usuario=2').fetchone()[0]==2

def test_rollback(setup,monkeypatch):
    _,factory=setup;prepare(factory)
    def fail(*args,**kw):raise RuntimeError('fallo simulado')
    monkeypatch.setattr(RolesService,'audit',fail)
    with pytest.raises(RuntimeError):migrate_policy(factory)
    with factory() as c:
        assert c.raw.execute('SELECT COUNT(*) FROM roles').fetchone()[0]==2
        assert c.raw.execute('SELECT COUNT(*) FROM roles_migraciones').fetchone()[0]==0
