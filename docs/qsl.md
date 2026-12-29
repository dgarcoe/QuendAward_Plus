# Tarjetas QSL electrónicas

## Editor de QSL

En **Indicativos → QSL**, elige **Anverso** para la ilustración, **Reverso** para el fondo y los datos de los contactos o **Página pública** para el título, la descripción, el logotipo y la publicación. Cambiar de sección conserva los ajustes y archivos seleccionados. Guarda antes de salir del editor o cargar otro diseño.

**Vista previa · PDF** muestra ambas caras con contactos ficticios. La vista previa de **Página pública** muestra el formulario que verá el visitante. Ninguna vista previa guarda cambios. Para activar las descargas, marca **Permitir descargas públicas** y pulsa **Guardar y publicar**. Para desactivarlas, desmarca la casilla y pulsa **Guardar y retirar**.

## Anverso y reverso

Ejecuta `./deploy.sh update` para aplicar la migración 0025. Las tarjetas existentes conservan el diseño como reverso, el enlace y su estado de publicación. Reciben un anverso predeterminado con el indicativo especial. Para cambiarlo, abre **Anverso** y sube la ilustración completa. El anverso admite hasta 10 MB, el reverso y el logotipo hasta 5 MB cada uno. Se mantiene el límite de 20 megapíxeles por imagen. No se superponen datos de contactos a esa imagen. Puedes restaurar cualquiera de las caras por separado.

La vista previa y la descarga en PDF incluyen dos páginas, primero el anverso y después el reverso con hasta cuatro contactos. También se ofrece cada cara como JPG independiente. Si hay más contactos, selecciona el siguiente grupo y descarga otra tarjeta.

El editor muestra la URL pública por indicativo, por ejemplo `https://ea1rfi.es/quendaward/qsl/EG40RKV/`. Admite minúsculas y sufijos como `/P`. Los enlaces anteriores con UUID siguen funcionando. Desactivar la publicación deshabilita ambos accesos.

El enlace por indicativo es predecible y corresponde a la actividad que tenga ese nombre en cada momento. Si cambias el nombre, copia el nuevo enlace antes de difundirlo. Si el nombre contiene espacios o caracteres incompatibles, parece un UUID o coincide con otra actividad al ignorar mayúsculas, el editor usa el UUID para evitar confusiones.

## Diseño del reverso

El indicativo del corresponsal aparece una vez en la cabecera QSL TO de cada tarjeta. Incluye el indicativo especial en tu imagen de fondo personalizada. El diseño predeterminado ya lo incorpora.

Cada actividad empieza con la publicación desactivada.

En **Gestionar indicativos especiales**, selecciona un indicativo guardado y pulsa **QSL**. Pueden hacerlo sus gestores y los coordinadores globales. La plantilla se guarda en PostgreSQL, separada de la imagen del indicativo.

1. Elige el fondo predeterminado o sube una imagen horizontal de 1650 × 1050 px. Se ajusta sin recortar. Para GIF se usa el primer fotograma.
2. Ajusta la posición del bloque de datos. Reserva espacio para cuatro filas. Vista previa abre un ejemplo ficticio en otra pestaña sin publicar los cambios.
3. Por defecto solo se confirman contactos válidos según la regla de duplicados del libro completo. Puedes incluir los repetidos. Los cambios en las reglas afectan a futuras descargas.
4. Activa las descargas, guarda y comparte el enlace generado. Para retirarlo, desmarca la opción y guarda. La publicación es independiente de las fechas y del acceso restringido de operadores.
5. Comprueba en una ventana privada el indicativo completo (incluido /P, si procede) y el día UTC. Cada página permite descargar hasta cuatro contactos del mismo diseño en JPG o PDF. El contador registra respuestas de descarga, incluidas repeticiones.

![Ejemplo ficticio](qsl-example.jpg)

La consulta permite confirmar contactos sin iniciar sesión. No verifica la identidad del solicitante. Quien conozca enlace, indicativo y día puede consultar horas, bandas, modos y reportes. No se exponen comentarios, nombre, QTH ni operador. No incluyas datos privados en el fondo.

Antes de difundir el enlace, limita las peticiones a la ruta pública en el proxy. El límite interno de 30 solicitudes POST por sesión y minuto es local a cada proceso. Ejemplo para Nginx en el contexto http:

```nginx
map $uri $qsl_client {
    default "";
    ~^/quendaward/qsl/ $binary_remote_addr;
}
limit_req_zone $qsl_client zone=qsl:10m rate=10r/m;
```

Dentro del location existente de /quendaward/ añade `limit_req zone=qsl burst=10 nodelay;` sin eliminar las reglas de protección que ya tengas. Valida con nginx -t antes de recargar.

## Editor visual (migración 0024)

Reconstruye la imagen de web para instalar las fuentes DejaVu y los recursos estáticos. Aplica la migración antes de servir tráfico. Las tarjetas publicadas conservan el formato anterior hasta guardar la nueva composición.

Arrastra el corresponsal, la tabla o el agradecimiento con el ratón o el dedo. También puedes escribir X e Y en píxeles sobre el lienzo de 1650 × 1050. Escribe el agradecimiento para mostrarlo y déjalo vacío para ocultarlo. Cada bloque tiene tipografía, tamaño máximo, color de texto, fondo y opacidad independientes. El tamaño se reduce automáticamente si el texto no cabe. Las fuentes DejaVu requieren fonts-dejavu-core en instalaciones Linux sin Docker.

Los cambios se ven sobre el ejemplo sin publicarlos. Al solapar elementos, el agradecimiento queda encima de la tabla y la tabla encima del indicativo. Reserva el alto completo de la tabla para los cuatro contactos. Usa Vista previa para comprobar el resultado del servidor, especialmente con GIF animados (se usa el primer fotograma). Guarda para aplicar a las siguientes descargas.

## Gestión por indicativo (migración 0026)

En **Diseñar y publicar QSL**, los gestores del indicativo y los administradores generales disponen de tres opciones.

- **Estadísticas de descargas** muestra el total histórico, el reparto por formato desde la actualización y las descargas diarias de los últimos 30 días UTC. Cada PDF cuenta una vez y cada JPG cuenta por separado. Se incluyen repeticiones. No cuentan consultas ni vistas previas. Los contadores diarios no almacenan indicativos de corresponsales ni direcciones IP.
- **Duplicar diseño** aparece si gestionas otra actividad con una QSL guardada. Abre el destino, selecciona el origen y pulsa **Cargar diseño**. Se reemplaza el borrador del editor. Revisa los indicativos impresos en las imágenes antes de guardar. La copia incluye ambas caras, posiciones, estilos y agradecimiento. El enlace, la publicación, la regla de duplicados, los contadores y la personalización pública pertenecen al destino. Para descartar el borrador pulsa **Cancelar**.
- **Personalizar página pública** permite añadir un título, una descripción de hasta 1200 caracteres y un logotipo de hasta 5 MB. Prueba **Vista previa** antes de guardar. Los campos son opcionales y se muestran a cualquier visitante si se habilitan las descargas. La descripción admite saltos de línea y se representa como texto plano.

## Diseños por fecha UTC

La migración 0038 conserva la tarjeta existente como general, con su enlace y estadísticas.
En Indicativos → QSL, guarda primero las dos caras y abre **Nuevo diseño por fecha** en
el diseño que quieras copiar. Pon un nombre, indica Desde y deja Hasta vacío para un
solo día. Los dos extremos se incluyen y se reservan incluso en borrador. No pueden solaparse.

La copia comienza en privado, con contadores a cero. Personaliza sus caras y activa sus
descargas en Página pública. La general controla la apertura del enlace común y su identidad
visual. Si se retira la general, se cierra toda la página. Si se retira una especial,
los contactos de esas fechas vuelven a la general. Eliminar una especial borra su historial
de descargas, sin modificar los QSOs.

Por defecto los contactos de la fecha especial solo figuran en esa tarjeta. Marca
**Incluir también estos QSOs en la general** para que aparezcan en ambas. Cada diseño
aplica su ajuste de duplicados sobre el libro completo. Las reglas se evalúan al consultar,
también para los contactos importados antes de configurar los diseños.

Sin especiales publicadas se conserva la consulta limitada al día indicado. Con especiales
publicadas, un contacto disponible en la fecha introducida da acceso a todas las tarjetas
de ese indicativo de corresponsal en la actividad, con sus fechas, horas y reportes.
Ejemplo: con contactos el 22, 23 y 24 y una especial exclusiva del 23, la general incluye
22 y 24. En modo acumulable incluye los tres. Comprueba los dos resultados antes de difundir el enlace.

## Capas personalizadas

En Anverso o Reverso abre **Capas personalizadas** y añade texto multilínea,
imágenes, rectángulos, elipses o líneas. Las dos caras se editan por separado.
Selecciona una capa en la imagen o en la lista, arrástrala y usa los tiradores
para cambiar el tamaño y el ángulo. Alt suspende el ajuste al centro y a los bordes.
Cierra el panel para mover los bloques originales. Las capas personalizadas se dibujan
sobre estos bloques. Al frente y Al fondo cambian el orden entre las capas nuevas.

En un texto puedes combinar palabras con `{call}` (corresponsal), `{station}`
(indicativo especial) y `{total}` (contactos incluidos en esa tarjeta, sumando sus páginas).
Por ejemplo, escribe «Gracias, {call}» y revisa el resultado en Vista previa PDF.
El editor usa datos de ejemplo. Guarda antes de cambiar de diseño.

Usa PNG transparente para firmas o escudos. Se admiten JPG, PNG y GIF estático
hasta 10 MB por archivo. El navegador reduce la imagen a 1200 px por lado como máximo.
Las dos caras admiten en conjunto 32 capas adicionales y 1,8 MB de datos codificados.
El historial de deshacer y rehacer es independiente por cara y dura hasta recargar el editor.
Los datos proceden del diseño guardado al duplicarlo. El editor utiliza Fabric.js 6.9.1
distribuido localmente bajo [licencia MIT](../static/vendor/fabric-LICENSE.txt).
