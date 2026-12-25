import ctypes, os, sys
from pathlib import Path
home = Path(os.environ["MAGICK_HOME"])
coders = home / "coders" if getattr(sys, "frozen", False) else home / "modules" / "coders"
if sys.argv[1] == "imports":
    import pefile
    seen = set()
    def walk(p, d=0):
        if p in seen or d > 6: return
        seen.add(p)
        pe = pefile.PE(str(p), fast_load=True); pe.parse_data_directories()
        names = [e.dll.decode() for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])]
        print("  " * d, p.name, "->", [n for n in names if not n.lower().startswith("api-ms")])
        for n in names:
            if (home / n).exists(): walk(home / n, d + 1)
    for c in ("tiff", "webp"): walk(coders / f"IM_MOD_RL_{c}_.dll")
    sys.exit()
import wand.api
from wand.version import formats
print("MISSING", [f for f in ("PNG", "JPEG", "WEBP", "BMP", "TIFF", "RGB") if f not in formats(f)])
print("TIFF formats", [f for f in formats("*") if "TIF" in f])
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.GetModuleHandleW.restype = ctypes.c_void_p
k.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
k.LoadLibraryW.restype = ctypes.c_void_p
k.LoadLibraryW.argtypes = [ctypes.c_wchar_p]
k.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint]
for f in sorted(home.glob("*.dll")) + sorted(coders.glob("*tiff*.dll")) + sorted(coders.glob("*webp*.dll")):
    h = k.LoadLibraryW(str(f)); e = ctypes.get_last_error()
    if not h: print("FAIL", f.name, e, ctypes.FormatError(e))
for n in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll", "vcomp140.dll", "ucrtbase.dll", "CORE_RL_tiff_.dll", "IM_MOD_RL_tiff_.dll"):
    h = k.GetModuleHandleW(n); b = ctypes.create_unicode_buffer(500)
    if h: k.GetModuleFileNameW(h, b, 500)
    print(n, "=>", b.value or "not loaded")
