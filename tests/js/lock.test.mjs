import assert from "node:assert/strict";
import { test } from "node:test";
import { gzipSync } from "node:zlib";

import { deriveKey, MAGIC, openSealed, readData, WrongKey } from "../../skyblock/web/lock.js";

// Seals the way skyblock/website.py does, so these tests don't need Python.
async function seal(key, plain) {
  const nonce = crypto.getRandomValues(new Uint8Array(12));
  const sealed = await crypto.subtle.encrypt({ name: "AES-GCM", iv: nonce, additionalData: MAGIC },
                                             key, plain);
  return new Uint8Array([...MAGIC, ...nonce, ...new Uint8Array(sealed)]);
}

async function sealingKey(password) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2",
                                             false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt: new TextEncoder().encode("skyblock-bazaar/site/v1"),
      iterations: 600000 }, base, { name: "AES-GCM", length: 256 }, false, ["encrypt"]);
}

test("data sealed with the password opens with it", async () => {
  const sealed = await seal(await sealingKey("correct horse"), gzipSync('{"version":1,"x":[1.5]}'));
  assert.deepEqual(await readData(await deriveKey("correct horse"), sealed), { version: 1, x: [1.5] });
});

test("the derived key can't be read back out", async () => {
  const key = await deriveKey("correct horse");
  assert.equal(key.extractable, false);
  assert.deepEqual(key.usages, ["decrypt"]);
});

test("a wrong password or a changed byte is refused", async () => {
  const sealed = await seal(await sealingKey("correct horse"), new Uint8Array([1, 2, 3]));
  await assert.rejects(openSealed(await deriveKey("wrong horse"), sealed), WrongKey);
  const changed = sealed.slice();
  changed[changed.length - 1] ^= 1;
  await assert.rejects(openSealed(await deriveKey("correct horse"), changed), WrongKey);
});

test("a file that isn't sealed is named as such", async () => {
  const key = await deriveKey("correct horse");
  await assert.rejects(openSealed(key, new TextEncoder().encode("<!DOCTYPE html>")),
                       /not an encrypted site file/);
  await assert.rejects(openSealed(key, MAGIC), /not an encrypted site file/);
});
