# DSH WSL Tray

一个 Windows 托盘小工具，用于快速启动/管理运行在 **WSL2** 里的 [DeepSeek Harness (DSH)](https://www.deepseek.com/) Web 服务。

双击 `dsh-tray.exe` 即可：自动在 WSL 中拉起 DSH、抓取带 token 的 URL 并用默认浏览器打开。托盘图标提供重启、停止、打开日志等操作。

## 为什么需要它

在 WSL2 里手动跑 `dsh web` 有几个坑，这个项目把它们都解决了：

1. **后台进程活不下来**：从 `wsl.exe` 启动的后台进程会随 WSL 会话一起被杀。
   → 方案：用 **systemd user service** 管理 DSH 进程。
2. **token URL 每次启动都变**：需要抓最新的一条才能打开。
   → 方案：服务包装脚本把 URL 单独写入 `~/dsh-logs/dsh-url.txt`，托盘程序读它。
3. **启动失败会覆盖日志、丢掉旧 token**：日志被 `>` 覆盖写。
   → 方案：systemd 用 `append:` 追加日志；失败时 `dsh-url.txt` 保留上一次的可用 URL。
4. **DSH 只在有 TTY 时打印 URL**：无终端时不输出，抓不到 token。
   → 方案：用 `script -q -e -c ...` 分配伪终端。

## 目录结构

```
dsh-wsl-tray/
├── dsh-tray.py            # 托盘程序源码（Windows 侧）
├── icon.png               # 托盘/ exe 图标（DSH 鲸鱼 logo）
├── build.bat              # 一键打包成单文件 exe
├── config.example.json    # 可选配置模板
├── wsl/
│   └── install-wsl.sh     # 在 WSL 内安装 systemd 服务
└── README.md              # 本文档
```

## 在新机器上的部署步骤

假设目标机器已安装 WSL2 + Ubuntu，并已按官方指南装好 Node 24 / nvm / DSH CLI（`@deepseek-ai/dsh`）。

### 第一步：在 WSL 里安装服务

把 `wsl/install-wsl.sh` 复制到 WSL 里，比如 `~/install-wsl.sh`，然后：

```bash
chmod +x ~/install-wsl.sh
bash ~/install-wsl.sh
```

脚本会自动根据当前 `$HOME` 生成 systemd 服务和启动脚本，开启 linger，并启动 DSH。
最后会打印出带 token 的 URL——说明安装成功。

可配置的环境变量（一般不用改）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `DSH_NODE_VERSION` | `24` | nvm 中使用的 Node 大版本 |
| `DSH_PORT` | `3080` | DSH Web 端口 |
| `DSH_HOME_DIR` | `$HOME/.dsh` | DSH 数据目录 |
| `DSH_SERVICE_NAME` | `dsh.service` | systemd 单元名 |
| `DSH_NO_START` | `0` | 设为 `1` 则安装后不自动启动 |

验证：

```bash
systemctl --user status dsh.service
cat ~/dsh-logs/dsh-url.txt      # 当前 token URL
tail -f ~/dsh-logs/web.log      # 日志
```

### 第二步：构建 Windows 托盘 exe

在 Windows 上，确保 `python` 在 PATH 中（3.10+），然后双击 `build.bat`。
首次构建会自动创建 `.venv` 并安装 `pystray`、`Pillow`、`PyInstaller`。

产物：`dist\dsh-tray.exe`（单文件，可单独拷走使用）。

> 如果 pip 下载慢，可在 build.bat 的 pip 命令里加国内镜像，例如
> `-i https://mirrors.aliyun.com/pypi/simple/`。

### 第三步：使用

双击 `dist\dsh-tray.exe`：

- 自动检查 WSL 里的 DSH 服务，没运行就拉起
- 用默认浏览器打开带 token 的链接
- 托盘出现鲸鱼图标，右键菜单：

| 菜单项 | 行为 |
|---|---|
| 打开 DSH | 重新打开带 token 的链接 |
| 重启 DSH | 干净重启 + 自动打开新 token 链接 |
| 停止 DSH | 停止 WSL 里的 DSH 服务 |
| 打开日志文件 | 优先 Notepad++，没有则用记事本 |
| 退出（保持 DSH 运行） | 只退出托盘程序，DSH 继续运行 |

## 配置（可选）

程序自动检测 WSL 发行版、用户和 home，通常无需配置。如需覆盖，任选其一：

- **环境变量**：`WSL_DISTRO`、`DSH_WSL_USER`、`DSH_WSL_HOME`、`DSH_SERVICE`、`DSH_PORT`
- **config.json**：复制 `config.example.json` 为 `config.json`，放到 exe 同目录（或源码同目录），按需填写。

多 WSL 发行版的机器，用 `WSL_DISTRO` 或 `config.json` 的 `wsl_distro` 指定目标。

## 常见问题

**Q：托盘程序显示"已停止"，但 WSL 里手动能启动？**
检查 `systemctl --user is-active dsh.service`。若 unit 不存在，重跑 `install-wsl.sh`。

**Q：浏览器打开的链接报 401？**
token 可能是上一次的（服务重启后未刷新）。点托盘菜单"重启 DSH"生成新 token，或查看 `~/dsh-logs/dsh-url.txt`。

**Q：WSL 重启后 DSH 会自动运行吗？**
会。已执行 `loginctl enable-linger`，systemd user service 会在 WSL 启动后自动拉起（前提是 service 已 `enable`，安装脚本会做）。

**Q：想换端口？**
在 `install-wsl.sh` 里设 `DSH_PORT`，在托盘侧设 `DSH_PORT` 环境变量或 `config.json` 的 `port`，两边保持一致。
