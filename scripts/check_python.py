# Used by install.bat to find a suitable Python. It must also run on very old versions.
import struct
import sys
import sysconfig

ok = (3, 12) <= sys.version_info[:2] <= (3, 14) and struct.calcsize("P") == 8
if sys.platform == "win32" and sysconfig.get_platform() != "win-amd64":
    ok = False
if hasattr(sys, "_is_gil_enabled") and sysconfig.get_config_var("Py_GIL_DISABLED"):
    ok = False
sys.exit(0 if ok else 1)
