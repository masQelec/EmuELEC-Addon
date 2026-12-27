# R24 — NG ARM64 privado (candidato de desarrollo, no homologación)

NG conserva frontend y RetroArch GLES ARM32. El ejercicio Vulkan privado se
limita a SNES/Snes9x en 1080p60 y exige mando/atlas de pausa acreditados.
NE mantiene su ejecutable experimental nativo y sus compuertas anteriores.
Automático permanece GLES; Vulkan explícito no arranca un backend distinto.

El build NG usa el toolchain ARM64 NE pero repite el enlace privado VK18B7
con los CRT reales de glibc R12 (sin editar notas ELF), deshabilitando
GLES en ese ejecutable de experimento y añadiendo -mno-outline-atomics.
Se conserva el parche independiente R24. Los recibos NG y NE no son
intercambiables. Se exige ABI Linux 4.9 y glibc <= 2.38 en el conjunto
privado. El paquete deriva el núcleo ARM64 del manifiesto NE fijado y
cierra DT_NEEDED contra el runtime nativo R12 compartido, el proveedor
VK32 fijado y los miembros verificados de VK18B8; no duplica Mali,
SDL2, glibc ni usa lib/ ARM32. El loader vuelve a resolver y comprobar
el ejecutable y núcleo antes de correr el contenido.

## Aislamiento

El filtro ARM32 original mataba cualquier arquitectura distinta. La
variante opcional NG construye un contexto seccomp separado ARM64 con
las mismas reglas por nombre y fusiona ambos antes de cargar el filtro.
No se acepta una segunda arquitectura sin reglas, ni se abre la red,
dispositivos, namespaces o capacidades. El nuevo canario ELF ARM64
estático verifica NNP, seccomp y accesos AF_INET/AF_UNIX heredados del
proceso ARM32 dentro de la unidad existente. El supervisor exige su PASS
antes de detener Kodi. No se toca el filtro de los paquetes GLES
sin overlay privado. El canario host de construcción de política no es
prueba física; el binario dual necesita compilación y prueba NG reales.

## Build NG (reutilizar proveedor y builds NE/GLES)

```bash
R="$HOME/GitHub/EmuELEC-Addon"
L="$HOME/GitHub/emuelec-lab"
P="$L/audit/r23-vulkan-fix2.chLeQGA6/driver/provider"
G="$L/build/r12-glibc-Mvd74a/sysroot"
N="$L/build/r12-runtime-jplgNP/lib"
# SEC debe ser el prefijo ARM32 del libseccomp acreditado del runtime NG.
bash "$R/tools/build-retroarch-r23.sh" ng-vulkan "$L" "$OUT/ng-vulkan" "$P" "$G" "$N"
bash "$R/tools/build-ng-dual-launcher.sh" "$L" "$OUT/ng-dual" "$SEC"
```

El empaquetador y prepare-candidate requieren explícitamente, además de
los cuatro argumentos del runtime nativo NG:
--vulkan-provider, --retroarch-vulkan-build, --vulkan-ng-ne-runtime
(runtime NE fijado), --vulkan-ng-closure (árbol privado VK18B8),
--vulkan-ng-closure-sha256 (manifiesto del árbol) y --ng-dual-launcher.
No se cambia addon.xml todavía ni se instala/distribuye.
La nueva ruta privada no implica homologación de PPSSPP, Galaxy ni
NextOS. Los menús propios de motores autónomos, traducción y transiciones
físicas siguen siendo puntos de cierre del candidato común 1.0.29.
