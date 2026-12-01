import sys
import getpass
import logging
import bcrypt

logger = logging.getLogger(__name__)

DEFAULT_ADMIN_EMAIL = "ganga.ram@tii.ae"
DEFAULT_ADMIN_PASSWORD = "Magic@008002"
DEFAULT_ADMIN_NAME = "Ganga Ram"

DEFAULT_OPERATOR_EMAIL = "operator@tii.ae"
DEFAULT_OPERATOR_PASSWORD = "Magic@008002"
DEFAULT_OPERATOR_NAME = "Cleanroom Operator"

def get_bcrypt_hash(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(plain_password.encode('utf-8'), salt).decode('utf-8')

def seed_initial_data(apps=None, admin_email=None, admin_name=None, admin_password=None):
    """
    Idempotent bootstrap seeder for Masar.
    Provisions default ServerAdmin.
    Production units are created dynamically by the administrator, and
    automatically provision default workflow stages upon creation.
    """
    if apps:
        try:
            AdminModel = apps.get_model('identity', 'ServerAdmin')
            is_legacy = True
        except LookupError:
            AdminModel = apps.get_model('identity', 'TenantUser')
            is_legacy = False
    else:
        from identity.models import TenantUser as AdminModel
        is_legacy = False

    # Server Admin
    target_email = admin_email or DEFAULT_ADMIN_EMAIL
    target_name = admin_name or DEFAULT_ADMIN_NAME
    target_password = admin_password or DEFAULT_ADMIN_PASSWORD
    admin_hash = get_bcrypt_hash(target_password)

    admin = AdminModel.objects.filter(email=target_email).first()
    if not admin:
        kwargs = {
            'email': target_email,
            'full_name': target_name,
            'password_hash': admin_hash,
            'is_active': True,
        }
        # Check if role field exists on AdminModel
        field_names = [f.name for f in AdminModel._meta.get_fields()]
        if 'role' in field_names:
            kwargs['role'] = "SERVER_SUPER_ADMIN"
        if 'is_server_admin' in field_names:
            kwargs['is_server_admin'] = True
        AdminModel.objects.create(**kwargs)
    elif hasattr(admin, 'is_server_admin') and not admin.is_server_admin:
        admin.is_server_admin = True
        if hasattr(admin, 'role'):
            admin.role = "SERVER_SUPER_ADMIN"
        admin.save()


def prompt_interactive_admin_creation(force=False):
    """
    Interactive terminal prompt allowing the user to create the initial admin
    account when the application is started without a database, or via initadmin command.
    """
    from identity.models import TenantUser

    if not force and TenantUser.objects.filter(is_server_admin=True).count() > 0:
        return

    # If running in non-interactive environment (CI, script pipe, background daemon) and not forced
    if not sys.stdin.isatty() and not force:
        seed_initial_data()
        return

    print("\n" + "=" * 72)
    print("      MASAR (مسار) INITIAL SETUP: CREATE SERVER SUPER ADMIN")
    print("=" * 72)
    print("No Server Super Admin was found in the database.")
    print("Please configure your administrator account:")
    print("------------------------------------------------------------------------")

    try:
        email = input(f"Admin ID / Email [default: {DEFAULT_ADMIN_EMAIL}]: ").strip()
        if not email:
            email = DEFAULT_ADMIN_EMAIL

        full_name = input(f"Admin Full Name [default: {DEFAULT_ADMIN_NAME}]: ").strip()
        if not full_name:
            full_name = DEFAULT_ADMIN_NAME

        password = ""
        if sys.stdin.isatty():
            try:
                password = getpass.getpass(f"Admin Password [default: {DEFAULT_ADMIN_PASSWORD}]: ").strip()
            except Exception:
                password = input(f"Admin Password [default: {DEFAULT_ADMIN_PASSWORD}]: ").strip()
        else:
            password = input(f"Admin Password [default: {DEFAULT_ADMIN_PASSWORD}]: ").strip()
        if not password:
            password = DEFAULT_ADMIN_PASSWORD

        seed_initial_data(admin_email=email, admin_name=full_name, admin_password=password)
        print("------------------------------------------------------------------------")
        print(f"[✓] Server Super Admin created successfully: {email}")
        print("=" * 72 + "\n")
    except (KeyboardInterrupt, EOFError):
        print("\n[!] Setup cancelled by user. Initializing with default administrator.")
        seed_initial_data()

def on_post_migrate(sender, **kwargs):
    """Signal receiver executed automatically at the end of manage.py migrate."""
    try:
        # Check if interactive prompt is possible
        from identity.models import TenantUser
        if TenantUser.objects.filter(is_server_admin=True).count() == 0:
            if sys.stdin.isatty() and 'test' not in sys.argv:
                prompt_interactive_admin_creation()
            else:
                seed_initial_data()
    except Exception as e:
        logger.warning("Post-migrate seeding encountered an issue: %s", e)
