"""Download the third-party instances used by families B, C (Wickert et al. 2019) and D (Curtois and Qu)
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
