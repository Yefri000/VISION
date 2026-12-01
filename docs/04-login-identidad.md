# 4. Identidad visual y diseño conceptual del login

> Estado: **propuesta para revisión**. Skills que se aplicarán al implementar: `frontend-design` (dirección visual), `animate` y `choreograph` (estados y secuencia del ojo), `apple-design` (resortes, movimiento reducido), `emil-design-eng` (pulido de interacción), `ask-sonner` (notificaciones), `break-ui` (pruebas con datos extremos), `mobile-native` (pantallas táctiles).

## 4.1 Dirección visual

**Idea rectora: "óptica de precisión".** VISION no se presenta como un panel administrativo, sino como un instrumento: el lenguaje visual sale del mundo de las lentes, retículas y diafragmas de cámara. Un solo elemento con carácter (el ojo); todo lo demás sobrio, alineado y silencioso.

### Paleta

| Token | Claro | Oscuro | Uso |
|---|---|---|---|
| `--bg` | `#F4F6FA` | `#080D1A` (azul noche, no negro neutro) | Fondo de la aplicación |
| `--surface` | `#FFFFFF` | `#101829` | Paneles, tablas, formularios |
| `--line` | `#DDE3EE` | `#1E2A42` | Bordes discretos de 1 px |
| `--text` | `#111827` | `#E7ECF6` | Texto principal |
| `--text-muted` | `#5B667A` | `#8B97AE` | Texto secundario |
| `--accent` | `#1F5EFF` | `#3B7BFF` | Azul eléctrico: acción principal, foco, ojo en reposo |
| `--ok` | `#12A372` | `#2BD39A` | Solo confirmaciones reales del servidor (login exitoso, persona identificada y autorizada) |
| `--danger` | `#D93A42` | `#FF5A62` | Rechazos, errores, alertas críticas |
| `--warn` | `#C98306` | `#F5B030` | Coincidencia incierta, cámara degradada |

Verde y rojo están **reservados para estados**, nunca para decoración; así conservan su significado en todo el sistema. Todos los pares texto/fondo se validarán a WCAG AA (4.5:1).

### Tipografía (propuesta, D-15)

- **Instrument Sans** (licencia OFL, autoalojada, sin CDN externo) para toda la interfaz; cifras tabulares (`font-variant-numeric: tabular-nums`) en tablas, horas y contadores.
- Escala modular 1.2: 12 · 14 · 16 (base) · 19 · 23 · 28 · 33. Pesos 400 / 500 / 600. Sin mayúsculas sostenidas en etiquetas.
- Wordmark "VISION" dibujado como SVG a partir de la misma familia, con espaciado amplio, acompañando al ojo.

### Forma y profundidad

- Radios con jerarquía: 6 px controles, 10 px paneles, 14 px diálogos. No todo con el mismo radio.
- Sombras solo para capas flotantes (menús, diálogos). Los paneles se separan con borde de 1 px, no con sombra.
- La pantalla principal se organiza con una barra lateral y áreas de trabajo amplias; las tarjetas se usan solo para indicadores del dashboard, no para encapsular todo.

## 4.2 El símbolo: ojo tecnológico

Construido en SVG (`apps/web/src/brand/eye/`), escalable, sin imágenes rasterizadas.

```
          párpado superior (path animable: apertura 0–1)
        ╭──────────────────────────────╮
      ╱    ┌────────────────────────┐    ╲
     │     │  anillo de retícula    │     │   anillo: 48 marcas finas (como diafragma)
     │     │   ┌──────────────┐     │     │   que rotan en "verificando" y se vacían
     │     │   │    iris      │     │     │   como cuenta regresiva en "bloqueado"
     │     │   │   ● pupila   │     │     │
     │     │   └──────────────┘     │     │   brillo (glow) con el color del estado
      ╲    └────────────────────────┘    ╱
        ╰──────────────────────────────╯
          párpado inferior
```

Capas: contorno almendrado → anillo de retícula → iris (degradado radial suave del color de estado) → pupila → reflejo especular pequeño. El reflejo es el detalle que lo hace sentir vivo sin volverlo caricaturesco.

**Pendiente D-16:** el requisito habla de "las pupilas" en plural. Se propone **un solo ojo** (identidad de marca más fuerte y legible a tamaño pequeño, también como favicon). Si se prefieren dos ojos, la misma máquina de estados funciona duplicando la geometría.

### Seguimiento del cursor

- Se calcula el vector cursor → centro del ojo; la pupila e iris se desplazan en esa dirección con un desplazamiento máximo (límite circular dentro del contorno), proporcional a la distancia hasta un tope.
- El movimiento pasa por un resorte (`motion` `useSpring`, rigidez ~170, amortiguación ~22) que produce la pequeña demora orgánica. Valores a ajustar a ojo durante la implementación.
- Escucha a `pointermove` en la ventana con `requestAnimationFrame`; solo se animan `transform` (sin reflujo).
- Parpadeo ocasional cada 4–7 s aleatorio (párpados 120 ms), suspendido durante "verificando".

**Táctil / sin cursor** (`matchMedia('(hover: none)')`): el ojo hace barridos lentos de "exploración" (sacadas a puntos aleatorios cada 2–4 s) y mira hacia el campo que recibe el foco.

## 4.3 Máquina de estados

```mermaid
stateDiagram-v2
    [*] --> Neutro
    Neutro --> AtentoUsuario: foco en usuario
    Neutro --> Reservado: foco/escritura en contraseña
    AtentoUsuario --> Reservado: foco en contraseña
    Reservado --> Abierto: mostrar contraseña
    Abierto --> Reservado: ocultar contraseña
    Reservado --> Neutro: blur
    AtentoUsuario --> Neutro: blur
    Neutro --> Verificando: enviar
    Reservado --> Verificando: enviar
    Abierto --> Verificando: enviar
    Verificando --> Exito: 200 del servidor
    Verificando --> Rechazo: 401
    Verificando --> Bloqueado: 429
    Rechazo --> Bloqueado: tercer fallo (retry_after)
    Rechazo --> Neutro: 1.2 s
    Bloqueado --> Neutro: retry_after = 0
    Exito --> [*]: navegar al dashboard
```

| Estado | Visual | Interacción |
|---|---|---|
| **Neutro** | Iris azul, sigue el cursor | Formulario activo |
| Atento (usuario) | Mira hacia el campo; pupila se dilata ligeramente (escala 1.08) | — |
| Reservado (contraseña) | Párpado superior baja a ~55 %; deja de seguir el cursor y mira levemente hacia abajo. Discreto, no "se tapa los ojos". | — |
| Abierto (mostrar) | Párpados se abren más que en reposo, pupila se contrae | — |
| **Verificando** | Anillo de retícula gira; línea de escaneo cruza el iris de arriba abajo en bucle; brillo azul | Botón deshabilitado con indicador de carga; campos de solo lectura |
| **Éxito** | Iris y brillo pasan a verde; anillo se cierra hacia la pupila (300 ms) | Solo tras respuesta 200 del servidor. Transición al dashboard |
| **Rechazo** | Iris rojo; el ojo hace un movimiento lateral corto (2 oscilaciones, 320 ms) | Mensaje genérico bajo el formulario; foco vuelve a contraseña |
| **Bloqueado** | Iris rojo atenuado; párpados a medio cerrar; **las marcas del anillo se apagan una a una durante los 30 s** | Contador regresivo visible en texto; botón deshabilitado. El tiempo lo dicta `retry_after_s` del servidor |

El anillo que se vacía como cuenta regresiva es el momento memorable del login: el mismo elemento del símbolo comunica el estado, sin añadir otro componente.

## 4.4 Composición de la pantalla

Escritorio:
```
┌──────────────────────────────────────────────────────────────┐
│                                                              │
│                       ( ojo, 160 px )                        │
│                           VISION                             │
│              Control de acceso · Escuela Militar             │
│                       de Ingeniería                          │
│                                                              │
│               ┌──────────────────────────────┐               │
│               │ Usuario o correo             │               │
│               └──────────────────────────────┘               │
│               ┌──────────────────────────[👁]┐               │
│               │ Contraseña                   │               │
│               └──────────────────────────────┘               │
│               [ ] Recordar usuario en este equipo            │
│               ┌──────────────────────────────┐               │
│               │        Iniciar sesión        │               │
│               └──────────────────────────────┘               │
│                  ¿Olvidaste tu contraseña?                   │
│                                                              │
│  (rejilla muy tenue de puntos que reacciona al cursor        │
│   con desplazamiento de profundidad de 2–4 px)               │
└──────────────────────────────────────────────────────────────┘
```

- Columna centrada de 360 px; todo cabe en 720 px de alto sin desplazamiento. En móviles el ojo se reduce a 112 px y el formulario ocupa el ancho con márgenes de 20 px; `100dvh` para evitar cortes por la barra del navegador.
- Fondo: color `--bg` liso con una rejilla de puntos al 4–6 % de opacidad. Sin degradados llamativos.
- Ambos temas; respeta `prefers-color-scheme` y permite cambiarlo.

## 4.5 Secuencia de entrada

Una sola secuencia orquestada al cargar (≈ 900 ms en total):
1. 0 ms — el ojo aparece cerrado y se abre (párpados 0 → 1, 380 ms).
2. 250 ms — wordmark y subtítulo aparecen con opacidad + 6 px hacia arriba.
3. 400 ms — campos y botón entran escalonados 50 ms entre sí.

No hay más animaciones de entrada en el resto del sistema salvo transiciones que responden a acciones (abrir diálogos, cambios de estado, notificaciones).

## 4.6 Formulario y accesibilidad

- Validación al salir del campo y al enviar: "Escribe tu usuario o correo", "Escribe tu contraseña".
- Mensaje de error único y genérico: "Usuario o contraseña incorrectos." Bloqueo: "Demasiados intentos. Vuelve a intentarlo en 27 s."
- Todos los estados del ojo tienen equivalente en texto dentro de una región `aria-live="polite"`; el color nunca es el único indicador.
- El ojo es decorativo para lectores de pantalla (`aria-hidden`), el estado se comunica con texto.
- Navegación completa por teclado, foco visible con anillo azul de 2 px.
- **Movimiento reducido** (`prefers-reduced-motion`): sin seguimiento del cursor, sin parpadeo, sin sacudida ni escaneo; los estados cambian solo por color con un fundido de 150 ms; la cuenta regresiva se muestra en texto y en el anillo sin animación continua.
- Mostrar/ocultar contraseña es un botón con `aria-pressed` y etiqueta "Mostrar contraseña".
