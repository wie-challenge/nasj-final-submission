"""Create aggregate-only draft SVG plots from verified summary CSVs."""
from __future__ import annotations

import csv
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
TABLES = ROOT / "tables" / "verified_results"
OUT = Path(__file__).resolve().parent


def read_table(name: str) -> list[dict[str, str]]:
    with (TABLES / name).open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def svg_start(title: str, width: int, height: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{width/2}" y="34" text-anchor="middle" font-family="sans-serif" font-size="20" font-weight="600" fill="#172b3a">{escape(title)}</text>',
    ]


def text(x: float, y: float, label: str, size: int = 12, anchor: str = "start", fill: str = "#263746") -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-family="sans-serif" font-size="{size}" fill="{fill}">{escape(label)}</text>'


def save(name: str, items: list[str]) -> None:
    items.append("</svg>")
    (OUT / name).write_text("\n".join(items) + "\n", encoding="utf-8")


def bars_f1() -> None:
    rows = read_table("synthetic_f1.csv")
    w, h, left, top, chart_w, chart_h = 980, 500, 270, 75, 650, 320
    items = svg_start("Synthetic anomaly point F1", w, h)
    for tick in range(0, 11, 2):
        x = left + chart_w * tick / 10
        items.append(f'<line x1="{x}" y1="{top}" x2="{x}" y2="{top+chart_h}" stroke="#dce3e8"/>')
        items.append(text(x, top+chart_h+20, f"{tick/10:.1f}", 11, "middle"))
    group = chart_h / len(rows)
    for i, row in enumerate(rows):
        y = top + i * group + 6
        items.append(text(left-12, y+19, row["model"].replace("_", " "), 12, "end"))
        for offset, key, color in [(0, "internal_f1", "#3977a8"), (18, "external_f1", "#e07b39")]:
            value = float(row[key]); bw = chart_w * value
            items.append(f'<rect x="{left}" y="{y+offset}" width="{bw:.1f}" height="13" rx="2" fill="{color}"/>')
            items.append(text(left+bw+5, y+offset+11, f"{value:.3f}", 10))
    items.append(text(left+chart_w/2, 438, "Point F1", 13, "middle"))
    items.append('<rect x="640" y="465" width="12" height="12" fill="#3977a8"/>')
    items.append(text(658, 476, "Internal (4 participant clusters)", 11))
    items.append('<rect x="820" y="465" width="12" height="12" fill="#e07b39"/>')
    items.append(text(838, 476, "External (12 clusters)", 11))
    save("figure5_f1.svg", items)


def bars_validation_mae() -> None:
    rows = read_table("validation_mae.csv")
    w, h, left, top, chart_w, chart_h = 980, 430, 300, 78, 610, 265
    items = svg_start("Validation reconstruction MAE", w, h)
    maximum = 0.28
    for tick in range(0, 8):
        value = maximum * tick / 7
        x = left + chart_w * value / maximum
        items.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top+chart_h}" stroke="#dce3e8"/>')
        items.append(text(x, top+chart_h+20, f"{value:.2f}", 11, "middle"))
    colors = {
        "kumo_pretrained": "#a94b4b",
        "kumo_finetuned_epoch_4": "#7553a6",
    }
    group = chart_h / len(rows)
    for i, row in enumerate(rows):
        y = top + i * group + 7
        label = row["model"].replace("_", " ")
        items.append(text(left-12, y+16, label, 11, "end"))
        value = float(row["validation_participant_macro_mae"])
        color = colors.get(row["model"], "#3977a8")
        bw = chart_w * value / maximum
        items.append(f'<rect x="{left}" y="{y}" width="{bw:.1f}" height="18" rx="2" fill="{color}"/>')
        items.append(text(left+bw+5, y+14, f"{value:.4f}", 10))
    items.append(text(left+chart_w/2, 400, "Participant-macro MAE (adapter-scaled units; lower is better)", 12, "middle"))
    save("figure4_validation_mae.svg", items)


def forest(name: str, table: str, key: str, low: str, high: str, label_key: str, title: str, x_label: str, domain: tuple[float, float], zero: bool) -> None:
    rows = read_table(table)
    w, h, left, top, cw = 850, 360, 250, 70, 520
    lo0, hi0 = domain
    sx = lambda v: left + (float(v)-lo0)/(hi0-lo0)*cw
    items = svg_start(title, w, h)
    for tick in range(6):
        val = lo0 + (hi0-lo0)*tick/5
        x = sx(val)
        items.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top+len(rows)*48}" stroke="#e0e6eb"/>')
        items.append(text(x, top+len(rows)*48+22, f"{val:.2f}", 11, "middle"))
    if zero and lo0 < 0 < hi0:
        x = sx(0)
        items.append(f'<line x1="{x:.1f}" y1="{top-5}" x2="{x:.1f}" y2="{top+len(rows)*48}" stroke="#ad3f49" stroke-width="2" stroke-dasharray="5,4"/>')
    for i, row in enumerate(rows):
        y = top + i*48 + 20
        a, b, p = float(row[low]), float(row[high]), float(row[key])
        items.append(text(left-12, y+4, row[label_key].replace("_", " "), 12, "end"))
        items.append(f'<line x1="{sx(a):.1f}" y1="{y}" x2="{sx(b):.1f}" y2="{y}" stroke="#2b607a" stroke-width="3"/>')
        items.append(f'<line x1="{sx(a):.1f}" y1="{y-6}" x2="{sx(a):.1f}" y2="{y+6}" stroke="#2b607a" stroke-width="2"/>')
        items.append(f'<line x1="{sx(b):.1f}" y1="{y-6}" x2="{sx(b):.1f}" y2="{y+6}" stroke="#2b607a" stroke-width="2"/>')
        items.append(f'<circle cx="{sx(p):.1f}" cy="{y}" r="5" fill="#2b607a"/>')
    items.append(text(left+cw/2, 335, x_label, 13, "middle"))
    save(name, items)


def ablation() -> None:
    rows = read_table("motion_ablation.csv")
    w, h, left, top, cw, ch = 800, 420, 100, 75, 620, 245
    vals = [float(r[k]) for r in rows for k in ("motion_conditioned_mae", "physiology_only_mae")]
    lo, hi = min(vals)-.002, max(vals)+.002
    sy = lambda v: top+ch-(v-lo)/(hi-lo)*ch
    xs = [270, 550]
    items = svg_start("Motion-conditioning ablation: validation MAE", w, h)
    for j in range(5):
        val=lo+(hi-lo)*j/4; y=sy(val)
        items.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left+cw}" y2="{y:.1f}" stroke="#e0e6eb"/>')
        items.append(text(left-10,y+4,f"{val:.3f}",11,"end"))
    colors=["#3977a8","#e07b39","#6b477c"]
    for i,row in enumerate(rows):
        a=float(row["motion_conditioned_mae"]); b=float(row["physiology_only_mae"])
        items.append(f'<line x1="{xs[0]}" y1="{sy(a):.1f}" x2="{xs[1]}" y2="{sy(b):.1f}" stroke="{colors[i]}" stroke-width="2.5"/>')
        items.append(f'<circle cx="{xs[0]}" cy="{sy(a):.1f}" r="5" fill="{colors[i]}"/><circle cx="{xs[1]}" cy="{sy(b):.1f}" r="5" fill="{colors[i]}"/>')
        items.append(text(690, 100+i*22, f"Seed {row['seed']}", 11, fill=colors[i]))
    items += [text(xs[0], 345, "Motion conditioned", 12, "middle"), text(xs[1], 345, "Physiology only", 12, "middle"), text(400, 395, "Three paired seeds; descriptive validation endpoint only", 11, "middle")]
    save("figure8_ablation.svg", items)


def latency() -> None:
    rows=read_table("resource_benchmark.csv")
    w,h,left,top,cw,ch=820,450,95,75,650,270
    lo,hi=2.8,4.5
    sy=lambda v:top+ch-(v-lo)/(hi-lo)*ch
    items=svg_start("Fine-tuned Kumo inference latency",w,h)
    for tick in range(4):
        exponent=lo+(hi-lo)*tick/3; val=10**exponent; y=sy(exponent)
        items.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left+cw}" y2="{y:.1f}" stroke="#e0e6eb"/>')
        items.append(text(left-10,y+4,f"{val:,.0f}",11,"end"))
    ycad=sy(__import__('math').log10(5000))
    items.append(f'<line x1="{left}" y1="{ycad:.1f}" x2="{left+cw}" y2="{ycad:.1f}" stroke="#b23a48" stroke-width="2" stroke-dasharray="6,4"/>')
    items.append(text(left+cw-2,ycad-7,"5 s cadence",11,"end", "#a62e3b"))
    for i,row in enumerate(rows):
        x=200+i*205
        for offset,key,color in [(-21,"mean_latency_ms","#447c69"),(21,"p95_latency_ms","#8db5a5")]:
            val=float(row[key]); y=sy(__import__('math').log10(val)); bh=top+ch-y
            items.append(f'<rect x="{x+offset}" y="{y:.1f}" width="34" height="{bh:.1f}" fill="{color}"/>')
        items.append(text(x,365,row["device"],12,"middle"))
    items += ['<rect x="520" y="400" width="12" height="12" fill="#447c69"/>',text(538,411,"Mean",11),'<rect x="590" y="400" width="12" height="12" fill="#8db5a5"/>',text(608,411,"p95",11),text(420,440,"Log scale; 2 warmups and 8 measured windows/configuration",10,"middle")]
    save("figure9_latency.svg",items)


if __name__ == "__main__":
    bars_validation_mae()
    bars_f1()
    forest("figure6_paired_ci.svg", "paired_external_f1.csv", "kumo_minus_comparator_f1", "ci95_lower", "ci95_upper", "comparator", "External paired F1 difference", "Fine-tuned Kumo − comparator (95% CI)", (-0.13,0.06), True)
    forest("figure7_natural_flags.svg", "natural_flag_fraction.csv", "participant_macro_fraction", "ci95_lower", "ci95_upper", "protocol", "Natural protocol flag fractions", "Participant-macro fraction of valid windows flagged (95% CI)", (0.4,1.0), False)
    ablation()
    latency()
