import { useEffect, useId, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import {
  buildChatWebSocketUrl,
  fetchConversationMessages,
  fetchConversations,
  openBookingConversation,
  sendAttachmentMessage,
  sendTextMessageRest,
} from "../../services/chatService.js";
import "./MessagesPage.css";

function formatTimestamp(isoString) {
  if (!isoString) return "";
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("en-BD", { hour: "numeric", minute: "2-digit" });
}

function formatDateLabel(isoDate) {
  if (!isoDate) return "";
  const d = new Date(isoDate);
  if (Number.isNaN(d.getTime())) return isoDate;
  return d.toLocaleDateString("en-BD", { day: "numeric", month: "short", year: "numeric" });
}

export default function MessagesPage() {
  const { account, accessToken } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const fileInputId = useId();
  const messageInputId = useId();

  const [conversations, setConversations] = useState([]);
  const [loadingConvs, setLoadingConvs] = useState(true);
  const [selectedId, setSelectedId] = useState("");
  const [activeConv, setActiveConv] = useState(null);
  const [messages, setMessages] = useState([]);
  const [loadingMessages, setLoadingMessages] = useState(false);

  const [counterpartyOnline, setCounterpartyOnline] = useState(false);
  const [counterpartyTyping, setCounterpartyTyping] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);

  // -- chat: Composer draft text and attachment state
  const [draftText, setDraftText] = useState("");
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  const socketRef = useRef(null);
  const typingTimerRef = useRef(null);
  const remoteTypingTimerRef = useRef(null);
  const messagesListRef = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const bookingId = searchParams.get("booking_id");

    async function init() {
      if (bookingId) {
        try {
          const conversation = await openBookingConversation(bookingId, signal);
          if (!signal.aborted) setSelectedId(conversation.conversation_id);
        } catch (err) {
          if (!signal.aborted) setError(err.message || "Cannot open conversation.");
        }
        // Clearing the booking link reruns this effect and loads the updated list once.
        if (!signal.aborted) setSearchParams({}, { replace: true });
        return;
      }

      try {
        const data = await fetchConversations(signal);
        if (signal.aborted) return;
        const list = Array.isArray(data?.conversations) ? data.conversations : [];
        setConversations(list);
        if (list.length) setSelectedId((prev) => prev || list[0].conversation_id);
      } catch (err) {
        if (!signal.aborted) setError(err.message || "Could not load conversations.");
      } finally {
        if (!signal.aborted) setLoadingConvs(false);
      }
    }

    void init();
    return () => controller.abort();
  }, [searchParams, setSearchParams]);

  useEffect(() => {
    if (!selectedId) return undefined;

    const controller = new AbortController();
    let isCurrent = true;

    async function loadThread() {
      try {
        const data = await fetchConversationMessages(selectedId, controller.signal);
        if (!isCurrent) return;
        setActiveConv(data.conversation);
        setCounterpartyOnline(Boolean(data.conversation?.counterparty_online));
        setMessages(Array.isArray(data.messages) ? data.messages : []);
        setCounterpartyTyping(false);
        setError("");
      } catch (err) {
        if (err.name !== "AbortError" && isCurrent) {
          setError(err.message || "Could not load messages.");
        }
      } finally {
        if (isCurrent) setLoadingMessages(false);
      }
    }

    void loadThread();
    return () => {
      isCurrent = false;
      controller.abort();
    };
  }, [selectedId]);

  useEffect(() => {
    if (!selectedId) return undefined;
    const token = accessToken;
    if (!token) return undefined;

    let closedIntentionally = false;
    let heartbeatTimer = null;
    const ws = new WebSocket(buildChatWebSocketUrl(selectedId));
    socketRef.current = ws;

    ws.addEventListener("open", () => {
      ws.send(JSON.stringify({ type: "authenticate", access_token: token }));
      heartbeatTimer = window.setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 20000);
    });

    ws.addEventListener("message", (event) => {
      let frame;
      try {
        frame = JSON.parse(event.data);
      } catch {
        return;
      }

      if (frame.type === "connected") {
        setWsConnected(true);
        setCounterpartyOnline(Boolean(frame.counterparty_online));
      } else if (frame.type === "presence") {
        setCounterpartyOnline(Boolean(frame.counterparty_online));
        setConversations((prev) =>
          prev.map((c) =>
            c.conversation_id === selectedId
              ? { ...c, counterparty_online: Boolean(frame.counterparty_online) }
              : c
          )
        );
      } else if (frame.type === "typing") {
        setCounterpartyTyping(Boolean(frame.is_typing));
        window.clearTimeout(remoteTypingTimerRef.current);
        if (frame.is_typing) {
          remoteTypingTimerRef.current = window.setTimeout(() => {
            setCounterpartyTyping(false);
          }, 3000);
        }
      } else if (frame.type === "message" && frame.data) {
        const incoming = frame.data;
        setCounterpartyTyping(false);
        setMessages((prev) => {
          if (prev.some((m) => m.message_id === incoming.message_id)) return prev;
          return [...prev, incoming];
        });
        setConversations((prev) =>
          prev.map((c) =>
            c.conversation_id === selectedId
              ? {
                  ...c,
                  last_message_preview: incoming.body || "[Photo attachment]",
                  last_message_at: incoming.created_at,
                }
              : c
          )
        );
      } else if (frame.type === "error" && frame.detail) {
        setError(frame.detail);
      }
    });

    ws.addEventListener("close", () => {
      if (!closedIntentionally) {
        setWsConnected(false);
      }
    });

    return () => {
      closedIntentionally = true;
      window.clearInterval(heartbeatTimer);
      window.clearTimeout(remoteTypingTimerRef.current);
      setWsConnected(false);
      if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
        ws.close();
      }
      if (socketRef.current === ws) socketRef.current = null;
    };
  }, [selectedId, accessToken]);

  useEffect(() => {
    const el = messagesListRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages.length, selectedId]);

  function sendTypingSignal(isTyping) {
    const ws = socketRef.current;
    if (ws && ws.readyState === WebSocket.OPEN && !activeConv?.is_read_only) {
      ws.send(JSON.stringify({ type: "typing", is_typing: isTyping }));
    }
  }

  function handleDraftChange(e) {
    const value = e.target.value;
    setDraftText(value);
    sendTypingSignal(Boolean(value.trim()));
    window.clearTimeout(typingTimerRef.current);
    if (value.trim()) {
      typingTimerRef.current = window.setTimeout(() => sendTypingSignal(false), 2000);
    }
  }

  function handleFileChange(e) {
    const files = Array.from(e.target.files || []);
    if (files.length > 5) {
      setError("You can attach up to 5 images per message.");
      setSelectedFiles(files.slice(0, 5));
    } else {
      setError("");
      setSelectedFiles(files);
    }
  }

  // -- chat: Sends attachments over REST, or text over WebSocket with REST fallback
  async function handleSend(e) {
    e.preventDefault();
    if (!activeConv || activeConv.is_read_only || sending) return;

    const trimmed = draftText.trim();
    if (!trimmed && selectedFiles.length === 0) return;

    setSending(true);
    setError("");
    sendTypingSignal(false);

    try {
      let sentMessage;
      if (selectedFiles.length > 0) {
        sentMessage = await sendAttachmentMessage(selectedId, trimmed, selectedFiles);
        setSelectedFiles([]);
        const inputEl = document.getElementById(fileInputId);
        if (inputEl) inputEl.value = "";
      } else if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
        socketRef.current.send(JSON.stringify({ type: "message", body: trimmed }));
        setDraftText("");
        setSending(false);
        return;
      } else {
        sentMessage = await sendTextMessageRest(selectedId, trimmed);
      }

      if (sentMessage) {
        setMessages((prev) =>
          prev.some((m) => m.message_id === sentMessage.message_id) ? prev : [...prev, sentMessage]
        );
      }
      setDraftText("");
    } catch (err) {
      setError(err.message || "Failed to send message.");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="chat-page">
      <header className="chat-header">
        <h1>Messages</h1>
        <p>
          Communicate privately with your{" "}
          {account?.role === "provider" ? "customers" : "service providers"} without sharing phone numbers.
        </p>
      </header>

      <div className="chat-shell">
        <aside className="chat-sidebar" aria-label="Booking conversations">
          <div className="chat-sidebar__head">
            <h2>Conversations ({conversations.length})</h2>
          </div>

          {loadingConvs ? (
            <p className="chat-muted-box" role="status">Loading conversations...</p>
          ) : conversations.length === 0 ? (
            <p className="chat-muted-box">
              No conversations yet. A private chat opens automatically when a booking is accepted.
            </p>
          ) : (
            <ul className="chat-conv-list">
              {conversations.map((conv) => {
                const isSelected = conv.conversation_id === selectedId;
                return (
                  <li key={conv.conversation_id}>
                    <button
                      type="button"
                      className={`chat-conv-item ${isSelected ? "is-active" : ""}`}
                      onClick={() => {
                        if (conv.conversation_id !== selectedId) {
                          setLoadingMessages(true);
                          setSelectedId(conv.conversation_id);
                        }
                      }}
                      aria-current={isSelected ? "true" : undefined}
                    >
                      <div className="chat-conv-item__top">
                        <span className="chat-conv-name">
                          <span
                            className={`chat-dot ${conv.counterparty_online ? "is-online" : "is-offline"}`}
                            aria-hidden="true"
                          />
                          {conv.counterparty_name}
                        </span>
                        <span className={`chat-status-badge chat-status-badge--${conv.booking_status}`}>
                          {conv.booking_status.replaceAll("_", " ")}
                        </span>
                      </div>
                      <div className="chat-conv-services">
                        {conv.service_names?.length
                          ? conv.service_names.join(", ")
                          : "Service booking"}{" "}
                        · {formatDateLabel(conv.appointment_date)}
                      </div>
                      {conv.last_message_preview && (
                        <div className="chat-conv-preview">{conv.last_message_preview}</div>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </aside>

        <section className="chat-main" aria-label="Chat thread">
          {!selectedId || !activeConv ? (
            <div className="chat-empty">
              <p>Select a conversation to view messages or start chatting.</p>
            </div>
          ) : (
            <>
              <div className="chat-thread-head">
                <div>
                  <h2>{activeConv.counterparty_name}</h2>
                  <p className="chat-thread-sub">
                    {activeConv.service_names?.join(", ") || "Service Booking"} ·{" "}
                    {formatDateLabel(activeConv.appointment_date)}
                  </p>
                </div>
                <div className="chat-thread-badges">
                  <span className={`chat-presence-pill ${counterpartyOnline ? "is-online" : ""}`}>
                    <span
                      className={`chat-dot ${counterpartyOnline ? "is-online" : "is-offline"}`}
                      aria-hidden="true"
                    />
                    {counterpartyOnline ? "Online" : "Offline"}
                  </span>
                  {wsConnected && <span className="chat-live-pill">Live</span>}
                  {activeConv.is_read_only && <span className="chat-readonly-pill">Read-only</span>}
                </div>
              </div>

              {error && (
                <div className="chat-alert" role="alert">
                  {error}
                </div>
              )}

              <div className="chat-messages" ref={messagesListRef}>
                {loadingMessages ? (
                  <p className="chat-muted-box" role="status">Loading messages...</p>
                ) : messages.length === 0 ? (
                  <p className="chat-muted-box">
                    No messages yet. Say hello or share details about the service!
                  </p>
                ) : (
                  messages.map((msg) => {
                    const isMine = msg.sender_role === account?.role;
                    return (
                      <div
                        key={msg.message_id}
                        className={`chat-bubble-row ${isMine ? "is-mine" : "is-theirs"}`}
                      >
                        <div className={`chat-bubble ${isMine ? "is-mine" : "is-theirs"}`}>
                          {msg.body && <p className="chat-bubble__text">{msg.body}</p>}
                          {msg.attachments?.length > 0 && (
                            <div className="chat-attachments">
                              {msg.attachments.map((att) =>
                                att.url ? (
                                  <a
                                    key={att.attachment_id}
                                    href={att.url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="chat-attachment-link"
                                  >
                                    <img
                                      src={att.url}
                                      alt="Problem attachment"
                                      className="chat-attachment-img"
                                      loading="lazy"
                                    />
                                  </a>
                                ) : (
                                  <span key={att.attachment_id} className="chat-attachment-fallback">
                                    [Image]
                                  </span>
                                )
                              )}
                            </div>
                          )}
                          <span className="chat-bubble__time">{formatTimestamp(msg.created_at)}</span>
                        </div>
                      </div>
                    );
                  })
                )}
                {counterpartyTyping && (
                  <div className="chat-typing" role="status" aria-live="polite">
                    {activeConv.counterparty_name} is typing…
                  </div>
                )}
              </div>

              {activeConv.is_read_only ? (
                <div className="chat-readonly-banner" role="status">
                  This booking is <strong>{activeConv.booking_status}</strong> — conversation is now
                  read-only.
                </div>
              ) : (
                <form className="chat-composer" onSubmit={handleSend}>
                  {selectedFiles.length > 0 && (
                    <div className="chat-file-pills">
                      {selectedFiles.map((f, idx) => (
                        <span key={`${f.name}-${idx}`} className="chat-file-pill">
                          {f.name}
                        </span>
                      ))}
                      <button
                        type="button"
                        className="chat-clear-files"
                        onClick={() => {
                          setSelectedFiles([]);
                          const el = document.getElementById(fileInputId);
                          if (el) el.value = "";
                        }}
                      >
                        Clear
                      </button>
                    </div>
                  )}

                  {/* -- chat button: Composer row (attachment upload, message input, Send) */}
                  <div className="chat-composer__row">
                    <label htmlFor={fileInputId} className="chat-upload-btn">
                      <span>Photo</span>
                      <input
                        id={fileInputId}
                        type="file"
                        accept="image/jpeg,image/png,image/webp"
                        multiple
                        className="chat-sr-only"
                        onChange={handleFileChange}
                      />
                    </label>

                    <label htmlFor={messageInputId} className="chat-sr-only">
                      Message
                    </label>
                    <input
                      id={messageInputId}
                      type="text"
                      value={draftText}
                      onChange={handleDraftChange}
                      placeholder="Write a message..."
                      maxLength={2000}
                      disabled={sending}
                    />

                    <button
                      type="submit"
                      className="chat-send-btn"
                      disabled={sending || (!draftText.trim() && selectedFiles.length === 0)}
                    >
                      {sending ? "Sending..." : "Send"}
                    </button>
                  </div>
                </form>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
