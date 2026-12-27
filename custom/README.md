# 私有化自建维护说明（零冲突合并上游）

本仓库采用**编译期注入 + 独立工作流**架构，上游 `kunkundi/crossdesk` 的所有源码文件保持 100% 原样，确保后续同步上游功能更新时**零合并冲突**。

## 文件说明

- `custom/brand.json`：唯一私有配置源（信令域名、更新清单地址、下载站、GitHub 仓库、Ed25519 更新验签公钥）。
- `custom/apply_branding.py`：CI 编译前自动执行的私有化注入脚本，替换全平台（桌面端、Android、iOS、HarmonyOS、CLI、MCP）的默认服务器、更新检查源、下载地址与仓库指向，并校验核心运行源码无官方域名残留。
- `custom/sync_workflows.py`：从上游 `.github/workflows/build*.yml` 自动派生 `.github/workflows/custom-build*.yml`。

## 日常合并上游更新流程

1. 直接在 GitHub 点击 **Sync fork**，或在本地执行：
   ```bash
   git fetch upstream
   git merge upstream/dev
   ```
   因不修改任何上游文件，合并过程无冲突。
2. 仅当上游修改了 `.github/workflows/build*.yml`（例如升级了构建镜像或工具链版本）时，运行一次：
   ```bash
   python custom/sync_workflows.py
   ```
3. 推送到 `origin/dev`（或在 GitHub Actions 手动运行 **Custom Build (Private)**），等待编译完成后将产物同步至 `sz` 服务器 `/opt/1panel/www/sites/desk.lalkk.com/index/downloads/`，并在 `sz` 上执行：
   ```bash
   python3 /opt/crossdesk/rebuild-downloads-index.py
   ```
   即可同步刷新下载中心页面与带 Ed25519 签名的 `https://desk.lalkk.com/version.json`，所有已安装桌面端将自动检测到新版本并支持应用内验签更新。
