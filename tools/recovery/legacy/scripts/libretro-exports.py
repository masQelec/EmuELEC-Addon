"""Check static Libretro entry points without loading a target ELF."""
import subprocess
import sys

REQUIRED = set("""
init deinit api_version get_system_info get_system_av_info load_game
load_game_special unload_game run reset set_environment set_video_refresh
set_audio_sample set_audio_sample_batch set_input_poll set_input_state
set_controller_port_device serialize_size serialize unserialize cheat_reset
cheat_set get_region get_memory_data get_memory_size
""".split())


def inspect(path, target):
    header = subprocess.check_output(["readelf", "-h", "-A", "-d", path], text=True)
    symbols = subprocess.check_output(["nm", "-D", "--defined-only", path], text=True)
    defined = {line.split()[-1].split("@")[0] for line in symbols.splitlines() if line.split()}
    missing = sorted("retro_" + symbol for symbol in REQUIRED if "retro_" + symbol not in defined)
    expected = "ELF32" if target == "ng" else "ELF64"
    machine = "ARM" if target == "ng" else "AArch64"
    fields = dict(line.strip().split(":", 1) for line in header.splitlines() if ":" in line)
    abi = fields.get("Class", "").strip() == expected and fields.get("Machine", "").strip() == machine
    if target == "ng":
        abi = abi and "hard-float ABI" in header
    return {"abi": abi, "missing": missing, "absolute_runpath": "Library rpath: [/" in header or
            "Library runpath: [/" in header, "kodi_entry": "ADDON_Create" in defined}


if __name__ == "__main__":
    result = inspect(sys.argv[1], sys.argv[2])
    print(result)
    sys.exit(not (result["abi"] and not result["missing"] and not result["absolute_runpath"]
                  and not result["kodi_entry"]))
