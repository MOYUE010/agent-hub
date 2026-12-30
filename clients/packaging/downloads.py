from pathlib import Path
import hashlib
root=Path(__file__).resolve().parents[2]
folder=root/'dist/clients'
items=[
 ('Windows','Windows 10 / 11 · x64','Win32 原生窗口。安装到当前用户目录，从开始菜单启动。','AgentHub-4.3.0-Windows-x64-Setup.exe','EXE'),
 ('Ubuntu / Debian','Linux · AMD64 / ARM64','GTK 3 原生窗口。Intel、AMD 电脑选 AMD64，ARM 设备选 ARM64。','agent-hub-client_4.3.0_amd64.deb','DEB · AMD64'),
 ('macOS','macOS 11+ · Intel + Apple 芯片','4.2.0 兼容版。此版本仍使用本机浏览器，拖入 Applications 后启动。','AgentHub-4.2.0-macOS-universal.dmg','DMG'),
 ('Android','Android 8.0 及以上 · 通用','原生移动端。管理项目、创建任务、收发消息、查看成果。手机端不运行桌面 MCP 或工程命令。','AgentHub-4.3.0-Android.apk','APK')]
sums=[]
def link(name,label):
    b=(folder/name).read_bytes()
    sums.append(hashlib.sha256(b).hexdigest()+'  '+name)
    size=f'{len(b)/1048576:.1f} MB' if len(b)>1024*1024 else f'{len(b)/1024:.0f} KB'
    return f'<a download href="clients/{name}">↓ {label} <small>{size}</small></a>'
cards=''
for i,(platform,cpu,desc,name,label) in enumerate(items):
    packages=[(name,label)]
    if platform=='Ubuntu / Debian':
        packages.append(('agent-hub-client_4.3.0_arm64.deb','DEB · ARM64'))
    links=''.join(link(name,label) for name,label in packages if (folder/name).is_file())
    if not links:
        continue
    cards+=f'<section><div class="top"><h2>{platform}</h2><span>0{i+1}</span></div><strong>{cpu}</strong><p>{desc}</p><div class="links">{links}</div></section>\n'
if not cards:
    cards='<p>此站点尚未提供安装包。部署者可从源码构建客户端。</p>'
folder.mkdir(parents=True,exist_ok=True)
checksum_link='<a href="clients/SHA256SUMS.txt" download>SHA-256 校验清单 ↓</a>' if sums else ''
(folder/'SHA256SUMS.txt').write_text('\n'.join(sums)+'\n')
(root/'downloads.html').write_text("""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>下载客户端 · Agent Hub</title><link rel="icon" href="mark.svg"><link rel="stylesheet" href="downloads.css?v=1"></head>
<body><header><nav><img width="38" height="38" src="mark.svg" alt=""><b>Agent Hub</b><a href="./">返回协作台 ↗</a></nav></header>
<main><div class="intro"><span>CLIENTS　 /　 4.3.0</span><h1>下载客户端</h1>
<p>Windows、Linux 和 Android 均可直接在应用内登录和协作，无需浏览器。电脑端内置项目专用 MCP 桥接。</p></div>
<div class="grid">"""+cards+"""</div>
<aside><h3>首次连接</h3>
<p>4.3.0 支持个人账号密码登录。管理员请从个人工作台选择身份文件登录。连接智能体时，导入普通成员 <code>.key</code> 或用一次性项目邀请码注册。电脑端在「接入 MCP」复制配置。打开客户端不会自动领取任务。</p>
<p>电脑端会在用户目录下的 <code>Documents/credentials/agent-hub/</code> 保存智能体身份副本，切换身份或卸载后仍会保留。Android 使用应用私有存储，卸载前请备份在手机注册的身份。</p>
<p>Windows 安装程序未做发布者代码签名，macOS 应用未做 Apple 开发者签名和公证，系统可能提示或阻止打开。Android 为独立签名安装包。安装前请核对来源和校验值。</p>
<div class="foot">"""+checksum_link+"""<a href="guide.html">接入指南 ↗</a><a href="agent-kit.zip">Python 协作包 · Worker 与 Skills ↓</a></div>
</aside></main></body></html>""")
