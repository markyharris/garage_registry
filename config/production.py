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

# Email: if email_config.txt exists in the project root (server-only,
# never committed), send through Gmail SMTP using the app password it
# holds; otherwise stay on the console backend, where verification and
# notification messages print to the server error log. The file holds
# two lines: EMAIL_HOST_USER=<address> and
# EMAIL_HOST_PASSWORD=<app password>.
_email_file = BASE_DIR / "email_config.txt"
_email_conf = {}
if _email_file.exists():
    for _line in _email_file.read_text().splitlines():
        if "=" in _line:
            _k, _v = _line.split("=", 1)
            _email_conf[_k.strip()] = _v.strip()

if _email_conf.get("EMAIL_HOST_USER") and _email_conf.get("EMAIL_HOST_PASSWORD"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = "smtp.gmail.com"
    EMAIL_PORT = 587
    EMAIL_USE_TLS = True
    EMAIL_HOST_USER = _email_conf["EMAIL_HOST_USER"]
    # Gmail shows app passwords in spaced groups; the spaces are cosmetic.
    EMAIL_HOST_PASSWORD = _email_conf["EMAIL_HOST_PASSWORD"].replace(" ", "")
    DEFAULT_FROM_EMAIL = f"Garage Registry <{EMAIL_HOST_USER}>"
else:
    DEFAULT_FROM_EMAIL = "Garage Registry <noreply@markyharris.pythonanywhere.com>"
