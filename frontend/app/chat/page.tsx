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

function statusTicker(message: DecryptedMessage, meId: number) {
  const relevant = message.statuses.filter((entry) =>
    message.sender_id === meId ? entry.user_id !== meId : entry.user_id === meId,
  );
  const status = message.failed
    ? "failed"
    : relevant.some((entry) => entry.status === "read")
      ? "read"
      : relevant.some((entry) => entry.status === "delivered")
        ? "delivered"
        : "sent";
  const stamp = relevant.find((entry) => entry.status === status)?.updated_at ?? message.created_at;
  const labels = { sent: "✓ Sent", delivered: "✓✓ Delivered", read: "✓✓ Read", failed: "! Failed" };
  const tones = {
    sent: mineTone(message, meId),
    delivered: "text-indigo-100",
    read: "text-emerald-200",
    failed: "text-rose-200",
  };
  return <span className={`text-[10px] ${tones[status]}`}>{labels[status]} · {formatDate(stamp, true)}</span>;
}

function mineTone(message: DecryptedMessage, meId: number) {
  return message.sender_id === meId ? "text-indigo-200" : "text-slate-400";
}

export default function ChatPage() {
  const [me, setMe] = useState<Profile | null>(null);
  const [contacts, setContacts] = useState<ChatContact[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<DecryptedMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [contactId, setContactId] = useState("");
  const [chatMode, setChatMode] = useState<"direct" | "group">("direct");
  const [groupName, setGroupName] = useState("");
  const [memberIds, setMemberIds] = useState<number[]>([]);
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
        const requested = Number(new URLSearchParams(window.location.search).get("conversation"));
        const target = conversationList.find((item) => item.id === requested) ?? conversationList[0];
        if (target) setActiveId(target.id);
        setMessage("");
      } catch (reason) {
        if (!disposed) setMessage(reason instanceof Error ? reason.message : "Could not open secure chat.");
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
      // Ticker updates are best-effort; the message itself is already stored.
    }
  }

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
      const decrypted: DecryptedMessage[] = await Promise.all(result.items.map(async (item): Promise<DecryptedMessage> => {
        try {
          return { ...item, text: await decryptText(item.ciphertext, item.iv, key), failed: false };
        } catch {
          return { ...item, text: "[Unable to decrypt on this device]", failed: true };
        }
      }));
      setMessages(decrypted);
      await apiFetch(`/chat/conversations/${conversationId}/read`, { method: "POST" });
      for (const item of decrypted) {
        if (item.sender_id === me?.id) continue;
        if (item.failed) {
          await setStatus(conversationId, item.id, "failed", "Unable to decrypt on this device");
          continue;
        }
        const mine = item.statuses.find((entry) => entry.user_id === me?.id)?.status;
        if (mine === "sent" || mine === undefined) {
          await setStatus(conversationId, item.id, "delivered");
        }
        await setStatus(conversationId, item.id, "read");
      }
      const refreshed = await apiFetch<{ items: EncryptedMessage[] }>(`/chat/conversations/${conversationId}/messages?limit=100`);
      setMessages(refreshed.items.map((item) => {
        const original = decrypted.find((entry) => entry.id === item.id);
        return { ...item, text: original?.text ?? "[Unable to decrypt on this device]", failed: original?.failed };
      }));
      await loadConversations();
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
    if (!me) return;
    const selected = chatMode === "group" ? memberIds : contactId ? [Number(contactId)] : [];
    const participants = contacts.filter((contact) => selected.includes(contact.id));
    if (participants.length === 0 || participants.some((contact) => !contact.has_chat_key)) {
      setError("Select colleagues who have set up secure chat. Ask them to open Internal chat once.");
      return;
    }
    if (chatMode === "group" && !groupName.trim()) {
      setError("Give the group a name.");
      return;
    }
    try {
      const keyRecords = await Promise.all(
        [me.id, ...participants.map((contact) => contact.id)].map((id) =>
          apiFetch<{ public_key: string }>(`/chat/keys/${id}`),
        ),
      );
      const conversationKey = await newConversationKey();
      const userIds = [me.id, ...participants.map((contact) => contact.id)];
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
      await loadConversations();
      setContactId("");
      setMemberIds([]);
      setGroupName("");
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
  const activeName = active?.name || active?.member_names.filter((name, index) => active.member_ids[index] !== me?.id).join(", ") || "Conversation";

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
                <div className="flex gap-2">
                  <button type="button" onClick={() => setChatMode("direct")} className={chatMode === "direct" ? "primary-button flex-1" : "soft-button flex-1"}>Direct</button>
                  <button type="button" onClick={() => setChatMode("group")} className={chatMode === "group" ? "primary-button flex-1" : "soft-button flex-1"}>Group</button>
                </div>
                {chatMode === "group" && (
                  <label className="field-label">Group name
                    <input value={groupName} onChange={(event) => setGroupName(event.target.value)} className="input" placeholder="Group name, e.g. Launch team" />
                  </label>
                )}
                {chatMode === "direct" ? (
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
                ) : (
                  <div className="field-label">Members
                    <div className="mt-1 max-h-40 space-y-1 overflow-y-auto rounded-xl border border-slate-200 p-2">
                      {contacts.map((contact) => (
                        <label key={contact.id} className="flex items-center gap-2 text-xs font-normal text-slate-600">
                          <input
                            type="checkbox"
                            checked={memberIds.includes(contact.id)}
                            disabled={!contact.has_chat_key}
                            onChange={(event) => setMemberIds((current) => event.target.checked ? [...current, contact.id] : current.filter((id) => id !== contact.id))}
                          />
                          {contact.full_name}
                        </label>
                      ))}
                    </div>
                  </div>
                )}
                <button className="primary-button w-full" disabled={chatMode === "direct" ? !contactId : !groupName.trim() || memberIds.length === 0}>Start secure chat</button>
              </form>
            </section>

            <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
              <h2 className="border-b border-slate-100 p-4 font-semibold">Conversations</h2>
              <div className="divide-y divide-slate-100">
                {conversations.map((conversation) => {
                  const otherName = conversation.name || conversation.member_names.filter((_, index) => conversation.member_ids[index] !== me.id).join(", ");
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
                      <p className="mt-1">{statusTicker(item, me.id)}</p>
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
