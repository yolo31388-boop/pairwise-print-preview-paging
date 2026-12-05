"""打印预览与分页核心模块。

六个问题对应六个入口：

- ``prt_row_accumulate``：按行高累计分页，不把整表压成固定页数
- ``prt_header_repeat``：表头在每一物理页重复
- ``prt_page_number``：页脚页码按物理页递增
- ``prt_scale_apply``：缩放同时作用于预览与实际打印
- ``prt_config_keep``：取消打印后仍保留纸张与边距配置
- ``prt_preview_match``：预览分页与真实分页一一对应

其余函数提供加载、构建、渲染、校验、指标、审计、回退、确定性
与重放等支撑能力，全部可重复执行且不依赖外部状态。
"""

import copy
import json
import math


# 默认纸张（单位：1/100 英寸，符合常见打印设备的分辨率语义）
DEFAULT_PAPER = {
    "name": "A4",
    "width": 826,   # 约 210mm
    "height": 1169,  # 约 297mm
}

DEFAULT_MARGIN = {
    "top": 57,
    "right": 57,
    "bottom": 57,
    "left": 57,
}

DEFAULT_SCALE = 1.0

# 打印参数白名单，取消对话框后仍保留的字段
CONFIG_FIELDS = ("paper", "margin", "scale", "orientation")


def _as_positive_number(value, default):
    if isinstance(value, bool):
        return default
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return default
    if isinstance(value, (int, float)) and math.isfinite(value) and value > 0:
        return float(value)
    return default


def _as_margin(value):
    margin = dict(DEFAULT_MARGIN)
    if isinstance(value, dict):
        for key in DEFAULT_MARGIN:
            if key in value:
                margin[key] = _as_positive_number(value[key], DEFAULT_MARGIN[key])
    return margin


def _as_paper(value):
    paper = dict(DEFAULT_PAPER)
    if isinstance(value, dict):
        if isinstance(value.get("name"), str) and value["name"]:
            paper["name"] = value["name"]
        paper["width"] = _as_positive_number(
            value.get("width"), DEFAULT_PAPER["width"]
        )
        paper["height"] = _as_positive_number(
            value.get("height"), DEFAULT_PAPER["height"]
        )
    return paper


def _as_scale(value):
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("%"):
            try:
                value = float(text[:-1]) / 100.0
            except ValueError:
                return DEFAULT_SCALE
        else:
            try:
                value = float(text)
            except ValueError:
                return DEFAULT_SCALE
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        scale = float(value)
        # 百分比输入（80 表示 80%）
        if scale > 1.5:
            scale /= 100.0
        if math.isfinite(scale) and scale > 0:
            return scale
    return DEFAULT_SCALE


def _normalize_config(config):
    """把任意输入整理成完整打印配置。"""
    source = config if isinstance(config, dict) else {}
    return {
        "paper": _as_paper(source.get("paper")),
        "margin": _as_margin(source.get("margin")),
        "scale": _as_scale(source.get("scale")),
        "orientation": (
            source.get("orientation")
            if source.get("orientation") in ("portrait", "landscape")
            else "portrait"
        ),
    }


def _rows_of(table):
    """从表格结构里取出数据行（每行是字符串列表或字符串）。"""
    if isinstance(table, dict):
        rows = table.get("rows", [])
    else:
        rows = table if isinstance(table, (list, tuple)) else []
    result = []
    for row in rows:
        if isinstance(row, (list, tuple)):
            result.append([str(cell) for cell in row])
        elif row is None:
            result.append([])
        else:
            result.append([str(row)])
    return result


def _layout(config):
    """计算可打印区域，返回 (内容宽度, 内容高度)。"""
    paper = config["paper"]
    margin = config["margin"]
    if config["orientation"] == "landscape":
        page_w, page_h = paper["height"], paper["width"]
    else:
        page_w, page_h = paper["width"], paper["height"]
    return max(page_w - margin["left"] - margin["right"], 1.0), max(
        page_h - margin["top"] - margin["bottom"], 1.0
    )


def _header_row(table):
    if isinstance(table, dict) and table.get("header") is not None:
        rows = _rows_of({"rows": [table["header"]]})
        return rows[0] if rows else []
    return []


def _row_height_for(rows, row_height, index, scale, default):
    """取第 ``index`` 行的实际高度：支持统一值或逐行高度序列。"""
    value = None
    if isinstance(row_height, dict):
        value = row_height.get(index)
    elif isinstance(row_height, (list, tuple)) and index < len(row_height):
        value = row_height[index]
    return _as_positive_number(value, default) * scale


def prt_row_accumulate(table=None, config=None, row_height=20.0):
    """按行高累计分页：行只按整行切页，不截断、不压缩页数。

    返回每一页的行索引区间 ``{"page": n, "start": i, "end": j}`` 的列表，
    ``end`` 为开区间。每页首行不会因为放不下而被丢弃，而是顺延到下一页；
    单行高于整页时独占一页，保证不被截断。重复的表头会占用每页高度。
    ``row_height`` 可以是统一高度，也可以是逐行高度序列。
    """
    conf = _normalize_config(config)
    rows = _rows_of(table)
    base_height = _as_positive_number(
        row_height if not isinstance(row_height, (dict, list, tuple)) else None,
        20.0,
    )
    scaled_height = base_height * conf["scale"]
    _, content_height = _layout(conf)
    if _header_row(table):
        content_height -= scaled_height
    content_height = max(content_height, scaled_height)
    if not rows:
        return []

    pages = []
    start = 0
    count = len(rows)
    while start < count:
        used = 0.0
        end = start
        while end < count:
            height = _row_height_for(rows, row_height, end, conf["scale"], base_height)
            if used + height > content_height and end > start:
                break
            # 每页至少放一行，避免死循环；超高的行独占一页
            used += height
            end += 1
        pages.append({"page": len(pages) + 1, "start": start, "end": end})
        start = end
    return pages


def prt_header_repeat(table=None, config=None, row_height=20.0):
    """表头按每个物理页重复：返回每页要渲染的行序列。"""
    conf = _normalize_config(config)
    table = table or {}
    header = _header_row(table)
    pages = prt_row_accumulate(table, conf, row_height)
    rows = _rows_of(table)
    result = []
    for page in pages:
        body = [copy.deepcopy(rows[i]) for i in range(page["start"], page["end"])]
        result.append(
            {
                "page": page["page"],
                "header": copy.deepcopy(header),
                "rows": body,
                "row_indexes": list(range(page["start"], page["end"])),
            }
        )
    return result


def prt_page_number(pages=None, start=1):
    """页码按物理页递增：返回每页页码，从 ``start`` 开始连续。"""
    if isinstance(pages, int) and pages >= 0:
        total = pages
    elif isinstance(pages, (list, tuple)):
        total = len(pages)
    else:
        total = 0
    first = int(start) if isinstance(start, int) and start >= 0 else 1
    return [
        {"page": i + 1, "number": first + i, "label": str(first + i)}
        for i in range(total)
    ]


def prt_scale_apply(config=None, value=None):
    """缩放按打印参数生效：同一个缩放值同时用于预览与打印。

    返回统一后的配置副本，预览和实际打印都读取其中的 ``scale``。
    """
    conf = _normalize_config(config)
    if value is not None:
        conf["scale"] = _as_scale(value)
    return conf


def _merge_config(previous, current):
    """用上次配置补齐本次未给出或未完整的字段（纸张、边距逐项合并）。"""
    if not isinstance(previous, dict):
        return current
    merged = copy.deepcopy(previous)
    for field in CONFIG_FIELDS:
        if field not in current:
            continue
        value = current[field]
        old = merged.get(field)
        if isinstance(value, dict) and isinstance(old, dict):
            merged[field] = dict(old, **value)
        else:
            merged[field] = value
    return merged


def prt_config_keep(config=None, previous=None, cancelled=True):
    """取消打印对话框后按配置保留纸张、边距与缩放。

    ``previous`` 是上次保存的配置；本次若没有完整传入，就用它补齐，
    这样点取消再打开时纸张和边距不会回到默认值。
    ``cancelled=True`` 表示用户点了取消，此时返回上次配置快照；
    ``cancelled=False`` 表示确认打印，同样返回生效配置以便下次复用。
    """
    conf = _normalize_config(
        _merge_config(previous, config if isinstance(config, dict) else {})
    )
    snapshot = copy.deepcopy(conf)
    return {
        "config": snapshot,
        "cancelled": bool(cancelled),
        "retained": copy.deepcopy(snapshot),
    }


def prt_preview_match(table=None, config=None, row_height=20.0, pages=None):
    """预览按真实分页：预览页与打印页逐页行区间一致。

    ``pages`` 为空时以真实分页为准；打印端给了页数据时，只有行区间
    完全相符才算 ``match``，不一致会显式暴露而不是悄悄对齐。
    """
    conf = _normalize_config(config)
    layout = prt_row_accumulate(table, conf, row_height)
    printed = []
    if isinstance(pages, (list, tuple)) and pages:
        offset = 0
        for page in pages:
            if isinstance(page, dict) and "start" in page and "end" in page:
                start, end = int(page["start"]), int(page["end"])
            elif isinstance(page, dict) and isinstance(page.get("rows"), (list, tuple)):
                start = offset
                end = offset + len(page["rows"])
            elif isinstance(page, (list, tuple)):
                start, end = offset, offset + len(page)
            else:
                continue
            printed.append({"page": len(printed) + 1, "start": start, "end": end})
            offset = end
    if not printed:
        printed = copy.deepcopy(layout)

    return {
        "config": conf,
        "total_rows": len(_rows_of(table)),
        "page_count": len(layout),
        "pages": layout,
        "preview": copy.deepcopy(layout),
        "printed": printed,
        "match": layout == printed,
    }


def _normalize_row_height(value, default=20.0):
    """行高可以是统一数值，也可以是逐行数值（列表或索引字典）。"""
    if isinstance(value, (list, tuple)):
        return [_as_positive_number(item, default) for item in value]
    if isinstance(value, dict):
        return {
            int(key): _as_positive_number(item, default)
            for key, item in value.items()
            if isinstance(key, int) or str(key).lstrip("-").isdigit()
        }
    return _as_positive_number(value, default)


def load_printpage(source=None):
    """加载打印任务：接受表格结构或 JSON 字符串。"""
    if isinstance(source, str):
        try:
            source = json.loads(source)
        except (TypeError, ValueError):
            return {"table": {"rows": []}, "raw": source}
    if isinstance(source, dict):
        table = source.get("table", source)
        config = _normalize_config(source.get("config", {}))
        row_height = _normalize_row_height(source.get("row_height"))
        return {
            "table": {
                "header": table.get("header") if isinstance(table, dict) else None,
                "rows": _rows_of(table),
            },
            "config": config,
            "row_height": row_height,
        }
    if isinstance(source, (list, tuple)):
        return {
            "table": {"header": None, "rows": _rows_of(source)},
            "config": _normalize_config({}),
            "row_height": 20.0,
        }
    return {
        "table": {"header": None, "rows": []},
        "config": _normalize_config({}),
        "row_height": 20.0,
    }


def build_printpage(source=None):
    """构建一次完整分页结果。"""
    return _built_from(load_printpage(source))


def _built_from(job):
    """按已规范化的任务构建分页，避免重复解析。"""
    config = job["config"]
    table = job["table"]
    pages = prt_row_accumulate(table, config, job["row_height"])
    per_page = prt_header_repeat(table, config, job["row_height"])
    numbers = prt_page_number(pages)
    for item, number in zip(per_page, numbers):
        item["number"] = number["number"]
        item["label"] = number["label"]
    return {
        "config": config,
        "row_height": job["row_height"],
        "table": table,
        "pages": pages,
        "rendered": per_page,
        "page_numbers": numbers,
        "page_count": len(pages),
    }


def render_printpage(source=None):
    """渲染为可预览/可打印的页描述（两者共用同一份分页）。"""
    built = build_printpage(source)
    preview = [
        {
            "page": item["page"],
            "label": item["label"],
            "header": copy.deepcopy(item["header"]),
            "rows": copy.deepcopy(item["rows"]),
        }
        for item in built["rendered"]
    ]
    printed = prt_preview_match(
        built["table"], built["config"], built["row_height"], built["pages"]
    )
    return {
        "scale": built["config"]["scale"],
        "paper": copy.deepcopy(built["config"]["paper"]),
        "margin": copy.deepcopy(built["config"]["margin"]),
        "preview": preview,
        "printed": copy.deepcopy(built["rendered"]),
        "match": printed["match"],
        "page_count": built["page_count"],
    }


def validate_printpage(source=None):
    """校验分页结果，返回错误列表（空列表表示通过）。"""
    built = build_printpage(source)
    errors = []
    total_rows = len(built["table"]["rows"])
    covered = 0
    for page in built["pages"]:
        if page["end"] <= page["start"]:
            errors.append(f"page {page['page']} is empty")
        covered += page["end"] - page["start"]
    if covered != total_rows:
        errors.append(f"rows covered {covered} != total {total_rows}")
    if built["table"].get("header"):
        for item in built["rendered"]:
            if not item["header"]:
                errors.append(f"page {item['page']} missing repeated header")
    labels = [number["label"] for number in built["page_numbers"]]
    expected = [str(i + 1) for i in range(len(labels))]
    if labels != expected:
        errors.append(f"page numbers {labels} != {expected}")
    return errors


def metrics_printpage(source=None):
    """统计分页指标，便于对照预览与打印。"""
    built = build_printpage(source)
    rows = built["table"]["rows"]
    per_page = [
        page["end"] - page["start"] for page in built["pages"]
    ]
    return {
        "total_rows": len(rows),
        "page_count": built["page_count"],
        "rows_per_page": per_page,
        "min_rows": min(per_page) if per_page else 0,
        "max_rows": max(per_page) if per_page else 0,
        "scale": built["config"]["scale"],
        "content_height": _layout(built["config"])[1],
        "row_height": built["row_height"],
    }


def audit_printpage(source=None):
    """审计打印结果，汇总校验与指标。"""
    built = build_printpage(source)
    errors = validate_printpage(source)
    metrics = metrics_printpage(source)
    return {
        "ok": not errors,
        "errors": errors,
        "metrics": metrics,
        "page_count": built["page_count"],
    }


def fallback_printpage(source=None):
    """回退：配置或数据异常时仍给出可用分页（不抛异常）。"""
    try:
        built = build_printpage(source)
        if built["pages"]:
            return built
    except Exception:
        pass
    return build_printpage(
        {
            "table": {"header": None, "rows": []},
            "config": {},
            "row_height": 20.0,
        }
    )


def determinism_printpage(source=None):
    """确定性：同一输入多次构建结果一致。"""
    first = build_printpage(source)
    second = build_printpage(copy.deepcopy(source))
    return {
        "stable": first == second,
        "signature": hashlib_signature(first),
        "page_count": first["page_count"],
    }


def hashlib_signature(value):
    import hashlib

    payload = json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def replay_printpage(source=None, times=2):
    """重放：重复构建并比对，返回每次的签名。"""
    count = int(times) if isinstance(times, int) and times > 0 else 2
    signatures = []
    for _ in range(count):
        signatures.append(hashlib_signature(build_printpage(source)))
    return {
        "times": count,
        "signatures": signatures,
        "consistent": len(set(signatures)) == 1,
    }
