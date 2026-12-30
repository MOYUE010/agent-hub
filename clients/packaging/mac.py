"""Bundle metadata, PNG icon container and extraction of the HFS+ partition."""
from pathlib import Path
import plistlib,struct,subprocess,sys
root=Path(sys.argv[1])
if sys.argv[2]=='bundle':
    app=root/'mac/Agent Hub.app/Contents'
    data=dict(CFBundleExecutable='AgentHub',CFBundleDisplayName='Agent Hub',CFBundleName='Agent Hub',
          CFBundleIdentifier='org.example.agenthub',CFBundleVersion='420',CFBundleShortVersionString='4.2.0',
          CFBundleIconFile='AgentHub.icns',CFBundlePackageType='APPL',CFBundleInfoDictionaryVersion='6.0',
          LSMinimumSystemVersion='11.0',LSUIElement=True,NSHighResolutionCapable=True)
    (app/'Info.plist').write_bytes(plistlib.dumps(data))
    def box(tag,data):return tag+struct.pack('>I',len(data)+8)+data
    icons=[]
    for tag,size in [(b'icp4',16),(b'icp5',32),(b'icp6',64),(b'ic07',128),(b'ic08',256),(b'ic09',512),(b'ic10',1024)]:
        icons.append(box(tag,subprocess.check_output(['convert',str(root/'logo.png'),'-resize',str(size),'png32:-'])))
    (app/'Resources/AgentHub.icns').write_bytes(box(b'icns',b''.join(icons)))
else:
    data=(root/'agent.iso').read_bytes()
    for offset in range(2048,32768,2048):
        if data[offset:offset+2]==b'PM' and data[offset+48:offset+57]==b'Apple_HFS':
            pos,n=struct.unpack_from('>II',data,offset+8)
            hfs=data[pos*2048:(pos+n)*2048]
            assert hfs[1024:1026]==b'H+'
            (root/'agent.hfs').write_bytes(hfs)
            break
    else:raise ValueError("Missing HFS+")
