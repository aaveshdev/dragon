import os,sys
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
root=str(repo/"avr-include")
out=["// Generated from avr-include/ by tests tooling (tools/genhdr.py). Built-in headers for the C front end.\nvar AVRC_HEADERS={}\nfunc avrc_headers() {\n    var m={}\n"]
for d,_,fs in sorted(os.walk(root)):
    for f in sorted(fs):
        p=os.path.join(d,f); rel=os.path.relpath(p,root)
        name={"libc.c":"__libc.c","arduino_impl.c":"__arduino.c","peripherals_impl.c":"__peripherals.c","network_impl.c":"__network.c","devices_impl.c":"__devices.c"}.get(rel,rel)
        t=open(p).read()
        lines=t.split("\n")
        parts=[]
        for l in lines:
            parts.append('"'+l.replace("\\","\\\\").replace('"','\\"')+'\\n"')
        out.append('    m["%s"]=%s\n'%(name,"+\n        ".join(parts)))
out.append("    return m\n}\n")
open(repo/"machine/avrc_headers.dgn","w").write("".join(out))
