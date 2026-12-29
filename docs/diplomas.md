# Diplomas por indicativo

Haz una copia con `./deploy.sh backup` y actualiza con `./deploy.sh update`. La actualización instala qrcode y aplica las migraciones hasta la 0031. Las actividades existentes empiezan sin categorías públicas.

## Clasificación general

En **Indicativos → Diplomas**, marca **Publicar clasificación general** y pulsa **Guardar clasificación**. Está desactivada por defecto. Cuando la actividad haya comenzado y exista una categoría publicada, **Ver clasificación** abre el listado público. Para EG40RKV la ruta es `/ranking/EG40RKV/` bajo el prefijo de la aplicación.

Se muestran los indicativos de los corresponsales con QSOs válidos aunque no hayan descargado un diploma. El orden depende de los QSOs válidos o de los puntos por modo. Los empates comparten posición. Se muestra el nivel público más alto alcanzado y, por separado en la misma celda, las categorías antiguas que cumplan sus requisitos propios. No se incluyen nombres personales, operadores ni categorías privadas.

Desmarca la casilla y guarda para retirar la clasificación general. Las clasificaciones antiguas por categoría se controlan por separado.

## Crear una categoría

1. En **Gestionar indicativos especiales**, abre una actividad guardada y pulsa **Diplomas**. Pueden hacerlo los gestores del indicativo y los administradores generales.
2. Abre **Reglas del indicativo**, elige el sistema y las repeticiones y pulsa **Guardar reglas** antes de editar el diseño. Se aplica el criterio de duplicados del libro completo, entre todos los operadores. El día de repetición cambia a las 00:00 UTC.
3. Pulsa **+ Nueva categoría**. Introduce el nombre y el mínimo de QSOs o puntos. Prepara el fondo de 2100 × 1485 px, comprueba la vista previa y activa la publicación. Pulsa **Guardar** para volver al listado.

Para crear otro nivel, pulsa **Duplicar** en la fila de la categoría de partida. Se conservan el fondo, la composición y los requisitos. Introduce un nombre distinto y ajusta el mínimo. La publicación empieza desmarcada y los diplomas emitidos y las descargas permanecen en la categoría original. **Cancelar** vuelve al listado sin crear nada.

Para modificar una categoría existente, pulsa **Editar**. Cada diploma alcanzado se puede descargar de forma independiente.

### Por número de QSOs

Cada contacto válido cuenta una vez. Por ejemplo, con **Uno por banda y modo al día**, se puede repetir 20 m en SSB al día siguiente. En el mismo día se puede sumar otro contacto en 20 m CW. Ejemplo de niveles para Bronze, Silver, Gold y Platinum: 3, 5, 7 y 15 QSOs.

### Por puntos

La tabla se guarda una vez por indicativo. Los valores iniciales son editables.

| Modo | Puntos por QSO |
| --- | ---: |
| CW | 10 |
| SSB, FM, PSK o RTTY | 5 |
| FT8 o FT4 | 2 |

Para aplicar el criterio diario del WWA selecciona **Uno por banda y modo al día**. Se mantiene la regla de repeticiones existente hasta que la cambies. El libro distingue los modos según el valor importado. Para asignar puntos se usa la tarifa de SSB para USB y LSB, CW para CWR y PSK para sus variantes PSK, BPSK y QPSK. Los modos sin tarifa o con valor cero no suman puntos.

Con dos SSB, un CW y un FT8 válidos se obtienen 22 puntos. Con objetivos de 20 y 40 se puede descargar el primero y faltan 18 puntos para el segundo. La consulta muestra el total, el desglose por modo y la cuadrícula por banda y modo.

### Cambios y compatibilidad

Al cambiar de sistema introduce los nuevos objetivos de todas las categorías comunes. Cambiar solo el valor de un modo conserva los objetivos y recalcula los resultados, incluida la verificación de diplomas emitidos. Las categorías anteriores con reglas propias conservan su cálculo individual y su editor. El criterio de duplicados del libro sigue siendo común también a esas categorías.

## Consulta pública

La ruta habitual es `/quendaward/diplomas/EG40RKV/` en una instalación bajo `/quendaward`. Para nombres ambiguos se usa una ruta por identificador. El enlace aparece también en la consulta de QSL si ambos servicios están publicados. La página de diplomas funciona sin publicar QSL.

El visitante introduce el indicativo completo, incluido /P si procede, y una fecha UTC con un contacto registrado. La fecha solo sirve para localizar un contacto. Se cuentan todos los días y operadores del indicativo especial. Se excluyen duplicados según la regla del libro, independientemente de las preferencias de QSL. El porcentaje indica el grado de cumplimiento del mínimo menos avanzado.

La consulta no acredita identidad. Quien conozca esos datos podrá ver los totales y descargar los diplomas obtenidos. Ajusta el límite de Nginx descrito en [QSL](qsl.md) para cubrir también las rutas de diplomas. Por ejemplo, sustituye la línea del mapa de rutas por `~^/quendaward/(qsl|diplomas|diplomas-id)/ $binary_remote_addr;` y valida la configuración antes de recargar.

## Emisión y verificación

El primer PDF solicitado asigna un número correlativo por categoría. Las descargas posteriores conservan el número, el QR y la fecha inicial. El diseño se genera de nuevo con el fondo actual. El editor cuenta por separado los diplomas emitidos y los archivos generados, incluidas las repeticiones.

El QR abre una página con el indicativo especial, categoría, corresponsal, número, fecha y estado según el libro y los requisitos vigentes. Compara los datos con el PDF. La verificación depende de mantener accesibles el dominio y la ruta. El nombre de la categoría se bloquea después de la primera emisión. Cambiar las reglas o borrar contactos puede invalidar diplomas previos. Los registros de emisión se conservan.

## Editor visual y puntuación (migración 0028)

Los diplomas anteriores conservan sus requisitos. Inicialmente se pide un día y una pareja banda/modo, se asigna un punto por QSO y no se exige puntuación mínima. Las clasificaciones empiezan desactivadas.

En **Diseño del diploma**, arrastra cada elemento o ajusta sus coordenadas X e Y. Para los textos puedes elegir fuente, color y tamaño máximo. El texto se reduce si no cabe. Puedes vaciar la cabecera, quitar la línea decorativa o desmarcar el panel oscuro sobre una imagen personalizada. Deja espacio para el nombre opcional y el QR. El recuadro QR de la vista previa se sustituye por el código real al descargar. Comprueba el PDF antes de guardar.

Para reutilizar un diseño, abre el destino y elige **Duplicar diseño** antes de introducir otros cambios. La carga reemplaza el borrador por el fondo y la composición de una categoría que gestionas. Los requisitos, la publicación, la numeración y la clasificación del destino se conservan. Guarda para aplicar.

### Cálculo de categorías anteriores

Los días son fechas UTC con al menos un contacto válido. Una pareja cuenta una vez por actividad. Por ejemplo, 20 m SSB y 20 m CW son dos parejas. Se aplica antes la regla de duplicados del indicativo.

Ejemplo con 2 puntos por QSO, 3 por día y 5 por pareja. Con 6 QSOs válidos en 2 días y 3 parejas se obtienen 12 + 6 + 15 = 33 puntos. El umbral de puntos se suma a los demás requisitos. Usa 0 en el umbral si solo quieres puntuar para la clasificación.

### Publicación y privacidad

Al marcar **Publicar clasificación por indicativo** en una categoría pública, cualquier visitante puede consultar todos los indicativos con QSOs válidos, incluso los que no hayan pedido diploma. La clasificación incluye puntos, QSOs, días y parejas. Se ordena por puntos, con el mismo puesto para los empates. Desmarca la opción para retirar también el acceso directo.

El nombre que el corresponsal introduce al consultar se usa únicamente para personalizar el PDF. No se almacena en la emisión y no figura en la verificación ni en la clasificación. El QR permite comprobar el indicativo, no el nombre.

## Reglas avanzadas y consulta pública

Desde la migración 0029, cada categoría puede exigir bandas y modos concretos y sumar puntos por banda, modo y día especial. Los requisitos son independientes. Exigir 20 m y CW admite 20 m en SSB y 40 m en CW. Con 1 punto base, +2 en 20 m, +3 en CW y +4 el día especial, un QSO en 20 m CW ese día vale 10 puntos.

El libro completo determina primero los duplicados. Después se aplican las fechas UTC inclusivas de la categoría, si se han definido. La matriz pública resume el libro válido del corresponsal y cada categoría muestra sus propios contadores, requisitos pendientes y puntos. El porcentaje indica el requisito menos avanzado.

La zona se estima por indicativo con la tabla DXCC local. España incluye Canarias, Baleares, Ceuta y Melilla. Las otras opciones son el resto de Europa y las entidades restantes identificadas. Los indicativos sin resolver solo participan en categorías sin filtro geográfico.

En el editor, arrastra un bloque para alinear sus centros o bordes con el lienzo u otro bloque. Desactiva las guías o mantén Alt para moverlo libremente. Las guías no se imprimen.

## Apertura y cierre

En **Gestionar indicativos especiales**, marca **Activo**, indica las fechas y elige una zona horaria común para el inicio y el fin. UTC es el valor predeterminado para actividades nuevas y anteriores. Europe/Madrid y Atlantic/Canary aplican los cambios estacionales automáticamente. Se usa la zona del indicativo, independientemente de dónde esté cada operador.

La actividad se abre a las 00:00 del primer día. Antes se pueden preparar diseños y reglas, pero quedan bloqueados las reservas, las modificaciones del libro y el acceso público a las QSL y diplomas. Sin fecha inicial se permite empezar de inmediato. Desmarcar **Activo** sigue deshabilitando la operación por radio. Los datos ADIF, las fechas de consulta y las reglas de puntuación por día permanecen en UTC.

La fecha de fin incluye el día completo en la zona elegida. Sin fecha de fin no hay cierre automático. Desde las 00:00 del día siguiente se bloquean las reservas, el libro, la configuración del indicativo y las categorías. El proceso de importación cierra las reservas pendientes con la hora de corte. El cierre también afecta a actividades anteriores con fecha vencida. Las consultas, verificaciones y descargas siguen disponibles.

En **Gestionar indicativos especiales**, un administrador general puede abrir una revisión de 24 horas y cerrarla antes. Los gestores y administradores pueden corregir el libro y las reglas durante la revisión. Los cambios pueden modificar clasificaciones y verificaciones anteriores. Las reservas siguen cerradas. Las importaciones en curso se detienen entre bloques de 500 registros y se reanudan al abrir la revisión. Los bloques ya guardados siguen contando.

## Capas personalizadas del diploma

Abre una categoría y despliega **Capas personalizadas** sobre la vista previa.
Añade una firma en PNG transparente o un texto como «{call} · {total} QSOs · {points} puntos».
El selector Campo dinámico inserta el dato en el texto seleccionado o crea otra capa.
También puedes usar `{person}` (nombre opcional), `{station}`, `{category}`, `{serial}`
y `{date}` (fecha de emisión UTC). Los puntos y el recuento corresponden a la evaluación
de la categoría al generar el PDF. La vista previa muestra valores de ejemplo.

Usa el selector de capas para localizar objetos superpuestos. Puedes girarlos, cambiar
su opacidad, centrarlos, bloquearlos o duplicarlos. Cierra el panel para volver a mover
los campos originales y el QR. Deja libre el código de verificación. Comprueba el PDF
y guarda la categoría. El [editor de QSL](qsl.md#capas-personalizadas) comparte los
mismos controles y límites para las capas adicionales.
