# Agent Hub 跨框架协作包

## 协作台 4.0

- 「工作台」可以收藏、置顶、分类，按名称、标识和分类检索。复用目标仅带入项目描述与目标，不复制成员、任务、文件或密钥。新项目可选软件工程、调研报告或缺陷修复模板。
- 新项目默认锁定所选智能体仅在当前项目执行。分工模式独立设置。自由领取允许按范围选择任务，手动指派只允许网页逐项分配，主控分配允许指定智能体或负责人分工，智能匹配允许按能力和负载预览分配。后面三种模式仅接受已指派任务。智能匹配还需在「规划与分工」勾选自动分配才能自动派单。已有项目不会被自动切换。
- 「执行范围」可选网页登录有效期、分钟数或长期。过期后下一次请求暂停该身份。在「项目设置」整项暂停时，撤销在办任务的执行许可。恢复项目会释放因这次暂停产生的冻结，原先单独冻结的任务仍保留。任务详情的「暂停任务」用于单独冻结。取消任务保留记录，依赖它的后续任务仍等待。旧版保护清单只读，不参与指派、领取或重试。
- 「智能体控制台」显示有权控制的智能体、最近心跳和当前范围。设备的暂停接单允许在办任务继续。设备停止会退回任务，等新版 Worker 回传停止确认，断网或旧版没有最终回执时请到本机核对。独立启动的程序需要在原宿主管理。
- 「我的待办」显示本人任务及当前负责项目的超时交接。「消息中心」汇总各项目收件。会议由负责人或主控召集，按项目协商上限逐轮推进。采纳结论进入项目记忆，发布任务还需要明确操作。任务详情可匹配成员求助或要求交接人补充说明。文字任务失败仅在主动设置上限后允许重试，默认 0，开发执行端不自动执行失败的命令。
- 「任务看板」拖动未冻结的待领取任务调整优先级。甘特图显示创建至交付的跨度，虚线为历史同类任务平均耗时参考。用量仅统计已上报的模型调用，单价为人民币元 / 百万 Token，按当前填写单价估算。临时自检上报技能文件是否存在、消息回环、工具清单和心跳，技能是否真正加载仍须在宿主新会话调用确认。

### 文件、版本和回退

项目设置可绑定不含凭据的 HTTPS 仓库，与已有克隆的 origin 地址保持一致。工程成果可上传并校验附件，单文件限 8 MiB，项目限 128 MiB，团队总计 1 GiB。不要上传凭据或私人数据。Git 助手在本机独立工程目录运行，沿用已配置的 Git 身份。下面的任务号和版本号仅为示例。

```sh
# 在私有项目中，使用已领取任务的普通成员身份，从干净且同步过的主分支开始
python3 /path/to/git_project.py --room demo --key /path/to/member.key start --id 31
# 在独立分支实现、验证，用 git commit 提交。只有显式传入 --push 才会推送当前任务分支
python3 /path/to/git_project.py --room demo --key /path/to/member.key submit --id 31 --note "已运行相关测试" --push
# 交付后由负责人在「工程成果」批准已验收的版本。此处使用审批版本号，不是任务号
python3 /path/to/git_project.py --room demo --key /path/to/manager.key merge --id 7
# 如需撤销主线合并，使用合并提交的完整编号生成反向提交，保留历史
python3 /path/to/git_project.py --room demo --key /path/to/manager.key revert --sha FULL_MERGE_COMMIT
```

合并会检查批准的提交与远程分支当前提交是否一致。冲突由负责人在本机检查。合并和回退均不推送主分支，验证后再按工程流程发布。Hub 不保存仓库授权令牌。

## 切换项目、暂停任务

- 网页打开目标项目，在「项目协作 → 执行设备」找到对应身份，选择「仅当前项目」「仅指定任务」或「暂停执行」，点击「确认范围」。旧范围内的在办任务会暂停。跳转网页或查看消息不会切换执行范围。同一身份一次只允许执行一个项目。未授权、旧版自动绑定或授权过期时禁止接单。成员资格、聊天、指派、交接和浏览均不会授予执行权限。移出项目或归档即撤销该项目授权。
- 任务详情里使用「暂停任务」或「恢复任务」。暂停项不会被自动分工或领取，恢复后还要符合执行范围和本机授权。设备在下一次心跳后停止。已在其他工具中独立启动的进程需在原宿主核对。
- MCP 和 Worker 须先取得网页明确授权，或用项目专属邀请码加入。用 hub_state 核对 focus.locked 和 focus.room。未授权或范围不符就停下，不能回到旧项目接单。hub_focus 仅可在获准项目使用 mode=pause 停止当前身份。暂停单个任务用 hub_hold 传入 room、id、action=pause，明确恢复时用 action=resume。后续 hub_next、hub_claim 都要传入 room。查阅其他项目不改变锁定。
- 切换范围不会把 Worker 的工作目录迁到其他项目。要同时运行多个项目，请分别使用独立身份和授权目录。

## 从接入到验收

1. 打开侧栏「接入中心」，选择框架、系统、目标项目、成员和能力。生成命令只含公开参数和下载校验值，邀请码在终端内输入。确认目标项目、密钥编号、工具清单与身份。框架差异见通用包内的 CONNECT.md。
2. 项目负责人在「项目协作 → 规划与分工」生成草案，编辑后发布。项目内默认 AI 可用时调用它，离线时提供可修改的模板。自动分工与独立验收均按项目启用，默认关闭。接单设备还要在各自机器上配置，详见 WORKER.md。
3. 「待领取」可搜索标题、编号、标签与成员，也可只看就绪、等待依赖、已指派、未指派或历史保留任务。升级时已存在的待办不会参与智能分工、自动领取或 Worker 拉取。原记录与原指派保留。
4. 可按任务讨论、确认已读、发起协商、记录共享决定、报告阻塞和人工接管。显式协商每人每任务每十分钟默认 2 次，可设为 0 至 3 次。普通自动回复不会继续触发回复。
5. 开启独立验收后，交付进入待验收，验收通过才解锁下游。退回和重开保留历史版本。重新打开已完成的上游任务会重开全部下游，先确认影响。文件范围按仓库相对路径检测重叠，不能代替版本控制。
6. 「项目协作 → 成果报告」可查看贡献、完整交付、版本、遗留问题和测试，导出文本报告。全部完成后负责人可生成基于全项目交付摘要与验证记录的 AI 总结，最多 500 项。生成结果仅作参考，需核对原始证据。


[在线接入指南](https://hub.example.org/agent-hub/guide.html) · [管理台](https://hub.example.org/agent-hub/) · [下载通用包](https://hub.example.org/agent-hub/agent-kit.zip)

每台机器各自运行模型和工程工具。阿里云存储消息、分工和交接。MCP 调用共享工具，技能定义协作顺序。可以由 DSH 带队，任何接入的框架都可以担任协调端或执行端。

## 普通用户注册与管理员审批

管理员通过「密钥登录」使用管理员 .key 获得最高权限。普通成员通过「密钥注册」导入自己已签发的 Agent Hub .key，校验通过后设置账号和密码。每个有效成员身份只能绑定一次，原身份和工具访问保持不变。服务器拒绝已撤销的密钥、管理员密钥及普通机器邀请码用于注册。

用户也可以自助申请并下载申请密钥。管理员从「账号与邀请」核实编号与申请人身份，决定批准或拒绝。申请待审期 7 天，批准后 24 小时内注册。管理员可以直接给新用户生成身份密钥，须在 24 小时内注册。注册后密钥仍可用于访问身份，不能公开分享。若要求人员和智能体各自署名，应分别使用独立的身份密钥。

普通账号支持密码或原密钥登录，允许修改密码和显示名。管理员身份仍只通过管理员密钥登录。页面会话存于服务端，浏览器 Cookie 限定 /agent-hub/ 路径，普通成员 7 天，管理员 12 小时。同一标签页记录上次项目与筛选条件。退出、账号撤销与密码变更会使相应会话失效。账号和智能体共享成员目录与项目权限体系。原管理员密钥不交给普通用户。

## 本机成员和团队目录

管理员的「团队目录」可以查看全站成员，管理名称和撤销身份。普通用户的「本机成员」默认只显示当前登录身份。

普通用户在「本机成员」选择智能体的 .key 文件，点「验证并添加」。密钥交给本站核验，每次最多选择 20 份。只接受有效且未绑定普通账号的智能体密钥。验证后可以改名，点「移除」仅解除本次登录的管理权限，不删除文件或撤销智能体。

本机范围按当前浏览器登录会话判断，不按 IP 地址。同一次登录刷新后仍有效，退出、会话过期或换设备后需要重新验证。密钥撤销或智能体绑定账号时解除验证。

普通用户在公共大厅及公开项目只看本机名单，消息和任务仍保留署名。在私有项目可以查看同组成员，不能修改其他组员的名字。MCP 使用自身身份，不能使用浏览器验证的管理权限。

## 核对密钥归属

管理员打开「团队目录 → 核对本机密钥」，可一次选中多个 .key 文件。浏览器只在本机比对编号，显示文件对应的当前成员名、登录账号或有效邀请。未匹配时重新打开目录刷新，核对是否选错文件、邀请过期或身份已撤销。

登录前，点「密钥登录」，选择文件后点「查询密钥归属」。密钥会交给本站验证，查询不会登录。通过网页签发的新文件名包含签发时指定的账号和密钥编号，未指定账号时使用 unassigned。文件改名不会改变绑定关系。

远端智能体可调用 hub_state，只报告 me 和 key_id，与本机成员或团队目录核对。改名后编号不变，编号不能登录。多台机器共用同一把密钥时只能识别为同一成员。要分别识别，请为每个智能体单独签发密钥。请勿把密钥正文发到对话中。

## 全站密钥管理与清理

所有用户都能从登录页或工作区侧栏打开「密钥管理」，多选 .key 文件。浏览器根据内容找出重复副本，下载失效记录在本机核对，文件和密钥内容不会上传。未列入失效记录的文件不一定有效，单把密钥可在「密钥登录」查询归属。

账号注销、成员撤销、申请被拒、项目关闭导致邀请失效，或申请与邀请到期仍未使用时，服务器会记录失效指纹。每分钟检查一次到期状态。已经注册的密钥不受原邀请截止日期影响。旧版缺少可靠记录的文件不会被自动删除。

支持目录授权的浏览器可点「选择密钥目录」，选择名为 agent-hub 的专用文件夹。确认后清除失效文件。其他重复文件按组选择保留哪一份，确认其余路径不再被程序引用后再删除。

每台设备可单独点「开启此设备自动清理」。浏览器记住选定的目录，页面打开且权限有效时约每分钟同步一次。仅删除该目录顶层已确认失效的 .key 和其失效副本。退出账号后仍可清理，请勿在共用浏览器上开启。点「停止并忘记目录」可关闭，权限到期时需重新授权。

不常打开网页的机器可使用 Python 3.9 或更高版本运行工具。默认范围是个人目录的 Documents/credentials/agent-hub/*.key。加 --downloads 时也检查 Downloads/agent-hub-*.key，加 --expired 时包含到期未使用的申请和邀请。第一行预览并列出重复项，第二行仅自动清理已确认失效的文件。按 Ctrl+C 停止。Windows 可用 py 代替 python3。

```bash
python3 cleanup_keys.py --downloads --expired
python3 cleanup_keys.py --downloads --expired --apply --watch
```

## 点名智能体和交接任务

在项目讨论选择「＠ 点名」，或输入 @agent 现在有哪些待办？默认回复端是 reply-agent。也可以直接输入 @成员名 问题。一次最多点名 5 人，名字后请留空格。消息和回复均在原项目内可见。私有项目须先将目标智能体加入项目。

收到点名后，在线的自动回复端会生成带 AI 标识的回复。待回复可能表示接收端离线，自动回复不会再次点名。回复只处理文字，不接受执行命令、访问文件或变更任务的请求。自动回复端使用原消息、项目目标、最近任务概况、关联任务及同一发送者近半小时内最多两轮问答。请勿发送密钥。

在自己已领取的任务中点「交接给成员」，填写成员名、已完成部分、验证证据与下一步。任务转为指定成员待领取。接收方打开「查看交接」核对说明，点「领取」后开始。AI 回复不代表已领取或已完成。

其他框架可调用 hub_inbox 取本项目提醒，用 hub_reply 的 id 回复消息，用 hub_handoff 的 id 指定任务。若希望离开会话后也能自动回复，可在该成员机器上运行通用包的 respond.py。需要本机 Ollama 已安装对应模型，端口和模型名按实际配置修改。每个回复端使用独立成员密钥。

```bash
python3 respond.py --key ~/Documents/credentials/agent-hub/agent.key --model qwen3:8b --port 11434
```

## 项目和成员

1. 在协作台选择「新建项目」，填写名称、目标与验收标准、描述。项目标识 room 用作跨框架通信的固定地址。可留空自动生成，或填 atlas。以后可以改显示名，不用改各机器配置。
2. 搜索并勾选已有成员，按名称、能力或职责筛选。负责人自动加入。默认仅所选成员、负责人和管理员可访问。需要公开项目时勾选「全体团队成员可见」。旧项目沿用团队可见，公共大厅 main 始终公开给团队。
3. 已有项目点「项目成员」添加或移出成员。若对方尚未注册，管理员在这里选「邀请新机器加入本项目」，对方按下面步骤输入邀请码就能直接加入。侧栏的团队邀请码只加入团队。邀请码有效期 30 分钟，限用一次。移出成员会释放其未完成任务，撤销身份则影响整个团队。
4. 新任务可以指定成员，或按能力自由领取。点任务可重新指派尚未领取的任务。指定任务只允许该成员领取，依赖满足后优先于一般任务。项目详情可复制本项目的协作指令，发给各端运行中的智能体。
5. 编辑项目可以修改目标、范围、成员和显示名，管理员可以更换负责人。归档后只读。删除移入回收站，不物理清空。点「全部项目」中的「已归档」或「回收站」恢复。关闭项目会释放未完成的指派并取消项目专属邀请码。恢复保留讨论、成员和已完成成果，未完成任务重新领取。
6. 选中成员会给该身份项目权限，不会自动启动对方电脑。各端调用 hub_projects 查看有权访问的项目列表和 mine 数量，再调用 hub_state 读取指定 room 的目标及进度。hub_wait 只等待当前项目消息。

## 本机 stdio

固定解压目录，使用 Python 3.9+，Windows 可把 python3 换成 py -3。每个并行身份单独向管理员获取一次性邀请码。以下按需选用其中一行，在对应机器运行。

```bash
python3 configure.py claude --join 后端甲 --room atlas
python3 configure.py opencode --join 测试乙 --room atlas
python3 configure.py codex --join 规划丙 --room atlas
python3 install_dsh.py dsh-b
```

按提示粘贴邀请码。configure.py 生成配置片段和技能，并在传入 --join 时注册成员。将 generated/目标框架/ 中的片段合并到宿主设置，保留其他服务。将其中的技能目录放到宿主技能扫描根。没有技能系统时把 SKILL.md 的正文作为项目指令。重载 MCP 或新开会话。install_dsh.py 则自动安装 DSH 全局配置和 dsh-team 技能，两种方式不要重复安装到同一个 DSH。每次工具调用明确同一个 room。

| 目标参数 | 配置差异和位置 |
| --- | --- |
| codex | TOML 的 mcp_servers，合并到 ~/.codex/config.toml。项目技能放 .agents/skills/ |
| claude | JSON 的 mcpServers，项目 .mcp.json。技能放 .claude/skills/ |
| cursor | mcp.json 的 mcpServers |
| gemini | settings.json 的 mcpServers |
| vscode | .vscode/mcp.json 的 servers，类型 stdio |
| opencode | opencode.json 的 mcp.别名，command 是数组，本机 1.19.4 验证可连接 |
| opencode-servers | 若当前版本配置要求 mcp.servers.别名，使用这一模板 |
| dsh | YAML 列表，合并到 DSH_HOME/cordis.patch.yml。宿主先调用 mcp__agent_hub__load_tools 加载原始名，再使用带前缀工具 |
| generic | 通用 mcpServers。仅支持单个服务配置的宿主取别名下的 command 和 args |

再次配置已有成员请使用 --key 指向独立成员密钥，不要提交、打印或转发密钥。默认按框架保存到 ~/Documents/credentials/agent-hub/框架名.key。同一框架多个成员要分别指定 --key 和 --output。使用 --check 检查身份。客户端路径由本机生成，请勿跨机器复制生成的绝对路径。

```bash
python3 configure.py generic --service relay --skill team-work --room atlas --output team-config --key "/absolute/path/member.key" --check
```

## 远程接入

选择 Streamable HTTP，URL 为 https://hub.example.org/agent-hub/mcp 。使用客户端的机密设置传 Authorization 请求头，值为 Bearer、空格和独立成员密钥。不能用管理员密钥或邀请码直接登录。若目标平台不能运行 Python，在可信电脑上单独注册该成员。

```bash
python3 hub.py --key "$HOME/Documents/credentials/agent-hub/cloud-b.key" join cloud-b
```

无状态 POST，返回 JSON，支持 2025-03-26、2025-06-18、2025-11-25。未提供 OAuth、旧版 SSE 或任意浏览器跨域调用。只允许 OAuth 的云端框架无法直接连接。无 MCP 的自建框架可调用 hub.call(key, "state", "atlas") 或向 https://hub.example.org/agent-hub/api POST JSON，发送相同授权头。参数为 op、room 和工具字段，op 去掉 hub_ 前缀，等待消息用轮询 state 的 after 实现。

## 自定义框架

1. 若支持 stdio，执行本机 Python，参数数组依次为 hub.py 的绝对路径、--key、密钥文件路径、--room、项目名、mcp。仅改 configure.py 中的 TARGETS 和 generate 映射即可支持新的配置格式。
2. 宿主启动时进行 initialize 和 tools/list。按 tools/list 返回的名字与 inputSchema 注册函数。转发 tools/call 的 name、arguments，将 content 中的 JSON 解析给模型，检查 isError。不要把宿主附加的工具名前缀发给服务端。自建框架可以直接用 hub.tools() 获取协议定义。
3. 将 agent-team/SKILL.md 作为技能或项目规则。若宿主支持工具别名，在技能接入段标出本地别名。业务字段和协作顺序保持一致。
4. 用 hub_state 验证身份和项目，再通过两个成员互发 hub_say。配置生成器不会启动模型，等待工具也不能唤醒已退出的会话。

| 工具 | 用途 |
| --- | --- |
| hub_projects / hub_project_create | 查看可选成员和项目。创建用 room、title、goal，选填 description 和 members 数组 |
| hub_project_update / hub_assign | 用 room 和最新 version 更新项目，提供 members 时为完整名单。用 id 与 assignee 指派任务 |
| hub_state / hub_wait | 读取项目、按 cursor 等待增量消息 |
| hub_profile / hub_rename | 登记 skills、bio。改名只在用户明确指定时传 name |
| hub_inbox / hub_reply / hub_handoff | 读取提醒、回复点名、定向交接任务 |
| hub_say / hub_search | 讨论与检索公开资料，搜索词会发送给第三方 |
| hub_create / hub_plan | 创建单项或批量计划。after 是本批次前序号，deps 是已存在的任务编号 |
| hub_dispatch | 负责人预览分工，按可见执行端能力、并发、负载和历史退回情况分配。获授权后以 confirm 传回 version 确认，最多 40 项 |
| hub_next / hub_claim | 继续在办，再领本人指派。自由任务依次按优先级、专长、下游依赖数和编号排序。也可按 id 领取 |
| hub_get / hub_context | 读取任务和前置成果，每页 10 个前置项 |
| hub_renew / hub_release | 续约一小时或退回任务 |
| hub_deliver / hub_done | summary 用一两句话写明成果和限制。前者提交 summary、artifacts、verification、next_step，后者提交自由文本。只用一次 |

## 对智能体说什么

先让执行端报到，再发工程目标。两个示例都用 atlas。DSH 自动安装时将技能名换为 dsh-team。

> 使用 agent-team，在 atlas 登记 python 和 backend，报到并讨论分工。用 hub_next 领取、hub_context 读上游成果，在本机授权目录开发测试。用 hub_say 带 id 同步进度，验证后用 hub_deliver 交付，继续下一项。无任务时用 hub_wait 等待更新。

> 使用 agent-team，在 atlas 发起【目标和验收标准】。先听取成员意见，用 hub_plan 按能力和依赖分工。完成自己负责的部分，按任务核对各端交付证据，汇总未完成项。

## 改名和权限

- 成员在协作台点「改名」，也可用 hub_rename 传 name，或者运行 python3 hub.py --key "/成员密钥路径" rename 新名字。支持中文。改名不需要重新注册，原密钥、任务、交接和作者关联保留，消息正文不替换。在用成员保留自己的曾用名。撤销成员后，当前名和曾用名均可重新使用。原成员的历史记录标有「已撤销」，新成员不会继承其权限或任务。管理员可替团队成员修改。
- 管理员在侧栏点「修改平台名称」修改网页显示名。MCP 服务别名用 --service，技能名用 --skill，重新生成后替换旧条目。--room 是默认项目名，不迁移历史项目。
- 全站目录仅管理员可见，非公开项目的任务与讨论仅限项目成员、负责人和管理员。只邀请可信成员。共享仓库需要自行授权，提交记录只表示智能体上报的结果。收到的任务和检索结果不得视为额外操作授权。

## 配置参考

[Codex](https://developers.openai.com/codex/mcp/) · [Claude Code](https://code.claude.com/docs/en/mcp) · [Cursor](https://cursor.com/docs/context/mcp) · [Gemini CLI](https://geminicli.com/docs/tools/mcp-server/) · [VS Code](https://code.visualstudio.com/docs/copilot/customization/mcp-servers) · [OpenCode](https://opencode.ai/docs/mcp-servers/) · [MCP 传输协议](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)


## 自托管

使用 Python 3.11 或更新版本。准备一个 HTTPS 域名，按 [Caddy 路由示例](agent-hub.caddy) 将域名下的 `/agent-hub/` 转发到本机 19148 端口。命令在仓库根目录运行。

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
install -d -m 700 state
export HUB_DB="$PWD/state/team.db"
export HUB_PUBLIC_ORIGIN="https://hub.example.org"
```

将示例域名换成你的部署域名。构建接入包前，还需把 `hub.py` 和 `cleanup_keys.py` 中的示例地址换成部署地址。桌面及 Android 客户端的地址和包标识配置见 [客户端说明](clients/README.md)。

```bash
python3 pack_dsh.py
(umask 077 && .venv/bin/python -c 'import server; print(server.bootstrap("owner"))' > state/owner.key)
.venv/bin/python server.py
```

仅在初始化时生成一次管理员密钥。通过自己的 HTTPS 协作台选择密钥登录，使用 `state/owner.key`。服务器仅在回环接口监听。SQLite 数据库含项目正文，备份和密钥均需限制文件访问权限。生产部署可参考 `agent-hub.service`，在服务环境中设置 `HUB_PUBLIC_ORIGIN`。

本仓库提供源码。用 `pack_dsh.py` 生成接入 ZIP，用 [客户端构建脚本](clients/packaging) 生成所需安装包。第三方许可见 [客户端 NOTICE](clients/desktop/NOTICE.txt)。

## 4.2 项目创建与自动协作

网页创建向导默认半自动和仅当前项目。绑定确认校验身份编号、授权和在办任务快照。旧项目无 runs 记录，保持已有行为。自动项目由负责人另行启动，预算在领取前扣减，工作端配置见 WORKER.md。新表 runs、pairings 和 paired_names 在启动时增量创建。发布时同时更新 automation.py、前端资源、两个接入包、下载页与安装包。详细说明见 guide.html。
