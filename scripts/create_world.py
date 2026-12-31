#!/usr/bin/env python3
# create_world.py — 创建新世界脚手架（只生成 .md 静态骨架·零 yaml）
# 用法: python3 scripts/create_world.py <世界名>
# 动态文件（states/ 下 yaml）由启动世界 init-states 物化生成（见 references/session_recovery.md 第二章）
# 创作填充顺序见 references/session_recovery.md 第一章
import os, re, shutil, sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        if _s and _s.encoding and _s.encoding.lower().replace("-", "") != "utf8":
            _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _paths import SKILL_DIR, worlds_root

WORLDS_ROOT = worlds_root()


USAGE = "用法: python3 scripts/create_world.py <世界名>"


def main():
    argv = sys.argv[1:]
    if argv and argv[0] in ("-h", "--help"):
        print(USAGE)
        print("在 worlds 根下创建新世界脚手架（仅 .md 静态骨架）。世界名只能包含字母/数字/下划线/连字符，且不能以连字符开头。")
        sys.exit(0)
    if not argv or not argv[0]:
        print(USAGE, file=sys.stderr)
        sys.exit(1)
    world = argv[0]
    if world.startswith("-"):
        print(f"错误: 世界名不能以连字符开头: '{world}'（查看用法: --help）", file=sys.stderr)
        sys.exit(1)

    # 世界名校验：仅字母/数字/下划线/连字符（防路径穿越）——与旧 create_world.py 一致
    if not re.fullmatch(r"[A-Za-z0-9_-]+", world):
        print("错误: 世界名只能包含字母/数字/下划线/连字符", file=sys.stderr)
        sys.exit(1)

    world_dir = WORLDS_ROOT / world
    if world_dir.is_dir():
        print(f"错误: 世界 '{world}' 已存在: {world_dir}", file=sys.stderr)
        sys.exit(1)

    for sub in ("", "characters", "characters/_engine", "states", "states/_engine", "story_architecture"):
        (world_dir / sub).mkdir(parents=True, exist_ok=True)

    for f in ("SETTING.md", "SETTING.public.md"):
        src = SKILL_DIR / "templates" / f
        if src.is_file():
            shutil.copy2(src, world_dir / f)
            print(f"  生成: {f}")
        else:
            print(f"  警告: 模板缺失 templates/{f}", file=sys.stderr)

    seed_src = SKILL_DIR / "templates" / "CONFLICTS_SEED.md"
    if seed_src.is_file():
        shutil.copy2(seed_src, world_dir / "story_architecture" / "CONFLICTS_SEED.md")
        print("  生成: story_architecture/CONFLICTS_SEED.md")
    else:
        print("  警告: 模板缺失 templates/CONFLICTS_SEED.md", file=sys.stderr)

    print("")
    print(f"已创建世界 '{world}': {world_dir}（仅 .md 静态骨架·零 yaml）")
    print("")
    print("【待填清单】创作填充顺序（见 references/session_recovery.md 第一章）:")
    print("  1. SETTING.md                世界观/地理/势力/规则＋必填：故事弧线/核心高压法则/价值观逼迫引擎/世界倒计时")
    print("     SETTING.public.md         角色可见公开世界常识（时代与地点/公共规则/公开势力/公共常识）")
    print("  2. characters/               每角色两份档案：CHAR_{名}.md（角色可见·templates/CHAR_.md）＋ _engine/CHAR_{名}.md（引擎／作者·templates/CHAR_engine.md）")
    print("  3. story_architecture/        故事架构（CONFLICTS_SEED.md 2-5 条冲突种子·LOOPS.md 循环世界必填【协调索引·完整日程在各 CHAR_ 日常作息】·CROSS_NARRATIVES.md 可选）")
    print("  4. regions/                   可选·区域静态档案（REGION.md 引擎·REGION.public.md 角色可见·见 templates/REGION.md／REGION.public.md）")
    print("")
    print("动态文件（states/ 下 yaml）由『启动世界』init-states 物化生成。")
    sys.exit(0)


if __name__ == "__main__":
    main()
