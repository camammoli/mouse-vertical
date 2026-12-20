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

VERSION = '1.3.0'
FECHA_VERSION = '19/12/2026'
NOMBRE = 'Mouse vertical'
WEB = 'https://github.com/camammoli/mouse-vertical'

CONF_DIR = os.path.join(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config')), 'mouse-vertical')
CONF = os.path.join(CONF_DIR, 'config.json')
AUTOSTART = os.path.join(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config')), 'autostart', 'mouse-vertical.desktop')
RUN_DIR = os.environ.get('XDG_RUNTIME_DIR') or '/tmp'
PIDFILE = os.path.join(RUN_DIR, f'mouse-vertical-{os.getuid()}.pid')

# Botones que admiten reglas por aplicación (el izquierdo y el derecho quedan siempre iguales).
PERFIL_BOTONES = ('2', '8', '9')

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
        ('@tecla', 'Atajo de teclado propio…'), ('@sec', 'Escribir texto o secuencia de teclas…'), ('@prog', 'Ejecutar un programa o comando…'),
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
    return a in TEXTO or (a.startswith('tecla:') and len(a) > 6) or (a.startswith('prog:') and len(a) > 5) or (a.startswith('sec:') and len(a) > 4)


def etiqueta(a):
    if a in TEXTO: return TEXTO[a]
    if a.startswith('tecla:'): return 'Atajo: ' + a[6:]
    if a.startswith('prog:'): return 'Programa: ' + a[5:]
    if a.startswith('sec:'): return 'Secuencia: ' + (a[4:] if len(a) <= 34 else a[4:34] + '…')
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
    'perfiles': [],               # [{'nombre', 'apps': ['firefox'], 'botones': {'8': 'tecla:ctrl+Tab'}}]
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
            elif k == 'perfiles' and isinstance(g.get(k), list):
                cfg[k] = perfiles_validos(g[k])
            elif k in g and type(g[k]) == type(cfg[k]):
                cfg[k] = g[k]
    except (OSError, ValueError):
        pass
    return cfg


def perfiles_validos(lista):
    """Filtra una lista de perfiles de un archivo: descarta lo mal formado en vez de romper."""
    res = []
    for p in lista:
        if not isinstance(p, dict): continue
        n, ap, bt = p.get('nombre'), p.get('apps'), p.get('botones')
        if not (isinstance(n, str) and n.strip() and isinstance(ap, list) and isinstance(bt, dict)): continue
        ap = [a.strip().lower() for a in ap if isinstance(a, str) and a.strip()]
        bt = {b: a for b, a in bt.items() if b in PERFIL_BOTONES and isinstance(a, str) and (a == 'gen' or (valida_accion(a) and a != 'scroll'))}
        if ap and bt: res.append({'nombre': n.strip(), 'apps': ap, 'botones': bt})
    return res


def botones_motor(cfg):
    """Botones que maneja el servicio: los de acción propia y los que tienen reglas por aplicación."""
    res = {b for b, a in cfg['botones'].items() if es_motor(a)}
    for p in cfg['perfiles']:
        res |= {b for b, a in p['botones'].items() if a != 'gen'}
    return res


def coincide(perfil, clase):
    """clase = (instancia, clase) de la ventana activa, en minúsculas."""
    return any(a in c for a in perfil['apps'] for c in clase if c)


def accion_efectiva(cfg, boton, clase):
    """Qué hace `boton` con esa ventana activa: el primer perfil que coincide y lo define, o la acción general."""
    for p in cfg['perfiles']:
        a = p['botones'].get(boton)
        if a and a != 'gen' and coincide(p, clase): return a
    return cfg['botones'].get(boton, 'pred')


def salida_clic(accion, boton):
    """Si la acción es «hacer un clic de mouse», el número de botón a reenviar (0 = nada). None si no es un clic."""
    if accion == 'pred': return int(boton)
    if accion in ('1', '2', '3', '8', '9'): return int(accion)
    if accion == '0': return 0
    return None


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
    for p in cfg['perfiles']:
        for b, a in p['botones'].items():
            if a != 'gen' and cfg['botones'].get(b) == 'scroll':
                return f'«{dict(BOTONES)[b]}» funciona como scroll y no puede cambiar según la aplicación. Cambiá primero su acción general.'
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
        mot = botones_motor(cfg)
        for b, a in cfg['botones'].items():
            if a == 'scroll' or int(b) > n: continue
            if b in mot: nuevo[int(b) - 1] = 0          # lo maneja el servicio
            elif a != 'pred': nuevo[int(b) - 1] = int(a)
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
        # Una ventana que se cierra justo mientras la consulto no debe matar el servicio (Xlib aborta por defecto).
        self._eh = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda *_: 0)
        self.x.XSetErrorHandler(self._eh)
        c = ctypes
        class Pista(c.Structure): _fields_ = [('nombre', c.c_void_p), ('clase', c.c_void_p)]
        self.Pista = Pista
        self.x.XInternAtom.restype = c.c_ulong; self.x.XInternAtom.argtypes = [c.c_void_p, c.c_char_p, c.c_int]
        self.x.XDefaultRootWindow.restype = c.c_ulong; self.x.XDefaultRootWindow.argtypes = [c.c_void_p]
        self.x.XFree.argtypes = [c.c_void_p]
        self.x.XGetClassHint.restype = c.c_int; self.x.XGetClassHint.argtypes = [c.c_void_p, c.c_ulong, c.POINTER(Pista)]
        self.x.XGetWindowProperty.restype = c.c_int
        self.x.XGetWindowProperty.argtypes = [c.c_void_p, c.c_ulong, c.c_ulong, c.c_long, c.c_long, c.c_int, c.c_ulong,
                                              c.POINTER(c.c_ulong), c.POINTER(c.c_int), c.POINTER(c.c_ulong), c.POINTER(c.c_ulong),
                                              c.POINTER(c.POINTER(c.c_ubyte))]

    def _ventanas(self, atomo):
        """Lista de ventanas (ids) guardada en una propiedad de la ventana raíz, p. ej. _NET_ACTIVE_WINDOW."""
        c = self.c
        a = self.x.XInternAtom(self.d, atomo, 1)
        if not a: return []
        tipo, fmt, n, resto = c.c_ulong(), c.c_int(), c.c_ulong(), c.c_ulong(); datos = c.POINTER(c.c_ubyte)()
        rc = self.x.XGetWindowProperty(self.d, self.x.XDefaultRootWindow(self.d), a, 0, 4096, 0, 33,
                                       c.byref(tipo), c.byref(fmt), c.byref(n), c.byref(resto), c.byref(datos))
        res = []
        if rc == 0 and datos and fmt.value == 32 and n.value:
            arr = c.cast(datos, c.POINTER(c.c_ulong)); res = [arr[i] for i in range(n.value)]
        if datos: self.x.XFree(datos)
        return res

    def clase_de(self, ventana):
        """(instancia, clase) de una ventana, en minúsculas; ('', '') si no la puedo leer."""
        c = self.c; h = self.Pista()
        if not self.x.XGetClassHint(self.d, ventana, c.byref(h)): return ('', '')
        def txt(ptr):
            if not ptr: return ''
            v = c.string_at(ptr).decode('utf-8', 'replace').lower(); self.x.XFree(ptr); return v
        return (txt(h.nombre), txt(h.clase))

    def ventana_activa(self):
        w = self._ventanas(b'_NET_ACTIVE_WINDOW')
        return self.clase_de(w[0]) if w and w[0] else ('', '')

    def clases_abiertas(self):
        """Nombres de aplicación de las ventanas abiertas, sin repetir y ordenados."""
        return sorted({self.clase_de(w)[0] for w in self._ventanas(b'_NET_CLIENT_LIST')} - {''})

    def boton(self, n, apretado):
        """Aprieta o suelta un botón del mouse (para reenviar el clic original de un botón que maneja el servicio)."""
        self.t.XTestFakeButtonEvent(self.d, n, 1 if apretado else 0, 0); self.x.XFlush(self.d)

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

    # —— secuencias: texto y teclas en orden, con la sintaxis {…} (parecida a la del autotipeo de los gestores de claves)
    PAUSAS = ('pausa', 'espera', 'delay')

    def parse_sec(self, texto):
        """'hola{Tab}mundo{ctrl+a}{pausa 300}' → [('txt','hola'), ('tecla','Tab',1), ('txt','mundo'), ...]. ValueError si algo está mal."""
        if len(texto) > 600: raise ValueError('La secuencia es demasiado larga (máximo 600 caracteres).')
        pasos, buf, i, total_pausa = [], '', 0, 0
        while i < len(texto):
            if texto.startswith('{{}', i): buf += '{'; i += 3; continue
            if texto.startswith('{}}', i): buf += '}'; i += 3; continue
            if texto[i] != '{': buf += texto[i]; i += 1; continue
            j = texto.find('}', i + 1)
            if j < 0: raise ValueError('Falta cerrar una llave «}». Para escribir una llave de verdad usá {{} o {}}.')
            cuerpo = texto[i + 1:j].strip(); i = j + 1
            if not cuerpo: raise ValueError('Hay unas llaves vacías {}.')
            if buf: pasos.append(('txt', buf)); buf = ''
            partes = cuerpo.rsplit(None, 1); nombre, n = cuerpo, None
            if len(partes) == 2 and partes[1].isdigit(): nombre, n = partes[0].strip(), int(partes[1])
            elif cuerpo.lower() in self.PAUSAS: nombre = cuerpo
            if nombre.lower() in self.PAUSAS:
                ms = 500 if n is None else n
                if not 0 < ms <= 10000: raise ValueError('La pausa va de 1 a 10000 milisegundos, por ejemplo {pausa 500}.')
                total_pausa += ms
                if total_pausa > 30000: raise ValueError('Las pausas suman más de 30 segundos.')
                pasos.append(('pausa', ms))
            else:
                self.codigos(nombre)                       # valida el nombre de la tecla (ValueError si no existe)
                n = 1 if n is None else n
                if not 0 < n <= 100: raise ValueError('Una tecla se puede repetir de 1 a 100 veces, por ejemplo {Tab 3}.')
                pasos.append(('tecla', nombre, n))
        if buf: pasos.append(('txt', buf))
        if not pasos: raise ValueError('Escribí algo: texto o teclas entre llaves, por ejemplo hola{Tab}{Return}.')
        return pasos

    def _mapa(self):
        """keysym → (keycode, nivel) según el teclado actual, y un keycode libre para letras que el teclado no tiene."""
        c = self.c; mn, mx, per = c.c_int(), c.c_int(), c.c_int()
        self.x.XDisplayKeycodes(self.d, c.byref(mn), c.byref(mx))
        self.x.XGetKeyboardMapping.restype = c.POINTER(c.c_ulong)
        self.x.XGetKeyboardMapping.argtypes = [c.c_void_p, c.c_ubyte, c.c_int, c.POINTER(c.c_int)]
        arr = self.x.XGetKeyboardMapping(self.d, mn.value, mx.value - mn.value + 1, c.byref(per))
        mapa, libre = {}, None
        for k in range(mn.value, mx.value + 1):
            fila = [arr[(k - mn.value) * per.value + n] for n in range(per.value)]
            if libre is None and not any(fila): libre = k
            # En el teclado de X las posiciones 0 y 1 son el grupo 1 sin y con Shift; 2 y 3 son otro idioma; 4 y 5 son AltGr sin y con Shift.
            for pos, nivel in ((0, 0), (1, 1), (4, 2), (5, 3)):
                if pos < len(fila) and fila[pos] and fila[pos] not in mapa: mapa[fila[pos]] = (k, nivel)
        per_v = per.value; self.x.XFree(arr)
        return mapa, libre, per_v

    def escribir(self, texto):
        """Escribe `texto` en la ventana con el foco, letra por letra: mayúsculas, acentos, ñ, símbolos y emojis incluidos."""
        c = self.c; mapa, libre, per = self._mapa()
        kc = lambda nombre: self.x.XKeysymToKeycode(self.d, self.x.XStringToKeysym(nombre.encode()))
        shift, altgr = kc('Shift_L'), kc('ISO_Level3_Shift')
        self.x.XChangeKeyboardMapping.argtypes = [c.c_void_p, c.c_int, c.c_int, c.POINTER(c.c_ulong), c.c_int]
        for ch in texto:
            ks = {'\n': 0xff0d, '\t': 0xff09}.get(ch) or (ord(ch) if ord(ch) < 0x100 else 0x01000000 + ord(ch))
            usar, temporal = mapa.get(ks), False
            if usar is None or (usar[1] in (2, 3) and not altgr):
                if not libre: raise ValueError(f'No puedo escribir «{ch}» con este teclado.')
                fila = (c.c_ulong * per)(*([ks] * per))
                self.x.XChangeKeyboardMapping(self.d, libre, per, fila, 1); self.x.XSync(self.d, 0); time.sleep(0.012)
                usar, temporal = (libre, 0), True
            k, nivel = usar; mods = ([shift] if nivel in (1, 3) else []) + ([altgr] if nivel in (2, 3) else [])
            for m_ in mods: self.t.XTestFakeKeyEvent(self.d, m_, 1, 0)
            self.t.XTestFakeKeyEvent(self.d, k, 1, 0); self.t.XTestFakeKeyEvent(self.d, k, 0, 0)
            for m_ in reversed(mods): self.t.XTestFakeKeyEvent(self.d, m_, 0, 0)
            self.x.XFlush(self.d); time.sleep(0.012 if temporal else 0.004)
            if temporal:
                vacia = (c.c_ulong * per)(*([0] * per))
                self.x.XChangeKeyboardMapping(self.d, libre, per, vacia, 1); self.x.XSync(self.d, 0); time.sleep(0.008)

    def secuencia(self, texto):
        for p in self.parse_sec(texto):
            if p[0] == 'txt': self.escribir(p[1])
            elif p[0] == 'tecla':
                for _ in range(p[2]): self.tecla(p[1]); time.sleep(0.03)
            else: time.sleep(p[1] / 1000)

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
        elif accion.startswith('sec:'): teclado().secuencia(accion[4:])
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
    return bool(botones_motor(cfg))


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
            self.tipo = 'press' if '(RawButtonPress)' in t else 'release' if '(RawButtonRelease)' in t else ''; self.dev = False; self.hora = ''
        elif self.tipo and t.startswith('device:'):
            self.dev = bool(self.ids & set(re.findall(r'\d+', t)))
        elif self.tipo and t.startswith('time:'):
            self.hora = t.split()[1]
        elif self.tipo and t.startswith('detail:') and self.dev:
            n = int(t.split()[1]); tipo = self.tipo; marca = (n, self.hora, tipo); self.tipo = ''
            if marca != self.ultimo:
                self.ultimo = marca
                return n, tipo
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
    cfg = cargar(); mt = 0; visto = None; ev = Eventos(); proc = None; buf = b''; prox = 0; activos = {}; mot = set()
    try:
        while True:
            ahora = time.time()
            if ahora >= prox:
                prox = ahora + 3
                try: m = os.path.getmtime(CONF)
                except OSError: m = 0
                if m != mt: mt = m; cfg = cargar(); mot = botones_motor(cfg)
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
                r = ev.linea(l.decode('utf-8', 'replace'))
                if r is None: continue
                n, tipo = r; b = str(n)
                if b not in mot: continue
                if tipo == 'press':
                    try: clase = teclado().ventana_activa() if cfg['perfiles'] else ('', '')
                    except OSError: clase = ('', '')
                    a = accion_efectiva(cfg, b, clase); x = salida_clic(a, b)
                    if x is None: ejecutar(a)
                    elif x: teclado().boton(x, True); activos[b] = x
                else:   # soltar: se suelta lo mismo que se apretó, aunque la ventana activa haya cambiado
                    x = activos.pop(b, 0)
                    if x: teclado().boton(x, False)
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
            self.set_default_size(640, 860); self.set_border_width(0)
            self.cfg = cargar(); self.bloq = True
            self.proc = None; self.watch = None; self.fin_detectar = None
            caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10); caja.set_border_width(12)
            sw0 = Gtk.ScrolledWindow(); sw0.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sw0.add(caja); self.add(sw0)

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

            # Perfiles por aplicación
            fr = Gtk.Frame(label=' Perfiles por aplicación '); g = Gtk.Grid(column_spacing=8, row_spacing=6, margin=10); fr.add(g)
            exp = Gtk.Label(xalign=0); exp.set_line_wrap(True)
            exp.set_markup('<small>Un perfil cambia lo que hacen el botón central y los del pulgar cuando estás en ciertas aplicaciones (por ejemplo, «pestaña siguiente» en el navegador). '
                           'Lo que el perfil no define, funciona como arriba. Si varios perfiles coinciden, gana el de más arriba.</small>')
            g.attach(exp, 0, 0, 2, 1)
            self.lista_perf = Gtk.ListStore(str, str, str)
            self.tv = Gtk.TreeView(model=self.lista_perf); self.tv.set_headers_visible(True)
            for i, t in enumerate(('Perfil', 'Aplicaciones', 'Qué cambia')):
                col = Gtk.TreeViewColumn(t, Gtk.CellRendererText(ellipsize=3), text=i); col.set_resizable(True); col.set_expand(i == 2); col.set_min_width((110, 130, 0)[i])
                self.tv.append_column(col)
            self.tv.connect('row-activated', lambda *_: self.editar_perfil())
            sw = Gtk.ScrolledWindow(); sw.set_min_content_height(86); sw.set_hexpand(True); sw.add(self.tv); g.attach(sw, 0, 1, 1, 1)
            bx = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); g.attach(bx, 1, 1, 1, 1)
            for txt, fn in (('Agregar…', self.agregar_perfil), ('Editar…', self.editar_perfil), ('Quitar', self.quitar_perfil),
                            ('▲ Subir', lambda *_: self.mover_perfil(-1)), ('▼ Bajar', lambda *_: self.mover_perfil(1))):
                b_ = Gtk.Button(label=txt); b_.connect('clicked', lambda _b, f=fn: f()); bx.pack_start(b_, False, False, 0)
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
        def hacer_combo(self, b, perfil=False):
            st = Gtk.ListStore(str, str, bool)
            if perfil: st.append(['gen', 'Igual que la configuración general', True])
            for titulo, items in GRUPOS:
                if perfil: items = [(k, t) for k, t in items if k != 'scroll']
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

        def asegurar_fila(self, cb, accion):
            """Si la acción es un atajo/programa propio y no está en la lista, la agrega justo arriba de «Personalizado»."""
            st = cb.get_model()
            if any(r[0] == accion for r in st): return
            tipo = accion.split(':')[0] + ':'
            for r in list(st):
                if r[0].startswith(tipo) and r[0] not in TEXTO: st.remove(r.iter)
            pos = next(i for i, r in enumerate(st) if r[0] == '@tecla')
            st.insert(pos, [accion, etiqueta(accion), True])

        def fijar_en(self, cb, accion):
            ant = self.bloq; self.bloq = True
            if accion != 'gen' and accion not in TEXTO: self.asegurar_fila(cb, accion)
            cb.set_active_id(accion); self.bloq = ant

        def fijar(self, b, accion):
            if not (b in ('1', '3') and accion not in SOLO_CLIC): self.fijar_en(self.cbs[b], accion)

        def resolver_accion(self, nuevo, previo):
            """Si eligió «atajo propio» o «programa», pregunta cuál. Devuelve la acción final, o None si canceló."""
            if nuevo == '@tecla':
                t = self.pedir_texto('Atajo de teclado',
                    'Escribí el atajo con «+» entre las teclas.\nEjemplos: <b>ctrl+shift+t</b>, <b>alt+Left</b>, <b>super+d</b>, <b>F5</b>, <b>XF86AudioMute</b>',
                    previo[6:] if previo.startswith('tecla:') else '', self.valida_atajo)
                return None if t is None else 'tecla:' + t
            if nuevo == '@sec':
                t = self.pedir_texto('Texto o secuencia de teclas',
                    'Lo que escribas se teclea en la ventana que tengas en primer plano. Las teclas especiales van entre llaves.\n'
                    'Ejemplos: <b>Gracias por escribir.</b>  ·  <b>usuario{Tab}{Return}</b>  ·  <b>{ctrl+a}{ctrl+c}</b>  ·  <b>{Tab 3}{pausa 500}</b>\n'
                    '<small>Para una llave de verdad: {{} o {}}. <b>No guardes contraseñas acá:</b> este archivo no está cifrado.</small>',
                    previo[4:] if previo.startswith('sec:') else '', self.valida_secuencia)
                return None if t is None else 'sec:' + t
            if nuevo == '@prog':
                t = self.pedir_texto('Ejecutar un programa',
                    'Escribí el comando tal como lo pondrías en una terminal.\nEjemplos: <b>firefox</b>, <b>gnome-terminal</b>, <b>~/Scripts/mi_script.sh</b>',
                    previo[5:] if previo.startswith('prog:') else '')
                return None if t is None else 'prog:' + t
            return nuevo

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

        def valida_secuencia(self, t):
            try: teclado().parse_sec(t); return ''
            except (ValueError, OSError) as e: return str(e)

        def valida_atajo(self, t):
            try: teclado().codigos(t); return ''
            except (ValueError, OSError) as e: return str(e)

        def servicio(self):
            if hay_motor(self.cfg) or self.cfg['inicio']:
                lanzar_motor(); sirve = True
            else: sirve = False
            if hay_motor(self.cfg):
                self.lblsrv.set_markup('<small>Las acciones de teclas, clics y programas y los perfiles por aplicación los ejecuta un servicio liviano de fondo, ya iniciado.'
                                       + ('' if self.cfg['inicio'] else ' <b>Para que sigan funcionando después de reiniciar, activá «Aplicar al iniciar sesión».</b>') + '</small>')
            else: self.lblsrv.set_text('')

        def pregunta(self, texto):
            d = Gtk.MessageDialog(transient_for=self, text=texto, message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.YES_NO)
            r = d.run(); d.destroy(); return r == Gtk.ResponseType.YES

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
            self.bloq = False; self.refrescar_vs(); self.refrescar_perfiles(); self.servicio()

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
            nuevo = self.resolver_accion(nuevo, previo)
            if nuevo is None: self.fijar(b, previo); return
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
            d.format_secondary_text('Todos los botones vuelven a su función original, se borran los perfiles por aplicación y la velocidad, aceleración y scroll vuelven a los valores de fábrica de libinput.')
            r = d.run(); d.destroy()
            if r != Gtk.ResponseType.YES: return
            inicio = self.cfg['inicio']
            self.cfg = restablecer(self.cfg['dispositivo']); self.cfg['inicio'] = inicio
            self.poner_controles(); self.cambio()

        # —— perfiles por aplicación
        def refrescar_perfiles(self):
            self.lista_perf.clear()
            for p_ in self.cfg['perfiles']:
                res = ', '.join(f"{dict(BOTONES)[b].replace('Pulgar: ', '')}: {etiqueta(a)}" for b, a in p_['botones'].items() if a != 'gen')
                self.lista_perf.append([p_['nombre'], ', '.join(p_['apps']), res])

        def perfil_elegido(self):
            _m, it = self.tv.get_selection().get_selected()
            return self.lista_perf.get_path(it).get_indices()[0] if it else -1

        def aplicar_perfiles(self, nuevos):
            """Prueba una lista de perfiles nueva: si la configuración no es segura, la descarta y avisa."""
            previo = self.cfg['perfiles']; self.cfg['perfiles'] = nuevos
            if not self.cambio(): self.cfg['perfiles'] = previo; return False
            self.refrescar_perfiles(); self.servicio(); return True

        def agregar_perfil(self, *_):
            n = self.dialogo_perfil({'nombre': '', 'apps': [], 'botones': {}})
            if n: self.aplicar_perfiles(self.cfg['perfiles'] + [n])

        def editar_perfil(self, *_):
            i = self.perfil_elegido()
            if i < 0: self.avisar('Elegí un perfil de la lista.'); return
            n = self.dialogo_perfil(self.cfg['perfiles'][i])
            if n:
                l = list(self.cfg['perfiles']); l[i] = n; self.aplicar_perfiles(l)

        def quitar_perfil(self, *_):
            i = self.perfil_elegido()
            if i < 0: self.avisar('Elegí un perfil de la lista.'); return
            if self.pregunta(f'¿Quitar el perfil «{self.cfg["perfiles"][i]["nombre"]}»?'):
                l = list(self.cfg['perfiles']); del l[i]; self.aplicar_perfiles(l)

        def mover_perfil(self, d):
            i = self.perfil_elegido(); j = i + d
            if i < 0 or not 0 <= j < len(self.cfg['perfiles']): return
            l = list(self.cfg['perfiles']); l[i], l[j] = l[j], l[i]
            if self.aplicar_perfiles(l): self.tv.get_selection().select_path(Gtk.TreePath(j))

        def dialogo_perfil(self, p_):
            """Pide nombre, aplicaciones y acciones de un perfil. Devuelve el perfil o None si cancela."""
            d = Gtk.Dialog(title='Perfil por aplicación', transient_for=self, modal=True)
            d.add_button('Cancelar', Gtk.ResponseType.CANCEL); d.add_button('Aceptar', Gtk.ResponseType.OK)
            c = d.get_content_area(); c.set_spacing(8); c.set_border_width(12)
            g = Gtk.Grid(column_spacing=10, row_spacing=8); c.pack_start(g, False, False, 0)
            g.attach(Gtk.Label(label='Nombre', xalign=0), 0, 0, 1, 1)
            en = Gtk.Entry(); en.set_text(p_['nombre']); en.set_hexpand(True); g.attach(en, 1, 0, 1, 1)
            g.attach(Gtk.Label(label='Aplicaciones', xalign=0), 0, 1, 1, 1)
            ea = Gtk.Entry(); ea.set_text(', '.join(p_['apps'])); ea.set_placeholder_text('firefox, brave'); g.attach(ea, 1, 1, 1, 1)
            ab = Gtk.ComboBoxText(); ab.append_text('Agregar una aplicación abierta ahora…'); ab.set_active(0)
            try:
                for n_ in teclado().clases_abiertas(): ab.append_text(n_)
            except OSError: pass
            def agrega(cb):
                t = cb.get_active_text()
                if cb.get_active() > 0:
                    cur = [x.strip() for x in ea.get_text().split(',') if x.strip()]
                    if t not in cur: ea.set_text(', '.join(cur + [t]))
                    cb.set_active(0)
            ab.connect('changed', agrega); g.attach(ab, 1, 2, 1, 1)
            nota = Gtk.Label(xalign=0); nota.set_line_wrap(True)
            nota.set_markup('<small>Alcanza con parte del nombre: «brave» sirve para brave-browser. No distingue mayúsculas.</small>'); g.attach(nota, 1, 3, 1, 1)
            sep = Gtk.Label(xalign=0); sep.set_markup('<b>Qué hace cada botón en estas aplicaciones</b>'); g.attach(sep, 0, 4, 2, 1)
            vals = {b: p_['botones'].get(b, 'gen') for b in PERFIL_BOTONES}; quieto = [True]
            def cambio(cb, b):
                if quieto[0]: return
                nuevo = cb.get_active_id()
                if nuevo in (None, ''): return
                r = self.resolver_accion(nuevo, vals[b])
                quieto[0] = True
                if r is not None: vals[b] = r
                self.fijar_en(cb, vals[b]); quieto[0] = False
            for i, b in enumerate(PERFIL_BOTONES):
                g.attach(Gtk.Label(label=dict(BOTONES)[b], xalign=0), 0, 5 + i, 1, 1)
                cb = self.hacer_combo(b, perfil=True); self.fijar_en(cb, vals[b])
                cb.connect('changed', cambio, b); g.attach(cb, 1, 5 + i, 1, 1)
            quieto[0] = False
            er = Gtk.Label(xalign=0); er.set_line_wrap(True); c.pack_start(er, False, False, 0)
            d.show_all()
            while True:
                if d.run() != Gtk.ResponseType.OK: d.destroy(); return None
                nom = en.get_text().strip(); apps = [x.strip().lower() for x in ea.get_text().split(',') if x.strip()]
                bt = {b: a for b, a in vals.items() if a != 'gen'}
                m_ = ('Poné un nombre al perfil.' if not nom else 'Indicá al menos una aplicación.' if not apps
                      else 'Elegí una acción para al menos un botón.' if not bt else '')
                if not m_: d.destroy(); return {'nombre': nom, 'apps': apps, 'botones': bt}
                er.set_markup('<span foreground="#b00020">' + GLib.markup_escape_text(m_) + '</span>')

        def acerca(self, *_):
            rc, out, _e = xin('--version')
            vx = (out or _e).strip().splitlines()[0] if (out or _e).strip() else 'xinput'
            ds = ', '.join(n for _i, n in dispositivos()) or 'ninguno'
            d = Gtk.AboutDialog(transient_for=self, modal=True)
            d.set_program_name(NOMBRE); d.set_version(f'{VERSION} ({FECHA_VERSION})')
            d.set_comments('Configurador de mouse para Linux (X11), pensado para mouses verticales: botones con acciones propias '
                           '(teclas, atajos, texto y secuencias, programas, clics), velocidad, aceleración y scroll con botón. '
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
