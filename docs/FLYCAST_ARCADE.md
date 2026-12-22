# Flycast dependency inventory

Source: https://github.com/flyinghead/flycast/blob/bf2bd7efed41e9f3367a764c2d90fcaa9c38a1f9/core/hw/naomi/naomi_roms.cpp (see upstream copyright and license notices).

354 entries, 353 distinct identifiers. Both upstream shors2k2 records are preserved; ambiguous identifiers must not be automatically admitted. Parent references do not imply a separate ZIP is mandatory for merged/non-merged sets. Disk identifiers may refer to Sega SP as well as GD-ROM. This factual metadata inventory is not a launch allowlist and contains no ROM bytes. Runtime integration, CRC checks, BIOS aliases and physical tests remain pending.

Regenerate: python3 tools/generate-flycast-registry.py PATH_TO_SOURCE docs/flycast-arcade-registry.json

## Admission boundary

Do not enable Naomi, Naomi 2 or Atomiswave from this inventory alone. It lacks per-member CRC and size, BIOS inheritance, archive search precedence and disk integrity verification. The existing Dreamcast and PSP local paths remain independent. Arcade BIOS files must remain outside distributed addon ZIPs. VMU persistence and actual core loading require physical tests; the existing save directory setting is not proof of persistence.
