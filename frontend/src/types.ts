export type Car = {
  id?: string | null;
  slug: string;
  brand: string;
  model: string;
  display_name: string;
  body_type?: string | null;
  price_min_lakh: number;
  price_max_lakh: number;
  fuel_types: string[];
  transmissions: string[];
  seating_capacity?: number | null;
  engine_min_cc?: number | null;
  engine_max_cc?: number | null;
  mileage_min_kmpl?: number | null;
  mileage_max_kmpl?: number | null;
  power_min_bhp?: number | null;
  power_max_bhp?: number | null;
  drive_type?: string | null;
  features: string[];
  specifications: Record<string, unknown>;
  summary?: string | null;
  image_url?: string | null;
  source_url: string;
  scraped_at: string;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  cars?: Car[];
  sources?: { label: string; url: string; scraped_at: string }[];
  usedLlm?: boolean;
};

export type ChatResponse = {
  answer: string;
  intent: "search" | "details" | "compare" | "recommend" | "general";
  cars: Car[];
  sources: { label: string; url: string; scraped_at: string }[];
  used_llm: boolean;
};

