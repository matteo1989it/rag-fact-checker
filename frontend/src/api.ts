import type { ChatJobCreateResponse, ChatJobResponse, ChatResponse } from "./types";

const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "";
const apiBaseUrl = configuredBaseUrl.replace(/\/$/, "");

function buildChatForm(params: { question: string; files: File[]; userId?: string }) {
  const form = new FormData();
  form.append("question", params.question);
  if (params.userId) {
    form.append("user_id", params.userId);
  }
  params.files.forEach((file) => form.append("files", file));
  return form;
}

async function parseApiResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) {
        detail = payload.detail;
      }
    } catch {
      // Keep the generic message if the backend did not return JSON.
    }
    throw new Error(detail);
  }

  return (await response.json()) as T;
}

export async function sendChatQuestion(params: {
  question: string;
  files: File[];
  userId?: string;
}): Promise<ChatResponse> {
  const response = await fetch(`${apiBaseUrl}/api/chat`, {
    method: "POST",
    body: buildChatForm(params)
  });

  return parseApiResponse<ChatResponse>(response);
}

export async function submitChatJob(params: {
  question: string;
  files: File[];
  userId?: string;
}): Promise<ChatJobCreateResponse> {
  const response = await fetch(`${apiBaseUrl}/api/chat/jobs`, {
    method: "POST",
    body: buildChatForm(params)
  });

  return parseApiResponse<ChatJobCreateResponse>(response);
}

export async function getChatJob(statusUrl: string): Promise<ChatJobResponse> {
  const response = await fetch(`${apiBaseUrl}${statusUrl}`);
  return parseApiResponse<ChatJobResponse>(response);
}
