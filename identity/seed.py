import getpass
import logging
import sys
import bcrypt

logger = logging.getLogger(__name__)

MIN_ADMIN_PASSWORD_LENGTH = 8


def get_bcrypt_hash(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(plain_password.encode('utf-8'), salt).decode('utf-8')


def create_server_admin(admin_email: str, admin_name: str, admin_password: str, apps=None):
    """Create or update a Server Super Admin account from explicitly provided credentials.
    Never uses hardcoded credentials.
    """
    email = str(admin_email or '').strip().lower()
    full_name = str(admin_name or '').strip()
    password = str(admin_password or '')

    if not email or '@' not in email:
        raise ValueError("A valid administrator email address is required.")
    if len(password) < MIN_ADMIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Administrator password must be at least {MIN_ADMIN_PASSWORD_LENGTH} characters long."
        )
    if not full_name:
        full_name = email.split('@')[0].replace('.', ' ').replace('_', ' ').title()

    if apps:
        try:
            AdminModel = apps.get_model('identity', 'ServerAdmin')
        except LookupError:
            AdminModel = apps.get_model('identity', 'TenantUser')
    else:
        from identity.models import TenantUser as AdminModel

    admin_hash = get_bcrypt_hash(password)
    admin = AdminModel.objects.filter(email__iexact=email).first()
    field_names = {f.name for f in AdminModel._meta.get_fields()}

    if not admin:
        kwargs = {
            'email': email,
            'full_name': full_name,
            'password_hash': admin_hash,
            'is_active': True,
        }
        if 'role' in field_names:
            kwargs['role'] = 'SERVER_SUPER_ADMIN'
        if 'is_server_admin' in field_names:
            kwargs['is_server_admin'] = True
        admin = AdminModel.objects.create(**kwargs)
    else:
        admin.full_name = full_name
        admin.password_hash = admin_hash
        admin.is_active = True
        if 'is_server_admin' in field_names:
            admin.is_server_admin = True
        if 'role' in field_names:
            admin.role = 'SERVER_SUPER_ADMIN'
        admin.save()

    return admin


def seed_initial_data(apps=None, admin_email=None, admin_name=None, admin_password=None):
    """Backward-compatible helper referenced by migration 0004_seed_initial_data.
    Never seeds hardcoded credentials: only creates an admin when explicit credentials
    are provided.
    """
    if not admin_email or not admin_password:
        return None
    return create_server_admin(
        admin_email=admin_email,
        admin_name=admin_name or '',
        admin_password=admin_password,
        apps=apps,
    )


def has_active_server_admin() -> bool:
    """Return True if at least one active Server Super Admin exists in the database."""
    from identity.models import TenantUser
    return TenantUser.objects.filter(is_server_admin=True, is_active=True).exists()


def _read_password(prompt_text: str, password_fn=None) -> str:
    if password_fn is not None:
        return password_fn(prompt_text)
    if sys.stdin.isatty():
        return getpass.getpass(prompt_text)
    return input(prompt_text)


def prompt_interactive_admin_creation(force: bool = False, input_fn=None, password_fn=None) -> bool:
    """Prompt on the terminal to create the initial Server Super Admin account.
    Returns True if an admin exists or was created, False otherwise.
    """
    if not force and has_active_server_admin():
        return True

    is_interactive = (input_fn is not None) or (sys.stdin is not None and sys.stdin.isatty())
    if not is_interactive:
        logger.warning(
            "No Server Super Admin account exists in the database and stdin is non-interactive. "
            "Run 'python manage.py initadmin' on a terminal to create one."
        )
        print(
            "\n[!] No Server Super Admin account found in the database.\n"
            "    Run 'python manage.py initadmin' on an interactive terminal to create one.\n"
        )
        return False

    read_input = input_fn or input

    print("\n" + "=" * 72)
    print("      MASAR (مسار) INITIAL SETUP: CREATE SERVER SUPER ADMIN")
    print("=" * 72)
    if not force:
        print("No Server Super Admin account was found in the database.")
    print("Please create a Server Super Admin account below:")
    print("-" * 72)

    try:
        while True:
            email = str(read_input("Admin Email: ") or '').strip().lower()
            if email and '@' in email and '.' in email.split('@')[-1]:
                break
            print("  [!] Please enter a valid email address (e.g. admin@company.com).")

        full_name = str(read_input("Admin Full Name: ") or '').strip()
        if not full_name:
            full_name = email.split('@')[0].replace('.', ' ').replace('_', ' ').title()

        while True:
            password = str(_read_password("Admin Password (min 8 characters): ", password_fn=password_fn) or '')
            if len(password) < MIN_ADMIN_PASSWORD_LENGTH:
                print(f"  [!] Password must be at least {MIN_ADMIN_PASSWORD_LENGTH} characters long.")
                continue
            confirm = str(_read_password("Confirm Admin Password: ", password_fn=password_fn) or '')
            if password != confirm:
                print("  [!] Passwords do not match. Please try again.")
                continue
            break

        admin = create_server_admin(
            admin_email=email,
            admin_name=full_name,
            admin_password=password,
        )
        print("-" * 72)
        print(f"[✓] Server Super Admin created successfully: {admin.email} ({admin.full_name})")
        print("=" * 72 + "\n")
        return True
    except (KeyboardInterrupt, EOFError):
        print("\n[!] Admin account creation cancelled. No admin account was created.")
        print("    You can create one anytime by running: python manage.py initadmin\n")
        return False


def ensure_admin_account_interactive(input_fn=None, password_fn=None) -> bool:
    """Check whether the database already has an active Server Admin account.
    If present, use the existing database account; otherwise prompt on the terminal to create one.
    """
    from identity.models import TenantUser

    existing_admins = list(
        TenantUser.objects.filter(is_server_admin=True, is_active=True).values_list('email', flat=True)
    )
    if existing_admins:
        print(f"[*] Database ready: using existing Server Admin account ({existing_admins[0]}).")
        return True

    return prompt_interactive_admin_creation(force=False, input_fn=input_fn, password_fn=password_fn)


def on_post_migrate(sender, **kwargs):
    """Signal receiver executed automatically at the end of manage.py migrate.
    Prompts interactively on a terminal if no admin exists; never seeds hardcoded credentials.
    """
    if 'test' in sys.argv:
        return
    try:
        if not has_active_server_admin():
            interactive = kwargs.get('interactive', True)
            if interactive and sys.stdin is not None and sys.stdin.isatty():
                prompt_interactive_admin_creation(force=False)
            else:
                logger.info(
                    "No Server Super Admin account found in database. "
                    "Run 'python manage.py initadmin' to create one."
                )
    except Exception as e:
        logger.warning("Post-migrate admin check encountered an issue: %s", e)
