# Revisión de reglas y gestión de indicativos (fases 1 y 2)

Revisión del 9 de diciembre de 2026. Alcance: las funcionalidades ya migradas y completar los datos de indicativos. El repositorio original se consulta en modo de lectura; no se modifica.

## Reglas contrastadas

| Área | Comportamiento en Plus | Verificación |
|---|---|---|
| Reserva única | Una reserva activa por operador **e indicativo**, como en el original. Cambiar de banda/modo cierra la anterior y conserva su historial. | Cambio, unicidad en base de datos y concurrencia PostgreSQL. |
| Destino ocupado | Rechazo antes de cerrar la reserva anterior. Una confirmación pendiente no reserva el hueco. | Conflicto entre sesiones, cambio fallido y confirmaciones. |
| Compatibilidad | Misma matriz de 15 bandas y 6 modos que el original, cruzada con la selección por indicativo de Plus. | Combinaciones y selección válida/inválida. |
| Acceso restringido | Miembros, gestores y administradores pueden acceder; el resto no ve ni reserva en el indicativo. | Página, datos en vivo, estadísticas e imagen. |
| Edición | Gestores editan su indicativo y miembros; solo administradores crean indicativos y asignan gestores. | POST manipulado y edición fuera de ámbito rechazados. |
| Liberación ajena | **Diferencia acordada:** el original permite a gestores liberar reservas de su indicativo; en Plus solo propietario o administrador. Ser gestor o tener `is_staff` no concede ese permiso. | Matriz, confirmación, POST confirmado y servicio; revocación de rol reflejada en el sondeo. |
| Fechas | Fechas descriptivas; disponibilidad controlada por «Activo», sin calendario automático de apertura/cierre. | Se conserva el comportamiento operativo existente. |
| Desactivar banda/modo | Configuración prevista antes de comenzar la actividad. Cambiarla no libera reservas existentes ni borra historial; impide nuevas reservas. | Reserva anterior visible y liberable; revisión en vivo cambia sin ocupación nueva. |
| Estadísticas | Solo activaciones finalizadas; duración acumulada; fecha/hora de inicio UTC. Porcentajes por modo ponderados por duración. | Totales, cambio de fecha UTC, aislamiento entre indicativos y horas/minutos. |
| Baja/logout | Baja administrativa cierra reservas y conserva historial; cerrar sesión explícitamente libera las propias. | Baja, sesión invalidada y logout. |

Fuentes revisadas: `features/blocks.py`, `features/award_access.py`, `features/awards.py` y `config.py` del original; también vistas, servicios, formularios, importador y pruebas existentes de Plus. La regla de liberación de gestores se cambia por instrucción expresa del propietario del proyecto.

## Gestión completada

- Enlace a QRZ validado y mostrado en la información del indicativo.
- Alta, sustitución y retirada de imagen con vista previa y presentación adaptable al móvil.
- JPG, PNG y GIF hasta 5 MB/20 megapíxeles; límite adicional de píxeles acumulados en GIF animados. El tipo se detecta por contenido, no por el nombre recibido.
- Imagen almacenada en una relación separada en PostgreSQL, siguiendo el enfoque BLOB del original. Se consulta con sesión y permisos; no se carga el binario en cada consulta de actividad.
- Casillas con etiquetas en español para bandas/modos. Se mantiene la semántica anterior: ninguna seleccionada significa todas. Se rechazan selecciones sin ninguna combinación compatible.
- Guardado transaccional de datos, miembros e imagen; los errores del formulario conservan la imagen anterior. Edición y reserva bloquean el indicativo para no intercalar una configuración parcial con una reserva.
- Importación opcional de imagen y QRZ desde copias antiguas, con simulación y rollback íntegro. Una imagen corrupta o un QRZ inválido cancela la importación con error; no se descarta silenciosamente. No es una sincronización de instalaciones Plus en uso.

## Diferencias y trabajo pendiente fuera de estas fases

- Altas exclusivamente administrativas y contraseñas Django; no se trasladan hashes antiguos ni existe OIDC todavía.
- La baja conserva cuentas e historial. No se replica el borrado destructivo de indicativos con su historial: se pueden desactivar.
- El limitador de login del original no está migrado aún; sigue vigente la configuración en el proxy documentada en el README.
- Las fases posteriores incorporaron gallego e inglés, chat, QSO/ADIF, DX Cluster y Telegram. Sigue pendiente completar la importación histórica.
- Imágenes y descripción se renuevan al abrir/recargar la página; la actualización automática de un segundo corresponde a ocupación, permisos operativos y selección de bandas/modos.
- No se ha realizado un ensayo con la base de producción ni un despliegue en el servidor del usuario.

## Actualización

Aplicar migraciones hasta `0006` con el servicio web parado y la nueva imagen Docker construida, siguiendo la secuencia del README. Los indicativos existentes conservan datos y selecciones; inicialmente carecen de imagen/QRZ hasta que se configuren. No hay cambios en `.env`, Nginx o volúmenes. Las copias habituales de PostgreSQL incluyen las nuevas imágenes.
