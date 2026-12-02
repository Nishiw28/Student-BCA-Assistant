"""
Pure-Python Mermaid Diagram Parser & High-DPI PNG Renderer for PDFs.
Uses Matplotlib (Agg backend) to render Mermaid flowcharts (TD/LR) and
sequence diagrams into crisp, readable, non-overlapping PNG images
embedded directly inside downloadable study notes PDFs.
"""

import io
import re
import textwrap
from collections import defaultdict, deque

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


NAVY = "#1a237e"
SLATE = "#1e293b"
ACCENT = "#ff6f00"
BOX_BG = "#eef2ff"
ACCENT_BG = "#fff7ed"
SUBGRAPH_BG = "#f8fafc"
BORDER_SUBTLE = "#94a3b8"


def _strip_quotes(label):
    s = (label or "").strip()
    if len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        s = s[1:-1]
    return s.replace("<br/>", "\n").replace("<br>", "\n").strip()


def _parse_node_token(token):
    """Parses tokens like `A[User Query]`, `B(Process)`, `C{Decision}`, `D[(SQLite DB)]`, or `A`."""
    t = token.strip()
    patterns = [
        r'^([A-Za-z0-9_]+)\s*\[\((.+)\)\]$',   # DB cylinder A[(Label)]
        r'^([A-Za-z0-9_]+)\s*\(\((.+)\)\)$',   # Circle A((Label))
        r'^([A-Za-z0-9_]+)\s*\[\[(.+)\]\]$',   # Subroutine A[[Label]]
        r'^([A-Za-z0-9_]+)\s*\[(.+)\]$',       # Rect A[Label]
        r'^([A-Za-z0-9_]+)\s*\((.+)\)$',       # Round A(Label)
        r'^([A-Za-z0-9_]+)\s*\{(.+)\}$',       # Diamond A{Label}
    ]
    for idx, pat in enumerate(patterns):
        m = re.match(pat, t)
        if m:
            nid = m.group(1).strip()
            lbl = _strip_quotes(m.group(2))
            shape = "diamond" if idx == 5 else ("accent" if idx in (0, 1) else "rect")
            return nid, lbl, shape
    nid = re.sub(r"[^A-Za-z0-9_]", "_", t) or "N"
    return nid, t, "rect"


def _parse_flowchart(code):
    """Parses Mermaid flowchart/graph TD/LR statements into nodes, edges, and direction."""
    lines = [ln.strip().rstrip(";").strip() for ln in (code or "").splitlines() if ln.strip() and not ln.strip().startswith("%%")]
    direction = "TD"
    nodes = {}       # id -> {'label': str, 'shape': str}
    node_order = []
    edges = []       # (src, dst, label)

    def ensure_node(nid, lbl=None, shape="rect"):
        if nid not in nodes:
            nodes[nid] = {"label": lbl or nid, "shape": shape}
            node_order.append(nid)
        else:
            if lbl and (nodes[nid]["label"] == nid or len(lbl) > len(nodes[nid]["label"])):
                nodes[nid]["label"] = lbl
            if shape != "rect":
                nodes[nid]["shape"] = shape

    edge_re = re.compile(
        r'^(.+?)\s*(?:'
        r'-->\|([^|]+)\||'
        r'-\.\->\|([^|]+)\||'
        r'==>\|([^|]+)\||'
        r'--\|([^|]+)\|-->|'
        r'-\.\|([^|]+)\|-\.->|'
        r'==\|([^|]+)\|==>|'
        r'--\s+([^->\n]+?)\s+-->|'
        r'-->|-\.\->|==>|--'
        r')\s*(.+)$'
    )

    for ln in lines:
        if re.match(r"^(?:flowchart|graph)\s+(TD|TB|LR|RL)\b", ln, re.IGNORECASE):
            d = ln.split()[1].upper()
            direction = "LR" if d in ("LR", "RL") else "TD"
            continue
        if re.match(r"^(?:subgraph\b|end\b|classDef\b|class\b|style\b|linkStyle\b|direction\b|click\b)", ln, re.IGNORECASE):
            continue

        # Handle chained edges on one line: A --> B --> C
        m = edge_re.match(ln)
        if m:
            left_raw = m.group(1).strip()
            edge_lbl = _strip_quotes(next((g for g in m.groups()[1:8] if g), ""))
            right_raw = m.group(9).strip()

            # Check if right_raw has another arrow inside it
            parts = [left_raw]
            labels = [edge_lbl]
            rem = right_raw
            while True:
                m2 = edge_re.match(rem)
                if not m2:
                    parts.append(rem)
                    break
                parts.append(m2.group(1).strip())
                labels.append(_strip_quotes(next((g for g in m2.groups()[1:8] if g), "")))
                rem = m2.group(9).strip()

            for i in range(len(parts) - 1):
                s_id, s_lbl, s_shp = _parse_node_token(parts[i])
                d_id, d_lbl, d_shp = _parse_node_token(parts[i + 1])
                ensure_node(s_id, s_lbl, s_shp)
                ensure_node(d_id, d_lbl, d_shp)
                edges.append((s_id, d_id, labels[i] if i < len(labels) else ""))
        else:
            # Standalone node definition
            if re.match(r"^[A-Za-z0-9_]+\s*[\[\(\{]", ln):
                nid, lbl, shp = _parse_node_token(ln)
                ensure_node(nid, lbl, shp)

    return direction, nodes, node_order, edges


def _assign_layers(node_order, edges):
    """Assigns topological BFS layers for clean layered layout without overlaps."""
    adj = defaultdict(list)
    indeg = {n: 0 for n in node_order}
    for s, d, _ in edges:
        if d not in adj[s]:
            adj[s].append(d)
            indeg[d] = indeg.get(d, 0) + 1

    roots = [n for n in node_order if indeg.get(n, 0) == 0]
    if not roots and node_order:
        roots = [node_order[0]]

    layer = {}
    q = deque()
    for r in roots:
        layer[r] = 0
        q.append(r)

    visited_edges = set()
    while q:
        u = q.popleft()
        for v in adj[u]:
            if (u, v) in visited_edges:
                continue
            visited_edges.add((u, v))
            cand = layer[u] + 1
            if v not in layer or (cand > layer[v] and cand < len(node_order)):
                layer[v] = cand
                q.append(v)

    for n in node_order:
        if n not in layer:
            layer[n] = 0

    by_layer = defaultdict(list)
    for n in node_order:
        by_layer[layer[n]].append(n)
    return by_layer, layer


def _render_sequence_diagram(code, out_format="png"):
    """Renders a Mermaid sequenceDiagram into a PNG or SVG BytesIO buffer."""
    lines = [ln.strip() for ln in (code or "").splitlines() if ln.strip() and not ln.strip().startswith("%%")]
    actors = []
    messages = []

    for ln in lines:
        if ln.lower().startswith("sequencediagram"):
            continue
        pm = re.match(r"^(?:participant|actor)\s+([A-Za-z0-9_]+)(?:\s+as\s+(.+))?$", ln, re.IGNORECASE)
        if pm:
            aid = pm.group(1)
            albl = _strip_quotes(pm.group(2) or aid)
            if not any(a[0] == aid for a in actors):
                actors.append((aid, albl))
            continue
        mm = re.match(r"^([A-Za-z0-9_]+)\s*(->>|-->>|->|-->)\s*([A-Za-z0-9_]+)\s*:\s*(.+)$", ln)
        if mm:
            src, arrow, dst, msg = mm.group(1), mm.group(2), mm.group(3), _strip_quotes(mm.group(4))
            for a in (src, dst):
                if not any(x[0] == a for x in actors):
                    actors.append((a, a))
            messages.append((src, dst, msg, "--" in arrow))

    if not actors:
        return None

    n_act = len(actors)
    n_msg = max(len(messages), 1)
    fig_w = max(7.0, min(11.5, n_act * 2.3))
    fig_h = max(3.6, min(9.5, 1.8 + n_msg * 0.72))

    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=220)
    ax.set_xlim(-0.7, n_act - 0.3)
    ax.set_ylim(-0.6, n_msg + 1.4)
    ax.axis("off")
    fig.patch.set_facecolor("white")

    actor_x = {aid: i for i, (aid, _) in enumerate(actors)}
    top_y = n_msg + 0.8

    for aid, albl in actors:
        x = actor_x[aid]
        ax.plot([x, x], [0.1, top_y - 0.25], linestyle="--", color="#cbd5e1", linewidth=1.2, zorder=1)
        wrapped = "\n".join(textwrap.wrap(albl, width=16))
        box = FancyBboxPatch(
            (x - 0.42, top_y - 0.25), 0.84, 0.52,
            boxstyle="round,pad=0.05,rounding_size=0.08",
            facecolor=NAVY, edgecolor=NAVY, linewidth=1.2, zorder=3
        )
        ax.add_patch(box)
        ax.text(x, top_y + 0.01, wrapped, ha="center", va="center", color="white", fontsize=8.5, fontweight="bold", zorder=4)

    for idx, (src, dst, msg, dashed) in enumerate(messages):
        y = n_msg - idx - 0.1
        x1, x2 = actor_x[src], actor_x[dst]
        ls = "--" if dashed else "-"
        col = ACCENT if dashed else NAVY
        if x1 == x2:
            ax.text(x1 + 0.05, y + 0.12, msg[:45], ha="left", va="bottom", fontsize=7.8, color=SLATE)
        else:
            arr = FancyArrowPatch(
                (x1, y), (x2, y),
                arrowstyle="-|>,head_length=6,head_width=3.5",
                linestyle=ls, color=col, linewidth=1.4, zorder=3
            )
            ax.add_patch(arr)
            mid_x = (x1 + x2) / 2.0
            wrapped_m = "\n".join(textwrap.wrap(msg, width=32))
            ax.text(
                mid_x, y + 0.12, wrapped_m, ha="center", va="bottom", fontsize=7.6, color=SLATE,
                bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="none", alpha=0.9), zorder=4
            )

    buf = io.BytesIO()
    plt.tight_layout(pad=0.3)
    save_kw = {"dpi": 220} if out_format == "png" else {}
    fig.savefig(buf, format=out_format, bbox_inches="tight", facecolor="white", **save_kw)
    plt.close(fig)
    buf.seek(0)
    return buf


def render_mermaid_to_png(mermaid_code, out_format="png"):
    """
    Converts a Mermaid diagram snippet into a high-DPI PNG (or SVG) BytesIO buffer.
    Returns BytesIO positioned at 0, or None if the diagram cannot be parsed.
    """
    code = (mermaid_code or "").strip()
    if not code:
        return None

    first_line = code.splitlines()[0].strip().lower()
    if first_line.startswith("sequencediagram"):
        return _render_sequence_diagram(code, out_format=out_format)

    direction, nodes, node_order, edges = _parse_flowchart(code)
    if not nodes:
        return None

    by_layer, layer_map = _assign_layers(node_order, edges)
    num_layers = max(by_layer.keys()) + 1 if by_layer else 1
    max_breadth = max(len(v) for v in by_layer.values()) if by_layer else 1

    # Compute node boxes & coordinates
    pos = {}
    if direction == "LR":
        col_gap = 3.2
        row_gap = 1.65
        box_w, box_h = 2.05, 0.95
        fig_w = max(6.8, min(12.0, num_layers * col_gap + 0.8))
        fig_h = max(3.2, min(9.0, max_breadth * row_gap + 1.0))
        for l_idx in range(num_layers):
            items = by_layer[l_idx]
            y_start = (len(items) - 1) * row_gap / 2.0
            for i, nid in enumerate(items):
                pos[nid] = (l_idx * col_gap, y_start - i * row_gap)
    else:
        col_gap = 2.75
        row_gap = 1.75
        box_w, box_h = 2.25, 0.92
        fig_w = max(6.5, min(11.5, max_breadth * col_gap + 1.0))
        fig_h = max(3.6, min(10.5, num_layers * row_gap + 0.9))
        for l_idx in range(num_layers):
            items = by_layer[l_idx]
            x_start = -(len(items) - 1) * col_gap / 2.0
            for i, nid in enumerate(items):
                pos[nid] = (x_start + i * col_gap, -l_idx * row_gap)

    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=220)
    fig.patch.set_facecolor("white")

    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    ax.set_xlim(min(xs) - box_w * 0.85, max(xs) + box_w * 0.85)
    ax.set_ylim(min(ys) - box_h * 0.95, max(ys) + box_h * 0.95)
    ax.axis("off")

    # Draw edges first (zorder=2)
    for s, d, lbl in edges:
        if s not in pos or d not in pos:
            continue
        x1, y1 = pos[s]
        x2, y2 = pos[d]

        # Offset endpoints to box perimeter
        if direction == "LR":
            if x2 > x1:
                sx, sy = x1 + box_w / 2.0, y1
                dx, dy = x2 - box_w / 2.0, y2
                rad = 0.0 if abs(y2 - y1) < 0.05 else (0.08 if y2 > y1 else -0.08)
            else:
                sx, sy = x1, y1 - box_h / 2.0
                dx, dy = x2, y2 - box_h / 2.0
                rad = 0.25
        else:
            if y2 < y1:
                sx, sy = x1, y1 - box_h / 2.0
                dx, dy = x2, y2 + box_h / 2.0
                rad = 0.0 if abs(x2 - x1) < 0.05 else (0.08 if x2 > x1 else -0.08)
            else:
                sx, sy = x1 + box_w / 2.0, y1
                dx, dy = x2 + box_w / 2.0, y2
                rad = 0.25

        arr = FancyArrowPatch(
            (sx, sy), (dx, dy),
            connectionstyle=f"arc3,rad={rad}",
            arrowstyle="-|>,head_length=6.5,head_width=3.8",
            color=NAVY, linewidth=1.45, zorder=2
        )
        ax.add_patch(arr)

        if lbl:
            mx, my = (sx + dx) / 2.0, (sy + dy) / 2.0
            wrapped_e = "\n".join(textwrap.wrap(lbl, width=18))
            ax.text(
                mx, my, wrapped_e, ha="center", va="center",
                fontsize=7.2, color=ACCENT, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.18", facecolor="white", edgecolor="#fed7aa", linewidth=0.8),
                zorder=5
            )

    # Draw nodes (zorder=3-4)
    for nid, info in nodes.items():
        x, y = pos[nid]
        is_accent = info["shape"] in ("accent", "diamond")
        face = ACCENT_BG if is_accent else BOX_BG
        edge_col = ACCENT if is_accent else NAVY
        wrapped = "\n".join(textwrap.wrap(info["label"], width=22))
        n_lines = wrapped.count("\n") + 1
        fsize = 8.4 if n_lines <= 2 else (7.6 if n_lines == 3 else 7.0)

        patch = FancyBboxPatch(
            (x - box_w / 2.0, y - box_h / 2.0), box_w, box_h,
            boxstyle="round,pad=0.06,rounding_size=0.14",
            facecolor=face, edgecolor=edge_col, linewidth=1.6, zorder=3
        )
        ax.add_patch(patch)
        ax.text(
            x, y, wrapped, ha="center", va="center",
            color=SLATE, fontsize=fsize, fontweight="bold", zorder=4
        )

    buf = io.BytesIO()
    plt.tight_layout(pad=0.25)
    save_kw = {"dpi": 220} if out_format == "png" else {}
    fig.savefig(buf, format=out_format, bbox_inches="tight", facecolor="white", **save_kw)
    plt.close(fig)
    buf.seek(0)
    return buf


def render_mermaid_to_svg(mermaid_code):
    """Renders a Mermaid diagram to a standalone <svg>...</svg> markup string."""
    buf = render_mermaid_to_png(mermaid_code, out_format="svg")
    if not buf:
        return None
    svg_text = buf.getvalue().decode("utf-8", errors="replace")
    m = re.search(r"(<svg[\s\S]*</svg>)", svg_text)
    return m.group(1) if m else svg_text
