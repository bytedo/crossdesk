#!/usr/bin/env python3
"""编译期私有化注入脚本。

根据 custom/brand.json，在构建前将工作区中各平台的默认信令服务器、
版本更新清单地址、安装包下载地址、官网与 GitHub 仓库指向替换为私有配置。
上游源码在 Git 仓库中保持 100% 原样，合并上游更新时永不产生合并冲突。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAND_FILE = ROOT / "custom" / "brand.json"

# 跳过不需要替换的目录与文档（例如自托管证书说明文档中的 api.crossdesk.cn_root.crt）
SKIP_DIRS = {
    ".git",
    ".github",
    "build",
    "custom",
    "deps",
    "docker",
    "docs",
    "localization",
    "node_modules",
    "plugins",
}

# 跳过只含示例公告文案或第三方许可证静态声明、无需替换的文件
SKIP_FILES = {
    "apps/android/test/android/java/cn/crossdesk/mobile/AnnouncementInboxTest.java",
}

# 允许处理的源码与构建脚本后缀
ALLOWED_EXTS = {
    ".h",
    ".hpp",
    ".c",
    ".cc",
    ".cpp",
    ".mm",
    ".slint",
    ".lua",
    ".nsi",
    ".java",
    ".kt",
    ".swift",
    ".ets",
    ".ts",
    ".js",
    ".cjs",
    ".mjs",
    ".py",
    ".json",
    ".xml",
    ".plist",
    ".rc",
}

# 严格校验绝不能残留官方服务域名的关键运行目录
STRICT_VERIFY_ROOTS = (
    "apps/desktop/src",
    "apps/desktop/xmake",
    "apps/desktop/scripts/windows/nsis_script.nsi",
    "apps/android/app/src",
    "apps/ios/CrossDeskMobile",
    "apps/harmony/entry/src",
    "apps/mcp/src",
    "apps/mcp/ui",
    "libs/controller",
)


def load_brand() -> dict:
    """读取并校验私有品牌配置。"""
    data = json.loads(BRAND_FILE.read_text(encoding="utf-8"))
    for key in (
        "signal_host",
        "signal_port",
        "update_host",
        "download_origin",
        "website_url",
        "github_repo",
    ):
        if key not in data or not str(data[key]).strip():
            raise ValueError(f"custom/brand.json 缺少必要配置项: {key}")
    return data


def build_replacements(brand: dict) -> list[tuple[str, str]]:
    """按从长到短顺序构建替换规则，避免短字符串抢先破坏完整 URL。"""
    signal_host = brand["signal_host"].strip()
    update_host = brand["update_host"].strip()
    download_origin = brand["download_origin"].strip().rstrip("/")
    website_url = brand["website_url"].strip()
    website_no_slash = website_url.rstrip("/")
    github_url = f"https://github.com/{brand['github_repo'].strip()}"

    return [
        # 1. 版本清单 URL 与主机名
        (
            "https://version.crossdesk.cn/version.json",
            f"https://{update_host}/version.json",
        ),
        ("version.crossdesk.cn", update_host),
        # 2. 安装包下载源（兼容带/不带尾斜杠两种写法）
        ("https://downloads.crossdesk.cn/", f"{download_origin}/"),
        ("https://downloads.crossdesk.cn", download_origin),
        # 3. 信令默认服务器主机名
        ("api.crossdesk.cn", signal_host),
        # 4. 隐藏桌面端更新弹窗底部显性网址文本（保留点击跳转功能）
        (
            'text: UiStrings.access-website + "https://crossdesk.cn";',
            "text: UiStrings.access-website;",
        ),
        # 5. 官网链接与更新回退链接
        ("https://www.crossdesk.cn/", website_url),
        ("https://www.crossdesk.cn", website_no_slash),
        ("https://crossdesk.cn/", website_url),
        ("https://crossdesk.cn", website_url),
        # 6. GitHub 仓库指向（反馈、Release 回退、关于页源码信息）
        ("https://github.com/kunkundi/crossdesk", github_url),
    ]


def iter_target_files() -> list[Path]:
    """遍历所有候选源码文件。"""
    result: list[Path] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        parts = rel.split("/")
        if parts[0] in SKIP_DIRS or any(p in SKIP_DIRS for p in parts[:-1]):
            continue
        if rel in SKIP_FILES:
            continue
        if path.suffix.lower() not in ALLOWED_EXTS:
            continue
        result.append(path)
    return result


def verify_no_leaks(brand: dict) -> list[str]:
    """核查核心运行源码中是否仍残留官方服务域名。"""
    forbidden = (
        "api.crossdesk.cn",
        "version.crossdesk.cn",
        "downloads.crossdesk.cn",
    )
    leaks: list[str] = []
    for rel_root in STRICT_VERIFY_ROOTS:
        target = ROOT / rel_root
        if not target.exists():
            continue
        files = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file())
        for path in files:
            if path.suffix.lower() not in ALLOWED_EXTS:
                continue
            rel = path.relative_to(ROOT).as_posix()
            if rel in SKIP_FILES:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for lineno, line in enumerate(text.splitlines(), 1):
                for token in forbidden:
                    if token in line:
                        leaks.append(f"{rel}:{lineno}: 残留 {token} -> {line.strip()}")
    return leaks


def main() -> int:
    # 兼容英文版 Windows Runner 默认 cp1252 终端编码
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    brand = load_brand()
    replacements = build_replacements(brand)
    changed_files: list[tuple[str, int]] = []

    for path in iter_target_files():
        try:
            original = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        updated = original
        hits = 0
        for old, new in replacements:
            if old in updated:
                hits += updated.count(old)
                updated = updated.replace(old, new)
        if updated != original:
            # 兼容 Ubuntu 20.04 构建容器中的 Python 3.8（Path.write_text 无 newline 参数）
            with path.open("w", encoding="utf-8", newline="") as fp:
                fp.write(updated)
            changed_files.append((path.relative_to(ROOT).as_posix(), hits))

    print(
        f"[apply_branding] 已向 {len(changed_files)} 个文件注入私有配置 "
        f"(signal={brand['signal_host']}:{brand['signal_port']}, "
        f"update=https://{brand['update_host']}/version.json, "
        f"downloads={brand['download_origin']}, repo={brand['github_repo']})"
    )
    for rel, count in changed_files:
        print(f"  - {rel} ({count} 处)")

    leaks = verify_no_leaks(brand)
    if leaks:
        print("[apply_branding] 错误：核心源码仍检测到官方域名残留：", file=sys.stderr)
        for item in leaks:
            print(f"  ! {item}", file=sys.stderr)
        return 1

    print("[apply_branding] 校验通过：核心运行源码无官方服务域名残留。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
