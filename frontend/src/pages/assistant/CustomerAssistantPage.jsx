import { useEffect, useState } from "react";
import {
  createAssistantSession,
  deleteAssistantSession,
  listAssistantSessions,
} from "../../services/assistantService.js";
import { formatBookingTime } from "../../utils/bookingFormatting.js";
import AssistantConversation from "./AssistantConversation.jsx";
import "./CustomerAssistantPage.css";

const pageSize = 10;

export default function CustomerAssistantPage() {
  const [selectedId, setSelectedId] = useState(null);
  const [offset, setOffset] = useState(0);
  const [history, setHistory] = useState(null);
  const [historyVersion, setHistoryVersion] = useState(0);
  const [activeAction, setActiveAction] = useState("");
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function loadHistory() {
      try {
        const page = await listAssistantSessions(pageSize, offset, controller.signal);
        if (!controller.signal.aborted) setHistory({ offset, version: historyVersion, page });
      } catch (error) {
        if (!controller.signal.aborted) {
          setHistory({ offset, version: historyVersion, error: error.message });
        }
      }
    }

    loadHistory();
    return () => controller.abort();
  }, [offset, historyVersion]);

  const isLoading = history?.offset !== offset || history?.version !== historyVersion;
  const isBusy = Boolean(activeAction);

  function refreshHistory() {
    setOffset(0);
    setHistoryVersion((version) => version + 1);
  }

  async function handleCreate() {
    setActionError("");
    setActiveAction("creating");
    try {
      const session = await createAssistantSession();
      setSelectedId(session.id);
      refreshHistory();
    } catch (error) {
      setActionError(error.message);
    } finally {
      setActiveAction("");
    }
  }

  async function handleDelete() {
    if (!window.confirm("Delete this conversation and its messages?")) return;

    setActionError("");
    setActiveAction("deleting");
    try {
      await deleteAssistantSession(selectedId);
      setSelectedId(null);
      refreshHistory();
    } catch (error) {
      // A conversation deleted in another tab also no longer belongs in the list.
      if (error.status === 404) {
        setSelectedId(null);
        refreshHistory();
      } else {
        setActionError(error.message);
      }
    } finally {
      setActiveAction("");
    }
  }

  function selectConversation(sessionId) {
    setActionError("");
    setSelectedId(sessionId);
  }

  return (
    <div className="assistant-page">
      <aside className="assistant-history" aria-labelledby="assistant-history-heading">
        <div className="assistant-history__header">
          <h2 id="assistant-history-heading">Conversations</h2>
          <button type="button" className="assistant-button assistant-button--primary"
            disabled={isBusy} onClick={handleCreate}>
            {activeAction === "creating" && "Creating…"}
            {activeAction !== "creating" && "New chat"}
          </button>
        </div>

        {isLoading && <p className="assistant-note" role="status">Loading conversations…</p>}
        {!isLoading && history.error && (
          <div className="assistant-feedback">
            <p role="alert">{history.error}</p>
            <button type="button" className="assistant-button" disabled={isBusy}
              onClick={() => setHistoryVersion((version) => version + 1)}>
              Retry history
            </button>
          </div>
        )}
        {!isLoading && history.page && (
          <>
            {history.page.sessions.length === 0 && <p className="assistant-note">No saved conversations yet.</p>}
            <ul className="assistant-history__list">
              {history.page.sessions.map((session) => (
                <li key={session.id}>
                  <button type="button" className="assistant-history__item" disabled={isBusy}
                    aria-current={selectedId === session.id} onClick={() => selectConversation(session.id)}>
                    <strong dir="auto">{session.title}</strong>
                    <time dateTime={session.updated_at}>{formatBookingTime(session.updated_at)}</time>
                  </button>
                </li>
              ))}
            </ul>
            {(offset > 0 || history.page.has_more) && (
              <div className="assistant-history__pager">
                <button type="button" className="assistant-button" disabled={isBusy || offset === 0}
                  onClick={() => setOffset(offset - pageSize)}>Previous</button>
                <button type="button" className="assistant-button" disabled={isBusy || !history.page.has_more}
                  onClick={() => setOffset(offset + pageSize)}>Next</button>
              </div>
            )}
          </>
        )}
      </aside>

      <section className="assistant-chat" aria-label="Assistant chat">
        {actionError && <p className="assistant-feedback" role="alert">{actionError}</p>}
        {!selectedId && (
          <div className="assistant-empty">
            <h2>What can we help you fix?</h2>
            <p>Start a new chat and describe the problem in English or Bangla. The assistant can ask follow-up questions and suggest services from the marketplace.</p>
          </div>
        )}
        {selectedId && (
          <AssistantConversation key={selectedId} sessionId={selectedId} activeAction={activeAction}
            onDelete={handleDelete} onSendStart={() => setActiveAction("sending")}
            onSendEnd={() => setActiveAction("")} onConversationUpdated={refreshHistory} />
        )}
      </section>
    </div>
  );
}
