import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, selectComposition } from "@remotion/renderer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith("--")) {
      const key = argv[i].slice(2);
      args[key] = argv[i + 1];
      i++;
    }
  }
  return args;
}

const MIME_TYPES = {
  ".mp4": "video/mp4",
  ".mov": "video/quicktime",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
};

function startMediaServer(mediaDir) {
  const root = path.resolve(mediaDir);
  return new Promise((resolve) => {
    const server = http.createServer((req, res) => {
      const reqPath = decodeURIComponent((req.url || "/").split("?")[0]).replace(/^\/+/, "");
      const target = path.resolve(root, reqPath);
      if (!target.startsWith(root) || !fs.existsSync(target) || fs.statSync(target).isDirectory()) {
        res.statusCode = 404;
        res.end("Not found");
        return;
      }
      const stat = fs.statSync(target);
      const ext = path.extname(target).toLowerCase();
      res.writeHead(200, {
        "Content-Length": stat.size,
        "Content-Type": MIME_TYPES[ext] || "application/octet-stream",
      });
      fs.createReadStream(target).pipe(res);
    });
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({ server, port: addr.port });
    });
  });
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args.input || !args["media-dir"] || !args["out-dir"]) {
    throw new Error("Usage: node render_cards.mjs --input <json> --media-dir <dir> --out-dir <dir>");
  }

  const payload = JSON.parse(fs.readFileSync(args.input, "utf-8"));
  const cards = payload.cards || [];
  const outDir = path.resolve(args["out-dir"]);
  fs.mkdirSync(outDir, { recursive: true });
  if (cards.length === 0) return;

  const { server, port } = await startMediaServer(args["media-dir"]);
  const browser = await openBrowser("chrome");

  try {
    const bundleLocation = await bundle({
      entryPoint: path.join(__dirname, "src", "index.ts"),
      outDir: path.join(__dirname, ".remotion", "bundle"),
    });
    const mediaBaseUrl = `http://127.0.0.1:${port}`;
    const concurrency = Math.max(2, Math.min(4, os.cpus().length - 1));

    for (let i = 0; i < cards.length; i++) {
      const card = cards[i];
      const inputProps = {
        mediaBaseUrl,
        card,
        width: payload.width || 1080,
        height: payload.height || 1920,
        fps: payload.fps || 30,
      };
      const composition = await selectComposition({
        serveUrl: bundleLocation,
        id: "CardComposition",
        inputProps,
        puppeteerInstance: browser,
      });
      const outPath = path.join(outDir, `card_${String(i).padStart(2, "0")}.mp4`);
      await renderMedia({
        composition,
        serveUrl: bundleLocation,
        codec: "h264",
        pixelFormat: "yuv420p",
        muted: true,
        concurrency,
        timeoutInMilliseconds: 60000,
        puppeteerInstance: browser,
        outputLocation: outPath,
        inputProps,
      });
      console.log(`Rendered card ${i + 1}/${cards.length}: ${path.basename(outPath)}`);
    }
  } finally {
    await browser.close({ silent: true }).catch(() => {});
    server.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
