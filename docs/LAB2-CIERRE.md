# EmuELEC · Cierre funcional de lab2

Base `72d29c5660100b4cb1d01b18c77598cfe8d65bc5`.
Los cambios de consolidación se empaquetan como `0.0.7~lab2.1`.
Los ZIP originales de lab2 siguen identificados por sus hashes en la
[auditoría de consolidación](CONSOLIDATION.md).

| Función | Resultado |
|---|---|
| Colecciones USB personalizadas | **PASS LAB** para crear, editar y resolver miembros por identidad estable. Dos USB con una colección del mismo nombre conservan sus propios miembros. Al mover un USB a otro punto de montaje, la colección vuelve a estar disponible en el selector nativo. Activación y navegación mediante mando quedan **NOT TESTED**. |
| Editor nativo | **PASS LAB** para la salida XML del editor, incluidas rutas absolutas de la proyección y campos que EmulationStation omite al restablecer su valor. Se conservaron los campos originales fuera del control del editor. Interacción real en pantalla **NOT TESTED**. |
| Cancelación y retirada durante escritura | **PASS LAB** en VM ext4. Se truncó una transferencia, se desmontó el volumen durante otra, se colocó un montaje distinto en su antigua ruta y se reconectó el volumen original. Se conservó el hash del guardado anterior, el sustituto quedó intacto y una nueva sesión recuperó SRAM y savestate. Interrupción eléctrica y extracción física **NOT TESTED**. |
| USB offline y de solo lectura | **PASS LAB** offline en VM y reutilización del canario USB RO. Las colecciones de un USB RO se pueden proyectar. Los cambios de esa sesión quedan en el área volátil. |
| Ronda NG ↔ NE | **PASS LAB** en ambos sentidos para SRAM y savestate de la misma ROM GBA sintética con RetroArch `850cc561` y mGBA `c758314a`. El estado con otra identidad de ROM se rechazó en ambos destinos. Otros núcleos, revisiones y juegos quedan **NOT TESTED**. |
| Scraping incremental | **PARTIAL**. El catálogo proyectado conserva identificadores reales de plataforma y reutiliza el filtro nativo de medios faltantes. Acceso a proveedor y selección automática por huella del archivo real **BLOCKED** por el transporte actual. |
| Cloud | **BLOCKED** para el flujo conjunto. Propuesta de vista fijada y autorización por juego remitida a Cloud. [Incidencia #8](https://github.com/masQelec/service.cloud.masqelec/issues/8#issuecomment-7847316014). |

Las colecciones persistidas usan
`emulators/personal/emuelec-v1/usb-<UUID>/collections.json`. Cada
colección guarda los identificadores de los juegos del volumen propietario.
EmulationStation recibe su formato nativo `custom-*.cfg` en un tmpfs
privado de la unidad USB. Solo esa proyección usa rutas de sesión. El
frontend conserva las colecciones históricas del perfil y mantiene sus
ajustes de presentación en el decodificador. Las colecciones portátiles
se ofrecen en el selector nativo, que conserva la selección local.

El ensayo cruzado mide relectura y restauración efectivas de un
marcador SRAM y un marcador EWRAM distinto. La SRAM cruda depende del
tipo y tamaño de memoria del juego. El estado contiene el formato
serializado por mGBA y debe coincidir con ROM, núcleo y formato admitido.
gPSP y mGBA tienen serializadores distintos. Se conservan los estados
ajenos a la combinación acreditada para evaluación independiente.

## Acceso restringido para el scraper

En el fork fijado, `GAMES MISSING ANY MEDIA` evita sobrescribir los
medios existentes. La opción de actualización manual conserva el
comportamiento nativo. Los marcadores `.r15` contienen identidad de
despacho. ScreenScraper usa además el nombre, tamaño o huella del archivo
que recibe, por lo que un marcador opaco no basta para una búsqueda fiable.

Se propone conectar el transporte nativo de EmulationStation a un
servicio sin privilegios por un socket Unix privado. El dispatcher
proporcionaría al servicio campos de búsqueda de una ROM USB admitida
por plataforma e identidad. El servidor seleccionaría un proveedor
configurado y operaciones fijas de búsqueda y medios. La interfaz
aceptaría campos tipados y referencias de resultado de corta duración.
La salida HTTPS se limitaría a los hosts y operaciones acordados,
con verificación TLS, comprobación de destino tras resolución,
redirecciones acotadas y límites de tiempo, volumen y frecuencia.
Los tokens del proveedor quedarían en el servicio. Las respuestas y
medios usarían el área de trabajo y el puente de gamelist existentes.
Así se mantienen el filtro incremental y la revisión manual nativos.

El frontend fijado usa libcurl directamente y la unidad solo admite
sockets Unix. Activar esa propuesta requiere adaptar el punto de
transporte del fork y acreditar el proveedor y el puente mediante
fixtures. En los candidatos se mantiene el aislamiento de red de
EmulationStation y de los motores.

## Homologación física pendiente de autorización

Candidatos locales en `audit/lab2-close-candidates.dCkRiKyB/`.
Cada carpeta contiene el ZIP, su comprobante `.zip.sha256` y el
árbol con el manifiesto `SHA256SUMS`.

| ABI | SHA-256 del manifiesto | SHA-256 del ZIP |
|---|---|---|
| NG ARM | `072ce4f672e821324add37f726dea6d1622c5f017f9e9e62d0c2f6b0e2decb95` | `fb7432b66297fc47eadfcaf7fc91f643022e31be692d7df8b888f043ce7cace3` |
| NE AArch64 | `771dcf2b41ceb3535ccc2dfb116215858e5c573a5cb71407fc5bdaf300fe7c05` | `c0d1037134171a4ad39b2d5767df1d0bf99ad1169f0cbecac965594b5d821f40` |

Se reutilizan los binarios, icono, fanart, locales y temas de lab2.
La estructura ZIP y sus sumas están acreditadas en laboratorio.
Instalación y actualización en Kodi quedan **NOT TESTED**.

1. Verificar el SHA-256 del ZIP de la ABI y respaldar addon y userdata.
   En la ventana, usar «Instalar desde un archivo ZIP» y registrar
   instalación limpia y actualización como casos distintos.
2. Abrir la ficha de Kodi y comprobar nombre, icono, fanart y texto en
   español. Abrir EmulationStation, cambiar de tema por mando, regresar
   y comprobar la selección y el idioma al volver a entrar.
3. Con un USB de ensayo, editar metadatos y una colección, ejecutar
   mGBA, escribir SRAM y un estado y salir normalmente. Volver a abrir
   el juego y comprobar ambos. Expulsar de forma ordenada, trasladar el
   USB a la otra ABI, abrir la colección desde el selector y repetir
   la relectura. Verificar que la vista RO informa del guardado desactivado.
4. Usar «Volver a Kodi». Confirmar nueva instancia activa, cgroups
   vacíos, multimedia disponible y misma instancia de Tvheadend.
   Acreditar el estado final del controlador cuando Cloud esté presente.

R22 sigue en su candidato y conserva su
[diagnóstico de audio separado](R22-AUDIO-Y-PARTIDAS.md).

## Referencias de laboratorio

- Ensayo VM con los dos DynamicUser, tmpfs de colecciones, cancelación,
  retirada y reconexión en `audit/lab2-close-vm.hVNgDraF/recovery.log`.
- Ensayo cruzado en `audit/lab2-usb-cross-abi.pBwh9o1U/final.log`.
  El verificador `lab/verify-usb-cross-abi.py` acepta, para cada ABI,
  el paquete lab2 acreditado, QEMU, el prefijo del cargador y las
  bibliotecas del firmware. Genera solo partidas de una ROM sintética.
- Las regresiones dirigidas se limitaron a
  `test_usb_collections`, `test_usb_persistence`,
  `test_consolidation` y `test_r19_launch`.
