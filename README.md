# Computer Vision AI — YOLO26n

An experimental computer-vision project built using **Ultralytics YOLO26n**. The project provides a basic object-detection foundation for analysing visual input and experimenting with real-time computer vision.

> [!WARNING]
> **Current compatibility limitation:** Cursor movement is no longer functional in the patched version. Following a Rainbow Six Siege anti-cheat update, Ubisoft's anti-cheat blocks the Windows API mouse requests used by the project.
>
> The detection component can be explored independently, but the original cursor-control functionality should not be considered operational.

## Overview

This project explores the integration of computer vision into a real-time application using the YOLO26n object-detection model.

The system analyses visual input and attempts to identify objects within a scene. It serves as an experimental foundation for further development, rather than a finished or production-ready computer-vision solution.

The primary focus is providing a starting platform for object detection and exploring the performance considerations involved in running AI inference alongside another application.

## Model

**YOLO26n — Ultralytics**

YOLO26n is the model used for object detection.

The implementation uses a lightweight model configuration as a starting point for experimentation. However, model inference introduces additional processing overhead, which can affect the performance of the application being monitored.

## Current Features

- YOLO26n-based object detection.
- Visual input analysis.
- Experimental real-time detection pipeline.
- Foundation for further computer-vision development.

## Known Limitations

The current implementation has several limitations:

- **Detection accuracy:** Objects can be missed, incorrectly classified or inconsistently detected.
- **FPS impact:** Running inference can noticeably reduce application performance.
- **Processing overhead:** Detection requires additional CPU/GPU resources.
- **Cursor movement:** No longer functional following the Rainbow Six Siege anti-cheat update.
- **Experimental implementation:** The detection pipeline has not been fully optimised for reliability, accuracy or performance.

Detection results should not be treated as consistently accurate.

## Development Opportunities

Potential areas for future development include:

- Improving object-detection accuracy.
- Reducing inference latency and FPS impact.
- Experimenting with alternative YOLO model configurations.
- Improving detection consistency.
- Adding configurable detection settings.
- Improving visualisation of detection results.
- Measuring performance across different hardware configurations.

## Getting Started

Clone the repository:

```bash
git clone <repository-url>
cd <repository-folder>
```

Install the dependencies:

```bash
pip install -r requirements.txt
```

Run the application using its configured entry-point script.

**Note:** The exact installation requirements and execution command depend on the repository's current configuration.

## Disclaimer

This project is an experimental computer-vision implementation using YOLO26n.

It is provided as a foundation for learning, experimentation and further development. It is not a production-ready detection system, and its current detection accuracy and performance are limited.

Cursor movement functionality is not operational in the patched version due to the Rainbow Six Siege anti-cheat update.

**Contributions, modifications and further experimentation are welcome.**
