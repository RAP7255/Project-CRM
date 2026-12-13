"use client";

/* eslint-disable @next/next/no-img-element -- chat images are in-memory data URLs, not optimisable assets */

import { ChangeEvent, FormEvent, type MouseEvent as ReactMouseEvent, useCallback, useEffect, useRef, useState } from "react";

import { apiBase, apiFetch, authToken, initials } from "@/lib/api";
import {
  ChatContact,
  ChatKeyBackup,
  ConversationSummary,
  EncryptedMessage,
  createChatKeyBackup,
  ensureChatKeys,
  decryptText,
  encryptFile,
  encryptText,
  loadPrivateKey,
  newConversationKey,
  parseFilePayload,
  restoreChatKeyBackup,
  unwrapConversationKey,
  wrapConversationKey,
} from "@/lib/chat-crypto";
import Icon from "@/components/ui/icons";

type Profile = { id: number; full_name: string; employee_id: string | null; role: string; role_label?: string | null };
type DecryptedMessage = EncryptedMessage & { text: string; failed?: boolean };
type MenuState = { messageId: number; x: number; y: number } | null;

const STATUS_LABEL: Record<string, string> = {
  sent: "Sent",
  delivered: "Delivered",
  read: "Read",
  failed: "Failed",
};

function shortTime(value: string) {
  return new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function longTime(value: string) {
  return new Date(value).toLocaleString([], {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function outgoingStatus(message: DecryptedMessage, meId: number) {
  if (message.failed) return "failed";
  const relevant = message.statuses.filter((entry) => entry.user_id !== meId);
  if (relevant.some((entry) => entry.status === "read")) return "read";
  if (relevant.some((entry) => entry.status === "delivered")) return "delivered";
  if (relevant.some((entry) => entry.status === "failed")) return "failed";
  return "sent";
}

function ticker(message: DecryptedMessage, meId: number) {
  if (message.deleted_for_all) return shortTime(message.created_at);
  if (message.sender_id !== meId) return shortTime(message.created_at);
  const state = outgoingStatus(message, meId);
  const stamp =
    message.statuses.find((entry) => entry.user_id !== meId && entry.status === state)?.updated_at ??
    message.created_at;
  return shortTime(stamp);
}

function PaperclipIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d="M21.44 11.05 12.25 20.24a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.82-2.83l8.49-8.48" />
    </svg>
  );
}

function CheckIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d="m5 12 5 5L20 7" />
    </svg>
  );
}

function DoubleCheckIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d="m1 12 5 5L16 7" />
      <path d="m9 15 2 2L21 7" />
    </svg>
  );
}

function InfoIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5" />
      <path d="M12 8h.01" />
    </svg>
  );
}

function MoreIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" className={className} aria-hidden>
      <circle cx="5" cy="12" r="1.7" />
      <circle cx="12" cy="12" r="1.7" />
      <circle cx="19" cy="12" r="1.7" />
    </svg>
  );
}

function CloseIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d="M18 6 6 18" />
      <path d="m6 6 12 12" />
    </svg>
  );
}

function SendIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d="m22 2-7 20-4-9-9-4Z" />
      <path d="M22 2 11 13" />
    </svg>
  );
}

function DownloadIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <path d="M7 10l5 5 5-5" />
      <path d="M12 15V3" />
    </svg>
  );
}

function StatusMark({ status, className = "" }: { status: string; className?: string }) {
  if (status === "failed") return <span className={`text-sm font-bold leading-none text-rose-400 ${className}`}>!</span>;
  if (status === "read") return <DoubleCheckIcon className={`h-3.5 w-3.5 text-sky-400 ${className}`} />;
  if (status === "delivered") return <DoubleCheckIcon className={`h-3.5 w-3.5 ${className}`} />;
  return <CheckIcon className={`h-3.5 w-3.5 ${className}`} />;
}

export default function ChatPage() {
  const [me, setMe] = useState<Profile | null>(null);
  const [contacts, setContacts] = useState<ChatContact[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<DecryptedMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [mobileListOpen, setMobileListOpen] = useState(false);
  const [chatMode, setChatMode] = useState<"direct" | "group">("direct");
  const [groupName, setGroupName] = useState("");
  const [contactId, setContactId] = useState("");
  const [memberIds, setMemberIds] = useState<number[]>([]);
  const [menu, setMenu] = useState<MenuState>(null);
  const [infoId, setInfoId] = useState<number | null>(null);
  const [sending, setSending] = useState(false);
  const [keyMismatch, setKeyMismatch] = useState(false);
  const [keyUnlocked, setKeyUnlocked] = useState(false);
  const [keyDialog, setKeyDialog] = useState<"backup" | "restore" | null>(null);
  const [hasBackup, setHasBackup] = useState(false);
  const [keyBusy, setKeyBusy] = useState(false);
  const [keyError, setKeyError] = useState("");
  const [keySaved, setKeySaved] = useState("");
  const [confirmDeleteBackup, setConfirmDeleteBackup] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const privateKeyRef = useRef<CryptoKey | null>(null);
  const conversationKeyRef = useRef<CryptoKey | null>(null);
  const activeIdRef = useRef<number | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = useCallback(async () => {
    const items = await apiFetch<ConversationSummary[]>("/chat/conversations");
    setConversations(items);
    return items;
  }, []);

  useEffect(() => {
    activeIdRef.current = activeId;
  }, [activeId]);

  useEffect(() => {
    let disposed = false;
    async function boot() {
      if (!authToken()) {
        setLoading(false);
        return;
      }
      try {
        const profile = await apiFetch<Profile>("/auth/me");
        if (disposed) return;
        setMe(profile);
        await ensureChatKeys(profile.employee_id ?? "");
        if (disposed) return;
        try {
          privateKeyRef.current = await loadPrivateKey(profile.employee_id ?? "");
          setKeyUnlocked(true);
        } catch {
          privateKeyRef.current = null;
          setKeyUnlocked(false);
          setKeyMismatch(true);
        }
        const [contactList, conversationList] = await Promise.all([
          apiFetch<ChatContact[]>("/chat/contacts"),
          loadConversations(),
        ]);
        if (disposed) return;
        setContacts(contactList);
        const requested = Number(new URLSearchParams(window.location.search).get("conversation"));
        const target = conversationList.find((item) => item.id === requested) ?? conversationList[0];
        if (target) setActiveId(target.id);
      } catch (reason) {
        if (!disposed) {
          setError(
            reason instanceof Error
              ? `${reason.message} Reload once in this browser to finish setting up chat.`
              : "Could not open chat.",
          );
        }
      } finally {
        if (!disposed) setLoading(false);
      }
    }
    void boot();
    return () => {
      disposed = true;
    };
  }, [loadConversations]);

  const openConversation = useCallback(
    async (conversationId: number) => {
      setError("");
      setActiveId(conversationId);
      try {
        const wrapped = await apiFetch<{ encrypted_key: string; key_version: number }>(
          `/chat/conversations/${conversationId}/keys/me`,
        );
        if (!privateKeyRef.current) return;
        const key = await unwrapConversationKey(wrapped.encrypted_key, privateKeyRef.current);
        conversationKeyRef.current = key;
        const result = await apiFetch<{ items: EncryptedMessage[] }>(`/chat/conversations/${conversationId}/messages?limit=150`);
        await apiFetch(`/chat/conversations/${conversationId}/read`, { method: "POST" });
        const decrypted: DecryptedMessage[] = await Promise.all(
          result.items.map(async (item): Promise<DecryptedMessage> => {
            if (item.deleted_for_all) return { ...item, text: "", failed: false };
            try {
              return { ...item, text: await decryptText(item.ciphertext, item.iv, key), failed: false };
            } catch {
              return { ...item, text: "", failed: true };
            }
          }),
        );
        setMessages(decrypted);
        await loadConversations();
        window.setTimeout(() => scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight }), 0);
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : "Could not open this conversation.");
      }
    },
    [loadConversations],
  );

  useEffect(() => {
    if (activeId === null || !me) return;
    const timer = window.setTimeout(() => void openConversation(activeId), 0);
    return () => window.clearTimeout(timer);
  }, [activeId, me, openConversation]);

  useEffect(() => {
    if (!me || !authToken()) return;
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    let disposed = false;
    const connect = () => {
      const wsBase = apiBase.replace(/^http/, "ws");
      // A browser cannot set an Authorization header on a WebSocket, so the
      // token travels as a subprotocol instead of a URL query string (queries
      // end up in proxy and server access logs).
      const token = authToken() ?? "";
      socket = new WebSocket(`${wsBase}/ws/chat`, ["crm.v1", `bearer.${token}`]);
      socket.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data) as { type: string; conversation_id: number; actor_id?: number };
          if (payload.actor_id === me.id) return;
          const current = activeIdRef.current;
          if (current !== null && payload.conversation_id === current) void openConversation(current);
          void loadConversations();
        } catch {
          // Ignore malformed frames.
        }
      };
      socket.onclose = () => {
        if (!disposed) retry = window.setTimeout(connect, 3000);
      };
    };
    connect();
    return () => {
      disposed = true;
      if (retry) window.clearTimeout(retry);
      socket?.close();
    };
  }, [me, openConversation, loadConversations]);

  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenu(null);
    };
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", escape);
    window.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", escape);
      window.removeEventListener("scroll", close, true);
    };
  }, [menu]);

  useEffect(() => {
    if (infoId === null) return;
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setInfoId(null);
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [infoId]);

  function openMenuAt(event: ReactMouseEvent<HTMLElement>, messageId: number) {
    event.preventDefault();
    event.stopPropagation();
    const rect = event.currentTarget.getBoundingClientRect();
    const x = event.clientX || rect.left;
    const y = event.clientY || rect.bottom;
    setMenu({
      messageId,
      x: Math.max(8, Math.min(x, window.innerWidth - 208)),
      y: Math.max(8, Math.min(y, window.innerHeight - 176)),
    });
  }

  async function startConversation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!me) return;
    const selected = chatMode === "group" ? memberIds : contactId ? [Number(contactId)] : [];
    const participants = contacts.filter((contact) => selected.includes(contact.id));
    if (participants.length === 0 || participants.some((contact) => !contact.has_chat_key)) {
      setError("Select people who have opened chat at least once.");
      return;
    }
    if (chatMode === "group" && !groupName.trim()) {
      setError("Enter a group name.");
      return;
    }
    try {
      const userIds = [me.id, ...participants.map((contact) => contact.id)];
      const keyRecords = await Promise.all(userIds.map((id) => apiFetch<{ public_key: string }>(`/chat/keys/${id}`)));
      const conversationKey = await newConversationKey();
      const wrapped = await Promise.all(
        userIds.map(async (id, index) => ({
          user_id: id,
          encrypted_key: await wrapConversationKey(conversationKey, keyRecords[index].public_key),
        })),
      );
      const conversation = await apiFetch<ConversationSummary>("/chat/conversations", {
        method: "POST",
        body: JSON.stringify(
          chatMode === "group"
            ? { member_ids: participants.map((contact) => contact.id), name: groupName.trim(), wrapped_keys: wrapped }
            : { member_id: participants[0].id, wrapped_keys: wrapped },
        ),
      });
      const stored = await apiFetch<{ encrypted_key: string }>(`/chat/conversations/${conversation.id}/keys/me`);
      if (!privateKeyRef.current) throw new Error("Chat keys are not ready on this browser.");
      conversationKeyRef.current = await unwrapConversationKey(stored.encrypted_key, privateKeyRef.current);
      setShowNew(false);
      setContactId("");
      setMemberIds([]);
      setGroupName("");
      await loadConversations();
      setActiveId(conversation.id);
      setMobileListOpen(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start the conversation.");
    }
  }

  async function publish(payload: { ciphertext: string; iv: string; kind: "text" | "file" }) {
    if (activeId === null) return;
    setSending(true);
    try {
      await apiFetch(`/chat/conversations/${activeId}/messages`, { method: "POST", body: JSON.stringify(payload) });
      await openConversation(activeId);
    } finally {
      setSending(false);
    }
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!draft.trim() || !conversationKeyRef.current || sending) return;
    try {
      await publish({ ...(await encryptText(draft.trim(), conversationKeyRef.current)), kind: "text" });
      setDraft("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not send the message.");
    }
  }

  async function attach(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    setError("");
    if (!file || !conversationKeyRef.current) return;
    if (file.size > 8 * 1024 * 1024) {
      setError("Files must be under 8 MB.");
      return;
    }
    try {
      await publish({ ...(await encryptFile(file, conversationKeyRef.current)), kind: "file" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not attach the file.");
    }
  }

  async function remove(messageId: number, scope: "me" | "everyone") {
    if (activeId === null) return;
    setMenu(null);
    const previous = messages;
    if (scope === "me") {
      setMessages((current) => current.filter((item) => item.id !== messageId));
    } else {
      setMessages((current) =>
        current.map((item) =>
          item.id === messageId ? { ...item, deleted_for_all: true, text: "", ciphertext: "", iv: "" } : item,
        ),
      );
    }
    try {
      await apiFetch(`/chat/conversations/${activeId}/messages/${messageId}?scope=${scope}`, { method: "DELETE" });
      void loadConversations();
    } catch (reason) {
      setMessages(previous);
      setError(reason instanceof Error ? reason.message : "Could not delete the message.");
    }
  }

  function downloadFile(message: DecryptedMessage) {
    const payload = parseFilePayload(message.text);
    if (!payload) return;
    const link = document.createElement("a");
    link.href = `data:${payload.type || "application/octet-stream"};base64,${payload.data}`;
    link.download = payload.name;
    link.click();
  }

  function renderBody(message: DecryptedMessage, mine: boolean) {
    if (message.deleted_for_all) {
      return <p className={`text-sm italic ${mine ? "text-indigo-200" : "text-slate-400"}`}>This message was deleted</p>;
    }
    if (message.failed) {
      return <p className={`text-sm italic ${mine ? "text-indigo-200" : "text-slate-400"}`}>Message unavailable</p>;
    }
    if (message.kind === "file") {
      const payload = parseFilePayload(message.text);
      if (!payload) return <p className="text-sm">Attachment unavailable</p>;
      const image = payload.type.startsWith("image/");
      return (
        <button type="button" onClick={() => downloadFile(message)} className="block w-full text-left" title={`Download ${payload.name}`}>
          {image && (
            <img
              src={`data:${payload.type};base64,${payload.data}`}
              alt={payload.name}
              className="mb-2 max-h-64 max-w-full rounded-lg object-cover"
            />
          )}
          <span
            className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${
              mine ? "bg-surface/15" : "border border-slate-200 bg-surface"
            }`}
          >
            <DownloadIcon className={`h-4 w-4 shrink-0 ${mine ? "text-indigo-100" : "text-indigo-500"}`} />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{payload.name}</span>
              <span className={`block text-[11px] ${mine ? "text-indigo-200" : "text-slate-400"}`}>
                {Math.max(1, Math.round(payload.size / 1024))} KB
              </span>
            </span>
          </span>
        </button>
      );
    }
    return <p className="whitespace-pre-wrap break-words text-sm">{message.text}</p>;
  }

  const active = conversations.find((conversation) => conversation.id === activeId) ?? null;
  const activeName =
    active?.name ||
    active?.member_names.filter((_, index) => active.member_ids[index] !== me?.id).join(", ") ||
    "Chat";
  const infoMessage = infoId === null ? null : messages.find((item) => item.id === infoId) ?? null;
  const menuMessage = menu === null ? null : messages.find((item) => item.id === menu.messageId) ?? null;

  function memberName(userId: number) {
    if (userId === me?.id) return me?.full_name ?? "You";
    const index = active?.member_ids.indexOf(userId) ?? -1;
    return (index >= 0 ? active?.member_names[index] : null) ?? `User #${userId}`;
  }

  async function openKeyDialog(mode: "backup" | "restore") {
    setKeyDialog(mode);
    setKeyError("");
    setKeySaved("");
    setConfirmDeleteBackup(false);
    try {
      await apiFetch<ChatKeyBackup>("/chat/key-backup");
      setHasBackup(true);
    } catch {
      setHasBackup(false);
    }
  }

  function closeKeyDialog() {
    if (keyBusy) return;
    setKeyDialog(null);
    setKeyError("");
    setKeySaved("");
    setConfirmDeleteBackup(false);
  }

  async function saveKeyBackup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setKeyError("");
    setKeySaved("");
    const form = new FormData(event.currentTarget);
    const passphrase = String(form.get("passphrase") ?? "");
    const confirmation = String(form.get("confirm_passphrase") ?? "");
    if (passphrase.length < 10) {
      setKeyError("Use a backup passphrase of at least 10 characters.");
      return;
    }
    if (passphrase !== confirmation) {
      setKeyError("The two passphrases do not match.");
      return;
    }
    setKeyBusy(true);
    try {
      const payload = await createChatKeyBackup(passphrase);
      await apiFetch<ChatKeyBackup>("/chat/key-backup", { method: "PUT", body: JSON.stringify(payload) });
      setHasBackup(true);
      setKeySaved("Backup saved. Store this passphrase safely — it cannot be recovered.");
    } catch (reason) {
      setKeyError(reason instanceof Error ? reason.message : "Could not save the backup.");
    } finally {
      setKeyBusy(false);
    }
  }

  async function restoreKey(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setKeyError("");
    setKeySaved("");
    if (!hasBackup) {
      setKeyError("No saved backup was found for this account.");
      return;
    }
    const form = new FormData(event.currentTarget);
    const passphrase = String(form.get("passphrase") ?? "");
    if (!passphrase) {
      setKeyError("Enter the backup passphrase you saved.");
      return;
    }
    setKeyBusy(true);
    try {
      const backup = await apiFetch<ChatKeyBackup>("/chat/key-backup");
      await restoreChatKeyBackup(backup, passphrase);
      setKeySaved("Chat key restored. Reloading your conversations…");
      window.setTimeout(() => window.location.reload(), 600);
    } catch (reason) {
      setKeyError(reason instanceof Error ? reason.message : "Could not restore the chat key.");
    } finally {
      setKeyBusy(false);
    }
  }

  async function deleteKeyBackup() {
    setKeyError("");
    setKeySaved("");
    setKeyBusy(true);
    try {
      await apiFetch("/chat/key-backup", { method: "DELETE" });
      setHasBackup(false);
      setConfirmDeleteBackup(false);
      setKeySaved("Saved backup deleted. This browser keeps its current chat key.");
    } catch (reason) {
      setKeyError(reason instanceof Error ? reason.message : "Could not delete the backup.");
    } finally {
      setKeyBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="p-5 md:p-8">
        <div className="h-[70vh] animate-pulse rounded-2xl bg-surface" />
      </div>
    );
  }

  return (
    <div className="p-4 md:p-6">
      {error && <p className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-sm text-rose-700">{error}</p>}
      {keyMismatch && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <p>
            This browser can’t unlock your chat key. Restore it with your backup passphrase, or open chat in the browser you
            used before.
          </p>
          <button type="button" onClick={() => void openKeyDialog("restore")} className="soft-button text-xs">
            Restore key
          </button>
        </div>
      )}
      <div className="relative grid h-[calc(100vh-9rem)] min-h-[560px] overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm md:grid-cols-[300px_1fr]">
        <button
          type="button"
          onClick={() => setMobileListOpen(true)}
          className="soft-button absolute left-3 top-3 z-30 inline-flex items-center gap-1.5 md:hidden"
          aria-label="Open conversations"
        >
          <Icon name="menu" className="h-4 w-4" /> Chats
        </button>
        <aside className={`${mobileListOpen ? "absolute inset-0 z-40 flex bg-surface" : "hidden"} flex-col border-r border-slate-200 md:static md:z-auto md:flex`}>
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="text-sm font-semibold">Chats</h2>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setMobileListOpen(false)}
                className="grid h-7 w-7 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 md:hidden"
                aria-label="Close conversations"
              >
                <Icon name="close" />
              </button>
              <button
                onClick={() => void openKeyDialog(keyUnlocked ? "backup" : "restore")}
                className="grid h-7 w-7 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"
                aria-label={keyUnlocked ? "Back up chat key" : "Restore chat key"}
                title={keyUnlocked ? "Back up chat key" : "Restore chat key"}
              >
                <Icon name="key" className="h-4 w-4" />
              </button>
              <button
                onClick={() => setShowNew((open) => !open)}
                className="grid h-7 w-7 place-items-center rounded-lg bg-indigo-50 text-lg leading-none text-indigo-600 hover:bg-indigo-100"
                aria-label="New conversation"
                title="New conversation"
              >
                +
              </button>
            </div>
          </div>
          {showNew && (
            <form onSubmit={startConversation} className="space-y-2 border-b border-slate-100 bg-slate-50 p-3">
              <div className="flex gap-1">
                <button
                  type="button"
                  onClick={() => setChatMode("direct")}
                  className={`flex-1 rounded-lg px-2 py-1 text-xs font-medium ${chatMode === "direct" ? "bg-indigo-600 text-white" : "bg-surface text-slate-600"}`}
                >
                  Person
                </button>
                <button
                  type="button"
                  onClick={() => setChatMode("group")}
                  className={`flex-1 rounded-lg px-2 py-1 text-xs font-medium ${chatMode === "group" ? "bg-indigo-600 text-white" : "bg-surface text-slate-600"}`}
                >
                  Group
                </button>
              </div>
              {chatMode === "group" ? (
                <>
                  <input
                    value={groupName}
                    onChange={(event) => setGroupName(event.target.value)}
                    className="input text-xs"
                    placeholder="Group name"
                    aria-label="Group name"
                  />
                  <div className="max-h-28 overflow-y-auto rounded-lg border border-slate-200 bg-surface p-2">
                    {contacts.map((contact) => (
                      <label key={contact.id} className="flex items-center gap-2 text-xs text-slate-600">
                        <input
                          type="checkbox"
                          disabled={!contact.has_chat_key}
                          checked={memberIds.includes(contact.id)}
                          onChange={(event) =>
                            setMemberIds((current) =>
                              event.target.checked ? [...current, contact.id] : current.filter((id) => id !== contact.id),
                            )
                          }
                        />
                        {contact.full_name}
                      </label>
                    ))}
                  </div>
                </>
              ) : (
                <select value={contactId} onChange={(event) => setContactId(event.target.value)} className="input text-xs" aria-label="Person">
                  <option value="">Select a person</option>
                  {contacts.map((contact) => (
                    <option key={contact.id} value={contact.id} disabled={!contact.has_chat_key}>
                      {contact.full_name}
                    </option>
                  ))}
                </select>
              )}
              <button className="primary-button w-full text-xs" disabled={chatMode === "direct" ? !contactId : !groupName.trim() || memberIds.length === 0}>
                Start
              </button>
            </form>
          )}
          <div className="flex-1 overflow-y-auto">
            {conversations.map((conversation) => {
              const name =
                conversation.name ||
                conversation.member_names.filter((_, index) => conversation.member_ids[index] !== me?.id).join(", ");
              return (
                <button
                  key={conversation.id}
                  onClick={() => {
                    setActiveId(conversation.id);
                    setMobileListOpen(false);
                  }}
                  className={`flex w-full items-center gap-3 px-4 py-3 text-left ${activeId === conversation.id ? "bg-indigo-50" : "hover:bg-slate-50"}`}
                >
                  <span
                    className={`grid h-9 w-9 shrink-0 place-items-center rounded-full text-xs font-semibold ${
                      conversation.type === "group" ? "bg-indigo-100 text-indigo-700" : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    {initials(name)}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{name}</span>
                    <span className="block truncate text-xs text-slate-400">
                      {conversation.last_message_at ? shortTime(conversation.last_message_at) : "No messages yet"}
                    </span>
                  </span>
                  {conversation.unread_count > 0 && (
                    <span className="grid h-5 min-w-5 place-items-center rounded-full bg-indigo-600 px-1 text-[10px] font-semibold text-white">
                      {conversation.unread_count}
                    </span>
                  )}
                </button>
              );
            })}
            {conversations.length === 0 && <p className="px-4 py-8 text-center text-xs text-slate-400">No conversations yet.</p>}
          </div>
        </aside>

        <section className="flex min-w-0 flex-col">
          <header className="flex items-center gap-3 border-b border-slate-100 px-5 py-3">
            <span className="grid h-9 w-9 place-items-center rounded-full bg-slate-100 text-xs font-semibold text-slate-600">
              {initials(activeName)}
            </span>
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold">{activeName}</h2>
              <p className="text-xs text-slate-400">
                {active?.type === "group" ? `${active.member_ids.length} members` : "Direct message"}
              </p>
            </div>
          </header>

          <div ref={scrollRef} className="flex-1 space-y-1 overflow-y-auto bg-slate-50/50 px-4 py-4 md:px-5">
            {messages.map((item) => {
              const mine = item.sender_id === me?.id;
              const status = mine ? outgoingStatus(item, me?.id ?? 0) : null;
              return (
                <div
                  key={item.id}
                  className={`group flex ${mine ? "justify-end" : "justify-start"}`}
                  onContextMenu={(event) => openMenuAt(event, item.id)}
                >
                  <div className={`flex max-w-[75%] flex-col ${mine ? "items-end" : "items-start"}`}>
                    {!mine && active?.type === "group" && (
                      <span className="mb-0.5 px-1 text-[11px] font-medium text-slate-500">{item.sender_name}</span>
                    )}
                    <div
                      className={`rounded-2xl px-3.5 py-2 ${
                        mine ? "rounded-br-md bg-indigo-600 text-white" : "rounded-bl-md bg-surface text-slate-700 shadow-sm"
                      }`}
                    >
                      {renderBody(item, mine)}
                    </div>
                    <div className={`mt-1 flex items-center gap-1.5 px-1 text-[11px] ${mine ? "text-slate-400" : "text-slate-400"}`}>
                      <span className="flex items-center gap-1">
                        {mine && status && <StatusMark status={status} className={status === "read" ? "" : "text-slate-400"} />}
                        {ticker(item, me?.id ?? 0)}
                      </span>
                      <button
                        type="button"
                        onClick={() => setInfoId(item.id)}
                        className="rounded p-0.5 text-slate-400 transition hover:bg-slate-200 hover:text-slate-700"
                        aria-label="Message info"
                        title="Message info"
                      >
                        <InfoIcon className="h-3.5 w-3.5" />
                      </button>
                      {!item.deleted_for_all && (
                        <button
                          type="button"
                          onClick={(event) => openMenuAt(event, item.id)}
                          className="rounded p-0.5 text-slate-400 transition hover:bg-slate-200 hover:text-slate-700"
                          aria-label="Message options"
                          title="Message options"
                        >
                          <MoreIcon className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
            {activeId !== null && messages.length === 0 && (
              <p className="py-16 text-center text-sm text-slate-400">No messages yet.</p>
            )}
          </div>

          {activeId !== null && (
            <form onSubmit={send} className="flex items-center gap-2 border-t border-slate-100 px-3 py-3 md:px-4">
              <input
                ref={fileRef}
                type="file"
                className="hidden"
                onChange={(event) => void attach(event)}
                aria-label="Attach a file"
              />
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                disabled={sending}
                className="grid h-10 w-10 shrink-0 place-items-center rounded-xl border border-slate-200 bg-surface text-slate-500 transition hover:border-indigo-200 hover:bg-indigo-50 hover:text-indigo-600 disabled:opacity-50"
                aria-label="Attach file or image"
                title="Attach file or image"
              >
                <PaperclipIcon className="h-5 w-5" />
              </button>
              <input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                className="input flex-1"
                placeholder="Write a message…"
                aria-label="Message"
              />
              <button
                className="primary-button flex items-center gap-2"
                disabled={!draft.trim() || sending}
                aria-label="Send message"
              >
                <SendIcon className="h-4 w-4" />
                <span className="hidden sm:inline">Send</span>
              </button>
            </form>
          )}
        </section>
      </div>

      {menu && menuMessage && (
        <div
          role="menu"
          style={{ left: menu.x, top: menu.y }}
          className="fixed z-50 w-48 overflow-hidden rounded-xl border border-slate-200 bg-surface py-1 text-sm shadow-xl"
          onPointerDown={(event) => event.stopPropagation()}
        >
          <button
            type="button"
            onClick={() => {
              setInfoId(menuMessage.id);
              setMenu(null);
            }}
            className="flex w-full items-center gap-2 px-3 py-2 text-left text-slate-700 hover:bg-slate-50"
          >
            <InfoIcon className="h-4 w-4 text-slate-400" />
            Message info
          </button>
          <button
            type="button"
            onClick={() => void remove(menuMessage.id, "me")}
            className="flex w-full items-center gap-2 px-3 py-2 text-left text-slate-700 hover:bg-slate-50"
          >
            <CloseIcon className="h-4 w-4 text-slate-400" />
            Delete for me
          </button>
          {menuMessage.sender_id === me?.id && !menuMessage.deleted_for_all && (
            <button
              type="button"
              onClick={() => void remove(menuMessage.id, "everyone")}
              className="flex w-full items-center gap-2 px-3 py-2 text-left text-rose-600 hover:bg-rose-50"
            >
              <CloseIcon className="h-4 w-4" />
              Delete for everyone
            </button>
          )}
        </div>
      )}

      {infoMessage && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/40 p-0 sm:items-center sm:p-4"
          onPointerDown={() => setInfoId(null)}
          role="dialog"
          aria-modal="true"
          aria-label="Message info"
        >
          <div
            className="max-h-[85vh] w-full overflow-y-auto rounded-t-2xl bg-surface p-5 shadow-2xl sm:max-w-md sm:rounded-2xl"
            onPointerDown={(event) => event.stopPropagation()}
          >
            <div className="mb-4 flex items-start justify-between">
              <div>
                <h3 className="text-base font-semibold text-slate-900">Message info</h3>
                <p className="text-xs text-slate-500">{longTime(infoMessage.created_at)}</p>
              </div>
              <button
                type="button"
                onClick={() => setInfoId(null)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                aria-label="Close message info"
              >
                <CloseIcon className="h-4 w-4" />
              </button>
            </div>

            <div className="mb-4 flex items-center gap-3 rounded-xl bg-slate-50 p-3">
              <span className="grid h-9 w-9 place-items-center rounded-full bg-indigo-100 text-xs font-semibold text-indigo-700">
                {initials(memberName(infoMessage.sender_id))}
              </span>
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-slate-800">{memberName(infoMessage.sender_id)}</p>
                <p className="text-xs text-slate-500">
                  {infoMessage.deleted_for_all ? "Message deleted" : infoMessage.failed ? "Could not decrypt on this device" : "Sent"}
                </p>
              </div>
            </div>

            {!infoMessage.deleted_for_all && (
              <>
                <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-400">Delivered to</p>
                <ul className="divide-y divide-slate-100">
                  {active?.member_ids
                    .filter((userId) => userId !== infoMessage.sender_id)
                    .map((userId) => {
                      const entry = infoMessage.statuses.find((status) => status.user_id === userId);
                      const state = entry?.status ?? "sent";
                      const shownAt = entry?.updated_at ?? infoMessage.created_at;
                      return (
                        <li key={userId} className="flex items-center gap-3 py-2.5">
                          <span className="grid h-8 w-8 place-items-center rounded-full bg-slate-100 text-[11px] font-semibold text-slate-600">
                            {initials(memberName(userId))}
                          </span>
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-sm text-slate-700">{memberName(userId)}</p>
                            <p className="text-[11px] text-slate-400">{longTime(shownAt)}</p>
                          </div>
                          <span
                            className={`flex items-center gap-1.5 text-xs font-medium ${
                              state === "read"
                                ? "text-sky-600"
                                : state === "failed"
                                  ? "text-rose-500"
                                  : "text-slate-500"
                            }`}
                          >
                            <StatusMark status={state} />
                            {STATUS_LABEL[state] ?? "Sent"}
                          </span>
                        </li>
                      );
                    })}
                </ul>
                {(active?.member_ids.filter((userId) => userId !== infoMessage.sender_id).length ?? 0) === 0 && (
                  <p className="py-4 text-center text-xs text-slate-400">No recipients.</p>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {keyDialog && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="chat-key-dialog-title"
          className="fixed inset-0 z-[80] grid place-items-center bg-slate-950/50 p-4"
        >
          <div className="w-full max-w-md rounded-2xl bg-surface p-6 shadow-2xl">
            <div className="mb-4 flex items-start justify-between gap-4">
              <div>
                <h2 id="chat-key-dialog-title" className="text-lg font-bold">
                  {keyDialog === "backup" ? "Back up chat key" : "Restore chat key"}
                </h2>
                <p className="mt-1 text-sm text-slate-500">
                  {keyDialog === "backup"
                    ? "Encrypt this browser’s chat key with a passphrase. The server stores only the encrypted copy."
                    : "Use the backup passphrase to unlock your encrypted conversations on this browser."}
                </p>
              </div>
              <button type="button" onClick={closeKeyDialog} className="text-xl text-slate-400" aria-label="Close dialog">
                ×
              </button>
            </div>

            {keyDialog === "backup" ? (
              <form onSubmit={saveKeyBackup} className="space-y-3">
                <label className="field-label">
                  Backup passphrase
                  <input name="passphrase" type="password" minLength={10} className="input" autoComplete="new-password" required />
                </label>
                <label className="field-label">
                  Confirm passphrase
                  <input name="confirm_passphrase" type="password" minLength={10} className="input" autoComplete="new-password" required />
                </label>
                <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
                  There is no password reset for chat. If you forget this passphrase, the saved backup cannot be opened.
                </p>
                {keyError && <p className="text-sm text-rose-600">{keyError}</p>}
                {keySaved && <p className="text-sm text-emerald-600">{keySaved}</p>}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <button type="submit" className="primary-button" disabled={keyBusy || !keyUnlocked}>
                    {keyBusy ? "Saving…" : hasBackup ? "Replace backup" : "Save backup"}
                  </button>
                  {hasBackup &&
                    (confirmDeleteBackup ? (
                      <span className="flex items-center gap-2 text-xs">
                        <button type="button" onClick={() => void deleteKeyBackup()} className="text-rose-600" disabled={keyBusy}>
                          Yes, delete
                        </button>
                        <button type="button" onClick={() => setConfirmDeleteBackup(false)} className="text-slate-500">
                          Cancel
                        </button>
                      </span>
                    ) : (
                      <button type="button" onClick={() => setConfirmDeleteBackup(true)} className="text-xs text-rose-600">
                        Delete saved backup
                      </button>
                    ))}
                </div>
              </form>
            ) : (
              <form onSubmit={restoreKey} className="space-y-3">
                <label className="field-label">
                  Backup passphrase
                  <input name="passphrase" type="password" className="input" autoComplete="current-password" required />
                </label>
                <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-500">
                  Restoring replaces the chat key stored in this browser. Conversations stay end-to-end encrypted.
                </p>
                {!hasBackup && (
                  <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">
                    No saved backup was found for this account.
                  </p>
                )}
                {keyError && <p className="text-sm text-rose-600">{keyError}</p>}
                {keySaved && <p className="text-sm text-emerald-600">{keySaved}</p>}
                <button type="submit" className="primary-button w-full" disabled={keyBusy || !hasBackup}>
                  {keyBusy ? "Restoring…" : "Restore key"}
                </button>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
