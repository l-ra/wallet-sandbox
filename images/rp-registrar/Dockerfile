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
PY
WORKDIR /app
RUN python -m pip install --upgrade pip \
    && pip install --no-cache-dir -r app/requirements.txt
EXPOSE 5000
CMD ["flask", "--app", "app", "run", "--host=0.0.0.0", "--port=5000"]
