# Ampliación coordinada RC10: PC Engine, MAME y Neo Geo

Estado: **implementación de código en `master`, compilación NG/NE y pruebas físicas pendientes**.

## Contrato de plataforma

| Plataforma visible | Núcleos permitidos | Material firmado |
|---|---|---|
| `mame` | `fbneo`, `mame2003-plus`, `mame2010` | `romset` + cierre `direct-content/1` |
| `neogeo` | `fbneo`, `mame2010` | `romset` + cierre `direct-content/1` |
| `pcengine` | `mednafen-pce-fast` | `romset` + `.pce` directa |

Cloud es autoridad del `romset` firmado: no hay sustitución automática para juegos CLOUD. Para PC Engine el validador exige `content_set=true`, formato `pce` y `romset=mednafen-pce-fast`. Solo se admite HuCard en GamingCloud, no CD ni ZIP remotos.

La validación de recursos arcade sigue exigiendo que los ZIP padre estén junto a la ROM principal dentro de `roms/<plataforma>/`, que las CHD pertenezcan al subárbol de la ROM y que la BIOS técnica se declare en `bios/`. **El acceso cruzado a carpetas MAME/Neo Geo NO se ha habilitado**: se requiere acuerdo sobre el lookup real de los núcleos y rutas firmadas antes de ampliar esa allowlist. No se debe cambiar Cloud ni descargar ROMs localmente para eludirla.

LOCAL/USB mantiene la selección por perfil y el reconocimiento de carpetas PC Engine. Un núcleo que no está en el manifiesto del addon no habilita juegos locales de PC Engine; los juegos CLOUD podrán aparecer en el catálogo, pero no se deben ejecutar sin el binario acreditado.

## Núcleo Beetle PCE Fast

Fuente fijada: `https://github.com/libretro/beetle-pce-fast-libretro.git`

Revisión: `77103e4bff0b300341b932d2b56fd4e5f1797f65`

Licencia GPL-2.0, `COPYING` git blob `afd5a9471ab054bf72bb0d2403f417a5fa1b6f75`.

Binario previsto: `mednafen_pce_fast_libretro.so`.

`tools/build-pce-fast.py` utiliza los toolchains NG/NE existentes, consulta exactamente la revisión Git y verifica licencia, ELF y símbolos Libretro antes de producir artefactos, sin instalar nada. `tools/pce_overlay.py` verifica el recibo, digest, licencia y ABI antes de autorizar un overlay **opt-in** con `--pce-build`. Hasta que haya binarios reales verificados no puede declararse `PCE_CORE_NG=PASS` ni `PCE_CORE_NE=PASS`.

El comando de compilación es:

```bash
python3 -B tools/build-pce-fast.py \
  --kodi-root /home/ubuntu/GitHub/KodiELEC \
  --lab-root /home/ubuntu/GitHub/emuelec-lab \
  --arch both --jobs 4
```

Antes, ejecutar las regresiones: `PYTHONPATH="$PWD/addon:$PWD/addon/runtime:$PWD/tools" python3 -B -m unittest discover -s tests`.

No está autorizado ningún despliegue en CLIENTES. La instalación física actual de MASTER NG y sus servicios protegidos quedan intactos.

Coordinación: [Cloud issue #8](https://github.com/masQelec/service.cloud.masqelec/issues/8).
