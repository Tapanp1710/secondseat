"""Round-8 secret scan. Prints only file paths, pattern names and counts -- never a value.
1) credential patterns in every tracked file and in the commits to be pushed (origin branch..HEAD);
2) every secret-like value in the local .env files (never printed) searched in tracked files and in those commits;
3) tracked .env*/model weight files."""
import os, re, subprocess, sys
R = sys.argv[1]; RANGE = sys.argv[2]
PAT = {"aws_key": r"AKIA[0-9A-Z]{16}", "private_key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "github_token": r"gh[pousr]_[A-Za-z0-9]{36,}",
       "openai_like": r"sk-[A-Za-z0-9_-]{32,}", "anthropic_key": r"sk-ant-[A-Za-z0-9_-]{20,}", "slack": r"xox[baprs]-[A-Za-z0-9-]{10,}",
       "google_api": r"AIza[0-9A-Za-z_-]{35}", "jwt": r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
       "pg_url_with_password": r"postgres(?:ql)?(?:\+\w+)?://[^:\s/]+:(?!localdev@|postgres@|password@|\$|<|\{|x+@|\*+@)[^@\s]{6,}@"}
git = lambda *a: subprocess.run(["git", "-C", R, *a], capture_output=True, text=True, encoding="utf-8", errors="ignore").stdout
files = git("ls-files").splitlines()
vals = set()
for f in os.listdir(R):
    if f.startswith(".env") and os.path.isfile(os.path.join(R, f)):
        for line in open(os.path.join(R, f), encoding="utf-8", errors="ignore"):
            m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.+?)\s*$", line)
            if m and re.search(r"KEY|SECRET|TOKEN|PASSWORD|DATABASE_URL", m.group(1)) and len(m.group(2).strip("'\"")) >= 12:
                vals.add(m.group(2).strip("'\""))
hits = {}
for f in files:
    p = os.path.join(R, f)
    try:
        if os.path.getsize(p) > 20_000_000: continue
        d = open(p, "rb").read().decode("utf-8", "ignore")
    except OSError: continue
    for k, rx in PAT.items():
        n = len(re.findall(rx, d))
        if n: hits.setdefault(f, {})[k] = n
    for v in vals:
        if v in d: hits.setdefault(f, {})["env_value"] = hits.get(f, {}).get("env_value", 0) + 1
print("tracked files:", len(files), "| env secret values checked:", len(vals))
print("tracked files with pattern/env hits:", len(hits))
for f, h in sorted(hits.items()): print("  ", f, h)
diff = git("log", "-p", RANGE)
dh = {k: len(re.findall(rx, diff)) for k, rx in PAT.items()}
dh["env_value"] = sum(diff.count(v) for v in vals)
print("commits to push:", len(git("rev-list", RANGE).split()), "| hits in their patches:", {k: v for k, v in dh.items() if v} or "none")
bad = [f for f in files if re.search(r"(^|/)\.env(\.|$)(?!example)", f) or re.search(r"\.(onnx|npz|safetensors|bin|pt)$", f)]
print("tracked .env / model weight files:", bad or "none")
