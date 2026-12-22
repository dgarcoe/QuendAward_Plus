# Diplomas por indicativo

Haz una copia con `./deploy.sh backup` y actualiza con `./deploy.sh update`. La actualización instala qrcode y aplica la migración 0027. Las actividades existentes empiezan sin categorías públicas.

## Crear una categoría

1. En **Gestionar indicativos especiales**, abre una actividad guardada y pulsa **Diplomas**. Pueden hacerlo los gestores del indicativo y los administradores generales.
2. Escribe el nombre y los mínimos de QSOs, bandas y modos. Deben cumplirse los tres. Deja en 1 el mínimo que no quieras ampliar.
3. Usa el diseño predeterminado o sube un fondo horizontal de 2100 × 1485 px, en JPG, PNG o GIF de hasta 5 MB. Se centra la imagen completa y se superpone el panel de datos. Comprueba el PDF de ejemplo antes de guardar. La vista previa no emite ni consume números.
4. Activa **Publicar categoría** y guarda. Comparte el enlace que aparece en el editor. Repite el proceso para cada categoría.
5. Para retirar una categoría, edítala y desactiva la publicación. También se desactiva la verificación pública de esa categoría mientras esté oculta.

Ejemplos de mínimos, sin categorías preconfiguradas.

| Categoría | QSOs | Bandas | Modos |
| --- | ---: | ---: | ---: |
| Bronce | 3 | 1 | 1 |
| Plata | 5 | 5 | 1 |
| Oro | 10 | 1 | 3 |
| Platino | 20 | 1 | 1 |

Las categorías son independientes. No se exige obtener las anteriores. Si quieres niveles acumulativos, mantén o aumenta cada mínimo en el nivel siguiente. Comprueba que el plan de bandas y la regla de duplicados permitan alcanzar los objetivos.

## Consulta pública

La ruta habitual es `/quendaward/diplomas/EG40RKV/` en una instalación bajo `/quendaward`. Para nombres ambiguos se usa una ruta por identificador. El enlace aparece también en la consulta de QSL si ambos servicios están publicados. La página de diplomas funciona sin publicar QSL.

El visitante introduce el indicativo completo, incluido /P si procede, y una fecha UTC con un contacto registrado. La fecha solo sirve para localizar un contacto. Se cuentan todos los días y operadores del indicativo especial. Se excluyen duplicados según la regla del libro, independientemente de las preferencias de QSL. El porcentaje indica el grado de cumplimiento del mínimo menos avanzado.

La consulta no acredita identidad. Quien conozca esos datos podrá ver los totales y descargar los diplomas obtenidos. Ajusta el límite de Nginx descrito en [QSL](qsl.md) para cubrir también las rutas de diplomas. Por ejemplo, sustituye la línea del mapa de rutas por `~^/quendaward/(qsl|diplomas|diplomas-id)/ $binary_remote_addr;` y valida la configuración antes de recargar.

## Emisión y verificación

El primer PDF solicitado asigna un número correlativo por categoría. Las descargas posteriores conservan el número, el QR y la fecha inicial. El diseño se genera de nuevo con el fondo actual. El editor cuenta por separado los diplomas emitidos y los archivos generados, incluidas las repeticiones.

El QR abre una página con el indicativo especial, categoría, corresponsal, número, fecha y estado según el libro y los requisitos vigentes. Compara los datos con el PDF. La verificación depende de mantener accesibles el dominio y la ruta. El nombre de la categoría se bloquea después de la primera emisión. Cambiar las reglas o borrar contactos puede invalidar diplomas previos. Los registros de emisión se conservan.
