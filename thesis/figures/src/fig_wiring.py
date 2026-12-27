"""Figure "wiring": the drone's connections, drawn by hand. python3 thesis/figures/src/fig_wiring.py [out.png]"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

POWER, DATA, REST = "#e34948", "#2a78d6", "#6B6B6B"
W, H, DX, X0 = 0.97, 0.56, 1.335, 0.02  # box, distance of the columns (inch)
ROWS = {1: 2.36, 2: 1.26, 3: 0.06}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7})


def main(out):
    fig = plt.figure(figsize=(6.34, 2.96))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 6.34), ax.set_ylim(0, 2.96), ax.axis("off")
    box = {}

    def put(key, col, row, title, text=""):
        x, y = X0 + col * DX, ROWS[row]
        ax.add_patch(FancyBboxPatch((x, y), W, H, boxstyle="round,pad=0,rounding_size=0.04", fc="#F3F3F3", ec="#8A8A8A", lw=0.8))
        ax.text(x + W / 2, y + H / 2, title + ("\n" + text if text else ""), ha="center", va="center", linespacing=1.25, fontsize=7)
        box[key] = (x, y)

    def at(key, side, shift=0.0):
        x, y = box[key]
        return {"l": (x, y + H / 2 + shift), "r": (x + W, y + H / 2 + shift), "t": (x + W / 2 + shift, y + H), "b": (x + W / 2 + shift, y)}[side]

    def line(points, colour, lw=1.5, both=False, dashed=False):
        x, y = zip(*points)
        if len(points) > 2:
            ax.plot(x[:-1], y[:-1], color=colour, lw=lw, solid_capstyle="round", solid_joinstyle="round", ls="--" if dashed else "-")
        ax.annotate("", xy=points[-1], xytext=points[-2], arrowprops=dict(arrowstyle="<|-|>" if both else "-|>", color=colour, lw=lw, shrinkA=0, shrinkB=0, mutation_scale=8, ls="--" if dashed else "-"))

    def label(x, y, text, ha="center", va="center"):
        ax.text(x, y, text, ha=ha, va=va, fontsize=7, linespacing=1.15)

    put("board", 2, 1, "Power board", "(X500 V2)")
    put("bat", 0, 2, "4S LiPo", "5000 mAh")
    put("pm", 1, 2, "Power module", "PM02")
    put("jet", 2, 2, "Jetson Orin Nano", "Super: VLM, VIO,\nflight program")
    put("cam", 3, 2, "RealSense D435i", "colour, depth,\ninfrared, IMU")
    put("esc", 4, 2, "4 motor", "controllers\n+ motors")
    put("gps", 1, 3, "M10 GPS", "(not used\nindoors)")
    put("fc", 2, 3, "Pixhawk 6C", "PX4")
    put("rad", 3, 3, "Telemetry radio", "433 MHz")
    put("qgc", 4, 3, "Laptop: arming,", "emergency stop")

    line([at("bat", "r"), at("pm", "l")], POWER)
    label((at("bat", "r")[0] + at("pm", "l")[0]) / 2, at("pm", "t")[1] + 0.1, "XT90 to XT60")
    a, b = at("pm", "t"), at("board", "l")
    line([a, (a[0], b[1]), b], POWER)
    label(a[0] - 0.05, b[1] - 0.2, "XT60", ha="right")
    line([at("board", "b"), at("jet", "t")], POWER)
    label(at("board", "b")[0] + 0.07, (at("board", "b")[1] + at("jet", "t")[1]) / 2, "XT30 to barrel plug\n5.5 x 2.5 mm", ha="left")
    a, b = at("board", "r"), at("esc", "t")
    line([a, (b[0], a[1]), b], POWER)
    label(b[0] - 0.05, a[1] - 0.2, "4 x XT30", ha="right")
    gap = (ROWS[2] + ROWS[3] + H) / 2
    a, b = at("pm", "b"), at("fc", "t", -0.34)
    line([a, (a[0], gap), (b[0], gap), b], POWER)
    label(a[0] - 0.05, gap + 0.14, "5.2 V and\nbattery state", ha="right")
    line([at("cam", "l"), at("jet", "r")], DATA)
    label((at("cam", "l")[0] + at("jet", "r")[0]) / 2, at("jet", "r")[1] + 0.1, "USB 3")
    line([at("jet", "b"), at("fc", "t")], DATA, both=True)
    label(at("jet", "b")[0] + 0.07, gap + 0.13, "USB: commands, positions", ha="left")
    a, b = at("fc", "t", 0.34), at("esc", "b")
    line([a, (a[0], gap - 0.09), (b[0], gap - 0.09), b], REST, lw=1.0)
    label(b[0] - 0.05, gap + 0.02, "speed of each motor", ha="right")
    line([at("gps", "r"), at("fc", "l")], REST, lw=1.0, dashed=True)
    line([at("fc", "r"), at("rad", "l")], DATA, both=True)
    label((at("fc", "r")[0] + at("rad", "l")[0]) / 2, at("rad", "l")[1] - 0.1, "serial")
    line([at("rad", "r"), at("qgc", "l")], DATA, both=True, dashed=True)
    label((at("rad", "r")[0] + at("qgc", "l")[0]) / 2, at("rad", "l")[1] - 0.1, "radio")
    fig.savefig(out, dpi=400)
    return fig


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..", "fig_wiring.png"))
