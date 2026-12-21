"""PuDatabaseRouter — routes Central Control models to 'default' (data/masar.db)
and PU-scoped operational models to the active PU's SQLite DB (data/pus/<code>/pu.db).
"""
from backend.masar_core.managers.pu_db_context import PuDbContext

# Models that strictly live in the Central Control Database ('default').
CENTRAL_MODELS = {
    ('identity', 'productionunit'),
    ('identity', 'tenantuser'),
    ('identity', 'userrole'),
    ('identity', 'apitoken'),
    ('identity', 'auditevent'),
    ('identity', 'contactinquiry'),
}

# Apps whose models (excluding CENTRAL_MODELS) live in per-PU databases.
PU_SCOPED_APPS = {'identity', 'stock', 'production', 'procurement'}


def _is_central(model) -> bool:
    return (model._meta.app_label, model._meta.model_name) in CENTRAL_MODELS


def _is_pu_scoped(model) -> bool:
    return model._meta.app_label in PU_SCOPED_APPS and not _is_central(model)


class PuDatabaseRouter:
    """Django database router implementing physical per-Production-Unit SQLite isolation."""

    def db_for_read(self, model, **hints):
        if _is_central(model):
            return 'default'
        if _is_pu_scoped(model):
            active = PuDbContext.get_alias()
            if active:
                return active
            return 'default'
        return 'default'

    def db_for_write(self, model, **hints):
        if _is_central(model):
            return 'default'
        if _is_pu_scoped(model):
            active = PuDbContext.get_alias()
            if active:
                return active
            return 'default'
        return 'default'

    def allow_relation(self, obj1, obj2, **hints):
        # Allow assigning central ProductionUnit references onto PU-scoped models (db_constraint=False)
        if ('identity', 'productionunit') in {
            (obj1._meta.app_label, obj1._meta.model_name),
            (obj2._meta.app_label, obj2._meta.model_name),
        }:
            return True
        db1 = getattr(obj1._state, 'db', None)
        db2 = getattr(obj2._state, 'db', None)
        if db1 and db2:
            return db1 == db2
        if _is_central(obj1.__class__) and _is_central(obj2.__class__):
            return True
        if _is_pu_scoped(obj1.__class__) and _is_pu_scoped(obj2.__class__):
            return True
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == 'default':
            return True
        if db.startswith('pu_'):
            return app_label in PU_SCOPED_APPS or app_label == 'contenttypes'
        return None
