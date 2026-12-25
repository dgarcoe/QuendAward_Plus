# QuendAward Plus v1.0.0

Primera versión estable de la edición Django para coordinar indicativos especiales.

## Para los operadores

- En Actividad, selecciona una banda y un modo en la tabla. Tu reserva se identifica en rojo y el cronómetro indica cuánto tiempo llevas operando. El cambio de posición requiere confirmación.
- Importa tu ADIF en segundo plano y revisa los contactos válidos y duplicados. El mapa distingue los locators recibidos de las posiciones estimadas por entidad DXCC.
- Usa el chat general o la sala del indicativo activo. Puedes citar mensajes, responder y consultar los avisos pendientes.

## Para los gestores

- Configura la apertura y el cierre en UTC u hora local, los miembros y las combinaciones de banda y modo permitidas.
- Consulta el libro consolidado y descarga las gráficas y el mapa en PNG o ZIP.
- Diseña las dos caras de la QSL y configura diplomas por número de QSOs o puntos. Las vistas previas usan miniaturas y los documentos finales conservan los fondos originales.

## Actualizar una instalación de Plus

Desde la raíz del repositorio, comprueba que no hay cambios locales pendientes. Conserva una copia protegida del fichero de configuración y anota la revisión instalada.

```bash
git status --short
git rev-parse HEAD
./deploy.sh backup && git switch main && ./deploy.sh update
./deploy.sh status
./deploy.sh compose exec web python manage.py migrate --check
```

El comando de actualización sigue la rama principal e instala también los cambios posteriores a esta versión. Para mantener una revisión fija, usa `./deploy.sh start` desde la revisión elegida. La copia de PostgreSQL de Plus no incluye la base de datos independiente de Authentik.

## Comprobar el despliegue

1. Accede con una cuenta de operador y otra de gestor. Verifica que solo el gestor ve el libro completo del indicativo asignado.
2. En un indicativo de prueba, reserva y libera una celda. Comprueba el cambio desde una segunda sesión y verifica que otro operador no puede liberarla.
3. Importa un ADIF de prueba. Revisa los duplicados y abre el mapa. Las posiciones estimadas por DXCC pueden estar lejos de la estación real.
4. Abre los enlaces públicos de QSL y diploma en una ventana privada. Comprueba la descarga de un contacto válido y la verificación del diploma.

## Compatibilidad

La migración desde Streamlit requiere el importador específico. Conserva los ADIF originales para volver a cargar el libro. El importador tampoco traslada el historial del chat, los enlaces de Telegram ni la configuración de DX Cluster.

Las pruebas previas se ejecutaron en un entorno local con PostgreSQL. La prueba de generación simultánea de PDF cubrió la cola y el renderizado. La capacidad del despliegue completo depende del servidor y del proxy.
