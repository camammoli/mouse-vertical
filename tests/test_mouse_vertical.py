"""Pruebas que NO necesitan mouse ni tocan tu configuración (usan una carpeta temporal).
Si hay servidor gráfico, también prueba la traducción de atajos. Uso: python3 tests/test_mouse_vertical.py"""
import os, sys, tempfile
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='mv_test_')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import mouse_vertical as m

res = []
def ok(cond, msg):
    print(('OK   ' if cond else 'FALLA ') + msg); res.append(bool(cond))

# configuración
c = m.cargar()
ok(c == m.DEFECTO and not m.validar(c), 'la configuración por defecto es válida')
ok(not m.hay_motor(c) and not m.motor_necesario(c), 'sin acciones propias no hace falta el servicio')
c['botones']['9'] = 'tecla:ctrl+shift+t'; c['botones']['8'] = 'scroll'; m.guardar(c)
c2 = m.cargar()
ok(c2['botones']['9'] == 'tecla:ctrl+shift+t' and c2['botones']['8'] == 'scroll', 'guardar y cargar conserva las acciones')
ok(m.hay_motor(c2) and m.motor_necesario(c2), 'una tecla propia hace necesario el servicio')
ok(m.boton_scroll(c2) == 8, 'detecta el botón de scroll')
open(m.CONF, 'w').write('{"botones": {"9": "cosa_rara", "8": "prog:echo hola", "1": 5}, "velocidad": "rápido"}')
c3 = m.cargar()
ok(c3['botones']['9'] == 'pred' and c3['botones']['8'] == 'prog:echo hola' and c3['botones']['1'] == 'pred' and c3['velocidad'] == 0.0,
   'un archivo con valores inválidos se ignora sin romper')
open(m.CONF, 'w').write('esto no es json')
ok(m.cargar() == m.DEFECTO, 'un archivo roto vuelve a los valores por defecto')

# seguridad: no quedarse sin clic
for etiqueta, cambio in [('izquierdo desactivado', {'1': '0'}), ('izquierdo como scroll', {'1': 'scroll'}),
                         ('derecho con tecla', {'3': 'tecla:ctrl+c'}), ('sin ningún clic', {'1': '2', '3': '2'})]:
    c = m.cargar(); c['botones'].update(cambio)
    ok(m.validar(c), 'rechaza: ' + etiqueta)

# catálogo
ok(all(m.valida_accion(a) for a, _ in m.ACCIONES), 'todas las acciones del catálogo son válidas')
ok(not m.valida_accion('tecla:') and not m.valida_accion('prog:') and not m.valida_accion('x'), 'acciones vacías o desconocidas se rechazan')
ok(m.es_motor('tecla:ctrl+c') and m.es_motor('clic:2') and m.es_motor('sc:up') and not m.es_motor('8') and not m.es_motor('scroll'),
   'distingue acciones del motor de las de xinput')
ok(m.etiqueta('tecla:ctrl+q') == 'Atajo: ctrl+q' and m.etiqueta('2') == 'Clic central', 'etiquetas legibles')
ok(m.valida_accion('sec:hola{Tab}') and not m.valida_accion('sec:') and m.es_motor('sec:hola') and m.etiqueta('sec:Gracias') == 'Secuencia: Gracias',
   'las secuencias de texto son acciones válidas que maneja el servicio')

# eventos crudos de xinput test-xi2 (formato real): sin repetidos, solo el mouse elegido, con apretar y soltar
e = m.Eventos(); e.ids = {'11'}
sim = ['EVENT type 15 (RawButtonPress)', ' device: 2 (11)', ' time: 5000', ' detail: 9',
       'EVENT type 15 (RawButtonPress)', ' device: 11 (11)', ' time: 5000', ' detail: 9',
       'EVENT type 16 (RawButtonRelease)', ' device: 11 (11)', ' time: 5100', ' detail: 9',
       'EVENT type 15 (RawButtonPress)', ' device: 9 (9)', ' time: 5200', ' detail: 1',
       'EVENT type 13 (RawKeyPress)', ' device: 3 (12)', ' time: 5300', ' detail: 38',
       'EVENT type 15 (RawButtonPress)', ' device: 2 (11)', ' time: 6000', ' detail: 8']
ok([x for x in (e.linea(l) for l in sim) if x is not None] == [(9, 'press'), (9, 'release'), (8, 'press')],
   'el analizador toma apretar y soltar del mouse elegido (ignora repetidos, otros dispositivos y teclado)')

# perfiles por aplicación
c = m.cargar()
c['botones'].update({'8': 'tecla:ctrl+alt+Right', '9': 'tecla:ctrl+alt+Left'})
c['perfiles'] = [{'nombre': 'Navegadores', 'apps': ['brave', 'firefox'], 'botones': {'8': 'tecla:ctrl+Tab', '9': 'tecla:ctrl+shift+Tab'}},
                 {'nombre': 'Terminal', 'apps': ['tilix'], 'botones': {'9': 'gen', '2': 'tecla:ctrl+shift+v'}}]
f = m.accion_efectiva
ok(f(c, '8', ('brave-browser', 'brave-browser')) == 'tecla:ctrl+Tab', 'en el navegador el pulgar cambia de pestaña')
ok(f(c, '8', ('claves.py', 'claves.py')) == 'tecla:ctrl+alt+Right', 'en cualquier otra aplicación cambia de escritorio')
ok(f(c, '9', ('tilix', 'tilix')) == 'tecla:ctrl+alt+Left', '«igual que la general» cae a la acción general')
ok(f(c, '2', ('tilix', 'tilix')) == 'tecla:ctrl+shift+v' and f(c, '2', ('brave', 'brave')) == 'pred', 'un perfil solo cambia lo que define')
ok(f(c, '8', ('', '')) == 'tecla:ctrl+alt+Right', 'sin ventana activa vale la configuración general')
ok(m.botones_motor(c) == {'2', '8', '9'} and not m.validar(c), 'el servicio maneja los botones con perfiles y la configuración es válida')
c['botones']['8'] = 'scroll'
ok(m.validar(c), 'un botón de scroll no puede tener reglas por aplicación')
ok(m.salida_clic('pred', '2') == 2 and m.salida_clic('8', '9') == 8 and m.salida_clic('0', '2') == 0 and m.salida_clic('tecla:ctrl+c', '8') is None,
   'los clics se reenvían fielmente y las teclas no')
m.guardar(m.cargar() | {'perfiles': c['perfiles']}); c2 = m.cargar()
ok(c2['perfiles'] == c['perfiles'], 'los perfiles se guardan y se cargan')
open(m.CONF, 'w').write('{"perfiles": [1, {"nombre": "", "apps": ["x"], "botones": {"8": "tecla:ctrl+c"}}, '
                        '{"nombre": "ok", "apps": [" Firefox "], "botones": {"8": "tecla:ctrl+c", "1": "tecla:a", "9": "scroll"}}]}')
ok(m.cargar()['perfiles'] == [{'nombre': 'ok', 'apps': ['firefox'], 'botones': {'8': 'tecla:ctrl+c'}}],
   'perfiles mal formados se descartan, y en los válidos solo quedan botones y acciones permitidos')

# atajos (necesita servidor gráfico)
if os.environ.get('DISPLAY'):
    try:
        k = m.teclado()
        ok(len(k.codigos('ctrl+shift+t')) == 3 and len(k.codigos('alt+Left')) == 2, 'traduce atajos a teclas')
        va = k.ventana_activa()
        ok(isinstance(va, tuple) and len(va) == 2 and all(isinstance(x, str) for x in va), f'lee la ventana activa: {va}')
        ok(isinstance(k.clases_abiertas(), list), 'lee las ventanas abiertas')
        ok(k.parse_sec('hola{Tab}mundo{ctrl+a}{Tab 3}{pausa 300}{{}x{}}') ==
           [('txt', 'hola'), ('tecla', 'Tab', 1), ('txt', 'mundo'), ('tecla', 'ctrl+a', 1), ('tecla', 'Tab', 3), ('pausa', 300), ('txt', '{x}')],
           'analiza secuencias: texto, teclas, repeticiones, pausas y llaves literales')
        for malo, que in [('', 'vacía'), ('abc{Tab', 'llave sin cerrar'), ('{}', 'llaves vacías'), ('{nada}', 'tecla inexistente'),
                          ('{Tab 500}', 'demasiadas repeticiones'), ('{pausa 99999}', 'pausa excesiva'), ('x' * 601, 'demasiado larga')]:
            try: k.parse_sec(malo); ok(False, 'rechaza secuencia ' + que)
            except ValueError: ok(True, 'rechaza secuencia ' + que)
        try: k.codigos('ctrl+nada'); ok(False, 'rechaza teclas inexistentes')
        except ValueError: ok(True, 'rechaza teclas inexistentes')
    except OSError as err:
        print('(sin servidor gráfico utilizable, se omite:', err, ')')
else:
    print('(sin DISPLAY: se omite la prueba de atajos)')

print('\nTODO OK' if all(res) else '\nHAY FALLAS'); sys.exit(0 if all(res) else 1)
