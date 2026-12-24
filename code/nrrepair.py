"""Export the released benchmark NR-Repair: results/NR-Repair/
  bases/<base>/published_roster.json (+ INRC-II solution files for family A)
  scenarios/<scenario>/metadata.json  (family, base reference, disruption, k, L, severity, seed, t0,
                                       absent nurse-days, extra constraints, |P|, |T|, weights rule)
  README.md, SHA256SUMS.txt"""
import hashlib, json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import campaign, scen, run_scenario as RS

OUT = os.path.join(scen.RES, "NR-Repair")

README = """# NR-Repair benchmark

Post-publication nurse roster repair scenarios (Ouali, Bezoui, Amroun).

* `bases/<base>/published_roster.json`: published roster s0 as [nurse index, day, shift index, skill index]
  (family A: computed by CP-SAT with the rules R hard, 300 s, 8 workers, seed 0; families B and C: the
  published roster distributed by Wickert et al. 2019).
* `scenarios/<id>/metadata.json`: one disruption on one base.

Base references
* Family A: INRC-II dataset `nXXXw4`, `h0` = history 0 + weeks 0,1,2,3; `h1` = history 1 + weeks 4,5,6,7
  (INRC-II files: https://mobiz.vives.be/inrc2/ , hidden datasets included).
* Families B (`wk-c-*`, `wk-r-*`) and C (`lis32-*`, `lis19-*`): rerostering instances of Wickert, Smet and
  Vanden Berghe (2019), https://github.com/toniwickert/thesis (download/2017/reroster/instances.zip);
  family C are the Lisbon hospital instances of Moz and Pato in the INRC-II text format. The source files use first
  names. Here `nurse<i>` is the nurse of index i in the order of the source file.

Model: rules R hard (one assignment per nurse-day, skills, minimum coverage, forbidden successions with history,
max consecutive working days and max total assignments with history); commitments = published nurse-days from
t0 on, weight 1 (working day) or 2 (day off), +1 on Saturday/Sunday; staffing targets between the minimum and
min(optimal, published) with weight 1 + sum of commitment weights. See code/scen.py and code/disrupt.py.
"""


SRC = {"wk": "https://github.com/toniwickert/thesis (download/2017/reroster/instances.zip); the repository states no licence",
       "cur": "http://www.schedulingbenchmarks.org/nrp/ (instances1_24.zip, instances1_24solutions.zip; best known solution per instance)"}

FETCH = '''"""Download the third-party instances used by families B, C (Wickert et al. 2019) and D (Curtois and Qu)
into data/downloads/, where the code of the repository (code/ext.py, code/curtois.py) reads them."""
import io, os, urllib.request, zipfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
D = os.path.join(ROOT, "data", "downloads")
GET = [("https://media.githubusercontent.com/media/toniwickert/thesis/master/download/2017/reroster/instances.zip", "wickert"),
       ("http://www.schedulingbenchmarks.org/nrp/data/instances1_24.zip", "curtois/inst"),
       ("http://www.schedulingbenchmarks.org/nrp/data/instances1_24solutions.zip", "curtois/sols")]
for url, sub in GET:
    out = os.path.join(D, sub)
    os.makedirs(out, exist_ok=True)
    zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(url).read())).extractall(out)
    print("ok", url)
'''


def main():
    if os.path.exists(OUT):
        def _w(func, path, exc):                     # read-only folders (Windows)
            os.chmod(path, 0o700)
            func(path)
        shutil.rmtree(OUT, onexc=_w)
    os.makedirs(os.path.join(OUT, "bases"))
    os.makedirs(os.path.join(OUT, "scenarios"))
    jobs = campaign.jobs("full", 3) + campaign.jobs("disrupt", 1) + campaign.jobs("ext", 1) + campaign.jobs("curtois", 1)
    seen = set()
    for (b, k, L, s) in jobs:
        try:
            pb = RS.problem(b, k, L, s)
        except Exception as e:
            print("skip", b, k, L, s, e)
            continue
        third = scen.is_ext(b) or b.startswith("cur-")
        if b not in seen:
            seen.add(b)
            d = os.path.join(OUT, "bases", b)
            os.makedirs(d)
            if third:   # third-party data without an explicit licence: identifiers only, fetched by fetch_third_party.py
                json.dump(dict(base=b, n_nurses=pb.inst.N, n_days=pb.inst.n_days, source=SRC["cur" if b.startswith("cur-") else "wk"],
                               published_roster="not redistributed; rebuilt by fetch_third_party.py"),
                          open(os.path.join(d, "reference.json"), "w"), indent=1)
            else:
                json.dump(dict(base=b, n_nurses=pb.inst.N, n_days=pb.inst.n_days, nurses=pb.inst.nurses,
                               shifts=pb.inst.shifts, skills=pb.inst.skills,
                               roster=[[n, dd, a[0], a[1]] for (n, dd), a in sorted(pb.s0.items())]),
                          open(os.path.join(d, "published_roster.json"), "w"))
            sol = os.path.join(scen.RES, "s0", b + "_sol")
            if os.path.isdir(sol):
                shutil.copytree(sol, os.path.join(d, "inrc2_solution"))
        sc = pb.sc
        meta = dict(pb.info(), absent_cells=None if scen.is_ext(b) else [list(c) for c in sc.absent], extra=None)
        if scen.is_ext(b):
            meta["absent_cells"] = "the absences of the source files sol-week*_absent.txt"
        if sc.extra:
            ex = dict(sc.extra)
            ex["req_add"] = [[d, s_, kk, a] for (d, s_, kk), a in ex["req_add"].items()]
            meta["extra"] = ex
        d = os.path.join(OUT, "scenarios", sc.sid)
        os.makedirs(d)
        json.dump(meta, open(os.path.join(d, "metadata.json"), "w"), indent=1)
    open(os.path.join(OUT, "README.md"), "w").write(README + """
Third-party data: the Wickert et al. repository states no licence and the Curtois-Qu benchmark site gives none,
so NR-Repair does not redistribute their instances, published rosters or absence files. For families B, C and D
it keeps identifiers, our scenario metadata and our results; `fetch_third_party.py` downloads the instances from
their original sources.
""")
    open(os.path.join(OUT, "fetch_third_party.py"), "w").write(FETCH)
    with open(os.path.join(OUT, "SHA256SUMS.txt"), "w", newline="\n") as f:
        for root, _, files in os.walk(OUT):
            for fn in sorted(files):
                p = os.path.join(root, fn)
                if fn == "SHA256SUMS.txt":
                    continue
                f.write(hashlib.sha256(open(p, "rb").read()).hexdigest() + "  " + os.path.relpath(p, OUT).replace("\\", "/") + "\n")
    print("bases", len(seen), "scenarios", len(os.listdir(os.path.join(OUT, "scenarios"))))


if __name__ == "__main__":
    main()
