from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "docs" / "assets" / "ui_mockups"


def load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_candidates = [
        "C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf" if bold else "C:/Windows/Fonts/simsun.ttc",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for candidate in font_candidates:
        path = Path(candidate)
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


FONT_H1 = load_font(42, bold=True)
FONT_H2 = load_font(28, bold=True)
FONT_H3 = load_font(22, bold=True)
FONT_BODY = load_font(18)
FONT_SMALL = load_font(15)
FONT_TINY = load_font(13)


def make_canvas(width: int = 1600, height: int = 980) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (width, height), "#eef3ec")
    draw = ImageDraw.Draw(image)

    for y in range(height):
        ratio = y / max(height - 1, 1)
        r = int(239 - ratio * 28)
        g = int(245 - ratio * 22)
        b = int(236 - ratio * 18)
        draw.line((0, y, width, y), fill=(r, g, b))

    draw.ellipse((-120, -90, 420, 330), fill="#fde7b5")
    draw.ellipse((width - 380, -80, width + 140, 240), fill="#d6e7ff")
    return image, draw


def rounded_panel(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], fill: str, outline: str | None = None) -> None:
    draw.rounded_rectangle(box, radius=26, fill=fill, outline=outline or fill, width=2)


def pill(draw: ImageDraw.ImageDraw, xy: tuple[int, int, int, int], fill: str, text: str, text_fill: str = "#ffffff") -> None:
    draw.rounded_rectangle(xy, radius=18, fill=fill)
    draw.text((xy[0] + 16, xy[1] + 9), text, font=FONT_SMALL, fill=text_fill)


def card_title(draw: ImageDraw.ImageDraw, x: int, y: int, title: str, desc: str | None = None) -> None:
    draw.text((x, y), title, font=FONT_H3, fill="#15241d")
    if desc:
        draw.text((x, y + 34), desc, font=FONT_SMALL, fill="#60706a")


def draw_line_chart(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], color: str = "#167c72") -> None:
    x1, y1, x2, y2 = box
    draw.rounded_rectangle(box, radius=18, fill="#ffffff", outline="#d8e5de")
    for step in range(5):
        y = y1 + 24 + step * ((y2 - y1 - 48) // 4)
        draw.line((x1 + 26, y, x2 - 20, y), fill="#e8efeb", width=1)
    points = [
        (x1 + 42, y2 - 72),
        (x1 + 120, y2 - 96),
        (x1 + 210, y2 - 128),
        (x1 + 308, y2 - 116),
        (x2 - 48, y2 - 170),
    ]
    draw.line(points, fill=color, width=6, joint="curve")
    for px, py in points:
        draw.ellipse((px - 8, py - 8, px + 8, py + 8), fill="#ffffff", outline=color, width=4)


def draw_bar_chart(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], colors: Iterable[str]) -> None:
    x1, y1, x2, y2 = box
    draw.rounded_rectangle(box, radius=18, fill="#ffffff", outline="#d8e5de")
    bottom = y2 - 26
    left = x1 + 38
    width = 46
    gap = 26
    heights = [82, 128, 98, 156, 116]
    for index, (height, color) in enumerate(zip(heights, colors)):
        bar_x = left + index * (width + gap)
        draw.rounded_rectangle((bar_x, bottom - height, bar_x + width, bottom), radius=10, fill=color)
    draw.line((x1 + 28, bottom, x2 - 20, bottom), fill="#d3dfd8", width=2)


def draw_donut(draw: ImageDraw.ImageDraw, center: tuple[int, int], radius: int) -> None:
    cx, cy = center
    bounds = (cx - radius, cy - radius, cx + radius, cy + radius)
    draw.pieslice(bounds, start=0, end=98, fill="#167c72")
    draw.pieslice(bounds, start=98, end=212, fill="#e98d55")
    draw.pieslice(bounds, start=212, end=360, fill="#4d86d9")
    draw.ellipse((cx - radius + 36, cy - radius + 36, cx + radius - 36, cy + radius - 36), fill="#ffffff")


def draw_table(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], headers: list[str], rows: list[list[str]]) -> None:
    x1, y1, x2, y2 = box
    draw.rounded_rectangle(box, radius=16, fill="#ffffff", outline="#d8e5de")
    row_height = (y2 - y1) // (len(rows) + 1)
    col_width = (x2 - x1) // len(headers)
    draw.rectangle((x1, y1, x2, y1 + row_height), fill="#edf5f1")
    for idx, header in enumerate(headers):
        draw.text((x1 + 16 + idx * col_width, y1 + 12), header, font=FONT_SMALL, fill="#335048")
    for row_index, row in enumerate(rows):
        top = y1 + (row_index + 1) * row_height
        draw.line((x1, top, x2, top), fill="#e7efeb", width=1)
        for col_index, cell in enumerate(row):
            draw.text((x1 + 16 + col_index * col_width, top + 12), cell, font=FONT_SMALL, fill="#15241d")


def save_overview() -> Path:
    image, draw = make_canvas()
    width, _ = image.size

    rounded_panel(draw, (40, 28, width - 40, 126), "#17392f")
    draw.text((72, 52), "InsightSQL", font=FONT_H1, fill="#ffffff")
    draw.text((76, 102), "可信 Text-to-SQL 数据洞察与可视化平台", font=FONT_BODY, fill="#d5ece3")
    pill(draw, (1040, 48, 1165, 88), "#265749", "数据源 4")
    pill(draw, (1182, 48, 1300, 88), "#265749", "会话 128")
    pill(draw, (1318, 48, 1436, 88), "#265749", "告警 12")
    pill(draw, (1452, 48, 1544, 88), "#2f7f70", "已就绪")

    rounded_panel(draw, (40, 154, width - 40, 302), "#fdfdfb", "#d8e5de")
    draw.text((74, 186), "从业务语言到审批执行，再到图表、洞察和主动巡检", font=FONT_H2, fill="#13241d")
    draw.text((74, 236), "业务语义先行、审批后执行、证据绑定洞察，让自然语言问数走向真实经营决策。", font=FONT_BODY, fill="#5d7068")
    metric_boxes = [(1028, 184, 1188, 270), (1204, 184, 1364, 270), (1380, 184, 1540, 270)]
    metric_text = [("理解与澄清", "业务语义先行"), ("审批执行", "先审后执"), ("洞察输出", "证据绑定")]
    for (mx1, my1, mx2, my2), (label, value) in zip(metric_boxes, metric_text):
        rounded_panel(draw, (mx1, my1, mx2, my2), "#eff6f2", "#dce8e2")
        draw.text((mx1 + 18, my1 + 18), label, font=FONT_SMALL, fill="#6d8178")
        draw.text((mx1 + 18, my1 + 48), value, font=FONT_H3, fill="#163327")

    tab_y = 332
    tab_specs = [("数据源", False), ("语义层", False), ("查询工作台", True), ("主动洞察", False), ("审计中心", False)]
    cursor_x = 60
    for label, active in tab_specs:
        width_px = 132 if label != "查询工作台" else 168
        fill = "#1f7e73" if active else "#e8efeb"
        text_fill = "#ffffff" if active else "#4f645b"
        draw.rounded_rectangle((cursor_x, tab_y, cursor_x + width_px, tab_y + 50), radius=18, fill=fill)
        draw.text((cursor_x + 26, tab_y + 14), label, font=FONT_BODY, fill=text_fill)
        cursor_x += width_px + 14

    panel_specs = [
        (40, 404, 520, 944, "数据源与语义层", "接入 MySQL/PostgreSQL、字段画像、语义建议"),
        (560, 404, 1120, 944, "查询工作台", "自然语言提问、SQL 审批、图表联动、结构化洞察"),
        (1160, 404, width - 40, 944, "主动洞察与审计", "巡检规则、告警中心、审计留痕"),
    ]
    for px1, py1, px2, py2, title, desc in panel_specs:
        rounded_panel(draw, (px1, py1, px2, py2), "#fbfdfc", "#d8e5de")
        card_title(draw, px1 + 26, py1 + 24, title, desc)

    draw_table(
        draw,
        (64, 486, 496, 688),
        ["模块", "状态"],
        [["数据源接入", "已连接"], ["字段画像", "已生成"], ["语义建议", "待审核"], ["敏感字段策略", "已启用"]],
    )
    rounded_panel(draw, (64, 718, 496, 916), "#f5faf7", "#dce8e2")
    draw.text((88, 744), "语义层亮点", font=FONT_H3, fill="#173127")
    for idx, text in enumerate(["指标/维度口径统一", "关键歧义阻塞澄清", "drilldown rule 驱动追问"]):
        pill(draw, (88, 790 + idx * 40, 364, 822 + idx * 40), "#e9f4ef", text, "#234038")

    draw_line_chart(draw, (586, 486, 1094, 676))
    draw_bar_chart(draw, (586, 704, 1094, 916), ["#167c72", "#4d86d9", "#e98d55", "#68b6aa", "#d55b5b"])
    rounded_panel(draw, (1184, 486, 1520, 666), "#f5faf7", "#dce8e2")
    draw.text((1208, 512), "巡检摘要", font=FONT_H3, fill="#173127")
    for idx, text in enumerate(["门店营收异常 3 条", "库存周转异常 2 条", "订单取消率上升 1 条"]):
        pill(draw, (1208, 560 + idx * 42, 1488, 592 + idx * 42), "#eef5f1", text, "#234038")
    draw_table(
        draw,
        (1184, 694, 1520, 916),
        ["时间", "动作", "用户"],
        [["10:12", "approve_query", "admin"], ["10:18", "close_alert", "analyst"], ["10:22", "save_semantic", "admin"]],
    )
    output = OUTPUT_DIR / "insightsql-ui-overview.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)
    return output


def draw_workbench_scene(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
    x1, y1, x2, y2 = box
    split = x1 + 470
    rounded_panel(draw, (x1, y1, split, y2), "#f9fcfa", "#d8e5de")
    rounded_panel(draw, (split + 20, y1, x2, y2), "#f9fcfa", "#d8e5de")

    card_title(draw, x1 + 24, y1 + 24, "发起查询", "自然语言 → SQL 草案 → 审批执行 → 追问/下钻")
    rounded_panel(draw, (x1 + 24, y1 + 96, split - 24, y1 + 144), "#ffffff", "#d8e5de")
    draw.text((x1 + 40, y1 + 110), "选择目标数据源：零售经营库（MySQL）", font=FONT_SMALL, fill="#476058")
    rounded_panel(draw, (x1 + 24, y1 + 160, split - 24, y1 + 286), "#ffffff", "#d8e5de")
    draw.text((x1 + 40, y1 + 184), "上个月哪个门店营收下滑最明显？", font=FONT_BODY, fill="#15241d")
    draw.text((x1 + 40, y1 + 220), "继续分析原因，并展示主要拖累品类与渠道。", font=FONT_BODY, fill="#15241d")
    draw.rounded_rectangle((x1 + 24, y1 + 308, x1 + 198, y1 + 354), radius=16, fill="#167c72")
    draw.text((x1 + 56, y1 + 320), "生成 SQL 草案", font=FONT_BODY, fill="#ffffff")

    card_title(draw, x1 + 24, y1 + 398, "会话列表", "筛选后 12 / 128 条")
    list_top = y1 + 462
    for idx, title in enumerate(["待审批 · 上个月利润为什么下降？", "已完成 · 最近30天各品类营收情况", "追问 · 继续按品类下钻"]):
        top = list_top + idx * 94
        rounded_panel(draw, (x1 + 24, top, split - 24, top + 78), "#ffffff", "#dce8e2")
        pill(draw, (x1 + 42, top + 18, x1 + 122, top + 48), "#dff3ea" if idx != 0 else "#fff0d9", "会话")
        draw.text((x1 + 138, top + 18), title, font=FONT_SMALL, fill="#173127")
        draw.text((x1 + 138, top + 46), "用户 demo-admin · 数据源 零售经营库", font=FONT_TINY, fill="#71837b")

    card_title(draw, split + 46, y1 + 24, "理解摘要", "意图、指标、时间范围与关键假设")
    rounded_panel(draw, (split + 46, y1 + 84, x2 - 26, y1 + 202), "#ffffff", "#d8e5de")
    draw.text((split + 66, y1 + 108), "分析意图：异常定位 + 原因分析", font=FONT_BODY, fill="#173127")
    draw.text((split + 66, y1 + 144), "核心指标：营收   时间范围：2026-02-01 ~ 2026-02-28", font=FONT_BODY, fill="#173127")
    draw.text((split + 66, y1 + 180), "系统假设：对比基线为上月同期；建议下钻到品类。", font=FONT_SMALL, fill="#5f746b")

    rounded_panel(draw, (split + 46, y1 + 228, x2 - 26, y1 + 364), "#ffffff", "#d8e5de")
    card_title(draw, split + 66, y1 + 250, "SQL 草案与风险摘要", "目标表、风险等级、运行时绑定")
    draw.rounded_rectangle((split + 66, y1 + 298, split + 188, y1 + 328), radius=14, fill="#fff1db")
    draw.text((split + 92, y1 + 306), "先审后执", font=FONT_SMALL, fill="#915f10")
    sql = "SELECT store_name, SUM(order_amount) AS revenue\nFROM sales_orders\nWHERE order_date BETWEEN ...\nGROUP BY store_name\nORDER BY revenue ASC;"
    draw.multiline_text((split + 66, y1 + 334), sql, font=FONT_TINY, fill="#ddf5e8", spacing=6)
    draw.rounded_rectangle((split + 540, y1 + 290, split + 660, y1 + 330), radius=15, fill="#167c72")
    draw.text((split + 570, y1 + 301), "批准执行", font=FONT_SMALL, fill="#ffffff")
    draw.rounded_rectangle((split + 678, y1 + 290, split + 794, y1 + 330), radius=15, fill="#b54d43")
    draw.text((split + 713, y1 + 301), "驳回", font=FONT_SMALL, fill="#ffffff")

    rounded_panel(draw, (split + 46, y1 + 388, x2 - 26, y2 - 22), "#ffffff", "#d8e5de")
    card_title(draw, split + 66, y1 + 410, "执行结果、图表与洞察", "表格、图表联动、结构化洞察报告")
    chart_top = y1 + 460
    chart_bottom = chart_top + 132
    detail_top = chart_bottom + 24
    detail_bottom = y2 - 48
    draw_line_chart(draw, (split + 66, chart_top, split + 454, chart_bottom))
    draw_bar_chart(draw, (split + 480, chart_top, x2 - 54, chart_bottom), ["#68b6aa", "#6fa3e4", "#f0a35b", "#167c72", "#d55b5b"])
    draw_table(
        draw,
        (split + 66, detail_top, split + 454, detail_bottom),
        ["门店", "营收", "环比"],
        [["海淀店", "¥128,320", "-12.4%"], ["朝阳店", "¥117,210", "-8.3%"], ["徐汇店", "¥142,880", "+3.2%"]],
    )
    rounded_panel(draw, (split + 480, detail_top, x2 - 54, detail_bottom), "#f3faf6", "#d8e5de")
    draw.text((split + 504, detail_top + 24), "结构化洞察报告", font=FONT_H3, fill="#133126")
    bullet_text = [
        "现状：2月整体营收环比下降 9.8%。",
        "异常：海淀店下降最明显，拖累整体变化 41%。",
        "原因：服装类下降最突出，且门店折扣率显著上升。",
        "建议：优先复盘海淀店服装促销策略与库存结构。",
    ]
    y_cursor = detail_top + 72
    for text in bullet_text:
        draw.ellipse((split + 504, y_cursor + 8, split + 514, y_cursor + 18), fill="#167c72")
        draw.text((split + 526, y_cursor), text, font=FONT_SMALL, fill="#244039")
        y_cursor += 34


def save_workbench() -> Path:
    image, draw = make_canvas(1520, 1180)
    rounded_panel(draw, (40, 34, 1480, 1146), "#fbfdfc", "#d8e5de")
    draw.text((72, 72), "查询工作台", font=FONT_H1, fill="#173127")
    draw.text((74, 126), "用户问题 -> 理解摘要 -> SQL 审批 -> 图表联动 -> 证据洞察 -> 追问下钻", font=FONT_BODY, fill="#5a7067")
    draw_workbench_scene(draw, (72, 186, 1448, 1106))
    output = OUTPUT_DIR / "insightsql-ui-workbench.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)
    return output


def save_ops() -> Path:
    image, draw = make_canvas(1520, 960)
    rounded_panel(draw, (40, 34, 1480, 926), "#fbfdfc", "#d8e5de")
    draw.text((72, 72), "运维与治理页面预期图", font=FONT_H1, fill="#173127")
    draw.text((74, 126), "数据源管理、语义层配置、主动洞察与审计中心", font=FONT_BODY, fill="#5a7067")

    sections = [
        (72, 186, 720, 520, "数据源管理", "新增数据源、同步 Schema、查看连接状态"),
        (760, 186, 1448, 520, "语义层配置", "字段画像、语义建议、JSON 编辑器"),
        (72, 552, 720, 886, "主动洞察", "巡检规则、告警卡片、趋势摘要"),
        (760, 552, 1448, 886, "审计中心", "操作日志、审批留痕、查询回溯"),
    ]
    for sx1, sy1, sx2, sy2, title, desc in sections:
        rounded_panel(draw, (sx1, sy1, sx2, sy2), "#ffffff", "#d8e5de")
        card_title(draw, sx1 + 22, sy1 + 22, title, desc)

    draw_table(
        draw,
        (96, 256, 696, 484),
        ["名称", "类型", "目标", "状态"],
        [["零售经营库", "MySQL", "127.0.0.1:3306", "active"], ["ERP 分析库", "PostgreSQL", "10.0.0.8:5432", "active"]],
    )
    draw.rounded_rectangle((110, 430, 252, 470), radius=15, fill="#167c72")
    draw.text((142, 440), "保存并同步", font=FONT_SMALL, fill="#ffffff")

    draw.rounded_rectangle((786, 256, 1422, 484), radius=18, fill="#f6faf8", outline="#dbe7e1")
    draw.text((806, 280), "{", font=FONT_H2, fill="#173127")
    json_lines = [
        '"metrics": ["营收", "毛利", "毛利率"],',
        '"dimensions": ["门店", "品类", "渠道"],',
        '"time_rules": ["上个月", "最近30天"],',
        '"drilldown_rules": ["门店 -> 品类 -> 渠道"]',
    ]
    for idx, line in enumerate(json_lines):
        draw.text((832, 290 + idx * 40), line, font=FONT_SMALL, fill="#244039")
    draw.text((806, 448), "}", font=FONT_H2, fill="#173127")

    draw_bar_chart(draw, (96, 622, 360, 844), ["#167c72", "#e98d55", "#4d86d9", "#d55b5b", "#68b6aa"])
    rounded_panel(draw, (396, 622, 696, 844), "#f5faf7", "#dbe7e1")
    draw.text((420, 646), "告警摘要", font=FONT_H3, fill="#173127")
    for idx, line in enumerate(["门店营收异常 3 条", "库存周转异常 2 条", "订单取消率上升 1 条"]):
        pill(draw, (420, 690 + idx * 50, 652, 724 + idx * 50), "#eef5f1", line, "#234038")

    draw_table(
        draw,
        (786, 622, 1422, 844),
        ["时间", "动作", "实体", "用户"],
        [["10:12", "approve_query", "query_session", "demo-admin"], ["10:18", "close_alert", "alert", "analyst-a"], ["10:22", "save_semantic", "semantic_model", "demo-admin"]],
    )
    output = OUTPUT_DIR / "insightsql-ui-ops.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)
    return output


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    outputs = [save_overview(), save_workbench(), save_ops()]
    for output in outputs:
        print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
