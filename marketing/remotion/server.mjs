#!/usr/bin/env node
/**
 * Remotion renderer service.
 *
 * Renders GK cards from audit JSON, uploads to R2, returns public URLs.
 * Future: add endpoints for ad rendering, video rendering, etc.
 *
 * Endpoints:
 *   POST /render   { date: "2026-04-21" } -> { urls: [...], card_count: N }
 *   GET  /health   -> { status: "ok" }
 */

import { readFileSync, mkdirSync, existsSync } from "fs";
import { execSync } from "child_process";
import { join, dirname } from "path";
import { fileURLToPath } from "url";
import express from "express";
import { S3Client, PutObjectCommand } from "@aws-sdk/client-s3";

const __dirname = dirname(fileURLToPath(import.meta.url));
const app = express();
app.use(express.json());

const PORT = process.env.PORT || 3100;
const AUDIT_DIR = process.env.GK_AUDIT_DIR || join(__dirname, "..", "..", "python", "tests", "gk_audit");
const OUTPUT_DIR = process.env.GK_OUTPUT_DIR || join(__dirname, "..", "output");

// R2 config
const R2_ENDPOINT = process.env.R2_ENDPOINT;
const R2_ACCESS_KEY_ID = process.env.R2_ACCESS_KEY_ID;
const R2_SECRET_ACCESS_KEY = process.env.R2_SECRET_ACCESS_KEY;
const R2_PUBLIC_BUCKET = process.env.R2_PUBLIC_BUCKET || "voxam-clat";
const R2_PUBLIC_URL = process.env.R2_PUBLIC_URL || "https://pub-xxx.r2.dev";
const MAX_CARDS = 10;

const s3 = R2_ENDPOINT
  ? new S3Client({
      region: "auto",
      endpoint: R2_ENDPOINT,
      credentials: { accessKeyId: R2_ACCESS_KEY_ID, secretAccessKey: R2_SECRET_ACCESS_KEY },
    })
  : null;

// ---- Shared helpers (from render_cards.mjs) --------------------------------

function formatDate(dateStr) {
  const d = new Date(dateStr + "T00:00:00");
  const months = [
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
    "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
  ];
  return `${d.getDate()} ${months[d.getMonth()]} ${d.getFullYear()}`;
}

function nuggetToProps(nugget, format, dateStr) {
  let headline = nugget.headline || "";
  let headlineAccent = nugget.headline_accent || "";

  if (!headline) {
    const title = nugget.title || "";
    const parts = title.split(/(?<=\.)\s+/);
    if (parts.length > 1) {
      headlineAccent = parts.pop();
      headline = parts.join(" ");
    } else {
      const words = title.split(" ");
      const splitAt = Math.ceil(words.length * 0.6);
      headline = words.slice(0, splitAt).join(" ");
      headlineAccent = words.slice(splitAt).join(" ");
    }
  }

  const content = nugget.content || "";
  const firstSentence = content.match(/^[^.!?]+[.!?]/)?.[0] || content.slice(0, 150);
  const category = (nugget.category || "GENERAL").toUpperCase().replace(/&/g, ".").replace(/\s+/g, " ");
  const typeTag = nugget.nugget_type === "static_gk" ? " . STATIC GK" : "";

  return {
    format,
    date: formatDate(dateStr),
    category: category + typeTag,
    headline: headline.replace(/\\n/g, "\n"),
    headlineAccent,
    subtitle: nugget.stats ? undefined : firstSentence,
    stats: nugget.stats || undefined,
    factsLabel: nugget.facts_label || "KEY FACTS",
    facts: (nugget.key_facts || []).slice(0, 6),
    bottomLabel: nugget.bottom_label || "WHY THIS MATTERS FOR CLAT",
    bottomText: nugget.why_clat_relevant || "",
  };
}

async function uploadToR2(filePath, key) {
  if (!s3) {
    return `${R2_PUBLIC_URL}/${key}`;
  }
  const body = readFileSync(filePath);
  await s3.send(new PutObjectCommand({
    Bucket: R2_PUBLIC_BUCKET,
    Key: key,
    Body: body,
    ContentType: "image/png",
  }));
  return `${R2_PUBLIC_URL}/${key}`;
}

// ---- Routes ----------------------------------------------------------------

app.get("/health", (_req, res) => {
  res.json({ status: "ok" });
});

app.post("/render", async (req, res) => {
  const { date } = req.body;
  if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    return res.status(400).json({ error: "Invalid date format. Use YYYY-MM-DD." });
  }

  const auditPath = join(AUDIT_DIR, `audit_${date}.json`);
  if (!existsSync(auditPath)) {
    return res.status(404).json({ error: `Audit file not found: audit_${date}.json` });
  }

  try {
    const audit = JSON.parse(readFileSync(auditPath, "utf-8"));
    const nuggets = (audit.final_nuggets || []).slice(0, MAX_CARDS);

    if (nuggets.length === 0) {
      return res.json({ urls: [], card_count: 0 });
    }

    const outputDir = join(OUTPUT_DIR, date);
    mkdirSync(outputDir, { recursive: true });

    console.log(`Rendering ${nuggets.length} cards for ${date}`);

    const urls = [];
    for (let i = 0; i < nuggets.length; i++) {
      const idx = String(i + 1).padStart(2, "0");
      const props = nuggetToProps(nuggets[i], "post", date);
      const outputPath = join(outputDir, `post_${idx}.png`);
      const propsJson = JSON.stringify(props).replace(/'/g, "'\\''");

      try {
        execSync(
          `npx remotion still GKCardPost --props='${propsJson}' --output="${outputPath}" --log=error`,
          { cwd: __dirname, stdio: "pipe" }
        );

        const r2Key = `gk-cards/${date}/post_${idx}.png`;
        const url = await uploadToR2(outputPath, r2Key);
        urls.push(url);
        console.log(`  [${idx}] ${(nuggets[i].title || "").slice(0, 40)}... OK`);
      } catch (e) {
        console.error(`  [${idx}] FAILED: ${e.message.slice(0, 100)}`);
      }
    }

    console.log(`Done. ${urls.length}/${nuggets.length} cards rendered and uploaded.`);
    res.json({ urls, card_count: urls.length });
  } catch (e) {
    console.error(`Render error: ${e.message}`);
    res.status(500).json({ error: e.message });
  }
});

app.listen(PORT, () => {
  console.log(`Renderer service running on port ${PORT}`);
});
