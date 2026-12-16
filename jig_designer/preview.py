"""NX 없이 배치를 확인하는 평면도(Top view) SVG 생성기."""
import io

COLORS = {
    "product": "#cfd8dc",
    "plate": "#90a4ae",
    "rest_pad": "#e53935",
    "locator": "#1e88e5",
    "clamp": "#fb8c00",
    "pocket": "#ffffff",
    "notch": "#ffffff",
    "relief": "#ffffff",
    "hole": "#ffffff",
    "dowel": "#ffffff",
    "guide": "#43a047",
}


def layout_to_svg(layout, scale=2.0, pad=20.0):
    plate = layout.by_role("plate")[0].bounds()
    minx, miny = plate[0], plate[1]
    maxx, maxy = plate[3], plate[4]
    for e in layout.elements:
        b = e.bounds()
        minx, miny = min(minx, b[0]), min(miny, b[1])
        maxx, maxy = max(maxx, b[3]), max(maxy, b[4])

    w = (maxx - minx) * scale + 2 * pad
    h = (maxy - miny) * scale + 2 * pad

    def tx(x):
        return (x - minx) * scale + pad

    def ty(y):  # SVG는 Y가 아래로 증가하므로 뒤집기
        return (maxy - y) * scale + pad

    def rect(b, color, opacity=1.0, stroke="#263238"):
        return ('<rect x="{:.1f}" y="{:.1f}" width="{:.1f}" height="{:.1f}" '
                'fill="{}" fill-opacity="{}" stroke="{}" stroke-width="1"/>').format(
            tx(b[0]), ty(b[4]), (b[3] - b[0]) * scale, (b[4] - b[1]) * scale,
            color, opacity, stroke)

    def circle(e, color, opacity, dash):
        b = e.bounds()
        cx, cy = (b[0] + b[3]) / 2.0, (b[1] + b[4]) / 2.0
        return ('<circle cx="{:.1f}" cy="{:.1f}" r="{:.1f}" fill="{}" '
                'fill-opacity="{}" stroke="#263238"{}/>').format(
            tx(cx), ty(cy), e.diameter / 2.0 * scale, color, opacity, dash)

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="{:.0f}" height="{:.0f}" '
             'font-family="sans-serif" font-size="11">'.format(w, h + 30)]
    order = ["plate", "pocket", "notch", "relief", "hole",
             "guide", "locator", "clamp", "rest_pad"]
    for e in layout.by_role("plate"):
        parts.append(rect(e.bounds(), COLORS["plate"]))
    for e in layout.by_role("pocket"):
        parts.append(rect(e.bounds(), COLORS["pocket"]))
    for role in ("notch", "relief", "hole", "dowel"):
        for e in layout.by_role(role):
            parts.append(circle(e, COLORS[role], 1.0, ""))
    parts.append(rect(layout.bbox, COLORS["product"], 0.85, "#37474f"))
    for role in order[5:]:
        for e in layout.by_role(role):
            b = e.bounds()
            if e.kind == "cylinder":
                dash = ' stroke-dasharray="3,2"' if role == "clamp" else ""
                parts.append(circle(e, COLORS[role], 0.8, dash))
            else:
                parts.append(rect(b, COLORS[role], 0.9))
    if layout.by_role("guide"):
        legend = [("제품", "product"), ("가이드 블록", "guide"),
                  ("구멍(가공)", "hole"), ("플레이트", "plate")]
    elif layout.by_role("pocket"):
        legend = [("제품", "product"), ("포켓/홈/구멍(가공)", "pocket"),
                  ("플레이트", "plate")]
    else:
        legend = [("제품", "product"), ("받침(Z)", "rest_pad"),
                  ("로케이터(Y,X)", "locator"), ("클램프", "clamp")]
    x = pad
    for label, key in legend:
        parts.append('<rect x="{:.0f}" y="{:.0f}" width="12" height="12" fill="{}" stroke="#263238"/>'
                     .format(x, h + 8, COLORS[key]))
        parts.append('<text x="{:.0f}" y="{:.0f}">{}</text>'.format(x + 16, h + 18, label))
        x += 150
    parts.append("</svg>")
    return "\n".join(parts)


def write_svg(layout, path, **kw):
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(layout_to_svg(layout, **kw))
    return path
