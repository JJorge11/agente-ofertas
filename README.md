# 🔎 Agente de ofertas laborales

Agente que busca ofertas de trabajo en tecnología en Chile, las **evalúa con un LLM (Claude)** contra
un CV y un perfil de búsqueda, y envía al teléfono **solo las que valen la pena**, por Telegram (con
botones para responder) y/o correo. Corre solo, dos veces al día, con GitHub Actions.

Las respuestas del usuario (👍 / 👎 / ✅) se guardan y se usan para calibrar las evaluaciones
siguientes.

## Arquitectura

```mermaid
flowchart LR
    A[GitHub Actions<br/>cron 2x/día] --> B[Recolectar<br/>Get on Board API · JSearch]
    B --> C[Deduplicar<br/>SQLite]
    C --> D[Filtro previo<br/>reglas, sin IA]
    D --> E[Evaluación LLM<br/>Claude · salida estructurada]
    E -->|puntaje ≥ umbral| F[Notificar<br/>Telegram · correo]
    F --> G[Usuario responde<br/>👍 👎 ✅]
    G -->|próxima ejecución| C
```

| Etapa | Detalle |
|---|---|
| **Recolección** | API pública de [Get on Board](https://www.getonbrd.com) (sin clave), con paginación y ventana de 30 días. Opcional: [JSearch](https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch) (Google for Jobs). |
| **Filtro previo** | Reglas por título, seniority y relevancia: descarta lo obvio antes de gastar en IA (~70% de las ofertas). |
| **Evaluación** | Claude recibe CV + perfil (con *prompt caching*) y la oferta; responde con un esquema Pydantic: puntaje 0-100, veredicto, razones, alertas, renta convertida a CLP líquidos. |
| **Aprendizaje** | Las últimas decisiones del usuario se incluyen como ejemplos en cada evaluación. |
| **Notificación** | Telegram con botones inline (las respuestas se leen con `getUpdates` en la siguiente ejecución) y resumen HTML por correo. |
| **Memoria** | SQLite. En GitHub se guarda **cifrada** (AES-256, PBKDF2) como `ofertas.db.enc`. |

**Costo:** con `claude-haiku-5-5` (por defecto) cada evaluación cuesta ~US$0,0007; un mes completo, centavos.
Get on Board, Telegram, Gmail y GitHub Actions son gratis.

## Privacidad (diseñado para repositorio público)

| Dato | Dónde vive |
|---|---|
| Claves (Claude, Telegram, correo) | `.env` local · GitHub Secrets |
| CV y perfil de búsqueda | `cv.md` / `perfil.md` locales (en `.gitignore`) · Secrets `CV_MD` / `PERFIL_MD` |
| Historial de ofertas y decisiones | `ofertas.db` local · en el repo solo cifrado (`ofertas.db.enc`) |
| Logs de Actions | Solo totales: nunca títulos, empresas, puntajes ni correos |

Los Secrets no se copian al clonar ni al hacer fork, y el workflow borra los datos personales de la
máquina al terminar.

## Estructura

```
main.py           Orquestación del flujo
fuentes/          Conectores (Get on Board, JSearch)
filtros.py        Filtro previo por reglas
evaluador.py      Evaluación con Claude (salida estructurada)
notificar.py      Telegram (botones) y correo
db.py             Memoria SQLite
perfil.ejemplo.md Plantilla del perfil de búsqueda
cv.ejemplo.md     Plantilla del CV
.github/workflows/buscar-ofertas.yml   Ejecución programada
```

## Usarlo con tus propios datos

### 1. Local
```bash
pip install -r requirements.txt
cp .env.example .env              # completa tus claves
cp cv.ejemplo.md cv.md            # pega tu CV
cp perfil.ejemplo.md perfil.md    # define qué buscas
python main.py --dry-run          # prueba gratis: busca y filtra, sin IA
```

**Telegram:** crea un bot con [@BotFather](https://t.me/BotFather), pon el token en `.env`, escríbele
"hola" y ejecuta `python main.py --chat-id`. Prueba con `python main.py --prueba-telegram`.

Luego, la ejecución real: `python main.py`.

### 2. Automatizado con GitHub Actions
Con [GitHub CLI](https://cli.github.com), desde la carpeta del proyecto:

```bash
gh secret set ANTHROPIC_API_KEY
gh secret set TELEGRAM_TOKEN
gh secret set TELEGRAM_CHAT_ID
gh secret set CV_MD < cv.md
gh secret set PERFIL_MD < perfil.md
gh secret set DB_PASSWORD          # contraseña larga; guárdala en un gestor de contraseñas
```

Después: pestaña **Actions → Buscar ofertas → Run workflow**.

**Al editar tu CV o perfil**, vuelve a cargar el Secret:
```bash
gh secret set CV_MD < cv.md
gh secret set PERFIL_MD < perfil.md
```

**Llevar tu memoria local a GitHub** (opcional, para no recibir de nuevo ofertas ya vistas):
```bash
openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -in ofertas.db -out ofertas.db.enc
```
(usa la misma contraseña que en `DB_PASSWORD`, y sube `ofertas.db.enc`).

## Configuración

| Variable | Por defecto | Para qué |
|---|---|---|
| `MODELO` | `claude-haiku-5-5` | `claude-sonnet-5-5` / `claude-opus-5-5` para más criterio |
| `ESFUERZO` | `medium` | Cuánto razona el modelo antes de puntuar (`low` / `medium` / `high`) |
| `UMBRAL` | `60` | Puntaje mínimo para notificar |
| `MAX_DIAS` | `30` | Antigüedad máxima de las ofertas |
| `MAX_EVALUACIONES` | `40` | Tope de evaluaciones con IA por ejecución |

Las búsquedas están en `CONSULTAS` (Get on Board) y `GRUPOS_JSEARCH` (JSearch, rotan cada día) en
`main.py`; las reglas del filtro en `filtros.py`.

## Próximos pasos
- Leer alertas de LinkedIn / Laborum / Computrabajo desde Gmail.
- Notificaciones por WhatsApp (Cloud API de Meta).
- Carta de presentación generada para las ofertas marcadas 👍.
