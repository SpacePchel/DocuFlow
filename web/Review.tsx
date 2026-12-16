import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  Clock3,
  Ellipsis,
  FileSearch,
  History,
  Info,
  LockKeyhole,
  MessageSquareText,
  Pencil,
  RefreshCw,
  ShieldCheck,
  TriangleAlert,
  X,
} from "lucide-react";
import {
  api,
  cell,
  decisions,
  detailUrl,
  display,
  key,
  names,
  rub,
  status,
  type Full,
  type Doc,
} from "./data";
import { Source } from "./Source";

type Draft = {
  mode: string;
  reason: string;
  value: string;
  path: string;
  base: number;
};
type Props = {
  item: Full;
  select: (id: string) => void;
  save: (item: Full) => void;
  back: () => void;
  next?: string;
  refresh: () => void;
};
const columns = ["code", "name", "qty", "price", "amount"];
function suggestion(r: Full) {
  const i = r.issues?.[0];
  const detail =
    i?.expected != null && i?.actual != null
      ? " В счёте " +
        display(i.path, i.actual) +
        ", " +
        (i.path.endsWith("price") ? "в согласованном прайсе " : "по расчёту ") +
        display(i.path, i.expected) +
        "."
      : "";
  return (
    "Здравствуйте! Просьба уточнить данные по счёту " +
    (r.number ? "№ " + r.number : "без номера") +
    ". " +
    (i ? i.reason + "." : "") +
    detail +
    " Пришлите, пожалуйста, пояснение или исправленный счёт."
  );
}
function Modal({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="dialogHead">
        <h2>{title}</h2>
        <button aria-label="Закрыть" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
function Compare({ doc, title }: { doc: Doc; title: string }) {
  return (
    <div className="compare">
      <b>{title}</b>
      <strong>{display("total", doc.total.value)}</strong>
      {doc.lines.map((l, i) => (
        <div key={i}>
          {l.code.value} · {l.name.value} · {l.qty.value} ×{" "}
          {display("price", l.price.value)} ={" "}
          {display("amount", l.amount.value)}
        </div>
      ))}
    </div>
  );
}
function Journal({ item }: { item: Full }) {
  return (
    <ol className="events">
      {item.events.map(({ at, actor, action, detail: d }, i) => (
        <li key={i}>
          <small>
            {new Date(at).toLocaleString("ru-RU")} · {actor}
          </small>
          <b>{action}</b>
          {d.attempt && <span>Попытка {d.attempt}</span>}
          {d.path && (
            <div>
              {display(d.path, d.old)} → {display(d.path, d.new)}
            </div>
          )}
          {(d.reason || d.filename) && <p>{d.reason || d.filename}</p>}
        </li>
      ))}
    </ol>
  );
}

export function Review({ item: r, select, back, next, save, refresh }: Props) {
  const problem = r.issues?.[0];
  const doc = r.doc;
  const [path, setPath] = useState(problem?.path || "total");
  const [tick, setTick] = useState(0);
  const [mobileSource, setMobile] = useState(false);
  const stash = "df.v1." + r.id;
  const [draft, setDraft] = useState<Draft | null>(() =>
    JSON.parse(sessionStorage.getItem(stash) || "null"),
  );
  const [modal, setModal] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const pending = r.decision === "pending";
  const editPath = draft?.path || path;
  const current = doc && cell(doc, path);
  const locked = current && ["missing", "unreadable"].includes(current.state);
  const isPrice = problem?.path.endsWith(".price");
  const canEdit =
    !!current &&
    !locked &&
    (current.method !== "text" || current.value == null) &&
    !r.other;
  const source = (p: string) => {
    setPath(p);
    setTick((t) => t + 1);
    setMobile(true);
  };
  function focus() {
    setMobile(false);
    requestAnimationFrame(() =>
      document
        .querySelector<HTMLElement>('[data-path="' + path + '"]')
        ?.focus(),
    );
  }
  function update(d: Draft | null) {
    setDraft(d);
    if (d) sessionStorage.setItem(stash, JSON.stringify(d));
    else sessionStorage.removeItem(stash);
  }
  function open(mode: string) {
    setError("");
    if (["edit", "clarify", "reject"].includes(mode) && draft?.mode !== mode) {
      update({
        mode,
        path,
        base: r.version,
        reason: mode === "clarify" ? suggestion(r) : "",
        value:
          current?.value != null ? display(path, current.value, false) : "",
      });
    }
    setModal(mode);
  }
  function close() {
    setModal("");
    setError("");
  }
  async function act(action: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    const data = ["edit", "clarify", "reject"].includes(action) ? draft : null;
    try {
      const changed = await api<Full>(detailUrl(r.id) + "/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version: data?.base ?? r.version,
          action,
          path: action === "edit" ? editPath : "",
          reason: data?.reason,
          value: data?.value,
        }),
      });
      update(null);
      close();
      save(changed);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const problemPath = (p: string) => r.issues?.some((i) => i.path === p);
  const value = (p: string, label = false) => {
    const f = cell(doc, p);
    return (
      <button
        data-path={p}
        title={"Показать на листе · " + names[key(p)]}
        onClick={() => source(p)}
        className={
          "value " +
          (path === p ? "chosen " : "") +
          (problemPath(p) ? "bad" : "")
        }
      >
        {label && <span>{names[key(p)]}</span>}
        <b>
          {f.value == null
            ? { missing: "Отсутствует", unreadable: "Не читается" }[f.state] ||
              "Проверить"
            : display(p, f.value, !p.startsWith("lines."))}
        </b>
      </button>
    );
  };
  const feedback = error && (
    <div className="feedback" role="alert">
      {error}
      {error.includes("Версия") && (
        <button
          className="outline"
          onClick={() => {
            refresh();
            close();
          }}
        >
          Обновить
        </button>
      )}
    </div>
  );
  const modeTitle: Record<string, string> = {
    history: "История счёта",
    edit: "Исправить распознавание",
    clarify: "Запросить уточнение",
    reject: "Отклонить счёт",
    compare: "Сравнить документы",
    more: "Действия со счётом",
  };
  return (
    <>
      <div className="titlebar">
        <button className="icon outline" aria-label="К входящим" onClick={back}>
          <ArrowLeft />
        </button>
        <h1>{r.number ? "Счёт № " + r.number : "Счёт без номера"}</h1>
        {r.vendor && <span className="vendor">{r.vendor}</span>}
        <span
          className={"badge " + (pending && problem ? "attention" : r.decision)}
        >
          {status(r)}
        </span>
        <div className="push" />
        <button
          onClick={() => open("history")}
          title="История"
          className="quiet"
        >
          <History />
          <span>История</span>
        </button>
        {next && (
          <button className="outline next" onClick={() => select(next)}>
            Следующий <ArrowRight />
          </button>
        )}
      </div>
      {!doc ? (
        <div className="empty">
          <Clock3 size={36} />
          <h2>{r.error || status(r)}</h2>
          <p>
            {r.filename} · Попытка {r.attempt}
          </p>
          {r.processing === "failed" && (
            <button className="primary" onClick={() => act("retry")}>
              <RefreshCw />
              Повторить
            </button>
          )}
          {feedback}
        </div>
      ) : (
        <div className={"workspace " + (mobileSource ? "showSource" : "")}>
          <button className="mobileReturn" onClick={focus}>
            <ArrowLeft />К полю «{names[key(path)]}»
          </button>
          <Source item={r} path={path} tick={tick} back={focus} />
          <section className="review" aria-label="Сверка">
            <div className="reviewScroll">
              <div className="panelHeading">
                <h2>Сверка счёта</h2>
                <span className="subtle">
                  <ShieldCheck />
                  Прайс {r.tariff}
                </span>
              </div>
              {r.training && (
                <div className="training">
                  <Info />
                  Учебный пример · ошибка OCR смоделирована
                </div>
              )}
              {problem ? (
                <div className="problem">
                  <button
                    className="problemTitle"
                    onClick={() => source(problem.path)}
                  >
                    <TriangleAlert />
                    {problem.reason}
                    <ChevronRight />
                  </button>
                  {typeof problem.expected === "number" &&
                    typeof problem.actual === "number" && (
                      <div className="numbers">
                        <button
                          onClick={() => source(problem.path)}
                          data-testid="actual"
                        >
                          <small>
                            {isPrice
                              ? "Цена в счёте"
                              : problem.path === "total"
                                ? doc.total.method === "text"
                                  ? "На оригинале"
                                  : "Распознано"
                                : "Сумма в строке"}
                          </small>
                          <strong>{rub(problem.actual)}</strong>
                        </button>
                        <div>
                          <small>
                            {isPrice
                              ? "По прайсу"
                              : problem.path === "total"
                                ? "Сумма строк"
                                : "По расчёту"}
                          </small>
                          <strong>{rub(problem.expected)}</strong>
                        </div>
                        <div>
                          <small>Разница</small>
                          <strong className="delta">
                            {(problem.delta ?? 0) > 0 ? "+" : ""}
                            {rub(problem.delta)}
                          </strong>
                        </div>
                      </div>
                    )}
                  {r.issues!.slice(1).map((i) => (
                    <button
                      className="secondaryIssue"
                      key={i.reason + i.path}
                      onClick={() => source(i.path)}
                    >
                      {i.reason}
                      {i.delta != null
                        ? " · " +
                          rub(Number(i.actual)) +
                          " / " +
                          rub(Number(i.expected)) +
                          " · " +
                          (i.delta > 0 ? "+" : "") +
                          rub(i.delta)
                        : ""}
                    </button>
                  ))}
                  {r.other && (
                    <button className="outline" onClick={() => open("compare")}>
                      Сравнить документы
                    </button>
                  )}
                </div>
              ) : (
                <div className="success">
                  <CircleCheck />
                  {r.decision === "approved"
                    ? "Счёт добавлен в реестр"
                    : "Суммы и цены совпадают"}
                  <strong>{rub(r.total)}</strong>
                </div>
              )}
              <div className="sectionTitle">
                <h3>Реквизиты</h3>
                {pending && canEdit && (
                  <button className="link" onClick={() => open("edit")}>
                    <Pencil />
                    Исправить <span>{names[key(path)].toLowerCase()}</span>
                  </button>
                )}
              </div>
              <div className="fields">
                {["vendor", "number", "date", "currency"].map((p) => (
                  <div key={p}>{value(p, true)}</div>
                ))}
              </div>
              <div className="sectionTitle">
                <h3>
                  Позиции <span>{doc.lines.length}</span>
                </h3>
                <span className="muted">Суммы в ₽</span>
              </div>
              <table className="items">
                <thead>
                  <tr>
                    {columns.map((k) => (
                      <th key={k}>{names[k]}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {doc.lines.map((line, i) => (
                    <tr
                      key={i}
                      className={
                        problem?.path.startsWith("lines." + i + ".")
                          ? "lineProblem"
                          : ""
                      }
                    >
                      {columns.map((k) => (
                        <td key={k}>
                          {value("lines." + i + "." + k)}
                          {k === "price" &&
                            r.prices?.[i] != null &&
                            line.price.value !== r.prices[i] && (
                              <small>Прайс {rub(r.prices[i], false)}</small>
                            )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="sum">
                <span>Сумма строк</span>
                <b>{rub(r.calculated)}</b>
              </div>
              <div className="sum total">
                <span>Итого по счёту</span>
                {value("total")}
              </div>
              {current && !current.box && (
                <button className="link" onClick={() => source(path)}>
                  <FileSearch />
                  Открыть лист для проверки
                </button>
              )}
              {!pending && r.events.find((e) => e.detail.reason) && (
                <p className="note">
                  {r.events.find((e) => e.detail.reason)?.detail.reason}
                </p>
              )}
              {draft && !modal && (
                <button className="link" onClick={() => open(draft.mode)}>
                  Открыть черновик
                </button>
              )}
            </div>
            <div className="decision">
              {pending ? (
                <>
                  {problem && (
                    <div className="blocked">
                      <LockKeyhole />
                      Нельзя подтвердить. {problem.reason}
                    </div>
                  )}
                  {feedback && !modal && feedback}
                  <div className="actions">
                    <button
                      className="outline icon"
                      title="Другие действия"
                      onClick={() => open("more")}
                    >
                      <Ellipsis />
                    </button>
                    <button
                      className={problem && !canEdit ? "primary" : "outline"}
                      onClick={() => open("clarify")}
                    >
                      <MessageSquareText />
                      Запросить уточнение
                    </button>
                    {problem && canEdit ? (
                      <button className="primary" onClick={() => open("edit")}>
                        <Pencil />
                        Исправить
                      </button>
                    ) : (
                      <button
                        disabled={busy || !!problem}
                        className="primary"
                        onClick={() => act("approve")}
                      >
                        <Check />
                        Подтвердить
                      </button>
                    )}
                  </div>
                </>
              ) : (
                <div className="actions">
                  <CircleCheck />
                  {decisions[r.decision]}
                  <div className="push" />
                  <button className="outline" onClick={back}>
                    К входящим
                  </button>
                </div>
              )}
            </div>
          </section>
        </div>
      )}
      {modal && (
        <Modal title={modeTitle[modal]} close={close}>
          {modal === "history" && <Journal item={r} />}
          {modal === "more" && (
            <div className="menu">
              {canEdit && (
                <button onClick={() => open("edit")}>
                  <Pencil />
                  Исправить распознавание
                </button>
              )}
              <button onClick={() => open("reject")}>
                <X />
                Отклонить счёт
              </button>
            </div>
          )}
          {modal === "compare" && r.other && (
            <>
              <Compare doc={doc} title="Текущий файл" />
              <Compare doc={r.other.current_data} title="Ранее загруженный" />
              <div className="actions">
                <button className="outline" onClick={() => select(r.other!.id)}>
                  Открыть первый
                </button>
                {pending && (
                  <button className="primary" onClick={() => act("duplicate")}>
                    Отметить повтор
                  </button>
                )}
              </div>
            </>
          )}
          {draft && draft.mode === modal && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void act(modal);
              }}
            >
              {modal === "edit" && (
                <>
                  <p>
                    Перенесите значение с оригинала. Если ошибка на самом листе,
                    запросите уточнение.
                  </p>
                  <label>
                    {names[key(editPath)]} · сейчас{" "}
                    {display(editPath, cell(doc, editPath).value)}
                    <input
                      aria-label="Значение на оригинале"
                      required
                      autoFocus
                      value={draft.value}
                      onChange={(e) =>
                        update({ ...draft, value: e.target.value })
                      }
                    />
                  </label>
                </>
              )}
              {modal === "clarify" && (
                <p>Черновик останется в истории. Сообщение не отправляется.</p>
              )}
              <label>
                {modal === "clarify" ? "Текст запроса" : "Причина"}
                <textarea
                  aria-label={modal === "clarify" ? "Текст запроса" : "Причина"}
                  required
                  maxLength={800}
                  rows={modal === "clarify" ? 6 : 3}
                  value={draft.reason}
                  onChange={(e) => update({ ...draft, reason: e.target.value })}
                />
              </label>
              {!error && draft.base !== r.version && (
                <div className="feedback" role="alert">
                  Версия изменилась в другом окне. Черновик сохранён.
                  {pending
                    ? " Сверьте правку с текущими данными."
                    : " По этому счёту уже принято решение."}
                </div>
              )}
              {draft.base !== r.version && pending && (
                <button
                  type="button"
                  className="link"
                  onClick={() => update({ ...draft, base: r.version })}
                >
                  <ChevronDown />
                  Сверил с новой версией
                </button>
              )}
              <div className="actions">
                <button
                  type="button"
                  className="outline"
                  onClick={() => {
                    update(null);
                    close();
                  }}
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  className="primary"
                  disabled={
                    !pending ||
                    busy ||
                    !draft.reason.trim() ||
                    draft.base !== r.version
                  }
                >
                  {modal === "clarify"
                    ? "Сохранить решение"
                    : modal === "edit"
                      ? "Сохранить правку"
                      : "Отклонить"}
                </button>
              </div>
            </form>
          )}
          {feedback}
        </Modal>
      )}
    </>
  );
}
