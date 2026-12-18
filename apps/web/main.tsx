import { useState, useEffect, useRef, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  PanelsTopLeft,
  Building2,
  History,
  Info,
  Plus,
  Download,
  MapPin,
  CalendarDays,
  CircleHelp,
  Paperclip,
  Send,
  TriangleAlert,
  X,
  Trash2,
  Pencil,
  FileText,
} from "lucide-react";
import {
  request,
  login,
  example,
  download,
  money,
  num,
  uuid,
  type Chat,
  type Plan,
  type Config,
  type Line,
  type HistoryItem,
} from "./client";
import { Board, Venue, photo } from "./Board";
import "./demo.css";
import "./style.css";

function Dialog({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const el = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    el.current?.showModal();
  }, []);
  return (
    <dialog
      ref={el}
      onCancel={close}
      aria-label={title}
      onClick={(e) => {
        if (e.target === el.current) close();
      }}
    >
      <div className="dialoghead">
        <h2>{title}</h2>
        <button className="ic" aria-label="Закрыть" onClick={close}>
          <X />
        </button>
      </div>
      <div className="modalbody">{children}</div>
    </dialog>
  );
}
const titles = {
  new: "Новый бриф",
  catalog: "Площадки по брифу",
  history: "История диалогов",
  help: "Как работать с планом",
  edit: "Изменить условия",
  detail: "Площадка",
  warnings: "Проверка медиаплана",
};
type Popup = keyof typeof titles;
function App() {
  const [cfg, setCfg] = useState<Config>();
  const [chat, setChat] = useState<Chat>();
  const [p, setPlan] = useState<Plan | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [popup, setPopup] = useState<Popup>();
  const [detail, setDetail] = useState<Line>();
  const [text, setText] = useState("");
  const [brief, setBrief] = useState("");
  const [title, setTitle] = useState("");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [key, setKey] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const attach = useRef<HTMLInputElement>(null);
  const last = useRef({ signature: "", id: "" });
  const locked = busy || p?.id !== chat?.plan?.id;
  const close = () => {
    setPopup(undefined);
    setError("");
  };
  function open(name: Popup) {
    setError("");
    setPopup(name);
    setQuery("");
    if (name === "new" || name === "edit") {
      setBrief("");
      setTitle("");
    }
    if (name === "history")
      run(async () => setHistory(await request("conversations")));
  }
  function inspect(x: Line) {
    setDetail(x);
    open("detail");
  }
  async function run(fn: () => Promise<void>) {
    setError("");
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Ошибка запроса");
    } finally {
      setBusy(false);
    }
  }
  async function load(id: string) {
    const c = await request<Chat>("conversations/" + id);
    setChat(c);
    setPlan(c.plan);
    close();
  }
  async function start(name: string, message: string, id: string = uuid()) {
    const { id: cid } = await request<{ id: string }>("conversations", {
      title: name.trim() || message.slice(0, 60),
      request_id: id,
    });
    await request("conversations/" + cid + "/messages", {
      request_id: id,
      text: message,
    });
    await load(cid);
    setText("");
  }
  function initialize() {
    run(async () => {
      login(key);
      const config = await request<Config>("config");
      setCfg(config);
      const list = await request<HistoryItem[]>("conversations");
      if (list.length) await load(list[0].id);
      else if (
        config.demo &&
        config.ai === "local" &&
        config.catalog.geography.includes("Санкт-Петербург")
      )
        await start("Весенняя коллекция NORD", example, "demo-nord");
      else open("new");
    });
  }
  useEffect(initialize, []);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [chat]);
  function submit(message: string, action?: "add" | "remove", line?: Line) {
    if (busy) return;
    const isNew = popup === "new" || !chat;
    const signature = JSON.stringify([
      isNew,
      title,
      chat?.id,
      p?.id,
      message,
      action,
      line?.id,
    ]);
    if (last.current.signature !== signature)
      last.current = { signature, id: uuid() };
    const request_id = last.current.id;
    run(async () => {
      if (isNew) await start(title, message, request_id);
      else {
        await request(
          "conversations/" + chat.id + (action ? "/edits" : "/messages"),
          {
            request_id,
            base_revision_id: p?.id,
            ...(action ? { [action]: [line!.id] } : { text: message }),
          },
        );
        await load(chat.id);
        if (!action) setText("");
      }
      last.current.signature = "";
    });
  }
  function selected(x: Line) {
    return p?.lines.some((v) => v.id === x.id);
  }
  function toggle(x: Line) {
    submit("", selected(x) ? "remove" : "add", x);
  }
  const fail = error && (
    <div role="alert" className="error">
      {error}
    </div>
  );
  if (!cfg)
    return (
      <main className="login card">
        <h2>ambitica</h2>
        {fail}
        {!busy ? (
          <form
            className="field"
            onSubmit={(e) => {
              e.preventDefault();
              initialize();
            }}
          >
            Пароль Web из терминала или WEB_TOKEN
            <input
              type="password"
              value={key}
              onChange={(e) => setKey(e.target.value)}
            />
            <button className="btn primary">Войти</button>
          </form>
        ) : (
          "Открываю кабинет…"
        )}
      </main>
    );
  const catalog = [...(p?.lines || []), ...(p?.alternatives || [])].filter(
    (x) =>
      [x.id, x.name, x.address, x.format, x.city, x.category]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const old = p && p.id !== chat?.plan?.id;
  const versions = chat?.messages.filter((m) => m.revision) || [];
  const ideas = p
    ? ["Только экраны", "Все форматы", "Без фитнеса"]
    : ["Январь 2027", "Оба формата", "До 100 000 ₽"];
  const mode =
    cfg.ai === "gigachat"
      ? "GigaChat"
      : cfg.demo
        ? "Демо-режим"
        : "Локальный режим";
  return (
    <>
      <header>
        <div className="wrap top">
          <button className="word" onClick={close}>
            <span className="mark">
              <i />
              <i />
              <i />
            </span>
            ambitica
          </button>
          <nav>
            <button className="nav selected" onClick={close}>
              <PanelsTopLeft size={19} />
              Медиаплан
            </button>
            <button
              className="nav"
              disabled={!p}
              onClick={() => open("catalog")}
            >
              <Building2 size={19} />
              Площадки
            </button>
            <button className="nav" onClick={() => open("history")}>
              <History size={19} />
              История
            </button>
          </nav>
          <div className="account">
            <button className="demo" onClick={() => open("help")}>
              <Info />
              {mode}
            </button>
            <button
              className="av"
              aria-label="О кабинете"
              onClick={() => open("help")}
            >
              АЖ
            </button>
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="head">
          <div className="heading">
            <div className="titleline">
              <h1>{chat?.title || "Новый медиаплан"}</h1>
              {p && (
                <button
                  className="ic"
                  aria-label="Изменить условия"
                  disabled={locked}
                  onClick={() => open("edit")}
                >
                  <Pencil />
                </button>
              )}
            </div>
            {p && (
              <div className="meta">
                <span>
                  <MapPin />
                  {p.brief.geo.join(", ")}
                </span>
                <span>
                  <CalendarDays />
                  {p.brief.period} · {p.brief.year}
                </span>
                <select
                  aria-label="Редакция"
                  value={p.id}
                  onChange={(e) => {
                    const id = e.target.value;
                    run(async () =>
                      setPlan(await request<Plan>("revisions/" + id)),
                    );
                  }}
                  disabled={busy}
                >
                  {versions.map((m, i) => (
                    <option key={m.revision} value={m.revision!}>
                      Редакция {i + 1}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
          <div className="buttons">
            <button className="btn" disabled={busy} onClick={() => open("new")}>
              <Plus />
              Новый бриф
            </button>
            <button
              className="btn primary"
              disabled={!p?.lines.length || busy}
              onClick={() => p && run(() => download(p))}
            >
              <Download />
              Скачать Excel
            </button>
          </div>
        </div>
        {!popup && fail}
        {old && (
          <button className="alert past" onClick={() => setPlan(chat!.plan)}>
            Открыта предыдущая редакция. Вернуться к актуальной
          </button>
        )}
        <div className="layout">
          <section id="plan">
            {p ? (
              <Board
                plan={p}
                locked={locked}
                inspect={inspect}
                catalog={() => open("catalog")}
              />
            ) : (
              <div className="card empty">
                <FileText size={32} />
                <h2>{busy ? "Подбираю площадки…" : "Жду параметры брифа"}</h2>
                <p>Укажите город, бюджет, период и форматы в чате.</p>
                <button className="btn" onClick={() => open("new")}>
                  Заполнить бриф
                </button>
              </div>
            )}
          </section>
          <aside className="card" id="chat">
            <div className="chathead">
              <div className="orb" />
              <h2>Ассистент</h2>
              <button
                className="ic"
                aria-label="Помощь"
                onClick={() => open("help")}
              >
                <CircleHelp />
              </button>
            </div>
            <div id="messages" ref={log} role="log">
              {chat?.messages.map((m, i) => (
                <div className="exchange" key={i}>
                  <div className="msg me">{m.text}</div>
                  <div className="msg bot">
                    <div className="brandlabel">
                      <div className="orb" />
                      Ассистент
                    </div>
                    {m.has_estimate && m.revision ? (
                      <div className="report">
                        <b>{m.answer.split("\n")[0]}</b>
                        <details>
                          <summary>Отчёт по подбору</summary>
                          {m.answer.slice(m.answer.indexOf("\n")).trim()}
                        </details>
                        <button
                          className="link"
                          disabled={busy}
                          onClick={() =>
                            run(() =>
                              download({
                                id: m.revision!,
                                number:
                                  versions.findIndex(
                                    (v) => v.revision === m.revision,
                                  ) + 1,
                              }),
                            )
                          }
                        >
                          <Download size={16} /> Смета в Excel
                        </button>
                        {p?.id === m.revision &&
                          !old &&
                          (chat.completed_revision === p.id ? (
                            <span>Выполненный заказ добавлен в кейсы</span>
                          ) : (
                            <button
                              className="link"
                              disabled={busy}
                              onClick={() => {
                                if (
                                  window.confirm(
                                    "Заказ выполнен? Сохранить параметры и состав этой редакции как пример для будущих подборов? Предыдущий кейс этого диалога будет заменён.",
                                  )
                                )
                                  run(async () => {
                                    await request(
                                      "revisions/" + p.id + "/complete",
                                      {},
                                    );
                                    await load(chat.id);
                                  });
                              }}
                            >
                              Отметить заказ выполненным
                            </button>
                          ))}
                      </div>
                    ) : (
                      m.answer
                    )}
                  </div>
                </div>
              ))}
              {busy && <p role="status">Обрабатываю запрос…</p>}
            </div>
            {p && (
              <div className="checks">
                <button className="alert" onClick={() => open("warnings")}>
                  <TriangleAlert />
                  <span>
                    <b>Что проверить</b>
                    {p.summary.split("\n")[0]}
                    {p.summary.includes("\n") ? " · Все замечания" : ""}
                  </span>
                </button>
                {p.cases.length > 0 && (
                  <button className="link" onClick={() => open("warnings")}>
                    <FileText size={15} />
                    Похожие кейсы · {p.cases.length}
                  </button>
                )}
              </div>
            )}
            <div className="composer">
              <div id="ideas">
                {ideas.map((x) => (
                  <button key={x} disabled={locked} onClick={() => submit(x)}>
                    {x}
                  </button>
                ))}
              </div>
              <form
                id="sendform"
                onSubmit={(e) => {
                  e.preventDefault();
                  submit(text.trim());
                }}
              >
                <textarea
                  rows={2}
                  aria-label="Сообщение ассистенту"
                  placeholder={
                    old
                      ? "Выберите актуальную редакцию"
                      : "Напишите, что изменить…"
                  }
                  maxLength={12000}
                  disabled={locked}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      if (text.trim()) submit(text.trim());
                    }
                  }}
                />
                <div>
                  <button
                    type="button"
                    className="ic"
                    aria-label="Прикрепить бриф"
                    disabled={locked}
                    onClick={() => attach.current?.click()}
                  >
                    <Paperclip />
                  </button>
                  <button
                    className="send"
                    aria-label="Отправить"
                    disabled={locked || !text.trim()}
                  >
                    <Send />
                  </button>
                </div>
              </form>
            </div>
          </aside>
        </div>
      </main>
      <input
        type="file"
        ref={attach}
        hidden
        accept=".txt,.pdf,.docx,.xlsx"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file)
            run(async () => {
              const form = new FormData();
              form.append("file", file);
              const data = await request<{ text: string }>("documents", form);
              if (popup) setBrief(data.text);
              else setText(data.text);
            });
        }}
      />
      {popup && (
        <Dialog title={titles[popup]} close={close}>
          {fail}
          {(popup === "new" || popup === "edit") && (
            <form
              className="edit"
              onSubmit={(e) => {
                e.preventDefault();
                submit(brief.trim());
              }}
            >
              {popup === "new" && (
                <label className="field">
                  Название кампании
                  <input
                    placeholder="Название проекта"
                    maxLength={100}
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                  />
                </label>
              )}
              <label className="field">
                {popup === "new" ? "Текст брифа" : "Какие условия изменить?"}
                <textarea
                  autoFocus
                  maxLength={12000}
                  value={brief}
                  placeholder={example}
                  onChange={(e) => setBrief(e.target.value)}
                />
              </label>
              <div className="formactions">
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  onClick={() => attach.current?.click()}
                >
                  <Paperclip size={16} />
                  Из файла
                </button>
                <button
                  type="button"
                  className="link"
                  onClick={() => setBrief(example)}
                >
                  Пример
                </button>
                <button
                  className="btn primary"
                  disabled={busy || !brief.trim()}
                >
                  {popup === "new" ? "Собрать план" : "Применить"}
                </button>
              </div>
            </form>
          )}
          {popup === "history" && (
            <div className="history">
              {history.length === 0 && <p>Пока нет диалогов</p>}
              {history.map((h) => (
                <button
                  className="modalrow"
                  key={h.id}
                  onClick={() =>
                    run(async () => {
                      await load(h.id);
                      if (h.id !== chat?.id) setText("");
                    })
                  }
                >
                  <b>{h.title}</b>
                  <small>
                    {new Date(h.created).toLocaleDateString("ru-RU")} ·{" "}
                    {h.version} сообщ.
                  </small>
                </button>
              ))}
            </div>
          )}
          {popup === "catalog" && (
            <>
              <input
                className="control"
                placeholder="Название, формат или ID"
                aria-label="Поиск"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              {!catalog.length && (
                <p>Совпадений нет. Измените поиск или условия брифа.</p>
              )}
              {catalog.map((x) => (
                <div className="modalrow" key={x.id}>
                  <Venue line={x} show={() => inspect(x)} />
                  <div className="rowbody">
                    {money(x.cost)}
                    <small>
                      {x.id} · {x.format}
                    </small>
                  </div>
                  <button
                    className="btn"
                    disabled={locked}
                    onClick={() => toggle(x)}
                  >
                    {selected(x) ? "Убрать" : "Добавить"}
                  </button>
                </div>
              ))}
            </>
          )}
          {popup === "detail" && detail && p && (
            <>
              {photo(detail) && (
                <img className="detailpic" src={photo(detail)} alt="" />
              )}
              <h2>
                {detail.name} · {detail.id}
              </h2>
              <p>{detail.address}</p>
              <p>{detail.reason}</p>
              <div className="detailgrid">
                {[
                  ["Стоимость за период", money(detail.cost)],
                  ["Ставка · " + p.brief.unit, money(detail.price)],
                  ["Прогноз контактов", num(detail.contacts)],
                  ["Проверено", detail.verified || "Дата неизвестна"],
                  ["Источник", detail.source],
                  ["Срез", p.snapshot.slice(0, 12)],
                ].map(([name, value]) => (
                  <div key={name}>
                    <small>{name}</small>
                    <strong>{value}</strong>
                  </div>
                ))}
              </div>
              <p>{detail.terms}</p>
              {detail.warnings.length > 0 && (
                <p className="alert">{detail.warnings.join(" · ")}</p>
              )}
              <div className="formactions">
                <button className="btn" onClick={() => open("catalog")}>
                  К списку
                </button>
                <button
                  className="btn"
                  disabled={locked}
                  onClick={() => toggle(detail)}
                >
                  {selected(detail) ? (
                    <>
                      <Trash2 />
                      Убрать из плана
                    </>
                  ) : (
                    "Добавить в план"
                  )}
                </button>
              </div>
            </>
          )}
          {popup === "warnings" && p && (
            <>
              <p className="msg">{p.summary}</p>
              {p.lines
                .filter((x) => x.warnings.length)
                .map((x) => (
                  <button
                    className="link"
                    key={x.id}
                    onClick={() => inspect(x)}
                  >
                    {x.id} · {x.name}
                  </button>
                ))}
              <p>{p.diff}</p>
              {p.cases.map((c) => (
                <div className="formnote" key={c.id}>
                  <b>
                    {c.id} · {c.geo} · {money(c.budget)}
                  </b>
                  <p>
                    {[
                      c.formats.join(" / "),
                      c.parameters?.period,
                      c.parameters?.year,
                      ...c.categories,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  <p>{c.summary}</p>
                  {c.source}
                </div>
              ))}
            </>
          )}
          {popup === "help" && (
            <>
              <p>
                {cfg.ai === "local"
                  ? "Локальный разбор брифа по правилам."
                  : "Разбор брифа через GigaChat."}{" "}
                {cfg.demo
                  ? "Учебная сессия хранится в этом браузере. Используйте синтетические данные."
                  : ""}
              </p>
              <p>
                Укажите город, год, срок, бюджет и форматы. Нажмите на площадку
                для проверки цены и источника. Для правок напишите «Убери
                SPB-01» или «Бюджет до 350 000 ₽».
              </p>
              <p>
                В каталоге {cfg.catalog.offers} вариантов. Прежде чем передать
                черновик, уточните цены и условия у площадок.
              </p>
            </>
          )}
        </Dialog>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
