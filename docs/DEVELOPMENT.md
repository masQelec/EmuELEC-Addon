# Desarrollo y empaquetado

- `addon/` es la fuente del ZIP. Contiene Kodi, supervisor, configuración, traducciones, temas y unidades. Los nombres de módulo y las rutas de estado existentes se conservan para las herramientas y recuperadores instalados.
- `tools/package.py` verifica todo el runtime fijado y superpone el árbol canónico. Conserva los motores, bibliotecas, ports, materiales de licencia y la ABI de cada arquitectura. Los binarios se mantienen como artefactos, fuera de Git.
- `tools/build-emulationstation.py` y `tools/build-launcher.sh` reutilizan las fuentes y toolchains acreditadas cuando sea preciso reconstruir. La consolidación reutiliza sus binarios existentes.
- `tests/` contiene las regresiones. Con el fixture oficial de Cloud disponible se ejecutan con `R24_CLOUD_FIXTURES=/ruta/fixtures.json PYTHONPATH=addon:addon/runtime python3 -B -m unittest discover -s tests`.

Para generar un ZIP se usa el directorio extraído del runtime NG o NE `0.0.7~r24.2` que coincide con el manifiesto fijado en el empaquetador.

```sh
python3 -B tools/package.py ng "$RUNTIME_NG" dist/ng/script.emuelec.masqelec
python3 -B tools/package.py ne "$RUNTIME_NE" dist/ne/script.emuelec.masqelec
```

Cada salida contiene `script.emuelec.masqelec-1.0.1.zip`, su comprobante SHA-256 y el manifiesto interno. Instalar el ZIP de la ABI del decodificador desde Kodi en una ventana autorizada. Mantener el candidato anterior disponible para retroceder.
