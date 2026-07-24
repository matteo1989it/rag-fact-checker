import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "./App";

const mockResponse = {
  request_id: "req-1",
  answer: "Risposta mock deterministica per test",
  cache_hit: false,
  related_documents: [
    {
      document_id: "doc-1",
      filename: "source.pdf",
      snippet: "Evidence snippet from the uploaded document.",
      score: 0.82,
      reason: "Matched query terms: evidence, document.",
      matched_terms: ["document", "evidence"],
      match_count: 2,
      page_number: 1,
      chunk_index: 0
    }
  ],
  processing_steps: ["ingestion", "retrieval", "generation", "fact_checking"],
  evidence_summary: {
    status: "document_evidence_found",
    uploaded_document_count: 1,
    retrieved_document_count: 1,
    external_sources_used: false
  }
};

const mockResponseWithoutDocuments = {
  ...mockResponse,
  request_id: "req-2",
  related_documents: [],
  evidence_summary: {
    status: "no_documents_uploaded",
    uploaded_document_count: 0,
    retrieved_document_count: 0,
    external_sources_used: false
  }
};

const mockResponseWithoutMatches = {
  ...mockResponse,
  request_id: "req-3",
  related_documents: [],
  evidence_summary: {
    status: "documents_uploaded_but_no_matches",
    uploaded_document_count: 2,
    retrieved_document_count: 0,
    external_sources_used: false
  }
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("App", () => {
  test("renders the chat workspace", () => {
    render(<App />);

    expect(screen.getByRole("heading", { name: /fact-checking chatbot/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/question/i)).toBeInTheDocument();
  });

  test("sends a question to the backend", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(mockResponse)));
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/question/i), "What is in the document?");
    await user.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Risposta mock deterministica per test/i)).toBeInTheDocument();
    expect(screen.getByText(/cache miss \/ generated/i)).toBeInTheDocument();
    expect(screen.getByText(/1\/1 documents matched/i)).toBeInTheDocument();
  });

  test("uploads a PDF with the question", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(mockResponse)));
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);
    const file = new File(["%PDF-1.4"], "source.pdf", { type: "application/pdf" });

    await user.upload(screen.getByLabelText(/upload pdf files/i), file);
    expect(screen.getByText("source.pdf")).toBeInTheDocument();
    await user.type(screen.getByLabelText(/question/i), "Summarize it");
    await user.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const body = fetchMock.mock.calls[0][1].body as FormData;
    expect(body.get("question")).toBe("Summarize it");
    expect(body.get("files")).toBe(file);
  });

  test("adds PDFs selected in separate uploads", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(mockResponse)));
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);
    const firstFile = new File(["%PDF-1.4 first"], "first.pdf", { type: "application/pdf" });
    const secondFile = new File(["%PDF-1.4 second"], "second.pdf", { type: "application/pdf" });
    const input = screen.getByLabelText(/upload pdf files/i);

    await user.upload(input, firstFile);
    await user.upload(input, secondFile);

    expect(screen.getByText("first.pdf")).toBeInTheDocument();
    expect(screen.getByText("second.pdf")).toBeInTheDocument();
    await user.type(screen.getByLabelText(/question/i), "Compare them");
    await user.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const body = fetchMock.mock.calls[0][1].body as FormData;
    expect(body.getAll("files")).toEqual([firstFile, secondFile]);
  });

  test("rejects more than five selected PDFs", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(mockResponse)));
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);
    const input = screen.getByLabelText(/upload pdf files/i);
    const files = Array.from(
      { length: 6 },
      (_, index) => new File(["%PDF-1.4"], `source-${index + 1}.pdf`, { type: "application/pdf" })
    );

    await user.upload(input, files);

    expect(screen.getByText(/you can attach up to 5 pdf files/i)).toBeInTheDocument();
    expect(screen.queryByText("source-1.pdf")).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test("rejects a PDF larger than the upload limit", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(mockResponse)));
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(<App />);
    const oversizedFile = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "large.pdf", {
      type: "application/pdf"
    });

    await user.upload(screen.getByLabelText(/upload pdf files/i), oversizedFile);

    expect(screen.getByText(/large\.pdf exceeds the 5 mb limit/i)).toBeInTheDocument();
    expect(screen.queryByText("large.pdf")).not.toBeInTheDocument();
  });

  test("opens the related documents section", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(mockResponse))));
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/question/i), "Give me evidence");
    await user.click(screen.getByRole("button", { name: /send/i }));
    await user.click(await screen.findByRole("button", { name: /show related documents/i }));

    expect(screen.getByLabelText(/related documents/i)).toBeInTheDocument();
    expect(screen.getByText(/Evidence snippet/i)).toBeInTheDocument();
    expect(screen.getByText(/2 matches/i)).toBeInTheDocument();
    expect(screen.getByText("evidence")).toBeInTheDocument();
  });

  test("shows an empty related documents state", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify(mockResponseWithoutDocuments)))
    );
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/question/i), "Question without matching documents");
    await user.click(screen.getByRole("button", { name: /send/i }));

    expect(await screen.findByText(/no related documents for this answer/i)).toBeInTheDocument();
    expect(screen.getByText(/no uploaded documents/i)).toBeInTheDocument();
  });

  test("shows uploaded documents without matching evidence", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify(mockResponseWithoutMatches)))
    );
    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/question/i), "Question with unrelated documents");
    await user.click(screen.getByRole("button", { name: /send/i }));

    expect(await screen.findByText(/no related documents for this answer/i)).toBeInTheDocument();
    expect(screen.getByText(/2 documents uploaded, no matches/i)).toBeInTheDocument();
  });
});
