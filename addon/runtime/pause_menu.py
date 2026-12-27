"""Shared pause-menu action contract, not an engine implementation."""
ACTIONS = (
    ("resume", "Resume"),
    ("save_state", "Save state"),
    ("load_state", "Load state"),
    ("slot", "Save state slot"),
    ("restart", "Restart game"),
    ("settings", "Settings"),
    ("exit", "Exit game"),
)
KNOWN = frozenset(action for action, _ in ACTIONS)
CONFIRM = frozenset(("load_state", "restart", "exit"))


def entries(capabilities, *, translate=lambda message: message):
    capabilities = frozenset(capabilities)
    if not capabilities <= KNOWN or not {"resume", "exit"} <= capabilities:
        raise ValueError("Contrato de menú inválido")
    return tuple((action, translate(label), action in CONFIRM)
                 for action, label in ACTIONS if action in capabilities)
