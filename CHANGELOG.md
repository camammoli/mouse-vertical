# Historial de cambios

## 1.2.0 (19/12/2026)
- **Perfiles por aplicación:** el botón central y los del pulgar pueden hacer algo distinto según la ventana activa (por ejemplo, pestaña siguiente en el navegador y cambio de escritorio en el resto). Se editan desde la ventana: agregar, editar, quitar y ordenar; las aplicaciones se pueden elegir entre las ventanas abiertas.
- Los botones con perfiles los maneja el servicio, que reenvía el clic original (apretar y soltar) cuando no hay una regla propia.
- Un botón de scroll no puede tener perfiles (la ventana lo avisa).
- La ventana pasa a tener desplazamiento para pantallas chicas.
- Más pruebas automáticas (36).

## 1.1.0 (19/12/2026)
- **Acciones propias por botón:** doble y triple clic, pasos de rueda, 35 teclas y atajos listos (49 acciones en total) (edición, navegador, escritorio Cinnamon, multimedia), atajo de teclado propio y ejecución de programas o comandos.
- Servicio de fondo que ejecuta esas acciones (XTest), que arranca y se apaga solo según haga falta.
- Desplegables agrupados por tema.
- Diálogo **Acerca de…**.
- Pruebas automáticas (`tests/`), README con captura, FAQ y PENDIENTES.
- Lanzador del menú genérico (no depende del usuario).

## 1.0.0 (19/12/2026)
- Primera versión: reasignar botones, scroll con botón, velocidad, aceleración, modo zurdo, scroll natural, detectar botón, aplicar al iniciar sesión y restablecer valores de fábrica.
