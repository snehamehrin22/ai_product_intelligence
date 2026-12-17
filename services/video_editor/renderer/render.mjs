import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";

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
  ".mp3": "audio/mpeg",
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
      const contentType = MIME_TYPES[ext] || "application/octet-stream";
      const range = req.headers.range;

      if (range) {
        const [startStr, endStr] = range.replace(/bytes=/, "").split("-");
        const start = parseInt(startStr, 10);
        const end = endStr ? parseInt(endStr, 10) : stat.size - 1;
        res.writeHead(206, {
          "Content-Range": `bytes ${start}-${end}/${stat.size}`,
          "Accept-Ranges": "bytes",
          "Content-Length": end - start + 1,
          "Content-Type": contentType,
        });
        fs.createReadStream(target, { start, end }).pipe(res);
      } else {
        res.writeHead(200, {
          "Content-Length": stat.size,
          "Accept-Ranges": "bytes",
          "Content-Type": contentType,
        });
        fs.createReadStream(target).pipe(res);
      }
    });
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({ server, port: addr.port });
    });
  });
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args.input || !args["media-dir"] || !args.out) {
    throw new Error("Usage: node render.mjs --input <json> --media-dir <dir> --out <mp4>");
  }

  const inputPayload = JSON.parse(fs.readFileSync(args.input, "utf-8"));
  const { server, port } = await startMediaServer(args["media-dir"]);

  try {
    const bundleLocation = await bundle({
      entryPoint: path.join(__dirname, "src", "index.ts"),
      outDir: path.join(__dirname, ".remotion", "bundle"),
    });

    const inputProps = {
      ...inputPayload,
      mediaBaseUrl: `http://127.0.0.1:${port}`,
    };

    const composition = await selectComposition({
      serveUrl: bundleLocation,
      id: "ReelComposition",
      inputProps,
    });

    const concurrency = Math.max(2, Math.min(4, os.cpus().length - 1));
    let lastBucket = -1;
    await renderMedia({
      composition,
      serveUrl: bundleLocation,
      codec: "h264",
      pixelFormat: "yuv420p",
      concurrency,
      outputLocation: path.resolve(args.out),
      inputProps,
      onProgress: ({ progress }) => {
        const bucket = Math.floor(progress * 4) * 25;
        if (bucket > lastBucket) {
          lastBucket = bucket;
          console.log(`Remotion render progress: ${bucket}%`);
        }
      },
    });
  } finally {
    server.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
