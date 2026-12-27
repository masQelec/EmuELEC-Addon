"""Shared pause-menu action contract, not an engine implementation."""
ACTIONS = (
    ("resume", "Continuar"),
    ("save_state", "Guardar estado"),
    ("load_state", "Cargar estado"),
    ("slot", "Ranura de guardado"),
    ("restart", "Reiniciar juego"),
    ("settings", "Configuración"),
    ("exit", "Salir del juego"),
)
KNOWN = frozenset(action for action, _ in ACTIONS)
CONFIRM = frozenset(("load_state", "restart", "exit"))


def entries(capabilities):
    capabilities = frozenset(capabilities)
    if not capabilities <= KNOWN or not {"resume", "exit"} <= capabilities:
        raise ValueError("Contrato de menú inválido")
    return tuple((action, label, action in CONFIRM)
                 for action, label in ACTIONS if action in capabilities)
