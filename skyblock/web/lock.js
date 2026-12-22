// Decrypting the site's data. Must match skyblock/website.py:
// MAGIC, a 12-byte nonce, then AES-256-GCM with MAGIC as associated data, under a key
// derived with PBKDF2-HMAC-SHA256 from the password, SALT and ITERATIONS.

const text = new TextEncoder();
export const MAGIC = text.encode("SKYWEB1\n");
export const SALT = text.encode("skyblock-bazaar/site/v1");
export const ITERATIONS = 600000;
const NONCE_BYTES = 12;

export class WrongKey extends Error {
  constructor() {
    super("Wrong password, or the data is damaged.");
  }
}

// A non-extractable AES key: the browser can store it, but no script can read it back out.
export async function deriveKey(password) {
  const base = await crypto.subtle.importKey("raw", text.encode(password), "PBKDF2", false,
                                             ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", hash: "SHA-256", salt: SALT, iterations: ITERATIONS },
    base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
}

export async function openSealed(key, bytes) {
  const data = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  if (data.length < MAGIC.length + NONCE_BYTES || !MAGIC.every((byte, i) => data[i] === byte)) {
    throw new Error("This is not an encrypted site file.");
  }
  const nonce = data.slice(MAGIC.length, MAGIC.length + NONCE_BYTES);
  try {
    const plain = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: nonce, additionalData: MAGIC }, key,
      data.slice(MAGIC.length + NONCE_BYTES));
    return new Uint8Array(plain);
  } catch {
    throw new WrongKey();
  }
}

export async function gunzip(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

export async function readData(key, bytes) {
  const json = new TextDecoder().decode(await gunzip(await openSealed(key, bytes)));
  return JSON.parse(json);
}
