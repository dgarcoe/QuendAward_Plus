# DX Cluster

## Puesta en marcha

Aplica la migración `0007` antes de levantar la nueva versión, siguiendo la secuencia de actualización del README. El envío viene desactivado; no se realiza ninguna conexión al instalar o guardar la configuración.

En **Panel de administración → DX Cluster**, configura el servidor y puerto de un nodo Telnet compatible con `DX <frecuencia en kHz> <indicativo> <comentario>` y habilita el envío. Solo los administradores globales pueden configurar el nodo. Si requiere contraseña, añade `DX_CLUSTER_PASSWORD` al `.env` y recrea el contenedor web. No se muestra ni se guarda esta contraseña en el historial.

El spotter editable es el indicativo usado para iniciar sesión, no un comentario añadido al spot. El nodo debe permitir ese indicativo; si exige contraseña, la configurada debe corresponder al spotter elegido. No hay un indicativo de conexión fijo ni se intenta falsificar el origen usando comandos especiales del nodo.

## Uso

1. Reserva una banda y modo en el indicativo especial.
2. Abre **Spot DX Cluster**, debajo de la tabla de actividad.
3. El spotter se rellena con tu indicativo y el anunciado con el indicativo especial; ambos pueden editarse. Introduce frecuencia en **kHz**, por ejemplo `14250.0`, y comentario opcional de hasta 30 caracteres ASCII.
4. Revisa y confirma el envío. La confirmación caduca a los cinco minutos; cambios de reserva, destino o datos requieren revisarlo de nuevo.

La banda y modo se toman del servidor, no de campos editables. Se exige reserva activa, indicativo activo y acceso autorizado también al confirmar. Como en el original, frecuencia e indicativo anunciado son manuales; no se deducen ni se validan segmentos legales del plan de bandas. El modo se registra con el intento; el protocolo DX no tiene un campo de modo separado, por lo que puede incluirse en el comentario.

La actualización de la matriz no sustituye el formulario mientras se escribe. El resumen de reserva indica el estado al abrir la página; la confirmación siempre consulta la reserva actual. Los últimos cinco intentos aparecen al recargar la página y solo son visibles para quienes tienen acceso al indicativo.

## Resultado y duplicados

- **Confirmado:** el nodo responde con una aceptación explícita o un spot coincidente.
- **Rechazado/error:** fallo antes de enviar o rechazo explícito del nodo.
- **Sin confirmar:** se escribió el comando pero no llegó una aceptación reconocible, o se perdió la conexión. Consulta el clúster antes de repetir.
- **En proceso/sin resultado:** intento registrado cuya conexión sigue en curso o cuyo proceso se interrumpió.

No se reintentan comandos automáticamente. La confirmación tiene un identificador de un solo uso persistente y se permiten intentos cada 30 segundos por usuario, aunque cambie el spotter o el indicativo. El historial conserva usuario autenticado, spotter, indicativo anunciado, frecuencia, banda/modo, comentario, destino, fecha UTC y resultado. Se impiden saltos de línea y caracteres de control en los datos enviados.

Cada envío utiliza una conexión corta; la lectura tiene un plazo global de 12 segundos y la conexión un timeout de 4 segundos. No hay conexión permanente ni lector de spots públicos. Los nodos con diálogos de login personalizados o sin prompts estándar pueden requerir una adaptación. Se distinguen los fallos de red de una aceptación para no mostrar éxitos falsos.

## Pruebas y alcance

Pruebas con un servidor TCP local simulan Telnet, contraseña, aceptación, rechazo y desconexión. Las pruebas de aplicación cubren permisos, reserva, validación, confirmación y duplicados; la concurrencia se comprueba con PostgreSQL. No se envían spots reales durante las pruebas. No se importa todavía el antiguo `spot_log` ni la configuración del original.
