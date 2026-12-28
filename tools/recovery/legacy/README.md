# R27 - Historical build recovery

Historical build recipes recovered from emuelec-lab.

These recipes are preserved for reconstruction purposes.
They are not yet a standalone reproducible build system.

Targets:
- NG: ARM32 userspace, ARM64 kernel.
- NE: native ARM64 userspace.
- NG private ARM64 Vulkan and native runtimes.

Requirements:
- Pin all source revisions and dependencies.
- Recover missing historical patches.
- Rebuild SDKs from pinned KodiELEC sources.
- Remove dependencies on historical build and audit directories.
- Preserve runtime isolation and Cloud compatibility.
- Validate clean builds for both architectures.

No automatic deployment or service modification.
