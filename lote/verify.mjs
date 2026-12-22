#!/usr/bin/env node
// Ověří podpis a profil publikovaných LoTE. Privátní klíče nečte.
import { createPublicKey, verify as verifySig } from 'node:crypto';
import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { LoteProfile, validateLote, validateLoteProfile } from '@owf/eudi-lote';

const pkiDir = process.env.PKI_DIR || join(process.env.HOME, '.local/share/wallet-sandbox/pki');
const outDir = process.env.LOTE_OUT || join(pkiDir, 'publish');
const signerPem = readFileSync(join(pkiDir, 'public/lote-signer.pem'));
const publicKey = createPublicKey(signerPem);

const files = [
  ['PIDProviders.jwt', LoteProfile.EuPidProvidersList],
  ['WRPACProviders.jwt', LoteProfile.EuWrpacProvidersList],
  ['WRPRCProviders.jwt', LoteProfile.EuWrprcProvidersList],
  ['WalletProviders.jwt', LoteProfile.EuWalletProvidersList],
  ['PubEAAProviders.jwt', LoteProfile.EuPubEaaProvidersList],
];

function fail(message) {
  console.error(message);
  process.exit(1);
}

function b64urlToBuf(value) {
  const padded = value.replace(/-/g, '+').replace(/_/g, '/');
  return Buffer.from(padded, 'base64');
}

for (const [file, profile] of files) {
  const path = join(outDir, file);
  if (!existsSync(path)) fail(`Chybí ${file}.`);
  const jws = readFileSync(path, 'utf8').trim();
  const parts = jws.split('.');
  if (parts.length !== 3) fail(`${file} není kompaktní JWS.`);
  const header = JSON.parse(b64urlToBuf(parts[0]).toString('utf8'));
  if (header.alg !== 'ES256' || header.typ !== 'trustlist+jwt') fail(`${file} má neočekávanou hlavičku.`);
  const payload = JSON.parse(b64urlToBuf(parts[1]).toString('utf8'));
  const signingInput = Buffer.from(`${parts[0]}.${parts[1]}`);
  const signature = b64urlToBuf(parts[2]);
  const ok = verifySig('sha256', signingInput, { key: publicKey, dsaEncoding: 'ieee-p1363' }, signature);
  if (!ok) fail(`${file} má neplatný podpis.`);
  const schema = validateLote(payload);
  if (!schema.valid) fail(`${file} neprošel schématem.`);
  const checked = validateLoteProfile(payload, profile);
  if (!checked.valid) fail(`${file} neprošel profilem.`);
  const next = Date.parse(payload.LoTE.ListAndSchemeInformation.NextUpdate);
  if (!(next > Date.now())) fail(`${file} má prošlý NextUpdate.`);
  if (!payload.LoTE.ListAndSchemeInformation.LoTESequenceNumber) fail(`${file} nemá číslo vydání.`);
}

console.log('Podpisy, profily, platnost a čísla vydání LoTE jsou v pořádku.');
