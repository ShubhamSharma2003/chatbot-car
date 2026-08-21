import type { Car, ChatResponse, Message } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? "The service could not complete this request.");
  }
  return response.json() as Promise<T>;
}

export function getCars(): Promise<Car[]> {
  return request<Car[]>("/api/cars");
}

export function sendChat(message: string, history: Message[]): Promise<ChatResponse> {
  return request<ChatResponse>("/api/chat", {
    method: "POST",
    body: JSON.stringify({
      message,
      history: history.slice(-10).map(({ role, content }) => ({ role, content })),
    }),
  });
}

export function compareCars(names: string[]): Promise<Car[]> {
  return request<Car[]>("/api/compare", {
    method: "POST",
    body: JSON.stringify({ car_names: names }),
  });
}

