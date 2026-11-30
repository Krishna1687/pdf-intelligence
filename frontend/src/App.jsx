
import { useState, useEffect, useRef } from "react";
import {
  FileText, Upload, Send, Trash2, Plus,
  Sparkles, BookOpen, GitCompare, Brain,
  Menu, X, Loader2, ShieldCheck, Bot,
  ChevronDown, RefreshCw
} from "lucide-react";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import "./App.css";

const API = "http://127.0.0.1:8000";

async function request(path, options = {}) {
  const response = await fetch(API + path, options);
  const data = await response.json();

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
  return name.replace(/^[a-f0-9]{16}_/, "");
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
  const [documents, setDocuments] = useState([]);
  const [selected, setSelected] = useState([]);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(null);
  const [notice, setNotice] = useState("");
  const [sidebar, setSidebar] = useState(false);

  const fileInput = useRef(null);
  const bottom = useRef(null);

  async function refresh() {
    try {
      const [health, library] = await Promise.all([
        request("/api/health"),
        request("/api/documents")
      ]);

      setStatus(health);
      setDocuments(library.documents);

      setSelected(previous =>
        previous.filter(name =>
          library.documents.some(
            doc => doc.document === name &&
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

  function toggleDocument(name) {
    if (selected.includes(name)) {
      setSelected(previous =>
        previous.filter(item => item !== name)
      );
    } else if (selected.length < 2) {
      setSelected(previous => [...previous, name]);
    } else {
      setNotice("Select a maximum of two documents.");
    }
  }

  async function uploadPDF(event) {
    const file = event.target.files?.[0];
    if (!file || busy) return;

    setBusy(true);
    setNotice("Processing and indexing your PDF...");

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

  async function removeDocument(name) {
    if (busy) return;

    if (!window.confirm(
      `Delete ${displayName(name)} from the local library?`
    )) return;

    setBusy(true);

    try {
      await request(
        `/api/documents/${encodeURIComponent(name)}`,
        { method: "DELETE" }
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

  async function sendQuestion(text = question) {
    const value = text.trim();

    if (!value || busy) return;

    if (!documents.some(
      doc => doc.status === "indexed"
    )) {
      setNotice("Upload an indexed PDF first.");
      return;
    }

    setQuestion("");
    setNotice("");
    setBusy(true);

    setMessages(previous => [
      ...previous,
      { role: "user", content: value }
    ]);

    try {
      const result = await request("/api/chat", {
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
      });

      setMessages(previous => [
        ...previous,
        {
          role: "assistant",
          content: result.answer,
          sources: result.sources || []
        }
      ]);
    } catch (error) {
      setMessages(previous => [
        ...previous,
        {
          role: "error",
          content: error.message
        }
      ]);
    } finally {
      setBusy(false);
    }
  }

  const connected = status?.ollama === "connected";

  return (
    <div className="workspace">

      {sidebar && (
        <div
          className="overlay"
          onClick={() => setSidebar(false)}
        />
      )}

      <aside className={`sidebar ${sidebar ? "open" : ""}`}>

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

        <button
          className="new-chat"
          disabled={busy}
          onClick={() => {
            setMessages([]);
            setNotice("");
            setQuestion("");
          }}
        >
          <Plus size={18} /> New conversation
        </button>

        <button
          className="upload-button"
          disabled={busy}
          onClick={() => fileInput.current.click()}
        >
          <Upload size={18} /> Upload PDF
        </button>

        <input
          ref={fileInput}
          type="file"
          accept=".pdf,application/pdf"
          hidden
          onChange={uploadPDF}
        />

        <div className="library-heading">
          <span>KNOWLEDGE BASE</span>
          <button
            className="icon-button"
            onClick={refresh}
            aria-label="Refresh library"
          >
            <RefreshCw size={15} />
          </button>
        </div>

        <div className="document-list">
          {documents.length === 0 && (
            <p className="muted">No documents uploaded.</p>
          )}

          {documents.map(doc => (
            <div
              key={doc.document}
              className={`document ${
                selected.includes(doc.document)
                  ? "selected" : ""
              }`}
            >
              <input
                type="checkbox"
                aria-label={`Select ${displayName(doc.document)}`}
                checked={selected.includes(doc.document)}
                disabled={busy || doc.status !== "indexed"}
                onChange={() => toggleDocument(doc.document)}
              />

              <FileText size={19} className="pdf-icon" />

              <div className="document-info">
                <strong title={doc.document}>
                  {displayName(doc.document)}
                </strong>
                <small>
                  {doc.pages_with_text} pages · {doc.chunks} chunks
                </small>
                <small>{doc.status}</small>
              </div>

              <button
                className="delete-button"
                aria-label={`Delete ${displayName(doc.document)}`}
                disabled={busy}
                onClick={() => removeDocument(doc.document)}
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
            <small>AI processing stays local</small>
          </div>
        </div>

      </aside>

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
            <strong>Intelligence Workspace</strong>
            <small>Qwen 2.5 · RAG Engine</small>
          </div>

          <div className="connection">
            <span className={`dot ${connected ? "online" : ""}`} />
            {connected ? "Local AI online" : "AI disconnected"}
          </div>
        </header>

        <section className="chat-area">

          {messages.length === 0 ? (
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
                Ask questions, explore ideas and discover insights.
              </p>

              <div className="suggestion-grid">
                {suggestions.map(item => {
                  const Icon = item.icon;

                  return (
                    <button
                      key={item.title}
                      disabled={busy}
                      onClick={() => {
                        setQuestion(item.prompt);
                      }}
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
                  key={index}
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
                        {message.content}
                      </ReactMarkdown>
                    </div>

                    {message.sources?.length > 0 && (
                      <details className="sources">
                        <summary>
                          <FileText size={16} />
                          {message.sources.length} retrieved sources
                          <ChevronDown size={15} />
                        </summary>

                        {message.sources.map((source, i) => (
                          <div className="source-card" key={i}>
                            <strong>
                              Source {i + 1} · {displayName(source.document)}
                            </strong>
                            <span>Page {source.page}</span>
                            <p>{source.text}</p>
                          </div>
                        ))}
                      </details>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}

          {busy && (
            <div className="loading">
              <Loader2 size={19} className="spinner" />
              Processing locally...
            </div>
          )}

          <div ref={bottom} />
        </section>

        <footer className="composer-area">

          {notice && (
            <div className="notice">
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
                disabled={!question.trim() || busy || !connected}
                aria-label="Send question"
              >
                {busy
                  ? <Loader2 size={20} className="spinner" />
                  : <Send size={20} />}
              </button>
            </div>
          </form>

          <p className="disclaimer">
            Local AI can make mistakes. Verify answers against
            the original documents. Questions are independent.
          </p>
        </footer>

      </main>
    </div>
  );
}

export default App;
