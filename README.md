# Computer Vision AI — YOLO11n

An experimental computer-vision AI project built using **Ultralytics YOLO11n**. This project provides a basic object-detection platform that can be used as a starting point for further computer-vision development.

> **Note:** This is an early-stage implementation. Detection accuracy and performance are limited, and the system should be treated as a foundation for experimentation rather than a production-ready solution.

## Overview

This project uses the YOLO11n object-detection model to analyse visual input and identify objects within a scene.

The goal is to provide a simple starting point for integrating computer vision into other applications, experimenting with object detection, and developing more advanced AI-powered systems.

## Model

**YOLO11n (Ultralytics)**

YOLO11n is the lightweight variant of the YOLO11 model family. Its relatively small size makes it a useful starting point for real-time computer-vision experiments.

However, running object detection introduces additional computational overhead.

## Current Limitations

There are several limitations to be aware of:

- **Performance impact:** Running the model can noticeably reduce FPS, particularly on hardware with limited processing resources.
- **Detection accuracy:** Objects may be missed, incorrectly identified, or inconsistently detected.
- **Processing overhead:** Computer-vision inference requires additional CPU/GPU resources alongside the application being monitored.
- **Experimental implementation:** The current implementation is basic and has not been optimised for reliability or performance.

Detection results should not be treated as consistently accurate.

## Intended Use

This project is intended to act as a base platform for further development.

Potential areas of improvement include:

- Improving object-detection accuracy.
- Optimising inference performance to reduce FPS impact.
- Experimenting with different YOLO model variants.
- Improving detection consistency.
- Adding configurable detection settings.
- Exploring additional computer-vision capabilities.

## Getting Started

Clone the repository:

```bash
git clone <repository-url>
cd <repository-folder>
```

Install the project's dependencies:

```bash
pip install -r requirements.txt
```

Run the application using the appropriate entry-point script.

*Note: The exact installation and execution requirements depend on the current project configuration.*

## Disclaimer

This project is an experimental computer-vision implementation using YOLO11n. It is provided as a starting point for development and experimentation.

It is not intended to be a highly accurate or performance-optimised detection system in its current state.

**Contributions, modifications and further experimentation are encouraged.**
**PATCHED NO LONGER MOVES CURSOR DUE TO UBISOFT R6 ANITCHEAT UPDATE BLOCKING WINDOWS API MOUSE REQUESTS**
