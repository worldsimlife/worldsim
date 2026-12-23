#!/usr/bin/env python3
"""split_char_archive.py — 把存量 characters/CHAR_{名}.md 拆成可见文件＋引擎文件。

用法:
  python3 scripts/split_char_archive.py <世界名> [角色名 ...]                     # 预演（只报告）
  python3 scripts/split_char_archive.py <世界名> [角色名 ...] --apply             # 落盘
  python3 scripts/split_char_archive.py <世界名> [角色名 ...] --apply --force     # 重建已有 _engine
  python3 scripts/split_char_archive.py <世界名> --source-dir <dir> [--apply]     # 从原文基线目录读取

规则：
- 引擎节（移入 characters/_engine/CHAR_{名}.md）：按可读性分入两个顶层分区：
  - 底层机制（觉醒/变质可读）：世界法则·循环注册、默认循环时间线·结局标注、分支选项、
    Guest 入口、关联叙事线、叙事设计要点、Meta 提示、补充设定（角色设计）；
  - 作者层（永不可读）：命运层、至暗预写、叙事描写视角与重点·作家镜头指引、补充设定（作者注记）。
- 叙事描写视角与重点：镜头类列表行（描写优先顺序/固定视觉锚点/声音锚点/感官锚点/视角限制/
  视角锚点/专属意象/描写重点）移入引擎作者层；角色自己的语气与动作行保留可见。
- 可见节保留在 characters/CHAR_{名}.md：其余全部内容；默认循环时间线改写为 ## 日常作息（仅时段/位置/活动表）。
- 可见文件剥离全部 HTML 注释；未知节与未知行列入报告供人工复核。
- 本脚本只做结构性拆分；句内身份真相／未来／元层词的清洗是独立工作项，脚本只输出「洁净度提示」，不自动改写句子。
- 拆分后可见文件必须另行执行静态校验（worldctl context --check-static），语义项人工复核。
- 安全：已有 _engine 文件时默认不覆盖（合并缺失节）；--force 才重建，并在 tmp/_split_backup_* 备份旧文件。
"""
import re
import sys
import shutil
from datetime import datetime
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        if _s and _s.encoding and _s.encoding.lower().replace("-", "") != "utf8":
            _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _paths import resolve_world, SKILL_DIR

ENGINE_TITLE_RE = re.compile(
    r"世界法则|循环注册|命运层|至暗预写|分支选项|关联叙事线|Guest\s?入口|玩家入口|叙事设计要点|Meta\s?提示"
)
ENGINE_CAMERA_LABELS = ("描写优先顺序", "感官锚点", "专属意象", "视角限制")
VISIBLE_STYLE_RENAME = {"描写重点": "表现倾向", "固定视觉锚点": "视觉特征", "声音锚点": "声音特征", "视角锚点": "行事视角"}
CAMERA_LABELS = ("描写优先顺序", "固定视觉锚点", "声音锚点", "感官锚点", "视角限制", "视角锚点", "专属意象", "描写重点")
CAMERA_LINE_RE = re.compile(r"^\s*[-*]\s*(%s)\s*[:：]" % "|".join(CAMERA_LABELS))


def _route_style_line(ln: str):
    """镜头节单行路由 → (kind, line)。kind: vis / eng。"""
    m = CAMERA_LINE_RE.match(ln)
    if not m:
        return "vis", ln
    label = m.group(1)
    if label in ENGINE_CAMERA_LABELS:
        return "eng", ln
    new_label = VISIBLE_STYLE_RENAME.get(label, label)
    return "vis", ln.replace(label, new_label, 1)
TIMELINE_TITLE = "默认循环时间线"
ENGINE_HINT_LIST = (
    "被击毙", "Mesa 修复", "Mesa·修复", "重置", "每日固定", "日常庆典",
    "Guest入口", "Guest 入口", "关联叙事", "分支选项", "命运层", "至暗预写", "叙事设计要点"
)


def _strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def _parse_blocks(text: str):
    """按标题层级切块 → 根节点(children)。保留原行。"""
    lines = text.split("\n")
    root = {"level": 0, "title": "", "lines": [], "children": []}
    stack = [root]
    for ln in lines:
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            lvl = len(m.group(1))
            title = m.group(2).strip()
            node = {"level": lvl, "title": title, "lines": [], "children": []}
            while len(stack) > 1 and stack[-1]["level"] >= lvl:
                stack.pop()
            stack[-1]["children"].append(node)
            stack.append(node)
        else:
            stack[-1]["lines"].append(ln)
    return root


def _render(node, skip_title: bool = False) -> str:
    out = []
    if not skip_title and node.get("title"):
        out.append("#" * node["level"] + " " + node["title"])
    out.extend(node.get("lines") or [])
    for ch in node.get("children") or []:
        s = _render(ch)
        if s:
            out.append(s)
    return "\n".join(out).strip("\n")


def _is_engine_title(title: str) -> bool:
    return bool(ENGINE_TITLE_RE.search(title or ""))


TIMELINE_META_PAREN = (
    "重置点", "循环版本", "标准死亡结局", "必死节点", "固定触发", "固定高潮",
    "每日固定高潮", "核心触发", "特定代码信号", "时间线严格对齐", "给Guest搭讪窗口",
    "背景音乐功能", "核心节点",
)
TIMELINE_TERMINAL_RE = re.compile(
    r"被回收修复|被回收|被击毙|被制服|被杀|标准死亡结局|修复完成|次日重新部署|次日营地重新部署|等待次日"
)


def _clean_timeline_activity(act: str) -> str:
    """清掉可见作息表里的作者标注／循环结局措辞，保留角色可知的活动。"""
    act = re.sub(r"^[✨⚡📨🔥★☆\s]+", "", act)
    act = re.sub(r"【[^】]*(?:核心节点|必死节点)[^】]*】\s*", "", act)

    def _clean_paren(m):
        body = m.group(1)
        body = re.sub(r"——?非脚本.*$", "", body)
        body = re.sub(r"——?脚本.*$", "", body)
        body = re.sub(r"默认触发[；;]?", "", body)
        body = re.sub(r"并非每轮都发生", "", body)
        body = body.strip("；;—，, ")
        if not body:
            return ""
        if any(k in body for k in TIMELINE_META_PAREN):
            return ""
        return "（" + body + "）"

    act = re.sub(r"（([^（）]*)）", _clean_paren, act)
    act = re.sub(r"——非脚本.*$", "", act)
    act = re.sub(r"→倒下或逃脱.*$", "", act)
    act = re.sub(r"→被打倒/被杀", "", act)
    act = re.sub(r"（或被 Hector 击倒）", "", act)
    return act.strip()


def _split_timeline_block(node):
    """默认循环时间线 → (visible_timeline_md, engine_timeline_md)。"""
    lines = list(node.get("lines") or [])
    for ch in node.get("children") or []:
        lines.extend(_render(ch).split("\n"))
    keep_rows = []
    for ln in lines:
        st = ln.strip()
        if not st:
            continue
        if st.startswith("|"):
            if re.match(r"^\|[-:|\s]+\|$", st):
                continue
            if "时段" in st and "位置" in st and "活动" in st:
                continue
            cells = [c.strip() for c in st.strip("|").split("|")]
            if len(cells) < 3:
                continue
            time_cell, loc_cell, act_cell = cells[0], cells[1], cells[2]
            if any(k in time_cell for k in ("若未触发死亡", "若无触发")):
                time_cell = "其余时间"
            if not re.match(r"^(?:\d{1,2}:\d{2}(?:\s*-\s*(?:\d{1,2}:\d{2}|\?))|其余时间)$", time_cell):
                continue
            act_cell = _clean_timeline_activity(act_cell)
            if not act_cell or TIMELINE_TERMINAL_RE.search(act_cell) or "重置" in act_cell:
                continue
            keep_rows.append(f"| {time_cell} | {loc_cell} | {act_cell} |")
    body = "\n".join(["| 时段 | 位置 | 活动 |", "|------|------|------|"] + keep_rows)
    vis = "## 日常作息\n\n" + body + "\n"
    eng_body = "\n".join(lines).strip("\n")
    eng = "## 默认循环时间线·结局标注\n\n" + eng_body + "\n"
    return vis, eng


def _rewrite_visible_title(title: str) -> str:
    # 仅去掉明显的玩家/作者视角措辞；其余标题保持原文，交给人工清洗项处理。
    t = title
    t = re.sub(r"（给\s*Guest\s*看的角色海报）", "", t)
    t = re.sub(r"（给玩家看的角色海报）", "", t)
    t = re.sub(r"（给观众[^）]*）", "", t)
    t = t.replace("对玩家的默认行为", "对客人的默认行为")
    return t


def _split_camera_node(node):
    """叙事描写视角与重点：角色风格留可见，作家镜头工艺进引擎。"""
    vis_lines, eng_lines = [], []
    for ln in node.get("lines") or []:
        kind, out_ln = _route_style_line(ln)
        (eng_lines if kind == "eng" else vis_lines).append(out_ln)
    vis_children, eng_children = [], []
    for ch in node.get("children") or []:
        if any(lbl in ch.get("title", "") for lbl in ENGINE_CAMERA_LABELS):
            eng_children.append(_render(ch))
            continue
        ch_lines, ch_eng_lines = [], []
        for ln in ch.get("lines") or []:
            kind, out_ln = _route_style_line(ln)
            (ch_eng_lines if kind == "eng" else ch_lines).append(out_ln)
        if ch_eng_lines:
            eng_children.append("\n".join(ch_eng_lines))
        ch_copy = {**ch, "lines": ch_lines}
        vl, el = _split_node(ch_copy)
        if vl:
            vis_children.append(vl)
        eng_children.extend(el)
    vis_parts = []
    if vis_lines or vis_children:
        lines_out = []
        if node.get("title"):
            lines_out.append("#" * node["level"] + " 风格特征")
        lines_out.extend(vis_lines)
        for ch_txt in vis_children:
            lines_out.append(ch_txt)
        vis_parts.append("\n".join(lines_out).strip("\n"))
    eng_parts = []
    if eng_lines or eng_children:
        eng_parts.append("## 叙事描写视角与重点·作家镜头指引\n\n" + "\n".join(eng_lines + eng_children))
    return ("\n\n".join(p for p in vis_parts if p) or None), eng_parts


def _split_node(node):
    """递归拆分单节 → (visible_text|None, list[engine_text])。"""
    title = node.get("title", "") or ""
    level = node.get("level", 0)
    lines = list(node.get("lines") or [])
    children = list(node.get("children") or [])
    # 默认循环时间线：先于世界法则引擎标题处理，保证可见 ## 日常作息 生成
    if TIMELINE_TITLE in title and node.get("children") and "世界法则" not in title:
        vl, el = _split_timeline_block(node)
        return vl, [el]
    if "世界法则" in title and children:
        vis_parts, eng_parts = [], []
        tl_found = False
        for ch in children:
            if TIMELINE_TITLE in (ch.get("title") or ""):
                vl, el = _split_timeline_block(ch)
                vis_parts.append(vl)
                eng_parts.append(el)
                tl_found = True
            else:
                eng_parts.append(_render(ch))
        if lines or not tl_found:
            rest = {**node, "lines": lines, "children": []}
            own = _render(rest)
            if own:
                eng_parts = [own] + eng_parts
        return ("\n\n".join(vis_parts).strip("\n") or None), eng_parts
    if TIMELINE_TITLE in title:
        vl, el = _split_timeline_block(node)
        return vl, [el]
    # 分支选项：可见改为默认选择倾向；引擎保留作者原始参考
    if "分支选项" in title:
        vis_title = title.replace("分支选项", "默认选择倾向")
        vis_node = {**node, "title": vis_title, "children": []}
        eng_block = "## 分支选项·作者原始参考\n\n" + _render(node)
        return _render(vis_node), [eng_block]
    if _is_engine_title(title):
        return None, [_render(node)]
    if "叙事描写视角与重点" in title:
        return _split_camera_node(node)
    # 通用递归
    vis_children, eng_parts = [], []
    for ch in children:
        vl, el = _split_node(ch)
        if vl:
            vis_children.append(vl)
        eng_parts.extend(el)
    vis_lines = list(lines)
    vis_title = _rewrite_visible_title(title)
    if vis_lines or vis_children:
        out = []
        if vis_title:
            out.append("#" * level + " " + vis_title)
        out.extend(vis_lines)
        out.extend(vis_children)
        vis = "\n".join(out).strip("\n")
        if not vis.strip():
            vis = None
    else:
        vis = None
    return vis, eng_parts


ENGINE_READ_ORDER = (
    "世界法则·循环注册", "默认循环时间线·结局标注", "分支选项·作者原始参考",
    "Guest 入口", "关联叙事线", "叙事设计要点", "Meta 提示", "补充设定（角色设计）",
)
ENGINE_AUTHOR_ORDER = (
    "命运层", "至暗预写", "叙事描写视角与重点·作家镜头指引", "补充设定（作者注记）",
)


def _canon_engine_title(title: str):
    """引擎/作者节标题 → (分组, 标准标题)；未知标题返回 (None, 原标题)。"""
    t = re.sub(r"^[^\w\u4e00-\u9fff]+", "", title or "").strip()
    if "觉醒后可知" in t or "清洗移出" in t:
        return ("drop", None)
    if "世界法则" in t or "循环注册" in t:
        return ("read", "世界法则·循环注册")
    if "默认循环时间线" in t:
        return ("read", "默认循环时间线·结局标注")
    if "分支选项" in t:
        return ("read", "分支选项·作者原始参考")
    if (("Guest" in t or "游客" in t) and "入口" in t) or "玩家入口" in t:
        return ("read", "Guest 入口")
    if "关联叙事线" in t:
        return ("read", "关联叙事线")
    if "叙事设计要点" in t:
        return ("read", "叙事设计要点")
    if "Meta" in t and "提示" in t:
        return ("read", "Meta 提示")
    if "命运层" in t:
        return ("author", "命运层")
    if "至暗预写" in t:
        return ("author", "至暗预写")
    if "叙事描写视角与重点" in t or "作家镜头指引" in t:
        return ("author", "叙事描写视角与重点·作家镜头指引")
    if "补充设定" in t:
        if "作者注记" in t:
            return ("author", "补充设定（作者注记）")
        return ("read", "补充设定（角色设计）")
    return (None, t)


def _normalize_engine_document(title_line: str, engine_parts: list[str]) -> str:
    """把拆出的引擎块整理为「底层机制（觉醒/变质可读）」＋「作者层（永不可读）」双分区。"""
    raw = "\n\n".join(p for p in engine_parts if p and p.strip())
    buckets: dict[str, list[str]] = {}
    extra_author: list[str] = []
    inline_guest: list[str] = []
    inline_rel: list[str] = []
    cur = None
    cur_lines: list[str] = []
    cur_level = 2

    def flush():
        nonlocal cur, cur_lines
        if cur is None:
            return
        kind, cat = cur
        body = "\n".join(cur_lines).strip("\n")
        if kind == "drop":
            pass
        elif kind in ("read", "author"):
            if body.strip():
                buckets.setdefault(cat, []).append(body.strip("\n"))
        elif kind is None:
            if body.strip():
                extra_author.append("#" * cur_level + " " + cat + "\n\n" + body.strip("\n"))
        cur = None
        cur_lines = []

    for ln in raw.splitlines():
        m = re.match(r"^(#{1,4})\s+(.*)$", ln)
        if m and len(m.group(1)) >= 2:
            flush()
            cur_level = len(m.group(1))
            cur = _canon_engine_title(m.group(2).strip())
            cur_lines = []
        elif cur is not None:
            cur_lines.append(ln)
    flush()

    for cat in list(buckets):
        new_bodies = []
        for body in buckets[cat]:
            kept = []
            for ln in body.splitlines():
                m1 = re.match(r"^\*\*Guest\s?入口[:：]\*\*\s*(.*)$", ln.strip())
                if m1:
                    inline_guest.append(m1.group(1).strip()); continue
                m2 = re.match(r"^\*\*关联叙事[:：]\*\*\s*(.*)$", ln.strip())
                if m2:
                    inline_rel.append(m2.group(1).strip()); continue
                kept.append(ln)
            b = "\n".join(kept).strip("\n")
            if b.strip():
                new_bodies.append(b)
        buckets[cat] = new_bodies
    if "Guest 入口" not in buckets and inline_guest:
        buckets["Guest 入口"] = ["\n".join("- " + x for x in inline_guest if x)]
    if "关联叙事线" not in buckets and inline_rel:
        buckets["关联叙事线"] = ["\n".join("- " + x for x in inline_rel if x)]

    def render_group(order, heading, include_extra=False):
        parts = [heading]
        for cat in order:
            bodies = []
            for b in buckets.get(cat, []):
                b = b.strip()
                if b and b not in bodies:
                    bodies.append(b)
            if bodies:
                parts.append(f"### {cat}\n\n" + "\n\n".join(bodies))
        if include_extra:
            for ex in extra_author:
                parts.append(ex)
        if len(parts) == 1:
            parts.append("（无）")
        return "\n\n".join(parts)

    title = title_line or "# 角色名 — 引擎／作者档案（角色不可见）"
    out = [title, render_group(ENGINE_READ_ORDER, "## 底层机制（觉醒/变质可读）"),
           render_group(ENGINE_AUTHOR_ORDER, "## 作者层（永不可读）", include_extra=True)]
    out_text = "\n\n".join(out).rstrip() + "\n"
    out_text = re.sub(r"\n{3,}", "\n\n", out_text)
    return out_text


def _split_char_text(text: str):
    report: list[str] = []
    root = _parse_blocks(text)
    title_line = ""
    top_nodes = []
    for node in root["children"]:
        if node["level"] == 1 and not title_line:
            title_line = "# " + node["title"]
            top_nodes.extend(node.get("children") or [])
        else:
            top_nodes.append(node)
    visible_parts, engine_parts = [], []
    for node in top_nodes:
        vl, el = _split_node(node)
        if vl:
            visible_parts.append(vl)
        if el:
            engine_parts.extend(el)
        if _is_engine_title(node.get("title", "")):
            report.append(f"[引擎] {node.get('title','')}")
        elif any(k in (node.get("title") or "") for k in ("情景与叙事", "叙事描写视角与重点", "世界法则")):
            report.append(f"[拆分] {node.get('title','')}")
    vis_md = (title_line + "\n\n" if title_line else "") + "\n\n".join(p for p in visible_parts if p.strip()) + "\n"
    vis_md = _strip_comments(vis_md)
    vis_md = re.sub(r"\n{3,}", "\n\n", vis_md)
    eng_title = f"# {title_line[2:] if title_line else ''} — 引擎／作者档案（角色不可见）"
    eng_md = _normalize_engine_document(eng_title, engine_parts)
    return vis_md, eng_md, report


def _merge_engine_text(existing: str, new: str) -> tuple[str, int]:
    """按顶层 ## 标题合并引擎节；同标题保留现有内容，只追加缺失节。返回 (text, 新增节数)。"""
    if not existing.strip():
        return new, (1 if "## " in new else 0)

    def split_blocks(t: str):
        lines = t.split("\n")
        head = []
        blocks = []
        cur = None
        for ln in lines:
            if ln.startswith("## "):
                if cur is not None:
                    blocks.append("\n".join(cur).strip("\n"))
                cur = [ln]
            elif cur is None:
                head.append(ln)
            else:
                cur.append(ln)
        if cur is not None:
            blocks.append("\n".join(cur).strip("\n"))
        return "\n".join(head).strip("\n"), blocks

    ehead, eblocks = split_blocks(existing)
    nhead, nblocks = split_blocks(new)
    existing_titles = {b.split("\n", 1)[0].strip() for b in eblocks if b.strip()}
    added = 0
    for b in nblocks:
        if not b.strip():
            continue
        title = b.split("\n", 1)[0].strip()
        if title in existing_titles:
            continue
        eblocks.append(b)
        existing_titles.add(title)
        added += 1
    head = ehead if ehead else nhead
    out = (head + "\n\n" if head else "") + "\n\n".join(eblocks) + "\n"
    return out, added


def main():
    argv = sys.argv[1:]
    apply = "--apply" in argv
    force = "--force" in argv
    source_dir = None
    if "--source-dir" in argv:
        i = argv.index("--source-dir")
        if i + 1 >= len(argv):
            print("用法错误：--source-dir 需要目录", file=sys.stderr)
            sys.exit(1)
        source_dir = Path(argv[i + 1])
        del argv[i:i + 2]
    argv = [a for a in argv if a not in ("--apply", "--force")]
    if not argv:
        print("用法: python3 scripts/split_char_archive.py <世界名> [角色名 ...] [--apply] [--force] [--source-dir DR]", file=sys.stderr)
        sys.exit(1)
    world_dir = resolve_world(argv[0])
    roles = argv[1:]
    chars_dir = world_dir / "characters"
    src_dir = source_dir if source_dir is not None else chars_dir
    files = []
    for p in sorted(src_dir.glob("CHAR_*.md")):
        name = p.stem[len("CHAR_"):]
        if roles and name not in roles:
            continue
        files.append((name, p))
    if not files:
        print("未找到匹配的 CHAR_*.md")
        sys.exit(1)
    eng_dir = chars_dir / "_engine"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = world_dir / "tmp" / f"_split_backup_{timestamp}" if apply else None
    if apply:
        eng_dir.mkdir(parents=True, exist_ok=True)
        if backup_dir:
            backup_dir.mkdir(parents=True, exist_ok=True)
    for name, fp in files:
        text = fp.read_text(encoding="utf-8")
        vis_md, eng_md, report = _split_char_text(text)
        vis_fp = chars_dir / fp.name
        eng_fp = eng_dir / f"CHAR_{name}.md"
        print(f"== {fp.name} ==")
        for r in report:
            print("  " + r)
        print(f"  可见 {len(vis_md)} 字 → characters/{vis_fp.name}；引擎 {len(eng_md)} 字 → characters/_engine/{eng_fp.name}")
        # 报告未知节/可疑词
        for ln in vis_md.split("\n"):
            if any(k in ln for k in ENGINE_HINT_LIST) or any(k in ln for k in ("Host", "循环", "觉醒")):
                # 仅报告——内容清洗需人工/独立工作项
                print(f"  [洁净度提示] {ln.strip()[:120]}")
        if apply:
            if backup_dir:
                if vis_fp.exists():
                    shutil.copy2(vis_fp, backup_dir / vis_fp.name)
                if eng_fp.exists():
                    shutil.copy2(eng_fp, backup_dir / f"engine_{eng_fp.name}")
            if eng_fp.exists() and not force:
                old = eng_fp.read_text(encoding="utf-8")
                merged, added = _merge_engine_text(old, eng_md)
                if added:
                    eng_fp.write_text(merged, encoding="utf-8", newline="")
                    print(f"  [ENGINE-MERGE] 追加 {added} 个引擎节；已有内容保留")
                else:
                    print("  [ENGINE-SKIP] 已有引擎节，未覆盖；无新增节")
            else:
                eng_fp.write_text(eng_md, encoding="utf-8", newline="")
            vis_fp.write_text(vis_md, encoding="utf-8", newline="")
            print("  [WRITE] 已写可见档案" + ("与引擎档案" if force or not eng_fp.exists() else ""))
    if not apply:
        print("\n（预演模式：未写入；确认报告后加 --apply 落盘）")
    elif backup_dir:
        print(f"\n[BACKUP] 旧档案备份: {backup_dir}")


if __name__ == "__main__":
    main()
