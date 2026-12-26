# Mouse vertical

> Repositorio espejado: [GitHub](https://github.com/camammoli/mouse-vertical) · [Codeberg](https://codeberg.org/camammoli/mouse-vertical). Se publica en los dos a la vez.

Configurador de mouse para **Linux con X11**, con ventana GTK3. Nació para el Sharkoon 2.4G vertical (USB `1ea7:0064`), pero sirve para cualquier mouse que maneje libinput.

![Ventana principal](docs/img/ventana.png)

Linux trae poco para configurar los botones de un mouse con botones extra. Esta app te deja asignar a cada botón una acción, ajustar la velocidad y la aceleración, y usar un botón como scroll, todo desde una ventana, con los cambios aplicados en vivo.

**No instala nada ni pide permisos especiales** (no hace falta `sudo`, ni estar en el grupo `input`).

## Qué hace
Cada botón (izquierdo, derecho, central, pulgar atrás y pulgar adelante) puede:

| Grupo | Acciones |
|---|---|
| Ratón | otro clic, atrás/adelante del navegador, quedar desactivado, o **scroll al mover el mouse** mientras lo mantenés apretado (ideal en un vertical) |
| Clics y rueda | doble clic, triple clic, un paso de rueda arriba, abajo, izquierda o derecha |
| Edición | copiar, pegar, cortar, deshacer, rehacer, seleccionar todo, buscar, guardar, Enter, Escape |
| Navegador | pestaña nueva, cerrar, reabrir, siguiente, anterior, recargar, pantalla completa, inicio, final, página arriba y abajo |
| Escritorio (Cinnamon) | cambiar de ventana, mostrar el escritorio, escritorio izquierdo y derecho, vistas de escritorios y ventanas, menú, captura |
| Multimedia | reproducir/pausa, pista siguiente y anterior, silenciar, volumen |
| Personalizado | **cualquier atajo de teclado** (`ctrl+shift+t`, `alt+Left`, `super+d`, `F5`…), **escribir un texto o una secuencia de teclas** (ver abajo) o **ejecutar un programa o comando** |

## Texto y secuencias de teclas
Un **atajo** es una combinación que se aprieta junta (`ctrl+shift+t`). Una **secuencia** es una serie en orden que puede mezclar texto y teclas, y se escribe en la ventana que tengas en primer plano cuando apretás el botón. Lo que no está entre llaves se escribe tal cual; las teclas especiales van entre llaves:

| Escribís | Pasa |
|---|---|
| `Gracias por escribir.` | teclea esa frase |
| `usuario{Tab}{Return}` | escribe «usuario», salta al campo siguiente y aprieta Enter |
| `{ctrl+a}{ctrl+c}` | selecciona todo y copia |
| `{Tab 3}{pausa 500}` | aprieta Tab tres veces y espera medio segundo |
| `{{}` y `{}}` | una llave `{` o `}` de verdad |

Escribe mayúsculas, acentos, ñ, €, @, ~ y símbolos con cualquier distribución de teclado. **No guardes contraseñas en una secuencia:** la configuración se guarda sin cifrar en `~/.config/mouse-vertical/config.json`.

## Perfiles por aplicación
Un **perfil** cambia lo que hacen el botón central y los del pulgar cuando estás en ciertas aplicaciones. Por ejemplo: en cualquier programa el pulgar cambia de escritorio, pero **en el navegador cambia de pestaña**.

- Cada perfil tiene un nombre, una lista de aplicaciones (con parte del nombre alcanza: `brave` sirve para `brave-browser`) y la acción de cada botón.
- Podés elegir las aplicaciones de una lista de las ventanas abiertas en ese momento.
- Lo que el perfil no define funciona como en la configuración general. Si varios perfiles coinciden, gana el de más arriba.
- Un botón que funciona como scroll no puede tener perfiles. El izquierdo y el derecho tampoco.

Además:
- **Velocidad** y **aceleración** (adaptativa o plana).
- **Modo zurdo** y **scroll natural**.
- **Velocidad del scroll con botón**.
- **Detectar un botón**: apretás uno y te dice cuál es, aunque lo hayas reasignado.
- Aplicar la configuración **al iniciar sesión** y cada vez que se reconecta el receptor.
- Botón **Restablecer valores de fábrica**.

El clic izquierdo y el derecho no se pueden desactivar ni usar como scroll, para que no te quedes sin clic.

## Instalación
Necesita `python3`, `python3-gi` (GTK 3) y `xinput`. En Debian/Ubuntu/Mint:

```
sudo apt install python3 python3-gi gir1.2-gtk-3.0 xinput
git clone https://github.com/camammoli/mouse-vertical.git
cd mouse-vertical
./instalar.sh
```

`instalar.sh` no usa `sudo`: crea el comando `mouse-vertical` en `~/.local/bin` y el lanzador en el menú. Si el menú no lo muestra enseguida, recargalo (en Cinnamon: Alt+F2, `r`, Enter) o abrí la app con `mouse-vertical`.

## Uso
```
mouse-vertical                 abre la ventana
mouse-vertical --aplicar       aplica la configuración guardada y termina
mouse-vertical --restablecer   deja el mouse de fábrica (por si algo sale mal)
mouse-vertical --estado        muestra los mouses y su estado actual
mouse-vertical --vigilar       servicio de fondo (lo inicia la ventana solo)
```
La configuración se guarda en `~/.config/mouse-vertical/config.json`.

## Cómo funcionan las acciones
- Las acciones del grupo **Ratón** las resuelve `xinput` (mapa de botones y propiedades de libinput).
- Las demás (teclas, clics, programas) y los botones con perfiles las ejecuta un **servicio liviano de fondo**. Cuando asignás una, el botón queda desactivado para el sistema y el servicio, que escucha los eventos del mouse con `xinput test-xi2`, lee qué aplicación tenés en primer plano (propiedad `_NET_ACTIVE_WINDOW` de X11) y manda la tecla o el clic con la extensión XTest de X11 (`libX11` y `libXtst`, ya presentes en el sistema).
- El servicio arranca solo desde la ventana y se apaga solo cuando ya no hay acciones que lo necesiten. Para que siga funcionando tras reiniciar, activá **«Aplicar al iniciar sesión»**.
- El servicio lee todo el flujo de eventos de entrada de X, pero **solo mira las pulsaciones de botón del mouse elegido**. No guarda ni registra nada del teclado: lo descarta al leerlo. El código es corto y está en `mouse_vertical.py` (`vigilar` y `Eventos`).

## Límites
- **Solo X11.** En Wayland no funciona (`xinput` y XTest no existen ahí).
- El botón de **DPI** cambia la sensibilidad dentro del mouse y no manda ningún evento: no se puede reasignar.
- La lista «Escritorio» está pensada para **Cinnamon**. En otro escritorio usá «Atajo de teclado propio…».
- Todavía no hay doble función por botón (clic corto / mantener). Ver [PENDIENTES.md](PENDIENTES.md).

## Más documentación
- [FAQ.md](FAQ.md): preguntas frecuentes y desinstalación.
- [CHANGELOG.md](CHANGELOG.md): historial de versiones.
- [PENDIENTES.md](PENDIENTES.md): ideas y cosas por hacer.
- Pruebas: `python3 tests/test_mouse_vertical.py` (no necesitan mouse y no tocan tu configuración).

## Licencia
MIT. Hecho por Carlos Mammoli (MG Digital) con ayuda de Claude (Anthropic).
