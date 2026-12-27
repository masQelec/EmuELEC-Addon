"""Graphics preference resolution, independent of engine admission."""
MODES = frozenset(("auto", "gles", "vulkan"))


def resolve(global_mode="auto", console_mode=None, game_mode=None, *,
            available=("gles",), preferred="gles"):
    """Return effective backend and reason; never invent engine capabilities.

    None inherits the parent preference; explicit auto selects the engine default.
    Available backends must come from the admitted platform/engine/ABI profile.
    """
    for mode in (global_mode, console_mode, game_mode):
        if mode is not None and mode not in MODES:
            raise ValueError("Preferencia gráfica inválida")
    if global_mode is None:
        raise ValueError("Falta la preferencia gráfica global")
    available = frozenset(available)
    if not available or not available <= {"gles", "vulkan"}:
        raise ValueError("No hay motor gráfico acreditado")
    requested = next(mode for mode in (game_mode, console_mode, global_mode)
                     if mode is not None)
    if requested == "auto":
        effective = preferred if preferred in available else (
            "gles" if "gles" in available else "vulkan")
        return effective, "automatic"
    if requested not in available:
        raise ValueError("Motor gráfico no disponible para este juego y plataforma: " + requested)
    return requested, "explicit"
