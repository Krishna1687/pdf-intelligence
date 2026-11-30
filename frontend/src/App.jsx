
import { useState, useEffect, useRef } from "react";

import {
  FileText,
  Upload,
  Send,
  Trash2,
  Plus,
  Sparkles,
  BookOpen,
  GitCompare,
  Brain,
  Menu,
  X,
  Loader2,
  ShieldCheck,
  Bot,
  ChevronDown,
  RefreshCw,
  MessageSquare,
  Pencil
} from "lucide-react";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import "./App.css";


const API = "http://127.0.0.1:8000";

const ACTIVE_CHAT_KEY = "pdf-intelligence-active-chat";


async function request(path, options = {}) {
  const response = await fetch(API + path, options);

  let data;

  try {
    data = await response.json();
  } catch {
    throw new Error("Invalid response from backend.");
  }

  if (!response.ok) {
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Request failed."
    );
  }

  return data;
}


function displayName(name) {
  return (name || "").replace(/^[a-f0-9]{16}_/, "");
}


const suggestions = [
  {
    icon: FileText,
    title: "Summarize documents",
    prompt: "Summarize the available document information."
  },
  {
    icon: BookOpen,
    title: "Explain a concept",
    prompt: "Explain the main concepts in simple words."
  },
  {
    icon: Brain,
    title: "Interview preparation",
    prompt: "Generate five interview questions from the documents."
  },
  {
    icon: GitCompare,
    title: "Compare documents",
    prompt: "Compare the selected documents and explain their differences."
  }
];


function App() {

  // APPLICATION STATE

  const [documents, setDocuments] = useState([]);
  const [selected, setSelected] = useState([]);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(null);
  const [notice, setNotice] = useState("");
  const [sidebar, setSidebar] = useState(false);

  // CONVERSATION STATE

  const [conversations, setConversations] = useState([]);
  const [activeChat, setActiveChat] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(true);

  const fileInput = useRef(null);
  const bottom = useRef(null);

  const connected = status?.ollama === "connected";


  // SYSTEM HEALTH AND DOCUMENT LIBRARY

  async function refresh() {
    try {
      const [health, library] = await Promise.all([
        request("/api/health"),
        request("/api/documents")
      ]);

      setStatus(health);

      const docs = library.documents || [];

      setDocuments(docs);

      setSelected(previous =>
        previous.filter(name =>
          docs.some(
            doc =>
              doc.document === name &&
              doc.status === "indexed"
          )
        )
      );

    } catch {
      setStatus(null);
    }
  }


  useEffect(() => {
    refresh();

    const timer = setInterval(refresh, 15000);

    return () => clearInterval(timer);
  }, []);


  useEffect(() => {
    bottom.current?.scrollIntoView({
      behavior: "smooth"
    });
  }, [messages, busy]);


  // CONVERSATION HISTORY

  async function refreshConversations() {
    const data = await request("/api/conversations");

    setConversations(data.conversations || []);
  }


  // RESTORE SAVED CONVERSATION ON STARTUP

  useEffect(() => {
    let cancelled = false;

    async function restoreConversation() {
      try {
        const data = await request("/api/conversations");

        if (cancelled) return;

        const chats = data.conversations || [];

        setConversations(chats);

        const savedId = localStorage.getItem(
          ACTIVE_CHAT_KEY
        );

        const chat = savedId
          ? chats.find(item => item.id === savedId)
          : null;

        if (chat) {
          const details = await request(
            `/api/conversations/${chat.id}`
          );

          if (cancelled) return;

          setActiveChat(details.conversation);
          setMessages(details.messages || []);

        } else {
          localStorage.removeItem(ACTIVE_CHAT_KEY);
        }

      } catch (error) {
        if (!cancelled) {
          setNotice(
            "Unable to load conversation history: " +
            error.message
          );
        }

      } finally {
        if (!cancelled) {
          setHistoryLoading(false);
        }
      }
    }

    restoreConversation();

    return () => {
      cancelled = true;
    };

  }, []);


  // NEW CONVERSATION

  function startNewConversation() {
    if (busy || historyLoading) return;

    setActiveChat(null);
    setMessages([]);
    setQuestion("");
    setNotice("");
    setSidebar(false);

    localStorage.removeItem(ACTIVE_CHAT_KEY);
  }


  // OPEN SAVED CONVERSATION

  async function openConversation(chatId) {
    if (busy || historyLoading) return;

    setBusy(true);

    try {
      const data = await request(
        `/api/conversations/${chatId}`
      );

      setActiveChat(data.conversation);
      setMessages(data.messages || []);
      setQuestion("");
      setNotice("");
      setSidebar(false);

      localStorage.setItem(
        ACTIVE_CHAT_KEY,
        chatId
      );

    } catch (error) {
      setNotice(error.message);

    } finally {
      setBusy(false);
    }
  }


  // RENAME CONVERSATION

  async function renameChat(chat) {
    if (busy || historyLoading) return;

    const input = window.prompt(
      "Rename conversation",
      chat.title
    );

    if (!input || !input.trim()) return;

    const title = input.trim().slice(0, 100);

    setBusy(true);

    try {
      await request(
        `/api/conversations/${chat.id}`,
        {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({ title })
        }
      );

      if (activeChat?.id === chat.id) {
        setActiveChat(previous => ({
          ...previous,
          title
        }));
      }

      await refreshConversations();

      setNotice("Conversation renamed.");

    } catch (error) {
      setNotice(error.message);

    } finally {
      setBusy(false);
    }
  }


  // DELETE CONVERSATION

  async function deleteChat(chatId) {
    if (busy || historyLoading) return;

    const confirmed = window.confirm(
      "Permanently delete this conversation?"
    );

    if (!confirmed) return;

    setBusy(true);

    try {
      await request(
        `/api/conversations/${chatId}`,
        {
          method: "DELETE"
        }
      );

      if (activeChat?.id === chatId) {
        setActiveChat(null);
        setMessages([]);
        setQuestion("");

        localStorage.removeItem(ACTIVE_CHAT_KEY);
      }

      await refreshConversations();

      setNotice("Conversation deleted.");

    } catch (error) {
      setNotice(error.message);

    } finally {
      setBusy(false);
    }
  }


  // SELECT DOCUMENTS

  function toggleDocument(name) {
    if (busy) return;

    if (selected.includes(name)) {
      setSelected(previous =>
        previous.filter(item => item !== name)
      );

    } else if (selected.length < 2) {
      setSelected(previous => [...previous, name]);

    } else {
      setNotice(
        "Select a maximum of two documents."
      );
    }
  }


  // UPLOAD PDF

  async function uploadPDF(event) {
    const file = event.target.files?.[0];

    if (!file || busy) return;

    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setNotice("Only PDF files are allowed.");
      event.target.value = "";
      return;
    }

    if (file.size > 20 * 1024 * 1024) {
      setNotice("Maximum PDF size is 20 MB.");
      event.target.value = "";
      return;
    }

    setBusy(true);

    setNotice(
      "Processing and indexing your PDF..."
    );

    const formData = new FormData();

    formData.append("file", file);

    try {
      const result = await request(
        "/api/documents/upload",
        {
          method: "POST",
          body: formData
        }
      );

      setNotice(
        result.status === "duplicate"
          ? "This PDF is already indexed."
          : "PDF uploaded successfully."
      );

      await refresh();

    } catch (error) {
      setNotice(error.message);

    } finally {
      setBusy(false);
      event.target.value = "";
    }
  }


  // DELETE DOCUMENT

  async function removeDocument(name) {
    if (busy) return;

    const confirmed = window.confirm(
      `Delete ${displayName(name)} from the local library?`
    );

    if (!confirmed) return;

    setBusy(true);

    try {
      await request(
        `/api/documents/${encodeURIComponent(name)}`,
        {
          method: "DELETE"
        }
      );

      setSelected(previous =>
        previous.filter(item => item !== name)
      );

      setNotice("Document deleted.");

      await refresh();

    } catch (error) {
      setNotice(error.message);

    } finally {
      setBusy(false);
    }
  }


  // SEND QUESTION AND SAVE CONVERSATION

  async function sendQuestion(text = question) {
    const value = text.trim();

    if (
      !value ||
      busy ||
      historyLoading ||
      !connected
    ) {
      return;
    }

    if (!documents.some(
      doc => doc.status === "indexed"
    )) {
      setNotice("Upload an indexed PDF first.");
      return;
    }

    setBusy(true);
    setNotice("");

    let chat = activeChat;

    try {

      // CREATE CHAT IF NONE IS ACTIVE

      if (!chat) {
        chat = await request(
          "/api/conversations",
          {
            method: "POST",
            headers: {
              "Content-Type": "application/json"
            },
            body: JSON.stringify({
              title: value.slice(0, 60)
            })
          }
        );

        setActiveChat(chat);

        localStorage.setItem(
          ACTIVE_CHAT_KEY,
          chat.id
        );
      }

      setQuestion("");

      setMessages(previous => [
        ...previous,
        {
          role: "user",
          content: value
        }
      ]);


      // SEND QUESTION TO PERSISTENT CHAT API

      const result = await request(
        `/api/conversations/${chat.id}/chat`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            question: value,
            documents: selected.length
              ? selected
              : null
          })
        }
      );


      // DISPLAY AI RESPONSE

      setMessages(previous => [
        ...previous,
        {
          role: "assistant",
          content: result.answer,
          sources: result.sources || []
        }
      ]);

      try {
        await refreshConversations();

      } catch {
        setNotice(
          "Answer saved. Unable to refresh chat history."
        );
      }

    } catch (error) {
      setNotice(error.message);

      if (chat) {
        try {
          const saved = await request(
            `/api/conversations/${chat.id}`
          );

          setMessages(saved.messages || []);

        } catch {
          setNotice(
            "Unable to verify saved messages. Reopen the chat."
          );
        }
      }

      setQuestion(value);

    } finally {
      setBusy(false);
    }
  }


  // APPLICATION INTERFACE

  return (
    <div className="workspace">

      {sidebar && (
        <div
          className="overlay"
          onClick={() => setSidebar(false)}
        />
      )}


      {/* LEFT SIDEBAR */}

      <aside
        className={`sidebar ${sidebar ? "open" : ""}`}
      >

        <div className="brand">

          <div className="brand-icon">
            <FileText size={24} />
          </div>

          <div>
            <h2>PDF Intelligence</h2>
            <span>LOCAL AI WORKSPACE</span>
          </div>

          <button
            className="mobile-close icon-button"
            onClick={() => setSidebar(false)}
            aria-label="Close sidebar"
          >
            <X size={20} />
          </button>

        </div>


        {/* NEW CONVERSATION BUTTON */}

        <button
          className="new-chat"
          disabled={busy || historyLoading}
          onClick={startNewConversation}
        >
          <Plus size={18} />
          New conversation
        </button>


        {/* CONVERSATION HISTORY */}

        <div className="history-heading">
          RECENT CONVERSATIONS
        </div>

        <div className="conversation-list">

          {historyLoading && (
            <p className="muted">
              Loading history...
            </p>
          )}

          {!historyLoading &&
            conversations.length === 0 && (
              <p className="muted">
                No saved conversations yet.
              </p>
            )
          }

          {conversations.map(chat => (

            <div
              key={chat.id}
              className={`conversation-item ${
                activeChat?.id === chat.id
                  ? "active"
                  : ""
              }`}
            >

              <button
                className="conversation-open"
                disabled={busy || historyLoading}
                onClick={() =>
                  openConversation(chat.id)
                }
                title={chat.title}
              >

                <MessageSquare size={16} />

                <span>{chat.title}</span>

              </button>

              <button
                className="conversation-action"
                disabled={busy || historyLoading}
                onClick={() => renameChat(chat)}
                aria-label="Rename conversation"
                title="Rename"
              >
                <Pencil size={13} />
              </button>

              <button
                className="conversation-action delete"
                disabled={busy || historyLoading}
                onClick={() => deleteChat(chat.id)}
                aria-label="Delete conversation"
                title="Delete"
              >
                <Trash2 size={13} />
              </button>

            </div>

          ))}

        </div>


        {/* UPLOAD DOCUMENT */}

        <button
          className="upload-button"
          disabled={busy}
          onClick={() => fileInput.current?.click()}
        >
          <Upload size={18} />
          Upload PDF
        </button>

        <input
          ref={fileInput}
          type="file"
          accept=".pdf,application/pdf"
          hidden
          onChange={uploadPDF}
        />


        {/* DOCUMENT LIBRARY */}

        <div className="library-heading">

          <span>KNOWLEDGE BASE</span>

          <button
            className="icon-button"
            disabled={busy}
            onClick={refresh}
            aria-label="Refresh library"
          >
            <RefreshCw size={15} />
          </button>

        </div>


        <div className="document-list">

          {documents.length === 0 && (
            <p className="muted">
              No documents uploaded.
            </p>
          )}

          {documents.map(doc => (

            <div
              key={doc.document}
              className={`document ${
                selected.includes(doc.document)
                  ? "selected"
                  : ""
              }`}
            >

              <input
                type="checkbox"
                aria-label={`Select ${displayName(doc.document)}`}
                checked={selected.includes(doc.document)}
                disabled={
                  busy ||
                  doc.status !== "indexed"
                }
                onChange={() =>
                  toggleDocument(doc.document)
                }
              />

              <FileText
                size={19}
                className="pdf-icon"
              />

              <div className="document-info">

                <strong title={doc.document}>
                  {displayName(doc.document)}
                </strong>

                <small>
                  {doc.pages_with_text}{" "}
                  {doc.pages_with_text === 1
                    ? "page"
                    : "pages"}
                  {" · "}
                  {doc.chunks}{" "}
                  {doc.chunks === 1
                    ? "chunk"
                    : "chunks"}
                </small>

                <small>{doc.status}</small>

              </div>

              <button
                className="delete-button"
                aria-label={`Delete ${displayName(doc.document)}`}
                disabled={busy}
                onClick={() =>
                  removeDocument(doc.document)
                }
              >
                <Trash2 size={15} />
              </button>

            </div>

          ))}

        </div>


        <button
          className="clear-selection"
          disabled={busy}
          onClick={() => setSelected([])}
        >
          Search all documents
        </button>


        <div className="sidebar-footer">

          <ShieldCheck size={20} />

          <div>
            <strong>Private by design</strong>

            <small>
              AI processing stays local
            </small>
          </div>

        </div>

      </aside>


      {/* MAIN WORKSPACE */}

      <main className="main-panel">

        <header className="topbar">

          <button
            className="menu-button icon-button"
            onClick={() => setSidebar(true)}
            aria-label="Open document library"
          >
            <Menu size={22} />
          </button>

          <div>

            <strong>
              {activeChat?.title ||
                "Intelligence Workspace"}
            </strong>

            <small>
              Qwen 2.5 · RAG Engine
              {activeChat ? " · Saved chat" : ""}
            </small>

          </div>

          <div className="connection">

            <span
              className={`dot ${
                connected ? "online" : ""
              }`}
            />

            {connected
              ? "Local AI online"
              : "AI disconnected"}

          </div>

        </header>


        {/* CHAT CONTENT */}

        <section className="chat-area">

          {historyLoading ? (

            <div className="loading">
              <Loader2
                size={20}
                className="spinner"
              />
              Loading conversation history...
            </div>

          ) : messages.length === 0 ? (

            <div className="welcome">

              <div className="hero-icon">
                <Sparkles size={38} />
              </div>

              <span className="eyebrow">
                PRIVATE · LOCAL · INTELLIGENT
              </span>

              <h1>Unlock your documents.</h1>

              <p>
                Transform PDFs into knowledge.
                Ask questions, explore ideas
                and discover insights.
              </p>

              <div className="suggestion-grid">

                {suggestions.map(item => {

                  const Icon = item.icon;

                  return (

                    <button
                      key={item.title}
                      disabled={busy}
                      onClick={() =>
                        setQuestion(item.prompt)
                      }
                    >

                      <Icon size={22} />

                      <strong>{item.title}</strong>

                    </button>

                  );

                })}

              </div>

            </div>

          ) : (

            <div className="messages">

              {messages.map((message, index) => (

                <article
                  key={message.id ?? index}
                  className={`message ${message.role}`}
                >

                  {message.role !== "user" && (
                    <div className="message-avatar">
                      <Bot size={22} />
                    </div>
                  )}

                  <div className="message-body">

                    <div className="message-label">
                      {message.role === "user"
                        ? "You"
                        : "PDF Intelligence"}
                    </div>


                    {/* MARKDOWN ANSWER */}

                    <div className="markdown">

                      <ReactMarkdown
                        remarkPlugins={[remarkGfm]}
                        components={{
                          img: () => null,
                          a: ({ children }) => (
                            <span>{children}</span>
                          )
                        }}
                      >
                        {message.content || ""}
                      </ReactMarkdown>

                    </div>


                    {/* RETRIEVED SOURCES */}

                    {message.sources?.length > 0 && (

                      <details className="sources">

                        <summary>

                          <FileText size={16} />

                          {message.sources.length}{" "}
                          retrieved sources

                          <ChevronDown size={15} />

                        </summary>

                        {message.sources.map(
                          (source, i) => (

                            <div
                              className="source-card"
                              key={i}
                            >

                              <strong>
                                Source {i + 1}
                                {" · "}
                                {displayName(
                                  source.document
                                )}
                              </strong>

                              <span>
                                Page {source.page}
                              </span>

                              <p>{source.text}</p>

                            </div>

                          )
                        )}

                      </details>

                    )}

                  </div>

                </article>

              ))}

            </div>

          )}


          {/* PROCESSING INDICATOR */}

          {busy && (

            <div className="loading">

              <Loader2
                size={19}
                className="spinner"
              />

              Processing locally...

            </div>

          )}

          <div ref={bottom} />

        </section>


        {/* MESSAGE COMPOSER */}

        <footer className="composer-area">

          {notice && (

            <div
              className="notice"
              role="status"
            >

              {notice}

              <button
                className="icon-button"
                onClick={() => setNotice("")}
                aria-label="Dismiss notification"
              >
                <X size={15} />
              </button>

            </div>

          )}


          <form
            className="composer"
            onSubmit={event => {
              event.preventDefault();
              sendQuestion();
            }}
          >

            <textarea
              value={question}
              maxLength={2000}
              aria-label="Ask a question"
              placeholder="Ask anything about your PDFs..."
              onChange={event =>
                setQuestion(event.target.value)
              }
              onKeyDown={event => {

                if (
                  event.key === "Enter" &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
                  event.preventDefault();
                  sendQuestion();
                }

              }}
            />


            <div className="composer-bottom">

              <span>

                <FileText size={15} />

                {selected.length
                  ? `${selected.length} selected`
                  : "All indexed documents"}

              </span>


              <button
                type="submit"
                className="send-button"
                disabled={
                  !question.trim() ||
                  busy ||
                  historyLoading ||
                  !connected
                }
                aria-label="Send question"
              >

                {busy ? (

                  <Loader2
                    size={20}
                    className="spinner"
                  />

                ) : (

                  <Send size={20} />

                )}

              </button>

            </div>

          </form>


          <p className="disclaimer">
            Conversations are saved locally.
            Questions are currently independent.
            Verify AI answers against the
            original documents.
          </p>

        </footer>

      </main>

    </div>
  );
}


export default App;
