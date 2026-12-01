from django.apps import AppConfig

class IdentityConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'identity'

    def ready(self):
        from django.db.models.signals import post_migrate
        from identity.seed import on_post_migrate
        post_migrate.connect(on_post_migrate, sender=self)
