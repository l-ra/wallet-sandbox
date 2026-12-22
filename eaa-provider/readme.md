# eaa-provider – interní attribute provider

Pravidla: [AGENTS.md](../AGENTS.md). Služba nemá Ingress. EUDIPLO ji volá uvnitř clusteru na `http://eaa-provider:8080/claims`.

Provider z ověřeného PID zkopíruje `given_name` a `family_name` do testovacího EAA. Hodnoty PID neloguje. Image je připnutý `python:3.12.11-alpine`.

Lokální kontrola:

```sh
bash scripts/helm-lint.sh eaa-provider eaa-provider edw-sbx
python3 scripts/test-eaa-provider.py
```
