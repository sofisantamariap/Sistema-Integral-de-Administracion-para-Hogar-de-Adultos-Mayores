import pytest
from test_roles import setup
from roles.migrations import migrate_policy
from roles.policy import DEFAULTS


def prepare(factory):
    with factory() as c:
        c.raw.execute('CREATE TABLE roles_migraciones(version TEXT PRIMARY KEY)')
        c.commit()


def test_migration_idempotent_and_preserves_accounts(setup):
    service, factory = setup
    prepare(factory)
    assert len(migrate_policy(factory)) == 5
    roles = service.overview(1)['roles']
    assert {r['nombre_rol'] for r in roles} == set(DEFAULTS)
    with factory() as c:
        assert c.raw.execute('SELECT COUNT(*) FROM usuarios_roles').fetchone()[0] == 2
        assert c.raw.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0] == 3
    assert migrate_policy(factory) == []


def test_migration_custom_policy_rolls_back(setup):
    _, factory = setup
    prepare(factory)
    with factory() as c:
        c.raw.execute('DELETE FROM roles_permisos WHERE id_rol=2')
        c.commit()
    with pytest.raises(RuntimeError, match='personalizados'):
        migrate_policy(factory)
    with factory() as c:
        assert c.raw.execute('SELECT COUNT(*) FROM roles').fetchone()[0] == 2
        assert c.raw.execute('SELECT COUNT(*) FROM roles_migraciones').fetchone()[0] == 0


def test_migration_from_legacy(setup):
    service, factory = setup
    from roles.legacy_policy import DEFAULTS as old
    prepare(factory)
    with factory() as c:
        c.raw.execute('DELETE FROM roles_permisos')
        catalog = dict(c.raw.execute('SELECT nombre_permiso,id_permiso FROM permisos'))
        for rid, name in [(1,'Administrador'),(2,'Colaborador')]:
            for code in old[name]:
                c.raw.execute('INSERT INTO roles_permisos VALUES (?,?)',(rid,catalog[code]))
        c.commit()
    migrate_policy(factory)
    assert 'roles.delegar' in service.identity(1)['permisos']
    assert 'residentes.medico.modificar' not in service.identity(1)['permisos']
