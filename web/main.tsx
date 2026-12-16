import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowLeftRight,
  ArrowRight,
  ChevronRight,
  CloudUpload,
  FileSpreadsheet,
  Inbox,
  ListChecks,
  Plus,
  RefreshCw,
  Search,
  Table2,
  X,
} from "lucide-react";
import { api, date, detailUrl, rub, status, type Full, type Row } from "./data";
import { Exchange } from "./Exchange";
import { Review } from "./Review";
import "@fontsource-variable/inter/index.css";
import "./ui.css";

function App() {
  const [rows, setRows] = useState<Row[]>([]);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState(location.hash.slice(1) || "inbox");
  const [item, setItem] = useState<Full>();
  const [version, refresh] = useState(0);
  const [network, setNetwork] = useState("");
  const [notice, setNotice] = useState("");
  const [filter, setFilter] = useState("Все");
  const [search, setSearch] = useState("");
  const [training, setTraining] = useState(false);
  const [uploading, setUploading] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const registry = tab === "registry";
  const exchange = tab === "exchange";
  const review = tab !== "inbox" && !registry && !exchange;
  const active = rows.find((v) => v.id === tab);
  function go(to: string) {
    location.hash = to;
    setTab(to);
  }
  useEffect(() => {
    const change = () => setTab(location.hash.slice(1) || "inbox");
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    let timer: number;
    async function list() {
      let wait = 4000;
      try {
        const data = await api<Row[]>("documents", { signal: abort.signal });
        if (abort.signal.aborted) return;
        setRows(data);
        setLoading(false);
        setNetwork("");
        if (
          data.some(
            (r) => r.processing === "running" || r.processing === "queued",
          )
        )
          wait = 650;
      } catch {
        if (!abort.signal.aborted)
          setNetwork("Нет связи с сервером. Восстанавливаем соединение…");
      }
      if (!abort.signal.aborted) timer = window.setTimeout(list, wait);
    }
    void list();
    return () => {
      abort.abort();
      clearTimeout(timer);
    };
  }, [version]);
  const stage = active?.processing;
  useEffect(() => {
    if (!review) return;
    const abort = new AbortController();
    api<Full>(detailUrl(tab), { signal: abort.signal })
      .then((d) => {
        if (!abort.signal.aborted) setItem(d);
      })
      .catch((e) => {
        if (!abort.signal.aborted) setNotice(e.message);
      });
    return () => abort.abort();
  }, [tab, review, stage, version]);
  function choose(demo = false) {
    setTraining(demo);
    if (input.current) {
      input.current.multiple = !demo;
      input.current.click();
    }
  }
  async function upload(files: File[], demo: boolean) {
    if (!files.length) return;
    setUploading(true);
    setTraining(false);
    setNotice("");
    const failures: string[] = [];
    const repeats: string[] = [];
    let first = "";
    for (const file of files) {
      try {
        const body = new FormData();
        body.append("file", file);
        const result = await api<{ id: string; duplicate: boolean }>(
          "documents?training=" + demo,
          { method: "POST", body },
        );
        first ||= result.id;
        if (result.duplicate) {
          repeats.push(result.id);
          failures.push(file.name + " · Точный повтор. Оригинал уже загружен.");
        }
      } catch (e) {
        failures.push(file.name + " · " + (e as Error).message);
      }
    }
    setNotice(failures.join(" "));
    setUploading(false);
    refresh((v) => v + 1);
    if (first) {
      setSearch("");
      setFilter("Все");
      go(
        files.length === 1
          ? first
          : repeats.length === 1
            ? repeats[0]
            : "inbox",
      );
    }
  }
  const visible = rows.filter(
    (r) =>
      (registry
        ? r.decision === "approved"
        : filter === "Все" || filter === status(r)) &&
      [r.vendor, r.number, r.filename, date(r.date)]
        .join(" ")
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const attention = rows.filter(
    (r) =>
      r.decision === "pending" && r.processing === "ready" && r.issues?.length,
  );
  const next = attention.find((r) => r.id !== tab);
  const last = item?.id || attention[0]?.id || rows[0]?.id;
  const count = rows.filter((r) => r.decision === "pending").length;
  return (
    <main
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (!exchange && !uploading)
          void upload([...e.dataTransfer.files], false);
      }}
    >
      <header>
        <button className="brand" onClick={() => go("inbox")}>
          <img alt="" src="/mark.svg" />
          DocuFlow
        </button>
        <nav>
          <button
            className={tab === "inbox" ? "active" : ""}
            onClick={() => go("inbox")}
          >
            <Inbox />
            Входящие{!!count && <span>{count}</span>}
          </button>
          {last && (
            <button className={review ? "active" : ""} onClick={() => go(last)}>
              <ListChecks />
              Сверка
            </button>
          )}
          <button
            className={registry ? "active" : ""}
            onClick={() => go("registry")}
          >
            <Table2 />
            Реестр
          </button>
          <button
            className={exchange ? "active" : ""}
            onClick={() => go("exchange")}
          >
            <ArrowLeftRight />
            Обмен
          </button>
        </nav>
        <div className="push" />
        <input
          hidden
          ref={input}
          type="file"
          accept=".pdf,.jpg,.jpeg,.png"
          multiple={!training}
          onChange={(e) => {
            void upload(Array.from(e.target.files || []), training);
            e.target.value = "";
          }}
        />
        <button
          className="primary upload"
          disabled={uploading}
          onClick={() => choose()}
        >
          <Plus />
          {uploading ? "Загрузка…" : "Загрузить"}
        </button>
        <div className="avatar" title="Бухгалтер · локальный режим">
          ВФ
        </div>
      </header>
      {(notice || network) && (
        <div className="notice" role="status">
          {network || notice}
          {!network && (
            <button onClick={() => setNotice("")} title="Скрыть">
              <X />
            </button>
          )}
        </div>
      )}
      {exchange ? (
        <Exchange go={go} />
      ) : review ? (
        item?.id === tab ? (
          <Review
            key={item.id + item.processing}
            item={item}
            select={go}
            next={next?.id}
            back={() => go("inbox")}
            save={(v) => {
              setItem(v);
              refresh((n) => n + 1);
            }}
            refresh={() => refresh((n) => n + 1)}
          />
        ) : (
          <div className="empty">Открываем счёт…</div>
        )
      ) : (
        <section className="queue">
          <div className="wide">
            <div className="queueHead">
              <div>
                <h1>{registry ? "Реестр" : "Входящие"}</h1>
                <p>
                  {registry
                    ? "Подтверждено · " +
                      visible.length +
                      " на " +
                      rub(visible.reduce((a, r) => a + (r.total || 0), 0))
                    : "Сверка счетов с согласованным прайсом"}
                </p>
              </div>
              <div className="push" />
              {registry
                ? visible.length > 0 && (
                    <a
                      className="primary"
                      href={
                        "/api/registry.xlsx?ids=" +
                        visible.map((r) => r.id).join(",")
                      }
                      download
                    >
                      <FileSpreadsheet />
                      Скачать Excel · {visible.length}
                    </a>
                  )
                : attention.length > 0 && (
                    <button
                      className="outline"
                      onClick={() => go(attention[0].id)}
                    >
                      К спорному счёту
                      <ArrowRight />
                    </button>
                  )}
            </div>
            {!registry && (
              <div className="drop">
                <button onClick={() => choose()} disabled={uploading}>
                  <CloudUpload size={30} />
                  <span>
                    <b>Перетащите счета или выберите файлы</b>
                    <small>PDF, JPEG, PNG · до 12 МБ и 6 страниц</small>
                  </span>
                </button>
                <button
                  disabled={uploading}
                  onClick={() => choose(true)}
                  className="outline"
                  title="Добавить 500 ₽ к кандидату итога после извлечения. Выберите скан D02 на чистой базе."
                >
                  Учебный пример · ошибка OCR
                </button>
              </div>
            )}
            <div className="filters">
              <label>
                <Search />
                <input
                  placeholder="Найти счёт или поставщика"
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              {!registry && (
                <select
                  aria-label="Статус"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  {Array.from(
                    new Set(["Все", filter, ...rows.map(status)]),
                  ).map((t) => (
                    <option key={t} value={t}>
                      {t === "Все" ? "Все статусы" : t}
                    </option>
                  ))}
                </select>
              )}
              <button
                title="Обновить"
                className="icon outline"
                onClick={() => refresh((n) => n + 1)}
              >
                <RefreshCw />
              </button>
            </div>
            <div className="listing">
              <div className="entry headings">
                <span>Поставщик</span>
                <span>Счёт и дата</span>
                <span>Сумма</span>
                <span>Статус</span>
                <span>Результат сверки</span>
              </div>
              {visible.map((r) => (
                <button
                  key={r.id}
                  className="entry"
                  onClick={() => go(r.id)}
                  data-id={r.id}
                >
                  <div>
                    <b>{r.vendor || "—"}</b>
                    <small>{r.filename}</small>
                  </div>
                  <div>
                    {r.number ? "№ " + r.number : "—"}
                    <small>{date(r.date)}</small>
                  </div>
                  <strong>{rub(r.total)}</strong>
                  <span
                    className={
                      "badge " +
                      (r.decision === "pending" && r.issues?.length
                        ? "attention"
                        : r.decision)
                    }
                  >
                    {status(r)}
                  </span>
                  <span className="why">
                    {r.error ||
                      r.issues?.[0]?.reason ||
                      (r.processing === "ready"
                        ? "Расхождений нет"
                        : "Попытка " + r.attempt)}
                  </span>
                  <ChevronRight />
                </button>
              ))}
              {!visible.length && (
                <div className="empty">
                  <Inbox size={32} />
                  <h3>
                    {loading
                      ? "Загрузка…"
                      : search || (filter !== "Все" && !registry)
                        ? "Ничего не найдено"
                        : registry
                          ? "Пока нет подтверждённых счетов"
                          : "Загрузите первый счёт"}
                  </h3>
                </div>
              )}
            </div>
            <div className="foot">
              Самостоятельный демонстрационный проект · Синтетические данные
            </div>
          </div>
        </section>
      )}
    </main>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
