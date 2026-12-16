const { copyFile, mkdir, readFile, writeFile } = require("node:fs/promises");
const { join } = require("node:path");

const modules = join(__dirname, "node_modules");
const output = join(__dirname, "build", "web-vendor");
const assets = {
  "bootstrap.min.css": "bootstrap/dist/css/bootstrap.min.css",
  "bootstrap.bundle.min.js": "bootstrap/dist/js/bootstrap.bundle.min.js",
  "bootstrap-icons.min.css": "bootstrap-icons/font/bootstrap-icons.min.css",
  "fonts/bootstrap-icons.woff2": "bootstrap-icons/font/fonts/bootstrap-icons.woff2",
  "fonts/bootstrap-icons.woff": "bootstrap-icons/font/fonts/bootstrap-icons.woff",
  "chart.umd.js": "chart.js/dist/chart.umd.js",
  "html5-qrcode.min.js": "html5-qrcode/html5-qrcode.min.js",
  "fonts/dm-sans.woff2": "@fontsource-variable/dm-sans/files/dm-sans-latin-wght-normal.woff2",
};

const faces = [
  "@font-face{font-family:'DM Sans';font-weight:100 1000;font-display:swap;src:url('fonts/dm-sans.woff2') format('woff2')}",
];
for (const weight of [600, 700, 800, 900]) {
  assets[`fonts/barlow-${weight}.woff2`] =
    `@fontsource/barlow-condensed/files/barlow-condensed-latin-${weight}-normal.woff2`;
  faces.push(`@font-face{font-family:'Barlow Condensed';font-weight:${weight};font-display:swap;src:url('fonts/barlow-${weight}.woff2') format('woff2')}`);
}

async function bundle() {
  await mkdir(join(output, "fonts"), { recursive: true });
  await mkdir(join(output, "licenses"), { recursive: true });
  for (const [name, source] of Object.entries(assets)) {
    await copyFile(join(modules, source), join(output, name));
  }
  for (const name of Object.keys(require("./package.json").dependencies)) {
    const candidates = ["LICENSE", "LICENSE.md", "LICENSE.txt", "OFL.txt"];
    let license;
    for (const file of candidates) {
      try {
        license = await readFile(join(modules, name, file));
        break;
      } catch (error) {
        if (error.code !== "ENOENT") throw error;
      }
    }
    if (!license) throw new Error(`Missing license for ${name}`);
    await writeFile(join(output, "licenses", name.replace(/[@/]/g, "-") + ".txt"), license);
  }
  await writeFile(join(output, "fonts.css"), faces.join("\n") + "\n");
}

bundle().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
