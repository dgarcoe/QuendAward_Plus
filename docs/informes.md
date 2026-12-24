# Mapa e informes en imágenes

En **Libro de QSOs**, aplica los filtros y abre **Mapa mundial**. Los operadores ven su parte del libro. Los gestores y administradores pueden usar todos los contactos del indicativo o filtrar por operador. Para una memoria completa, comprueba los filtros y el criterio de duplicados antes de exportar.

- Azul indica el centro del locator Maidenhead de 4, 6, 8 o 10 caracteres recibido en GRIDSQUARE.
- Amarillo indica una posición de referencia de la entidad DXCC estimada por el indicativo cuando falta un locator válido. Puede quedar lejos de la estación.
- Los QSOs sin ubicación se cuentan aparte. Los contadores de la leyenda se refieren a QSOs de toda la selección.
- El tamaño aumenta con el número de contactos. Acerca con +, arrastra para desplazarte y pulsa un punto o pasa el ratón para ver el detalle. Vista mundial restablece el encuadre.

**Gráfica actual · PNG** conserva el encuadre del mapa. **Resumen · PNG** descarga los indicadores. **Todas las imágenes · ZIP** incluye el resumen y todas las pestañas gráficas con el mapa completo. Las imágenes se generan a 2048 píxeles de ancho. El intervalo muestra el primer y último día UTC con datos. Las gráficas cuentan los registros filtrados, incluidos los duplicados si no se selecciona «Solo válidos».

En **Estadísticas**, los mismos controles exportan por separado las activaciones finalizadas. El ZIP incluye la gráfica de tiempo por operador. Revisa los indicativos antes de publicar las imágenes.

El mapa se dibuja en el navegador sin enviar QSOs a servicios cartográficos. Usa Natural Earth a escala 1:110 millones mediante world-atlas 2.0.2 y las coordenadas del mismo bigcty que el libro (coordination/cty-license.txt). El ZIP se crea con fflate 0.8.4. Las licencias de world-atlas y fflate se incluyen en static/vendor. Las gráficas Plotly del libro necesitan que se cargue la biblioteca desde su CDN.
