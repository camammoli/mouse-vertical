# Preguntas frecuentes

**¿Funciona con mi mouse?**
Con cualquier mouse que use libinput en X11. Si tiene botones extra, el botón «Detectar un botón…» te dice qué número manda cada uno. La ventana ofrece los cinco más comunes (izquierdo, derecho, central, pulgar atrás y adelante).

**¿Funciona en Wayland?**
No. Usa `xinput` y XTest, que son de X11. En Wayland hacen falta otras herramientas (por ejemplo `evdev`/`uinput`), que no están en esta versión.

**¿Instala algo o necesita `sudo`?**
No. Solo usa programas y librerías que el sistema ya tiene (`xinput`, `libX11`, `libXtst`) y escribe en tu carpeta personal.

**¿Por qué no puedo configurar el botón de DPI?**
Casi todos los mouses lo resuelven dentro del propio mouse: cambia la sensibilidad y no avisa a la computadora. Si tu mouse sí lo avisara, «Detectar un botón…» lo mostraría.

**Reasigné un botón y no pasa nada.**
Las acciones de teclas, clics y programas necesitan el servicio de fondo. Se inicia solo al elegirlas; para que siga después de reiniciar, activá «Aplicar al iniciar sesión». Si dudás, mirá si corre: `pgrep -af "mouse.*--vigilar"`.

**¿Cuál es la diferencia entre un atajo y una secuencia de teclas?**
Un atajo es una combinación que se aprieta toda junta, como `ctrl+shift+t`. Una secuencia es una serie en orden, que puede mezclar texto y teclas: por ejemplo `usuario{Tab}{Return}` escribe «usuario», pasa al campo siguiente y aprieta Enter. Las teclas especiales van entre llaves y se pueden repetir (`{Tab 3}`) o esperar (`{pausa 500}`, en milisegundos).

**La secuencia escribió en otra ventana, o se comió letras.**
Se escribe en la ventana que tiene el foco al apretar el botón, así que asegurate de que sea la correcta. Si el programa es lento para reaccionar, agregá una pausa entre pasos, por ejemplo `{Tab}{pausa 300}texto`. Una secuencia con pausas ocupa al servicio mientras dura.

**¿Puedo guardar una contraseña en una secuencia?**
Mejor no: la configuración se guarda en un archivo de texto sin cifrar. Para claves usá un gestor como `pass`.

**¿Cómo sabe en qué aplicación estoy?**
Cuando apretás un botón que tiene perfiles, el servicio le pregunta al servidor X cuál es la ventana activa (su propiedad `_NET_ACTIVE_WINDOW`) y lee su nombre de aplicación. Solo lee ese nombre: no mira el contenido de la ventana ni lo que escribís. Para ver cómo se llama una aplicación, abrila y usá «Agregar una aplicación abierta ahora…» al editar un perfil.

**Un perfil no se activa en mi aplicación.**
Revisá el nombre: tiene que estar contenido en el nombre de la aplicación que ve el sistema (por ejemplo `brave-browser`, no «Brave»). Elegila de la lista de aplicaciones abiertas. Si hay varios perfiles que coinciden, gana el de más arriba.

**Quedé con el mouse raro, ¿cómo vuelvo atrás?**
Desde una terminal (con el teclado): `mouse-vertical --restablecer`. O el botón «Restablecer valores de fábrica» de la ventana. El izquierdo y el derecho no se pueden desactivar justamente para evitar este problema.

**¿El servicio registra lo que escribo?**
No. Para saber cuándo apretás un botón del mouse tiene que leer el flujo de eventos de entrada de X, que incluye los del teclado, pero los descarta sin guardarlos ni enviarlos a ningún lado. Podés comprobarlo leyendo `vigilar` y `Eventos` en `mouse_vertical.py`.

**No encuentro la app en el menú.**
El lanzador queda en `~/.local/share/applications/`. Un menú que ya estaba abierto a veces no se entera: recargalo (Cinnamon: Alt+F2, `r`, Enter) o cerrá y abrí sesión. Mientras tanto: `mouse-vertical`.

**El atajo que escribí dice que no existe.**
Usá los nombres de tecla de X11, con `+` entre ellas: `ctrl`, `shift`, `alt`, `super`, `Tab`, `Return`, `Left`, `Page_Up`, `F5`, `a`, `XF86AudioMute`… También entiende `enter`, `esc`, `supr`, `pgup`, `pgdn`.

**¿Cómo desinstalo?**
```
mouse-vertical --restablecer
pkill -f "mouse.*--vigilar"
rm ~/.local/bin/mouse-vertical ~/.local/share/applications/mouse-vertical.desktop ~/.config/autostart/mouse-vertical.desktop
rm -r ~/.config/mouse-vertical
```
Después podés borrar la carpeta del repositorio.
