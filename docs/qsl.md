# Tarjetas QSL electrónicas

El indicativo del corresponsal aparece una vez en la cabecera QSL TO de cada tarjeta. Incluye el indicativo especial en tu imagen de fondo personalizada. El diseño predeterminado ya lo incorpora.

Tras actualizar la imagen de Plus, aplica la migración 0023 con `python manage.py migrate` dentro del servicio web. Cada actividad empieza con la publicación desactivada.

En **Gestionar indicativos especiales**, selecciona un indicativo guardado y pulsa **Diseñar y publicar QSL**. Pueden hacerlo sus gestores y los coordinadores globales. La plantilla se guarda en PostgreSQL, separada de la imagen del indicativo.

1. Elige el fondo predeterminado o sube una imagen horizontal de 1650 × 1050 px. Se ajusta sin recortar. Para GIF se usa el primer fotograma.
2. Ajusta la posición del bloque de datos. Reserva espacio para cuatro filas. Vista previa abre un ejemplo ficticio en otra pestaña sin publicar los cambios.
3. Por defecto solo se confirman contactos válidos según la regla de duplicados del libro completo. Puedes incluir los repetidos. Los cambios en las reglas afectan a futuras descargas.
4. Activa las descargas, guarda y comparte el enlace generado. Para retirarlo, desmarca la opción y guarda. La publicación es independiente de las fechas y del acceso restringido de operadores.
5. Comprueba en una ventana privada el indicativo completo (incluido /P, si procede) y el día UTC. Cada página permite descargar hasta cuatro contactos del mismo día en JPG o PDF. El contador registra respuestas de descarga, incluidas repeticiones.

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
