"""Production settings for the PythonAnywhere deployment.

Inherits everything from config.settings and overrides only what must
differ live. The secret key is read from secret_key.txt in the project
root; that file lives only on the server and is never committed to git.
"""

from .settings import *  # noqa: F401,F403

DEBUG = False

ALLOWED_HOSTS = ["markyharris.pythonanywhere.com"]

_key_file = BASE_DIR / "secret_key.txt"
if _key_file.exists():
    SECRET_KEY = _key_file.read_text().strip()

STATIC_ROOT = BASE_DIR / "staticfiles"

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

# Email stays on the console backend until a real sending account is
# wired up; verification and notification messages print to the server
# error log in the meantime.
DEFAULT_FROM_EMAIL = "Garage Registry <noreply@markyharris.pythonanywhere.com>"
