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

# eventos crudos de xinput test-xi2 (formato real): sin repetidos, sin soltar, solo el mouse elegido
e = m.Eventos(); e.ids = {'11'}
sim = ['EVENT type 15 (RawButtonPress)', ' device: 2 (11)', ' time: 5000', ' detail: 9',
       'EVENT type 15 (RawButtonPress)', ' device: 11 (11)', ' time: 5000', ' detail: 9',
       'EVENT type 16 (RawButtonRelease)', ' device: 11 (11)', ' time: 5100', ' detail: 9',
       'EVENT type 15 (RawButtonPress)', ' device: 9 (9)', ' time: 5200', ' detail: 1',
       'EVENT type 13 (RawKeyPress)', ' device: 3 (12)', ' time: 5300', ' detail: 38',
       'EVENT type 15 (RawButtonPress)', ' device: 2 (11)', ' time: 6000', ' detail: 8']
ok([x for x in (e.linea(l) for l in sim) if x is not None] == [9, 8],
   'el analizador toma solo las pulsaciones del mouse elegido (ignora repetidas, soltar y teclado)')

# atajos (necesita servidor gráfico)
if os.environ.get('DISPLAY'):
    try:
        k = m.teclado()
        ok(len(k.codigos('ctrl+shift+t')) == 3 and len(k.codigos('alt+Left')) == 2, 'traduce atajos a teclas')
        try: k.codigos('ctrl+nada'); ok(False, 'rechaza teclas inexistentes')
        except ValueError: ok(True, 'rechaza teclas inexistentes')
    except OSError as err:
        print('(sin servidor gráfico utilizable, se omite:', err, ')')
else:
    print('(sin DISPLAY: se omite la prueba de atajos)')

print('\nTODO OK' if all(res) else '\nHAY FALLAS'); sys.exit(0 if all(res) else 1)
