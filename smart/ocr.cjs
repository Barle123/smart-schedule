// One local WASM worker per batch. Models are installed by npm ci.
const fs = require("node:fs");
const {createWorker, PSM} = require("tesseract.js");
async function main() {
  const files = JSON.parse(fs.readFileSync(0, "utf8"));
  const worker = await createWorker("ukr", 1, {
    langPath: require("@tesseract.js-data/ukr").langPath, cacheMethod: "none"
  });
  try {
    const result = [];
    for (const file of files) {
      await worker.setParameters({
        tessedit_pageseg_mode: file.block === true ? PSM.SINGLE_BLOCK : PSM.SINGLE_LINE,
        tessedit_char_whitelist: file.block === "group" ? "ПІКМЕБОТАГВРНЗФЇ0123456789-,." :
          file.block === "pair" ? "0123456789-" : ""
      });
      const {data} = await worker.recognize(file.path);
      result.push({text: data.text.trim(), confidence: data.confidence});
    }
    process.stdout.write(JSON.stringify(result));
  } finally { await worker.terminate(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });

