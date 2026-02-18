from . import models

try:
    from . import controllers  # solo si existe
except Exception:
    # Evita que un error en controllers impida cargar el módulo
    pass
