// Client-side E2E chat crypto.
// The per-user key is derived from the employee ID and a salt using a secret
// that stays in this browser. The server holds only the encrypted private key
// and ciphertext, so it cannot read conversations.

import { apiFetch } from "@/lib/api";

const SECRET_KEY = "crm-chat-secret";
const INFO = new TextEncoder().encode("clarity-crm-chat-user-v1");

export type ChatKeyResponse = {
  user_id: number;
  key_version: number;
  public_key: string;
  encrypted_private_key?: string | null;
  private_iv?: string | null;
  salt?: string | null;
};

export type WrappedKey = { user_id: number; encrypted_key: string };
export type ChatContact = {
  id: number;
  full_name: string;
  employee_id: string | null;
  role: string;
  role_label: string | null;
  has_chat_key: boolean;
};
export type ConversationSummary = {
  id: number;
  type: string;
  name: string | null;
  member_ids: number[];
  member_names: string[];
  last_message_at: string | null;
  message_count: number;
  unread_count: number;
};
export type MessageStatus = { user_id: number; status: "sent" | "delivered" | "read" | "failed"; updated_at: string };
export type EncryptedMessage = {
  id: number;
  conversation_id: number;
  sender_id: number;
  sender_name: string | null;
  kind: "text" | "file";
  ciphertext: string;
  iv: string;
  deleted_for_all: boolean;
  deleted_at: string | null;
  created_at: string;
  statuses: MessageStatus[];
};

export type FilePayload = { name: string; type: string; size: number; data: string };

export async function encryptFile(file: File, key: CryptoKey): Promise<{ ciphertext: string; iv: string }> {
  const data = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(new Error("Could not read the file"));
    reader.readAsDataURL(file);
  });
  return encryptText(JSON.stringify({ name: file.name, type: file.type, size: file.size, data } satisfies FilePayload), key);
}

export function parseFilePayload(text: string): FilePayload | null {
  try {
    const value = JSON.parse(text) as FilePayload;
    return value && typeof value.name === "string" && typeof value.data === "string" ? value : null;
  } catch {
    return null;
  }
}

function toBase64(bytes: Uint8Array): string {
  let binary = "";
  bytes.forEach((byte) => { binary += String.fromCharCode(byte); });
  return btoa(binary);
}

function fromBase64(value: string): Uint8Array<ArrayBuffer> {
  const binary = atob(value);
  const bytes = new Uint8Array(new ArrayBuffer(binary.length));
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes;
}

function getOrCreateSecret(): string {
  const existing = window.localStorage.getItem(SECRET_KEY);
  if (existing) return existing;
  const secret = toBase64(crypto.getRandomValues(new Uint8Array(32)));
  window.localStorage.setItem(SECRET_KEY, secret);
  return secret;
}

async function deriveUserKey(employeeId: string, salt: string): Promise<CryptoKey> {
  const secret = getOrCreateSecret();
  const material = new TextEncoder().encode(`${employeeId}:${secret}`);
  const base = await crypto.subtle.importKey("raw", material, "HKDF", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits(
    { name: "HKDF", hash: "SHA-256", salt: fromBase64(salt), info: INFO },
    base,
    256,
  );
  return crypto.subtle.importKey("raw", bits, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
}

export async function ensureChatKeys(employeeId: string): Promise<void> {
  try {
    await apiFetch<ChatKeyResponse>("/chat/keys/me");
    return;
  } catch {
    // First time on this device: create a key pair and register the public key.
  }
  await registerChatKeys(employeeId);
}

export async function registerChatKeys(employeeId: string): Promise<void> {
  const salt = toBase64(crypto.getRandomValues(new Uint8Array(16)));
  const userKey = await deriveUserKey(employeeId, salt);
  const pair = await crypto.subtle.generateKey(
    { name: "RSA-OAEP", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" },
    true,
    ["encrypt", "decrypt"],
  );
  const publicKey = toBase64(new Uint8Array(await crypto.subtle.exportKey("spki", pair.publicKey)));
  const privateRaw = await crypto.subtle.exportKey("pkcs8", pair.privateKey);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encryptedPrivateKey = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, userKey, privateRaw);
  await apiFetch<ChatKeyResponse>("/chat/keys", {
    method: "POST",
    body: JSON.stringify({
      public_key: publicKey,
      encrypted_private_key: toBase64(new Uint8Array(encryptedPrivateKey)),
      private_iv: toBase64(iv),
      salt,
    }),
  });
}

export type ChatKeyBackup = {
  wrapped_secret: string;
  salt: string;
  iv: string;
  kdf_iterations: number;
};

const BACKUP_ITERATIONS = 600_000;

async function deriveBackupKey(passphrase: string, salt: Uint8Array<ArrayBuffer>, iterations: number): Promise<CryptoKey> {
  const material = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(passphrase),
    "PBKDF2",
    false,
    ["deriveKey"],
  );
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", salt, iterations, hash: "SHA-256" },
    material,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}

export async function createChatKeyBackup(passphrase: string): Promise<ChatKeyBackup> {
  const secret = window.localStorage.getItem(SECRET_KEY);
  if (!secret) {
    throw new Error("This browser has no chat key to back up.");
  }
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await deriveBackupKey(passphrase, salt, BACKUP_ITERATIONS);
  const wrapped = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    key,
    new TextEncoder().encode(secret),
  );
  return {
    wrapped_secret: toBase64(new Uint8Array(wrapped)),
    salt: toBase64(salt),
    iv: toBase64(iv),
    kdf_iterations: BACKUP_ITERATIONS,
  };
}

export async function restoreChatKeyBackup(backup: ChatKeyBackup, passphrase: string): Promise<void> {
  const key = await deriveBackupKey(passphrase, fromBase64(backup.salt), backup.kdf_iterations);
  let plain: ArrayBuffer;
  try {
    plain = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: fromBase64(backup.iv) },
      key,
      fromBase64(backup.wrapped_secret),
    );
  } catch {
    throw new Error("That backup passphrase is not correct.");
  }
  const secret = new TextDecoder().decode(plain);
  if (!/^[A-Za-z0-9+/=]+$/.test(secret)) {
    throw new Error("The saved backup could not be restored.");
  }
  window.localStorage.setItem(SECRET_KEY, secret);
}

export async function loadPrivateKey(employeeId: string): Promise<CryptoKey> {
  const record = await apiFetch<ChatKeyResponse>("/chat/keys/me");
  if (!record.salt || !record.private_iv || !record.encrypted_private_key) {
    throw new Error("Chat key setup is incomplete");
  }
  const userKey = await deriveUserKey(employeeId, record.salt);
  const plain = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: fromBase64(record.private_iv) },
    userKey,
    fromBase64(record.encrypted_private_key),
  );
  return crypto.subtle.importKey("pkcs8", plain, { name: "RSA-OAEP", hash: "SHA-256" }, true, ["decrypt"]);
}

export async function newConversationKey(): Promise<CryptoKey> {
  return crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt", "decrypt"]);
}

export async function wrapConversationKey(key: CryptoKey, publicKey: string): Promise<string> {
  const imported = await crypto.subtle.importKey(
    "spki",
    fromBase64(publicKey),
    { name: "RSA-OAEP", hash: "SHA-256" },
    false,
    ["encrypt"],
  );
  const raw = await crypto.subtle.exportKey("raw", key);
  return toBase64(new Uint8Array(await crypto.subtle.encrypt({ name: "RSA-OAEP" }, imported, raw)));
}

export async function unwrapConversationKey(encrypted: string, privateKey: CryptoKey): Promise<CryptoKey> {
  const raw = await crypto.subtle.decrypt({ name: "RSA-OAEP" }, privateKey, fromBase64(encrypted));
  return crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
}

export async function encryptText(text: string, key: CryptoKey): Promise<{ ciphertext: string; iv: string }> {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encrypted = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, new TextEncoder().encode(text));
  return { ciphertext: toBase64(new Uint8Array(encrypted)), iv: toBase64(iv) };
}

export async function decryptText(ciphertext: string, iv: string, key: CryptoKey): Promise<string> {
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: fromBase64(iv) }, key, fromBase64(ciphertext));
  return new TextDecoder().decode(plain);
}
