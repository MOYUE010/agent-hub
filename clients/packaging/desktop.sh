#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
src="$PWD"
out="$PWD/dist/clients"
b="$PWD/.audit/packages"
mkdir -p "$out" "$b"
gdk-pixbuf-thumbnailer -s 1024 mark.svg "$b/logo.png"
convert "$b/logo.png" -define icon:auto-resize=256,128,64,48,32,16 "$b/agent.ico"
printf '1 ICON "%s/agent.ico"\n' "$b" > "$b/icon.rc"
printf '1 24 "%s/clients/packaging/agent.manifest"\n' "$src" >>"$b/icon.rc"
x86_64-w64-mingw32-windres "$b/icon.rc" -O coff -o clients/desktop/icon_windows_amd64.syso
trap 'rm -f clients/desktop/icon_windows_amd64.syso' EXIT
for os in linux windows;do
 for arch in amd64 arm64;do
  flags="-s -w"; ext=""
  if [ "$os" = windows ];then
   [ "$arch" = amd64 ] || continue
   flags="$flags -H=windowsgui";ext=.exe
  fi
  (cd clients/desktop; CGO_ENABLED=0 GOOS="$os" GOARCH="$arch" go build -trimpath -ldflags="$flags" -o "$b/$os-$arch$ext" .)
 done
done
makensis -V2 "-DBUILD=$b" "-DSRC=$src" "-DDEST=$out/AgentHub-4.3.0-Windows-x64-Setup.exe" clients/packaging/windows.nsi
for arch in amd64 arm64;do
 d="$b/linuxpkg-$arch"
 mkdir -p "$d"/{DEBIAN,usr/bin,usr/share/applications,usr/share/icons/hicolor/scalable/apps,usr/share/agent-hub/agent-team}
 install -m755 "$b/linux-$arch" "$d/usr/bin/agent-hub"
 install -Dm644 clients/desktop/NOTICE.txt "$d/usr/share/doc/agent-hub-client/copyright"
 install -m644 agent-team/SKILL.md "$d/usr/share/agent-hub/agent-team/"
 install -m644 mark.svg "$d/usr/share/icons/hicolor/scalable/apps/agent-hub.svg"
 cat > "$d/DEBIAN/control" <<TXT
Package: agent-hub-client
Version: 4.3.0
Architecture: $arch
Section: net
Priority: optional
Maintainer: Agent Hub <noreply@hub.example.org>
Depends: ca-certificates, libgtk-3-0t64 | libgtk-3-0
Description: Agent Hub desktop and project-scoped MCP bridge
 Native GTK desktop interface and stdio transport for Agent Hub.
TXT
 cat >"$d/usr/share/applications/agent-hub.desktop" <<TXT
[Desktop Entry]
Version=1.0
Type=Application
Name=Agent Hub
Name[zh_CN]=Agent Hub 协作台
Comment=Projects, messages and MCP
Exec=/usr/bin/agent-hub
Icon=agent-hub
Terminal=false
Categories=Network;
TXT
 desktop-file-validate "$d/usr/share/applications/agent-hub.desktop"
 dpkg-deb --root-owner-group -Zxz --build "$d" "$out/agent-hub-client_4.3.0_${arch}.deb"
done
