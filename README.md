# Near-infrared Pulsed LiDAR

A homemade 905 nm pulsed time-of-flight lidar built on two half-size perfboards: the
circuits, their simulations, a **perfboard layout checker and renderer**, and the scripts
used to range real targets with a bench oscilloscope. Built for PHYS 475 (University of
Hawaiʻi at Mānoa), December 2026.

![Concept](figures/lidar_concept.png)

The transmitter fires a ~60 ns, ~6 A pulse through a PL90AT03 laser diode about 1000
times a second. A 100 mm Fresnel lens collimates it. The receiver's identical lens focuses
the echo onto a BPW34 photodiode, and a transimpedance amplifier (gain ≈ 1.5 MΩ, bandwidth
≈ 1.2 MHz) turns it into a voltage for the scope. The range follows from the delay:

![Time of flight](figures/lidar_tof.png)

## Boards

| Transmitter | Receiver |
|---|---|
| ![Transmitter perfboard layout](figures/tx_layout.png) | ![Receiver perfboard layout](figures/rx_layout.png) |

| Board | Circuit |
|---|---|
| Transmitter | resistor-divider 10 V rail, NE555 gate driver (≈ 1 kHz), IRFZ44N switch, 22 nF bank, PL90AT03 laser, 0.167 Ω current sense (1 V = 6 A) |
| Receiver | divider 5 V rail and 2.5 V reference, BPW34 + AD823 transimpedance amp (100 kΩ), 2N2222 gain stage (×16), emitter-follower buffer, output high-pass |

Full schematics and parts tables: [`schematics/lidar_build_schematics.pdf`](schematics/lidar_build_schematics.pdf).

## The perfboard layout checker

`code/perfboard_layout.py` describes each board as data: every part, the hole each lead goes
in (row letter + column, as printed on an Adafruit half-size Perma-Proto), and the net each
lead should be on, plus wires and solder bridges. For example:

```python
P("Rg", "rflat", "10 Ω", [("1", "H10", "OUT"), ("2", "H14", "G")], "Lies flat over H11-H13."),
```

Running it checks every board:

```
python3 code/perfboard_layout.py
tx-flat    : 26 parts, 10 wires, 1 bridges -> OK
rx-flat    : 28 parts, 15 wires, 0 bridges -> OK
```

- **Connectivity:** merges strips, rails, wires and bridges into conductors and compares
  them with the schematic netlist, so it catches opens and shorts.
- **One lead per hole:** unless a hole is explicitly marked as shared.
- **Physical model:** real body sizes and lead spans catch collisions, parts over mounting
  holes, and tall parts that could clip the laser cone.
- **Back side:** bare leads on the back must not cross pads of another net.

`code/perfboard_page.py` draws the top view and the mirrored bottom view from the same data,
plus parts tables and build steps, into `sims/perfboard/lidar_perfboards.html` and one SVG
per view. The drawings therefore cannot disagree with the checked layout.

**What it is not:** an autorouter. Placement is chosen by hand and iterated against the
checker. The board geometry and part types are
those used in this project; adding a new layout on the same board means adding a new
board entry.

## Repository layout

| Path | Contents |
|---|---|
| `code/perfboard_layout.py`, `perfboard_page.py` | layout data, checker, renderer |
| `code/sim_*.py`, `export_*.py`, `performance.py`, `optics_sim.py` | ngspice / LTspice simulations, performance and optics estimates |
| `code/gds1022_grab.py`, `scan.py`, `sweep.py` | GW Instek GDS-1022 capture over USB, step-and-stare and hand-held angular sweeps |
| `code/calibration/` | FWHM-centre timing analysis and range calibration |
| `code/concept_fig.py`, `concept_tof_fig.py`, `slide_boards.py`, `readme_figs.py` | talk and README figures |
| `sims/` | LTspice `.asc` / ngspice `.cir` netlists, perfboard drawings |
| `schematics/` | circuitikz source and PDF |
| `data/` | every capture from the measurements below; see [Data](#data) |

## Results (December 2026)

### Range calibration

![Calibration](figures/calibration.png)

Each echo is normalized to its peak and timed at the centre of its full width at half
maximum, measured from the laser's 50 % edge. This removes the bias from echo amplitude
(a stronger echo crosses a fixed threshold earlier). Three targets at known distances
(24 in, 290 in and a 9.455 m wall) give **delay = 432.7 ns + 7.37 ns/m × d**, with residuals
under 1 ns. The fitted slope is about 10 % steeper than 2/c; the offset is the fixed delay of
the electronics, cables and tubes.

### Ranging real targets

Aimed by hand with the large receiver aperture, the chemistry building measured
**≈ 78 m** and the geophysics building **≈ 42 m**.

### Angular sweeps

![Sweeps](figures/sweeps.png)

`code/sweep.py` counts down out loud, ticks once a second while the lidar is swept by
hand from −45° to +45° over 18 s, and pulls about 3 frames a second from the scope. Each
frame's angle comes from its time stamp. Every dot is one echo, placed at its angle and
calibrated range, so the building faces show up as continuous walls at 40–80 m. Each sweep
also has an interactive page in `data/scan_<name>.html`.

## Data

All captures are from a GW Instek GDS-1022 (CH1 = receiver output, CH2 = laser current via
R_sense, 10 ns per sample, 4000 points). `data/run_log.csv` lists every run with its distance,
receiver aperture, averaging mode and notes.

| Files | Contents |
|---|---|
| `<run>_NN_ch1.csv`, `_ch2.csv` | one capture per file: `time_s, counts, volts` (header comment gives V/div and dt) |
| `<run>_NN_ch*.bin` | the same captures as raw scope blocks |
| `wall9p455m*`, `d24in_small_avg16`, `d290in_medium_avg16` | calibration targets at 9.455 m, 24 in and 290 in |
| `chem_large_avg16`, `geo_large_avg16` | the chemistry and geophysics buildings |
| `clouds_*`, `sky_*`, `dark_*` | sky and cloud tests with covered-receiver and laser-blocked controls |
| `sweep_<name>.csv` | one row per sweep frame: `t_s, angle_deg, delay_ns, range_m, range_2c_m, peak_V` |
| `sweep_<name>/frame_NNN_ch1.bin` | the raw frames of that sweep |
| `scan_<name>.html` | interactive map of that sweep |

## Requirements

Python 3 with numpy, matplotlib and Pillow; ngspice for the simulations. The scope scripts
talk to the GDS-1022's USB serial port directly (no extra packages, macOS/Linux).
`slide_boards.py` uses macOS Quick Look (`qlmanage`) to rasterize SVGs.

## License

MIT
