"use client";

/* eslint-disable @next/next/no-img-element -- chat images are in-memory data URLs, not optimisable assets */

import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { apiBase, apiFetch, authToken, initials } from "@/lib/api";
import {
  ChatContact,
  ConversationSummary,
  EncryptedMessage,
  ensureChatKeys,
  decryptText,
  encryptFile,
  encryptText,
  loadPrivateKey,
  newConversationKey,
  parseFilePayload,
  unwrapConversationKey,
  wrapConversationKey,
} from "@/lib/chat-crypto";

type Profile = { id: number; full_name: string; employee_id: string | null; role: string; role_label?: string | null };
type DecryptedMessage = EncryptedMessage & { text: string; failed?: boolean };

function shortTime(value: string) {
  return new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function ticker(message: DecryptedMessage, meId: number) {
  if (message.deleted_for_all) return "";
  if (message.sender_id !== meId) return shortTime(message.created_at);
  const relevant = message.statuses.filter((entry) => entry.user_id !== meId);
  const state = message.failed
    ? "failed"
    : relevant.some((entry) => entry.status === "read")
      ? "read"
      : relevant.some((entry) => entry.status === "delivered")
        ? "delivered"
        : "sent";
  const mark = state === "failed" ? "!" : state === "sent" ? "✓" : "✓✓";
  const stamp = relevant.find((entry) => entry.status === state)?.updated_at ?? message.created_at;
  return `${mark} ${shortTime(stamp)}`;
}

export default function ChatPage() {
  const [me, setMe] = useState<Profile | null>(null);
  const [contacts, setContacts] = useState<ChatContact[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<DecryptedMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [chatMode, setChatMode] = useState<"direct" | "group">("direct");
  const [groupName, setGroupName] = useState("");
  const [contactId, setContactId] = useState("");
  const [memberIds, setMemberIds] = useState<number[]>([]);
  const [menuId, setMenuId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const privateKeyRef = useRef<CryptoKey | null>(null);
  const conversationKeyRef = useRef<CryptoKey | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = useCallback(async () => {
    const items = await apiFetch<ConversationSummary[]>("/chat/conversations");
    setConversations(items);
    return items;
  }, []);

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
        privateKeyRef.current = await loadPrivateKey(profile.employee_id ?? "");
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
        if (!disposed) setError(reason instanceof Error ? reason.message : "Could not open chat.");
      } finally {
        if (!disposed) setLoading(false);
      }
    }
    void boot();
    return () => { disposed = true; };
  }, [loadConversations]);

  async function setStatus(conversationId: number, messageId: number, status: string, reason?: string) {
    try {
      await apiFetch(`/chat/conversations/${conversationId}/messages/${messageId}/status`, {
        method: "POST",
        body: JSON.stringify({ status, reason }),
      });
    } catch {
      // Best-effort ticker update.
    }
  }

  const openConversation = useCallback(async (conversationId: number) => {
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
      const decrypted: DecryptedMessage[] = await Promise.all(result.items.map(async (item): Promise<DecryptedMessage> => {
        if (item.deleted_for_all) return { ...item, text: "", failed: false };
        try {
          return { ...item, text: await decryptText(item.ciphertext, item.iv, key), failed: false };
        } catch {
          return { ...item, text: "", failed: true };
        }
      }));
      await apiFetch(`/chat/conversations/${conversationId}/read`, { method: "POST" });
      for (const item of decrypted) {
        if (item.failed) {
          await setStatus(conversationId, item.id, "failed", "Unable to decrypt");
          continue;
        }
        if (item.sender_id !== me?.id) await setStatus(conversationId, item.id, "read");
      }
      const refreshed = await apiFetch<{ items: EncryptedMessage[] }>(`/chat/conversations/${conversationId}/messages?limit=150`);
      setMessages(refreshed.items.map((item) => {
        const original = decrypted.find((entry) => entry.id === item.id);
        return { ...item, text: original?.text ?? "", failed: original?.failed };
      }));
      await loadConversations();
      window.setTimeout(() => scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight }), 0);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not open this conversation.");
    }
  }, [loadConversations, me?.id]);

  useEffect(() => {
    if (activeId === null || !me) return;
    const timer = window.setTimeout(() => void openConversation(activeId), 0);
    return () => window.clearTimeout(timer);
  }, [activeId, me, openConversation]);

  useEffect(() => {
    if (!me || !authToken()) return;
    const wsBase = apiBase.replace(/^http/, "ws");
    const socket = new WebSocket(`${wsBase}/ws/chat?token=${encodeURIComponent(authToken() ?? "")}`);
    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as { type: string; conversation_id: number };
        if (payload.conversation_id === activeId) void openConversation(activeId);
        void loadConversations();
      } catch {
        // Ignore malformed frames.
      }
    };
    return () => socket.close();
  }, [me, activeId, openConversation, loadConversations]);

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
      conversationKeyRef.current = conversationKey;
      setShowNew(false);
      setContactId("");
      setMemberIds([]);
      setGroupName("");
      await loadConversations();
      setActiveId(conversation.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start the conversation.");
    }
  }

  async function publish(payload: { ciphertext: string; iv: string; kind: "text" | "file" }) {
    if (activeId === null) return;
    await apiFetch(`/chat/conversations/${activeId}/messages`, { method: "POST", body: JSON.stringify(payload) });
    void openConversation(activeId);
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!draft.trim() || !conversationKeyRef.current) return;
    try {
      await publish({ ...await encryptText(draft.trim(), conversationKeyRef.current), kind: "text" });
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
      await publish({ ...await encryptFile(file, conversationKeyRef.current), kind: "file" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not attach the file.");
    }
  }

  async function remove(messageId: number, scope: "me" | "everyone") {
    if (activeId === null) return;
    setMenuId(null);
    try {
      await apiFetch(`/chat/conversations/${activeId}/messages/${messageId}?scope=${scope}`, { method: "DELETE" });
      void openConversation(activeId);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not delete the message.");
    }
  }

  async function downloadFile(message: DecryptedMessage) {
    const payload = parseFilePayload(message.text);
    if (!payload) return;
    const link = document.createElement("a");
    link.href = `data:${payload.type || "application/octet-stream"};base64,${payload.data}`;
    link.download = payload.name;
    link.click();
  }

  function renderBody(message: DecryptedMessage) {
    if (message.deleted_for_all) return <p className="text-sm italic text-slate-400">This message was deleted</p>;
    if (message.failed) return <p className="text-sm italic text-slate-400">Message unavailable</p>;
    if (message.kind === "file") {
      const payload = parseFilePayload(message.text);
      if (!payload) return <p className="text-sm">Attachment unavailable</p>;
      const image = payload.type.startsWith("image/");
      return (
        <button onClick={() => void downloadFile(message)} className="block w-full text-left">
          {image && <img src={`data:${payload.type};base64,${payload.data}`} alt={payload.name} className="mb-2 max-h-64 w-full rounded-lg object-cover" />}
          <span className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white/70 px-3 py-2 text-sm">
            <span aria-hidden className="text-indigo-500">⌁</span>
            <span className="truncate font-medium">{payload.name}</span>
            <span className="ml-auto text-xs text-slate-400">{Math.max(1, Math.round(payload.size / 1024))} KB</span>
          </span>
        </button>
      );
    }
    return <p className="whitespace-pre-wrap break-words text-sm">{message.text}</p>;
  }

  const active = conversations.find((conversation) => conversation.id === activeId) ?? null;
  const activeName = active?.name || active?.member_names.filter((_, index) => active.member_ids[index] !== me?.id).join(", ") || "Chat";

  if (loading) {
    return <div className="p-5 md:p-8"><div className="h-[70vh] animate-pulse rounded-2xl bg-white" /></div>;
  }

  return (
    <div className="p-4 md:p-6">
      {error && <p className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-sm text-rose-700">{error}</p>}
      <div className="grid h-[calc(100vh-9rem)] min-h-[560px] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm md:grid-cols-[300px_1fr]">
        <aside className="hidden flex-col border-r border-slate-200 md:flex">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="text-sm font-semibold">Chats</h2>
            <button onClick={() => setShowNew((open) => !open)} className="grid h-7 w-7 place-items-center rounded-lg bg-indigo-50 text-lg leading-none text-indigo-600" aria-label="New conversation">+</button>
          </div>
          {showNew && (
            <form onSubmit={startConversation} className="space-y-2 border-b border-slate-100 bg-slate-50 p-3">
              <div className="flex gap-1">
                <button type="button" onClick={() => setChatMode("direct")} className={`flex-1 rounded-lg px-2 py-1 text-xs font-medium ${chatMode === "direct" ? "bg-indigo-600 text-white" : "bg-white text-slate-600"}`}>Person</button>
                <button type="button" onClick={() => setChatMode("group")} className={`flex-1 rounded-lg px-2 py-1 text-xs font-medium ${chatMode === "group" ? "bg-indigo-600 text-white" : "bg-white text-slate-600"}`}>Group</button>
              </div>
              {chatMode === "group" ? (
                <>
                  <input value={groupName} onChange={(event) => setGroupName(event.target.value)} className="input text-xs" placeholder="Group name" aria-label="Group name" />
                  <div className="max-h-28 overflow-y-auto rounded-lg border border-slate-200 bg-white p-2">
                    {contacts.map((contact) => (
                      <label key={contact.id} className="flex items-center gap-2 text-xs text-slate-600">
                        <input type="checkbox" disabled={!contact.has_chat_key} checked={memberIds.includes(contact.id)} onChange={(event) => setMemberIds((current) => event.target.checked ? [...current, contact.id] : current.filter((id) => id !== contact.id))} />
                        {contact.full_name}
                      </label>
                    ))}
                  </div>
                </>
              ) : (
                <select value={contactId} onChange={(event) => setContactId(event.target.value)} className="input text-xs" aria-label="Person">
                  <option value="">Select a person</option>
                  {contacts.map((contact) => (
                    <option key={contact.id} value={contact.id} disabled={!contact.has_chat_key}>{contact.full_name}</option>
                  ))}
                </select>
              )}
              <button className="primary-button w-full text-xs" disabled={chatMode === "direct" ? !contactId : !groupName.trim() || memberIds.length === 0}>Start</button>
            </form>
          )}
          <div className="flex-1 overflow-y-auto">
            {conversations.map((conversation) => {
              const name = conversation.name || conversation.member_names.filter((_, index) => conversation.member_ids[index] !== me?.id).join(", ");
              return (
                <button
                  key={conversation.id}
                  onClick={() => setActiveId(conversation.id)}
                  className={`flex w-full items-center gap-3 px-4 py-3 text-left ${activeId === conversation.id ? "bg-indigo-50" : "hover:bg-slate-50"}`}
                >
                  <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-full text-xs font-semibold ${conversation.type === "group" ? "bg-indigo-100 text-indigo-700" : "bg-slate-100 text-slate-600"}`}>{initials(name)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{name}</span>
                    <span className="block truncate text-xs text-slate-400">{conversation.last_message_at ? shortTime(conversation.last_message_at) : "No messages yet"}</span>
                  </span>
                  {conversation.unread_count > 0 && <span className="grid h-5 min-w-5 place-items-center rounded-full bg-indigo-600 px-1 text-[10px] font-semibold text-white">{conversation.unread_count}</span>}
                </button>
              );
            })}
            {conversations.length === 0 && <p className="px-4 py-8 text-center text-xs text-slate-400">No conversations yet.</p>}
          </div>
        </aside>

        <section className="flex min-w-0 flex-col">
          <header className="flex items-center gap-3 border-b border-slate-100 px-5 py-3">
            <span className="grid h-9 w-9 place-items-center rounded-full bg-slate-100 text-xs font-semibold text-slate-600">{initials(activeName)}</span>
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold">{activeName}</h2>
              <p className="text-xs text-slate-400">{active?.type === "group" ? `${active.member_ids.length} members` : "Direct message"}</p>
            </div>
          </header>

          <div ref={scrollRef} className="flex-1 space-y-1 overflow-y-auto bg-slate-50/50 px-5 py-4">
            {messages.map((item) => {
              const mine = item.sender_id === me?.id;
              return (
                <div key={item.id} className={`group flex ${mine ? "justify-end" : "justify-start"}`} onMouseLeave={() => setMenuId(null)}>
                  <div className={`relative flex max-w-[70%] flex-col ${mine ? "items-end" : "items-start"}`}>
                    <div className={`rounded-2xl px-3.5 py-2 ${mine ? "rounded-br-md bg-indigo-600 text-white" : "rounded-bl-md bg-white text-slate-700 shadow-sm"}`}>
                      {renderBody(item)}
                    </div>
                    <div className="mt-0.5 flex items-center gap-2 px-1">
                      <span className="text-[10px] text-slate-400">{ticker(item, me?.id ?? 0)}</span>
                      {!item.deleted_for_all && (
                        <button onClick={() => setMenuId(menuId === item.id ? null : item.id)} className="text-xs text-slate-300 opacity-0 transition group-hover:opacity-100" aria-label="Message options">⋯</button>
                      )}
                    </div>
                    {menuId === item.id && (
                      <div className="absolute right-0 top-full z-20 mt-1 w-44 overflow-hidden rounded-lg border border-slate-200 bg-white py-1 text-xs shadow-lg">
                        <button onClick={() => void remove(item.id, "me")} className="block w-full px-3 py-1.5 text-left text-slate-600 hover:bg-slate-50">Delete for me</button>
                        {mine && <button onClick={() => void remove(item.id, "everyone")} className="block w-full px-3 py-1.5 text-left text-rose-600 hover:bg-slate-50">Delete for everyone</button>}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
            {activeId !== null && messages.length === 0 && <p className="py-16 text-center text-sm text-slate-400">No messages yet.</p>}
          </div>

          {activeId !== null && (
            <form onSubmit={send} className="flex items-center gap-2 border-t border-slate-100 px-4 py-3">
              <input ref={fileRef} type="file" className="hidden" onChange={(event) => void attach(event)} aria-label="Attach a file" />
              <button type="button" onClick={() => fileRef.current?.click()} className="grid h-9 w-9 place-items-center rounded-lg text-lg text-slate-400 hover:bg-slate-100" aria-label="Attach a file">⌁</button>
              <input value={draft} onChange={(event) => setDraft(event.target.value)} className="input flex-1" placeholder="Write a message…" aria-label="Message" />
              <button className="primary-button" disabled={!draft.trim()}>Send</button>
            </form>
          )}
        </section>
      </div>
    </div>
  );
}
