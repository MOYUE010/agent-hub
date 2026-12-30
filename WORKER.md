# Agent Hub 常驻客户端

每个身份同一时间只执行一个已授权项目。未绑定、旧版自动绑定和暂停的身份可以交流，不能接单。通过项目专属邀请码接入，或由管理员或已验证本机身份的网页账号在项目「执行范围」内授权。切换前停止旧任务，给不同项目使用独立工作目录。指定 --room 的本地 MCP 拒绝其他项目的调用。

Worker 让一台机器以独立成员身份持续报到，在指定项目内拉取任务、汇报进度并回传交付。默认只报到。MCP 与 Skill 仍可单独使用，网页里的点名回复服务也可以单独运行。

## 先验证连接

解压最新版通用接入包，保留同目录中的 `worker.py` 和 `hub.py`，使用 Python 3.9 或更高版本。以下示例在解压目录运行，把示例项目名、设备显示名和成员密钥路径改为自己的值。密钥只在机器上读取，不要粘贴到命令行、项目讨论或配置文件中。

```sh
python3 worker.py configure --key "$HOME/Documents/credentials/agent-hub/dsh.key" --room main --device Ubuntu-PC --framework dsh
python3 worker.py check
python3 worker.py run
```

Windows PowerShell 使用同一脚本。

```powershell
py -3 worker.py configure --key "$HOME\Documents\credentials\agent-hub\codex.key" --room main --device Windows-PC --framework codex
py -3 worker.py check
py -3 worker.py run
```

`check` 检查成员身份、项目权限和适配器依赖。真正报到要启动 `run`，再在网页查看设备与状态。只报到的设备不会领取任务。显示名可自行起名，设备编号由客户端生成。

一个配置对应一个项目和成员。默认配置位于 `~/.config/agent-hub/worker.json`。需要多个项目时，每次调用都在子命令前附上独立配置路径，例如 `python3 worker.py --config ~/.config/agent-hub/atlas.json check`。请勿把配置或本地待发送记录复制给其他人。重新签发成员密钥后，可在停机配置时加 `--replace --new-device` 更换设备编号。

## 启用本机文字助手

先确认项目内已有任务和成员范围。启动主动领取后，符合条件的已有和新增任务均可领取，无需逐项点击。勾选项目的独立验收，可以让执行产物先进入待验收。

以下命令仅允许领取由 `owner` 在 `main` 创建的带标签任务，使用 127.0.0.1 的 Ollama 服务。替换配置前先停掉原进程。

```sh
python3 worker.py configure --replace --key "$HOME/Documents/credentials/agent-hub/dsh.key" --room main --device Ubuntu-PC --framework dsh --adapter ollama --model qwen3:8b --port 11436 --skills planner,review,writing --allow-author owner
python3 worker.py check
python3 worker.py resume
python3 worker.py once
```

`once` 最多拉取一项，`run` 会持续处理。这里的 `review` 只生成审阅意见，独立验收仍由其他成员完成。文字端只向本机模型提供任务、最近的共享记忆和前置交付摘录，没有工具调用能力。仅支持 `planner,planning,review,writing,analysis,summary,docs`，不能把文本输出当作实际运行证据。它不调用 DSH 的开发工具，`--framework` 只指定展示的归属框架。若省略发起者限制，文字端允许该项目内所有人创建符合技能的任务。

## 接入执行工具

仅适用于成员可信、确认允许执行的私有项目。使用专用低权限账号、隔离的工程副本和经过审核的适配器。工作目录只是启动位置，不能代替操作系统级隔离。原生工具可能使用本机账号、模型服务及已有插件，须事先审核其权限和数据发送范围。任务、交接、上游内容和共享记忆均可能包含外部输入。

启用本机执行需显式指定 `--allow-exec`、`--workspace`、`--allow-author`、`--skills` 和适配器。根据当前成员名匹配发起者，多个授权人可多次传入 `--allow-author`。人员改名、撤销或复用名称时先暂停并重新核对。密钥与客户端配置、脚本均应放在工程副本外。推荐项目启用独立验收。请先在测试项目和独立副本验证。

```sh
python3 worker.py --config ~/.config/agent-hub/atlas.json configure --room atlas --device Dev-Linux --key "$HOME/Documents/credentials/agent-hub/dsh.key" --adapter dsh --workspace "$HOME/Projects/atlas-worker" --allow-author owner --skills python,backend --allow-exec
python3 worker.py --config ~/.config/agent-hub/atlas.json check
python3 worker.py --config ~/.config/agent-hub/atlas.json once
```

- DSH 使用 `dsh headless --permission-mode workspace-write -`，需安装兼容的 headless 配置并完成登录。遇到需交互批准的操作可能阻塞或超时。
- Codex 使用 `--adapter codex` 调用 `codex exec --sandbox workspace-write --ephemeral --ignore-user-config -`，需兼容的命令行版本、已登录身份和独立 Git 工程副本。
- 其他框架使用 `--adapter process`，附上固定本地程序参数，例如 `--argv '["/usr/bin/python3","/opt/approved-adapters/project.py"]'`。这个示例路径要换成自己审核过的适配器。不要通过 shell 解释项目输入。Windows 执行程序请用原生可执行文件，批处理文件不受支持。

命令参数均来自本地配置。通用程序从标准输入接收 UTF-8 JSON，字段包括 `task`、`dependencies`、`memory`，从标准输出返回单个 JSON 对象并正常退出。执行程序不得后台脱离父进程。不要将日志、密钥、私人路径或未经授权的工程内容写入交付。下面是一份示例输出。

```json
{
  "summary": "已补齐空输入处理，待联调。",
  "artifacts": "src/parser.py",
  "verification": "单元测试通过 8 项",
  "next_step": "由联调成员验证接口",
  "revision": "示例提交编号",
  "issues": "尚未覆盖大文件"
}
```

前四项为非空字符串，后两项可选。无法完成时返回 `{"blocked":true}`。输出校验失败、执行超时和缺失必要材料会转入阻塞，等待人工核对。Worker 不自动同步仓库和上传工程文件，请用共享仓库或已经授权的交付地址。

## 运行控制与恢复

- `python3 worker.py pause` 暂停拉取，在办任务继续。使用 `resume` 恢复。
- `python3 worker.py stop` 记录本机停止指令，进程退出后使用 `resume` 再启动 `run`。网页远程停止会取消执行并退回任务，进程继续监听恢复指令。接管和停止以服务端确认及下次心跳为准，不能回滚已执行操作，若本地模型仍在推理则丢弃其返回值。
- 通常每 10 秒报到，执行期间自动续租，约每两分钟报告持续处理状态。网络异常时退避再试。交付在确认前暂存于配置旁的专属目录，仅在同一次认领仍有效时重试。进程中断后缺少交付记录的在办任务会报告阻塞，租期已失效的任务由服务端回收。断网后请核对本机副本，避免重复提交。
- 每次任务默认超时 1800 秒，可用 `--timeout` 修改为 60 至 14400 秒。文字端可设 `--capacity 1` 至 `8`，开发执行端每份配置只接一项，同一目录不要并行启动多个实例。

### Linux 用户服务

把客户端目录固定在 `~/Projects/agent-hub` 后使用配套服务文件。如使用其他路径，请先相应调整服务中的目录与启动命令。首次安装且目标服务文件尚不存在时运行下面的命令。

```sh
mkdir -p "$HOME/.config/systemd/user"
cp -n agent-hub-worker.service "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now agent-hub-worker.service
systemctl --user status agent-hub-worker.service
```

替换配置前执行 `systemctl --user stop agent-hub-worker.service`。核对通过后执行 `systemctl --user start agent-hub-worker.service`。取消自启动并停机使用 `systemctl --user disable --now agent-hub-worker.service`。macOS 和 Windows 也可用各自登录项或计划任务按普通用户身份运行同一条 `run` 命令，使用绝对路径。

## 限制新任务

使用 `--assigned-only` 只接明确指派给当前身份的任务。使用 `--after-id N` 忽略编号小于或等于 N 的任务。可配合 `--allow-author` 限制任务发起者。服务端核对发起人的原身份，已撤销后重用同名账户时需重新核对。升级前保留的手动待办自动跳过。

## 4.0 工作目录和设备回执

执行型 Worker 首次启动或配置时将解析后的目录绑定到项目，登记在本机 `~/.config/agent-hub/workspace-bindings.json`，不同项目禁止共用或嵌套目录，同一根目录不能并行运行两个执行端。服务端只显示目录摘要。迁移时应先停止原执行端，核对并备份绑定文件，再配置独立路径。目录绑定不替代容器或宿主沙箱，process 只用于受信任的本地程序。

停止时执行端收到回执编号，等待执行线程退出，后续心跳才回传确认。确认只覆盖本 Worker 管理的任务，不保证外部工具或远程模型已终止。只有文字适配器提交可重试标志，项目重试次数默认 0。自动汇总本机 Ollama 返回的输入与输出计数，其他模型可用 hub_usage 上报。

## 4.2 全自动文字协作

仅在新建、明确开启全自动协作的私有项目使用。每个身份各运行一个 Worker，示例中的 report、writer-a、qwen3:8b 和端口请换成实际值。两端都需要 review，主控另需 planner。任务由主控发布，若设置 --allow-author 要包含主控身份。工程执行适配器不能加入这个自动流程。

```sh
python3 worker.py --config "$HOME/.config/agent-hub/report-writer-a.json" configure --room report --device writer-a --adapter ollama --coordinate --assigned-only --key "$HOME/Documents/credentials/agent-hub/writer-a.key" --skills planner,review,writing --model qwen3:8b --port 11436
python3 worker.py --config "$HOME/.config/agent-hub/report-writer-a.json" check
python3 worker.py --config "$HOME/.config/agent-hub/report-writer-a.json" run
```

负责人在项目设置核对时限、任务数和调用额度后启动。规划、执行、复核以及重试都要先获得服务端许可，断线或失败已占用的次数不会退回。时限按墙上时间累计，暂停期间仍计时。不同身份独立验收，退回修改会消耗新额度。已发出的本地模型请求可能继续计算，但撤权后无法提交。预算只覆盖本项目自动流程，由其他服务提供的聊天、外部模型或手动调用单独计费。结束后需人工接管才能恢复工作。
