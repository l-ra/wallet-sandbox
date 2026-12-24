FROM python:3.9.22-slim-bookworm
ARG VERSION=v0.2.2
ENV VERSION=${VERSION}
RUN python - <<'PY'
import io
import os
import pathlib
import shutil
import urllib.request
import zipfile

version = os.environ["VERSION"]
url = (
    "https://github.com/eu-digital-identity-wallet/"
    f"eudi-srv-web-relyingparty-registration-py/archive/refs/tags/{version}.zip"
)
with urllib.request.urlopen(url) as response:
    payload = response.read()
with zipfile.ZipFile(io.BytesIO(payload)) as archive:
    archive.extractall("/tmp")
matches = sorted(pathlib.Path("/tmp").glob("eudi-srv-web-relyingparty-registration-py-*"))
if len(matches) != 1:
    raise SystemExit("Archiv registrátoru RP nemá očekávaný kořenový adresář.")
shutil.move(str(matches[0]), "/app")
# Upstream v0.2.2 žádá intended_use_id TEST-01. Sandboxový verifier a bootstrap WRPRC používají 1.
routes = pathlib.Path("/app/app/RPR_routes.py")
text = routes.read_text()
old = '"intended_use_id": "TEST-01"'
new = '"intended_use_id": "1"'
if text.count(old) != 1:
    raise SystemExit("Registrátor v0.2.2 nemá právě jeden intended_use_id TEST-01.")
routes.write_text(text.replace(old, new, 1))
if '"intended_use_id": "TEST-01"' in routes.read_text():
    raise SystemExit("Patch intended_use_id registrátoru se nepodařil.")
PY
WORKDIR /app
RUN python -m pip install --upgrade pip \
    && pip install --no-cache-dir -r app/requirements.txt
EXPOSE 5000
CMD ["flask", "--app", "app", "run", "--host=0.0.0.0", "--port=5000"]
