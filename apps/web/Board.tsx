import type { CSSProperties } from "react";
import {
  Eye,
  Wallet,
  Plus,
  TriangleAlert,
  Monitor,
  PanelTop,
  FileText,
  Ellipsis,
  Building2,
} from "lucide-react";
import { type Line, type Plan, money, num } from "./client";

const images = import.meta.glob("./place*.webp", {
  eager: true,
  import: "default",
}) as Record<string, string>;
export function photo(line: Line) {
  const match = line.id.match(/^(?:SPB|MSK|KZN)-(\d+)$/);
  return match
    ? images["./place" + ((Number(match[1]) - 1) % 8) + ".webp"]
    : undefined;
}
export function Venue({ line, show }: { line: Line; show: () => void }) {
  const image = photo(line);
  return (
    <button className="celltitle" onClick={show}>
      {image ? <img src={image} alt="" /> : <Building2 size={26} />}
      <span>
        <strong>{line.name}</strong>
        <small>{line.address || line.city}</small>
        <small className="mobilefmt">
          {line.format} · {line.id}
        </small>
        {line.warnings.length > 0 && (
          <span className="risk">{line.warnings.join(" · ")}</span>
        )}
      </span>
    </button>
  );
}
type Props = {
  plan: Plan;
  locked: boolean;
  inspect: (line: Line) => void;
  catalog: () => void;
};
export function Board({ plan: p, locked, inspect, catalog }: Props) {
  const excess = p.percent > 100;
  const unknown = p.missing > 0 && p.missing === p.lines.length;
  const total = unknown ? "Уточнить" : money(p.total);
  return (
    <>
      <div className="card" id="summary">
        <div className={"stat sumflex " + (excess ? "excess" : "")}>
          <div
            className="ring"
            style={
              { "--portion": Math.min(p.percent, 100) + "%" } as CSSProperties
            }
          >
            <span>
              {unknown ? "—" : p.percent > 999 ? "999+" : p.percent + "%"}
            </span>
          </div>
          <div>
            <div className="statname">
              {p.missing ? "Известная сумма" : "Бюджет кампании"}
            </div>
            <div className={"statvalue " + (excess ? "over" : "")}>{total}</div>
            <div className="statfoot">
              из {money(p.brief.budget)}
              {p.brief.mode === "approx" ? " ≈" : ""}
            </div>
          </div>
        </div>
        <div className="stat">
          <div className="statname">
            <Eye />
            Контакты
          </div>
          <div className="statvalue">{num(p.contacts)}</div>
          <div className="statfoot">Прогноз за период</div>
        </div>
        <div className="stat">
          <div className="statname">
            <Wallet />
            CPM
          </div>
          <div className="statvalue">{p.cpm ? money(p.cpm) : "—"}</div>
          <div className="statfoot">За 1 000 контактов</div>
        </div>
      </div>
      <div className="card" id="places">
        <div className="tools">
          <h2>
            Площадки <span className="count">{p.lines.length}</span>
          </h2>
          <button className="link add" disabled={locked} onClick={catalog}>
            <Plus size={17} />
            Добавить
          </button>
        </div>
        <div className="row titles">
          <span>Площадка</span>
          <span>Формат</span>
          <span className="num">Контакты</span>
          <span className="num">Стоимость</span>
          <span />
        </div>
        {p.lines.map((x) => (
          <div key={x.id} className="row item">
            <Venue line={x} show={() => inspect(x)} />
            <span className="fmt">
              {x.kind === "digital" ? (
                <Monitor />
              ) : x.format === "Постер" ? (
                <FileText />
              ) : (
                <PanelTop />
              )}
              {x.format}
            </span>
            <span className="num">{num(x.contacts)}</span>
            <button className="cost" onClick={() => inspect(x)}>
              {x.warnings.length > 0 && <TriangleAlert />}
              {money(x.cost)}
            </button>
            <button
              className="ic more"
              aria-label={"Подробности " + x.id}
              onClick={() => inspect(x)}
            >
              <Ellipsis />
            </button>
          </div>
        ))}
        {!p.lines.length && (
          <p className="empty">Добавьте площадку или измените бюджет.</p>
        )}
        <div className="row totalrow">
          <b style={{ gridColumn: "span 2" }}>
            {p.missing ? "Известно" : "Итого"}
          </b>
          <b className="num">{num(p.contacts)}</b>
          <b className="num">{total}</b>
          <span />
        </div>
      </div>
    </>
  );
}
