#!/usr/bin/env node
// Sestaví a podepíše sandboxové LoTE. Privátní klíč nevypisuje.
import { createPrivateKey } from 'node:crypto';
import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import {
  LOTE_TYPES,
  LoteProfile,
  addTrustedEntity,
  createLote,
  service,
  signLote,
  trustedEntity,
  validateLote,
  validateLoteProfile,
} from '@owf/eudi-lote';
import { ES256 } from '@owf/crypto';

const pkiDir = process.env.PKI_DIR || join(process.env.HOME, '.local/share/wallet-sandbox/pki');
const publicDir = join(pkiDir, 'public');
const privateDir = join(pkiDir, 'private');
const outDir = process.env.LOTE_OUT || join(pkiDir, 'publish');
const sequence = Number(process.env.LOTE_SEQUENCE || '1');

function fail(message) {
  console.error(message);
  process.exit(1);
}

function derB64(name) {
  const pemPath = join(publicDir, `${name}.crt`);
  if (!existsSync(pemPath)) fail(`Chybí veřejný certifikát ${name}.`);
  const result = spawnSync('openssl', ['x509', '-in', pemPath, '-outform', 'DER'], { encoding: 'buffer' });
  if (result.status !== 0) fail(`Nelze načíst certifikát ${name}.`);
  return Buffer.from(result.stdout).toString('base64');
}

function certExists(name) {
  return existsSync(join(publicDir, `${name}.crt`));
}

function utcSeconds(date) {
  return date.toISOString().replace(/\.\d{3}Z$/, 'Z');
}

function entity({ name, website, infoPrefix, issuanceCert, revocationCert, issuanceType, revocationType, issuanceName, revocationName, issuanceStatus }) {
  const builder = trustedEntity()
    .name(name)
    .postalAddress({
      StreetAddress: 'Sandbox 1',
      Locality: 'Praha',
      PostalCode: '11000',
      Country: 'CZ',
    })
    .email('sandbox@walletmap.eu')
    .website(website)
    .infoUri(`${infoPrefix}EU`);

  const issuance = service().name(issuanceName).type(issuanceType);
  for (const cert of [].concat(issuanceCert)) issuance.addCertificate(cert);
  const revocation = service().name(revocationName).type(revocationType);
  for (const cert of [].concat(revocationCert)) revocation.addCertificate(cert);
  if (issuanceStatus) {
    issuance.status(issuanceStatus);
    revocation.status(issuanceStatus);
  }
  builder.addService(issuance.build());
  builder.addService(revocation.build());
  return builder.build();
}

const lists = [
  {
    file: 'PIDProviders.jwt',
    profile: LoteProfile.EuPidProvidersList,
    loteType: LOTE_TYPES.EuPidProvidersList,
    statusDetn: 'http://uri.etsi.org/19602/PIDProvidersList/StatusDetn/EU',
    rules: 'http://uri.etsi.org/19602/PIDProviders/schemerules/EU',
    schemeName: 'Wallet Sandbox PID Providers',
    entity: {
      name: 'Wallet Sandbox PID Issuer',
      website: 'https://pid.sandbox.walletmap.eu',
      infoPrefix: 'http://uri.etsi.org/19602/ListOfTrustedEntities/PIDProvider/',
      issuanceCert: derB64('pid-ca'),
      revocationCert: derB64('pid-status-ca'),
      issuanceType: 'http://uri.etsi.org/19602/SvcType/PID/Issuance',
      revocationType: 'http://uri.etsi.org/19602/SvcType/PID/Revocation',
      issuanceName: 'PID Issuance',
      revocationName: 'PID Revocation',
    },
  },
  {
    file: 'WRPACProviders.jwt',
    profile: LoteProfile.EuWrpacProvidersList,
    loteType: LOTE_TYPES.EuWrpacProvidersList,
    statusDetn: 'http://uri.etsi.org/19602/WRPACProvidersList/StatusDetn/EU',
    rules: 'http://uri.etsi.org/19602/WRPACProvidersList/schemerules/EU',
    schemeName: 'Wallet Sandbox WRPAC Providers',
    entity: {
      name: 'Wallet Sandbox WRPAC CA',
      website: 'https://trust.sandbox.walletmap.eu',
      infoPrefix: 'http://uri.etsi.org/19602/ListOfTrustedEntities/WRPACProvider/',
      issuanceCert: derB64('wrpac-ca'),
      revocationCert: derB64('wrpac-status-ca'),
      issuanceType: 'http://uri.etsi.org/19602/SvcType/WRPAC/Issuance',
      revocationType: 'http://uri.etsi.org/19602/SvcType/WRPAC/Revocation',
      issuanceName: 'WRPAC Issuance',
      revocationName: 'WRPAC Revocation',
    },
  },
  {
    file: 'WRPRCProviders.jwt',
    profile: LoteProfile.EuWrprcProvidersList,
    loteType: LOTE_TYPES.EuWrprcProvidersList,
    statusDetn: 'http://uri.etsi.org/19602/WRPRCrovidersList/StatusDetn/EU',
    rules: 'http://uri.etsi.org/19602/WRPRCProvidersList/schemerules/EU',
    schemeName: 'Wallet Sandbox WRPRC Providers',
    entity: {
      name: 'Wallet Sandbox WRPRC CA',
      website: 'https://trust.sandbox.walletmap.eu',
      infoPrefix: 'http://uri.etsi.org/19602/ListOfTrustedEntities/WRPRCProvider/',
      issuanceCert: derB64('wrprc-ca'),
      revocationCert: derB64('wrprc-status-ca'),
      issuanceType: 'http://uri.etsi.org/19602/SvcType/WRPRC/Issuance',
      revocationType: 'http://uri.etsi.org/19602/SvcType/WRPRC/Revocation',
      issuanceName: 'WRPRC Issuance',
      revocationName: 'WRPRC Revocation',
    },
  },
  {
    file: 'WalletProviders.jwt',
    profile: LoteProfile.EuWalletProvidersList,
    loteType: LOTE_TYPES.EuWalletProvidersList,
    statusDetn: 'http://uri.etsi.org/19602/WalletProvidersList/StatusDetn/EU',
    rules: 'http://uri.etsi.org/19602/WalletProvidersList/schemerules/EU',
    schemeName: 'Wallet Sandbox Wallet Providers',
    entity: {
      name: 'Wallet Sandbox Wallet Provider',
      website: 'https://wallet-provider.sandbox.walletmap.eu',
      infoPrefix: 'http://uri.etsi.org/19602/ListOfTrustedEntities/WalletProvider/',
      issuanceCert: derB64('wallet-ca'),
      revocationCert: derB64('wallet-status-ca'),
      issuanceType: 'http://uri.etsi.org/19602/SvcType/WalletSolution/Issuance',
      revocationType: 'http://uri.etsi.org/19602/SvcType/WalletSolution/Revocation',
      issuanceName: 'Wallet Solution Issuance',
      revocationName: 'Wallet Solution Revocation',
    },
  },
  {
    file: 'PubEAAProviders.jwt',
    profile: LoteProfile.EuPubEaaProvidersList,
    loteType: LOTE_TYPES.EuPubEaaProvidersList,
    statusDetn: 'http://uri.etsi.org/19602/PubEAAProvidersList/StatusDetn/EU',
    rules: 'http://uri.etsi.org/19602/PubEAAProvidersList/schemerules/EU',
    schemeName: 'Wallet Sandbox Pub-EAA Providers',
    historicalInformationPeriod: 65535,
    entity: {
      name: 'Wallet Sandbox Pub-EAA Provider',
      website: 'https://trust.sandbox.walletmap.eu',
      infoPrefix: 'http://uri.etsi.org/19602/ListOfTrustedEntities/PubEAAProvider/',
      issuanceCert: derB64('pubeaa-ca'),
      revocationCert: derB64('pubeaa-status-ca'),
      issuanceType: 'http://uri.etsi.org/19602/SvcType/PubEAA/Issuance',
      revocationType: 'http://uri.etsi.org/19602/SvcType/PubEAA/Revocation',
      issuanceName: 'Pub-EAA Issuance',
      revocationName: 'Pub-EAA Revocation',
      issuanceStatus: 'http://uri.etsi.org/19602/PubEAAProvidersList/SvcStatus/notified',
    },
  },
];

// EJBCA CA registrátoru (issue #102): veřejné certifikáty dodá etapa 05 přes
// ConfigMap ejbca-ca-certs. Bez nich má WRPACProviders jen bootstrap entitu.
// Self-signed EJBCA CA vydává i CRL, proto jsou stejné certifikáty v obou službách.
const ejbcaCerts = ['ejbca-cz-ca', 'ejbca-eu-ca'].filter(certExists).map(derB64);
// Access CA (issue #162): podřízená CA pod bootstrap WRPAC CA, přes kterou
// registrátor i hub shim vydávají přístupové certifikáty. Veřejný certifikát
// dodá publikace LoTE z https://access-ca.sandbox.walletmap.eu/ca.crt jako
// access-ca.crt; bez něj má WRPACProviders jen bootstrap a případně EJBCA
// entitu. Access CA vydává i CRL, proto je stejný certifikát v obou službách.
const accessCaEntity = certExists('access-ca')
  ? {
      name: 'Wallet Sandbox Access CA',
      website: 'https://access-ca.sandbox.walletmap.eu',
      infoPrefix: 'http://uri.etsi.org/19602/ListOfTrustedEntities/WRPACProvider/',
      issuanceCert: derB64('access-ca'),
      revocationCert: derB64('access-ca'),
      issuanceType: 'http://uri.etsi.org/19602/SvcType/WRPAC/Issuance',
      revocationType: 'http://uri.etsi.org/19602/SvcType/WRPAC/Revocation',
      issuanceName: 'WRPAC Issuance (access-ca)',
      revocationName: 'WRPAC Revocation (access-ca)',
    }
  : null;

// PID Issuer vydává vedle PID i mDL a learning credential jako Pub-EAA
// (entitlement PUB_EAA_Provider) a podepisuje je listem pod PID Issuer CA.
// Bez jeho entity v PubEAAProviders by řetěz mDL/learning proti kotvě
// Pub-EAA CA neprošel, i když peněženka typy jako Pub-EAA klasifikuje.
const pidIssuerPubEaaEntity = {
  name: 'Wallet Sandbox PID Issuer',
  website: 'https://pid.sandbox.walletmap.eu',
  infoPrefix: 'http://uri.etsi.org/19602/ListOfTrustedEntities/PubEAAProvider/',
  issuanceCert: derB64('pid-ca'),
  revocationCert: derB64('pid-status-ca'),
  issuanceType: 'http://uri.etsi.org/19602/SvcType/PubEAA/Issuance',
  revocationType: 'http://uri.etsi.org/19602/SvcType/PubEAA/Revocation',
  issuanceName: 'Pub-EAA Issuance (PID Issuer)',
  revocationName: 'Pub-EAA Revocation (PID Issuer)',
  issuanceStatus: 'http://uri.etsi.org/19602/PubEAAProvidersList/SvcStatus/notified',
};

const ejbcaEntity = ejbcaCerts.length
  ? {
      name: 'Wallet Sandbox EJBCA WRPAC CA',
      website: 'https://rp-registry.sandbox.walletmap.eu',
      infoPrefix: 'http://uri.etsi.org/19602/ListOfTrustedEntities/WRPACProvider/',
      issuanceCert: ejbcaCerts,
      revocationCert: ejbcaCerts,
      issuanceType: 'http://uri.etsi.org/19602/SvcType/WRPAC/Issuance',
      revocationType: 'http://uri.etsi.org/19602/SvcType/WRPAC/Revocation',
      issuanceName: 'WRPAC Issuance (EJBCA)',
      revocationName: 'WRPAC Revocation (EJBCA)',
    }
  : null;

const keyPath = join(privateDir, 'lote-signer.key');
if (!existsSync(keyPath)) fail('Chybí privátní klíč podepisovatele LoTE.');
const jwk = createPrivateKey(readFileSync(keyPath)).export({ format: 'jwk' });
const signer = await ES256.getSigner(jwk);
const signerCert = readFileSync(join(publicDir, 'lote-signer.crt'), 'utf8');

const now = new Date();
const next = new Date(now.getTime() + 150 * 24 * 60 * 60 * 1000);
mkdirSync(outDir, { recursive: true, mode: 0o755 });

for (const list of lists) {
  const scheme = {
    LoTEVersionIdentifier: 1,
    LoTESequenceNumber: sequence,
    LoTEType: list.loteType,
    SchemeOperatorName: [{ lang: 'en', value: 'Wallet Sandbox' }],
    SchemeOperatorAddress: {
      SchemeOperatorPostalAddress: [
        { lang: 'en', StreetAddress: 'Sandbox 1', Locality: 'Praha', PostalCode: '11000', Country: 'CZ' },
      ],
      SchemeOperatorElectronicAddress: [{ lang: 'en', uriValue: 'mailto:sandbox@walletmap.eu' }],
    },
    SchemeName: [{ lang: 'en', value: list.schemeName }],
    SchemeInformationURI: [{ lang: 'en', uriValue: 'https://trust.sandbox.walletmap.eu/' }],
    StatusDeterminationApproach: list.statusDetn,
    SchemeTypeCommunityRules: [{ lang: 'en', uriValue: list.rules }],
    SchemeTerritory: 'EU',
    ListIssueDateTime: utcSeconds(now),
    NextUpdate: utcSeconds(next),
    DistributionPoints: [`https://trust.sandbox.walletmap.eu/${list.file}`],
  };
  if (list.historicalInformationPeriod) {
    scheme.HistoricalInformationPeriod = list.historicalInformationPeriod;
  }

  let built = entity(list.entity);
  if (list.profile === LoteProfile.EuPubEaaProvidersList) {
    built.TrustedEntityInformation.TEAddress.TEElectronicAddress.push({
      lang: 'en',
      uriValue: `${list.entity.infoPrefix}EU`,
    });
  }

  let lote = createLote(scheme);
  lote = addTrustedEntity(lote, built);
  if (list.file === 'PubEAAProviders.jwt') {
    const pidEntity = entity(pidIssuerPubEaaEntity);
    pidEntity.TrustedEntityInformation.TEAddress.TEElectronicAddress.push({
      lang: 'en',
      uriValue: `${pidIssuerPubEaaEntity.infoPrefix}EU`,
    });
    lote = addTrustedEntity(lote, pidEntity);
  }
  if (list.file === 'WRPACProviders.jwt' && accessCaEntity) {
    lote = addTrustedEntity(lote, entity(accessCaEntity));
  }
  if (list.file === 'WRPACProviders.jwt' && ejbcaEntity) {
    lote = addTrustedEntity(lote, entity(ejbcaEntity));
  }

  const schema = validateLote(lote);
  if (!schema.valid) fail(`Seznam ${list.file} neprošel schématem.`);
  const profile = validateLoteProfile(lote, list.profile);
  if (!profile.valid) {
    fail(`Seznam ${list.file} neprošel profilem: ${profile.issues.map((issue) => issue.message).join('; ')}`);
  }

  const signed = await signLote({
    lote,
    keyId: 'lote-signer',
    certificates: [signerCert],
    signer,
  });
  writeFileSync(join(outDir, list.file), `${signed.jws}\n`, { mode: 0o644 });
}

for (const name of ['lote-signer.pem', 'wallet-provider-ca.pem', 'root.pem', 'pid-ca.pem']) {
  writeFileSync(join(outDir, name), readFileSync(join(publicDir, name)));
}
writeFileSync(
  join(outDir, 'index.html'),
  '<!doctype html><title>Wallet Sandbox LoTE</title><p>Podepsané LoTE sandboxu.</p>\n',
);
writeFileSync(join(outDir, 'sequence.txt'), `${sequence}\n`);
console.log(`Podepsané LoTE jsou v ${outDir}, vydání ${sequence}.`);
