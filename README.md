# 🧠 NOVA Brain — Laboratorio de Redes Neuronales

![Platform](https://img.shields.io/badge/Plataforma-Windows%20%7C%20macOS%20%7C%20Linux-0ea5e9?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.9%2B%20(Cero%20Deps%20Obligatorias)-22c55e?style=flat-square)
![Offline](https://img.shields.io/badge/Modo%20Offline-100%25%20Aut%C3%B3nomo%20HTML5-a855f7?style=flat-square)
![Project](https://img.shields.io/badge/Proyecto%20Activo-Manejo%20Aut%C3%B3nomo%20500m-38bdf8?style=flat-square)
![License](https://img.shields.io/badge/Licencia-MIT-f59e0b?style=flat-square)

**NOVA Brain** es una aplicación de escritorio modular y autocontenida para centralizar, inspeccionar y comparar proyectos de redes neuronales (visión por computador, conducción autónoma, aprendizaje por imitación y aprendizaje por refuerzo), junto con un módulo global transparente de control de costos en **Créditos de IA**.

Funciona **100 % sin conexión a internet**, sin dependencias obligatorias y con lanzadores de **1 clic** para Windows, macOS y Linux.

---

## 🚀 Inicio en 1 Clic (Windows, macOS y Linux)

Descarga o descomprime `NOVA_Brain_Desktop.zip` (o clona este repositorio) y haz doble clic según tu sistema operativo:

| Sistema Operativo | Lanzador 1-Clic | Comportamiento Automático |
| :--- | :--- | :--- |
| **Windows** | `NOVA_Brain_Windows.bat` | Detecta `py` / `python`, abre ventana de escritorio (`pywebview` o modo `--app` sin barras). Si no hay Python instalado, abre `dist\nova_brain.html` en tu navegador automáticamente. |
| **macOS** | `NOVA_Brain_Mac.command` | Inicia `launch_nova_brain.py` con `python3` (o hace *fallback* automático con `open dist/nova_brain.html`). |
| **Linux** | `NOVA_Brain_Linux.sh` | Inicia `launch_nova_brain.py` con `python3` (o hace *fallback* automático con `xdg-open dist/nova_brain.html`). |

### Ejecución por Terminal (Opcional)

```bash
python3 launch_nova_brain.py
```

Opciones avanzadas del lanzador:

```bash
python3 launch_nova_brain.py --port 8765
python3 launch_nova_brain.py --mode browser
python3 launch_nova_brain.py --mode webview        # Requiere: pip install pywebview
python3 launch_nova_brain.py --mode server-only --port 8888
```

### Apertura Directa Sin Servidor (Cero Instalación)

También puedes abrir directamente el archivo autónomo en Chrome, Edge, Brave, Firefox o Safari:

```text
dist/nova_brain.html
```

Todos los videos H.264 HD (20 simulaciones de 500 m), telemetría cuadro a cuadro, radar táctico BEV, métricas de percepción en lluvia y el libro de costos en Créditos de IA están embebidos en un único archivo HTML5.

---

## 🚗 Proyecto Activo: Manejo Autónomo (`road-pilot`)

Sistema completo de conducción autónoma de extremo a extremo evaluado con **cero fuga de ground truth** (100 % percepción neuronal en vivo `RoadNetMultiTask` bajo lluvia progresiva `0 % → 100 %`):

- **📈 Progreso y Fases (7 Hitos + Mejora 500 m):** evolución completa desde Percepción Base (9 clases) → HD 12 Clases → Lluvia Progresiva 500 m (`best_rain.pt`) → Fase 2 Híbrido → Fase 3 BC+DAgger v1 → Fase 4 PPO (RL) → Fase 3.5 DAgger Refinado, destacando el salto en completitud de rutas de 500 m.
- **🎬 Simulaciones 500 m por Fase (20 Videos HD `640×400`):** reproductor interactivo con capas en vivo (cajas de 12 clases, distancias 3D, carril guía), línea de tiempo `0 m → 500 m` con gradiente de lluvia, radar táctico 2D (BEV), medidor de lluvia/agarre, volante SVG animado y comparación Política vs Experto.
- **📊 Benchmark Amplio (5 × 500 m = 2,500 m por Fase):** matriz comparativa completa across 5 escenarios continuos (`urbano_cebra_lluvia`, `semaforos_pare_tormenta`, `obra_adelantamiento_mojado`, `autopista_3carriles_mixto`, `curvas_montana_tormenta`) + desglose por nivel de lluvia (`Seco`, `Llovizna`, `Lluvia`, `Tormenta`).
- **👁️ Percepción HD (12 Clases + Lluvia):** comparativa antes/después del fine-tuning de lluvia por clase (`mAP@0.5`, `mIoU`, error lateral y distancia 3D) y galería HD sin pixelado.
- **💳 Módulo Global — Costos en Créditos de IA (10 Fases):** libro transparente de consumo estimado en las 10 etapas del proyecto con tarifas públicas de diciembre 2026 (`Gemini 4 Neon`, `Gemini 4 Hydrogen`, `Gemini 4 Carbon` y referencia `Claude Opus`), selector de prompt caching y conversión editable a Créditos de IA, USD y COP.

---

## 📦 Empaquetado para PC (`NOVA_Brain_Desktop.zip`)

Para regenerar el archivo ZIP portátil listo para compartir o descargar:

```bash
python3 package_desktop.py --output ../NOVA_Brain_Desktop.zip
```

El empaquetador incluye los 3 lanzadores de escritorio, el bundle autónomo `dist/nova_brain.html`, todos los JSON de proyectos/métricas/costos, las 20 telemetrías y los 20 videos HD MP4, preservando permisos ejecutables en macOS/Linux y verificando integridad con `zipfile.testzip()`.

---

## 🧩 Cómo Agregar un Nuevo Proyecto de Red Neuronal

**NOVA Brain** lee `projects/projects.json` para poblar la barra lateral bajo **PROYECTOS DE IA**. Para integrar una nueva red neuronal:

1. Crea una carpeta para sus datos: `projects/<id-del-proyecto>/`.
2. Registra el proyecto dentro del arreglo `projects` en `projects/projects.json`:

```json
{
  "id": "vision-medica",
  "name": "Segmentación Médica 3D",
  "short_name": "Visión Médica",
  "icon": "🧠",
  "status": "active",
  "status_label": "Activo · Fase 1",
  "version": "v1.0",
  "category": "Visión Computacional",
  "description": "Segmentación volumétrica 3D con U-Net y evaluación Dice/IoU.",
  "data_dir": "projects/vision-medica",
  "tags": ["U-Net 3D", "PyTorch", "MRI"]
}
```

3. Reconstruye el paquete autónomo desde el repositorio de entrenamiento (`road-pilot`):

```bash
python3 -m road_pilot.viz.nova_brain_builder
```

---

## 🗂️ Estructura del Repositorio

```text
nova-brain/
├── NOVA_Brain_Windows.bat        # Lanzador 1-clic para Windows (con fallback HTML)
├── NOVA_Brain_Mac.command        # Lanzador 1-clic para macOS (con fallback HTML)
├── NOVA_Brain_Linux.sh           # Lanzador 1-clic para Linux (con fallback HTML)
├── launch_nova_brain.py          # Servidor local Byte-Range + ventana desktop/app
├── package_desktop.py            # Generador verificado de NOVA_Brain_Desktop.zip
├── requirements.txt              # Cero dependencias obligatorias (pywebview opcional)
├── LICENSE                       # Licencia MIT
├── .gitignore                    # Reglas limpias para Git
├── README.md                     # Documentación principal
├── dist/
│   └── nova_brain.html           # Bundle HTML5 100 % autónomo (con videos + telemetría)
└── projects/
    ├── projects.json             # Registro modular de proyectos de IA
    └── manejo-autonomo/
        ├── ai_costs.json         # Libro de Créditos de IA (10 fases completas)
        ├── metrics_summary.json  # Métricas consolidadas de las 7 etapas + benchmarks 500 m
        ├── videos/               # 20 videos originales MP4 H.264 HD (4 fases × 5 rutas × 500 m)
        └── telemetry/            # 20 archivos JSON de telemetría cuadro a cuadro
```

---

## 📄 Licencia

Distribuido bajo la licencia **MIT**. Consulta el archivo [`LICENSE`](LICENSE) para más detalles.
