"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { apiBase, apiFetch, authToken, formatDate, initials } from "@/lib/api";
import {
  ChatContact,
  ConversationSummary,
  EncryptedMessage,
  ensureChatKeys,
  decryptText,
  encryptText,
  loadPrivateKey,
  newConversationKey,
  unwrapConversationKey,
  wrapConversationKey,
} from "@/lib/chat-crypto";

type Profile = { id: number; full_name: string; employee_id: string | null; role: string; role_label?: string | null };
type DecryptedMessage = EncryptedMessage & { text: string; failed?: boolean };

export default function ChatPage() {
  const [me, setMe] = useState<Profile | null>(null);
  const [contacts, setContacts] = useState<ChatContact[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<DecryptedMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [contactId, setContactId] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("Preparing secure chat…");
  const privateKeyRef = useRef<CryptoKey | null>(null);
  const conversationKeyRef = useRef<CryptoKey | null>(null);
  const socketRef = useRef<WebSocket | null>(null);

  const loadConversations = useCallback(async () => {
    const items = await apiFetch<ConversationSummary[]>("/chat/conversations");
    setConversations(items);
    return items;
  }, []);

  useEffect(() => {
    let disposed = false;
    async function boot() {
      if (!authToken()) {
        setMessage("Sign in from the top-right corner to use internal chat.");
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
        if (conversationList.length > 0) {
          setActiveId(conversationList[0].id);
        }
        setMessage("");
      } catch (reason) {
        if (!disposed) setMessage(reason instanceof Error ? reason.message : "Could not open secure chat.");
      }
    }
    void boot();
    return () => { disposed = true; };
  }, [loadConversations]);

  const openConversation = useCallback(async (conversationId: number) => {
    setError("");
    setActiveId(conversationId);
    try {
      const wrapped = await apiFetch<{ encrypted_key: string; key_version: number }>(
        `/chat/conversations/${conversationId}/keys/me`,
      );
      if (!privateKeyRef.current) throw new Error("Your chat key is not ready on this device.");
      const key = await unwrapConversationKey(wrapped.encrypted_key, privateKeyRef.current);
      conversationKeyRef.current = key;
      const result = await apiFetch<{ items: EncryptedMessage[] }>(`/chat/conversations/${conversationId}/messages?limit=100`);
      const decrypted = await Promise.all(result.items.map(async (item) => {
        try {
          return { ...item, text: await decryptText(item.ciphertext, item.iv, key) };
        } catch {
          return { ...item, text: "[Unable to decrypt on this device]", failed: true };
        }
      }));
      setMessages(decrypted);
      await apiFetch(`/chat/conversations/${conversationId}/read`, { method: "POST" });
      await loadConversations();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not open this conversation.");
    }
  }, [loadConversations]);

  useEffect(() => {
    if (activeId === null || !me) return;
    const timer = window.setTimeout(() => void openConversation(activeId), 0);
    return () => window.clearTimeout(timer);
  }, [activeId, me, openConversation]);

  useEffect(() => {
    if (!me || !authToken()) return;
    const wsBase = apiBase.replace(/^http/, "ws");
    const socket = new WebSocket(`${wsBase}/ws/chat?token=${encodeURIComponent(authToken() ?? "")}`);
    socketRef.current = socket;
    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as { type: string; conversation_id: number };
        if (payload.type === "chat.message" && payload.conversation_id === activeId && conversationKeyRef.current) {
          void openConversation(activeId);
        }
        void loadConversations();
      } catch {
        // Ignore malformed socket frames.
      }
    };
    return () => {
      socket.close();
      socketRef.current = null;
    };
  }, [me, activeId, openConversation, loadConversations]);

  async function startConversation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!me || !contactId) return;
    const recipient = contacts.find((contact) => contact.id === Number(contactId));
    if (!recipient?.has_chat_key) {
      setError("That person has not set up secure chat yet. Ask them to open Internal chat once.");
      return;
    }
    try {
      const [myKey, theirKey] = await Promise.all([
        apiFetch<{ public_key: string }>(`/chat/keys/${me.id}`),
        apiFetch<{ public_key: string }>(`/chat/keys/${recipient.id}`),
      ]);
      const conversationKey = await newConversationKey();
      const conversation = await apiFetch<ConversationSummary>("/chat/conversations", {
        method: "POST",
        body: JSON.stringify({
          member_id: recipient.id,
          wrapped_keys: [
            { user_id: me.id, encrypted_key: await wrapConversationKey(conversationKey, myKey.public_key) },
            { user_id: recipient.id, encrypted_key: await wrapConversationKey(conversationKey, theirKey.public_key) },
          ],
        }),
      });
      conversationKeyRef.current = conversationKey;
      await loadConversations();
      setContactId("");
      setActiveId(conversation.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start the conversation.");
    }
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (activeId === null || !conversationKeyRef.current || !draft.trim()) return;
    try {
      const payload = await encryptText(draft.trim(), conversationKeyRef.current);
      await apiFetch(`/chat/conversations/${activeId}/messages`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setDraft("");
      void openConversation(activeId);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not send the message.");
    }
  }

  const active = conversations.find((conversation) => conversation.id === activeId) ?? null;
  const activeName = active?.member_names.filter((name, index) => active.member_ids[index] !== me?.id).join(", ") ?? "Conversation";

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6">
        <p className="text-sm font-medium text-indigo-600">Internal communication</p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight">Secure chat</h1>
        <p className="mt-2 text-sm text-slate-500">End-to-end encrypted. Only participants can read messages; IT only sees access logs.</p>
      </header>

      {message && <p className="mb-5 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">{message}</p>}
      {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

      {me && !message && (
        <div className="grid gap-5 lg:grid-cols-[320px_1fr]">
          <aside className="space-y-5">
            <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="font-semibold">New conversation</h2>
              <form onSubmit={startConversation} className="mt-3 space-y-2">
                <label className="field-label">Choose a colleague
                  <select value={contactId} onChange={(event) => setContactId(event.target.value)} className="input bg-white">
                    <option value="">Choose a colleague…</option>
                    {contacts.map((contact) => (
                      <option key={contact.id} value={contact.id} disabled={!contact.has_chat_key}>
                        {contact.full_name} · {contact.role_label ?? contact.role}{contact.has_chat_key ? "" : " (key not ready)"}
                      </option>
                    ))}
                  </select>
                </label>
                <button className="primary-button w-full" disabled={!contactId}>Start secure chat</button>
              </form>
            </section>

            <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
              <h2 className="border-b border-slate-100 p-4 font-semibold">Conversations</h2>
              <div className="divide-y divide-slate-100">
                {conversations.map((conversation) => {
                  const otherName = conversation.member_names.filter((_, index) => conversation.member_ids[index] !== me.id).join(", ");
                  return (
                    <button
                      key={conversation.id}
                      onClick={() => setActiveId(conversation.id)}
                      className={`flex w-full items-center justify-between px-4 py-3 text-left ${activeId === conversation.id ? "bg-indigo-50" : "hover:bg-slate-50"}`}
                    >
                      <span className="flex items-center gap-3">
                        <span className="grid h-8 w-8 place-items-center rounded-full bg-slate-100 text-xs font-bold text-slate-600">{initials(otherName)}</span>
                        <span className="text-sm font-medium">{otherName}</span>
                      </span>
                      {conversation.unread_count > 0 && <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-bold text-white">{conversation.unread_count}</span>}
                    </button>
                  );
                })}
                {conversations.length === 0 && <p className="p-5 text-sm text-slate-500">No conversations yet.</p>}
              </div>
            </section>
          </aside>

          <section className="flex min-h-[540px] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
            <div className="border-b border-slate-100 p-4">
              <h2 className="font-semibold">{activeName || "Select a conversation"}</h2>
              <p className="mt-1 text-xs text-slate-500">Messages are encrypted on this device before they are sent.</p>
            </div>
            <div className="flex-1 space-y-3 overflow-y-auto bg-slate-50/60 p-4">
              {messages.map((item) => {
                const mine = item.sender_id === me.id;
                return (
                  <div key={item.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
                    <div className={`max-w-[75%] rounded-2xl px-4 py-2 text-sm ${mine ? "bg-indigo-600 text-white" : "bg-white text-slate-700 shadow-sm"}`}>
                      <p className="whitespace-pre-wrap break-words">{item.text}</p>
                      <p className={`mt-1 text-[10px] ${mine ? "text-indigo-200" : "text-slate-400"}`}>{formatDate(item.created_at, true)}</p>
                    </div>
                  </div>
                );
              })}
              {activeId !== null && messages.length === 0 && <p className="py-10 text-center text-sm text-slate-500">No messages yet. Say hello.</p>}
            </div>
            {activeId !== null && (
              <form onSubmit={send} className="flex gap-2 border-t border-slate-100 p-3">
                <label className="field-label flex-1">Message
                  <input value={draft} onChange={(event) => setDraft(event.target.value)} className="input" placeholder="Type an encrypted message…" />
                </label>
                <button className="primary-button" disabled={!draft.trim()}>Send</button>
              </form>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
