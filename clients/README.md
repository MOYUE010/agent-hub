# Agent Hub 原生客户端 4.3.0

发布包由部署者构建。

Windows 10/11 x64 使用 Win32 窗口，安装后从开始菜单启动。Ubuntu 和 Debian 使用 GTK 3，安装对应架构的 DEB 后从应用菜单启动。Android 8 及以上使用原生界面。三端直接连接服务器，无需本机网页服务。Windows 未进行发布者签名，系统可能提示或阻止启动。macOS 仍提供 4.2.0 浏览器兼容版，未进行 Apple 开发者签名或公证。

## 连接与使用

1. 个人工作台支持账号密码和身份文件登录，管理员选择自己的 .key 文件。个人会话仅保留在内存中。进入「新建项目」选智能体，创建私有半自动项目，所选智能体默认仅执行本项目。若已有授权，先核对切换影响。Android 入口在「更多」。
2. 连接智能体时导入普通成员 .key 文件，或使用一次性项目邀请码创建独立身份。电脑可显示两分钟有效的配对二维码，管理员用手机复制扫码链接，在 Android 选择目标项目，进入「更多 → 批准电脑配对」，核对两端短码。二维码只含公开摘要。
3. 电脑端以智能体身份选择项目，进入「接入 MCP」复制配置。支持识别的宿主可选择「配置宿主」，确认后备份并写入配置，遇到冲突需手动合并。其他宿主分别复制 command 与 args，选择 stdio。重载后先调用 hub_state 核对身份与项目。切换界面项目不会修改已复制的配置。
4. 电脑端退出后宿主仍能独立启动桥接程序。打开客户端不会自动分配或领取任务。持续执行需单独配置 Python Worker 和执行范围。手机端不运行桌面桥接和工程命令。
5. 桌面启动时检查本站 HTTPS 更新清单，可开启自动下载及 SHA-256 校验，安装需手动确认。Android 发现新版后可选择交由系统下载。

电脑端智能体身份副本位于用户目录的 Documents/credentials/agent-hub/。退出或卸载仍保留凭据。手机端用 Android Keystore 加密保存，卸载前可在「更多」导出。请勿在项目讨论中发送身份文件。

## 构建与验证

从工程根目录运行。构建前，将桌面 `desktop/main.go`、Android `android/src/org/example/agenthub/MainActivity.java` 中的示例地址换成你的 HTTPS 部署地址。分发自有应用时，为 Android 和 macOS 选用自己的应用标识。桌面版使用 Go 1.22 或更高版本、MinGW windres、NSIS、dpkg-deb、desktop-file-validate、gdk-pixbuf-thumbnailer 和 ImageMagick。依赖许可见 desktop/NOTICE.txt。Android 使用 JDK、Android SDK Build Tools 36.0.0 和 android-37.2 平台目录，路径可通过 ANDROID_HOME、BUILD_TOOLS、ANDROID_PLATFORM 调整。下载页生成器只列出 dist/clients 内已构建的安装包。

```bash
bash clients/packaging/desktop.sh
bash clients/packaging/android.sh
python3 clients/packaging/downloads.py
(cd dist/clients && sha256sum -c SHA256SUMS.txt)
(cd clients/desktop && go vet ./... && GOOS=windows go vet ./...)
xvfb-run -a -s '-screen 0 1280x850x24 -nolisten tcp' env TEST_XVFB=1 python3 clients/test_desktop.py
xvfb-run -a -s '-screen 0 1280x850x24 -nolisten tcp' env TEST_XVFB=1 python3 clients/test_packages.py
```

测试需要 Flask、OpenSSL、xdotool、ImageMagick、zbarimg、Chrome 和 Node.js 可加载的 playwright。使用临时数据库和独立的 Xvfb 显示器。第一个测试通过临时 TLS 服务验证身份、项目隔离、MCP 和图形界面。第二个从 DEB 解出发行程序，验证启动、配对二维码、本机端口及下载页文件。跨平台发行还应在目标系统验证首次安装、启动、接入和升级。

Android 签名材料保存在本机 Documents/credentials/agent-hub-android-signing/，首次构建会生成。更新须复用签名并递增 versionCode。签名材料不得上传。升级时同步修改各端版本、下载生成脚本、测试中的包名及 server.py 的下载白名单。
