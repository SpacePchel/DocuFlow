import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronRight,
  CircleAlert,
  Clock3,
  FileSpreadsheet,
  ListFilter,
  LoaderCircle,
  Plug,
  RefreshCw,
  Sheet,
  Unplug,
  X,
} from "lucide-react";
import { api, rub } from "./data";
import "./exchange.css";

const targets = {
  excel: {
    name: "Excel",
    about: "Книга с реестром и позициями на этом компьютере.",
  },
  sheets: {
    name: "Google Таблицы",
    about: "Общий реестр для команды и согласованные цены.",
  },
  onec: {
    name: "1С:Бухгалтерия",
    about: "Журнал входящих счетов в 1С без проведения.",
  },
};
type Kind = keyof typeof targets;
const keys = Object.keys(targets) as Kind[];
type Link = {
  kind: Kind;
  label: string;
  generation: string;
  automatic: boolean;
  pending: number;
  failed: number;
  done: number;
};
const states = {
  done: "Выгружено",
  running: "Отправка",
  queued: "В очереди",
  failed: "Ошибка",
};
type Job = {
  invoice: string;
  vendor: string;
  number: string;
  kind: Kind;
  total: number;
  state: keyof typeof states;
  updated: string;
  note: string;
  tries: number;
};
type Data = {
  version: string;
  source: string;
  count: number;
  approved: number;
  links: Link[];
  jobs: Job[];
  workbook: boolean;
};
type Preview = {
  base: string;
  token: string;
  count: number;
  changes: {
    vendor: string;
    name: string;
    code: string;
    oldName: string | null;
    before: number | null;
    after: number | null;
  }[];
};
type Modal =
  | {
      type: "paste" | "setup" | "send" | "enable" | "disconnect";
      kind: Kind;
      link?: Link;
      count?: number;
    }
  | { type: "preview"; data: Preview };
const path = "exchange/";
const post = (body?: FormData): RequestInit => ({ method: "POST", body });
function Badge({ kind }: { kind: Kind }) {
  return (
    <div aria-hidden className={"channelIcon " + kind}>
      {kind === "excel" ? (
        <FileSpreadsheet />
      ) : kind === "sheets" ? (
        <Sheet />
      ) : (
        "1С"
      )}
    </div>
  );
}
export function Exchange({ go }: { go: (id: string) => void }) {
  const [data, setData] = useState<Data>();
  const [error, setError] = useState("");
  const [network, setNetwork] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [modal, open] = useState<Modal>();
  const [tick, reload] = useState(0);
  const file = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    let active = true;
    let timer: number;
    async function load() {
      let delay = 6000;
      try {
        const d = await api<Data>("exchange");
        if (!active) return;
        setData(d);
        setNetwork(false);
        if (d.links.some((l) => l.pending)) delay = 1300;
      } catch {
        if (active) setNetwork(true);
      }
      if (active) timer = window.setTimeout(load, delay);
    }
    void load();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [tick]);
  useEffect(() => {
    if (modal) dialog.current?.showModal();
    else dialog.current?.close();
  }, [modal]);
  function show(m?: Modal) {
    setError("");
    setNotice("");
    open(m);
  }
  async function run(fn: () => Promise<string>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      setNotice(await fn());
      reload((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function preview(kind: Kind, source: File | Link) {
    void run(async () => {
      const form = new FormData();
      if (source instanceof File) form.set("file", source);
      else form.set("generation", source.generation);
      const result = await api<Preview>(path + "preview/" + kind, post(form));
      if (!result.changes.length)
        return "Цены и состав прайса совпадают с " + result.base + ".";
      show({ type: "preview", data: result });
      return "";
    });
  }
  function change(link: Link, action: string) {
    void run(async () => {
      await api(path + "links/" + link.kind, {
        ...post(),
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ generation: link.generation, action }),
      });
      show();
      const messages: Record<string, string> = {
        send: "Счета добавлены в очередь.",
        retry: "Повтор запланирован.",
        enable: "Новые подтверждения будут выгружаться автоматически.",
        disable:
          "Автовыгрузка выключена. Уже принятые задания останутся в очереди.",
        disconnect: "Подключение отключено.",
      };
      return targets[link.kind].name + " · " + messages[action];
    });
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!modal) return;
    if (modal.type === "preview") {
      void run(async () => {
        const result = await api<{ version: string }>(
          path + "apply/" + modal.data.token,
          post(),
        );
        show();
        return "Прайс " + result.version + " действует для новых загрузок.";
      });
    } else if (modal.type === "paste") {
      const form = new FormData(e.currentTarget);
      void run(async () => {
        const result = await api<Preview>(path + "preview/paste", post(form));
        if (!result.changes.length) {
          show();
          return "Цены и состав прайса совпадают с " + result.base + ".";
        }
        show({ type: "preview", data: result });
        return "";
      });
    } else if (modal.type === "setup") {
      const form = new FormData(e.currentTarget);
      void run(async () => {
        await api(path + "connect/" + modal.kind, post(form));
        show();
        return (
          targets[modal.kind].name + " подключено. Автовыгрузка выключена."
        );
      });
    } else if (modal.link) change(modal.link, modal.type);
  }
  const sent =
    notice.includes("Счета добавлены в очередь.") &&
    data?.links.every((l) => !l.pending);
  const warning =
    error || (network ? "Сервис недоступен. Повторяем подключение…" : "");
  const label =
    modal &&
    {
      paste: "Сравнить цены",
      setup: "Проверить и подключить",
      enable: "Включить",
      send: "Выгрузить",
      disconnect: "Отключить",
      preview: "Применить прайс",
    }[modal.type];
  return (
    <section className="queue">
      <div className="wide exchange">
        <div className="queueHead">
          <div>
            <h1>Обмен</h1>
            <p>
              Сверяйте цены до согласования и выгружайте подтверждённые счета.
            </p>
          </div>
          <div className="push" />
          <button
            className="quiet"
            onClick={() => reload((v) => v + 1)}
            disabled={busy}
          >
            <RefreshCw />
            Обновить
          </button>
        </div>
        {!modal && (warning || (!sent && notice) || busy) && (
          <div className={"result " + (warning ? "bad" : "")} role="status">
            {warning ? (
              <CircleAlert />
            ) : busy ? (
              <LoaderCircle className="rotor" />
            ) : (
              <Check />
            )}
            {warning || (busy ? "Проверяем данные…" : notice)}
          </div>
        )}
        {data && (
          <>
            <section className="priceBand">
              <div className="priceIcon">
                <ListFilter />
              </div>
              <div>
                <h3>Прайс {data.version}</h3>
                <p>
                  {data.source} · Позиций: {data.count}
                </p>
              </div>
              <div className="push" />
              <a className="quiet" href="/api/exchange/prices.xlsx">
                <ArrowDownToLine />
                Скачать прайс
              </a>
              <button
                className="primary"
                disabled={busy}
                onClick={() => file.current?.click()}
              >
                Сравнить XLSX
                <ArrowRight />
              </button>
              <input
                hidden
                ref={file}
                type="file"
                accept=".xlsx"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) preview("excel", f);
                  e.target.value = "";
                }}
              />
            </section>
            <div className="channels">
              {keys.map((kind) => {
                const t = targets[kind],
                  link = data.links.find((v) => v.kind === kind);
                let count =
                  data.approved -
                  (link ? link.done + link.pending + link.failed : 0);
                if (
                  kind === "excel" &&
                  !data.workbook &&
                  link &&
                  !link.pending &&
                  !link.failed
                )
                  count = data.approved;
                return (
                  <article key={kind}>
                    <div className="row">
                      <Badge kind={kind} />
                      <span className={"lamp " + (link ? "on" : "")}>
                        {link
                          ? kind === "excel"
                            ? "Локально"
                            : "Подключено"
                          : "Не подключено"}
                      </span>
                      {link && kind !== "excel" && (
                        <button
                          className="unplug"
                          title="Отключить"
                          aria-label={"Отключить " + t.name}
                          disabled={busy}
                          onClick={() =>
                            show({ type: "disconnect", kind, link })
                          }
                        >
                          <Unplug />
                        </button>
                      )}
                    </div>
                    <h2>{t.name}</h2>
                    <p>{link && kind !== "excel" ? link.label : t.about}</p>
                    <div className="end">
                      {link ? (
                        <>
                          <div className="channelMeta">
                            <span>Автовыгрузка</span>
                            <button
                              role="switch"
                              aria-label={"Автовыгрузка в " + t.name}
                              aria-checked={link.automatic}
                              className="toggle"
                              disabled={busy}
                              onClick={() =>
                                link.automatic
                                  ? change(link, "disable")
                                  : show({ type: "enable", link, kind })
                              }
                            >
                              <i />
                            </button>
                          </div>
                          <div className="row">
                            {link.failed > 0 ? (
                              <button
                                className="outline try"
                                disabled={busy}
                                onClick={() => change(link, "retry")}
                              >
                                Повторить · {link.failed}
                              </button>
                            ) : (
                              <button
                                className="outline"
                                disabled={busy || count < 1}
                                onClick={() =>
                                  kind === "excel"
                                    ? change(link, "send")
                                    : show({ kind, type: "send", link, count })
                                }
                              >
                                {count > 0
                                  ? (kind === "excel"
                                      ? "Собрать"
                                      : "Выгрузить") +
                                    " · " +
                                    count
                                  : link.pending
                                    ? "В очереди · " + link.pending
                                    : link.done
                                      ? "Выгружено · " + link.done
                                      : "Нет счетов"}
                              </button>
                            )}
                            {kind === "excel" ? (
                              data.workbook && (
                                <a
                                  href="/api/exchange/book.xlsx"
                                  className="minor"
                                >
                                  <ArrowDownToLine />
                                  Книга
                                </a>
                              )
                            ) : (
                              <button
                                className="minor"
                                disabled={busy}
                                onClick={() => preview(kind, link)}
                              >
                                Сверить прайс
                              </button>
                            )}
                          </div>
                        </>
                      ) : (
                        <div className="row">
                          <button
                            className="outline"
                            disabled={busy}
                            onClick={() => show({ type: "setup", kind })}
                          >
                            <Plug />
                            Подключить
                          </button>
                          {kind === "sheets" && (
                            <button
                              className="minor"
                              disabled={busy}
                              onClick={() => show({ type: "paste", kind })}
                            >
                              Вставить прайс
                            </button>
                          )}
                          {kind === "onec" && data.approved > 0 && (
                            <a className="minor" href="/api/exchange/onec.json">
                              <ArrowDownToLine />
                              JSON
                            </a>
                          )}
                        </div>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
            <div className="row logTitle">
              <h2>История выгрузок</h2>
              <div className="push" />
              <button className="minor" onClick={() => go("registry")}>
                В реестр
                <ArrowUpRight />
              </button>
            </div>
            <div className="journal">
              {data.jobs.length ? (
                data.jobs.map((j) => (
                  <button
                    key={j.invoice + j.kind}
                    className={"logItem " + j.state}
                    onClick={() => go(j.invoice)}
                  >
                    <span>
                      <strong>
                        {j.vendor} · № {j.number}
                      </strong>
                      <small>
                        {new Date(j.updated).toLocaleString("ru-RU", {
                          day: "2-digit",
                          month: "short",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </small>
                    </span>
                    <span>{targets[j.kind].name}</span>
                    <b>{rub(j.total)}</b>
                    <span className="jState">
                      {j.state === "done" ? (
                        <Check />
                      ) : j.state === "failed" ? (
                        <CircleAlert />
                      ) : (
                        <Clock3 />
                      )}
                      {states[j.state]}
                      {j.tries > 1 ? " · " + j.tries : ""}
                    </span>
                    <ChevronRight />
                    {j.note && <small className="err">{j.note}</small>}
                  </button>
                ))
              ) : (
                <div className="blankLog">
                  <Clock3 />
                  <div>
                    <strong>Выгрузок пока нет</strong>
                    <p>
                      {data.approved
                        ? "Выберите, куда выгрузить счета из реестра."
                        : "Подтвердите первый счёт на экране сверки."}
                    </p>
                  </div>
                </div>
              )}
            </div>
          </>
        )}
        <dialog
          ref={dialog}
          className={modal?.type === "preview" ? "priceModal" : ""}
          onCancel={(e) => {
            e.preventDefault();
            if (!busy) show();
          }}
        >
          {modal && (
            <form key={modal.type} onSubmit={submit} autoComplete="off">
              <div className="dialogHead">
                <h2>
                  {modal.type === "preview"
                    ? "Изменения к прайсу " + modal.data.base
                    : targets[modal.kind].name}
                </h2>
                <button
                  type="button"
                  disabled={busy}
                  aria-label="Закрыть"
                  onClick={() => show()}
                >
                  <X />
                </button>
              </div>
              {modal.type === "preview" ? (
                <>
                  <p>
                    Прайс заменится целиком. Изменений с учётом удалений —{" "}
                    {modal.data.changes.length}. Останется позиций —{" "}
                    {modal.data.count}. Старые счета сохранят прежние цены.
                  </p>
                  <div className="diff">
                    <div>
                      <small>Поставщик и позиция</small>
                      <small>Сейчас</small>
                      <small>После</small>
                    </div>
                    {modal.data.changes.map((v) => (
                      <div key={v.vendor + "|" + v.code}>
                        <span>
                          {v.vendor} · {v.code}
                          <small>
                            {v.oldName && v.oldName !== v.name
                              ? v.oldName + " → "
                              : ""}
                            {v.name}
                          </small>
                        </span>
                        <span>{rub(v.before)}</span>
                        <strong className={v.after === null ? "err" : ""}>
                          {v.after === null ? "Удаление" : rub(v.after)}
                        </strong>
                      </div>
                    ))}
                  </div>
                </>
              ) : modal.type === "paste" ? (
                <>
                  <p>
                    Скопируйте в Google Таблицах лист «Прайс» вместе с
                    заголовками и вставьте сюда. Нужны четыре столбца из
                    шаблона.
                  </p>
                  <a className="minor" href="/api/exchange/template.xlsx">
                    <ArrowDownToLine />
                    Скачать шаблон
                  </a>
                  <label>
                    Строки прайса
                    <textarea
                      autoFocus
                      required
                      rows={6}
                      name="pasted"
                      placeholder="Вставьте значения с помощью Ctrl + V"
                    />
                  </label>
                </>
              ) : modal.type === "setup" ? (
                <>
                  {modal.kind === "sheets" ? (
                    <>
                      <p>
                        Загрузите{" "}
                        <a className="minor" href="/api/exchange/template.xlsx">
                          шаблон XLSX
                        </a>{" "}
                        в Google Таблицы. Дайте сервисному аккаунту права
                        редактора только на эту таблицу.
                      </p>
                      <label>
                        Ссылка на таблицу
                        <input
                          name="location"
                          type="url"
                          required
                          placeholder="https://docs.google.com/spreadsheets/d/…"
                        />
                      </label>
                      <label>
                        Ключ сервисного аккаунта Google
                        <input name="key" type="file" accept=".json" required />
                      </label>
                    </>
                  ) : (
                    <>
                      <p>
                        Нужен HTTP-сервис DocuFlow в тестовой базе. Инструкция и
                        модуль 1С входят в комплект программы.
                      </p>
                      <label>
                        Адрес сервиса
                        <input
                          name="location"
                          type="url"
                          placeholder="https://server/base/hs/docuflow"
                          required
                        />
                      </label>
                      <label>
                        Пользователь 1С
                        <input name="username" required />
                      </label>
                      <label>
                        Пароль
                        <input
                          name="password"
                          type="password"
                          autoComplete="new-password"
                          required
                        />
                      </label>
                    </>
                  )}
                  <small>
                    Доступ хранится на этом ПК под защитой Windows. Проверка не
                    отправляет счета.
                  </small>
                </>
              ) : modal.type === "disconnect" ? (
                <p>
                  Удалить локальный ключ и отменить ожидающие задания для «
                  {modal.link?.label}»? Выгруженные данные сохранятся у
                  получателя.
                </p>
              ) : modal.type === "enable" ? (
                <p>
                  Автоматически выгружать новые подтверждённые счета в «
                  {modal.link?.label}»?{" "}
                  {modal.kind === "excel"
                    ? "Книга будет включать весь реестр."
                    : "Уже подтверждённые счета можно отправить отдельно."}
                </p>
              ) : (
                <p>
                  Отправить все ещё не выгруженные счета и их позиции в «
                  {modal.link?.label}»? Готово к отправке — {modal.count}.
                  Оригиналы останутся на этом компьютере.
                </p>
              )}
              {warning && (
                <div role="alert" className="result bad">
                  {warning}
                </div>
              )}
              <div className="actions">
                <button
                  type="button"
                  className="quiet"
                  disabled={busy}
                  onClick={() => show()}
                >
                  Отмена
                </button>
                <div className="push" />
                <button type="submit" className="primary" disabled={busy}>
                  {busy ? "Проверяем…" : label}
                </button>
              </div>
            </form>
          )}
        </dialog>
      </div>
    </section>
  );
}
