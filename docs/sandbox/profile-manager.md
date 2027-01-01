# Sandbox profile manager – návrh

Stav: návrh k rozhodnutí, nic z toho zatím neběží. Implementace až po schválení
tohoto návrhu, po etapách níže, každá přes větev a PR podle
[AGENTS.md](../../AGENTS.md).

## Cíl

Nová služba `sandbox-profile-manager` na
`https://profile.sandbox.walletmap.eu`, součást sandboxu v namespace
`edw-sbx`:

- kdokoli veřejně požádá o identitu do PID databáze (dnes ručně udržované
  syntetické osoby v Keycloaku, viz [04-osoby-a-pid.md](04-osoby-a-pid.md)),
- manažer identit žádosti schvaluje; oprávnění prokazuje speciální atestací
  v peněžence, ne heslem,
- po schválení služba založí účet v Keycloaku navázaný na PID a vygeneruje
  heslo,
- běžný uživatel si pak sám vydá PID a následně membership atestaci,
- membership atestace se rozšiřuje o `profile_id` vzniklé v profilu.

Ne-cíle: náhrada Keycloak Admin Console, správa registrátoru, reálné osobní
údaje. Sandbox pracuje se syntetickými osobami; formulář to musí říkat
nahlas a údaje se drží jen v rozsahu níže.

## Architektura

Vlastní kód po vzoru UI registrátoru a `eaa-provider`: Python jen se
standardní knihovnou, image `images/sandbox-profile-manager/` publikovaný do
GHCR, Helm chart `sandbox-profile-manager/`, Ingress na
`profile.sandbox.walletmap.eu` (cert-manager, `letsencrypt-issuer`),
nasazení jen přes GitHub Actions (`ghcr-publish.yaml`, `helm-install.yaml`,
nové `stage-profile-manager.yaml`). Řádek v [matici verzí](../versions.md)
dostane při zavedení, kartu a komponentu v diagramu rozcestníku při
nasazení.

```text
žadatel ──HTTPS──> profile-manager ──Admin API──> Keycloak (pid-issuer-realm)
manažer ──prezentace atestace──> EUDIPLO verifier ──výsledek──> profile-manager
peněženka ──PID──> PID Issuer (Keycloak účet)
peněženka ──PID prezentace──> EUDIPLO pid-login ──claims webhook──> profile-manager (interní)
profile-manager ──DB──> PostgreSQL wallet_sandbox_profile
```

Databáze: vlastní PostgreSQL `wallet_sandbox_profile` a aplikační účet,
založené stávajícím bootstrapem (`app-db-bootstrap.yaml`) jako u ostatních
služeb; přihlašovací údaje jen v Kubernetes Secretu
`sandbox-profile-manager-db`. Další Secrets: `sandbox-profile-manager-keycloak`
(klient pro Admin API), `sandbox-profile-manager-eudiplo` (klient pro EUDIPLO
API), případně `sandbox-profile-manager-session` pro podpis session cookie.
Hodnoty nikdy v Gitu, values nesou jen názvy Secretů.

### Datový model

- `profile`: `profile_id` (UUID, vzniká při schválení, nikdy se nemění ani
  nerecykluje), stav (`pending`, `approved`, `rejected`, `suspended`),
  osobní údaje ve tvaru atributů PID (jméno, příjmení, datum narození,
  státní příslušnost, místo narození, adresa – stejná pole jako
  `keycloak/persons.json`), `username` v Keycloaku, příznak `manager`,
  čas vytvoření a rozhodnutí, `profile_id` rozhodujícího manažera.
- `request`: žádost před rozhodnutím včetně hashe sledovacího kódu
  (viz níže), IP a času podání pro rate limit a audit.
- Auditní záznamy rozhodnutí: kdo (`profile_id` manažera), co, kdy. Bez
  hodnot PID v logu služby; osobní údaje žádosti se do logu nepíšou.

Duplicity: schválit lze jen žádost, jejíž kombinace jméno + příjmení +
datum narození ještě nemá schválený profil. Důvod je vazba membership
níže; kolize se řeší zamítnutím s vysvětlením, ne tichým sloučením.

## Veřejná žádost a předání hesla

1. Formulář na `/` přijme osobní údaje v rozsahu atributů PID. Povinná jsou
   jméno, příjmení, datum narození a státní příslušnost; zbytek jako
   v `persons.json`. Validace tvaru (datum, kódy zemí) na serveru.
2. Ochrana proti zneužití: rate limit na IP, honeypot pole a proof-of-work
   v prohlížeči po vzoru anti-spam balíčku Dárkomatu; žádost sama o sobě nic
   nezakládá, jen čeká na manažera. Zamítnuté a dlouho nevyřízené žádosti se
   po nastavené lhůtě mažou.
3. Po odeslání žadatel dostane sledovací kód (náhodný, zobrazený jednou,
   v DB jen jeho hash). Na stránce stavu s tímto kódem vidí stav žádosti.
   Žadatel zároveň zadává e-mail pro notifikace o stavu žádosti
   (rozhodnutí Lu 2027-01-01); sledovací kód zůstává pro stránku stavu
   a jednorázové zobrazení hesla. Ztráta kódu znamená novou žádost.
   Poštovní infrastrukturu sandboxu je třeba při implementaci doplnit
   (odesílací služba/SMTP jako Secret), e-mail se nikdy nepoužívá
   k předání hesla.
4. Po schválení stránka stavu jednorázově ukáže `username` a vygenerované
   dočasné heslo. Heslo se v DB nedrží v čitelné podobě déle, než je nutné
   k jednorázovému zobrazení (šifrovaně klíčem ze Secretu, po zobrazení
   smazat), v Keycloaku je credential označený jako dočasný
   s required action `UPDATE_PASSWORD`, takže si uživatel při prvním
   přihlášení nastaví vlastní. Sledovací kód po zobrazení hesla přestává
   platit.

## Schválení a založení účtu

Manažer v UI vidí frontu žádostí s údaji a rozhodne schválit / zamítnout
(s důvodem). Při schválení služba v jednom kroku:

1. vygeneruje `profile_id` a `username` (odvozené, unikátní, například
   `sbx-<krátký prefix profile_id>`),
2. přes Keycloak Admin API založí uživatele v realmu `pid-issuer-realm`
   s atributy ve tvaru `persons.json`, včetně
   `personal_administrative_number` ve tvaru `SBX-<pořadí>` a platností
   administrativních dat jako u stávajících osob,
3. nastaví dočasné heslo a required action `UPDATE_PASSWORD`,
4. zapíše profil jako `approved` a auditní záznam.

Klient pro Admin API je service account `profile-manager` jen s rolemi
potřebnými ke správě uživatelů realmu (`realm-management`:
`manage-users`, případně `view-users`); žádný realm admin. Klient a jeho
Secret zakládá workflow `stage-profile-manager.yaml` přes existující
admin přístup z Secretů, idempotentně, bez výpisu hodnot – stejně jako
provisioning read-only klienta registrátorového shimu v `helm-install.yaml`.

Selhání uprostřed (Keycloak nedostupný, username kolize) nechá žádost ve
stavu `pending` s chybou v auditu; opakované schválení je idempotentní
podle `profile_id`, účet se nezaloží dvakrát. Pozastavení profilu
(`suspended`) účet v Keycloaku deaktivuje (`enabled=false`), takže nový PID
nevydá, a claims webhook níže pro něj membership odmítne; už vydané doklady
řeší jejich stav/expirace jako v etapě 07.

Stávající osoby `sandbox-operator` a `sandbox-tester` z `persons.json`
zůstanou; etapa 04 je dál zakládá. Profile manager je pro nové identity,
ne migrace stávajících – až na bootstrap manažera níže, který operátorův
profil do DB zapíše jako schválený.

## Manažerská atestace a přihlášení manažera

Speciální atestace, samostatný typ, ne role v membership:

- konfigurace dokladu v EUDIPLO `sandbox-identity-manager`,
  `vct` `urn:wallet-sandbox:eaa:identity-manager:1`, formát `dc+sd-jwt`,
  claims `given_name`, `family_name`, `profile_id`, `role` (hodnota
  `manager`), všechny selektivně zveřejnitelné,
- vydání stejným tokem jako membership: autorizace přes `pid-login`
  (prezentace SD-JWT PID `pid_verify_basic`), claims webhook do
  profile-manageru, který atestaci vydá jen profilu s příznakem `manager`
  a ve stavu `approved`; jinak issuance odmítne,
- `keyAttestationsRequired` `iso_18045_high` pro `key_storage` i
  `user_authentication` a `proofTypesSupported` `attestation` i `jwt`
  stejně jako membership (bez toho peněženka v ETSI profilu issuance
  odmítne, viz etapa 07), `statusManagement: true`, životnost 30 dní
  (rozhodnutí Lu 2027-01-01) s obnovou novým vydáním,
- registrace v registrátoru přes hub shim: WRPRC pro vydání identity-manager
  atestace pokryje její claims; shim si claims stáhne z konfigurace dokladu
  v EUDIPLO, stačí po založení konfigurace znovu požádat o registrační
  certifikát v EUDIPLO UI jako u membership.

Přihlášení manažera do profile-manageru je prezentace této atestace:

1. Služba přes EUDIPLO verifier API (vlastní scoped klient, jen potřebné
   role) založí session prezentační konfigurace `identity-manager-login`
   (DCQL na `vct` výše, claims `profile_id` a `role`, důvěra přes
   `PubEAAProviders.jwt`, `statusCheckMode: strict`) a ukáže QR / deep link.
2. Po prezentaci služba z výsledku session přečte `profile_id` a `role`
   a ověří v DB, že profil existuje, je `approved` a má příznak `manager`.
   Atestace sama nestačí – odebrání příznaku v DB přístup okamžitě zavře,
   i kdyby atestace ještě platila.
3. Session cookie po vzoru UI registrátoru: server-side session, HttpOnly,
   Secure, SameSite=Strict, CSRF token na POSTech, krátká platnost,
   bezpečnostní hlavičky včetně CSP.

Prezentační konfigurace `identity-manager-login` potřebuje vlastní WRPRC
(intended use například `profile-manager-1`, claims `profile_id` a `role`,
účel správy identit), registrované přes hub shim z EUDIPLO jako ostatní
verifikace; přístupový certifikát zůstává EUDIPLO řetěz, protože verifierem
je EUDIPLO.

Odebrání manažera: příznak v DB pryč (okamžitý účinek na přihlášení
i nové vydání atestace) a revokace vydané atestace přes status list
v EUDIPLO. Další manažery jmenuje stávající manažer přepnutím příznaku
u schváleného profilu; ten si pak atestaci vydá sám.

## Bootstrap prvního manažera

Žádný veřejný bootstrap endpoint. První manažer je operátor
(`sandbox-operator`, PID už má v peněžence):

1. Workflow `stage-profile-manager.yaml` idempotentně zapíše do DB profil
   operátora jako `approved` s příznakem `manager` a vygenerovaným
   `profile_id`, navázaný na stávající Keycloak účet `sandbox-operator`
   a jeho `personal_administrative_number` `SANDBOX-OP-0001`. Údaje bere
   z `keycloak/persons.json`, hesla se nedotýká.
2. Stejné workflow seeduje do EUDIPLO konfigurace dokladu
   `sandbox-identity-manager` a prezentace `identity-manager-login`
   (po vzoru seedu etapy 07, včetně kontroly konzistence) a založí scoped
   klienty pro profile-manager v Keycloaku a EUDIPLO.
3. Lu v EUDIPLO UI požádá přes hub shim o registrační certifikáty pro
   vydání i prezentaci identity-manager atestace (jednorázový ruční krok
   jako u membership, token je jeho `hash_pid` z UI registrátoru).
4. Lu si z nabídky (offer) v EUDIPLO vydá manažerskou atestaci do
   peněženky – autorizace prezentací PID, webhook ověří příznak `manager`
   u operátorova profilu – a přihlásí se jí do profile-manageru.

Break-glass: když manažerská atestace nebo příznak zmizí, opakované spuštění
`stage-profile-manager.yaml` operátorův profil a příznak srovná zpět;
Keycloak admin přístup operátora zůstává nedotčený. Workflow běží jen na
výslovný pokyn jako ostatní cílové workflow.

## Membership s profile_id

Membership dnes nese jen `given_name` a `family_name` zkopírované
`eaa-provider` webhookem z ověřeného PID. Rozšíření:

1. **Claim**: do `eudiplo/config/sandbox/credential-eaa-membership.json`
   přibude povinný, selektivně zveřejnitelný claim `profile_id`
   (`path: ["profile_id"]`, typ string, display cs/en). `vct` se povýší
   na `urn:wallet-sandbox:eaa:membership:2` (rozhodnutí Lu 2027-01-01);
   životnost membership zůstává 1 den.
2. **Zdroj hodnoty**: claims webhook se přesune z `eaa-provider` do
   interního endpointu profile-manageru
   (`POST http://sandbox-profile-manager:8080/internal/claims`, bez
   Ingressu; attribute provider `pid-claims` v EUDIPLO se přepne na tuto
   URL, autentizace webhooku podle toho, co EUDIPLO 11.3.0 pro attribute
   provider umí – ověřit při implementaci, minimálně jen interní síť
   a sdílený secret v hlavičce, pokud ho EUDIPLO pošle). `eaa-provider`
   pak zanikne, nebo zůstane jako tenký fallback; návrh je přesun, aby
   vazba na profil byla na jednom místě.
3. **Vazba PID → profil**: webhook z prezentovaného PID spočítá hash
   z `family_name;given_name;birthdate;issuing_country` (stejný tvar jako
   `hash_pid` registrátoru) a najde schválený profil se stejným hashem
   z údajů žádosti. Prezentace `pid_verify_basic` všechny čtyři údaje už
   žádá, takže se prezentační konfigurace ani WRPRC pro PID nemění.
   Nalezený profil musí být `approved`; jinak webhook vrátí chybu a
   issuance selže – membership tak získá jen schválená identita.
   Vrátí `given_name`, `family_name` a `profile_id` profilu.
   Operátorův a testerův profil ze seedu musí mít hash spočítaný z údajů
   v `persons.json`, jinak jim membership přestane jít vydat; seed to
   zajistí a akceptace to ověří.
   Robustnější vazba přes `personal_administrative_number` z PID je
   možná, pokud ho SD-JWT PID skutečně nese (metadata PID Issueru claims
   neuvádí, ověřit při implementaci); vyžadovala by přidání claimu do
   `pid_verify_basic` a novou registraci WRPRC. Hashová vazba je proto
   první krok, PAN vazba případné zpřesnění.
4. **Subject binding** dokladu zůstává na jméno; volitelně se přidá
   `birthdate`, aby vazba odpovídala hashi. Rozhodnout při implementaci
   podle toho, co EUDIPLO v `subjectBinding.fields` přijme.
5. **Registrace**: po změně konfigurace dokladu se v EUDIPLO znovu požádá
   o registrační certifikát pro vydání membership; hub shim claims stáhne
   živě z konfigurace, WRPRC pak pokryje i `profile_id`. Bez toho peněženka
   se zapnutou kontrolou registrací vydání odmítne.
6. **Prezentace**: `presentation-eaa-membership.json` dostane claim
   `profile_id`, aby šel při ověření membership vyžádat; selektivní
   zveřejnění zůstává na peněžence. Registrační certifikát verifikace
   membership se po změně claims znovu požádá přes hub shim stejně jako
   u vydání.
7. **Etapa 07**: seed a kontrola konzistence v `scripts/ci-stage07.py`
   se rozšíří o claim `profile_id` a novou URL attribute provideru;
   dokumentace etapy 07 a worklog se aktualizují ve stejném PR.

Běžný uživatel pak: schválená žádost → heslo → vydání PID z PID Issueru
(přihlášení účtem v autorizačním toku peněženky) → vydání membership
z nabídky EUDIPLO. Profile manager na stránce stavu po schválení ukáže
odkazy/návod na obě vydání; zakládání offerů přes EUDIPLO API scoped
klientem je možné rozšíření, první verze stačí s odkazem na EUDIPLO
a QR z jeho UI, aby se nerozšiřovala oprávnění služby bez potřeby.

## Bezpečnost a soukromí

- Veřejný formulář je jediná neautentizovaná zapisující plocha sandboxu:
  rate limit, proof-of-work, honeypot, limity velikosti, žádný účet ani
  PID bez schválení manažerem.
- Osobní údaje žádostí jsou syntetické, ale služba s nimi zachází jako
  s citlivými: nelogovat hodnoty, mazat zamítnuté po lhůtě, přístup
  k frontě jen manažerská session.
- `profile_id` je stabilní pseudonym napříč membership prezentacemi, kde
  se zveřejní; selektivní zveřejnění drží volbu na peněžence. Do PID se
  `profile_id` nepřidává.
- Manažerská atestace je silné oprávnění: krátká session, audit každého
  rozhodnutí, okamžitá deaktivace příznakem v DB, revokace přes status.
- Tajemství jen v Kubernetes Secrets zakládaných workflow; hesla uživatelů
  se v DB nedrží čitelně a do chatu, Gitu ani logů nepatří.

## Etapy implementace

1. Služba a DB: image, chart, veřejný formulář, sledovací kód, fronta
   žádostí, manažerské přihlášení atestací, bootstrap operátora,
   schválení zakládající Keycloak účet. Akceptace: nová žádost → schválení
   manažerskou atestací → účet a dočasné heslo → vydání PID do peněženky.
2. Membership `profile_id`: claim, přesun webhooku, vazba hashem, registrace,
   prezentace, etapa 07. Akceptace: membership s `profile_id` vydaná
   schválené identitě, neschválené issuance selže, prezentace membership
   s `profile_id` projde; operátorovi membership dál funguje.
3. Dokončení: karta a diagram v rozcestníku, shrnutí nasazení, runbook,
   worklog služby. Akceptace: živé ověření na
   `profile.sandbox.walletmap.eu` a záznam v issues.

## Rozhodnutí Lu (2027-01-01)

- `vct` membership povýšit na `:2`.
- Žadatel zadává i e-mail pro notifikace (vedle sledovacího kódu).
- Životnosti: membership 1 den, manažerská atestace 30 dní.

## Otevřené otázky k rozhodnutí

- Obnova membership: původní volba „cestou notifikace“ stála na chybném
  popisu mechanismu – notification endpoint v OID4VCI (§11) je
  peněženka → issuer (`credential_accepted` / `credential_deleted` /
  `credential_failure`), issuer přes něj peněžence nic poslat nemůže,
  automatická obnova z něj nevznikne. Otevřené varianty: e-mail
  z profile-manageru + ruční znovuvydání přes `pid-login`; nejdřív ověřit
  wallet-initiated reissuance před expirací; nebo membership prodloužit.
- Má profile manager zakládat credential offery přes EUDIPLO API, nebo
  stačí odkazy na EUDIPLO UI?
- Lhůta mazání zamítnutých a nevyřízených žádostí.
