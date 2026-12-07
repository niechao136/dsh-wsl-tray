# DSH WSL Tray

一个 Windows 托盘小工具，用于快速启动/管理运行在 **WSL2** 里的 [DeepSeek Harness (DSH)](https://www.deepseek.com/) Web 服务。

双击 `dsh-tray.exe` 即可：自动在 WSL 中拉起 DSH、抓取带 token 的 URL 并用默认浏览器打开。托盘图标提供重启、停止、打开日志等操作。

## 为什么需要它

在 WSL2 里手动跑 `dsh web` 有几个坑，这个项目把它们都解决了：

1. **后台进程活不下来**：从 `wsl.exe` 启动的后台进程会随 WSL 会话一起被杀。
   → 方案：用 **systemd user service** 管理 DSH 进程。
2. **关闭所有终端后 WSL 会关掉，DSH 随之断线**：WSL2 是真正的虚拟机，没有 WSL 进程时 Windows 会自动关闭它。
   → 方案：**保活机制**（WSL 内 `sleep infinity` 服务 + Windows 登录自启的隐藏启动项）。
3. **token URL 每次启动都变**：需要抓最新的一条才能打开。
   → 方案：服务包装脚本把 URL 单独写入 `~/dsh-logs/dsh-url.txt`，托盘程序读它。
4. **启动失败会覆盖日志、丢掉旧 token**：日志被 `>` 覆盖写。
   → 方案：systemd 用 `append:` 追加日志；失败时 `dsh-url.txt` 保留上一次的可用 URL。
5. **DSH 只在有 TTY 时打印 URL**：无终端时不输出，抓不到 token。
   → 方案：用 `script -q -e -c ...` 分配伪终端。
6. **重启时闪一堆 cmd 窗口、卡很久**：每次 `wsl.exe` 调用都会闪窗口，且 WSL 冷启动慢。
   → 方案：所有调用用 `CREATE_NO_WINDOW` 隐藏窗口；等待逻辑放进**单次** WSL 调用内轮询，而不是 Windows 侧每秒调一次。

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

### 第二步：安装 Windows 侧保活（推荐）

```cmd
windows\install-keepalive.bat
```

**为什么需要它**：WSL2 是一台真实的虚拟机。当 WSL 里没有任何进程时，Windows 会在闲置一小段时间后自动关闭这台 VM——里面运行的 DSH 也随之断开。这个脚本会在 Windows 启动文件夹里放一个隐藏的 VBS 启动项，登录时自动运行一个常驻的 `sleep infinity` 进程，从而阻止 VM 自动关闭。

即使不装，WSL 侧也安装了 `wsl-keepalive.service`；但 VM 完全关闭后需要外部先把它唤醒，所以 Windows 侧这一层才是真正保证「关掉所有终端也不断线」的关键。

### 第三步：构建 Windows 托盘 exe

在 Windows 上，确保 `python` 在 PATH 中（3.10+），然后双击 `build.bat`。
首次构建会自动创建 `.venv` 并安装 `pystray`、`Pillow`、`PyInstaller`。

产物：`dist\dsh-tray.exe`（单文件，可单独拷走使用）。

> 如果 pip 下载慢，可在 build.bat 的 pip 命令里加国内镜像，例如
> `-i https://mirrors.aliyun.com/pypi/simple/`。

### 第四步：使用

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

**Q：DSH 必须依赖 WSL 一直运行吗？关掉所有终端就断线是怎么回事？**

是的，DSH 运行在 WSL2 里，**WSL2 虚拟机必须处于运行状态** DSH 才可用。

WSL2 是一台真实的轻量虚拟机。默认情况下，当 WSL 里没有任何进程运行时，Windows 会在一小段闲置时间后**自动关闭这台 VM**，里面的一切（包括 systemd 和 DSH）随之停止。所以「关掉所有 WSL 终端 → DSH 断线」是默认行为，不是 bug。

解决办法是让 WSL 里始终有一个进程存在。**必须两层都装**，因为它们的失败模式不同：

| 层级 | 机制 | 作用 |
|---|---|---|
| Windows 侧（关键） | 启动文件夹的 `DSH-WSL-KeepAlive.vbs` → `wsl.exe -d Ubuntu --exec /bin/sleep infinity` | 让 **wsl.exe 自身常驻**，Windows 因此认为 WSL 仍在被使用，不会回收 VM |
| WSL 内（辅助） | `wsl-keepalive.service`（`sleep infinity`） | VM 内保持一个进程；配合 linger，在 VM 启动后维持活跃状态 |

**这里有一个容易踩的坑**：必须用 `--exec` 而不是 `-e bash -lc "..."`。

- `wsl.exe -e bash -lc "sleep infinity"`：wsl.exe 启动 shell 后**自身会退出**，Windows 看不到 WSL 进程，VM 照样被回收。
- `wsl.exe --exec /bin/sleep infinity`：wsl.exe **常驻不退出**，VM 才真正被"钉住"。

两者都由安装脚本自动配置。装好后关闭所有终端窗口，DSH 仍然在线（已实测：关闭终端 90 秒后 WSL uptime 持续增长、DSH 保持 active）。

注意：`wsl --shutdown` 是强制关闭，会无视保活进程直接杀掉 VM——这是预期行为。执行后保活进程消失，需要重新运行 `windows\install-keepalive.bat`（或重新登录 Windows）来恢复。

**Q：为什么重启时会闪 cmd 窗口、而且等很久？**

- **闪窗**：每次调用 `wsl.exe` 理论上都会创建一个控制台。程序已用 `CREATE_NO_WINDOW` 隐藏所有调用窗口，并把等待逻辑合并成**一次** WSL 调用（在 bash 内部轮询），而不是每秒调一次。
- **等很久**：如果 WSL 当时是关闭状态，第一次调用需要**冷启动整个 Ubuntu 虚拟机**（约 20–30 秒），这期间无法避免等待。程序会先做一次预热调用（`_ensure_wsl_up`），再执行启动，避免后续每一步都超时重试。装好保活后，WSL 通常一直在线，就不会再遇到冷启动等待。

**Q：托盘程序显示"已停止"，但 WSL 里手动能启动？**
检查 `systemctl --user is-active dsh.service`。若 unit 不存在，重跑 `install-wsl.sh`。

**Q：浏览器打开的链接报 401？**
token 可能是上一次的（服务重启后未刷新）。点托盘菜单"重启 DSH"生成新 token，或查看 `~/dsh-logs/dsh-url.txt`。

**Q：WSL 重启后 DSH 会自动运行吗？**
会。已执行 `loginctl enable-linger`，且 `dsh.service` 已 `enable`，systemd user service 会在 WSL 启动后自动拉起。
若发现 `systemctl --user is-enabled dsh.service` 返回 `disabled`，执行一次
`systemctl --user enable dsh.service` 即可（安装脚本会做这一步）。

**Q：想换端口？**
在 `install-wsl.sh` 里设 `DSH_PORT`，在托盘侧设 `DSH_PORT` 环境变量或 `config.json` 的 `port`，两边保持一致。
