import {
  ArrowRight,
  Bot,
  CarFront,
  Check,
  ChevronDown,
  ExternalLink,
  Fuel,
  Gauge,
  GitCompareArrows,
  Menu,
  MessageCircleMore,
  Plus,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { getCars, sendChat } from "./api";
import type { Car, Message } from "./types";

const STARTERS = [
  {
    icon: Search,
    eyebrow: "SEARCH",
    title: "Find cars under ₹10 lakh",
    prompt: "Show me cars under 10 lakh with good mileage.",
  },
  {
    icon: GitCompareArrows,
    eyebrow: "COMPARE",
    title: "Brezza vs Nexon",
    prompt: "Compare Maruti Suzuki Brezza and Tata Nexon.",
  },
  {
    icon: Sparkles,
    eyebrow: "RECOMMEND",
    title: "Pick a family car",
    prompt: "Recommend a comfortable automatic family car under 15 lakh.",
  },
];

const WELCOME: Message = {
  id: "welcome",
  role: "assistant",
  content:
    "Hi, I’m Motora. Tell me your budget and what matters most—space, mileage, performance, or everyday convenience—and I’ll build a grounded shortlist.",
};

function formatPrice(car: Car) {
  if (car.price_min_lakh === car.price_max_lakh) {
    return `₹${car.price_min_lakh.toFixed(2)} lakh`;
  }
  return `₹${car.price_min_lakh.toFixed(2)}–${car.price_max_lakh.toFixed(2)} lakh`;
}

function timeLabel(date: string) {
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(new Date(date));
}

function CarResultCard({
  car,
  selected,
  onToggle,
}: {
  car: Car;
  selected: boolean;
  onToggle: (car: Car) => void;
}) {
  return (
    <article className="result-card">
      <div className="result-card__image">
        {car.image_url ? (
          <img src={car.image_url} alt={car.display_name} loading="lazy" />
        ) : (
          <CarFront size={40} />
        )}
        <span>{car.body_type ?? "CAR"}</span>
      </div>
      <div className="result-card__body">
        <div className="result-card__heading">
          <div>
            <small>{car.brand}</small>
            <h4>{car.model}</h4>
          </div>
          <button
            className={`compare-toggle ${selected ? "is-selected" : ""}`}
            onClick={() => onToggle(car)}
            aria-label={selected ? "Remove from comparison" : "Add to comparison"}
          >
            {selected ? <Check size={15} /> : <Plus size={15} />}
          </button>
        </div>
        <strong className="price">{formatPrice(car)}</strong>
        <span className="price-note">Ex-showroom</span>
        <div className="spec-row">
          <span>
            <Fuel size={14} />
            {car.fuel_types.slice(0, 2).join(" / ") || "—"}
          </span>
          <span>
            <Gauge size={14} />
            {car.mileage_max_kmpl ? `${car.mileage_max_kmpl} kmpl` : "—"}
          </span>
          <span>
            <Users size={14} />
            {car.seating_capacity ?? "—"} seats
          </span>
        </div>
      </div>
    </article>
  );
}

function MessageBubble({
  message,
  selected,
  onToggle,
}: {
  message: Message;
  selected: Set<string>;
  onToggle: (car: Car) => void;
}) {
  const isAssistant = message.role === "assistant";
  return (
    <div className={`message ${isAssistant ? "assistant" : "user"}`}>
      {isAssistant && (
        <div className="message-avatar">
          <Bot size={17} />
        </div>
      )}
      <div className="message-content">
        <div className="bubble">
          {message.content.split("\n").map((line, index) => (
            <p key={`${message.id}-${index}`}>{line || "\u00A0"}</p>
          ))}
        </div>
        {message.cars && message.cars.length > 0 && (
          <div className="result-grid">
            {message.cars.slice(0, 5).map((car) => (
              <CarResultCard
                key={car.slug}
                car={car}
                selected={selected.has(car.slug)}
                onToggle={onToggle}
              />
            ))}
          </div>
        )}
        {isAssistant && message.sources && message.sources.length > 0 && (
          <div className="source-line">
            <ShieldCheck size={14} />
            <span>Grounded in {message.sources.length} saved source record(s)</span>
            <a href={message.sources[0].url} target="_blank" rel="noreferrer">
              Source <ExternalLink size={12} />
            </a>
          </div>
        )}
      </div>
    </div>
  );
}

function ComparisonDrawer({
  cars,
  onRemove,
  onAsk,
}: {
  cars: Car[];
  onRemove: (car: Car) => void;
  onAsk: () => void;
}) {
  if (!cars.length) return null;
  return (
    <div className="compare-drawer">
      <div>
        <span className="compare-drawer__label">
          <GitCompareArrows size={15} /> Compare tray
        </span>
        <div className="compare-chips">
          {cars.map((car) => (
            <button key={car.slug} onClick={() => onRemove(car)}>
              {car.model} <X size={13} />
            </button>
          ))}
        </div>
      </div>
      <button className="primary-button" disabled={cars.length < 2} onClick={onAsk}>
        Compare {cars.length > 1 ? cars.length : ""}
        <ArrowRight size={16} />
      </button>
    </div>
  );
}

export default function App() {
  const [cars, setCars] = useState<Car[]>([]);
  const [messages, setMessages] = useState<Message[]>([WELCOME]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [catalogError, setCatalogError] = useState("");
  const [query, setQuery] = useState("");
  const [selectedCars, setSelectedCars] = useState<Car[]>([]);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getCars()
      .then(setCars)
      .catch((error: Error) => setCatalogError(error.message))
      .finally(() => setCatalogLoading(false));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, loading]);

  const filteredCars = useMemo(() => {
    const needle = query.toLowerCase().trim();
    if (!needle) return cars;
    return cars.filter((car) =>
      [car.display_name, car.brand, car.body_type, ...car.fuel_types]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(needle)),
    );
  }, [cars, query]);

  const selectedSet = useMemo(
    () => new Set(selectedCars.map((car) => car.slug)),
    [selectedCars],
  );

  function toggleCompare(car: Car) {
    setSelectedCars((current) => {
      if (current.some((item) => item.slug === car.slug)) {
        return current.filter((item) => item.slug !== car.slug);
      }
      return [...current.slice(-2), car];
    });
  }

  async function ask(text: string) {
    const trimmed = text.trim();
    if (!trimmed || loading) return;

    const userMessage: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: trimmed,
    };
    const history = [...messages, userMessage];
    setMessages(history);
    setInput("");
    setLoading(true);
    try {
      const response = await sendChat(trimmed, messages);
      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: response.answer,
          cars: response.cars,
          sources: response.sources,
          usedLlm: response.used_llm,
        },
      ]);
    } catch (error) {
      setMessages((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content:
            error instanceof Error
              ? `I couldn’t complete that request: ${error.message}`
              : "I couldn’t reach the service. Please try again.",
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(input);
  }

  function askComparison() {
    void ask(`Compare ${selectedCars.map((car) => car.display_name).join(" and ")}.`);
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <button
          className="mobile-menu"
          aria-label="Open car catalogue"
          onClick={() => setSidebarOpen(true)}
        >
          <Menu size={20} />
        </button>
        <a className="brand-lockup" href="/">
          <span className="brand-mark">
            <CarFront size={21} />
          </span>
          <span>
            <b>motora</b>
            <small>BUY SMARTER</small>
          </span>
        </a>
        <div className="topbar__status">
          <span className="live-dot" />
          Grounded catalogue
          <span className="topbar__count">{cars.length || "20"} cars</span>
        </div>
      </header>

      <aside className={`catalog ${sidebarOpen ? "is-open" : ""}`}>
        <div className="catalog__mobile-head">
          <b>Explore cars</b>
          <button
            aria-label="Close car catalogue"
            onClick={() => setSidebarOpen(false)}
          >
            <X size={19} />
          </button>
        </div>
        <div className="catalog__header">
          <div>
            <span className="section-kicker">SAVED CATALOGUE</span>
            <h2>Explore cars</h2>
          </div>
          <span className="catalog-count">{filteredCars.length}</span>
        </div>
        <label className="search-field">
          <Search size={17} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search model or brand"
          />
        </label>
        <div className="catalog-list">
          {catalogLoading &&
            Array.from({ length: 5 }).map((_, index) => (
              <div className="catalog-card skeleton" key={index} />
            ))}
          {catalogError && (
            <div className="catalog-error">
              <RefreshCw size={19} />
              <p>{catalogError}</p>
            </div>
          )}
          {!catalogLoading &&
            filteredCars.map((car) => (
              <button
                className="catalog-card"
                key={car.slug}
                onClick={() => {
                  setSidebarOpen(false);
                  void ask(`Tell me about the ${car.display_name}.`);
                }}
              >
                <span className="catalog-card__thumb">
                  {car.image_url ? (
                    <img src={car.image_url} alt="" loading="lazy" />
                  ) : (
                    <CarFront size={23} />
                  )}
                </span>
                <span className="catalog-card__text">
                  <small>{car.brand}</small>
                  <b>{car.model}</b>
                  <em>{formatPrice(car)}</em>
                </span>
                <ChevronDown className="card-arrow" size={16} />
              </button>
            ))}
        </div>
        <div className="catalog__footer">
          <ShieldCheck size={16} />
          <span>
            Saved data
            <small>No live scraping during chat</small>
          </span>
        </div>
      </aside>

      <main className="chat">
        <section className="chat__hero">
          <span className="section-kicker">YOUR CAR BUYING COPILOT</span>
          <h1>
            Make the right move.
            <br />
            <span>Backed by facts.</span>
          </h1>
          <p>
            Search, compare, and shortlist without opening twenty tabs. Every
            answer stays grounded in the saved catalogue.
          </p>
          <div className="starter-grid">
            {STARTERS.map(({ icon: Icon, eyebrow, title, prompt }) => (
              <button key={title} onClick={() => void ask(prompt)}>
                <span className="starter-icon">
                  <Icon size={18} />
                </span>
                <span>
                  <small>{eyebrow}</small>
                  <b>{title}</b>
                </span>
                <ArrowRight size={16} />
              </button>
            ))}
          </div>
        </section>

        <section className="conversation" aria-live="polite">
          {messages.map((message) => (
            <MessageBubble
              key={message.id}
              message={message}
              selected={selectedSet}
              onToggle={toggleCompare}
            />
          ))}
          {loading && (
            <div className="message assistant">
              <div className="message-avatar">
                <Bot size={17} />
              </div>
              <div className="thinking">
                <i />
                <i />
                <i />
                <span>Checking the saved catalogue</span>
              </div>
            </div>
          )}
          <div ref={bottomRef} />
        </section>

        <div className="composer-wrap">
          <ComparisonDrawer
            cars={selectedCars}
            onRemove={toggleCompare}
            onAsk={askComparison}
          />
          <form className="composer" onSubmit={submit}>
            <MessageCircleMore size={20} />
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  submit(event);
                }
              }}
              rows={1}
              placeholder="Ask about price, mileage, features, or what fits your needs…"
            />
            <button aria-label="Send message" disabled={!input.trim() || loading}>
              <Send size={18} />
            </button>
          </form>
          <p className="composer-note">
            Prices are ex-showroom. Verify the exact variant and local on-road price before purchase.
          </p>
        </div>
      </main>
    </div>
  );
}
