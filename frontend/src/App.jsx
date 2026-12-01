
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
import {PerformanceDetails} from './performance';
import {streamAnswer, usePerformanceMode, restoreComposerQuestion} from './streaming';
import LearningWorkspace from './LearningWorkspace';
import QuizWorkspace from './QuizWorkspace';


const API = import.meta.env.VITE_API_URL || (location.port === "5173" ? "http://127.0.0.1:8000" : "");

const ACTIVE_CHAT_KEY = "pdf-intelligence-active-chat";


async function request(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), options.method === "POST" ? 600000 : 15000);
  let response;
  try {
    response = await fetch(API + path, { ...options, signal: controller.signal });
  } catch (error) {
    throw new Error(error.name === "AbortError"
      ? "The request timed out. Reopen the chat to check whether it completed."
      : "Cannot reach the local backend. Start PDF Intelligence and retry.");
  } finally {
    clearTimeout(timer);
  }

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
  const [selected, setSelected] = useState(null);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [workspace, setWorkspace] = useState('chat');
  const [revisionTopic,setRevisionTopic] = useState('');
  const [mode, changeMode] = usePerformanceMode();
  const [stage, setStage] = useState('');
  const [provisional, setProvisional] = useState('');
  const [generating, setGenerating] = useState(false);
  const generation = useRef(null);
  const [status, setStatus] = useState(null);
  const [notice, setNotice] = useState("");
  const [sidebar, setSidebar] = useState(false);

  // CONVERSATION STATE

  const [conversations, setConversations] = useState([]);
  const [activeChat, setActiveChat] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(true);

  const [viewer, setViewer] = useState(null);
  const [viewerExpanded, setViewerExpanded] = useState(false);
  const [pageLoading, setPageLoading] = useState(false);
  const [pageError, setPageError] = useState("");
  const viewerRequest = useRef(0);
  const submitting = useRef(false);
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
    } catch {
      setStatus(null);
    }
  }


  useEffect(() => {
    const initial = setTimeout(refresh, 0);
    const timer = setInterval(refresh, 15000);
    return () => { clearTimeout(initial); clearInterval(timer); };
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
    setActiveChat(previous => previous ? (data.conversations || []).find(chat => chat.id === previous.id) || previous : null);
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
          setSelected(details.conversation.documents);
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
    setSelected(null);
    setViewer(null);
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
      setSelected(data.conversation.documents);
      setViewer(null);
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
    setSelected(null);
    setViewer(null);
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

  async function persistSelection(next) {
    if (busy || historyLoading || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    try {
      let chat;
      if (activeChat) {
        const result = await request(`/api/conversations/${activeChat.id}`, {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ documents: next })
        });
        chat = result.conversation;
      } else {
        chat = await request("/api/conversations", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ documents: next })
        });
      }
      setActiveChat(chat);
      setSelected(chat.documents);
      localStorage.setItem(ACTIVE_CHAT_KEY, chat.id);
      await refreshConversations();
      return true;
    } catch (error) {
      setNotice(error.message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  function toggleDocument(name) {
    const current = selected || [];
    if (current.includes(name)) {
      persistSelection(current.filter(item => item !== name));
    } else if (current.length < 2) {
      persistSelection([...current, name]);
    } else {
      setNotice("Select a maximum of two documents.");
    }
  }

  async function openSource(source) {
    const requestId = ++viewerRequest.current;
    const doc = documents.find(item => item.document === source.document);
    if (!doc || doc.status !== "indexed") {
      setNotice("This source PDF is unavailable in the local library.");
      return;
    }
    try {
      const info = await request(`/api/documents/${encodeURIComponent(source.document)}/info`);
      if (requestId !== viewerRequest.current) return;
      setPageError("");
      setPageLoading(!(viewer?.document === source.document && viewer?.page === source.page && viewer?.zoom === 100));
      setViewer({ document: source.document, page: Math.min(info.page_count, Math.max(1, source.page || 1)), pageCount: info.page_count, zoom: 100 });
      setSidebar(false);
    } catch (error) {
      if (requestId === viewerRequest.current) setNotice(error.message);
    }
  }

  function updateViewer(changes) {
    if (Object.entries(changes).every(([key, value]) => viewer[key] === value)) return;
    setPageLoading(true);
    setPageError("");
    setViewer(previous => ({ ...previous, ...changes }));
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

      // Keep unavailable saved identifiers: never silently broaden the scope.
      if (viewer?.document === name) setViewer(null);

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
      submitting.current ||
      historyLoading
    ) {
      return;
    }

    if (!documents.some(
      doc => doc.status === "indexed"
    )) {
      setNotice("Upload an indexed PDF first.");
      return;
    }

    submitting.current = true;
    setBusy(true);
    setNotice("");
    setStage('Starting request');
    setProvisional('');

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
              title: "New conversation",
              documents: selected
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

      const controller = new AbortController();
      const requestId = crypto.randomUUID();
      generation.current = {controller, requestId, chatId:chat.id};
      setGenerating(true);
      const result = await streamAnswer(API, `/api/conversations/${chat.id}/chat/stream`,
        {question:value, mode, request_id:requestId}, controller, event => {
          if (event.type === 'stage') setStage(event.stage);
          if (event.type === 'token') setProvisional(previous => previous + event.text);
          if (event.type === 'final') setProvisional('');
        });


      // DISPLAY AI RESPONSE

      setMessages(previous => [
        ...previous,
        {
          role: "assistant",
          content: result.answer,
          performance: result.performance,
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
      const stopped = generation.current?.controller.signal.aborted;
      setNotice(stopped ? (generation.current.controller.signal.reason === 'timeout' ? 'Request timed out. Any completed response is restored below.' : 'Generation stopped. Any already completed response is restored below.') : error.message);

      if (chat) {
        try {
          const saved = await request(
            `/api/conversations/${chat.id}`
          );

          setMessages(saved.messages || []);
          setQuestion(draft => restoreComposerQuestion(draft, value, saved.messages || []));

        } catch {
          setNotice(
            "Unable to verify saved messages. Reopen the chat."
          );
        }
      }

      if (!chat) setQuestion(draft => restoreComposerQuestion(draft, value));

    } finally {
      submitting.current = false;
      generation.current = null;
      setGenerating(false);
      setBusy(false);
      setStage('');
      setProvisional('');
    }
  }

  const missingSelected = (selected || []).filter(name =>
    !documents.some(doc => doc.document === name && doc.status === "indexed"));

  function stopGeneration() {
    const active = generation.current;
    if (!active) return;
    active.controller.abort('user');
    request(`/api/conversations/${active.chatId}/requests/${active.requestId}/cancel`, {method:'POST'}).catch(() => {});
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
                (selected || []).includes(doc.document)
                  ? "selected"
                  : ""
              }`}
            >

              <input
                type="checkbox"
                aria-label={`Select ${displayName(doc.document)}`}
                checked={(selected || []).includes(doc.document)}
                disabled={
                  busy || historyLoading ||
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

                <strong title={displayName(doc.document)} onClick={() => openSource({ document: doc.document, page: 1 })}>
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

                <button className="open-pdf" onClick={() => openSource({ document: doc.document, page: 1 })}>Open PDF</button>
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
          disabled={busy || historyLoading}
          onClick={() => persistSelection(null)}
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

      <main className={`main-panel ${viewer && viewerExpanded ? "viewer-focus" : ""}`}>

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

          <select className="mode-select" aria-label="Performance mode" value={mode} disabled={busy} onChange={event => changeMode(event.target.value)}>
            <option value="turbo">Turbo</option>
            <option value="balanced">Balanced</option>
            <option value="deep">Deep Analysis</option>
          </select>

          <nav className="workspace-tabs" aria-label="Workspace">
            <button aria-pressed={workspace === 'chat'} disabled={busy} onClick={() => setWorkspace('chat')}>Chat</button>
            <button aria-pressed={workspace === 'learning'} disabled={busy} onClick={() => setWorkspace('learning')}>Learning</button>
            <button aria-pressed={workspace === 'quiz'} disabled={busy} onClick={() => setWorkspace('quiz')}>Quiz</button>
          </nav>

        </header>

        {workspace === 'quiz' ? <QuizWorkspace api={API} documents={documents} selected={selected}
          openSource={openSource} setBusy={setBusy} busy={busy} revise={async (docs,topic) => {
            if (await persistSelection(docs)) {setRevisionTopic(topic); setWorkspace('learning');}
          }} /> : workspace === 'learning' ? <LearningWorkspace api={API} documents={documents} selected={selected}
          selectDocuments={persistSelection} openSource={openSource} setBusy={setBusy} busy={busy} revisionTopic={revisionTopic} /> : <>


        {/* CHAT CONTENT */}

        {missingSelected.length > 0 && <div className="scope-warning" role="alert">
          Selected PDFs unavailable: {missingSelected.map(displayName).join(", ")}. Select available PDFs or explicitly search all.
          <button className="citation" disabled={busy || historyLoading} onClick={() => persistSelection(selected.filter(name => !missingSelected.includes(name)))}>Remove unavailable selections</button>
        </div>}
        {selected?.length === 0 && <div className="scope-warning">No PDFs selected. Choose PDFs or Search all documents.</div>}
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
                          a: ({ children, href }) => {
                            const match = /^#source-(\d+)$/.exec(href || "");
                            const source = match && message.sources?.[Number(match[1]) - 1];
                            return source ? <button className="citation" onClick={() => openSource(source)}>{children}</button> : <span>{children}</span>;
                          }
                        }}
                      >
                        {(message.content || "").replace(/\[Source (\d+)\](?!\()/g, (label, n) =>
                          message.sources?.[Number(n) - 1] ? `[Source ${n}](#source-${n})` : label)}
                      </ReactMarkdown>

                    </div>


                    {/* RETRIEVED SOURCES */}
                    <PerformanceDetails performance={message.performance} />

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

                              <button className="citation" onClick={() => openSource(source)}>
                                Open page {source.page}
                              </button>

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

          {provisional && <div className="provisional" aria-label="Provisional response">
            <strong>Provisional response · awaiting source validation</strong>
            <div>{provisional}</div>
          </div>}

          {busy && (

            <div className="loading">

              <Loader2
                size={19}
                className="spinner"
              />

              {stage || 'Processing locally...'}
              {generating && <button className="stop-generation" onClick={stopGeneration}>Stop generation</button>}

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

                {selected === null ? "Searching all indexed documents"
                  : selected.length ? `${selected.length} selected PDFs only` : "No PDFs selected"}

              </span>


              <button
                type="submit"
                className="send-button"
                disabled={
                  !question.trim() ||
                  busy ||
                  historyLoading ||
                  missingSelected.length > 0 || selected?.length === 0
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
            Follow-up memory stays within this chat and document scope.
            Verify AI answers against the
            original documents.
          </p>

        </footer>

        </>}

      </main>
      {viewer && <aside className={`pdf-panel ${viewerExpanded ? "expanded" : ""}`} aria-label="PDF viewer">
        <div className="pdf-toolbar">
          <strong>{displayName(viewer.document)}</strong>
          <button onClick={() => setViewerExpanded(value => !value)}>{viewerExpanded ? "Split view" : "Expand"}</button>
          <button aria-label="Close PDF viewer" onClick={() => { viewerRequest.current++; setViewer(null); }}><X size={16} /></button>
        </div>
        <div className="pdf-toolbar">
          <button disabled={viewer.page <= 1} onClick={() => updateViewer({ page: viewer.page - 1 })}>Previous</button>
          <label>Page <input aria-label="PDF page" type="number" min="1" max={viewer.pageCount} value={viewer.page} onChange={e => updateViewer({ page: Math.max(1, Math.min(viewer.pageCount, Number(e.target.value) || 1)) })} /> / {viewer.pageCount}</label>
          <button disabled={viewer.page >= viewer.pageCount} onClick={() => updateViewer({ page: viewer.page + 1 })}>Next</button>
          <select aria-label="PDF zoom" value={viewer.zoom} onChange={e => updateViewer({ zoom: Number(e.target.value) })}>
            {[50, 75, 100, 125, 150, 200].map(zoom => <option key={zoom} value={zoom}>{zoom}%</option>)}
          </select>
        </div>
        {pageLoading && <div className="loading" role="status">Rendering page {viewer.page}...</div>}
        {pageError && <div className="scope-warning" role="alert">{pageError}</div>}
        <div className="pdf-canvas">
          <img key={`${viewer.document}:${viewer.page}:${viewer.zoom}`} alt={`${displayName(viewer.document)}, page ${viewer.page}`}
            src={`${API}/api/documents/${encodeURIComponent(viewer.document)}/pages/${viewer.page}?zoom=${viewer.zoom}`}
            onLoad={() => setPageLoading(false)} onError={() => { setPageLoading(false); setPageError("Unable to render this PDF page. Try opening the original PDF."); }} />
        </div>
        <small>Rendered locally, one page at a time. <a href={`${API}/api/documents/${encodeURIComponent(viewer.document)}/file#page=${viewer.page}`} target="_blank" rel="noreferrer">Open original PDF</a></small>
      </aside>}
    </div>
  );
}


export default App;
