import { ChangeEvent, FormEvent, useMemo, useState } from "react";
import { FileText, Loader2, Send, Upload, X } from "lucide-react";
import { sendChatQuestion } from "./api";
import type { ChatResponse, RelatedDocument } from "./types";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  response?: ChatResponse;
  files?: string[];
}

const MAX_UPLOAD_FILES = 5;
const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;

function formatScore(score: number) {
  return `${Math.round(score * 100)}%`;
}

function formatFileSize(bytes: number) {
  return `${Math.round((bytes / 1024 / 1024) * 10) / 10} MB`;
}

function formatEvidenceStatus(response: ChatResponse) {
  const { evidence_summary: summary } = response;
  if (summary.status === "document_evidence_found") {
    return `${summary.retrieved_document_count}/${summary.uploaded_document_count} documents matched`;
  }
  if (summary.status === "documents_uploaded_but_no_matches") {
    return `${summary.uploaded_document_count} documents uploaded, no matches`;
  }
  return "No uploaded documents";
}

function isPdfFile(file: File) {
  return (
    file.name.toLowerCase().endsWith(".pdf") &&
    ["", "application/pdf", "application/octet-stream"].includes(file.type)
  );
}

function getFileKey(file: File) {
  return `${file.name}-${file.size}-${file.lastModified}`;
}

function appendUniqueFiles(currentFiles: File[], selectedFiles: File[]) {
  const currentKeys = new Set(currentFiles.map(getFileKey));
  const remainingSlots = MAX_UPLOAD_FILES - currentFiles.length;
  const additions = selectedFiles
    .filter((file) => !currentKeys.has(getFileKey(file)))
    .slice(0, Math.max(remainingSlots, 0));
  return [...currentFiles, ...additions];
}

function validateSelectedFiles(currentFiles: File[], selectedFiles: File[]) {
  const invalidFile = selectedFiles.find((file) => !isPdfFile(file));
  if (invalidFile) {
    return `${invalidFile.name} is not a PDF file.`;
  }

  const oversizedFile = selectedFiles.find((file) => file.size > MAX_UPLOAD_BYTES);
  if (oversizedFile) {
    return `${oversizedFile.name} exceeds the ${formatFileSize(MAX_UPLOAD_BYTES)} limit.`;
  }

  const currentKeys = new Set(currentFiles.map(getFileKey));
  const newFileCount = selectedFiles.filter((file) => !currentKeys.has(getFileKey(file))).length;
  if (currentFiles.length + newFileCount > MAX_UPLOAD_FILES) {
    return `You can attach up to ${MAX_UPLOAD_FILES} PDF files.`;
  }

  return null;
}

function RelatedDocuments({ documents }: { documents: RelatedDocument[] }) {
  const [open, setOpen] = useState(false);

  if (documents.length === 0) {
    return <p className="empty-related">No related documents for this answer.</p>;
  }

  return (
    <section className="related-panel">
      <button className="related-toggle" type="button" onClick={() => setOpen((value) => !value)}>
        <FileText size={18} aria-hidden="true" />
        <span>{open ? "Hide" : "Show"} related documents</span>
        <strong>{documents.length}</strong>
      </button>
      {open && (
        <div className="related-list" aria-label="Related documents">
          {documents.map((document) => (
            <article className="related-item" key={document.document_id}>
              <div className="related-heading">
                <span>{document.filename}{document.page_number ? ` - page ${document.page_number}` : ""}</span>
                <strong>{formatScore(document.score)}</strong>
              </div>
              <p>{document.snippet}</p>
              <div className="match-summary" aria-label={`Matched terms for ${document.filename}`}>
                <span>{document.match_count} matches</span>
                {document.matched_terms.map((term) => (
                  <span className="matched-term" key={term}>
                    {term}
                  </span>
                ))}
              </div>
              <small>{document.reason}</small>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export default function App() {
  const [question, setQuestion] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedFileNames = useMemo(() => files.map((file) => file.name), [files]);
  const canSubmit = question.trim().length > 0 && !isSubmitting;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit) {
      return;
    }

    const userMessage: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: question.trim(),
      files: selectedFileNames
    };
    setMessages((current) => [...current, userMessage]);
    setQuestion("");
    setError(null);
    setIsSubmitting(true);

    try {
      const response = await sendChatQuestion({ question: userMessage.content, files });
      setMessages((current) => [
        ...current,
        {
          id: response.request_id,
          role: "assistant",
          content: response.answer,
          response
        }
      ]);
      setFiles([]);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unexpected error");
    } finally {
      setIsSubmitting(false);
    }
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const selectedFiles = Array.from(event.target.files ?? []);
    const validationError = validateSelectedFiles(files, selectedFiles);
    if (validationError) {
      setError(validationError);
    } else {
      setError(null);
      setFiles((current) => appendUniqueFiles(current, selectedFiles));
    }
    event.target.value = "";
  }

  function handleRemoveFile(file: File) {
    setError(null);
    setFiles((current) => current.filter((item) => item !== file));
  }

  return (
    <main className="app-shell">
      <section className="workspace" aria-label="Chat workspace">
        <header className="topbar">
          <div>
            <p>Document QA demo</p>
            <h1>Fact-checking chatbot</h1>
          </div>
          <span className="status-pill">Mock LLM ready</span>
        </header>

        <div className="chat-surface" aria-live="polite">
          {messages.length === 0 ? (
            <div className="empty-state">
              <h2>Ask a question and attach PDFs for evidence-aware context.</h2>
              <p>The backend returns deterministic answers plus document metadata for review.</p>
            </div>
          ) : (
            messages.map((message) => (
              <article className={`message message-${message.role}`} key={message.id}>
                <div className="message-bubble">
                  <p>{message.content}</p>
                  {message.files && message.files.length > 0 && (
                    <div className="file-chips" aria-label="Attached files">
                      {message.files.map((file) => (
                        <span key={file}>{file}</span>
                      ))}
                    </div>
                  )}
                  {message.response && (
                    <>
                      <div className="response-meta">
                        <span>{message.response.cache_hit ? "Cache hit" : "Cache miss / generated"}</span>
                        <span>{message.response.processing_steps.join(" -> ")}</span>
                        <span>{formatEvidenceStatus(message.response)}</span>
                      </div>
                      <RelatedDocuments documents={message.response.related_documents} />
                    </>
                  )}
                </div>
              </article>
            ))
          )}
          {isSubmitting && (
            <div className="loading-row" role="status">
              <Loader2 className="spin" size={18} aria-hidden="true" />
              Generating answer
            </div>
          )}
        </div>

        <form className="composer" onSubmit={handleSubmit}>
          {error && <div className="error-banner">{error}</div>}
          {files.length > 0 && (
            <div className="selected-files" aria-label={`Selected PDF files, ${files.length} of ${MAX_UPLOAD_FILES}`}>
              {files.map((file) => (
                <span key={getFileKey(file)}>
                  {file.name}
                  <button
                    aria-label={`Remove ${file.name}`}
                    type="button"
                    onClick={() => handleRemoveFile(file)}
                  >
                    <X size={14} aria-hidden="true" />
                  </button>
                </span>
              ))}
            </div>
          )}
          <div className="upload-limits">Up to {MAX_UPLOAD_FILES} PDFs, {formatFileSize(MAX_UPLOAD_BYTES)} each.</div>
          <div className="composer-row">
            <label className="upload-button" htmlFor="pdf-upload">
              <Upload size={18} aria-hidden="true" />
              <span>PDF</span>
            </label>
            <input
              id="pdf-upload"
              aria-label="Upload PDF files"
              accept="application/pdf,.pdf"
              multiple
              type="file"
              onChange={handleFileChange}
            />
            <textarea
              aria-label="Question"
              placeholder="Ask a question about your documents..."
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              rows={2}
            />
            <button className="send-button" type="submit" disabled={!canSubmit}>
              <Send size={18} aria-hidden="true" />
              <span>Send</span>
            </button>
          </div>
        </form>
      </section>
    </main>
  );
}
