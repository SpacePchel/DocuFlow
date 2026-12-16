import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Minus,
  Plus,
  RotateCw,
  Maximize,
  FileText,
  Scan,
} from "lucide-react";
import type { Box, Full } from "./data";
import { cell, names, key } from "./data";

function rotate([x, y, r, b]: Box, degrees: number): Box {
  switch (degrees) {
    case 90:
      return [1 - b, x, 1 - y, r];
    case 180:
      return [1 - r, 1 - b, 1 - x, 1 - y];
    case 270:
      return [y, 1 - r, b, 1 - x];
    default:
      return [x, y, r, b];
  }
}

async function draw(
  canvas: HTMLCanvasElement,
  url: string,
  pdf: boolean,
  pn: number,
  rotation: number,
  signal: AbortSignal,
) {
  const ctx = canvas.getContext("2d")!;
  if (pdf) {
    const lib = await import("pdfjs-dist");
    lib.GlobalWorkerOptions.workerSrc = (
      await import("pdfjs-dist/build/pdf.worker.min.mjs?url")
    ).default;
    if (signal.aborted) return;
    const task = lib.getDocument({
      url,
      useSystemFonts: true,
      enableXfa: false,
    });
    signal.addEventListener(
      "abort",
      () => {
        void task.destroy();
      },
      { once: true },
    );
    const doc = await task.promise;
    const page = await doc.getPage(pn);
    const base = page.getViewport({ scale: 1 });
    const viewport = page.getViewport({
      scale: Math.min(4, 2400 / Math.max(base.width, base.height)),
      rotation: (rotation + page.rotate) % 360,
    });
    if (signal.aborted) return;
    canvas.width = viewport.width;
    canvas.height = viewport.height;
    await page.render({ canvas, viewport }).promise;
    return;
  }
  const img = new Image();
  img.src = url;
  await img.decode();
  if (signal.aborted) return;
  const swap = rotation % 180 !== 0;
  canvas.width = swap ? img.height : img.width;
  canvas.height = swap ? img.width : img.height;
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.rotate((rotation * Math.PI) / 180);
  ctx.drawImage(img, -img.width / 2, -img.height / 2);
}

export function Source({
  item,
  path,
  tick,
  back,
}: {
  item: Full;
  path: string;
  tick: number;
  back: () => void;
}) {
  const f = cell(item.doc, path);
  const [page, setPage] = useState(f.page);
  const [zoom, setZoom] = useState(100);
  const [angle, setAngle] = useState(0);
  const [error, setError] = useState("");
  const surface = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const point = useRef<HTMLButtonElement>(null);
  const meta = item.doc.pages[page - 1];
  const rotation = (angle + meta.rotation) % 360;
  const isPDF = item.mime === "application/pdf";
  const box = page === f.page && f.box ? rotate(f.box, angle) : null;
  useEffect(() => {
    const abort = new AbortController();
    setError("");
    const sheet = canvas.current!;
    sheet.style.visibility = "hidden";
    draw(
      sheet,
      "/api/documents/" + item.id + "/source",
      isPDF,
      page,
      rotation,
      abort.signal,
    )
      .then(() => {
        if (!abort.signal.aborted) sheet.style.visibility = "visible";
      })
      .catch(() => {
        if (!abort.signal.aborted)
          setError("Не удалось показать лист. Проверьте соединение.");
      });
    return () => abort.abort();
  }, [item.id, isPDF, page, rotation]);
  useLayoutEffect(() => {
    setPage(f.page);
    if (tick > 0) setZoom(window.innerWidth < 740 ? 210 : 155);
  }, [tick, f.page]);
  useLayoutEffect(() => {
    const root = surface.current!;
    const target = point.current;
    if (!target || (!tick && zoom === 100 && window.innerWidth > 740)) {
      root.scrollTo({ left: 0, top: 0 });
      return;
    }
    const a = target.getBoundingClientRect(),
      b = root.getBoundingClientRect();
    root.scrollTo({
      left: root.scrollLeft + a.left - b.left - (b.width - a.width) / 2,
      top: root.scrollTop + a.top - b.top - (b.height - a.height) / 2,
    });
  }, [zoom, page, angle, tick, path]);
  const ratio =
    angle % 180 ? meta.height / meta.width : meta.width / meta.height;
  return (
    <section className="source" aria-label="Оригинал">
      <div className="tools">
        <span className="sourceTitle">
          <FileText size={17} />
          Оригинал
        </span>
        <span className="pages">
          {item.doc.pages.length > 1 && (
            <button
              title="Предыдущий лист"
              disabled={page === 1}
              onClick={() => setPage(page - 1)}
            >
              <ChevronLeft />
            </button>
          )}
          {page} / {item.doc.pages.length}
          {item.doc.pages.length > 1 && (
            <button
              title="Следующий лист"
              disabled={page === item.doc.pages.length}
              onClick={() => setPage(page + 1)}
            >
              <ChevronRight />
            </button>
          )}
        </span>
        <div className="group">
          <button
            title="Уменьшить"
            disabled={zoom <= 60}
            onClick={() => setZoom(Math.max(60, zoom - 20))}
          >
            <Minus />
          </button>
          <button title="Сбросить масштаб" onClick={() => setZoom(100)}>
            {zoom}%
          </button>
          <button
            title="Увеличить"
            disabled={zoom >= 300}
            onClick={() => setZoom(Math.min(300, zoom + 20))}
          >
            <Plus />
          </button>
        </div>
        <button
          title="Вписать лист"
          onClick={() => {
            setZoom(
              Math.max(
                10,
                Math.min(
                  100,
                  Math.floor(
                    (((surface.current!.clientHeight - 44) * ratio) /
                      Math.min(surface.current!.clientWidth - 46, 650)) *
                      100,
                  ),
                ),
              ),
            );
          }}
        >
          <Maximize />
        </button>
        <button title="Повернуть" onClick={() => setAngle((angle + 90) % 360)}>
          <RotateCw />
        </button>
      </div>
      <div className="paperScroll" ref={surface}>
        {error && <div role="alert">{error}</div>}
        <div
          className="paper"
          style={{
            width: "min(" + zoom + "%, " + 6.5 * zoom + "px)",
            aspectRatio: String(ratio),
          }}
        >
          <canvas
            key={page + "-" + angle}
            ref={canvas}
            aria-label={"Оригинал · лист " + page}
          />
          {box && (
            <button
              ref={point}
              aria-label={"На листе · " + names[key(path)]}
              data-box={box.join(",")}
              onClick={back}
              className={
                "marker " +
                (item.issues?.some((i) => i.path === path) ? "warn" : "")
              }
              style={{
                left: box[0] * 100 + "%",
                top: box[1] * 100 + "%",
                width: (box[2] - box[0]) * 100 + "%",
                height: (box[3] - box[1]) * 100 + "%",
              }}
            />
          )}
        </div>
      </div>
      <div className="sourceFoot">
        <span>{item.filename}</span>
        <span>
          <Scan size={14} />
          {meta.engine}
          {meta.rotation ? " · " + meta.rotation + "°" : ""}
        </span>
      </div>
    </section>
  );
}
