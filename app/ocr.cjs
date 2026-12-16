// Local files only. Each parser invocation runs in its own bounded process.
const fs = require("node:fs");
const path = require("node:path");
const { createWorker, PSM } = require("tesseract.js");
async function run() {
  const local = process.argv[2];
  for (const lang of ["rus", "eng"]) {
    fs.copyFileSync(
      path.resolve(
        "node_modules/@tesseract.js-data",
        lang,
        "4.0.0_best_int",
        lang + ".traineddata.gz",
      ),
      path.join(local, lang + ".traineddata.gz"),
    );
  }
  const line = process.argv[3] === "--line";
  const worker = await createWorker(line ? "rus" : "rus+eng", 1, {
    langPath: local,
    cacheMethod: "none",
    gzip: true,
  });
  try {
    await worker.setParameters({
      tessedit_pageseg_mode: line ? PSM.SINGLE_LINE : PSM.SINGLE_BLOCK,
      user_defined_dpi: "216",
    });
    for (const name of process.argv.slice(line ? 4 : 3)) {
      const { data } = await worker.recognize(name, {}, { tsv: true });
      const words = data.tsv
        .split("\n")
        .map((l) => l.split("\t"))
        .filter((c) => c[0] === "5" && c[11]?.trim())
        .map((c) => [c[11].trim(), ...c.slice(6, 10).map(Number)]);
      console.log(JSON.stringify(words));
      if (/номер|валют|поставщи|дата|итого/i.test(data.text)) break;
    }
  } finally {
    await worker.terminate();
  }
}
run().catch(() => process.exit(1));
