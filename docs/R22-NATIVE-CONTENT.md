# R22 — Native ports: content inventory (26 December 2026)

This is the local read-only inventory stage, not the native-ports/1 wire format.
No Cloud implementation, transfer, publication, device change or client release
is authorized by this report. Native game binaries and user content are not
included in this repository.

## Reused physical evidence

| Port | Prepared tree | Local input / excluded |
|---|---|---|
| Galaxy 0.1.15 | smg/gamedata (~3.2 GiB), smg/embedded (~52 KiB) | smg/gamefiles (~3.1 GiB), preparation programs, executable, saves and shadercache |
| NextOS V7 | mkwiita-nextos/data (~2.8 GiB; plan finishes in data/cooked) | gamedata (~4 KiB allocated, preparation input), runtime (~519 MiB), preparers, work, runs and personal settings |

Galaxy prepared marker: `RMGE01 revision 0, setup 1`. RMGP01 revision 0
setup 1 is supported by the old reviewed launcher but not the observed tree.
Existing `smg/galaxy-gamedata.sha1` is SHA1, not a signed SHA256 inventory.
The original R12 invocation is `galaxy.aarch64 gamedata embedded saves shadercache`.
The first two directories must be read-only; the last two remain local RW.

NextOS `nxrun.plan` declares input `gamedata`, prepare-root `data`, and
final output `data/cooked`. Preserve the original prepared receipt
(`nxrun-prepared/1`, `PREPARE/1`, 4,848 output entries as reported by
the operator), its source/recipe identity and the release metadata needed
to bind runtime to content. The exact receipt path, byte count and region
are not in the received logs. Do not equate 4,848 recorded outputs with an
independent count of all files. The plan declares local settings
`NEXTOSSETTINGS.txt`, run-root `runs`, and `.nxcaps/variant.env`;
exact save paths and other writes require the physical profile. The complete
`.nxrelease` tree is not automatically admitted as content.

Runtime integrity was checked through existing SHA256SUMS at
`build/r12-runtime-jplgNP` and `build/r22-nextos-probe.RQtqzH`.
They are runtime receipts, not prepared-content inventories. The R12
Galaxy result and R22-H2 NextOS ELF closure are different evidence from a
complete resource-inventory verification. NextOS physical video remains
unqualified. Do not repeat accredited ELF checks simply to count content.

## Obtain the missing facts without a new full hash pass

On Ubuntu from EmuELEC-Addon:

```sh
python3 tools/inventory-native-ports.py --ports /home/ubuntu/Downloads/roms/ports
```

The report enumerates logical bytes and regular file counts, reads the
existing prepared metadata and lists .nxrelease candidates. It rejects
symlinks and special files. It does not execute content, create copies,
hash the prepared data, upload, or authorize publication.

Only if Cloud cannot reuse an authenticated per-file SHA256 inventory,
add `--hash --output /path/outside/ports/native-inventory-draft.json`.
This optional mode hashes only prepared trees. The output is an unsigned
draft; Cloud must still validate its own agreed inventory schema,
metadata, origin, authorization and signatures. No game assets or binaries
are written to the report. The SHA256 of the existing SHA1 manifest is
not an assertion that the SHA1 file hashes have been checked.

Physical access profiling, the local isolated native launching path, and
the final bilateral IPC extension remain prerequisites.
