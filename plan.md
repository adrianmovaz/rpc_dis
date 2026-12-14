# Plan de distribución de película por RPC

Este documento es la referencia principal para continuar el proyecto. Se ajusta
al código existente y a las decisiones del usuario. Prioridad: sencillez,
funcionamiento e integridad antes de optimizaciones.

## 1. Alcance confirmado

- Un servidor Python con `grpc.aio`, compatible con Ubuntu y macOS.
- Clientes exclusivamente Ubuntu, con CLI y reproductor mpv externo.
- Cada alumno elige cuándo descargar o reproducir desde el principio; no hay
  sincronización entre espectadores.
- Objetivo de validación: 50 clientes concurrentes, combinando reproducción y
  descarga. No se garantiza capacidad para 50 reproducciones hasta medir la red.
- Película de prueba de aproximadamente 4 GB. Su duración aún debe medirse.
- Red local con clientes por cable; el servidor puede estar por cable o Wi-Fi.
- Sin interfaz gráfica, autenticación ni identificación obligatoria. El UUID
  existente puede mantenerse para logs, sin convertirlo en control de acceso.
- Reproducción con guardado opcional mediante la misma transferencia. Se guarda
  la versión reproducida; obtener el original requiere otra descarga.
- Adelantar a partes no recibidas, sincronización, P2P, servidores espejo y cambio
  automático de resolución quedan fuera de la primera versión.

## 2. Arquitectura y decisiones

Se mantienen el contrato y los nombres existentes:
`proto/distribution/v1/distribution.proto`, paquete `distribution.v1`, RPC
`ListFiles`, `GetManifest`, `Download` y `Play`. No se renombra el proyecto ni se
reescribe lo que ya funciona.

| Componente | Decisión inicial |
|---|---|
| Catálogo | Archivos locales, manifiestos y `mmap` de solo lectura |
| Download | Bloques verificados, reanudación y cola FIFO con concurrencia configurable |
| Play | Stream regulado, cupo configurable y cliente mpv por stdin |
| Integridad | SHA-256 por bloque y hash final para archivos guardados |
| Red | Presupuesto configurable y medido; reproducción y descarga comparten el enlace |
| Estado | En memoria en servidor; sidecar de progreso en cliente |
| Observación | Logs de inicio, fin, errores, espera y transferencias activas |

Los componentes de cola y ritmo no deben depender de gRPC. Se incorporan módulos
nuevos solo cuando simplifican una responsabilidad real, sin crear por adelantado
todos los archivos propuestos en el plan original.

`mmap` no implica que toda la película esté en RAM ni garantiza lecturas sin
bloqueo: puede haber fallos de página y acceso a disco. Medir antes de añadir
hilos o precarga en servidor. El cliente ya usa `asyncio.to_thread` para hashing
y escritura; una cola escritora adicional se añade solo si las mediciones la justifican.

## 3. Estado comprobado

La revisión inicial tenía 32 pruebas. La implementación añade cobertura de cola,
reproducción, guardado, carga, presupuesto de red y ciclo de vida. Las pruebas de
integración requieren permiso para abrir puertos locales en entornos restringidos.
Los resultados de la validación están en `docs/PRUEBAS.md`.

| Parte | Estado |
|---|---|
| Contrato y stubs | Implementados |
| ListFiles, GetManifest, Download | Implementados |
| Hashes, progreso persistente, reanudación y backoff | Implementados y cubiertos por pruebas |
| Keepalive y apagado | Implementados; apagado y reinicio real de proceso probados |
| Preparación del video | Validada con movieTest.mp4 (729 MB); ambas versiones listas en media/ |
| Cola de descargas | FIFO implementada y probada, incluidas cancelaciones |
| Play y cliente reproductor | Implementados; mpv real reproduce antes del fin de la transferencia |
| Regulación del envío | Pacing, admisión y presupuesto agregado implementados y probados |
| Arranque de movieTest completo | 13.16 s antes y 0.34 s con ráfaga mínima de 4 MiB; un mpv local con salidas nulas |
| Simulación de clientes | CLI con reportes JSON y modos download, play y mixed |
| Carga local | Probada con 5, 10 y 50 clientes mixtos sobre archivo pequeño |
| Prueba física con 50 alumnos | Pendiente: red del salón y película de 4 GB |

Además de errores simulados, se prueba matar y reiniciar un proceso real del
servidor y recuperar la descarga desde un offset mayor que cero. Esto no
demuestra estabilidad en la red del salón.

## 4. Preparación del contenido y capacidad

Mantener dos versiones preparadas antes de servirlas:

1. Original, para descarga, remultiplexado a MP4 con faststart si sus codecs son
   compatibles con ese contenedor.
2. Versión 720p H.264/AAC con bitrate limitado y faststart, para reproducción.

Usar `tools/prepare_video.sh` y `tools/generate_manifest.py`. No transcodificar por
alumno ni durante cada petición. Medir con ffprobe duración, bitrate y tamaño del
resultado. El objetivo inicial de 1.3 Mbps debe contrastarse con audio, contenedor
y variación temporal; no es una garantía de tasa instantánea máxima.

Referencias, no garantías:

- 50 espectadores a 1.3 Mbps representan 65 Mbps de contenido.
- Si el ritmo permite 1.25 veces ese valor, presupuestar hasta 81.25 Mbps de
  contenido durante el envío sostenido, más sobrecarga y ráfagas.
- 50 copias de 4 GB representan 200 GB de datos. A 11.7 MB/s constantes y
  dedicados exclusivamente a descargas, el mínimo ideal es aproximadamente
  4.75 horas. Las reproducciones simultáneas aumentan ese tiempo.
- No se supone que la red sea de 100 Mbps ni Gigabit: medir el enlace del
  servidor, incluyendo la alternativa por Wi-Fi.

El cupo de espectadores considera la suma de tasas reservadas y el margen del
enlace. Limitar el número de descargas no limita sus bytes por segundo: para
proteger la reproducción debe regularse también el presupuesto agregado de
las descargas. Si no queda presupuesto, esperan. Las ráfagas iniciales de Play
deben compartir el presupuesto global, evitando que 50 arranques lo saturen.

## 5. Fases prioritarias

Avance de implementación:

- [x] Base: stubs y pytest raíz; preparación con muestra sintética y movieTest.mp4.
- [x] Robustez: archivo local modificado, cancelación, reinicio real y apagado.
- [x] FIFO: límite configurable, notificaciones y liberación sin turnos perdidos.
- [x] Reproducción: Play, admisión y mpv por stdin con verificación previa.
- [x] Guardado opcional: copia íntegra y recuperación posterior con Download.
- [x] Presupuesto compartido: tasas reservadas y límite agregado configurable.
- [x] Herramienta de carga y prueba local de 5, 10 y 50 clientes mixtos.
- [ ] Preparar y validar la película real de 4 GB.
- [ ] Medir enlace cableado y alternativa Wi-Fi del servidor.
- [ ] Piloto audiovisual con 5 clientes Ubuntu y luego prueba física con 50.

Las casillas completadas corresponden a implementación y pruebas locales. La
fase 5 aún requiere el piloto físico; la prueba con 4 GB también sigue pendiente. Los valores iniciales son
2 descargas activas, 50 espectadores máximos y 90 Mbps de presupuesto de datos,
todos configurables. No representan capacidad física medida.

| Fase | Trabajo | Terminada cuando… |
|---|---|---|
| 0. Validar la base existente | Mantener stubs y descargas; comprobar preparación del video real; centralizar configuración de pytest en raíz | Pruebas existentes pasan y ambas versiones tienen manifiestos válidos |
| 1. Cerrar robustez esencial | Probar reinicio real, cancelación y archivo local alterado; revisar liberación de streams y recursos | Reanuda correctamente y no deja recursos ocupados |
| 2. Cola FIFO | Implementar scheduler sencillo, límite fijo configurable, posición de espera y liberación en finally | Con k=1 y tres clientes se respeta el orden; cancelar en espera o envío no pierde turnos |
| 3. Reproducción completa | Implementar pacer, admisión, Play y cliente mpv; validar MP4 por pipe con una muestra real | Se reproduce audio/video antes de terminar la transferencia y cerrar mpv cancela el RPC |
| 4. Guardado y convivencia | Añadir guardado opcional, verificación, búfer acotado y presupuesto compartido de red | La copia guardada es íntegra y las descargas no consumen el presupuesto reservado a reproducción |
| 5. Carga y entrega | Simular 5, 10 y 50 clientes; piloto real; documentar Ubuntu/macOS | Se registran resultados, límites medidos y comandos reproducibles |

En la fase 3 basta iniciar con un cliente. La validación de concurrencia real se
hace después de implementar el presupuesto compartido en la fase 4.

### Cola FIFO

- Límite inicial configurable; no elegir un valor definitivo sin medir.
- Eventos Queued periódicos con posición y número en espera.
- El futuro de admisión no se cancela al vencer el intervalo de notificación.
- Liberar exactamente una vez al terminar, fallar o cancelar.
- La cola se pierde al reiniciar el servidor; el cliente reintenta y vuelve a entrar.

### Reproducción

- Añadir `play` a `client/main.py`, manteniendo `list` y `download`.
- Usar mpv como subproceso y escribir a stdin con `await drain()`.
- Empezar desde cero; sin búsqueda arbitraria por tiempo ni reproducción sincronizada.
- Mensajes de Play de hasta 256 KiB; agruparlos en bloques del tamaño indicado
  por el manifiesto para verificar antes de entregarlos al reproductor.
- El último mensaje y bloque pueden ser parciales.
- Respetar el tamaño de bloque del manifiesto; no asumir siempre 1 MiB.
- Mantener memoria acotada. El ritmo y las ráfagas deben permitir precarga sin
  superar el presupuesto global. El tamaño de búfer se ajusta con pruebas.
- Rechazar archivos no habilitados para reproducción y admisiones sin capacidad
  con códigos gRPC y mensajes claros.
- No prometer ausencia de pausas por usar pacing: depende de red, disco,
  variación del video y búfer disponible.
- Si se interrumpe Play, informar y cerrar limpiamente. No reutilizar sin pruebas
  la lógica de reanudación de descargas sobre un pipe MP4: un offset de bytes
  alineado no garantiza que el reproductor pueda reiniciarse desde allí.

### Guardado opcional

- `play FILE_ID --save PATH` guarda los mismos bytes que se reproducen.
- Reutilizar identidad de archivo y formato de progreso existente.
- Guardar progreso solo de bloques contiguos verificados y persistidos.
- Revisar compatibilidad con el downloader, que actualmente espera un destino
  preasignado al tamaño total para aprovechar su progreso.
- Tras un corte, completar la copia mediante `download` sobre el mismo destino.
- Al completar, verificar hash final antes de anunciar éxito y retirar el sidecar.
- No permitir dos procesos escribiendo simultáneamente al mismo destino.

## 6. Pruebas y aceptación

Ejecutar desde la raíz, usando la .venv existente y PYTHONPATH=generated:.
Mantener pruebas unitarias e integración, y añadir carga sin convertir cada prueba
ordinaria en una transferencia de 4 GB.

| Área | Evidencia requerida |
|---|---|
| Integridad | Todos los archivos completados coinciden con el SHA-256 del manifiesto |
| Reanudación | No reinicia toda la descarga; registrar bytes repetidos en cortes y reinicios |
| Cola | Orden FIFO, posiciones coherentes, límite respetado y cancelación sin fugas |
| Reproducción | Prueba real con mpv, audio/video correctos y arranque antes del fin del archivo |
| Guardado | Archivo completo íntegro y copia interrumpida completable con download |
| Admisión | Rechaza exceso de capacidad y recupera cupo tras desconexión |
| Convivencia | Medir arranque, pausas y velocidad con reproducción y descarga concurrentes |
| Carga | 50 clientes sin errores no controlados, memoria creciente ni recursos abandonados |
| Apagado | Cerrar servidor y clientes libera archivos, subprocessos, tareas y cupos |

No mantener la garantía original de repetir como máximo un bloque: el progreso
se sincroniza cada 16 bloques y el resultado depende de si el corte es de red,
proceso o energía. Definir el objetivo después de medir esos casos.

El objetivo de arranque menor de 10 segundos y cero pausas para 50 espectadores
es una meta a evaluar, no una garantía previa. Registrar tiempo de arranque,
pausas, throughput y consumo de CPU/RAM. Un consumidor falso sirve para evaluar
transporte y un modelo de búfer; no demuestra decodificación real.

Hacer primero un piloto con cinco clientes Ubuntu por cable y servidor por cable;
repetir con servidor por Wi-Fi si se usará así. La simulación local no sustituye
la prueba de la red física. Limitar la red con tc en Linux es opcional y requiere
seleccionar la interfaz real y restaurar la configuración al terminar.

## 7. Mejoras posteriores, condicionadas a mediciones

- Prioridad por menor tamaño restante con envejecimiento. Si no interrumpe
  transferencias activas, no es SRPT preemptivo y no debe presentarse como tal.
- Concurrencia adaptativa, solo si un límite fijo medido resulta insuficiente.
  Cambiar k no impone por sí mismo un límite de ancho de banda.
- Tratamiento especial de clientes lentos, si se demuestra bloqueo de capacidad.
- Detección de inactividad: distinguir espera en cola, pacing y falta de lectura.
  Un yield completado no demuestra consumo por el reproductor debido a búferes
  intermedios de gRPC. Validar el mecanismo antes de cancelar clientes.
- Cambio de resolución durante reproducción, búsqueda por tiempo y proxy local.
- Métricas avanzadas o tareas automáticas de descarga nocturna, solo si se piden.

No son requisitos iniciales: SRPT, k adaptativo, carril lento, descarga nocturna,
reproducción del original para 50 alumnos ni resolución adaptativa.

## 8. Documentación de entrega

Mantener un README raíz con instalación, dependencias externas (ffmpeg, ffprobe,
mpv), generación de stubs, preparación de contenido y comandos reales de CLI.
Para ampliar la explicación se pueden usar docs/ARQUITECTURA.md y docs/PRUEBAS.md.
Este plan permanece en la raíz como fuente principal; no duplicarlo con otra copia
que pueda quedar desactualizada. Documentar los resultados medidos y las
limitaciones conocidas. No se requiere crear un temario de estudio para terminar.
