#!/usr/bin/env python3
"""Mouse vertical — configurador de mouse para Linux (X11) con interfaz GTK3.

Pensado para mouses verticales como el Sharkoon 2.4G (1ea7:0064), pero sirve
para cualquier mouse que maneje libinput. Usa `xinput` para los botones y XTest
(libX11/libXtst, ya presentes) para las acciones: no instala nada ni necesita permisos. MIT.

Uso:
  mouse-vertical               abre la ventana
  mouse-vertical --aplicar     aplica la configuración guardada y termina
  mouse-vertical --vigilar     la aplica y la vuelve a aplicar si el mouse se reconecta
  mouse-vertical --restablecer vuelve el mouse a los valores de fábrica
  mouse-vertical --estado      muestra los dispositivos y su estado actual
"""
import fcntl, json, os, re, signal, subprocess, sys, time

VERSION = '1.1.0'
FECHA_VERSION = '19/12/2026'
NOMBRE = 'Mouse vertical'
WEB = 'https://github.com/camammoli/mouse-vertical'

CONF_DIR = os.path.join(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config')), 'mouse-vertical')
CONF = os.path.join(CONF_DIR, 'config.json')
AUTOSTART = os.path.join(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config')), 'autostart', 'mouse-vertical.desktop')
RUN_DIR = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
PIDFILE = os.path.join(RUN_DIR, f'mouse-vertical-{os.getuid()}.pid')

# Distancia en píxeles por paso de scroll con botón (libinput acepta de 10 a 50): paso 1 = lento, 10 = rápido.
PX_SCROLL = [50, 42, 36, 30, 25, 20, 15, 12, 11, 10]

# Botones físicos tal como los ve X11 (el 4 al 7 son la rueda y no se reasignan).
BOTONES = [
    ('1', 'Izquierdo'),
    ('3', 'Derecho'),
    ('2', 'Central (clic de la rueda)'),
    ('8', 'Pulgar: atrás'),
    ('9', 'Pulgar: adelante'),
]
# Catálogo de acciones por grupo: (id, texto). Las de «Ratón» se resuelven con xinput; el resto las ejecuta el
# servicio de fondo (motor) al apretar el botón, y por eso el botón queda «desactivado» a nivel de X.
GRUPOS = [
    ('Ratón', [
        ('pred', 'Predeterminado'),
        ('1', 'Clic izquierdo'), ('2', 'Clic central'), ('3', 'Clic derecho'),
        ('8', 'Atrás (navegador)'), ('9', 'Adelante (navegador)'),
        ('scroll', 'Scroll al mover el mouse (mantenerlo apretado)'),
        ('0', 'Desactivado'),
    ]),
    ('Clics y rueda', [
        ('clic:2', 'Doble clic'), ('clic:3', 'Triple clic'),
        ('sc:up', 'Rueda: un paso arriba'), ('sc:down', 'Rueda: un paso abajo'),
        ('sc:left', 'Rueda: un paso a la izquierda'), ('sc:right', 'Rueda: un paso a la derecha'),
    ]),
    ('Edición', [
        ('tecla:ctrl+c', 'Copiar'), ('tecla:ctrl+v', 'Pegar'), ('tecla:ctrl+x', 'Cortar'),
        ('tecla:ctrl+z', 'Deshacer'), ('tecla:ctrl+shift+z', 'Rehacer'),
        ('tecla:ctrl+a', 'Seleccionar todo'), ('tecla:ctrl+f', 'Buscar'), ('tecla:ctrl+s', 'Guardar'),
        ('tecla:Return', 'Enter'), ('tecla:Escape', 'Escape'),
    ]),
    ('Navegador y páginas', [
        ('tecla:ctrl+t', 'Pestaña nueva'), ('tecla:ctrl+w', 'Cerrar pestaña'), ('tecla:ctrl+shift+t', 'Reabrir pestaña cerrada'),
        ('tecla:ctrl+Tab', 'Pestaña siguiente'), ('tecla:ctrl+shift+Tab', 'Pestaña anterior'),
        ('tecla:F5', 'Recargar'), ('tecla:F11', 'Pantalla completa'),
        ('tecla:Home', 'Inicio de la página'), ('tecla:End', 'Final de la página'),
        ('tecla:Page_Up', 'Página arriba'), ('tecla:Page_Down', 'Página abajo'),
    ]),
    ('Escritorio (Cinnamon)', [
        ('tecla:alt+Tab', 'Cambiar de ventana'), ('tecla:super+d', 'Mostrar el escritorio'),
        ('tecla:ctrl+alt+Left', 'Escritorio de la izquierda'), ('tecla:ctrl+alt+Right', 'Escritorio de la derecha'),
        ('tecla:ctrl+alt+Up', 'Vista de escritorios'), ('tecla:ctrl+alt+Down', 'Vista de ventanas'),
        ('tecla:Super_L', 'Abrir el menú'), ('tecla:Print', 'Captura de pantalla'),
    ]),
    ('Multimedia', [
        ('tecla:XF86AudioPlay', 'Reproducir / pausa'), ('tecla:XF86AudioNext', 'Pista siguiente'), ('tecla:XF86AudioPrev', 'Pista anterior'),
        ('tecla:XF86AudioMute', 'Silenciar'), ('tecla:XF86AudioRaiseVolume', 'Subir volumen'), ('tecla:XF86AudioLowerVolume', 'Bajar volumen'),
    ]),
    ('Personalizado', [
        ('@tecla', 'Atajo de teclado propio…'), ('@prog', 'Ejecutar un programa o comando…'),
    ]),
]
ACCIONES = [a for _, l in GRUPOS for a in l if not a[0].startswith('@')]
TEXTO = dict(ACCIONES)
# Izquierdo y derecho no pueden desactivarse ni usarse de scroll, para no quedarte sin clic.
SOLO_CLIC = {'pred', '1', '2', '3', '8', '9'}
XINPUT = {a for a, _ in GRUPOS[0][1]}          # acciones que resuelve xinput (el resto, el motor)


def es_motor(a):
    """True si la acción la ejecuta el servicio de fondo y no xinput."""
    return a not in XINPUT


def valida_accion(a):
    return a in TEXTO or (a.startswith('tecla:') and len(a) > 6) or (a.startswith('prog:') and len(a) > 5)


def etiqueta(a):
    if a in TEXTO: return TEXTO[a]
    if a.startswith('tecla:'): return 'Atajo: ' + a[6:]
    if a.startswith('prog:'): return 'Programa: ' + a[5:]
    return a


DEFECTO = {
    'dispositivo': '',            # nombre del mouse; vacío = el primero que parezca un mouse
    'botones': {b: 'pred' for b, _ in BOTONES},
    'velocidad': 0.0,             # -1.0 a 1.0 (libinput)
    'perfil': 'adaptativo',       # adaptativo | plano
    'zurdo': False,
    'natural': False,
    'veloc_scroll': 7,            # 1 (lento) a 10 (rápido); 7 = 15 px, el valor de libinput
    'inicio': False,              # aplicar al iniciar sesión
}


# ───────────────────────── xinput ─────────────────────────
def xin(*args, timeout=5):
    try:
        r = subprocess.run(['xinput', *map(str, args)], capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr.strip()
    except FileNotFoundError:
        return 127, '', 'No está instalado xinput (paquete xinput).'
    except subprocess.TimeoutExpired:
        return 124, '', 'xinput tardó demasiado.'


def dispositivos():
    """Lista [(id, nombre)] de los punteros físicos que libinput maneja (mouses, no teclados)."""
    rc, out, _ = xin('list')
    res = []
    for linea in out.splitlines():
        m = re.search(r'↳\s*(.+?)\s+id=(\d+)\s+\[slave\s+pointer', linea)
        if not m or 'XTEST' in m.group(1):
            continue
        i = int(m.group(2))
        _, props, _ = xin('list-props', i)
        if 'libinput Accel Speed' in props and 'Button Scrolling Button' in props:
            res.append((i, m.group(1)))
    return res


def elegir_nombre(cfg):
    ds = dispositivos()
    if cfg.get('dispositivo') and any(n == cfg['dispositivo'] for _, n in ds):
        return cfg['dispositivo']
    for _, n in ds:
        if 'mouse' in n.lower():
            return n
    return ds[0][1] if ds else ''


def ids_de(nombre):
    return [i for i, n in dispositivos() if n == nombre]


def estado(i):
    """Lee el estado actual de un dispositivo (para --estado y para las pruebas)."""
    _, props, _ = xin('list-props', i)
    def v(clave):
        m = re.search(re.escape(clave) + r' \(\d+\):\s*(.*)', props)
        return m.group(1).strip() if m else None
    _, mapa, _ = xin('get-button-map', i)
    return {'velocidad': v('libinput Accel Speed'), 'perfil': v('libinput Accel Profile Enabled'),
            'natural': v('libinput Natural Scrolling Enabled'), 'zurdo': v('libinput Left Handed Enabled'),
            'metodo_scroll': v('libinput Scroll Method Enabled'), 'boton_scroll': v('libinput Button Scrolling Button'),
            'px_scroll': v('libinput Scrolling Pixel Distance'), 'mapa': mapa.split()}


# ───────────────────────── configuración ─────────────────────────
def cargar():
    cfg = json.loads(json.dumps(DEFECTO))
    try:
        with open(CONF, encoding='utf-8') as f:
            g = json.load(f)
        for k in cfg:
            if k == 'botones' and isinstance(g.get(k), dict):
                for b in cfg['botones']:
                    if isinstance(g[k].get(b), str) and valida_accion(g[k][b]):
                        cfg['botones'][b] = g[k][b]
            elif k in g and type(g[k]) == type(cfg[k]):
                cfg[k] = g[k]
    except (OSError, ValueError):
        pass
    return cfg


def guardar(cfg):
    os.makedirs(CONF_DIR, exist_ok=True)
    tmp = CONF + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONF)


def boton_scroll(cfg):
    for b, a in cfg['botones'].items():
        if a == 'scroll':
            return int(b)
    return 0


def validar(cfg):
    """Devuelve '' si la configuración es segura o el motivo por el que no lo es."""
    for b in ('1', '3'):
        if cfg['botones'].get(b) not in SOLO_CLIC:
            return 'El clic izquierdo y el derecho no se pueden desactivar ni usar como scroll.'
    salidas = {b if a == 'pred' else a for b, a in cfg['botones'].items() if a != 'scroll'}
    if not ({'1', '3'} & salidas):
        return 'Tiene que quedar al menos un botón que haga clic izquierdo o derecho.'
    return ''


def aplicar(cfg, nombre=None):
    """Aplica cfg al mouse. Devuelve lista de avisos (vacía si todo salió bien)."""
    avisos = []
    nombre = nombre or elegir_nombre(cfg)
    ids = ids_de(nombre) if nombre else []
    if not ids:
        return ['No encuentro el mouse conectado.']
    sb = boton_scroll(cfg)
    for i in ids:
        _, mapa, _ = xin('get-button-map', i)
        n = len(mapa.split()) or 12
        nuevo = list(range(1, n + 1))
        for b, a in cfg['botones'].items():
            b = int(b)
            if a in ('pred', 'scroll') or b > n: continue
            nuevo[b - 1] = 0 if es_motor(a) else int(a)
        rc, _, err = xin('set-button-map', i, *nuevo)
        if rc: avisos.append('Botones: ' + (err or 'no se pudo aplicar.'))
        props = [
            ('libinput Accel Speed', [f'{max(-1.0, min(1.0, cfg["velocidad"])):.3f}']),
            ('libinput Accel Profile Enabled', ['0', '1'] if cfg['perfil'] == 'plano' else ['1', '0']),
            ('libinput Left Handed Enabled', ['1' if cfg['zurdo'] else '0']),
            ('libinput Natural Scrolling Enabled', ['1' if cfg['natural'] else '0']),
            ('libinput Scroll Method Enabled', ['0', '0', '1'] if sb else ['0', '0', '0']),
        ]
        props.append(('libinput Button Scrolling Button', [str(sb or 2)]))
        props.append(('libinput Scrolling Pixel Distance', [str(PX_SCROLL[max(1, min(10, cfg['veloc_scroll'])) - 1] if sb else 15)]))
        for p, vals in props:
            rc, _, err = xin('set-prop', i, p, *vals)
            if rc: avisos.append(f'{p}: {err or "no se pudo aplicar."}')
    return avisos


def restablecer(nombre=None):
    cfg = json.loads(json.dumps(DEFECTO))
    cfg['dispositivo'] = nombre or ''
    return cfg


# ───────────────────────── envío de teclas y clics (XTest, sin instalar nada) ─────────────────────────
ALIAS = {'ctrl': 'Control_L', 'control': 'Control_L', 'shift': 'Shift_L', 'mayus': 'Shift_L', 'alt': 'Alt_L',
         'altgr': 'ISO_Level3_Shift', 'super': 'Super_L', 'win': 'Super_L', 'enter': 'Return', 'intro': 'Return',
         'esc': 'Escape', 'del': 'Delete', 'supr': 'Delete', 'ins': 'Insert', 'pgup': 'Page_Up', 'pgdn': 'Page_Down',
         'repag': 'Page_Up', 'avpag': 'Page_Down', 'space': 'space', 'espacio': 'space', 'backspace': 'BackSpace',
         'tab': 'Tab', 'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right', 'home': 'Home', 'end': 'End',
         'arriba': 'Up', 'abajo': 'Down', 'izquierda': 'Left', 'derecha': 'Right', 'print': 'Print'}


class Teclado:
    """Manda teclas y clics al servidor X con la extensión XTest (libX11 + libXtst, ya presentes en el sistema)."""
    def __init__(self):
        import ctypes, ctypes.util
        self.c = ctypes
        self.x = ctypes.CDLL(ctypes.util.find_library('X11')); self.t = ctypes.CDLL(ctypes.util.find_library('Xtst'))
        self.x.XOpenDisplay.restype = ctypes.c_void_p; self.x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x.XStringToKeysym.restype = ctypes.c_ulong; self.x.XStringToKeysym.argtypes = [ctypes.c_char_p]
        self.x.XKeysymToKeycode.restype = ctypes.c_ubyte; self.x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x.XFlush.argtypes = [ctypes.c_void_p]
        self.t.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.t.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.d = self.x.XOpenDisplay(None)
        if not self.d: raise OSError('No pude conectarme al servidor gráfico (X11).')

    def codigos(self, combo):
        """'ctrl+shift+t' → [keycodes] (modificadores primero). ValueError con un mensaje claro si algo no existe."""
        partes = [p.strip() for p in combo.split('+') if p.strip()]
        if not partes: raise ValueError('Escribí al menos una tecla.')
        res = []
        for p in partes:
            nombre = ALIAS.get(p.lower(), p)
            ks = self.x.XStringToKeysym(nombre.encode()) or (self.x.XStringToKeysym(p.lower().encode()) if len(p) > 1 else 0)
            kc = self.x.XKeysymToKeycode(self.d, ks) if ks else 0
            if not kc: raise ValueError(f'No conozco la tecla «{p}» (o no existe en tu teclado). Ejemplos: ctrl, shift, alt, super, Tab, F5, Left, Page_Up, a, 5.')
            res.append(kc)
        return res

    def tecla(self, combo):
        kcs = self.codigos(combo)
        for k in kcs: self.t.XTestFakeKeyEvent(self.d, k, 1, 0)
        for k in reversed(kcs): self.t.XTestFakeKeyEvent(self.d, k, 0, 0)
        self.x.XFlush(self.d)

    def clic(self, boton, veces=1):
        for i in range(veces):
            self.t.XTestFakeButtonEvent(self.d, boton, 1, 0); self.t.XTestFakeButtonEvent(self.d, boton, 0, 0)
            self.x.XFlush(self.d)
            if i < veces - 1: time.sleep(0.04)


_teclado = None
def teclado():
    global _teclado
    if _teclado is None: _teclado = Teclado()
    return _teclado


def ejecutar(accion):
    """Ejecuta una acción del motor. Devuelve '' si salió bien o el motivo del fallo."""
    try:
        if accion.startswith('tecla:'): teclado().tecla(accion[6:])
        elif accion.startswith('clic:'): teclado().clic(1, int(accion[5:]))
        elif accion.startswith('sc:'): teclado().clic({'up': 4, 'down': 5, 'left': 6, 'right': 7}[accion[3:]])
        elif accion.startswith('prog:'):
            subprocess.Popen(['sh', '-c', accion[5:]], start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else: return 'Acción desconocida.'
    except (ValueError, OSError, KeyError) as e:
        return str(e)
    return ''


# ───────────────────────── motor (servicio de fondo) ─────────────────────────
def hay_motor(cfg):
    return any(es_motor(a) for a in cfg['botones'].values())


def motor_necesario(cfg):
    return cfg['inicio'] or hay_motor(cfg)


def pid_vigia():
    try:
        pid = int(open(PIDFILE).read().strip())
        os.kill(pid, 0)
        if 'mouse' in open(f'/proc/{pid}/cmdline').read():
            return pid
    except (OSError, ValueError):
        pass
    return 0


def lanzar_motor():
    if not pid_vigia():
        subprocess.Popen([sys.executable, os.path.abspath(__file__), '--vigilar'], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def parar_motor():
    p = pid_vigia()
    if p:
        try: os.kill(p, signal.SIGTERM)
        except OSError: pass


def instalar_inicio(activo, cfg=None):
    if activo:
        os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
        with open(AUTOSTART, 'w', encoding='utf-8') as f:
            f.write('[Desktop Entry]\nType=Application\nName=Mouse vertical (aplicar configuración)\n'
                    f'Exec={sys.executable} {os.path.abspath(__file__)} --vigilar\n'
                    'X-GNOME-Autostart-enabled=true\nNoDisplay=true\n')
        lanzar_motor()
    else:
        try: os.remove(AUTOSTART)
        except OSError: pass
        if not (cfg and hay_motor(cfg)): parar_motor()


class Eventos:
    """Convierte la salida de `xinput test-xi2 --root` en pulsaciones de botón del mouse elegido.
    X manda cada evento crudo dos veces (por el mouse y por el puntero maestro): se descarta el repetido."""
    def __init__(self):
        self.tipo = ''; self.dev = False; self.hora = ''; self.ids = set(); self.ultimo = None

    def linea(self, t):
        t = t.strip()
        if t.startswith('EVENT'):
            self.tipo = 'press' if '(RawButtonPress)' in t else ''; self.dev = False; self.hora = ''
        elif self.tipo and t.startswith('device:'):
            self.dev = bool(self.ids & set(re.findall(r'\d+', t)))
        elif self.tipo and t.startswith('time:'):
            self.hora = t.split()[1]
        elif self.tipo and t.startswith('detail:') and self.dev:
            n = int(t.split()[1]); marca = (n, self.hora); self.tipo = ''
            if marca != self.ultimo:
                self.ultimo = marca
                return n
        return None


def vigilar():
    """Servicio de fondo: reaplica la configuración si el mouse se reconecta y ejecuta las acciones de los botones."""
    import select
    lock = open(PIDFILE + '.lock', 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return  # ya hay uno corriendo
    with open(PIDFILE, 'w') as f: f.write(str(os.getpid()))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    cfg = cargar(); mt = 0; visto = None; ev = Eventos(); proc = None; buf = b''; prox = 0
    try:
        while True:
            ahora = time.time()
            if ahora >= prox:
                prox = ahora + 3
                try: m = os.path.getmtime(CONF)
                except OSError: m = 0
                if m != mt: mt = m; cfg = cargar()
                if not motor_necesario(cfg): return
                nombre = elegir_nombre(cfg); ids = tuple(ids_de(nombre)) if nombre else ()
                ev.ids = {str(i) for i in ids}
                if ids and (ids != visto) and not validar(cfg): aplicar(cfg, nombre)
                visto = ids
                if proc is None or proc.poll() is not None:
                    if proc is not None: return  # se cerró la sesión gráfica
                    proc = subprocess.Popen(['xinput', 'test-xi2', '--root'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if proc is None: time.sleep(1); continue
            r, _, _ = select.select([proc.stdout], [], [], 1.0)
            if not r: continue
            datos = os.read(proc.stdout.fileno(), 65536)
            if not datos: return
            buf += datos
            *lineas, buf = buf.split(b'\n')
            for l in lineas:
                n = ev.linea(l.decode('utf-8', 'replace'))
                if n is not None:
                    a = cfg['botones'].get(str(n))
                    if a and es_motor(a): ejecutar(a)
    finally:
        if proc and proc.poll() is None: proc.terminate()


# ───────────────────────── ventana ─────────────────────────
def ventana():
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk, GLib

    class Ventana(Gtk.Window):
        def __init__(self):
            super().__init__(title=NOMBRE)
            self.set_default_size(600, -1); self.set_border_width(12)
            self.cfg = cargar(); self.bloq = True
            self.proc = None; self.watch = None; self.fin_detectar = None
            caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10); self.add(caja)

            # Dispositivo
            f = Gtk.Box(spacing=8)
            f.pack_start(Gtk.Label(label='Mouse:', xalign=0), False, False, 0)
            self.cbdev = Gtk.ComboBoxText(); self.cbdev.connect('changed', self.al_cambiar_dev)
            f.pack_start(self.cbdev, True, True, 0)
            b = Gtk.Button(label='Buscar de nuevo'); b.connect('clicked', lambda *_: self.llenar_dev()); f.pack_start(b, False, False, 0)
            caja.pack_start(f, False, False, 0)
            self.lblaviso = Gtk.Label(xalign=0); self.lblaviso.set_line_wrap(True); caja.pack_start(self.lblaviso, False, False, 0)

            # Botones
            fr = Gtk.Frame(label=' Botones '); g = Gtk.Grid(column_spacing=10, row_spacing=6, margin=10); fr.add(g)
            self.cbs = {}; self.etq = {}
            for r, (b, nom) in enumerate(BOTONES):
                l = Gtk.Label(xalign=0); l.set_text(nom); l.set_size_request(190, -1); self.etq[b] = l
                cb = self.hacer_combo(b)
                cb.connect('changed', self.al_cambiar_boton, b); self.cbs[b] = cb
                g.attach(l, 0, r, 1, 1); g.attach(cb, 1, r, 1, 1); cb.set_hexpand(True)
            self.btn_det = Gtk.Button(label='Detectar un botón…'); self.btn_det.connect('clicked', self.detectar)
            g.attach(self.btn_det, 0, len(BOTONES), 1, 1)
            self.lbldet = Gtk.Label(xalign=0, label='Apretá un botón del mouse y te digo cuál es.'); self.lbldet.set_line_wrap(True)
            g.attach(self.lbldet, 1, len(BOTONES), 1, 1)
            nota = Gtk.Label(xalign=0); nota.set_line_wrap(True)
            nota.set_markup('<small>El botón de <b>DPI</b> cambia la sensibilidad dentro del mouse y no avisa a la computadora: no se puede reasignar. La rueda gira normalmente.</small>')
            g.attach(nota, 0, len(BOTONES) + 1, 2, 1)
            caja.pack_start(fr, False, False, 0)

            # Puntero
            fr = Gtk.Frame(label=' Puntero '); g = Gtk.Grid(column_spacing=10, row_spacing=6, margin=10); fr.add(g)
            g.attach(Gtk.Label(label='Velocidad', xalign=0), 0, 0, 1, 1)
            self.esc_vel = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1.0, 1.0, 0.05); self.esc_vel.set_hexpand(True)
            self.esc_vel.add_mark(0.0, Gtk.PositionType.BOTTOM, 'normal'); self.esc_vel.connect('value-changed', self.al_cambiar_vel)
            g.attach(self.esc_vel, 1, 0, 1, 1)
            g.attach(Gtk.Label(label='Aceleración', xalign=0), 0, 1, 1, 1)
            self.cbperfil = Gtk.ComboBoxText(); self.cbperfil.append('adaptativo', 'Adaptativa (rápido si lo movés rápido)'); self.cbperfil.append('plano', 'Plana (siempre igual, sin aceleración)')
            self.cbperfil.connect('changed', self.al_cambiar_perfil); g.attach(self.cbperfil, 1, 1, 1, 1)
            self.chk_zurdo = Gtk.CheckButton(label='Modo zurdo (intercambia izquierdo y derecho)'); self.chk_zurdo.connect('toggled', self.al_cambiar_zurdo)
            g.attach(self.chk_zurdo, 0, 2, 2, 1)
            caja.pack_start(fr, False, False, 0)

            # Scroll
            fr = Gtk.Frame(label=' Scroll '); g = Gtk.Grid(column_spacing=10, row_spacing=6, margin=10); fr.add(g)
            self.chk_nat = Gtk.CheckButton(label='Scroll natural (la rueda se invierte)'); self.chk_nat.connect('toggled', self.al_cambiar_nat)
            g.attach(self.chk_nat, 0, 0, 2, 1)
            self.lblvs = Gtk.Label(label='Velocidad del scroll con botón', xalign=0); g.attach(self.lblvs, 0, 1, 1, 1)
            self.esc_vs = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 10, 1); self.esc_vs.set_digits(0); self.esc_vs.set_hexpand(True)
            self.esc_vs.connect('value-changed', self.al_cambiar_vs); g.attach(self.esc_vs, 1, 1, 1, 1)
            caja.pack_start(fr, False, False, 0)

            # Sesión
            self.chk_ini = Gtk.CheckButton(label='Aplicar esta configuración al iniciar sesión y al reconectar el receptor')
            self.chk_ini.connect('toggled', self.al_cambiar_ini); caja.pack_start(self.chk_ini, False, False, 0)
            self.lblsrv = Gtk.Label(xalign=0); self.lblsrv.set_line_wrap(True); caja.pack_start(self.lblsrv, False, False, 0)

            pie = Gtk.Box(spacing=8)
            b = Gtk.Button(label='Restablecer valores de fábrica'); b.connect('clicked', self.al_restablecer); pie.pack_start(b, False, False, 0)
            b = Gtk.Button(label='Cerrar'); b.connect('clicked', lambda *_: self.destroy()); pie.pack_end(b, False, False, 0)
            b = Gtk.Button(label='Acerca de…'); b.connect('clicked', self.acerca); pie.pack_end(b, False, False, 0)
            caja.pack_start(pie, False, False, 0)
            self.connect('destroy', self.al_cerrar)
            self.llenar_dev(); self.bloq = False
            self.refrescar_vs()

        # —— desplegables de acciones (agrupados; los títulos de grupo no se pueden elegir)
        def hacer_combo(self, b):
            st = Gtk.ListStore(str, str, bool)
            for titulo, items in GRUPOS:
                if b in ('1', '3'):
                    items = [(k, t) for k, t in items if k in SOLO_CLIC]
                    if not items: continue
                st.append(['', titulo, False])
                for k, t in items: st.append([k, t, True])
            cb = Gtk.ComboBox(model=st); cb.set_id_column(0); cb.set_hexpand(True)
            r = Gtk.CellRendererText(); cb.pack_start(r, True)
            def datos(_c, cell, model, it, _d):
                tit = not model[it][2]
                esc = GLib.markup_escape_text(model[it][1])
                cell.set_property('markup', f'<b><small>{esc.upper()}</small></b>' if tit else '    ' + esc)
                cell.set_property('sensitive', not tit)
            cb.set_cell_data_func(r, datos, None)
            return cb

        def asegurar_fila(self, b, accion):
            """Si la acción es un atajo/programa propio y no está en la lista, la agrega justo arriba de «Personalizado»."""
            cb = self.cbs[b]; st = cb.get_model()
            if any(r[0] == accion for r in st): return
            # reemplaza una fila propia anterior del mismo tipo
            tipo = accion.split(':')[0] + ':'
            for r in list(st):
                if r[0].startswith(tipo) and r[0] not in TEXTO: st.remove(r.iter)
            pos = next(i for i, r in enumerate(st) if r[0] == '@tecla')
            st.insert(pos, [accion, etiqueta(accion), True])

        def fijar(self, b, accion):
            self.bloq = True
            if not (b in ('1', '3') and accion not in SOLO_CLIC):
                if accion not in TEXTO: self.asegurar_fila(b, accion)
                self.cbs[b].set_active_id(accion)
            self.bloq = False

        def pedir_texto(self, titulo, explica, previo, valida=None):
            d = Gtk.Dialog(title=titulo, transient_for=self, modal=True)
            d.add_button('Cancelar', Gtk.ResponseType.CANCEL); d.add_button('Aceptar', Gtk.ResponseType.OK)
            d.set_default_response(Gtk.ResponseType.OK)
            c = d.get_content_area(); c.set_spacing(8); c.set_border_width(12)
            l = Gtk.Label(xalign=0); l.set_markup(explica); l.set_line_wrap(True); c.pack_start(l, False, False, 0)
            e = Gtk.Entry(); e.set_text(previo); e.set_activates_default(True); e.set_width_chars(44); c.pack_start(e, False, False, 0)
            er = Gtk.Label(xalign=0); er.set_line_wrap(True); c.pack_start(er, False, False, 0)
            d.show_all(); e.grab_focus()
            while True:
                if d.run() != Gtk.ResponseType.OK: d.destroy(); return None
                t = e.get_text().strip()
                m = valida(t) if (valida and t) else ('' if t else 'No escribiste nada.')
                if not m: d.destroy(); return t
                er.set_markup('<span foreground="#b00020">' + GLib.markup_escape_text(m) + '</span>')

        def valida_atajo(self, t):
            try: teclado().codigos(t); return ''
            except (ValueError, OSError) as e: return str(e)

        def servicio(self):
            if hay_motor(self.cfg) or self.cfg['inicio']:
                lanzar_motor(); sirve = True
            else: sirve = False
            if hay_motor(self.cfg):
                self.lblsrv.set_markup('<small>Las acciones de teclas, clics y programas las ejecuta un servicio liviano de fondo, ya iniciado.'
                                       + ('' if self.cfg['inicio'] else ' <b>Para que sigan funcionando después de reiniciar, activá «Aplicar al iniciar sesión».</b>') + '</small>')
            else: self.lblsrv.set_text('')

        # —— estado ↔ controles
        def avisar(self, txt, error=False):
            self.lblaviso.set_markup(f'<span foreground="{"#b00020" if error else "#555"}">{GLib.markup_escape_text(txt)}</span>')

        def llenar_dev(self):
            self.bloq = True
            ds = dispositivos(); self.cbdev.remove_all()
            for _, n in ds: self.cbdev.append(n, n)
            nombre = elegir_nombre(self.cfg)
            if nombre: self.cbdev.set_active_id(nombre)
            self.bloq = False
            if not ds: self.avisar('No encuentro ningún mouse. Conectalo y tocá «Buscar de nuevo».', True)
            else: self.avisar('')
            self.cfg['dispositivo'] = nombre
            self.poner_controles()

        def poner_controles(self):
            self.bloq = True
            self.bloq = False
            for b in self.cbs: self.fijar(b, self.cfg['botones'][b])
            self.bloq = True
            self.esc_vel.set_value(self.cfg['velocidad']); self.cbperfil.set_active_id(self.cfg['perfil'])
            self.chk_zurdo.set_active(self.cfg['zurdo']); self.chk_nat.set_active(self.cfg['natural'])
            self.esc_vs.set_value(self.cfg['veloc_scroll']); self.chk_ini.set_active(self.cfg['inicio'])
            self.bloq = False; self.refrescar_vs(); self.servicio()

        def refrescar_vs(self):
            hay = boton_scroll(self.cfg) > 0
            self.esc_vs.set_sensitive(hay); self.lblvs.set_sensitive(hay)

        def cambio(self):
            """Valida, aplica en vivo y guarda. Devuelve False (y avisa) si la configuración no es segura."""
            m = validar(self.cfg)
            if m: self.avisar(m, True); return False
            av = aplicar(self.cfg)
            self.avisar('; '.join(av), True) if av else self.avisar('')
            guardar(self.cfg)
            return True

        # —— eventos
        def al_cambiar_dev(self, cb):
            if self.bloq: return
            self.cfg['dispositivo'] = cb.get_active_text() or ''; self.cambio()

        def al_cambiar_boton(self, cb, b):
            if self.bloq: return
            nuevo = cb.get_active_id()
            previo = self.cfg['botones'][b]
            if nuevo in (None, ''): return
            if nuevo == '@tecla':
                t = self.pedir_texto('Atajo de teclado',
                    'Escribí el atajo con «+» entre las teclas.\nEjemplos: <b>ctrl+shift+t</b>, <b>alt+Left</b>, <b>super+d</b>, <b>F5</b>, <b>XF86AudioMute</b>',
                    previo[6:] if previo.startswith('tecla:') else '', self.valida_atajo)
                if t is None: self.fijar(b, previo); return
                nuevo = 'tecla:' + t
            elif nuevo == '@prog':
                t = self.pedir_texto('Ejecutar un programa',
                    'Escribí el comando tal como lo pondrías en una terminal.\nEjemplos: <b>firefox</b>, <b>gnome-terminal</b>, <b>~/Scripts/mi_script.sh</b>',
                    previo[5:] if previo.startswith('prog:') else '')
                if t is None: self.fijar(b, previo); return
                nuevo = 'prog:' + t
            self.cfg['botones'][b] = nuevo
            if nuevo == 'scroll':   # un solo botón de scroll a la vez
                for o in self.cfg['botones']:
                    if o != b and self.cfg['botones'][o] == 'scroll':
                        self.cfg['botones'][o] = 'pred'; self.fijar(o, 'pred')
            if not self.cambio():
                self.cfg['botones'][b] = previo; self.fijar(b, previo)
                return
            self.fijar(b, nuevo); self.refrescar_vs(); self.servicio()

        def al_cambiar_vel(self, e):
            if self.bloq: return
            self.cfg['velocidad'] = round(e.get_value(), 2); self.cambio()

        def al_cambiar_perfil(self, cb):
            if self.bloq: return
            self.cfg['perfil'] = cb.get_active_id() or 'adaptativo'; self.cambio()

        def al_cambiar_zurdo(self, c):
            if self.bloq: return
            self.cfg['zurdo'] = c.get_active(); self.cambio()

        def al_cambiar_nat(self, c):
            if self.bloq: return
            self.cfg['natural'] = c.get_active(); self.cambio()

        def al_cambiar_vs(self, e):
            if self.bloq: return
            self.cfg['veloc_scroll'] = int(e.get_value()); self.cambio()

        def al_cambiar_ini(self, c):
            if self.bloq: return
            self.cfg['inicio'] = c.get_active(); guardar(self.cfg); instalar_inicio(self.cfg['inicio'], self.cfg); self.servicio()

        def al_restablecer(self, *_):
            d = Gtk.MessageDialog(transient_for=self, text='¿Restablecer el mouse?', message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.YES_NO)
            d.format_secondary_text('Todos los botones vuelven a su función original y la velocidad, aceleración y scroll a los valores de fábrica de libinput.')
            r = d.run(); d.destroy()
            if r != Gtk.ResponseType.YES: return
            inicio = self.cfg['inicio']
            self.cfg = restablecer(self.cfg['dispositivo']); self.cfg['inicio'] = inicio
            self.poner_controles(); self.cambio()

        def acerca(self, *_):
            rc, out, _e = xin('--version')
            vx = (out or _e).strip().splitlines()[0] if (out or _e).strip() else 'xinput'
            ds = ', '.join(n for _i, n in dispositivos()) or 'ninguno'
            d = Gtk.AboutDialog(transient_for=self, modal=True)
            d.set_program_name(NOMBRE); d.set_version(f'{VERSION} ({FECHA_VERSION})')
            d.set_comments('Configurador de mouse para Linux (X11), pensado para mouses verticales: botones con acciones propias '
                           '(teclas, atajos, programas, clics), velocidad, aceleración y scroll con botón. '
                           'Usa xinput y XTest: no instala nada ni pide permisos especiales.\n\n'
                           f'Mouse en uso: {self.cfg["dispositivo"] or "ninguno"}\nMouses detectados: {ds}\n{vx}\n'
                           f'Python {sys.version.split()[0]} · GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}\n'
                           f'Configuración guardada en: {CONF}')
            d.set_authors(['Carlos Mammoli (idea, pedidos y pruebas)', 'Hecho con Claude (Anthropic)'])
            d.set_copyright('© 2026 Carlos Mammoli — MG Digital'); d.set_license_type(Gtk.License.MIT_X11)
            d.set_website(WEB); d.set_website_label(WEB.replace('https://', ''))
            d.set_logo_icon_name('input-mouse')
            d.run(); d.destroy()

        # —— detectar botón (usa los eventos crudos: muestra el botón físico aunque lo hayas reasignado)
        def detectar(self, *_):
            self.parar_detectar()
            ids = ids_de(self.cfg['dispositivo'])
            if not ids: self.lbldet.set_text('No encuentro el mouse.'); return
            self.ids_det = {str(i) for i in ids}; self.modo = ''
            self.proc = subprocess.Popen(['xinput', 'test-xi2', '--root'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
            self.watch = GLib.io_add_watch(self.proc.stdout, GLib.IO_IN | GLib.IO_HUP, self.leer)
            self.lbldet.set_markup('<b>Apretá ahora el botón…</b> (8 segundos)')
            self.fin_detectar = GLib.timeout_add_seconds(8, self.fin_det)

        def leer(self, fd, cond):
            linea = fd.readline()
            if not linea: self.parar_detectar(); return False
            t = linea.strip()
            if t.startswith('EVENT'): self.modo = 'press' if '(RawButtonPress)' in t else ''; self.dev_ok = False
            elif self.modo == 'press' and t.startswith('device:'):
                self.dev_ok = bool(self.ids_det & set(re.findall(r'\d+', t)))
            elif self.modo == 'press' and t.startswith('detail:') and getattr(self, 'dev_ok', False):
                self.mostrar_boton(int(t.split()[1]))
            return True

        def mostrar_boton(self, n):
            nom = dict(BOTONES).get(str(n))
            if n in (4, 5): nom = 'Rueda (girar)'
            elif n in (6, 7): nom = 'Rueda (inclinar)'
            self.lbldet.set_markup(f'Botón <b>{n}</b>: {GLib.markup_escape_text(nom or "sin configuración en esta versión")}')
            if str(n) in self.etq:
                self.etq[str(n)].set_markup('<b>' + GLib.markup_escape_text(dict(BOTONES)[str(n)]) + '</b>')
                GLib.timeout_add(1500, lambda: self.etq[str(n)].set_text(dict(BOTONES)[str(n)]) or False)

        def fin_det(self):
            self.fin_detectar = None; self.parar_detectar(); return False

        def parar_detectar(self):
            if self.fin_detectar: GLib.source_remove(self.fin_detectar); self.fin_detectar = None
            if self.watch: GLib.source_remove(self.watch); self.watch = None
            if self.proc:
                self.proc.terminate()
                try: self.proc.wait(1)
                except Exception: self.proc.kill()
                self.proc = None

        def al_cerrar(self, *_):
            self.parar_detectar(); Gtk.main_quit()

    w = Ventana(); w.show_all(); Gtk.main()


def main():
    a = sys.argv[1:]
    if '--version' in a: print(f'{NOMBRE} {VERSION}'); return
    if '--help' in a or '-h' in a: print(__doc__); return
    if '--estado' in a:
        for i, n in dispositivos(): print(i, n, json.dumps(estado(i), ensure_ascii=False))
        return
    if '--vigilar' in a: vigilar(); return
    if '--aplicar' in a:
        cfg = cargar(); m = validar(cfg)
        if m: print(m, file=sys.stderr); sys.exit(1)
        av = aplicar(cfg); print('\n'.join(av)); sys.exit(1 if av else 0)
    if '--restablecer' in a:
        ant = cargar(); cfg = restablecer(ant['dispositivo']); cfg['inicio'] = ant['inicio']; guardar(cfg); av = aplicar(cfg); print('\n'.join(av) or 'Mouse restablecido.'); return
    ventana()


if __name__ == '__main__':
    main()
