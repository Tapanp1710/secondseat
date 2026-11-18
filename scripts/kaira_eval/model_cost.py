import ctypes, ctypes.wintypes as W, os, sys, time, json
class PMC(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("PageFaultCount", W.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
def mem():
    c = PMC(); c.cb = ctypes.sizeof(c)
    k = ctypes.WinDLL("kernel32"); k.GetCurrentProcess.restype = W.HANDLE
    ps = ctypes.WinDLL("psapi"); ps.GetProcessMemoryInfo.argtypes = [W.HANDLE, ctypes.POINTER(PMC), W.DWORD]
    ok = ps.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb)
    if not ok: return ("err", ctypes.get_last_error())
    return round(c.WorkingSetSize / 2**20, 1), round(c.PeakWorkingSetSize / 2**20, 1)
os.environ.setdefault("DATABASE_URL", "postgresql://x@127.0.0.1:1/x"); os.environ.setdefault("JWT_SECRET", "x" * 40)
sys.path.insert(0, sys.argv[1] + "/apps/api"); sys.path.insert(0, sys.argv[1] + "/apps/api/tests")
out = {"mode": os.environ.get("SUNDAY_EMBED", "") or os.environ.get("SUNDAY_MODEL_DIR", "default")[-20:]}
t = time.perf_counter(); from secondseat.sunday import intent, meeting_extract, negotiation, encoder  # noqa
out["import_s"] = round(time.perf_counter() - t, 2); out["mem_after_import_MB"] = mem()
t = time.perf_counter(); out["ask_model_in_use"] = intent.model_available(); out["model_load_s"] = round(time.perf_counter() - t, 2)
out["mem_after_load_MB"] = mem()
from secondseat.sunday import lang as NL
qs = ["kal kitna becha?", "which decisions are pending?", "ఈ వారం sales ఎంత?", "चीनी का दाम क्या है?"] * 25
t = time.perf_counter()
for q in qs:
    intent.model_proba(NL.normalise(q)) if out["ask_model_in_use"] else None
out["ask_model_ms_per_q"] = round((time.perf_counter() - t) * 1000 / len(qs), 2)
import test_sunday_meetings_eval as ME
ms = json.load(open(sys.argv[1] + "/apps/api/secondseat/sunday/fixtures/wovenwhale_meetings_dev18.json", encoding="utf-8"))["meetings"]
ts = []
for m in ms:
    t = time.perf_counter(); ME.run(m); ts.append((time.perf_counter() - t) * 1000)
ts.sort(); out["meeting_ms_median_p95"] = (round(ts[len(ts)//2], 1), round(ts[int(.95*len(ts))-1], 1))
import test_sunday_kirana_fixtures as KF
from secondseat.sunday.negotiation import Utt, analyse
cs = KF.load(KF.FIXTURES.parent / "kirana_negotiations_dev18.txt"); ts = []
for c in cs:
    t = time.perf_counter(); analyse([Utt(i+1, r, x, cf) for i, (r, x, cf) in enumerate(c.turns)], KF.CAT, ended=c.ended); ts.append((time.perf_counter() - t) * 1000)
ts.sort(); out["negotiation_ms_median_p95"] = (round(ts[len(ts)//2], 1), round(ts[int(.95*len(ts))-1], 1))
out["mem_end_MB(current,peak)"] = mem()
print(json.dumps(out))
