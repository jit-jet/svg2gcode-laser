# SVG to G-code Converter for Laser Engraving

A Python tool that converts SVG polygon files to GRBL-compatible G-code for laser engraving machines. This converter implements contour-aligned masked raster engraving with continuous scanlines for efficient laser engraving.

## Features

- Converts SVG polygon elements to laser engraving G-code
- Raster engraving with configurable line spacing
- Even-odd fill rule for complex polygon shapes
- Automatic polygon hierarchy detection (handles holes and nested shapes)
- Configurable laser power, feed rate, and travel speed
- Scale and positioning options
- Optional line numbers in G-code output

## Requirements

- **Python 3** (no additional dependencies - uses only standard library)

## Installation

No installation required! Just ensure you have Python 3 installed on your system.

## Usage

Basic command format:

```bash
python main.py input.svg -o output.gcode [options]
```

### Example Command

```bash
python main.py input.svg -o output.gcode -s 0.05 -f 5600 -p 156 --scale 0.26 -x 400 -y 400 --line-numbers
```

## Command-Line Arguments

| Argument | Short | Description | Default |
|----------|-------|-------------|---------|
| `input` | - | Input SVG file path (required) | - |
| `--output` | `-o` | Output G-code file path (required) | - |
| `--spacing` | `-s` | Line spacing in mm (distance between scanlines) | 0.1 |
| `--feed-rate` | `-f` | Engraving feed rate in mm/min | 3000 |
| `--power` | `-p` | Laser power S value (typically 0-1000) | 1000 |
| `--travel-speed` | `-t` | Rapid travel speed in mm/min | 6000 |
| `--scale` | - | Scale factor (e.g., 0.5 = half size, 2.0 = double size) | 1.0 |
| `--width` | `-x` | Workspace width in mm (centers design horizontally) | None |
| `--height` | `-y` | Workspace height in mm (centers design vertically) | None |
| `--line-numbers` | - | Add line numbers to G-code output (N10, N20, ...) | False |

## Parameter Explanation

- **Line spacing (`-s`)**: Controls the density of engraving lines. Smaller values (e.g., 0.05) create finer detail but take longer to engrave.
- **Feed rate (`-f`)**: The speed at which the laser moves during engraving. Higher values = faster engraving.
- **Laser power (`-p`)**: The S-value for laser intensity. Adjust based on your material and desired engraving depth.
- **Scale (`--scale`)**: Multiplies the design size. Use values < 1.0 to shrink, > 1.0 to enlarge.
- **Width/Height (`-x`, `-y`)**: Centers the design within specified workspace dimensions without scaling.

## SVG File Format

The converter processes SVG files containing `<polygon>` elements. The SVG should use polygon elements with a `points` attribute defining the polygon vertices.

Example SVG structure:
```xml
<svg>
  <polygon points="10,10 50,10 50,50 10,50"/>
</svg>
```

## Output Format

The generated G-code is compatible with GRBL-based laser engraving controllers and includes:
- G21 (metric units)
- G90 (absolute positioning)
- M4 (laser mode)
- Continuous scanlines with laser power modulation
- M5 (laser off) and M2 (program end)

## License

This project is provided as-is for laser engraving applications.

