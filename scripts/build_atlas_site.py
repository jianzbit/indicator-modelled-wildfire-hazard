"""Bundle the private local atlas, including all native FWI and Singapore points."""

import hashlib
import json
import platform
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "atlas"
DEPS = ATLAS / "node_modules"


def esbuild():
    system = {"Darwin": "darwin", "Linux": "linux"}[platform.system()]
    arch = "arm64" if platform.machine() in ["arm64", "aarch64"] else "x64"
    candidate = DEPS / f"@esbuild/{system}-{arch}/bin/esbuild"
    if candidate.exists():
        return str(candidate)
    binary = shutil.which("esbuild")
    if not binary:
        raise RuntimeError("Install the pinned atlas/package-lock.json dependencies with npm ci --prefix atlas first.")
    return binary


def bundle(source):
    return subprocess.run([esbuild(), str(source), "--bundle", "--minify", "--platform=browser", "--target=es2022", "--format=iife", "--legal-comments=inline"],
        check=True, capture_output=True, text=True).stdout


def main():
    point = bundle(ATLAS / "src/point-worker.js")
    renderer = bundle(DEPS / "maplibre-gl/dist/maplibre-gl-worker.mjs")
    app = bundle(ATLAS / "src/app.js")
    css = (DEPS / "maplibre-gl/dist/maplibre-gl.css").read_text() + "\n" + (ATLAS / "src/style.css").read_text()
    data_path = ROOT / "data/atlas-wildfire-site/atlas-data.json"
    data = data_path.read_text()
    template = (ATLAS / "src/index.html").read_text()
    topo = (ATLAS / "vendor/topojson-client.min.js").read_text()
    html = template.replace("__CSS__", css).replace("__ATLAS_DATA__", data.replace("</script", "<\\/script"))
    html = html.replace("__POINT_WORKER__", json.dumps(point).replace("</script", "<\\/script"))
    html = html.replace("__MAP_WORKER__", json.dumps(renderer).replace("</script", "<\\/script"))
    html = html.replace("__APP__", (topo + "\n" + app).replace("</script", "<\\/script"))
    notices = (ATLAS / "THIRD-PARTY-NOTICES.txt").read_text()
    html += "\n<!--\n" + notices.replace("-->", "-- >") + "\n-->\n"
    output = ATLAS / "output"
    (output / "assets").mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(html)
    (output / "assets/THIRD-PARTY-NOTICES.txt").write_text(notices)
    receipt = {"status": "built", "html_bytes": len(html.encode()), "html_sha256": hashlib.sha256(html.encode()).hexdigest(),
        "atlas_data_sha256": hashlib.sha256(data.encode()).hexdigest(), "point_worker_bytes": len(point.encode()),
        "map_worker_bytes": len(renderer.encode()), "html_path": "atlas/output/index.html", "native_FWI_and_Singapore_points_embedded": True,
        "scope": "Owner-private local map and standalone HTML. Composite statistics only, with raw RP2/10/30 grid inspection. No cloud compute or public deployment."}
    (ROOT / "review/atlas/build-audit.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
