import { useEffect, useRef, useState } from "react";
import { getAssistantSession, sendAssistantMessage } from "../../services/assistantService.js";
import DiscoveryLocationControls from "../../components/discovery/DiscoveryLocationControls.jsx";
import { useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import AssistantMessage from "./AssistantMessage.jsx";

const messageLimit = 2000;

export default function AssistantConversation({
  sessionId, activeAction, onDelete, onSendStart, onSendEnd, onConversationUpdated,
}) {
  const { origin, radiusKm, setRadiusKm } = useDiscoveryLocation();
  const [conversation, setConversation] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [draft, setDraft] = useState("");
  const [sendError, setSendError] = useState("");
  const [needsReload, setNeedsReload] = useState(false);
  const [loadVersion, setLoadVersion] = useState(0);
  const messageList = useRef(null);
  const draftInput = useRef(null);
  const lastAttempt = useRef(null);
  const messageCount = conversation?.messages.length;

  useEffect(() => {
    const controller = new AbortController();

    async function loadConversation() {
      try {
        const details = await getAssistantSession(sessionId, controller.signal);
        if (!controller.signal.aborted) setConversation(details);
      } catch (error) {
        if (!controller.signal.aborted) setLoadError(error.message);
      }
    }

    loadConversation();
    return () => controller.abort();
  }, [sessionId, loadVersion]);

  useEffect(() => {
    const list = messageList.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [messageCount, activeAction]);

  function reloadConversation() {
    setConversation(null);
    setNeedsReload(false);
    setLoadError("");
    setSendError("");
    setLoadVersion((version) => version + 1);
  }

  function rememberExchange(exchange) {
    setConversation((current) => {
      // A retry can return an exchange already visible after a reload.
      for (const message of current.messages) {
        if (message.id === exchange.customer_message.id) return current;
      }
      return {
        ...exchange.session,
        messages: [...current.messages, exchange.customer_message, exchange.assistant_message],
      };
    });
  }

  async function handleSend(event) {
    event.preventDefault();
    const content = draft.trim();
    if (!origin || activeAction || needsReload || !conversation || !content || content.length > messageLimit) return;
    if (content.includes("\0")) {
      setSendError("Remove invalid characters from the message and try again.");
      return;
    }

    setSendError("");
    onSendStart();
    try {
      // Reuse the ID if the original request may have saved the exchange before losing its response.
      const { latitude, longitude } = origin;
      const previous = lastAttempt.current;
      if (previous?.content !== content || previous.latitude !== latitude ||
          previous.longitude !== longitude || previous.radius_km !== radiusKm) {
        lastAttempt.current = { message_id: crypto.randomUUID(), content, latitude, longitude, radius_km: radiusKm };
      }
      const exchange = await sendAssistantMessage(sessionId, lastAttempt.current);
      rememberExchange(exchange);
      lastAttempt.current = null;
      setDraft("");
      onConversationUpdated();
    } catch (error) {
      setSendError(error.message);
      if (error.status === 404 || (error.status === 409 && error.detail?.code !== "reply_pending")) {
        setNeedsReload(true);
      }
    } finally {
      onSendEnd();
      draftInput.current?.focus();
    }
  }

  const isSending = activeAction === "sending";
  const isBusy = Boolean(activeAction);
  const conversationTitle = conversation?.title || "Conversation";

  return (
    <>
      <header className="assistant-chat__header">
        <h2 dir="auto">{conversationTitle}</h2>
        <button type="button" className="assistant-button assistant-button--delete" disabled={isBusy}
          onClick={onDelete}>
          {activeAction === "deleting" && "Deleting…"}
          {activeAction !== "deleting" && "Delete chat"}
        </button>
      </header>
      <DiscoveryLocationControls radiusKm={radiusKm} onRadiusChange={setRadiusKm} disabled={isBusy} />

      {!conversation && !loadError && <p className="assistant-note" role="status">Loading messages…</p>}
      {loadError && (
        <div className="assistant-feedback">
          <p role="alert">{loadError}</p>
          <button type="button" className="assistant-button" disabled={isBusy} onClick={reloadConversation}>
            Retry conversation
          </button>
        </div>
      )}
      {conversation && (
        <>
          <div className="assistant-chat__messages" ref={messageList} role="log" aria-label="Messages" tabIndex={0}>
            {messageCount === 0 && (
              <div className="assistant-empty">
                <h3>Describe the problem</h3>
                <p>Tell us what needs fixing and what you’ve noticed so far.</p>
              </div>
            )}
            {conversation.messages.map((message) => <AssistantMessage key={message.id} message={message} />)}
          </div>

          <form className="assistant-composer" onSubmit={handleSend}>
            {sendError && (
              <div className="assistant-feedback">
                <p role="alert">{sendError}</p>
                {needsReload && (
                  <button type="button" className="assistant-button" onClick={reloadConversation}>
                    Reload conversation
                  </button>
                )}
              </div>
            )}
            {isSending && <p className="assistant-note" role="status">Waiting for the assistant…</p>}
            <label htmlFor="assistant-draft">Your message</label>
            <textarea id="assistant-draft" ref={draftInput} dir="auto" value={draft}
              onChange={(event) => setDraft(event.target.value)}
              maxLength={messageLimit} rows={3} readOnly={isBusy} required />
            <div className="assistant-composer__actions">
              <span>{draft.length} / {messageLimit}</span>
              <button type="submit" className="assistant-button assistant-button--primary"
                disabled={!origin || isBusy || needsReload || !draft.trim()}>
                {isSending && "Sending…"}
                {!isSending && "Send message"}
              </button>
            </div>
          </form>
        </>
      )}
    </>
  );
}
